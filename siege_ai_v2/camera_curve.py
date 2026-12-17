"""Motion from calibrated overhead colours between observed endpoints, replay only."""
from collections import defaultdict
import numpy as np
from .replay_motion import distance,between
from .short_motion import crossing


def smooth(a,b,left,right,cam):
    # Penalize acceleration, allowing sustained turns. Endpoint observations
    # are constraints, the camera measurements inside are weighted residuals.
    n=b-a+1
    y=np.zeros((n,2))
    w=np.zeros(n)
    y[0],y[-1]=left[:2],right[:2]
    for i in range(a+1,b):
        if i not in cam or cam[i][2]<.65:continue
        y[i-a]=cam[i][:2]
        w[i-a]=cam[i][2]**2
    acc=np.diff(np.eye(n),2,axis=0)
    cost=np.diag(w)+1.2*acc.T@acc
    rhs=w[:,None]*y-cost[:,[0,-1]]@y[[0,-1]]
    y[1:-1]=np.linalg.solve(cost[1:-1,1:-1],rhs[1:-1])
    return {i:p for i,p in enumerate(y.round(3).tolist(),a)}


def fit(k,a,b,left,right,cam,temporal,occupied,dispute=None):
    if not 6<=b-a<=54 or min(left[3],right[3])<.6:return
    if distance(left,right)>1.86*(b-a)+1:return
    marks=[i for i in range(a+1,b) if i in cam and cam[i][2]>=.65]
    if len(marks)<.64*(b-a-1) or sum(cam[i][2]>=.75 for i in marks)<.39*(b-a-1):return
    if any(v-u>4 for u,v in zip([a]+marks,marks+[b])):return
    pred=smooth(a,b,left,right,cam)
    matches=[]
    for i,p in pred.items():
        if not (13<=p[0]<=210 and 10<=p[1]<=118):return
        if i in cam and cam[i][2]>=.65 and distance(p,cam[i])>1.55:return
        if i>a and distance(p,pred[i-1])>2.42:return
        if a<i<b and distance(p,between(pred[i-1],pred[i+1],.5))>.62:return
        for other,q in occupied[i].items():
            if other==k:continue
            if distance(p,q)<1.9:return
            if i>a and other in occupied[i-1] and crossing(pred[i-1],p,occupied[i-1][other],q):return
        for tick in (2*i,2*i+1):
            # Skip ticks outside the anchored interval.
            if tick==2*a or tick==2*b+1:continue
            v=between(p,pred[i+1 if tick%2 else i-1],.25)
            peaks=[r for r in temporal[tick].tolist() if r[6]==k and r[7]>=155 and r[2]>max(r[3:6])]
            if len(peaks)==1 and distance(v,peaks[0])<1.38:matches.append(tick)
            if any(r[7]>=218 and 2.4<distance(v,r)<6 for r in peaks):return
    if len({t//2 for t in matches if a<t//2<b})<2:return
    for i,edge in ((a,left),(b,right)):
        tick=2*i+(i==a)
        near=[p for p in temporal[tick].tolist() if p[6]==k and p[7]>=155 and p[2]>max(p[3:6])
              and distance(p,edge)<6]
        if any(p[7]>=202 and distance(p,edge)>1.45 for p in near):return
        if i in cam and cam[i][2]>=.69:
            if distance(cam[i],edge)>1.0:return
        elif len(near)!=1 or distance(near[0],edge)>1.0:return
    if dispute is not None:
        i,raw=dispute
        if raw[3]>.9 or distance(pred[i],raw)<4:return
        if not all(j in marks and cam[j][2]>=.7 for j in (i-1,i+1)):return
        if i not in marks or cam[i][2]<.75 or distance(pred[i],cam[i])>1:return
        # The same colour must be independently present at the camera location
        # immediately before AND after the suspect reading, with no rival there.
        for tick in (2*i,2*i+1):
            peaks=[p for p in temporal[tick].tolist() if p[6]==k and p[7]>=210 and p[2]>max(p[3:6])]
            if sum(distance(p,pred[i])<=1.2 for p in peaks)!=1:return
            if any(distance(p,raw)<1.9 for p in peaks):return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],marked=marks,
                ticks=matches,hz=12,samples=[(i,pred[i]) for i in range(a+1,b)],
                disputed=dispute[0] if dispute else None,method='camera curve')


def candidates(tr,m,live,blocked,cam,temporal):
    n=len(tr['frames'])
    if (len(temporal)!=2*n or len(live)!=n or tr['fps']!=6 or m.get('analysis_eligible') is not False
            or 'curve_windows' in m):raise ValueError('Different camera curve timeline')
    paths,occupied,veto=observations(tr,m,blocked)
    cuts=set(m['boundaries'])
    for k,path in paths.items():
        times=list(path)
        for j,a in enumerate(times[:-1]):
            for h in (1,2):
                if j+h>=len(times):continue
                b=times[j+h]
                if not 6<=b-a<=54:continue
                if any(not live[i] or i in cuts or (i,k) in veto for i in range(a,b+1)):continue
                issue=None
                if h==2:
                    i=times[j+1]
                    if not path[i][3] or min(i-a,b-i)<2:continue
                    issue=(i,path[i])
                w=fit(k,a,b,path[a],path[b],cam.get(k,{}),temporal,occupied,issue)
                if w:yield w


def observations(tr,m,blocked):
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    for i,f in enumerate(tr['frames']):
        patches={p[0]:p for p in m.get('replacements',{}).get(i,[])}
        for p in f['team']+m['fills'].get(i,{}).get('team',[]):
            k=p[0]
            if k in occupied[i] or k in patches:veto.add((i,k))
            paths[k][i]=occupied[i][k]=patches.get(k,p)[1:]
    return paths,occupied,veto


def recover(tr,m,live,blocked,cam,temporal,scores):
    from .marker_witness import aligned
    from .trajectory import merge
    from .short_motion import independent
    offers=[w for w in candidates(tr,m,live,blocked,cam,temporal)
            if aligned(scores,w['left'],w['right'])]
    # An interior correction cannot also be another proposal's fixed endpoint.
    invalid=set()
    for j,w in enumerate(offers):
        for h,v in enumerate(offers[:j]):
            if w['symbol']!=v['symbol']:continue
            if max(w['left'],v['left'])<min(w['right'],v['right']):invalid.update((j,h))
    viable=[w for j,w in enumerate(offers) if j not in invalid]
    paths=defaultdict(dict)
    for w in viable:
        for i in (w['left'],w['right']):
            k=w['symbol']
            paths[k][i]=next(p[1:] for p in tr['frames'][i]['team'] if p[0]==k)
    attempts=independent(viable,paths)
    # Merge handles simultaneous conflicts. Reserve the existing slot at a
    # disputed sample, then route its estimate into the raw-toggle override.
    frames=list(tr['frames'])
    for w in attempts:
        i=w['disputed']
        if i is not None:
            frames[i]=dict(frames[i],team=[p for p in frames[i]['team'] if p[0]!=w['symbol']])
    kept=merge(dict(tr,frames=frames),m,attempts)
    m['curve_windows']=len(kept)
    for w in kept:
        k,i=w['symbol'],w['disputed']
        if i is None:continue
        row=m['fills'][i]['team']
        patch=next(p for p in row if p[0]==k)
        row.remove(patch)
        m['counts']['team']-=1
        m.setdefault('replacements',{}).setdefault(i,[]).append(patch)
        raw=next(p[1:3] for p in tr['frames'][i]['team'] if p[0]==k)
        m.setdefault('marker_conflicts',{}).setdefault(i,[]).append(dict(symbol=k,raw=raw,
            alternate=patch[1:3],start=w['left'],end=w['right'],separation_m=round(distance(raw,patch[1:3]),2)))
    return kept
