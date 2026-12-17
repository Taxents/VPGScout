"""Rehearse additive migration, repair and rollback using disposable database copies."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import tempfile

from .baseline import DB,LAB,read,save,digest
from .inventory import report
from .lineups import hydrate
from .preservation import backup,restore,migrate,check


def summary(inv):
    return {k:v for k,v in inv.items() if k not in ('utc','leagues','fixtures')}


def seed(folder):
    for path in sorted(folder.glob('*.json')):
        obj=json.loads(path.read_text(encoding='utf8'))
        mid=int(path.stem)
        if mid!=obj['meta']['id']:raise ValueError('Mismatched fixture source')
        yield mid,obj


def exercise(db,manifest,folder):
    with closing(sqlite3.connect(db,timeout=10)) as c:
        c.row_factory=sqlite3.Row
        before=migrate(c,manifest['tables'])
        stored={}
        for mid,obj in seed(folder):
            hydrate(c,mid,lambda path:obj['players'] if path.endswith('/data/') else obj['meta'])
            row=c.execute('SELECT state,detail FROM lineup_health WHERE match_id=?',(mid,)).fetchone()
            if row is None:raise ValueError(f'No fixture for {mid}')
            stored[mid]=list(row)
            with c:
                c.execute("""INSERT INTO lineup_checks VALUES(?,?) ON CONFLICT(match_id)
                    DO UPDATE SET checked_utc=max(checked_utc,excluded.checked_utc)""",(mid,obj['time']))
        after=migrate(c,manifest['tables'])
        if check(c)!=manifest['tables']:raise ValueError('Protected data changed')
        revisions=c.execute('SELECT count(*) FROM lineup_revisions').fetchone()[0]
        return dict(initial=before,references=after,revisions=revisions,source_results=stored)


def rehearse(db=DB,inputs=LAB/'r0-sources'):
    if not any(inputs.glob('*.json')):raise ValueError('No frozen development fixtures')
    folder=backup(db)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/'trial.sqlite'
        manifest=restore(folder,target)
        prior=report(target)
        first=exercise(target,manifest,inputs)
        trial=report(target)
        repeat=exercise(target,manifest,inputs)
        repeated=report(target)
        if (first['references']!=repeat['references'] or first['revisions']!=repeat['revisions']
            or summary(trial)!=summary(repeated)):raise ValueError('Second run changed results')
        if (prior['fixtures'].keys()!=trial['fixtures'].keys() or trial['issues']
            or prior['lineups']['strict']>trial['lineups']['strict']):raise ValueError('Fixture reconciliation failed')
        rolled=Path(tmp)/'rollback.sqlite'
        restore(folder,rolled)
        if summary(prior)!=summary(report(rolled)) or digest(rolled)!=manifest['sha256']:
            raise ValueError('Rollback failed')
        return dict(backup=folder.name,protected=manifest['tables'],before=summary(prior),
                    preview=summary(trial),**first,rollback='identical',second_pass='stable')


if __name__=='__main__':
    result=rehearse()
    save(LAB/'preservation.json',result)
    print(result['backup'],result['references'],result['second_pass'],result['rollback'])
    print(result['before']['lineups'],result['preview']['lineups'])
    print(Counter(tuple(v) for v in result['source_results'].values()))

