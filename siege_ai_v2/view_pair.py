"""Fixture-scoped clock alignment. No player or event claims from clock agreement."""
from statistics import median
from math import isfinite
from .windows import evaluate


def period_offsets(primary,alternate):
    """Match advancing OCR clocks only. Ignore stopped clocks and halftime."""
    def advancing(rows):
        out=[]
        for a,b in zip(rows,rows[1:]):
            dt=b[0]-a[0]
            if not 0<dt<=10:continue
            slope=(b[1]-a[1])/dt
            if 6.8<=slope<=8.2:out.append((a[0],a[1],b[0],b[1]))
        return out
    a,b=advancing(primary),advancing(alternate)
    periods=[]
    for lo,hi in ((0,2700),(2700,5400)):
        votes=[]
        for t,k,_,_ in a:
            if not lo<k<hi:continue
            candidates=[u+(k-c)*(v-u)/(d-c) for u,c,v,d in b if c<=k<d]
            if len(candidates)==1:votes.append((t,candidates[0]-t))
        if len(votes)<15:raise ValueError('Insufficient shared clock')
        delta=median(d for t,d in votes)
        kept=[(t,d) for t,d in votes if abs(d-delta)<=.35]
        if len(kept)<.8*len(votes) or kept[-1][0]-kept[0][0]<240:
            raise ValueError('Clock offset unstable')
        periods.append(dict(start=kept[0][0],end=kept[-1][0],delta=round(median(d for t,d in kept),4),
                            support=len(kept),votes=len(votes),anchors=[t for t,d in kept]))
    if periods[0]['end']>=periods[1]['start']:raise ValueError('Periods overlap')
    return periods


def paired_time(periods,t):
    for p in periods:
        if p['start']<=t<=p['end'] and min(abs(t-k) for k in p['anchors'])<=8:
            return t+p['delta']


def verify(fixture,roster,views):
    mid=fixture['match_id']
    if fixture['status']!='complete' or fixture['is_forfeit'] or len(views)!=2:
        raise ValueError('Expected two views of a played fixture')
    if len(roster)!=22 or len({p['uid'] for p in roster})!=22 or any(p['uid']<=0 for p in roster):
        raise ValueError('Ambiguous lineup')
    sides={p['uid']:p['side'] for p in roster}
    if any(list(sides.values()).count(s)!=11 for s in (0,1)):raise ValueError('Incomplete teams')
    selected=[]
    for source,record in views:
        if not (source['mid']==record['mid']==mid and source['vod']==record['vod']
                and source['vod'].isdigit() and record.get('lobby')):
            raise ValueError('Wrong source or no lobby')
        lobby=record['lobby']
        side=lobby['side']
        if side not in (0,1):raise ValueError('Invalid side')
        slots=lobby['slots']
        if len(slots)!=11 or len({p['role'] for p in slots})!=11:raise ValueError('Incomplete positions')
        ids=set()
        for p in slots:
            if not p['uid']:continue
            times=sorted(set(p['exact_times']))
            if (p['exact_reads']<2 or p['handle_source'] not in ('vpg','xbox','psn','origin')
                or sides.get(p['uid'])!=side or p['uid'] in ids or len(times)<2 or times[-1]-times[0]<2
                or any(t not in lobby['times'] or not 0<=record['start']-t<=150 for t in times)):
                raise ValueError('Unbound lineup identity')
            ids.add(p['uid'])
        if len(ids)<4:raise ValueError('Few exact reads')
        rows=source['anchors']
        if any(not isfinite(t) or t<0 for t,*_ in rows) or any(b[0]<=a[0] for a,b in zip(rows,rows[1:])):
            raise ValueError('Invalid sample order')
        windows=[w for w in evaluate(rows,fixture,step=source['step']) if
                 not set(w['missing'])-{'teams'} and 0<=w['start']-record['start']<=45]
        if len(windows)!=1:raise ValueError('No unique complete match after lobby')
        w=windows[0]
        tags=w['tags']
        anchors=[r for r in rows if w['start']<=r[0]<=w['end'] and list(r[2:4])==tags]
        if len(anchors)<60 or not all(tags) or tags[0]==tags[1]:raise ValueError('Weak scoreboard evidence')
        selected.append(dict(vod=source['vod'],side=side,exact=len(ids),window=w,anchors=anchors))
    x,y=selected
    if x['vod']==y['vod'] or x['side']==y['side'] or x['window']['tags']!=y['window']['tags']:
        raise ValueError('Need distinct opposing sources with matching tags')
    periods=period_offsets(x.pop('anchors'),y.pop('anchors'))
    changes=[s['window']['changes'] for s in selected]
    if len(changes[0])!=fixture['home_score']+fixture['away_score']:raise ValueError('Missing score progression')
    for a,b in zip(*changes,strict=True):
        t=a['timestamp_s']
        p=min(periods,key=lambda p:min(abs(t-u) for u in p['anchors']))
        if a['score']!=b['score'] or abs(t+p['delta']-b['timestamp_s'])>8:
            raise ValueError('Goals do not line up')
    revision={k:fixture[k] for k in ('kickoff_utc','league_slug','home_team','away_team','home_score','away_score')}
    return dict(mid=mid,revision=revision,views=selected,periods=periods,analysis_eligible=False)

