"""One owner per background match. Fence SQL and the final run directory together."""
from contextlib import contextmanager,closing
import sqlite3
from datetime import datetime,timezone
from pathlib import Path
import json
import secrets
from . import scheduling


def install(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_job_leases(
        match_id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE,
        claimed_utc TEXT NOT NULL, expires_utc TEXT NOT NULL)""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS vod_revoke_job
        AFTER UPDATE OF status ON vod_processing_queue
        WHEN old.status='PROCESSING' AND new.status!='PROCESSING'
        BEGIN DELETE FROM vod_job_leases WHERE match_id=old.match_id; END""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS vod_remove_job
        AFTER DELETE ON vod_processing_queue
        BEGIN DELETE FROM vod_job_leases WHERE match_id=old.match_id; END""")
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_screens(
        match_id INTEGER PRIMARY KEY, vod_id TEXT NOT NULL, start_s REAL NOT NULL,
        score TEXT NOT NULL, token TEXT NOT NULL, created_utc TEXT NOT NULL, summary TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_worker_owners(
        match_id INTEGER PRIMARY KEY, token TEXT NOT NULL, lock_id TEXT NOT NULL)""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS vod_worker_release AFTER DELETE ON vod_job_leases
        BEGIN DELETE FROM vod_worker_owners WHERE match_id=old.match_id AND token=old.token; END""")
    scheduling.install(conn)
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_camera_chunks(
        match_id INTEGER, first_frame INTEGER, fingerprint TEXT NOT NULL,
        checksum TEXT NOT NULL, payload BLOB NOT NULL, saved_utc TEXT NOT NULL,
        PRIMARY KEY(match_id,first_frame))""")


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def worker_lock(path):
    """Hold only a sidecar writer lock during inference. The OS releases it on exit."""
    db=Path(path).resolve()
    lock=db.with_name(db.name+'.worker.sqlite')
    if lock.resolve()!=lock:raise ValueError('Unexpected worker lock path')
    with closing(sqlite3.connect(lock,timeout=0,isolation_level=None)) as c:
        try:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS identity(slot INTEGER PRIMARY KEY, id TEXT NOT NULL)')
            row=c.execute('SELECT id FROM identity WHERE slot=1').fetchone()
            if not row:
                c.execute('INSERT INTO identity VALUES(1,?)',(secrets.token_hex(16),))
                c.commit()
                c.execute('BEGIN IMMEDIATE')
                row=c.execute('SELECT id FROM identity WHERE slot=1').fetchone()
        except sqlite3.OperationalError as exc:
            if getattr(exc,'sqlite_errorcode',None) not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):raise
            yield None
            return
        try:yield row[0]
        finally:c.rollback()


def recover_interrupted(conn,lock_id):
    """Only recover tokens registered while holding this same exclusive worker lock."""
    if not lock_id or not conn.in_transaction:raise RuntimeError('Missing worker or writer lock')
    return conn.execute("""UPDATE vod_processing_queue SET status='QUEUED',progress_pct=0,
        stage_msg='Recovered interrupted analysis',updated_utc=?
        WHERE status='PROCESSING' AND match_id IN (
            SELECT l.match_id FROM vod_job_leases l JOIN vod_worker_owners o
            ON o.match_id=l.match_id AND o.token=l.token WHERE o.lock_id=?)""",(now(),lock_id)).rowcount


class LostLease(InterruptedError):
    pass


class Lease:
    def __init__(self,mid,root):
        self.mid=mid
        self.root=Path(root).resolve()
        self.token=secrets.token_hex(16)
        self.stage=self.root/'.pending'/self.token
        self.completed=False
        self.revision=None

    def inputs(self,conn):
        """Only identity and fixture fields, excluding timestamps and review progress."""
        queries=[
            'SELECT home_team,away_team,score_str,kickoff_utc,vod_id,seek_offset_s FROM vod_processing_queue WHERE match_id=?',
            'SELECT home_team,away_team,status,is_forfeit,home_score,away_score,kickoff_utc FROM fixtures WHERE match_id=?',
            'SELECT vpg_user_id,username,team_name,position,position_idx,team_formation,is_forfeit FROM player_matches WHERE match_id=? ORDER BY vpg_user_id,team_name,username',
            'SELECT vod_id,start_s,end_s,score,home_tag,away_tag,evidence FROM match_windows WHERE match_id=? ORDER BY vod_id']
        return tuple(tuple(tuple(r) for r in conn.execute(q,(self.mid,))) for q in queries)

    def bind_inputs(self,conn):
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            self.verify(conn)
            self.revision=self.inputs(conn)

    def check_inputs(self,conn):
        if self.revision is not None and self.inputs(conn)!=self.revision:
            raise InterruptedError('Fixture, source or lineup changed during analysis')

    def claim(self,conn,lock_id=None):
        if not conn.in_transaction:raise RuntimeError('Claim outside writer transaction')
        t=now()
        changed=conn.execute("""UPDATE vod_processing_queue SET status='PROCESSING',
            updated_utc=?,progress_pct=2,stage_msg='Resolving linked Twitch channels...'
            WHERE match_id=? AND status IN ('QUEUED','WAITING_VOD')
            AND NOT EXISTS(SELECT 1 FROM vod_processing_queue WHERE status='PROCESSING')""",
            (t,self.mid))
        if changed.rowcount!=1:raise LostLease('Queue ownership changed')
        conn.execute("""INSERT OR REPLACE INTO vod_job_leases VALUES(?,?,?,datetime('now','+45 minutes'))""",
                     (self.mid,self.token,t))
        if lock_id:
            conn.execute("INSERT OR REPLACE INTO vod_worker_owners VALUES(?,?,?)",(self.mid,self.token,lock_id))
        scheduling.record(conn,self)
        conn.execute("DELETE FROM vod_camera_chunks WHERE saved_utc<datetime('now','-2 days')")

    def verify(self,conn):
        if not conn.in_transaction:raise RuntimeError('Lease check outside writer transaction')
        row=conn.execute("""SELECT 1 FROM vod_job_leases l JOIN vod_processing_queue q USING(match_id)
            WHERE match_id=? AND token=? AND q.status='PROCESSING'
            AND julianday(expires_utc)>julianday('now')""",(self.mid,self.token)).fetchone()
        if not row:raise LostLease('Job cancelled, expired or replaced')

    def write(self,conn,**fields):
        self.verify(conn)
        fields['updated_utc']=now()
        columns=', '.join(f'{key}=?' for key in fields)
        conn.execute(f'UPDATE vod_processing_queue SET {columns} WHERE match_id=?',
                     (*fields.values(),self.mid))
        conn.execute("""UPDATE vod_job_leases SET expires_utc=datetime('now','+45 minutes')
                        WHERE match_id=? AND token=?""",(self.mid,self.token))

    def update(self,conn,**fields):
        with conn:
            if not conn.in_transaction:conn.execute('BEGIN IMMEDIATE')
            self.write(conn,**fields)

    def publish_screen(self,conn,summary,vod_id,start,score,prior):
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            self.verify(conn)
            self.check_inputs(conn)
            if summary['match_id']!=self.mid or summary['status']!='review only':
                raise ValueError('Mismatched first pass')
            conn.execute('INSERT OR REPLACE INTO vod_screens VALUES(?,?,?,?,?,?,?)',
                (self.mid,vod_id,start,score,self.token,now(),json.dumps(summary,allow_nan=False)))
            self.write(conn,status=prior,progress_pct=0,stage_msg='First pass ready for review')
        self.completed=True

    @contextmanager
    def publishing(self,conn,run_id,verified,stats):
        """Install fully serialized files under the SQLite writer lock. Keep prior versions."""
        self.verify(conn)
        self.check_inputs(conn)
        if not run_id.startswith(f'auto_{self.mid}_') or Path(run_id).name!=run_id:
            raise ValueError('Unrelated run folder')
        src=self.stage/run_id
        dest=self.root/run_id
        backup=self.root/'.previous'/self.token/run_id
        for p in (src,dest,backup):
            if p.resolve()!=p or not p.is_relative_to(self.root):
                raise ValueError('Unexpected publication path')
        if not (src/'match_analysis.json').is_file():raise ValueError('Incomplete run')
        state='DONE' if verified else 'REVIEW'
        conn.execute('DELETE FROM vod_camera_chunks WHERE match_id=?',(self.mid,))
        self.write(conn,status=state,run_id=run_id,progress_pct=100,error_msg='',
            stage_msg=f"{state} ({stats['events_total']} events, {stats['motifs_discovered']} motifs)")
        moved=False
        if dest.exists():
            if not (dest/'match_analysis.json').is_file():raise ValueError('Unexpected existing folder')
            backup.parent.mkdir(parents=True,exist_ok=True)
            if backup.exists():raise ValueError('Previous revision already stored')
            dest.rename(backup)
        try:
            src.rename(dest)
            moved=True
            yield
        except BaseException:
            if moved:dest.rename(src)
            if backup.exists():backup.rename(dest)
            raise
        self.completed=True
        try:self.stage.rmdir()
        except OSError:pass

