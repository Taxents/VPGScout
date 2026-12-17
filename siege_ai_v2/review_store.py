"""Versioned shadow runs. All writes fenced by the current chunk lease."""
import hashlib,json,sqlite3,time,uuid,zlib
from contextlib import contextmanager
from .baseline import LAB

def encode(o):
    return json.dumps(o,sort_keys=True,allow_nan=False,separators=(',',':'))

class LeaseLost(Exception):
    pass

class Store:
    def __init__(self,path=None):
        self.db=sqlite3.connect(path or LAB/'evidence.sqlite',timeout=12,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS splits(match_id INTEGER PRIMARY KEY, split TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sources(hash TEXT PRIMARY KEY,match_id INTEGER REFERENCES splits);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,match_id INTEGER REFERENCES splits,
            spec TEXT,created REAL,revision INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS chunks(run TEXT REFERENCES runs,part INTEGER,period INTEGER,
            start REAL,stop REAL,status TEXT DEFAULT 'ready',lease TEXT,expires REAL,attempts INTEGER DEFAULT 0,
            elapsed REAL,payload BLOB,error TEXT,PRIMARY KEY(run,part));
        CREATE INDEX IF NOT EXISTS jobs ON chunks(status,expires,run,part);
        CREATE TABLE IF NOT EXISTS labels(run TEXT REFERENCES runs,event TEXT,revision INTEGER,
            patch TEXT,reason TEXT,created REAL,PRIMARY KEY(run,revision));
        CREATE TABLE IF NOT EXISTS reports(run TEXT REFERENCES runs,revision INTEGER,
            payload TEXT,created REAL,PRIMARY KEY(run,revision));
        """)
    @contextmanager
    def write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def register(self,mid,files,config,split='development',seconds=30):
        if split not in ('development','training','validation','test') or seconds<=0:raise ValueError('bad split or interval')
        spec=encode(dict(match=mid,files=files,config=config,chunk_s=seconds))
        run=hashlib.sha256(spec.encode()).hexdigest()[:24]
        with self.write():
            self.db.execute('INSERT OR IGNORE INTO splits VALUES(?,?)',(mid,split))
            if self.db.execute('SELECT split FROM splits WHERE match_id=?',(mid,)).fetchone()[0]!=split:
                raise ValueError('fixture already in another split')
            self.db.execute("INSERT OR IGNORE INTO runs(id,match_id,spec,created) VALUES(?,?,?,?)",(run,mid,spec,time.time()))
            part=0
            for period,f in enumerate(files,1):
                self.db.execute('INSERT OR IGNORE INTO sources VALUES(?,?)',(f['sha256'],mid))
                if self.db.execute('SELECT match_id FROM sources WHERE hash=?',(f['sha256'],)).fetchone()[0]!=mid:
                    raise ValueError('same source assigned to another fixture')
                t=0
                while t<f['duration']-.0001:
                    self.db.execute('INSERT OR IGNORE INTO chunks(run,part,period,start,stop) VALUES(?,?,?,?,?)',
                        (run,part,period,t,min(t+seconds,f['duration'])))
                    t+=seconds
                    part+=1
        return run

    def claim(self,run,ttl=90):
        with self.write():
            t=time.time()
            row=self.db.execute("""SELECT * FROM chunks WHERE run=? AND (status='ready'
                OR (status='running' AND expires<?)) ORDER BY part LIMIT 1""",(run,t)).fetchone()
            if not row:return None
            lease=uuid.uuid4().hex
            self.db.execute("""UPDATE chunks SET lease=?,expires=?,status='running',attempts=attempts+1
                WHERE run=? AND part=?""",(lease,t+ttl,run,row['part']))
            return dict(row,lease=lease)

    def update(self,job,assign,values):
        with self.write():
            changed=self.db.execute("""UPDATE chunks SET """+assign+"""
                WHERE run=? AND part=? AND status='running' AND lease=? AND expires>?""",
                (*values,job['run'],job['part'],job['lease'],time.time())).rowcount
            if changed!=1:raise LeaseLost()

    def heartbeat(self,j):
        self.update(j,'expires=?',(time.time()+90,))

    def finish(self,j,rows,elapsed):
        if any(not j['start']<=r['s']<j['stop'] for r in rows):raise ValueError('event outside owned interval')
        self.update(j,"status='done',payload=?,elapsed=?,lease=NULL,error=NULL",
                    (zlib.compress(encode(rows).encode(),3),elapsed))

    def pause(self,run):
        with self.write():
            self.db.execute("UPDATE chunks SET status='paused',lease=NULL WHERE run=? AND status IN ('ready','running')",(run,))

    def resume(self,run):
        self.db.execute("UPDATE chunks SET status='ready' WHERE run=? AND status IN ('paused','failed')",(run,))

    def observations(self,run):
        for r in self.db.execute("SELECT period,payload,status FROM chunks WHERE run=? ORDER BY part",(run,)):
            if r['status']!='done':raise ValueError('incomplete run')
            for obs in json.loads(zlib.decompress(r['payload'])):
                yield dict(obs,period=r['period'])

    def revision(self,run):
        return self.db.execute('SELECT revision FROM runs WHERE id=?',(run,)).fetchone()[0]

    def amend(self,run,revision,event,patch,reason):
        if not reason.strip() or len(reason)>500:raise ValueError('reason required')
        with self.write():
            if self.revision(run)!=revision:raise ValueError('stale revision')
            self.db.execute("INSERT INTO labels VALUES(?,?,?,?,?,?)",(run,event,revision+1,encode(patch),reason,time.time()))
            self.db.execute('UPDATE runs SET revision=revision+1 WHERE id=?',(run,))

    def publish(self,run,rev,data):
        with self.write():
            if self.revision(run)!=rev:raise ValueError('stale revision')
            if self.db.execute("SELECT count(*) FROM chunks WHERE run=? AND status!='done'",(run,)).fetchone()[0]:
                raise ValueError('incomplete run')
            self.db.execute('INSERT OR IGNORE INTO reports VALUES(?,?,?,?)',(run,rev,encode(data),time.time()))
            if self.db.execute('SELECT payload FROM reports WHERE run=? AND revision=?',(run,rev)).fetchone()[0]!=encode(data):
                raise ValueError('immutable report')

    def close(self):
        self.db.close()
