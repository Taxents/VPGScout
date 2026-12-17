"""Upgrade an existing reviewed window only if preserved observations reproduce it."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from .baseline import DB,LAB,read,save,now,digest
from .bind_window import bind
from .preservation import backup,restore,check
from .scheduling import CURRENT_WINDOW


def upgrade(c,source,expected,commit):
    c.row_factory=sqlite3.Row
    mid=source['mid']
    with c:
        c.execute('BEGIN IMMEDIATE')
        if check(c)!=expected:
            raise ValueError('Saved data changed')
        original=c.execute("""SELECT * FROM match_windows WHERE match_id=? AND vod_id=?""",
                           (mid,source['vod'])).fetchone()
        if not original:
            raise ValueError('No previous window')
        if c.execute("SELECT 1 FROM vod_processing_queue WHERE status='PROCESSING'").fetchone():
            raise ValueError('Worker active')
        evidence=json.loads(original['evidence'])
        replay=bind(c,source,(original['home_tag'],original['away_tag']))
        if any(evidence.get(k)!=replay[k] for k in ('window','source_utc','vod','mid')):
            raise ValueError('Cannot reproduce previous window')
        if 'revision' in evidence and evidence['revision']!=replay['revision']:
            raise ValueError('Fixture changed since review')
        if 'revision' not in evidence:
            evidence['revision']=replay['revision']
            c.execute("UPDATE match_windows SET evidence=? WHERE match_id=? AND vod_id=?",
                      (json.dumps(evidence),mid,source['vod']))
        if not c.execute(f"""SELECT 1 FROM match_windows w JOIN vod_processing_queue q USING(match_id)
                          WHERE w.match_id=? AND {CURRENT_WINDOW}""",(mid,)).fetchone():
            raise ValueError('Stale window')
        if not commit:
            c.rollback()
        return evidence


def deploy(path):
    source=json.loads(path.read_text(encoding='utf8'))
    folder=backup()
    with tempfile.TemporaryDirectory() as temp:
        target=Path(temp)/'trial.sqlite'
        expected=restore(folder,target)['tables']
        with closing(sqlite3.connect(target)) as c:
            trial=upgrade(c,source,expected,True)
            n=c.total_changes
            if upgrade(c,source,expected,True)!=trial or c.total_changes!=n:
                raise ValueError('Repeat changed review')
        restore(folder,Path(temp)/'rollback.sqlite')
    with closing(sqlite3.connect(DB)) as c:
        if upgrade(c,source,expected,False)!=trial:
            raise ValueError('Rehearsal mismatch')
        upgrade(c,source,expected,True)
    with closing(read()) as c:
        if check(c)!=expected:
            raise ValueError('Readback failed')
    return dict(utc=now(),source=digest(path),backup=folder.name,window=trial)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    args=parser.parse_args()
    save(LAB/'window-upgrade.json',deploy(args.source))
