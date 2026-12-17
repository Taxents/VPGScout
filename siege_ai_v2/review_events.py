"""Shadow team transitions. Drafts remain outside official player and club statistics."""
import math,json,collections,itertools
from .review_store import Store
from .baseline import LAB,save,read

def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])

def follow(rows):
    # Compute support on both sides of each candidate. Camera pixels never imply metres.
    for direction in (1,-1):
        previous=None
        for r in rows[::direction]:
            r[direction]=[]
            for b in r.get('balls',[]):
                score=0
                if previous and abs(previous['s']-r['s'])<.35:
                    for p,s in zip(previous.get('balls',[]),previous[direction]):
                        d=distance(b,p)
                        if d<=78:
                            score=max(score,min(25,s*.66+7+p[3]*.5-d*.16))
                r[direction].append(score)
            previous=r
    for r in rows:
        possible=sorted(((b[3]+a+c,b) for a,c,b in zip(r.pop(1),r.pop(-1),r.get('balls',[]))),reverse=True)
        if not possible or possible[0][0]<21 or (len(possible)>1 and possible[0][0]-possible[1][0]<5):
            continue
        score,b=possible[0]
        r['point']=b[:2]
        r['support']=round(score,2)
        feet=sorted((distance(b,p),p) for p in r['players'] if b[1]>=p[1]-13)
        if not feet or feet[0][0]>20:continue
        d,p=feet[0]
        if len(feet)>1 and feet[1][0]-d<5:continue
        r['kit']=p[2]
        r['feet']=p[:2]

def changes(rows,period):
    follow(rows)
    spans=[]
    prev=None
    segment=0
    for r in rows:
        if not r['live']:
            segment+=1
            prev=None
            continue
        if 'kit' not in r:continue
        if prev and prev['kit']==r['kit'] and r['s']-prev['end']<.38 and distance(r['feet'],prev['feet'])<58:
            prev.update(end=r['s'],feet=r['feet'],n=prev['n']+1)
        else:
            prev=dict(kit=r['kit'],segment=segment,start=r['s'],end=r['s'],n=1,feet=r['feet'],first=r['feet'])
            spans.append(prev)
    settled=[x for x in spans if x['n']>=2 and x['end']-x['start']>=.15]
    events=[]
    for a,b in zip(settled,settled[1:]):
        dt=b['start']-a['end']
        if (a['segment']!=b['segment'] or a['kit']==b['kit'] or dt>1.8
                or distance(a['feet'],b['first'])>60+dt*240):continue
        events.append(dict(id=f"P{period}-{round(b['start']*1000)}",period=period,s=b['start'],
            previous_s=a['end'],before=a['kit'],after=b['kit'],contacts=[a['n'],b['n']],
            start_xy=a['feet'],end_xy=b['first'],state='pending',winner=None,loser=None))
    return events,dict(frames=len(rows),live=sum(r['live'] for r in rows),ball_tracks=sum('point' in r for r in rows),
                       candidate_contacts=sum('kit' in r for r in rows),spans=len(settled))

def marker_changes(rows,period):
    """Propose review windows, never automatic credit, from sustained HUD changes."""
    spans=[]
    segment=0
    for r in rows:
        if not r['live']:
            segment+=1
            continue
        if len(r.get('markers',[]))!=1:continue
        p=r['markers'][0]
        t=r['s']
        support=any(distance(b,p)<30 and b[3]>=3 for b in r['balls'])
        if (spans and spans[-1]['kit']==p[2] and spans[-1]['segment']==segment
                and t-spans[-1]['end']<.5 and distance(spans[-1]['last'],p)<125):
            g=spans[-1]
            g.update(end=t,last=p[:2],n=g['n']+1,hits=g['hits']+int(support))
        else:
            spans.append(dict(kit=p[2],start=t,end=t,n=1,first=p[:2],last=p[:2],segment=segment,hits=int(support)))
    accepted=[x for x in spans if x['n']>=4 and x['end']-x['start']>=.49]
    for a,b in zip(accepted,accepted[1:]):
        if a['segment']!=b['segment'] or a['kit']==b['kit'] or b['start']-a['end']>2:continue
        yield dict(id=f"M{period}-{round(b['start']*1000)}",period=period,s=b['start'],
            previous_s=a['end'],before=a['kit'],after=b['kit'],contacts=[a['n'],b['n']],
            start_xy=a['last'],end_xy=b['first'],state='pending',winner=None,loser=None,
            ball_support=[a['hits'],b['hits']],method='marker')

def generate(store,run):
    groups=itertools.groupby(store.observations(run),key=lambda r:r['period'])
    info={'run':run,'events':[],'periods':[]}
    for period,rows in groups:
        rows=list(rows)
        events,stats=changes(rows,period)
        # Retain geometry-only results as a diagnostic after false positives on set pieces.
        stats['geometry_candidates']=events
        events=list(marker_changes(rows,period))
        info['periods'].append(stats)
        info['events'].extend(events)
    return info

if __name__=='__main__':
    s=Store()
    run=json.loads((LAB/'observation-6.json').read_text())['run']
    report=generate(s,run)
    print(report['periods'],len(report['events']))
    print([(x['period'],round(x['s'],1),x['before'],x['contacts']) for x in report['events']][:32])
    save(LAB/'drafts.json',report)
    s.close()
