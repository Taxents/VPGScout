"""Join fragmented detector tracks across short occlusions in a scoreboard fade."""
import numpy as np
from scipy.spatial.distance import cdist


def nodes(path,free,views,used):
    candidates={}
    for i,d in enumerate(views):
        pos=path[i+1]
        cost=cdist(pos,d[:,:2])
        for k,r in enumerate(d):
            s=int(r[2])
            if s<0 or (i,k) in used:continue
            ids=np.arange(11*s,11*s+11)
            near=ids[np.argsort(cost[ids,k])]
            j=int(near[0])
            if not free[i,j] or cost[j,k]>5.5:continue
            if cost[near[1],k]<cost[j,k]+.6:continue
            if min(cost[ids[~free[i,ids]],k],default=10)<1.65:continue
            candidates.setdefault(j,[]).append((i,k,r[:2],cost[j,k]))
    return candidates


def best(records):
    # Dynamic programming over increasing times. Each transition can bridge
    # at most two missing ticks. Prefer low acceleration and repeated sightings.
    costs=[]
    prev=[]
    velocity=[]
    for h,(t,k,p,offset) in enumerate(records):
        reward=2.5-.14*offset**2
        score=0.
        parent=-1
        v=None
        for g in range(h-1,-1,-1):
            u,_,q,_=records[g]
            dt=t-u
            if dt>3:break
            if dt==0:continue
            step=(p-q)/dt
            speed=np.linalg.norm(step)
            if speed>1.85:continue
            turn=np.linalg.norm(step-velocity[g]) if velocity[g] is not None else 0
            if turn>1.9:continue
            gain=costs[g]-.28*speed**2-.35*turn**2-.56*(dt-1)
            if gain>score:
                parent=g
                v=step
                score=gain
        costs.append(reward+score)
        prev.append(parent)
        velocity.append(v)
    index=int(np.argmax(costs))
    out=[]
    while index>=0:
        out.append(records[index])
        index=prev[index]
    return out[::-1]


def fit(old,run):
    n=len(old)
    times=np.array([r[0] for r in run])-run[0][0]+1
    goal=np.array([r[2] for r in run])
    w=np.full(n,.12)
    w[times]+=1
    D=np.diff(np.eye(n),2,axis=0)
    A=D[:,1:-1]
    rhs=-1.65*A.T@D@old
    rhs[times-1]+=goal-old[times]
    result=old.copy()
    result[1:-1]+=np.linalg.solve(np.diag(w[1:-1])+1.65*A.T@A,rhs)
    if np.max(np.linalg.norm(result[times]-goal,axis=1))>1.25:return
    if np.max(np.linalg.norm(np.diff(result,axis=0),axis=1))>2.65:return
    return result


def recover(path,weak,views,supports):
    from .state_tracklets import nearby
    free=weak.copy()
    used=set()
    for (i,j),record in supports.items():
        free[i,j]=False
        used.add((i,record[2]))
    for j,candidates in nodes(path,free,views,used).items():
        # No jump across an already credited sample, even if its reading
        # was temporarily obscured by a nearby teammate.
        split=np.cumsum(~free[:,j])
        for segment in np.unique(split):
            records=[r for r in candidates if split[r[0]]==segment]
            while len(records)>=4:
                run=best(records)
                if len(run)<4:break
                start,end=run[0][0],run[-1][0]+1
                records=[r for r in records if r[0]<start or r[0]>=end]
                if len(run)<.65*(end-start):continue
                old=path[start:end+2,j]
                proposal=fit(old,run)
                if proposal is None:continue
                temp=path.copy()
                temp[start:end+2,j]=proposal
                before=nearby(path,j,start,end+2)
                if np.any(nearby(temp,j,start,end+2)<np.minimum(.78,before)-1e-6):continue
                window=slice(max(0,start-1),end+3)
                def accel(x):return np.linalg.norm(np.diff(x[window,j],2,axis=0),axis=1)
                if accel(temp).max()>max(1.40,accel(path).max()):continue
                path=temp
                by_time={t:k for t,k,_,_ in run}
                for t in range(start,end):
                    k=by_time.get(t,-1)
                    supports[t,j]=[start,end,k,int(views[t][k,5]) if k>=0 else -1]
    return path,supports
