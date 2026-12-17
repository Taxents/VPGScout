"""Camera proof of a diving save, independent of a keeper's face or username.

A diving body alone is insufficient. We require a registered shot changing
direction at the keeper, a second measured leg escaping the goalmouth, and
independent player motion. The renderer and its estimates are not inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from ..tracking.ball import ground
from . import contact_motion, goal_motion


@dataclass(frozen=True,slots=True)
class Parry:
    slot: int
    tick: int
    impact: tuple[int,int]
    outgoing: tuple[tuple[int,int], ...]
    keeper: tuple[tuple[int,int], ...]

    def proof(self):
        return dict(impact=self.impact,after=self.outgoing,body=self.keeper)


def _distance(v):
    return np.sqrt(np.sum(v*v,axis=-1))


def _dive(w,s,v,point,q,side):
    """Match the same isolated keeper to an upright and a dropping torso."""
    t=q//5
    k=w.keeper(t,1-side)
    if (k is None or t<2 or not w.continuous(t-2,t)
            or not w.direct[t-2:t+1,k].all() or w.keeper(t-1,1-side)!=k
            or w.keeper(t-2,1-side)!=k or not w.identity.follows(t-2,t,k)):
        return
    d=_distance(w.xy[t,:22]-point)
    if d[k]>1.65 or np.any((np.arange(22)!=k)&w.physical[t,:22]&(d<3.)):
        return
    # A keeper moving through the shot can be closer one decision sample
    # before the impact than on the sample immediately after it.
    closest=min(d[k],_distance(w.xy[t-1,k]-point))
    if (_distance(w.xy[t,k]-w.xy[t-2,k])<.70 or closest>1.10
            or _distance(w.xy[t-2,k]-point)<closest+.45):
        return
    samples=[]
    for u in range(max(0,q-14),q+1):
        a=u//5
        if not w.direct[a,k] or v.group[u]!=v.group[q] or w.keeper(a,1-side)!=k:
            continue
        bodies=contact_motion.exposure_feet(s,u,v.legacy)
        if bodies is None:
            continue
        world=ground(bodies[:,:2],v.pose[u])
        dist=_distance(world-w.xy[a,k])
        dist[(bodies[:,3]<.52)|(bodies[:,2]<15.)]=np.inf
        idx=int(dist.argmin())
        if dist[idx]>1.75 or np.partition(dist,1)[1]<dist[idx]+.8:
            continue
        near=_distance(w.xy[a,:22]-world[idx])
        near[k]=np.inf
        if np.any((near<2.6)&w.physical[a,:22]):
            continue
        samples.append((u,idx,float(bodies[idx,2]),world[idx]))
    tall=[r for r in samples if .26<=v.times[q]-v.times[r[0]]<=.49]
    low=[r for r in samples if 0.<=v.times[q]-v.times[r[0]]<=.175]
    if len(tall)<2 or len(low)<2:
        return
    if not v.legacy and any(not any(r[0]%5==2 for r in part) for part in (tall,low)):
        return
    upright=float(np.median([r[2] for r in tall]))
    height=float(np.median([r[2] for r in low]))
    if (upright<24. or height>.82*upright or v.times[q]-v.times[low[-1][0]]>.115
            or _distance(low[-1][3]-point)>2.
            or _distance(low[-1][3]-tall[0][3])<.75):
        return
    return int(k),tuple((u,i) for u,i,_,_ in tall+low)


def _escape(v,refs,sign):
    """Reject an ambiguous continuation or a deflection that could still score."""
    q,k=np.asarray(refs).T
    p=v.floor[q,k]
    ray=(v.origin[q]-p)/v.height[q,None]
    goal=105. if sign>0 else 0.
    distance=sign*(goal-p[:,0])
    # A decisive return to the pitch cannot have passed the goal plane
    # first. For a forward parry, require measured clearance past the post
    # at all playable heights, with no preceding in-mouth observations.
    plane=sign*(goal-(p[:,0]+2.44*ray[:,0]))
    if (np.minimum(plane,distance)>.45).all() and distance[-1]>distance[0]+2.1:
        return True
    outside=np.maximum(distance,plane)<-.18
    possible=np.minimum(distance,plane)<=0.
    if outside.sum()<2 or not possible.any():
        return False
    offset=p[:,1]-34.
    high=offset+2.44*ray[:,1]
    return bool((np.minimum(offset,high)[possible]>4.25).all() or
                (np.maximum(offset,high)[possible]<-4.25).all())


def _outgoing(v,impact,incoming,sign):
    q,k=impact
    origin=v.floor[q,k]
    frames=np.arange(q+1,min(q+20,len(v.times)))
    frames=frames[v.group[frames]==v.group[q]]
    if len(frames)<8:
        return
    dt=v.times[frames]-v.times[q]
    xy=v.floor[frames]-origin
    quality=v.quality[frames]
    result=[]
    # Fit the outgoing leg on an actual endpoint. Require independent
    # interior samples and reject competing coherent continuations.
    for i,j in zip(*np.nonzero((quality>.65)&(dt[:,None]>=.235)&(dt[:,None]<=.42))):
        velocity=xy[i,j]/dt[i]
        speed=_distance(velocity)
        if not 4.<=speed<39.:
            continue
        residual=_distance(xy-velocity*dt[:,None,None])
        merit=quality*np.exp(-.5*(residual/.50)**2)
        slots=merit.argmax(1)
        ix=np.arange(len(frames))
        error=residual[ix,slots]
        eligible=(quality[ix,slots]>.5)&(error<.78)
        good=eligible&(ix<=i)
        if (good.sum()<max(7,.8*(i+1)) or good[:2].sum()<1
                or np.mean(error[good])>.39 or np.max(np.diff(ix[good]))>2):
            continue
        # Continue over one missing exposure using the measured local
        # speed. Keep only actual observations, never a fitted coordinate.
        seen=list(np.flatnonzero(good))
        for h in range(i+1,len(frames)):
            if h-seen[-1]>2:
                break
            first,last=seen[-5],seen[-1]
            step=(xy[last,slots[last]]-xy[first,slots[first]])/(dt[last]-dt[first])
            expected=xy[last,slots[last]]+step*(dt[h]-dt[last])
            adjust=_distance(xy[h]-expected)
            valid=(adjust<.82)&(quality[h]>.53)
            if not valid.any():
                continue
            best=int(np.argmax(np.where(valid,quality[h]*np.exp(-.5*(adjust/.44)**2),0.)))
            if np.any(valid&(_distance(xy[h]-xy[h,best])>.9)):
                break
            slots[h]=best
            seen.append(h)
        refs=tuple((int(frames[h]),int(slots[h])) for h in seen)
        result.append((velocity,refs,float(error[good].mean())))
    if not result:
        return
    velocity,refs,_=max(result,key=lambda r:(len(r[1]),-r[2]))
    if (any(_distance(velocity-a)>6. for a,_,_ in result)
            or _distance(incoming-velocity)<11.
            or velocity@incoming>.78*_distance(velocity)*_distance(incoming)
            or not _escape(v,refs,sign)):
        return
    return refs


def read(w,s,v,kick):
    """Resolve a sole physical turn without reading the score or actor."""
    m=kick.hit.motion
    goal=105. if m.sign>0 else 0.
    velocity=np.asarray(kick.velocity)
    path=kick.hit.path
    found=[]
    for pos in range(7,len(path)):
        impact=path[pos]
        q,j=impact
        point=v.floor[q,j]
        gap=(goal-point[0])*m.sign
        if not 1.65<=gap<=7. or abs(point[1]-34.)>3.66:
            continue
        aim=point[1]+(goal-point[0])*velocity[1]/velocity[0]
        if abs(aim-34.)>3.5:
            continue
        before=path[max(0,pos-9):pos+1]
        a,b=np.asarray(before).T
        dt=v.times[a]-v.times[q]
        # A low shot can decelerate or curve. Require the local incoming
        # fit to predict the held-out impact and agree with the launch.
        xy=v.floor[a,b]
        centred=dt[:-1]-dt[:-1].mean()
        incoming=centred@(xy[:-1]-xy[:-1].mean(0))/(centred@centred)
        expected=xy[:-1].mean(0)-dt[:-1].mean()*incoming
        mismatch=_distance(xy-expected-dt[:,None]*incoming)
        if (_distance(incoming-velocity)>5. or mismatch.mean()>.36
                or mismatch.max()>.72 or mismatch[-1]>.6):
            continue
        dive=_dive(w,s,v,point,q,kick.hit.side)
        if dive is None:
            continue
        after=_outgoing(v,impact,incoming,m.sign)
        if not after or not w.continuous(kick.start,after[-1][0]//5):
            continue
        if not goal_motion._registered(s,v,np.array([i for i,_ in after])):
            continue
        slot,body=dive
        outcome=Parry(slot,q//5,impact,after,body)
        found.append((float(mismatch.mean()),outcome))
    if (not found or len({p.slot for _,p in found})!=1
            or found[-1][1].impact[0]-found[0][1].impact[0]>2):
        return
    return min(found,key=lambda r:r[0])[1]
