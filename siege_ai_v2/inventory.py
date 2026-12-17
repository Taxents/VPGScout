"""One read-only disposition per eligible match. Never equate a queue row with coverage."""
from collections import Counter, defaultdict
from contextlib import closing
from .baseline import DB, ELIGIBLE, LAB, read, save, now
import json


def lineup(row):
    if not row['n']:
        return 'missing'
    if row['n']>22:
        return 'extra_appearances'
    if row['ids']!=row['n']:
        return 'invalid_or_duplicate_id'
    if row['h']+row['a']!=row['n']:
        return 'team_mismatch'
    if max(row['h'],row['a'])>11:
        return 'unbalanced'
    if min(row['h'],row['a'])==0:
        return 'one_side'
    return 'strict' if row['n']==22 else 'partial'


def evidence_state(raw):
    try:
        cov=json.loads(raw or '{}')
    except (ValueError,TypeError):
        return 'invalid'
    if not isinstance(cov,dict) or not cov.get('checks'):
        return 'legacy'
    checks=cov['checks']
    if (cov.get('verified') is True and isinstance(checks,dict)
            and all(checks.get(k) is True for k in ('clock','teams','score','players','ball','control'))
            and all(v is True for v in checks.values())):
        return 'coverage_passed'
    return 'review'


def inventory(c):
    # Caller holds a read transaction for a consistent snapshot during background sync.
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    def rows(t,cols):
        return c.execute(f'SELECT {cols} FROM {t}') if t in tables else ()
    windows=Counter(r[0] for r in rows('match_windows','match_id'))
    health={r[0]:r[1:] for r in rows('lineup_health','match_id,state,checked_utc,detail')}
    queue=defaultdict(list)
    for r in rows('vod_processing_queue','match_id,league_slug,home_team,away_team,score_str,kickoff_utc,status'):
        queue[r[0]].append(tuple(r[1:]))
    meta={}
    by_match=defaultdict(list)
    has_cov=any(r[1]=='coverage_json' for r in c.execute('PRAGMA table_info(vod_runs_meta)'))
    for run,mid,raw in rows('vod_runs_meta','run_id,match_id,'+('coverage_json' if has_cov else 'NULL')):
        meta[run]=dict(match_id=mid,state=evidence_state(raw))
        by_match[mid].append(run)
    for table,key in (('vod_runs','sources'),('vod_club_motifs','club_rows'),('vod_player_stats','player_rows')):
        for run,n in (c.execute(f'SELECT run_id,count(*) FROM {table} GROUP BY run_id') if table in tables else ()):
            meta.setdefault(run,dict(state='no_metadata',match_id=None))[key]=n
    records={}
    counts=Counter()
    leagues=defaultdict(Counter)
    issues=defaultdict(list)
    for r in c.execute(f'SELECT * FROM ({ELIGIBLE}) ORDER BY league_slug,match_id'):
        mid=r['match_id']
        state=lineup(r)
        counts[state]+=1
        leagues[r['league_slug']][state]+=1
        expected=(r['league_slug'],r['home_team'],r['away_team'],f"{r['home_score']}-{r['away_score']}",r['kickoff_utc'])
        jobs=queue.get(mid,[])
        if not jobs:issues['no_job'].append(mid)
        elif len(jobs)>1:issues['duplicate_jobs'].append(mid)
        elif jobs[0][:5]!=expected:issues['revision_mismatch'].append(mid)
        if bool(r['data_synced'])!=(state=='strict'):issues['sync_flag_mismatch'].append(mid)
        check,when,detail=health.get(mid,('unchecked',None,None))
        records[mid]=dict(league=r['league_slug'],lineup=state,rows=r['n'],unique_ids=r['ids'],
                          home=r['h'],away=r['a'],last_result=check,checked_utc=when,detail=detail,
                          jobs=[job[-1] for job in jobs],windows=windows[mid],runs=by_match.get(mid,[]))
    outside=Counter()
    for mid,jobs in queue.items():
        if mid in records:continue
        for job in jobs:
            outside[job[-1]]+=1
            if job[-1] in ('QUEUED','PROCESSING','WAITING_VOD'):issues['active_ineligible'].append(mid)
    return dict(utc=now(),eligible=len(records),lineups=counts,leagues=dict(leagues),
                with_windows=sum(bool(r['windows']) for r in records.values()),
                outside_scope=outside,issues=dict(issues),runs=meta,fixtures=records)


def report(db=DB, target=None):
    with closing(read(db)) as c:
        c.execute('BEGIN')
        result=inventory(c)
    if target:save(target,result)
    return result


if __name__=='__main__':
    result=report(DB,LAB/'fixture-inventory.json')
    print({k:v for k,v in result.items() if k not in ('fixtures','leagues')})

