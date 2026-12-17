"""Reconsider isolated HUD samples against the surrounding motion, for playback only."""
from collections import defaultdict
from .trajectory import evidence,resolve
from .replay_motion import distance,between


def isolated(left,mid,right,pool,hz):
    """Treat the middle reading as unknown and require a continuous alternate path."""
    if right[0]-left[0]>hz*1.5 or min(left[3],right[3])<.76:return
    if distance(mid[1:3],between(left[1:3],right[1:3],
            (mid[0]-left[0])/(right[0]-left[0])))<1.8:return
    # Hold out the original six-Hz detection, including other candidates in the same row.
    witness={t:pool.get(t,[]) for t in range(left[0]+1,right[0]) if t!=mid[0]}
    result=resolve(left,right,witness,hz,False)
    if not result:return
    pred,peaks=result
    if distance(pred[mid[0]],mid[1:3])<2.2:return
    strong=[p for p in peaks if p[3]>=.7]
    if len(strong)<4:return
    for direction in (-1,1):
        if not any(0<(p[0]-mid[0])*direction<=hz/6 for p in strong):return
    # An equally plausible cluster at the original location could be a crossing.
    for t,choices in witness.items():
        if abs(t-mid[0])>hz/6:continue
        if any(q>=.7 and distance((x,y),mid[1:3])<=1.2 and
               distance((x,y),pred[t])>=1.8 for _,x,y,q in choices):return
    return pred,peaks


def repair(tr,detail,rows,motion,blocked,*,allow=None):
    if motion.get('analysis_eligible') is not False or 'replacements' in motion:
        raise ValueError('Requires a fresh playback layer')
    frames=tr['frames']
    if (len(rows)!=4*len(frames) or len(detail['live'])!=len(frames) or tr['fps']!=6
        or detail['fps']!=6 or detail['offset']!=tr['start']):
        raise ValueError('Unexpected replay cadence or clock')
    pools=evidence(rows)
    boundaries=set(motion['boundaries'])|set(detail['cuts'])
    paths=defaultdict(list)
    for i,frame in enumerate(frames):
        for k,x,y,seg,q in frame['team']:
            paths[k].append((i*4+2,x,y,q,seg))
    attempts=[]
    for k,path in paths.items():
        for left,mid,right in zip(path,path[1:],path[2:]):
            if not left[4]==mid[4]==right[4]:continue
            a,t,b=left[0]//4,mid[0]//4,right[0]//4
            if b-a>9:continue
            if b-a==2:
                # An observed sample can itself be the cause of a one-frame jump.
                if max(distance(mid[1:3],v[1:3]) for v in (left,right))<=3.1:continue
                if distance(left[1:3],right[1:3])>3.1:continue
            if allow is not None and not allow(a,b):continue
            if any(not detail['live'][i] or (i>a and i in boundaries) or (i,k) in blocked
                   for i in range(a,b+1)):continue
            if any(any(p[0]==k for p in motion['fills'].get(i,{}).get('team',[]))
                   for i in range(a+1,b)):continue
            result=isolated(left,mid,right,pools[k],24)
            if not result:continue
            pred,peaks=result
            samples=[(i,pred[4*i+2]) for i in range(a+1,b)]
            attempts.append((k,a,t,b,mid,samples,peaks))
    # Reject both candidates on a collision. Endpoints cannot themselves be replaced.
    conflict=set()
    used=defaultdict(list)
    endpoints=defaultdict(list)
    for j,(k,a,t,b,mid,samples,peaks) in enumerate(attempts):
        endpoints[k,a].append(j)
        endpoints[k,b].append(j)
    for j,(k,a,t,b,mid,samples,peaks) in enumerate(attempts):
        if (k,t) in endpoints:
            conflict.add(j)
            conflict.update(endpoints[k,t])
        for i,xy in samples:
            known=frames[i]['team']+motion['fills'].get(i,{}).get('team',[])
            if sum(p[0]==k for p in known)!=int(i==t):conflict.add(j)
            if any(distance(xy,p[1:3])<1.6 for p in known if p[0]!=k):conflict.add(j)
            for other,pos in used[i]:
                if distance(pos,xy)<1.6 or attempts[other][0]==k:conflict.update((j,other))
            used[i].append((j,xy))
            if len(known)+sum(attempts[u][2]!=i for u,_ in used[i])>11:
                conflict.update(u for u,_ in used[i])
    changes={}
    for j,(k,a,t,b,mid,samples,peaks) in enumerate(attempts):
        if j in conflict:continue
        for i,xy in samples:
            row=[k,*xy,mid[4],0]
            if i==t:
                changes.setdefault(i,[]).append(row)
                issues=motion['marker_conflicts'].setdefault(i,[])
                if not any(p['symbol']==k for p in issues):
                    issues.append(dict(symbol=k,raw=mid[1:3],alternate=xy,start=a,end=b,
                                       separation_m=round(distance(mid[1:3],xy),2)))
            else:
                motion['fills'].setdefault(i,dict(team=[],other=[],ball=None))['team'].append(row)
                motion['counts']['team']=motion['counts'].get('team',0)+1
        motion['spans'].append(dict(kind='team',key=(k,mid[4]),left=a,right=b,method='motion correction',
                                    ticks=[p[0] for p in peaks],hz=24,flank_checked=False))
    motion['replacements']=changes
    return changes

