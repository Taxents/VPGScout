"""Recover anonymous movements from unused detections before assigning a slot.

Long gaps can place an endpoint interpolation several metres from a run.
Build chains in observation space first. Only the final assignment compares
them to the provisional player coordinates.
"""
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_tracklets import candidates, nearby
from .state_observations import pairs


def pooled_feet(info):
    """Pool offsets across a moving camera after rectifying each frame separately."""
    data=info['box_players']
    raw=[np.array(d).reshape(-1,5) for d in data['feet']]
    dots=[np.array(d) for d in info['dots'][1:-1]]
    votes=[]
    for d,h in zip(raw,dots):
        diff=h[None,:,:2]-d[:,None,:2]
        votes.append(diff[(d[:,None,2]==h[None,:,2])&(np.linalg.norm(diff,axis=2)<3.6)])
    result=[]
    for i,feet in enumerate(raw):
        result.append(np.empty((0,5)))
        if not len(feet):continue
        indices=range(max(0,i-5),min(i+6,len(raw)))
        pool=np.vstack([votes[t] for t in indices if t!=i])
        if len(pool)<24:continue
        seed=pool[(cdist(pool,pool)<1.1).sum(0).argmax()]
        matches=[]
        for t in indices:
            if t==i:continue
            d,h=raw[t],dots[t]
            cost=cdist(d[:,:2]+seed,h[:,:2])
            cost[d[:,None,2]!=h[None,:,2]]=1e3
            for j,k in pairs(cost,1.3):
                matches.append((t,d[j,2],h[k,:2]-d[j,:2]))
        if len(matches)<22 or len({t for t,s,v in matches})<5:continue
        if min(sum(s==team for t,s,v in matches) for team in (0,1))<5:continue
        delta=np.array([v for t,s,v in matches])
        shift=np.median(delta,axis=0)
        if np.median(np.linalg.norm(delta-shift,axis=1))>.82:continue
        aligned=feet.copy()
        aligned[:,:2]+=shift
        h=dots[i]
        cost=cdist(aligned[:,:2],h[:,:2])
        cost[aligned[:,None,2]!=h[None,:,2]]=1e3
        if len(pairs(cost,1.45))>=3:result[-1]=aligned
    return result


def fuse(view,feet):
    if not len(feet):return view
    out=view.copy()
    cost=cdist(feet[:,:2],out[:,:2])
    matching=np.where(feet[:,None,2]==out[None,:,2],cost,1e3)
    for j,k in pairs(matching,1.35):
        if out[k,5]!=0:out[k]=[*feet[j],0]
    add=feet[cost.min(1,initial=10)>1.65]
    if len(add):out=np.vstack([out,np.column_stack([add,np.zeros(len(add))])])
    return out


def chains(views, path, free, side):
    ids=np.arange(side*11,side*11+11) if side>=0 else np.arange(22)
    active=[]
    for i,d in enumerate(views):
        keys=np.flatnonzero(d[:,2]==side)
        fixed=path[i+1,ids[~free[i,ids]]]
        if len(fixed):
            keys=keys[cdist(d[keys,:2],fixed).min(1)>1.65]
        xy=d[keys,:2]
        used=set()
        if active and len(keys):
            ends=np.array([run[-1][2] for run in active])
            dt=np.array([i-run[-1][0] for run in active])
            velocity=np.array([(r[-1][2]-r[-2][2])/(r[-1][0]-r[-2][0])
                               if len(r)>1 else np.zeros(2) for r in active])
            pred=ends+velocity*dt[:,None]*.6
            cost=cdist(pred,xy)+.3*(dt[:,None]-1)
            cost[cdist(ends,xy)>1.9*dt[:,None]]=1e3
            for j,run in enumerate(active):
                k=cost[j].argmin()
                q=cost[j,k]
                if q>1.85 or np.delete(cost[:,k],j).min(initial=1e3)<q+.45:continue
                if np.delete(cost[j],k).min(initial=1e3)<q+.45:continue
                run.append((i,int(keys[k]),xy[k]))
                used.add(k)
        keep=[]
        for run in active:
            if i-run[-1][0]<3:keep.append(run)
            elif len(run)>=4:yield run
        active=keep+[[ (i,int(key),xy[k]) ] for k,key in enumerate(keys) if k not in used]
    yield from (run for run in active if len(run)>=4)


def options(run,path,free,side,reset,exit_ids):
    ids=np.array([v[0] for v in run])
    xy=np.array([v[2] for v in run])
    start,end=int(ids[0]),int(ids[-1])+1
    if len(run)<.72*(end-start):return []
    choices=[]
    for j in (range(11*side,11*side+11) if side>=0 else range(22)):
        if not free[start:end,j].all():continue
        lo=start
        while lo and free[lo-1,j]:lo-=1
        hi=end
        while hi<len(free) and free[hi,j]:hi+=1
        edges=[]
        if lo or not reset:
            edges.append((start-lo+1,np.linalg.norm(xy[0]-path[lo,j])))
        if hi<len(free) or j in exit_ids:
            edges.append((hi-end+1,np.linalg.norm(xy[-1]-path[hi+1,j])))
        if any(dist>2.05*dt+.45 for dt,dist in edges):continue
        close=[dist/dt for dt,dist in edges if dt<=3]
        if side<0 and (len(edges)!=2 or len(close)!=2 or max(close)>1.65):continue
        offset=np.linalg.norm(path[ids+1,j]-xy,axis=1)
        if not close and (len(run)<6 or np.median(offset)>3.5):continue
        if np.max(offset)>8 or np.median(offset)>5:continue
        score=np.mean(offset)*.55+np.median(offset)*.45
        if close:score=score*.62+np.mean(close)*.65
        choices.append((score,j,lo,hi))
    return sorted(choices)


def propose(path,j,lo,hi,run,reset,prior=.055):
    ids=np.array([t-lo for t,k,p in run])
    xy=np.array([p for t,k,p in run])
    old=path[lo:hi+2,j]
    # The first and last rows are join constraints. A corner reset has
    # no left observation, so let its starting position follow the chain.
    left=0 if reset and lo==0 else 1
    D=np.diff(np.eye(len(old)),2,axis=0)
    A=D[:,left:-1]
    weight=np.full(len(old),prior)
    weight[ids+1]+=1
    rhs=-1.85*A.T@D@old
    rhs[ids+1-left]+=xy-old[ids+1]
    new=old.copy()
    new[left:-1]+=np.linalg.solve(np.diag(weight[left:-1])+1.85*A.T@A,rhs)
    if left==0:new[0]=new[1]
    if np.linalg.norm(new[ids+1]-xy,axis=1).max()>1.1:return
    if np.linalg.norm(np.diff(new,axis=0),axis=1).max()>2.55:return
    if (new[1:-1]<[11,7]*METRES).any() or (new[1:-1]>[212,120]*METRES).any():return
    temp=path.copy()
    temp[lo:hi+2,j]=new
    def bend(x):
        return np.linalg.norm(np.diff(x[max(0,lo-1):hi+3,j],2,axis=0),axis=1)
    if np.any(bend(temp)>np.maximum(1.35,bend(path))+.001):return
    start=max(lo,1 if reset else 0)
    before=nearby(path,j,start,hi+2)
    if np.any(nearby(temp,j,start,hi+2)<np.minimum(.9,before)-1e-6):return
    return temp


def votes(run,views,info,side):
    count=0
    for i,k,p in run:
        if views[i][k,5]==3:continue
        dots=[r[:2] for r in info['supplement'][i][1] if r[2]==side]
        if not dots:continue
        dist=np.linalg.norm(np.array(dots)*METRES-p,axis=1)
        if (dist<1.6).sum()==1:count+=1
    return count


def exit_track(run,path,free,side,exits,agree):
    """Work backward from an isolated observed exit after a real reset."""
    n=len(free)
    if side<0 or len(run)<12 or run[-1][0]<n-4 or agree<.57*len(run):return
    if len(run)<.85*(run[-1][0]-run[0][0]+1):return
    # A long sprint can swap two teammates even when both radars agree on
    # their locations. Reserve one-ended reassignment for slow set-piece runs.
    if np.linalg.norm(run[-1][2]-run[0][2])>.32*(run[-1][0]-run[0][0]):return
    team=np.arange(11*side,11*side+11)
    d=np.linalg.norm(path[-1,team]-run[-1][2],axis=1)
    j,m=np.argsort(d)[:2]
    if d[j]>min(2.4,1.65*(n-run[-1][0])) or d[m]<d[j]+2:return
    j=int(team[j])
    if j not in exits or not free[run[0][0]:,j].all():return
    lo=run[0][0]
    while lo and free[lo-1,j]:lo-=1
    if lo and np.linalg.norm(path[lo,j]-run[0][2])>1.8*(run[0][0]-lo+1):return
    return j,lo,n


def recover(path,weak,sensors,info,supports):
    views=[candidates(d,e) for d,e in zip(sensors,info['supplement'])]
    if info.get('box_players'):
        views=[fuse(v,d) for v,d in zip(views,pooled_feet(info))]
    baseline=path.copy()
    free=weak.copy()
    for i,j in supports:free[i,j]=False
    reset=info.get('transition') in ('corner','restart') or any(r[3]==4 for r in supports.values())
    for side in (0,1,-1):
        runs=sorted(chains(views,path,free,side),key=lambda run:-len(run))
        for run in runs:
            agree=votes(run,views,info,side)
            exits=info.get('exit_ids',())
            anchored=exit_track(run,path,free,side,exits,agree) if reset else None
            if anchored:
                j,lo,hi=anchored
            else:
                choices=options(run,path,free,side,reset,exits)
                if not choices:continue
                score,j,lo,hi=choices[0]
                if len(choices)>1 and choices[1][0]<score+.95:continue
            # During continuous play a changed exit number can indicate
            # two teammates swapped. Do not reinforce a disputed assignment.
            if not reset and 'order' in info and info['order'][j]!=j:continue
            # Recheck that this chain has not been consumed in an earlier fit.
            team=np.arange(side*11,side*11+11) if side>=0 else np.arange(22)
            peers=team[team!=j]
            margin=np.array([np.linalg.norm(path[i+1,peers]-xy,axis=1).min()-
                             np.linalg.norm(path[i+1,j]-xy) for i,k,xy in run])
            if not anchored and (np.median(margin)<.7 or np.mean(margin<-.5)>.22):continue
            if any(np.linalg.norm(path[i+1,team[~free[i,team]]]-xy,axis=1).min(initial=10)<1.65
                   for i,k,xy in run):continue
            proposal=propose(path,j,lo,hi,run,reset,.008 if anchored else .055)
            if proposal is None:continue
            change=np.linalg.norm(proposal[1:-1,j]-baseline[1:-1,j],axis=1)
            if change.max()>1.95 and not anchored:
                # Large corrections require a continuous track reaching both
                # joins, or an unbroken chain of independently rectified feet.
                closed=(lo or not reset) and (hi<len(free) or j in info.get('exit_ids',()))
                tied=closed and run[0][0]==lo and hi-run[-1][0]==1
                if tied and side>=0:
                    endpoints=[(run[0][2],path[lo,j]),(run[-1][2],path[hi+1,j])]
                    tied=all(np.linalg.norm(x-y)<=1.55 for x,y in endpoints)
                foot=sum(views[i][k,5]==0 for i,k,p in run)
                if not tied and foot<.8*len(run) and not (agree>=.7*len(run) and hi<len(free)
                        and hi-run[-1][0]<=2 and score<3.2):continue
            path[:]=proposal
            keys={i:k for i,k,xy in run}
            a,b=run[0][0],run[-1][0]+1
            for i in range(a,b):
                supports[i,j]=[a,b,keys.get(i,-1),9]
                free[i,j]=False
