"""Calibrate camera from anonymous radar peaks that cannot form complete team tracks."""
import numpy as np
from scipy.spatial.distance import cdist
from scipy.optimize import linear_sum_assignment
from .anonymous_projection import calibrate,rectify
from .pitch_first import METRES


def propose(scene,scans,t):
    """Fit from both sides with same-kit confirmation. Never insert an anonymous dot."""
    model=scene.model
    feet=[]
    radar=[]
    for side in (0,1):
        feet.append(np.asarray([p[:2] for j,p in enumerate(scene.feet[t][side])
            if (t,side,j) not in (scene.disputed_shirts or set())],float).reshape(-1,2))
        points=scans[t]
        eligible=points[:,side+2]>=190
        radar.append(points[eligible,:2].astype(float))
    if min(map(len,feet+radar))<2:
        return
    a,b=np.vstack(feet),np.vstack(radar)
    if not (8<=len(a)<=23 and 8<=len(b)<=23):
        return
    candidate=calibrate(a,b,model["lens"],model["ratio"],model["scale"],max_points=23)
    if not candidate or candidate["n"]<8:
        return
    s=candidate["scale"]
    x=np.array(candidate["origin"])
    residuals=[]
    for u,v in zip(feet,radar):
        predicted=s*rectify(u,model["lens"],model["ratio"])+x
        cost=cdist(predicted*METRES,v*METRES)
        ii,jj=linear_sum_assignment(np.where(cost<=1.35,cost,999))
        good=[cost[i,j] for i,j in zip(ii,jj) if cost[i,j]<=1.35 and
              (cost[:,j]<cost[i,j]+.5).sum()==1 and (cost[i]<cost[i,j]+.5).sum()==1]
        if len(good)<2:
            return
        residuals.extend(good)
    if len(residuals)>=8 and np.mean(residuals)<.75:
        return s,x,len(residuals),float(np.mean(residuals))


def recover(scene,scans,existing):
    proposals={}
    for t,ok in enumerate(scene.live):
        if ok and t not in existing and (fit:=propose(scene,scans,t)):
            proposals[t]=fit
    accepted={}
    for t,(s,x,n,e) in proposals.items():
        # Reject isolated coincidences. Both temporal neighbours must agree.
        if t in scene.cuts or t+1 in scene.cuts:
            continue
        for u in (t-1,t+1):
            other=existing.get(u,proposals.get(u))
            if not other or not other[2] or abs(other[0]-s)>.004 or np.linalg.norm((x-other[1])*METRES)>2.0:
                break
        else:
            accepted[t]=(s,x,n,e)
    return accepted
