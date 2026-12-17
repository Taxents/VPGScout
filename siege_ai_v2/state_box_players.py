"""Calibrate player footpoints from visible penalty-area lines during corners."""
import numpy as np
from scipy.spatial.distance import cdist
from .state_corner_flight import box,tilt,project
from .state_geometry import Pose,METRES
from .state_observations import pairs
from .state_transfer import feet


def camera(p,sine):
    m,l,n,r,_,_=p
    width=r-l+(n-m)*140
    xy,_=project(p,sine,[480,270])
    return Pose(xy,16.5/width/METRES[0],(n-m)/width,sine*METRES[1]/METRES[0],.9)


def registration(visible,hud):
    # Radar and footpoint coordinates can have different origins. Estimate a
    # shared translation only with repeatable support from both uniform colours.
    if len(visible)<7:return
    delta=hud[None,:,:2]-visible[:,None,:2]
    same=visible[:,None,2]==hud[None,:,2]
    votes=delta[same & (np.linalg.norm(delta,axis=2)<3.6)]
    if len(votes)<7:return
    seed=votes[(cdist(votes,votes)<1.15).sum(0).argmax()]
    for _ in range(2):
        cost=np.linalg.norm(delta-seed,axis=2)
        matched=pairs(np.where(same,cost,1e3),1.25)
        if len(matched)<7:return
        offsets=np.array([delta[i,j] for i,j in matched])
        seed=np.median(offsets,axis=0)
    if min(sum(visible[i,2]==s for i,j in matched) for s in (0,1))<2:return
    if np.median(np.linalg.norm(offsets-seed,axis=1))>.72:return
    return seed


def readings(rows,a,b,kit):
    if kit is None:return
    boxes=[box(rows[5*t+2][4]) for t in range(a,b)]
    tilts=[tilt(p) for p in boxes if p and p[-1]>0 and .3<tilt(p)<.46]
    if len(tilts)<6:return
    sine=float(np.median(tilts))
    docs=[]
    for p,t in zip(boxes,range(a,b)):
        if not p:
            docs.append([])
            continue
        d=feet(rows,t,camera(p,sine),kit)
        docs.append(d.round(5).tolist())
    return dict(lines=boxes,feet=docs)


def aligned(data,dots):
    readings=[np.array(d).reshape(-1,5) for d in data['feet']]
    offsets=[registration(d,h) for d,h in zip(readings,dots)]
    result=[]
    for i,d in enumerate(readings):
        nearby=[v for v in offsets[max(0,i-4):i+5] if v is not None]
        if len(nearby)<4 or len(d)==0:
            result.append(np.empty((0,5)))
            continue
        shift=np.median(nearby,axis=0)
        if np.median(np.linalg.norm(nearby-shift,axis=1))>.5:
            result.append(np.empty((0,5)))
            continue
        d[:,:2]+=shift
        result.append(d)
    return result


def repair(path,weak,dots,data,supports):
    """Fit whole weak intervals, retaining only credible subruns as estimates."""
    from .state_tracklets import nearby
    from .state_runs import best
    visible=aligned(data,dots)
    free=weak.copy()
    for i,j in supports:free[i,j]=False
    n=len(weak)
    by_slot=[[] for _ in range(22)]
    for i,(d,hud) in enumerate(zip(visible,dots)):
        # Radar can support a player hidden by a crowd. A compatible visible
        # footpoint takes precedence and cannot be assigned a second time.
        cost=cdist(d[:,:2],hud[:,:2])
        matches=dict((k,l) for l,k in pairs(np.where(d[:,2,None]==hud[:,2],cost,1e4),1.45))
        pos=path[i+1]
        for k,r in enumerate(hud):
            if r[2]<0:continue
            team=int(r[2])*11
            xy=d[matches[k],:2] if k in matches else r[:2]
            dist=np.linalg.norm(pos[team:team+11]-xy,axis=1)
            j,m=np.argsort(dist)[:2]
            if not free[i,team+j] or dist[j]>3.4 or dist[m]<dist[j]+.8:continue
            if np.min(dist[~free[i,team:team+11]],initial=10)<1.65:continue
            by_slot[team+j].append((i,k,xy,dist[j],5 if k in matches else 6))
    for j,candidates in enumerate(by_slot):
        bounds=np.flatnonzero(np.diff(np.r_[False,free[:,j],False])).reshape(-1,2)
        for l,r in bounds:
            l,r=int(l),int(r)
            records=[v for v in candidates if l<=v[0]<r]
            if len(records)<5:continue
            chosen=[]
            while len(records)>=5:
                run=best([v[:4] for v in records])
                if len(run)<5:break
                ids={(i,k) for i,k,*_ in run}
                if len(run)>=.7*(run[-1][0]+1-run[0][0]):
                    chosen.append([v for v in records if v[:2] in ids])
                records=[v for v in records if not run[0][0]<=v[0]<=run[-1][0]]
            for run in chosen:
                if not any(v[4]==5 for v in run) and len(run)<8:continue
                start,end=run[0][0],run[-1][0]+1
                ids=np.array([v[0] for v in run])
                goal=np.array([v[2] for v in run])
                # Uncredited neighbours absorb the change gradually. Never
                # move an observed player or give credit to those neighbours.
                lo=max(l,start-5)
                hi=min(r,end+5)
                while not free[lo:start,j].all():lo+=1
                while not free[end:hi,j].all():hi-=1
                old=path[lo:hi+2,j]
                D=np.diff(np.eye(len(old)),2,axis=0)
                A=D[:,1:-1]
                weight=np.full(hi-lo,.19)
                weight[ids-lo]+=1
                rhs=-1.4*A.T@D@old
                rhs[ids-lo]+=goal-old[ids-lo+1]
                delta=np.linalg.solve(np.diag(weight)+1.4*A.T@A,rhs)
                before=nearby(path,j,lo,hi+2)
                for scale in (1.,.75,.5,.25):
                    tmp=path.copy()
                    tmp[lo+1:hi+1,j]+=scale*delta
                    if np.linalg.norm(tmp[ids+1,j]-goal,axis=1).max()>1.3:continue
                    if np.linalg.norm(np.diff(tmp[lo:hi+2,j],axis=0),axis=1).max()>2.65:continue
                    if np.any(nearby(tmp,j,lo,hi+2)<np.minimum(.78,before)-1e-6):continue
                    def bend(p):
                        return np.linalg.norm(np.diff(p[max(0,lo-1):hi+3,j],2,axis=0),axis=1).max()
                    if bend(tmp)>max(1.4,bend(path)):continue
                    path[:]=tmp
                    by_time={i:(k,source) for i,k,_,_,source in run}
                    for i in range(start,end):
                        k,source=by_time.get(i,(-1,-1))
                        supports[i,j]=[start,end,k,source]
                    free[start:end,j]=False
                    break
