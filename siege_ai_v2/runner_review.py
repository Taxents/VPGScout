"""Observed relationships around goalward runs. No marking or action credit."""
from collections import Counter, defaultdict
from math import dist


def closing(runner, defender):
    """Split the change in distance exactly between the two recorded paths."""
    value=0.
    for a,b,p,q in zip(runner,runner[1:],defender,defender[1:]):
        denominator=dist(a,p)+dist(b,q)
        if denominator:
            value+=sum((q[j]-p[j])*(a[j]-p[j]+b[j]-q[j]) for j in (0,1))/denominator
    return value


def rank(row,target):
    return sorted((dist(target,p),k) for k,p in row.items())


def path(rows,k,fps):
    points=[]
    for row in rows:
        p=row.get(k)
        if p is None or (points and dist(points[-1],p)>1.1+12/fps):return
        if any(dist(p,q)<1.9 for j,q in row.items() if j!=k):return
        points.append(p)
    return points


def evaluate(attack,defence,tid,sign,fps):
    runner=path(attack,tid,fps)
    if not runner:return
    gain=sign*(runner[-1][0]-runner[0][0])
    if gain<4 or sign*(runner[-1][0]-52.5)<0:return
    start=rank(defence[0],runner[0])
    end=rank(defence[-1],runner[-1])
    if start[0][0]>7 or min(start[1][0]-start[0][0],end[1][0]-end[0][0])<1.2:return
    first,last=start[0][1],end[0][1]
    if (rank(defence[1],runner[1])[0][1]!=first or rank(defence[-2],runner[-2])[0][1]!=last):return
    original=path(defence,first,fps)
    final=path(defence,last,fps)
    if not original or not final:return
    gaps=[dist(a,b) for a,b in zip(runner,original)]
    new=[dist(a,b) for a,b in zip(runner,final)]
    step=closing(runner,final)
    if first==last:
        if any(rank(row,p)[0][1]!=first for row,p in zip(defence,runner)):return
        if max(gaps)<=5.5 and sign*(original[-1][0]-original[0][0])>=3:
            kind='Stayed with runner'
        elif min(gaps[-2:])>=6 and min(gaps[-2:])-max(gaps[:2])>=2.5:
            runner_step=gaps[0]-gaps[-1]-step
            if runner_step<step-1.5:kind='Runner opened gap'
            elif step<runner_step-1.5:kind='Opponent opened gap'
            else:kind='Both moved apart'
        else:return
    else:
        if (max(new[-2:])>4.5 or min(new[:2])-max(new[-2:])<2
                or min(gaps[-2:])-max(gaps[:2])<1.5):return
        nearest=[rank(row,p)[0][1] for row,p in zip(defence,runner)]
        switch=nearest.index(last)
        if nearest!=[first]*switch+[last]*(len(nearest)-switch):return
        if step>=1.8:kind='Second player closed'
        elif step<=.6:kind='Runner approached second player'
        else:kind='Both closed distance'
    return dict(kind=kind,runner=tid,initial=first,final=last,advance_m=round(gain,1),
                initial_gap_m=[round(gaps[i],1) for i in (0,-1)],
                final_gap_m=[round(new[i],1) for i in (0,-1)],
                defender_closing_m=round(step,1),runner_closing_m=round(new[0]-new[-1]-step,1),
                geometry=[list(points) for points in zip(runner,original,final)])


def build(world,ledger,log,data=None):
    fps=ledger['fps']
    if (any(log[k]!=ledger[k] for k in ('match_id','track_key','control_key','fps'))
            or any(log[k]!=world.summary[k] for k in ('match_id','track_key'))
            or len(world.frames)!=log['samples'] or len(world.orientation)!=log['samples'] or fps<3):
        raise ValueError('Different runner timeline')
    cuts=set(world.cuts)
    if data is not None:
        if (data['match_id']!=log['match_id'] or data['track_key']!=log['track_key']
                or data['control']['control_key']!=log['control_key']):
            raise ValueError('Different runner source')
        cuts.update(data.get('motion',{}).get('boundaries',[]))
    controls={i:s['team'] for s in ledger['spans'] for i in s['samples']}
    members=defaultdict(list)
    for p in log['players']:
        if not p['uid']:continue
        for a,b,k,_ in p['intervals']:
            if k is not None:members[k].append((a,b,p['team'],p['uid']))
    def participant(k,a,b,team):
        matches={uid for lo,hi,s,uid in members[k] if s==team and lo<=b and hi>a}
        if len(matches)!=1:return
        if all(any(lo<=i<hi and s==team for lo,hi,s,_ in members[k]) for i in range(a,b+1)):
            return next(iter(matches))
    rows=[]
    for i,f in enumerate(world.frames):
        if not f.is_live or world.orientation[i] is None:
            rows.append(None)
            continue
        teams=(f.home_players,f.away_players)
        dots=[{p.track_id:(p.x_m,p.y_m) for p in group if p.source=='radar'} for group in teams]
        valid=(all(8<=len(row)<=len(group)<=11 for row,group in zip(dots,teams))
               and len({p.track_id for group in teams for p in group})==sum(map(len,teams)))
        rows.append(dots if valid else None)
    width=round(fps)
    clips=[]
    ends={}
    count=0
    sides=('HOME','AWAY')
    for a in range(0,len(rows)-width,max(1,round(fps/3))):
        b=a+width
        if any(rows[i] is None or (i>a and i in cuts) or world.orientation[i]!=world.orientation[a]
               for i in range(a,b+1)):continue
        count+=1
        for side,team in enumerate(sides):
            sign=1 if side==0 else -1
            attack=[r[side] for r in rows[a:b+1]]
            defence=[r[1-side] for r in rows[a:b+1]]
            for tid,p in attack[0].items():
                if tid not in attack[-1] or sign*(attack[-1][tid][0]-p[0])<4 or ends.get(tid,-1)>=a:continue
                entry=evaluate(attack,defence,tid,sign,fps)
                if not entry:continue
                # Camera-only bodies can rule out a nearest-player claim,
                # but cannot appear in the raw radar overlay themselves.
                disputed=False
                for i,(target,initial,final) in enumerate(entry['geometry'],a):
                    f=world.frames[i]
                    front,back=(f.home_players,f.away_players) if side==0 else (f.away_players,f.home_players)
                    if any(p.source!='radar' and dist((p.x_m,p.y_m),target)<1.9 for p in front):
                        disputed=True
                    if any(p.source!='radar' and dist((p.x_m,p.y_m),target)<min(
                            dist(initial,target),dist(final,target))+1.2 for p in back):
                        disputed=True
                if disputed:continue
                ball=[]
                contacts=Counter()
                for i,(target,_,_) in enumerate(entry['geometry'],a):
                    f=world.frames[i]
                    if f.ball and f.ball.source in ('radar','both','camera_contact'):
                        ball.append(dist(target,(f.ball.x_m,f.ball.y_m)))
                    if i in controls:contacts[controls[i]]+=1
                entry.update(first=a,last=b,team=team,defenders_min=min(map(len,defence)),
                             ball_samples=len(ball),closest_ball_m=round(min(ball),1) if ball else None,
                             control_samples=[contacts[team],contacts[sides[1-side]]])
                for key in ('runner','initial','final'):
                    entry[key+'_uid']=participant(entry[key],a,b,team if key=='runner' else sides[1-side])
                if world.orientation[a]:
                    entry['geometry']=[[(round(105-x,2),round(68-y,2)) for x,y in g] for g in entry['geometry']]
                if data is not None and not observed(data,entry):continue
                ends[tid]=b
                clips.append(entry)
    return dict(schema=1,match_id=log['match_id'],control_key=log['control_key'],track_key=log['track_key'],
                eligible_windows=count,action_eligible=False,clips=clips,counts=dict(Counter(w['kind'] for w in clips)))



def observed(data,entry):
    """A replay correction can veto an observation. It can never create one."""
    from .radar_world import meters
    tr=data['tracking']
    patches=data.get('motion',{}).get('replacements',{})
    own=entry['team']==('HOME','AWAY')[tr['side']]
    for i,points in enumerate(entry['geometry'],entry['first']):
        fr=tr['frames'][i]
        changed={v[0] for v in patches.get(i,patches.get(str(i),[]))}
        if len(points)!=3:return False
        for j,pt in enumerate(points):
            markers=([v[1:3] for v in fr['team'] if v[0] not in changed] if own==(j==0)
                     else [v[:2] for v in fr['other']])
            if sum(13<=x<=210 and 10<=y<=118 and dist(meters(x,y),pt)<.02 for x,y in markers)!=1:
                return False
    return True


def validate(data,log,review):
    """Reject stale geometry or candidate links before rendering a saved log."""
    tr=data['tracking']
    if (review.get('schema')!=1 or review.get('action_eligible') is not False
            or any(review[k]!=log[k] for k in ('match_id','track_key','control_key'))):
        raise ValueError('Different runner review revision')
    members={p['uid']:p for p in log['players'] if p['uid']}
    ends={}
    cuts=set(data.get('motion',{}).get('boundaries',[]))
    for entry in review['clips']:
        a,b=entry['first'],entry['last']
        team=entry['team']
        if (team not in ('HOME','AWAY') or not 0<=a<b<len(tr['frames']) or b-a!=round(tr['fps'])
                or len(entry['geometry'])!=b-a+1 or ends.get(entry['runner'],-1)>=a):
            raise ValueError('Invalid runner window')
        if any(i in cuts for i in range(a+1,b+1)) or not observed(data,entry):
            raise ValueError('Unobserved runner geometry')
        ends[entry['runner']]=b
        for j,key in enumerate(('runner','initial','final')):
            uid=entry[key+'_uid']
            side=team if not j else ('AWAY' if team=='HOME' else 'HOME')
            p=members.get(uid)
            if uid is not None and (not p or side!=p['team'] or not all(
                    any(lo<=i<hi and tid==entry[key] for lo,hi,tid,_ in p['intervals']) for i in range(a,b+1))):
                raise ValueError('Invalid runner participant')


