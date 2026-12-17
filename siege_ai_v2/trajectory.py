"""Bidirectional time-expanded search for unresolved 11v11 HUD markers.

Only original track positions are anchors. Auxiliary detections may extend the
replay between them, never the action ledger, identity support or training data.
"""
from collections import defaultdict, Counter
from math import hypot
from .replay_motion import distance,between


def evidence(rows):
    by_symbol=defaultdict(lambda:defaultdict(list))
    for tick,row in enumerate(rows):
        for x,y,shape,opp,ball,ring,k,q,s,r,*_ in row.tolist():
            if shape<68 or shape<max(opp,ball,ring):continue
            if q>=56:by_symbol[k][tick].append((tick,x,y,q/255))
            if r>=45 and r>=q*.42:by_symbol[s][tick].append((tick,x,y,r/255))
    return by_symbol


def bend(a,b,c):
    return distance(b[1:3],between(a[1:3],c[1:3],(b[0]-a[0])/(c[0]-a[0])))


def search(left,right,pool,hz,limit=.68):
    """Use a velocity prior and allow competing hypotheses to survive crossings."""
    start,end=left[0],right[0]
    points=[left]
    for t in range(start+1,end):
        for p in pool.get(t,()):
            if (distance(p[1:3],left[1:3])<=1.2+12*(t-start)/hz and
                distance(p[1:3],right[1:3])<=1.2+12*(end-t)/hz):
                points.append(p)
    points.append(right)
    # Best prefix for each directed edge. Two different incoming velocities
    # at the same peak are kept until the next observation resolves the turn.
    states=[{} for _ in points]
    states[0][-1]=(0.,None)
    for j,b in enumerate(points[1:],1):
        for i in range(j-1,-1,-1):
            a=points[i]
            dt=(b[0]-a[0])/hz
            if dt>limit:break
            if dt<=0 or not states[i]:continue
            dist=distance(a[1:3],b[1:3])
            if dist>1.05+11.5*dt:continue
            value=.28+b[3]-.08*(dist/(.7+dt*9))**2
            best=None
            for h,(score,_) in states[i].items():
                error=bend(points[h],a,b) if h>=0 else 0
                if h>=0 and error>1.15+.68*(b[0]-points[h][0])/hz:continue
                total=score+value-.68*error**2
                if best is None or total>best[0]:best=(total,h)
            if best:states[j][i]=best
    if not states[-1]:return
    j=len(points)-1
    i=max(states[j],key=lambda t:states[j][t][0])
    path=[points[j]]
    while i!=-1:
        path.append(points[i])
        j,i=i,states[j][i][1]
    return path[::-1]


def resolve(left,right,pool,hz,cross):
    duration=(right[0]-left[0])/hz
    if duration>8 or distance(left[1:3],right[1:3])>1.1+12*duration:return
    chain=search(left,right,pool,hz)
    if not chain:return
    peaks=chain[1:-1]
    if duration>.55 or cross:
        if len(peaks)<.27*(right[0]-left[0]-1):return
        if sum(p[3]>=.62 for p in peaks)<duration:return
    if cross and sum(p[3]>=.72 for p in peaks)<2:return
    if not peaks and (duration>.51 or min(left[3],right[3])<.65):return
    # Demand local support throughout longer paths, including their middle.
    solid=[left]+[p for p in peaks if p[3]>=.55]+[right]
    if any((b[0]-a[0])/hz>1.2 for a,b in zip(solid,solid[1:])):return
    predicted={}
    for a,b in zip(chain,chain[1:]):
        for t in range(a[0]+1,b[0]+1):
            predicted[t]=between(a[1:3],b[1:3],(t-a[0])/(b[0]-a[0]))
    # Reject an alternate if it cannot be reached from both sides of the
    # disputed interval. A lone unrelated speck cannot veto an entire run.
    for j,p in enumerate(peaks,1):
        for q in pool[p[0]]:
            if q[3]<p[3]-.10 or not 1.8<distance(p[1:3],q[1:3])<3.8:continue
            if (all(distance(q[1:3],anchor[1:3])<=1.05+11.5*abs(q[0]-anchor[0])/hz
                    for anchor in (chain[j-1],chain[j+1]))
                and bend(chain[j-1],q,chain[j+1])<=1.15+.68*(chain[j+1][0]-chain[j-1][0])/hz):return
    # For one missing 6 Hz sample, a straight midpoint beat noisy peaks on
    # the held-out second half. Keep supporting peaks as evidence of presence.
    if not cross and abs(duration-1/3)<1e-6:
        t=(right[0]+left[0])//2
        xy=between(left[1:3],right[1:3],.5)
        if distance(predicted[t],xy)>1.6:return
        predicted[t]=xy
    return predicted,peaks


def proposals(tr,rows,detail,motion,disputed):
    fps=tr['fps']
    frames=tr['frames']
    if fps!=6 or len(rows) not in (2*len(frames),4*len(frames)) or len(frames)!=len(detail['live']):
        raise ValueError('Different observation cadence')
    scale=len(rows)//len(frames)
    by_symbol=evidence(rows)
    bounds=set(motion['boundaries'])
    paths=defaultdict(list)
    for i,f in enumerate(frames):
        for k,x,y,seg,q in f['team']:
            paths[k].append((scale*i+scale//2,x,y,q,seg))
    attempts=[]
    conflicts=defaultdict(list)
    for k,path in paths.items():
        pool=by_symbol[k]
        suspect=set()
        for a,p,b in zip(path,path[1:],path[2:]):
            if a[4]!=b[4] or p[4]!=a[4] or min(a[3],b[3])<.82:continue
            if b[0]-a[0]>scale*9 or bend(a,p,b)<2.1:continue
            start,end=a[0]//scale,b[0]//scale
            if any(not detail['live'][t] or (t>start and t in bounds) or (t,k) in disputed
                   for t in range(start,end+1)):continue
            witness={t:pool.get(t,[]) for t in range(a[0]+1,b[0]) if t!=p[0]}
            result=resolve(a,b,witness,fps*scale,False)
            if not result:continue
            alt,reads=result
            if len(reads)<3 or not (any(r[0]<p[0] for r in reads) and any(r[0]>p[0] for r in reads)):continue
            delta=distance(p[1:3],alt[p[0]])
            if delta<=2.5:continue
            suspect.add(p[0])
            conflicts[p[0]//scale].append(dict(symbol=k,raw=p[1:3],alternate=alt[p[0]],
                separation_m=round(delta,2),start=start,end=end))
        for j,(left,right) in enumerate(zip(path,path[1:])):
            a,b=left[0]//scale,right[0]//scale
            if b-a<=1 or b-a>fps*8 or left[0] in suspect or right[0] in suspect:continue
            if any(not detail['live'][t] or (t>a and t in bounds) or (t,k) in disputed for t in range(a,b+1)):continue
            if any(any(p[0]==k for p in motion['fills'].get(t,{}).get('team',[])) for t in range(a+1,b)):continue
            result=resolve(left,right,pool,scale*fps,left[4]!=right[4])
            if not result:continue
            pred,peaks=result
            if not peaks and (j==0 or j+2>=len(path)):continue
            if j and left[0]-path[j-1][0]<=3*scale and path[j-1][4]==left[4]:
                if bend(path[j-1],left,peaks[0] if peaks else right)>1.65:continue
            if j+2<len(path) and path[j+2][0]-right[0]<=3*scale and path[j+2][4]==right[4]:
                if bend(peaks[-1] if peaks else left,right,path[j+2])>1.65:continue
            if not peaks and (path[j-1][4]!=left[4] or path[j+2][4]!=right[4]
                              or left[0]-path[j-1][0]>3*scale or path[j+2][0]-right[0]>3*scale):continue
            samples=[(t,pred[scale*t+scale//2]) for t in range(a+1,b)]
            attempts.append(dict(symbol=k,left=a,right=b,segment=left[4],end_segment=right[4],
                                 ticks=[p[0] for p in peaks],hz=fps*scale,samples=samples))
    motion['marker_conflicts']=dict(conflicts)
    return attempts


def merge(tr,motion,attempts):
    """Block both competing proposals rather than favouring dictionary order."""
    conflict=set()
    used=defaultdict(list)
    for j,w in enumerate(attempts):
        for t,xy in w['samples']:
            frame=tr['frames'][t]
            known=frame['team']+motion['fills'].get(t,{}).get('team',[])
            if any(p[0]==w['symbol'] or distance(xy,p[1:3])<1.6 for p in known):conflict.add(j)
            for i,pos in used[t]:
                if distance(pos,xy)<1.6 or attempts[i]['symbol']==w['symbol']:conflict.update((j,i))
            used[t].append((j,xy))
            if len(known)+len(used[t])>11:conflict.update(i for i,_ in used[t])
    for j,w in enumerate(attempts):
        if j in conflict:continue
        k,seg=w['symbol'],w['segment']
        for t,xy in w['samples']:
            row=motion['fills'].setdefault(t,dict(team=[],other=[],ball=None))
            row['team'].append([k,*xy,seg,0])
        motion['spans'].append(dict(kind='team',key=(k,seg),left=w['left'],right=w['right'],
            end_segment=w['end_segment'],ticks=w['ticks'],hz=w['hz'],method=w.get('method') or ('paired radar' if w['ticks'] else 'short motion estimate'),
            flank_checked=False,**({'marked':w['marked']} if 'marked' in w else {})))
        motion['counts']['team']=motion['counts'].get('team',0)+len(w['samples'])
    return [w for j,w in enumerate(attempts) if j not in conflict]
