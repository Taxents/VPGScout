"""Online backup, restore rehearsal and additive migration of saved Studio references."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import sqlite3

from .baseline import APP, DB, digest, read, save, now

SAVED=('shortlists','squad_plans','club_contracts')
PROTECTED=SAVED+('studio_squad_session','studio_saved_searches','studio_aliases',
    'studio_references','studio_club_ids','leagues','league_tracking_settings',
    'scouting_exclusions','twitch_channels','player_meta','lineup_revisions','identity_holds')
VERSION=1


def signature(c):
    # Fingerprint every original field, including private notes and unknown plan fields.
    result={}
    for table in SAVED:
        h=hashlib.sha256()
        columns=[r[1] for r in c.execute(f'PRAGMA table_info({table})')]
        if not columns:raise ValueError(f'Missing table {table}')
        h.update(repr(columns).encode())
        count=0
        for row in c.execute(f'SELECT * FROM {table} ORDER BY rowid'):
            h.update(repr(tuple(row)).encode())
            count+=1
        result[table]=dict(count=count,sha256=h.hexdigest())
    return result


def protected(c):
    """Fingerprint every present user table, including WITHOUT ROWID ledgers.

    The legacy reference migration intentionally writes aliases and references.
    Its inner guard checks SAVED only. Backups and v3 migrations cover the
    extended input set independently and carry no raw names or private notes.
    """
    result={}
    for table in PROTECTED:
        info=list(c.execute(f'PRAGMA table_info({table})'))
        if not info:
            if table in SAVED:
                raise ValueError(f'Missing table {table}')
            continue
        columns=[r[1] for r in info]
        if table=='leagues':
            columns=[k for k in ('league_slug','sync_mode') if k in columns]
        if not columns:
            raise ValueError(f'No preserved fields in {table}')
        def quoted(name):
            return '"'+name.replace('"','""')+'"'
        fields=','.join(map(quoted,columns))
        order=[r[1]for r in sorted(info,key=lambda r:r[5]) if r[5] and r[1] in columns]
        order=','.join(map(quoted,order)) or fields
        h=hashlib.sha256(repr(columns).encode())
        n=0
        for row in c.execute(f'SELECT {fields} FROM {table} ORDER BY {order}'):
            h.update(repr(tuple(row)).encode())
            h.update(b'\\n')
            n+=1
        result[table]=dict(rows=n,sha256=h.hexdigest())
    return result


def verify(c,expected):
    # A migration may introduce empty optional tables. Compare every field
    # present before migration, including an empty pre-existing table.
    actual=protected(c)
    changed=[k for k,v in expected.items() if actual.get(k)!=v]
    if changed:
        raise ValueError('Protected data changed: '+', '.join(changed))
    return actual


def check(c):
    if list(map(tuple,c.execute('PRAGMA integrity_check')))!=[('ok',)]:
        raise ValueError('Database integrity failure')
    return signature(c)


def backup(db=DB,root=APP/'backups'):
    folder=Path(root)/datetime.now(timezone.utc).strftime('r0-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True,exist_ok=False)
    snap=folder/'studio.sqlite'
    with closing(read(db)) as src,closing(sqlite3.connect(snap)) as dest:
        src.backup(dest)
        fingerprint=check(dest)
        extended=protected(dest)
    save(folder/'manifest.json',dict(utc=now(),sha256=digest(snap),tables=fingerprint,protected=extended))
    return folder


def restore(folder,target):
    """Only restore to a fresh path. A running Studio must never lose its WAL."""
    snap=Path(folder)/'studio.sqlite'
    manifest=json.loads((Path(folder)/'manifest.json').read_text(encoding='utf8'))
    if digest(snap)!=manifest['sha256']:raise ValueError('Backup checksum mismatch')
    target=Path(target)
    if any(Path(str(target)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
        raise FileExistsError('Database sidecars already exist')
    with closing(read(snap)) as src:
        if check(src)!=manifest['tables']:raise ValueError('Backup user data mismatch')
        if 'protected' in manifest:verify(src,manifest['protected'])
        with target.open('xb') as f,snap.open('rb') as original:
            while block:=original.read(1024*1024):f.write(block)
    if digest(target)!=manifest['sha256']:raise ValueError('Restore checksum mismatch')
    with closing(read(target)) as dst:
        if check(dst)!=manifest['tables']:raise ValueError('Restored data mismatch')
        if 'protected' in manifest:verify(dst,manifest['protected'])
    return manifest


def norm(name):
    return name.strip().casefold()


def references(c):
    for username, in c.execute('SELECT username FROM shortlists'):
        yield 'shortlist','',username,username,''
    for slug,username in c.execute('SELECT team_slug,username FROM club_contracts'):
        yield 'contract',slug,username,username,slug
    for key,raw in c.execute('SELECT plan_key,plan_json FROM squad_plans'):
        obj=json.loads(raw)
        for slot,username in obj['starters'].items():
            yield 'squad',key,'starter/'+slot,username,''
        for slot,names in obj['backups'].items():
            if not isinstance(names,list):raise ValueError('Invalid backup list')
            for n,username in enumerate(names):
                yield 'squad',key,f'backup/{slot}/{n}',username,''


def schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS studio_migrations(
        name TEXT PRIMARY KEY, version INTEGER NOT NULL, applied_utc TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_aliases(
        vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0), handle TEXT NOT NULL,
        team_slug TEXT NOT NULL, first_seen TEXT, last_seen TEXT, origin TEXT NOT NULL,
        PRIMARY KEY(vpg_user_id,handle,team_slug,origin))""")
    c.execute('CREATE INDEX IF NOT EXISTS studio_match_uid ON player_matches(vpg_user_id,match_date)')
    c.execute('CREATE INDEX IF NOT EXISTS studio_match_handle ON player_matches(username COLLATE NOCASE,vpg_user_id)')
    c.execute('CREATE INDEX IF NOT EXISTS studio_alias_handle ON studio_aliases(handle COLLATE NOCASE)')
    c.execute("""CREATE TABLE IF NOT EXISTS studio_references(
        kind TEXT NOT NULL, owner TEXT NOT NULL, slot TEXT NOT NULL, original_name TEXT NOT NULL,
        vpg_user_id INTEGER CHECK(vpg_user_id>0), state TEXT NOT NULL,
        PRIMARY KEY(kind,owner,slot))""")


def reconcile(c):
    """Keep an existing binding when a handle is renamed or claimed by a new account."""
    for table,team,date in [('player_matches','team_slug','match_date'),('player_meta','active_club_slug','hydrated_utc')]:
        c.execute(f"""INSERT INTO studio_aliases
            SELECT vpg_user_id,trim(username),coalesce({team},''),min({date}),max({date}),?
            FROM {table} WHERE vpg_user_id>0 AND trim(username)!=''
            GROUP BY vpg_user_id,trim(username),coalesce({team},'')
            ON CONFLICT(vpg_user_id,handle,team_slug,origin) DO UPDATE SET
            first_seen=coalesce(min(first_seen,excluded.first_seen),first_seen,excluded.first_seen),
            last_seen=coalesce(max(last_seen,excluded.last_seen),last_seen,excluded.last_seen)
            WHERE excluded.first_seen<first_seen OR excluded.last_seen>last_seen
                OR first_seen IS NULL OR last_seen IS NULL""",(table,))
    ids=defaultdict(set)
    evidence=set()
    for uid,u,club,source in c.execute('SELECT vpg_user_id,handle,team_slug,origin FROM studio_aliases'):
        ids[norm(u)].add(uid)
        if club:evidence.add((uid,norm(club)))
    old={(r[0],r[1],r[2]):r[3:] for r in c.execute('SELECT * FROM studio_references')}
    active=set()
    for kind,owner,slot,u,club in references(c):
        ref=(kind,owner,slot)
        active.add(ref)
        prior=old.get(ref)
        choices=ids[norm(u)]
        if prior and prior[0]==u and prior[1]:
            uid=prior[1]
            state='conflicting_alias' if choices!={uid} else 'linked'
        elif len(choices)==1:
            uid=next(iter(choices))
            if club and (uid,norm(club)) not in evidence:uid,state=None,'club_unconfirmed'
            else:state='linked'
        else:uid,state=None,'ambiguous' if choices else 'missing'
        if not prior or tuple(prior)!=(u,uid,state):
            c.execute('INSERT OR REPLACE INTO studio_references VALUES(?,?,?,?,?,?)',(*ref,u,uid,state))
    c.executemany('DELETE FROM studio_references WHERE kind=? AND owner=? AND slot=?',old.keys()-active)
    return {f'{kind}/{state}':n for kind,state,n in c.execute(
        'SELECT kind,state,count(*) FROM studio_references GROUP BY kind,state')}


def link_saved_data(c,expected=None):
    if not c.in_transaction:raise ValueError('Missing writer transaction')
    before=signature(c)
    if expected is not None and before!=expected:
        raise ValueError('Saved data changed since backup')
    schema(c)
    prev=c.execute("SELECT version FROM studio_migrations WHERE name='references'").fetchone()
    if prev and prev[0]!=VERSION:raise ValueError('Unexpected schema version')
    states=reconcile(c)
    if not prev:c.execute('INSERT INTO studio_migrations VALUES(?,?,?)',('references',VERSION,now()))
    if signature(c)!=before:raise ValueError('Original saved data changed')
    return states


def migrate(c,expected=None):
    if c.in_transaction:raise ValueError('Migration needs its own transaction')
    with c:
        c.execute('BEGIN IMMEDIATE')
        return link_saved_data(c,expected)



if __name__ == '__main__':
    from argparse import ArgumentParser
    parser=ArgumentParser(description='Verify saved data against a Studio online backup')
    parser.add_argument('--db',type=Path,default=DB)
    parser.add_argument('--verify',required=True,type=Path,metavar='BACKUP_FOLDER')
    options=parser.parse_args()
    manifest=json.loads((options.verify/'manifest.json').read_bytes())
    if not manifest.get('protected') or digest(options.verify/'studio.sqlite')!=manifest['sha256']:
        raise SystemExit('A verified extended snapshot is required')
    with closing(read(options.db)) as connection:
        data=verify(connection,manifest['protected'])
        check(connection)
        print(json.dumps({table:v["rows"] for table,v in data.items()},sort_keys=True))

