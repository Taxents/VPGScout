"""Resumable read-only capture of public match evidence. Never hold the database during I/O."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
from urllib.error import HTTPError

from .baseline import LAB, now, read, save
from .fixtures import pending_lineups
from .lineup_audit import META, PLAYER, request
from .lineups import FIXTURE_SQL, stage, player_list

ROOT = LAB/'backfill'
IMPORTABLE = {'complete', 'partial', 'empty', 'identity_conflict'}


def candidates(c, root, limit):
    due = pending_lineups(c, datetime.now(timezone.utc), 1000000)
    out = []
    for mid, in due:
        if len(out) >= limit:
            break
        if any((root/group/f'{mid}.json').exists() for group in ('ready','review')):
            continue
        fixture = c.execute(FIXTURE_SQL, (mid,)).fetchone()
        if fixture and c.execute("SELECT 1 FROM leagues WHERE league_slug=? AND sync_mode='full_vod'",
                                 (fixture[0],)).fetchone():
            out.append((mid, tuple(fixture)))
    return out


def capture(mid, fixture, get):
    meta = get(f'matches/{mid}/')
    if not isinstance(meta, dict) or meta.get('id') != mid:
        raise ValueError('Unexpected match')
    data = player_list(get(f'matches/{mid}/data/'))
    if not isinstance(data,list) or any(not isinstance(p,dict) for p in data):
        raise ValueError('Malformed data')
    def fields(item, keys):
        return {k:item[k] for k in keys if k in item and isinstance(item[k],(int,float,str,type(None)))}
    evidence = dict(time=now(), meta=fields(meta,META), players=[fields(p,PLAYER) for p in data])
    state, _ = stage(mid,fixture,evidence['meta'],evidence['players'])
    return state,evidence


def run(items, root, get=request):
    for group in ('ready','review'):
        (root/group).mkdir(parents=True,exist_ok=True)
    stats = Counter()
    failures = 0
    for mid,fixture in items:
        try:
            state, evidence = capture(mid,fixture,get)
        except (OSError,ValueError,TypeError,OverflowError,AttributeError,RuntimeError) as err:
            failures += 1
            stats[type(err).__name__] += 1
            print(mid, type(err).__name__, getattr(err,'code',None),flush=True)
            if failures >= 3 or isinstance(err,RuntimeError) or (
                    isinstance(err,HTTPError) and err.code in (401,403,429)):
                break
            continue
        failures = 0
        group = 'ready' if state in IMPORTABLE else 'review'
        save(root/group/f'{mid}.json',dict(evidence,state=state))
        stats[state] += 1
        if sum(stats.values())%25 == 0:
            print(now(),dict(stats),flush=True)
    return dict(stats)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit',type=int,default=100)
    args = parser.parse_args()
    with closing(read()) as conn:
        work = candidates(conn,ROOT,args.limit)
    print('Selected',len(work),flush=True)
    print(json.dumps(run(work,ROOT)))
