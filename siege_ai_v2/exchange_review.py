"""Audit every opposite-team control boundary and preserve unproven roles."""
from bisect import bisect_right
from collections import Counter
from math import dist
from .ball_timeline import boundaries_for,travel


def snapshots(at,fps,limit,controls):
    """Only observations up to the requested point. Silence cannot imply retention."""
    result=[]
    for seconds in (2,5,10):
        target=at+round(seconds*fps)
        row=dict(seconds=seconds,team=None,sample=None)
        if target>=limit:row['gap']='View ended'
        else:
            i=next((k for k in range(target,target-int(.35*fps)-1,-1) if k in controls),None)
            if i is None:row['gap']='No nearby control'
            else:row.update(team=controls[i],sample=i)
        result.append(row)
    return result


def pair_events(spans,events,epochs,fps):
    """Match direction and time one-to-one, preserving conflicts as separate review items."""
    pairs={}
    choices={}
    for i,(before,after) in enumerate(zip(spans,spans[1:])):
        if before['team']==after['team']:continue
        a,b=before['last'],after['first']
        if epochs[a]!=epochs[b]:continue
        pairs[i]=(a,b)
        for e in events:
            if e['team']!=after['team'] or e['previous_team']!=before['team']:continue
            u,v=e['first'],e['last']
            if epochs[u]!=epochs[a] or epochs[v]!=epochs[b]:continue
            exact=e.get('before_span')==i and e.get('after_span')==i+1
            if not exact and (abs(u-a)>.55*fps or abs(v-b)>.55*fps):continue
            choices.setdefault(i,[]).append((not exact,abs(u-a)+abs(v-b),e['event']))
    edges=sorted((weak,cost,i,k) for i,items in choices.items() for weak,cost,k in items)
    linked={}
    used=set()
    for weak,cost,i,k in edges:
        if i in linked or k in used:continue
        if sum((w,c)==(weak,cost) and (j==i or m==k) for w,c,j,m in edges)>1:continue
        linked[i]=k
        used.add(k)
    return pairs,linked


def interruptions(detail,spans,epochs,boundaries):
    """A brief opposing touch can be lost when the same side controls on both flanks."""
    fps=detail['fps']
    rows=[]
    for j,(before,after) in enumerate(zip(spans,spans[1:])):
        a,b=before['last'],after['first']
        team=before['team']
        if team!=after['team'] or b-a>fps*3 or epochs[a]!=epochs[b]:continue
        side='HOME' if team=='AWAY' else 'AWAY'
        ticks=[t for t in range(a+1,b) if detail['contacts'][t]==side and detail['ball'][t]]
        if not ticks:continue
        rows.append(dict(first=a,last=b,team=team,opponent=side,contacts=ticks,prior_span=j,
            missing=sum(not detail['ball'][t] for t in range(a+1,b)),
            play=[max(boundaries[epochs[a]-1],a-round(2*fps)),min(boundaries[epochs[b]]-1,b+round(2*fps))]))
    return rows


def audit(detail,ledger):
    n=len(detail['live'])
    fps=detail['fps']
    if (ledger['match_id']!=detail['match_id'] or ledger['fps']!=fps or ledger['start']!=detail['offset']
            or ledger['model']!=detail['model'] or sum(ledger['samples'].values())!=n
            or not ledger['control_key'] or len(detail['ball'])!=n):
        raise ValueError('Different control source')
    boundaries=sorted({0,n}|boundaries_for(detail))
    epochs=[bisect_right(boundaries,i) for i in range(n)]
    spans=ledger['spans']
    controls={}
    for span in spans:
        ticks=span['samples']
        if (not ticks or not 0<=ticks[0]<=ticks[-1]<n or ticks[0]!=span['first'] or ticks[-1]!=span['last'] or
                span['team'] not in ('HOME','AWAY') or epochs[ticks[0]]!=epochs[ticks[-1]]):
            raise ValueError('Broken control span')
        for i in ticks:
            if not 0<=i<n or (controls and i<=next(reversed(controls))) or not detail['live'][i] or i in detail['stationary'] or detail['contacts'][i]!=span['team'] or not detail['ball'][i]:
                raise ValueError('Overlapping observations')
            controls[i]=span['team']
    events={e['event']:e for e in ledger['events']}
    if len(events)!=len(ledger['events']):raise ValueError('Repeated camera change')
    for e in events.values():
        if not 0<=e['first']<e['last']<n or {e['previous_team'],e['team']}!={'HOME','AWAY'}:
            raise ValueError('Invalid change')
    pairs,linked=pair_events(spans,ledger['events'],epochs,fps)
    rows=[]
    nearby={i:count for i,count,_ in detail.get('context',[]) if count is not None}
    def add(a,b,team,k=None,i=None):
        e=events.get(k)
        left=boundaries[epochs[a]-1]
        stop=boundaries[epochs[b]]
        same=epochs[a]==epochs[b]
        held='Separate views' if not same else ('Control boundary only' if e is None else e.get('reason'))
        status='unresolved'
        if same and e is not None and (not held or e.get('sequence')):status='possible change'
        missing=sum(not detail['ball'][t] for t in range(a,b+1))
        if i is not None:
            before=spans[i]['samples']
            after=spans[i+1]['samples']
            arrival=after[0]
            established=after[1] if len(after)>1 else None
        else:
            before=[]
            arrival=established=None
        crowd=[t for t in before if t>=a-fps and nearby.get(t,0)>0]
        touches=[]
        transit=None
        if same and b-a<=fps*3 and i is not None:
            touches=[[t,detail['contacts'][t]] for t in range(a+1,b)
                     if detail['ball'][t] and detail['contacts'][t] in ('HOME','AWAY')]
            first,side=touches[0] if touches else (b,team)
            if side==team and travel(detail['ball'],a,first,fps):
                transit=first
        if not same or b-a>fps*3:context='Interrupted or long gap'
        elif missing:context='Ball partly hidden'
        elif transit and len(crowd)>=2 and crowd[-1]>=a-.35*fps:
            context='Opponent nearby before ball travelled to the other team'
        elif any(detail['contacts'][a+1:b]):context='Intervening contact'
        elif crowd:context='Opponent near the previous controller'
        else:context='Visible path between observations'
        rows.append(dict(first=a,last=b,team=team,previous_team='AWAY' if team=='HOME' else 'HOME',
             event=k,prior_span=i,arrival=arrival,second_contact=established,
             source='both' if k is not None and i is not None else 'camera' if k is not None else 'adjacent',
             status=status,reason=held,context=context,missing=missing,nearby=crowd,
             contacts_between=touches,travel_to=transit,
             play=[max(left,a-round(3*fps)),min(stop-1,b+round(2*fps))] if same and b-a<=fps*3 else None,
             outcomes=snapshots(arrival,fps,stop,controls) if arrival is not None else [],
             decisive_winner=None,loss_responsibility=None))
    for i,(a,b) in pairs.items():add(a,b,spans[i+1]['team'],linked.get(i),i)
    used=set(linked.values())
    for k,e in events.items():
        if k not in used:add(e['first'],e['last'],e['team'],k)
    # A long interval can contain one or more camera proposals. Keep the time bounds
    # distinct and cross-reference evidence without counting another turnover.
    for row in rows:
        if row['source']!='adjacent':continue
        row['overlaps']=[e['event'] for e in events.values() if e['team']==row['team']
                         and row['first']<=e['last'] and e['first']<=row['last']]
    rows.sort(key=lambda r:(r['first'],r['last']))
    return dict(schema=1,match_id=ledger['match_id'],control_key=ledger['control_key'],
                track_key=ledger.get('track_key'),fps=fps,start=ledger['start'],samples=n,
                interruptions=interruptions(detail,spans,epochs,boundaries),
                counts=dict(Counter(r['source'] for r in rows)),episodes=rows,action_eligible=False)



def approach(samples,fps):
    """Separate an opponent stepping in from a carrier running towards a static opponent."""
    if len(samples)<3 or samples[-1][0]-samples[0][0]<.3*fps:return
    t,p,c=samples[0]
    end,q,r=samples[-1]
    near=dist(q,r)
    radius=dist(p,c)
    if radius<.5 or near>4.5:return
    if any(b-a>.36*fps or dist(x,y)>1.1+12*(b-a)/fps or dist(s,u)>1.25+15*(b-a)/fps
           for (a,x,s),(b,y,u) in zip(samples,samples[1:])):return
    direction=[(v-u)/radius for u,v in zip(p,c)]
    step=sum((v-u)*d for u,v,d in zip(p,q,direction))
    carrier=sum((u-v)*d for u,v,d in zip(c,r,direction))
    closure=radius-near
    if closure>=1.8 and step>=1.5 and step>=.5*closure:kind='Opponent moved towards ball'
    elif closure>=1.8 and carrier>=1.5 and step<.75:kind='Ball moved towards opponent'
    elif near<=3.5 and max(dist(x,y) for _,x,y in samples)<=4.5:kind='Stayed close'
    else:return
    return dict(first=t,last=end,samples=[i for i,_,_ in samples],kind=kind,
                distance_before_m=round(radius,2),distance_after_m=round(near,2),
                opponent_step_m=round(step,2),ball_step_m=round(carrier,2))


def pressure(world,ledger,players):
    """Candidate approaches to the controlled ball across all eligible spells, even without losses."""
    from .roster_evidence import unique_members,member_on
    if (ledger['match_id']!=world.summary['match_id'] or ledger['track_key']!=world.summary['track_key']
            or sum(ledger['samples'].values())!=len(world.frames)):raise ValueError('Different pitch source')
    members=unique_members(players)
    fps=ledger['fps']
    signals=[]
    for j,span in enumerate(ledger['spans']):
        prior=span['team']
        side='HOME' if prior=='AWAY' else 'AWAY'
        paths={}
        best={}
        last=None
        for i in span['samples']:
            f=world.frames[i]
            if last is not None and (i-last>.36*fps or any(t in world.cuts for t in range(last+1,i+1))):
                paths.clear()
            last=i
            if (not f.is_live or not f.ball or f.ball.source not in ('both','camera_contact')):
                paths.clear()
                continue
            defenders=f.home_players if side=='HOME' else f.away_players
            counts=Counter(p.track_id for p in defenders)
            next_paths={}
            for p in defenders:
                tid=p.track_id
                if counts[tid]!=1 or p.is_gk:continue
                pos=(p.x_m,p.y_m)
                target=(f.ball.x_m,f.ball.y_m)
                if dist(pos,target)>17:continue
                seq=paths.get(tid,[])
                seq.append((i,pos,target))
                while i-seq[0][0]>1.25*fps:seq.pop(0)
                next_paths[tid]=seq
                if i<span['last']-.5*fps:continue
                for start in range(len(seq)-2):
                    row=approach(seq[start:],fps)
                    if not row:continue
                    controllers={world.frames[t].control_track for t in row['samples'] if world.frames[t].control_track is not None}
                    if len(controllers)>1:continue
                    score=(row['kind']=='Opponent moved towards ball',i,-row['distance_after_m'],len(row['samples']))
                    if tid not in best or score>best[tid][0]:best[tid]=(score,row)
            paths=next_paths
        for tid,(_,row) in best.items():
            actor=world.identities.get(tid)
            uid=None
            if actor and member_on(members,side,actor['vpg_user_id']) and all(
                    i in actor['samples'] for i in range(row['first'],row['last']+1)):
                uid=actor['vpg_user_id']
            row.update(span=j,team=side,track_id=tid,candidate_uid=uid,
                       marker=actor['symbol'] if uid else None)
            signals.append(row)
    return signals


def collection_relation(world,signal,after,fps):
    """Compare tracks locally. Do not merge IDs or infer that pressure caused a loss."""
    start=signal['last']
    if after['team']!=signal['team'] or len(after['samples'])<2:return
    a,b=after['samples'][:2]
    if not start<a<b or b-a>.36*fps or b-start>3*fps:return
    target=world.frames[a].control_track
    if target is None or world.frames[b].control_track!=target:return
    old=signal['track_id']
    paths={}
    for t in range(start,b+1):
        f=world.frames[t]
        if not f.is_live or (t>start and t in world.cuts):return
        members=f.home_players if signal['team']=='HOME' else f.away_players
        paths[t]={p.track_id:p for p in members}
        if len(paths[t])!=len(members):return
    def gap(x,y):return dist((x.x_m,x.y_m),(y.x_m,y.y_m))
    def stable(k,u,v):
        return all(k in paths[t] and (t==u or gap(paths[t-1][k],paths[t][k])<=1+12/fps)
                   for t in range(u,v+1))
    if not stable(target,a,b) or old not in paths[start]:return
    result=dict(samples=[a,b],control_track=target)
    if stable(old,start,b):
        if old==target:return dict(result,kind='Same track at collection')
        near=min(gap(paths[t][old],paths[t][target]) for t in (a,b))
        if near>=5:return dict(result,kind='Separate tracks at collection',distance_m=round(near,2))
        return
    # A radar marker can vanish beneath the ball. Require a single consecutive
    # switch, unique in both directions, with observations continuing to collection.
    split=next((t for t in range(start+1,a+1) if old not in paths[t]),None)
    if split is None or not stable(old,start,split-1) or not stable(target,split,b):return
    if any(target in paths[t] for t in range(start,split)) or any(old in paths[t] for t in range(split,b+1)):return
    x,y=paths[split-1][old],paths[split][target]
    if x.source!='radar' or y.source!='camera_foot' or gap(x,y)>1.5:return
    if any(gap(p,y)<=1+12/fps for k,p in paths[split-1].items() if k!=old):return
    if any(gap(p,x)<=1+12/fps for k,p in paths[split].items() if k!=target):return
    return dict(result,kind='Possible radar to camera continuation',switch=split,distance_m=round(gap(x,y),2))


def attach_pressure(review,world,ledger,players,detail=None):
    if (review['control_key']!=ledger['control_key'] or review['track_key']!=ledger['track_key']
            or review['match_id']!=ledger['match_id']):raise ValueError('Different investigation revision')
    signals=pressure(world,ledger,players)
    review['approaches']=signals
    review['approach_counts']=dict(Counter(p['kind'] for p in signals))
    for row in review['episodes']:
        if row['prior_span'] is None:continue
        row['approaches']=[i for i,p in enumerate(signals) if p['span']==row['prior_span']]
        for i in row['approaches']:
            signals[i]['collection']=collection_relation(world,signals[i],ledger['spans'][row['prior_span']+1],ledger['fps'])
    if detail is not None:
        from .collection_trace import attach_traces
        attach_traces(review,world,ledger,players,detail)

