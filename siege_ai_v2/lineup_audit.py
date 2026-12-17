"""Stratified public fixture sample. Stores only match and game data in the shadow workspace."""
import collections, json, sqlite3, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from .baseline import ROOT, LAB, read, ELIGIBLE, now, save

META='id datetime home_score away_score season status home_name away_name home_id away_id home_slug away_slug home_reported away_reported home_formation away_formation league_slug is_forfeit forfeit'.split()
PLAYER='match_id username user_id team_id team_name position position_idx match_rating goals assists shots passes_made tackles_made interceptions possession_won saves clean_sheet red_card'.split()

def choose(c):
    groups=collections.defaultdict(lambda:collections.defaultdict(list))
    for f in c.execute(f"SELECT * FROM ({ELIGIBLE}) ORDER BY kickoff_utc DESC,match_id"):
        quality='missing' if not f['n'] else ('strict' if f['ids']==f['n']==22 and f['h']==f['a']==11 else 'partial')
        groups[f['league_slug']][quality].append(f['match_id'])
    for league,g in sorted(groups.items()):
        selected=[]
        for key,num in [('missing',5),('partial',3),('strict',2)]:
            selected.extend((mid,league,key) for mid in g[key][:num])
        seen={x[0] for x in selected}
        selected.extend((mid,league,key) for key in g for mid in g[key] if mid not in seen)
        yield from selected[:10]

def request(path):
    req=urllib.request.Request('https://api.virtualprogaming.com/public/'+path,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
    for attempt in range(3):
        time.sleep(.28)
        try:
            with urllib.request.urlopen(req,timeout=12) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code==429:
                raise RuntimeError("Rate limited. Resume later.")
            if e.code<500:raise
        except (OSError,ValueError):
            if attempt==2:raise
        time.sleep(2**attempt)
    raise RuntimeError('unavailable')

def fetch(item):
    mid,league,key=item
    path=LAB/'sample'/f'{mid}.json'
    if path.exists():return
    try:
        m=request(f'matches/{mid}/')
        data=request(f'matches/{mid}/data/')
        if isinstance(data,dict):
            data=next((data[k] for k in ('data','players','results') if k in data),None)
        if not isinstance(m,dict) or not isinstance(data,list):raise ValueError('bad schema')
        save(path,dict(time=now(),league=league,local=key,meta={k:m[k] for k in META if k in m},
                        players=[{k:p[k] for k in PLAYER if k in p} for p in data if isinstance(p,dict)]))
    except (OSError,ValueError) as e:
        print(mid,type(e).__name__,getattr(e,'code',None),flush=True)

def classify(r):
    meta,players=r['meta'],r['players']
    ids=[p.get('user_id') for p in players]
    if not players:return 'empty'
    if any(p.get('match_id')!=meta['id'] for p in players):return 'wrong_match'
    if any(not uid or uid<0 for uid in ids):return 'missing_id'
    if len(set(ids))!=len(ids):return 'duplicate_id'
    counts=collections.Counter(p.get('team_id') for p in players)
    if any(k not in (meta['home_id'],meta['away_id']) for k in counts):return 'unknown_club'
    if len(counts)==1:return 'one_side'
    if sorted(counts.values())!=[11,11]:return 'partial_sides'
    return 'strict'

def report():
    db=read()
    secondary=read(ROOT/'fc27_cv_analytics/db/vpg_intelligence.sqlite')
    rows=[]
    for mid,league,key in choose(db):
        path=LAB/'sample'/f'{mid}.json'
        row=dict(mid=mid,league=league,local=key)
        if path.exists():
            r=json.loads(path.read_text(encoding='utf8'))
            row['remote']=classify(r)
            row['players']=len(r['players'])
            ids={p.get('user_id') for p in r['players']}
            for name,c in [('studio',db),('legacy',secondary)]:
                existing={p[0] for p in c.execute("SELECT vpg_user_id FROM player_matches WHERE match_id=?",(mid,))}
                row[name]=len(existing)
                row[name+'_overlap']=len(ids & existing)
        else:row['remote']='network_error'
        rows.append(row)
    db.close()
    secondary.close()
    summary=dict(collections.Counter(r['local']+' / '+r['remote'] for r in rows))
    save(LAB/'sample-audit.json',dict(utc=now(),summary=summary,fixtures=rows))
    print(summary)

if __name__=='__main__':
    (LAB/'sample').mkdir(parents=True,exist_ok=True)
    c=read()
    sample=list(choose(c))
    c.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i,_ in enumerate(pool.map(fetch,sample),1):
            if i%20==0:print(i,flush=True)
    report()
