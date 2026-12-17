"""Follow stationary formations through brief complete HUD losses. Replay only."""
from collections import defaultdict
import numpy as np
from .anonymous_projection import calibrate,rectify
from .replay_motion import distance,between
from .trajectory import merge
from .short_motion import crossing


def camera(tr,d,rows,i):
    other=('AWAY','HOME')[tr['side']]
    feet=np.array([[x,y] for x,y,h,s in d['feet'][i] if s==other],float).reshape(-1,2)
    row=rows[2*i+1]
    fit=calibrate(feet,row[row[:,3]>=180,:2].astype(float))
    if fit and fit['mean']<=1.1:return fit


def window(tr,d,a,b,l,r,blocked):
    """The endpoint transforms must also predict several matching own-kit bodies.
    Each path needs a unique nearby body throughout. Body colour marks can veto.
    """
    if not l or not r or not 2<=b-a<=7:return []
    if abs(l['scale']-r['scale'])>.004 or distance(l['origin'],r['origin'])>3:return []
    team=('HOME','AWAY')[tr['side']]
    start,end=({p[0]:p[1:] for p in tr['frames'][i]['team'] if p[4]>=.84} for i in (a,b))
    ids={k for k in start.keys()&end.keys() if distance(start[k],end[k])<=1.6}
    if len(ids)<4:return []
    marks=defaultdict(set)
    for i,side,k,q,x,y,*_ in d['body_marks']:
        if a<=i<=b and side==team and q>=.69:marks[i,x,y].add(k)
    bodies={}
    for i in range(a,b+1):
        u=(i-a)/(b-a)
        feet=np.array([[x,y] for x,y,h,s in d['feet'][i] if s==team],float).reshape(-1,2)
        xy=rectify(feet,l['lens'],l['ratio'])*(l['scale']*(1-u)+r['scale']*u)+between(l['origin'],r['origin'],u)
        bodies[i]=[(p.tolist(),marks[i,x,y]) for p,(x,y) in zip(xy,feet)]
    offers=[]
    for k in sorted(ids):
        points=[]
        checks=[]
        for i in range(a,b+1):
            if (i,k) in blocked:break
            u=(i-a)/(b-a)
            expected=between(start[k][:2],end[k][:2],u)
            nearby=[(p,labels) for p,labels in bodies[i] if distance(expected,p)<2.35]
            if len(nearby)!=1:break
            p,labels=nearby[0]
            if distance(p,expected)>1.5 or labels-{k}:break
            if k in labels:checks.append(i)
            points.append(p)
        else:
            # Remove only the linearly varying endpoint calibration residual.
            # The movement between the endpoints comes from the actual body.
            if len(checks)<2 or not any(a<i<b for i in checks):continue
            corrected=[between(start[k][:2],end[k][:2],j/(b-a)) for j in range(b-a+1)]
            for j,p in enumerate(points):
                ref=between(points[0],points[-1],j/(b-a))
                corrected[j]=[round(c+x-y,3) for c,x,y in zip(corrected[j],p,ref)]
            if any(not (13<=x<=210 and 10<=y<=118) for x,y in corrected):continue
            if any(distance(p,q)>1.25 for p,q in zip(corrected,corrected[1:])):continue
            if any(distance(p,q)>1.45 for p,q in zip(corrected,points)):continue
            offers.append(dict(symbol=k,left=a,right=b,segment=start[k][2],end_segment=end[k][2],
                method='camera during radar loss',marked=checks,ticks=[],hz=6,
                samples=list(enumerate(corrected[1:-1],a+1))))
    paths={w['symbol']:[start[w['symbol']]]+[p for _,p in w['samples']]+[end[w['symbol']]] for w in offers}
    return [w for w in offers if not any(crossing(p,q,x,y) for k,path in paths.items() if k!=w['symbol']
            for p,q,x,y in zip(path,path[1:],paths[w['symbol']],paths[w['symbol']][1:]))]


def recover(tr,d,rows,layer,blocked):
    f=tr['frames']
    if (layer.get('analysis_eligible') is not False or len(rows)!=2*len(f) or
        tr['fps']!=6 or len(d['live'])!=len(f) or len(d['feet'])!=len(f) or 'blackout_windows' in layer):
        raise ValueError('Different blackout timeline')
    cuts=set(d['cuts'])|set(layer['boundaries'])
    attempts=[]
    for a in range(len(f)-2):
        if len(f[a]['team'])<6:continue
        b=a+1
        while b<len(f) and not f[b]['team'] and not f[b]['other'] and b-a<=7:b+=1
        if b>=len(f) or not 2<=b-a<=7 or len(f[b]['team'])<6:continue
        if any(i in cuts or not d['live'][i] for i in range(a,b+1)):continue
        if any(layer['fills'].get(i,{}).get('team') for i in range(a+1,b)):continue
        if any(layer.get(key,{}).get(i) for key in ('marker_conflicts','replacements') for i in (a,b)):continue
        attempts.extend(window(tr,d,a,b,camera(tr,d,rows,a),camera(tr,d,rows,b),blocked))
    kept=merge(tr,layer,attempts)
    layer['blackout_windows']=len(kept)
    return kept
