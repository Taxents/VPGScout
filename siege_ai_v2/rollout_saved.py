"""Apply a bounded, previously captured public sample only after restore and replay checks."""
from contextlib import closing
from pathlib import Path
import argparse
import sqlite3
import tempfile

from .baseline import DB,LAB,read,save
from .inventory import inventory,report
from .lineups import FIXTURE_SQL,store_response,stage,placeholder_updates
from .preservation import backup,restore,check,link_saved_data
from .check_preservation import seed,summary


def apply(c,observations,manifest,expected=None):
    if c.in_transaction:raise ValueError('Busy transaction')
    with c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT count(*) FROM vod_processing_queue WHERE status='PROCESSING'").fetchone()[0]:
            raise RuntimeError('Active analysis job')
        before=inventory(c)
        refs=link_saved_data(c,manifest['tables'])
        changes={}
        for mid,obj in observations:
            if mid not in before['fixtures']:raise ValueError(f'Ineligible fixture {mid}')
            checked=c.execute("SELECT checked_utc FROM lineup_health WHERE match_id=?",(mid,)).fetchone()
            if checked and checked[0]>=obj['time']:
                # Reconsider the same captured revision only after the placeholder repair became available.
                if checked[0]!=obj['time']:continue
                fixture=c.execute(FIXTURE_SQL,(mid,)).fetchone()
                state,rows=stage(mid,fixture,obj['meta'],obj['players'])
                if state!='complete' or not placeholder_updates(c,mid,rows):continue
            if before['fixtures'][mid]['lineup']=='strict':continue
            fixture=c.execute(FIXTURE_SQL,(mid,)).fetchone()
            store_response(c,mid,fixture,obj['meta'],obj['players'],obj['time'])
            state,detail=c.execute('SELECT state,detail FROM lineup_health WHERE match_id=?',(mid,)).fetchone()
            if state not in ('complete','partial','empty','identity_conflict'):
                raise ValueError(f'Unexpected revision for {mid}: {state}')
            c.execute("""INSERT INTO lineup_checks VALUES(?,?) ON CONFLICT(match_id)
                DO UPDATE SET checked_utc=max(checked_utc,excluded.checked_utc)""",(mid,obj['time']))
            changes[mid]=(state,detail)
        linked=link_saved_data(c,manifest['tables'])
        after=inventory(c)
        if after['issues'] or before['fixtures'].keys()!=after['fixtures'].keys():
            raise ValueError('Queue or fixture mismatch')
        for mid,prior in before['fixtures'].items():
            current=after['fixtures'][mid]
            if prior['rows']>current['rows'] or prior['jobs']!=current['jobs']:
                raise ValueError('Regressed lineup or changed queue')
        if check(c)!=manifest['tables']:raise ValueError('Changed saved records')
        result=dict(before=summary(before),after=summary(after),initial=refs,references=linked,changes=changes)
        if expected is not None and expected!=result:raise ValueError('Database changed since rehearsal')
        return result


def deploy(db,inputs,commit=False):
    observations=list(seed(inputs))
    if not observations:raise ValueError('No inputs')
    folder=backup(db)
    with tempfile.TemporaryDirectory() as temp:
        trial=Path(temp)/'trial.sqlite'
        manifest=restore(folder,trial)
        with closing(sqlite3.connect(trial)) as c:
            c.row_factory=sqlite3.Row
            preview=apply(c,observations,manifest)
            repeat=apply(c,observations,manifest)
            if repeat['changes'] or preview['after']!=repeat['after'] or preview['references']!=repeat['references']:
                raise ValueError('Non-idempotent migration')
        rolled=Path(temp)/'rollback.sqlite'
        restore(folder,rolled)
        if summary(report(rolled))!=preview['before']:raise ValueError('Rollback failed')
    if commit:
        with closing(sqlite3.connect(db,timeout=10)) as c:
            c.row_factory=sqlite3.Row
            apply(c,observations,manifest,preview)
    return dict(backup=folder.name,protected=manifest['tables'],applied=commit,
                restore='identical',second_pass='stable',**preview)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    result=deploy(DB,LAB/'r0-sources',args.apply)
    save(LAB/('r0-applied.json' if args.apply else 'r0-preview.json'),result)
    print(result['applied'],result['backup'],result['references'],result['after']['lineups'])

