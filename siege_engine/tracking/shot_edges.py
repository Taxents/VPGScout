"""Follow visible feet briefly where the shot loses its last reliable HUD fit.

A translated camera is only a hypothesis. Three measured anchors, optical
closure and independent body motion must agree. Temporary poses are discarded
unless they contribute a unique, actual camera detection. No point inferred
here can seed a later solve, ball measurement, interpolation or identity.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from .ball import ground
from .registration import trusted_radar
from .smoother import runs
from .timeline import CAMERA, CAMERA_OK, ESTIMATE, ORIGIN, PHASE, RESTART, SCALE, STOP


def _boundaries(track):
    cut = track.boundaries
    status = track.flags & (STOP | RESTART | PHASE)
    cut[1:] |= status[1:] != status[:-1]
    return cut


def confirmed(obs, radar, t, pose):
    """Require a measured starting grid with distinct HUD and body support."""
    data=obs.bodies[t]
    feet=ground(data[data[:,3]>.56,:2],pose)
    dots=radar[t]
    points=(dots[dots[:,2:4].max(1)>165,:2]-ORIGIN)*SCALE
    dist=cdist(feet,points)
    p,q=linear_sum_assignment(np.minimum(dist,3))
    return (dist[p,q]<1.65).sum()>=max(5,.50*min(len(feet),len(points)))


def plausible(obs, radar, t, u, current, previous):
    """Require a coherent crop over multiple independently measured bodies."""
    a,b=obs.bodies[t],obs.bodies[u]
    a=a[(a[:,3]>.56)&(a[:,2]>18)]
    b=b[(b[:,3]>.56)&(b[:,2]>18)]
    if min(len(a),len(b))<6:
        return False
    x=ground(a[:,:2],current)
    y=ground(b[:,:2],previous)
    dist=cdist(x,y)
    colour=cdist(a[:,4:7],b[:,4:7])
    ratio=a[:,2,None]/b[None,:,2]
    near=(dist<2.1)&(colour<95.)&(ratio>.72)&(ratio<1.38)
    p,q=linear_sum_assignment(np.where(near,dist,200.))
    if near[p,q].sum()<max(5,.64*min(len(x),len(y))):
        return False
    # A stalled surface can repeat a perfect field transform. A new play
    # sample also needs independently moving silhouettes.
    if (near[p,q]&(dist[p,q]>.13)).sum()<3:
        return False
    if np.mean(((x<[-3.,-4.])|(x>[108.,72.])).any(1))>.12:
        return False
    lines=obs.lines[t].astype(float)
    sides=lines[(abs(lines[:,0]-lines[:,2])>130)&(abs(lines[:,1]-lines[:,3])<=1)]
    if len(sides)>=2:
        # A visible pair of area boundaries constrains zoom independently
        # of the camera principal point. Never extend across a zoom drift.
        ys=ground(sides[:,:2],current)[:,1]
        top=ys[abs(ys-13.84)<4.]
        bottom=ys[abs(ys-54.16)<4.]
        if len(top) and len(bottom) and (abs(np.median(top)-13.84)>1.65 or
                abs(np.median(bottom)-54.16)>1.65):
            return False
    dots=radar[t]
    points=(dots[dots[:,2:4].max(1)>165,:2]-ORIGIN)*SCALE
    if len(points)>=5:
        dist=cdist(x,points)
        p,q=linear_sum_assignment(np.minimum(dist,3))
        if (dist[p,q]<2.1).sum()<max(3,.42*min(len(points),len(x))):
            return False
    return True


def extend(track, obs):
    """Propose a bounded, translation-only pose from either verified flank."""
    motion=getattr(obs,'motion',None)
    if motion is None:
        return np.zeros(len(track.pts),bool)
    radar=trusted_radar(track,obs.radar)
    pose=track.camera
    live=track.live
    cut=_boundaries(track)
    n=len(pose)
    shot=np.cumsum(cut)
    trusted=(live & (pose[:,3]<.95) & np.isfinite(pose).all(1)
             & (pose[:,5]>.2) & (pose[:,2]>0))
    # A rotating lens cannot safely be extended by a translation alone.
    if track.yaw is not None:
        trusted &= track.yaw == 0.
    clear=live & np.isfinite(pose[:,0])
    todo=live & ~clear
    for first,pivot,last in track.meta.get('formation_resets',()):
        todo[first:last]=False
    high=((motion[:,2]>=19)&(motion[:,3]>=0)&(motion[:,3]<1.9)&~cut
          &np.isfinite(motion).all(1)&(np.abs(motion[:,:2])<=256).all(1))
    feet=(obs.bodies[:,:,3]>.56).sum(1)
    votes=np.full_like(pose,np.nan)
    conflict=np.zeros(n,bool)
    support=np.zeros(n,np.uint8)
    gaps=list(runs(todo))
    for direction in (-1,1):
        for a,b in gaps:
            two_ended=(a>0 and b<n and shot[a-1]==shot[b] and clear[a-1] and clear[b])
            if two_ended and b-a<=10:
                continue
            start=a if direction>0 else b-1
            base=start-direction
            prior=base-2*direction
            if (not 0<=base<n or not 0<=prior<n or shot[base]!=shot[prior] or
                    not trusted[base] or not trusted[prior] or not trusted[base-direction]):
                continue
            if abs(pose[base,2]-pose[prior,2])>.0025:
                continue
            if not confirmed(obs,radar,base,pose[base]):
                continue
            projected=pose[base].astype(float)
            def pan(t):
                d=motion[t,:2]
                depth=1.+d[1]*projected[4]
                if depth<.5:
                    return np.full(2,np.inf)
                shift=-d*SCALE*projected[2]/depth
                shift[1]/=projected[5]
                return shift
            at=max(base,base-direction)
            if not high[at] or np.linalg.norm(pose[base,:2]-pose[base-direction,:2]-direction*pan(at))>.65:
                continue
            last=projected.copy()
            travel=0.
            for k in range(min(10,b-a)):
                t=start+direction*k
                at=max(t,t-direction)
                if not high[at] or feet[t]<4:
                    break
                shift=pan(at)
                # The flow model fits translation. The farther the camera
                # has panned, the less defensible a fixed zoom becomes.
                travel+=np.linalg.norm(shift)
                if travel>3.0:
                    break
                projected[:2]+=direction*shift
                if (projected[:2]<[0.,0.]).any() or (projected[:2]>[105.,68.]).any():
                    break
                projected[3]=1.52+.035*k
                if not plausible(obs,radar,t,t-direction,projected,last):
                    break
                last=projected.copy()
                if support[t] and np.linalg.norm(votes[t,:2]-projected[:2])>1.45:
                    conflict[t]=True
                else:
                    votes[t]=projected
                    support[t]+=1
    for a,b in gaps:
        if not (a>0 and b<n and shot[a-1]==shot[b] and clear[a-1] and clear[b]):
            continue
        if conflict[a:b].any():
            conflict[a:b]=True
    use=(support>0)&~conflict
    pose[use]=votes[use]
    track.flags[use]|=CAMERA_OK
    return use


def recover(track, obs, appearance):
    """Append camera detections at a genuine end of an existing trajectory.

    Neither these measured bodies nor their provisional camera poses enter
    the optimization or create interpolation opportunities. Estimates can
    be replaced only on the one-sided margins of the same anonymous path.
    """
    if appearance is None:
        return 0
    edges=extend(track,obs)
    n=len(edges)
    if not edges.any():
        return 0
    sensor=obs.bodies
    camera=track.camera
    hud=trusted_radar(track,obs.radar)
    xy=ground(sensor[:,:,:2],track.pose()[:,None,:]).astype(np.float32)
    good=((sensor[:,:,3]>.34)&(xy[:,:,0]>-1)&(xy[:,:,0]<106)&
          (xy[:,:,1]>-1)&(xy[:,:,1]<69)&(camera[:,3:4]<1.9))
    shirt=appearance.project(xy,edges)
    active=edges[:,None]&good&(sensor[:,:,3]>.64)&(shirt>=0)
    supported=track.supported[:,:22]
    cut=_boundaries(track)
    shots=np.r_[np.flatnonzero(cut),n]
    times=np.cumsum(cut)-1
    estimates=np.zeros_like(supported)
    for j,u,v,_,_,why in track.repairs:
        if j<22 and why==5 and v==u+1:
            estimates[u,j]=True
    possible=(~supported)|(estimates&(track.source[:,:22]==ESTIMATE))
    # Do not let a new point stand in for an already observed subject,
    # including a HUD candidate not chosen by the primary optimizer.
    for t in np.flatnonzero(edges):
        hits=active[t]
        rows=hud[t]
        dots=(rows[rows[:,2:4].max(1)>127,:2]-ORIGIN)*SCALE
        body=xy[t]
        if len(dots):
            hits&=~(cdist(body,dots)<2.).any(1)
        neighbors=cdist(body,body)
        np.fill_diagonal(neighbors,999.)
        hits&=~((neighbors<2.5)&good[t][None]).any(1)
    groups=_paths(track,hud,edges,active,xy,shirt,possible,estimates,cut,times,shots)
    return _commit(track,edges,groups,active,xy,times)


def _paths(track,hud,edges,active,xy,shirt,possible,estimates,cut,times,shots):
    """Only join to a player whose last two anchors end at this margin."""
    n=len(edges)
    direct=track.direct[:,:22]
    supported=track.supported[:,:22]
    groups=[]
    for a,b in runs(edges):
        for direction in (1,-1):
            start=a if direction==1 else b-1
            base=start-direction
            prior=base-direction
            if not (0<=prior<n and times[prior]==times[start]):
                continue
            lo,hi=shots[times[start]:times[start]+2]
            remaining=slice(start,hi) if direction==1 else slice(lo,start+1)
            valid=direct[base]&direct[prior]&~direct[remaining].any(0)
            valid&=~cut[base if direction>0 else prior]
            verified=np.zeros(22,bool)
            for at in (base,prior):
                p=track.xy[at,:22]
                dist=cdist(p,p)
                np.fill_diagonal(dist,999.)
                valid&=~((dist<3.3)&supported[at,None]).any(1)
                # A referee can move like a player and wear a similar kit.
                # The departing body needs its own, unambiguous HUD partner.
                dots=hud[at]
                score=dots[:,2:4].astype(np.int16)
                high=(score.max(1)>165)&(np.ptp(score,axis=1)>42)
                near=cdist(p,(dots[:,:2]-ORIGIN)*SCALE)<1.65
                same=np.arange(22)[:,None]//11==score.argmax(1)[None]
                aligned=(near&high[None]&same).any(1)&((near&high[None]).sum(1)==1)
                verified|=aligned&(track.source[at,:22]==CAMERA)
            valid&=verified
            choices={j:[] for j in np.flatnonzero(valid)}
            last=track.xy[base,:22].copy()
            delta=last-track.xy[prior,:22]
            for step in range(b-a):
                t=start+step*direction
                if times[t]!=times[start]:
                    break
                slots=np.flatnonzero(valid&possible[t])
                ids=np.flatnonzero(active[t])
                if not len(slots) or not len(ids):
                    break
                measured=xy[t,ids]
                dist=cdist(last[slots],measured)
                innovation=cdist(last[slots]+.74*delta[slots],measured)
                compatible=shirt[t,ids][None,:]==(slots//11)[:,None]
                match=compatible&(dist<1.85)&(innovation<1.5)
                single=match&(match.sum(0)==1)[None,:]&(match.sum(1)==1)[:,None]
                valid[:]=False
                for i,k in zip(*np.nonzero(single),strict=True):
                    j=slots[i]
                    point=measured[k]
                    occupied=supported[t].copy()
                    occupied[j]=False
                    if (np.linalg.norm(track.xy[t,:22][occupied]-point,axis=1)<1.9).any():
                        continue
                    if estimates[t,j] and np.linalg.norm(point-track.xy[t,j])>2.2:
                        continue
                    valid[j]=True
                    delta[j]=point-last[j]
                    last[j]=point
                    choices[j].append((t,j,ids[k]))
            for path in choices.values():
                if len(path)>=2:
                    groups.append(path)
    return groups


def _commit(track,edges,groups,active,xy,times):
    """Resolve both directions before writing any measurement or pose."""
    n=len(edges)
    camera=track.camera
    added=np.zeros((n,22),bool)
    supported=track.supported[:,:22]
    # Both temporal directions must agree not to reuse any measured foot.
    count=np.zeros_like(active,np.uint8)
    claims=np.zeros_like(added,np.uint8)
    for path in groups:
        for i,j,k in path:
            count[i,k]+=1
            claims[i,j]+=1
    for path in groups:
        if any(count[t,k]>1 or claims[t,j]>1 for t,j,k in path):
            continue
        t,j,k=path[-1]
        step=t-path[-2][0]
        if (0<=t+step<n and times[t+step]==times[t] and supported[t+step,j]
                and np.linalg.norm(track.xy[t+step,j]-xy[t,k])>2.6):
            continue
        for t,j,k in path:
            added[t,j]=True
            track.xy[t,j]=xy[t,k]
            track.source[t,j]=CAMERA
            track.sigma[t,j]=min(254,int(np.ceil(10*camera[t,3])))
            track.disputes[t]|=1<<j
    unused=edges&~added.any(1)
    track.flags[unused]&=np.uint8(255-CAMERA_OK)
    camera[unused]=np.nan
    if added.any():
        track.repairs=[r for r in track.repairs if not
                       (r[0]<22 and r[5]==5 and added[r[1],r[0]])]
    return int(added.sum())
