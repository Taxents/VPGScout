"""Verify measured kickers and throwers outside the pitch from a physical release."""
import numpy as np
from .timeline import ORIGIN, SCALE


def exterior(track, obs, hud, xy, valid, shirt, kit, pointer):
    observed=np.zeros_like(valid)
    resets=track.meta.get("formation_resets",())
    if not resets or obs.markers is None or obs.edge_ball is None:
        return observed
    x,y=xy.transpose(2,0,1)
    halo=((x>=-5.)&(x<=110.)&(y>=-6.)&(y<=74.)&~valid)
    edge=halo&pointer&(shirt>=0)&(obs.bodies[:,:,3]>.40)&(track.camera[:,3:4]<1.5)
    if not edge.any():
        return observed
    marker=obs.markers[:,:,2].astype(int)
    stops=np.r_[np.flatnonzero(track.boundaries),len(edge)]
    for _,pivot,start in resets:
        stop=min(pivot+72,int(stops[np.searchsorted(stops,pivot,side='right')]))
        if stop<=start:continue
        t,k=np.nonzero(edge[start:stop])
        t+=start
        if len(t)<4:continue
        codes=shirt[t,k]*16+marker[t,k]
        for code in np.unique(codes):
            ids=np.flatnonzero(codes==code)
            # A double detection of the same indicator is not two witnesses.
            times=t[ids]
            counts=np.bincount(times-start)
            ids=ids[counts[times-start]==1]
            dt=np.diff(t[ids])
            distance=np.linalg.norm(np.diff(xy[t[ids],k[ids]],axis=0),axis=1)
            breaks=(dt>6)|(distance>np.minimum(4.5,1.+1.3*dt))
            for group in np.split(ids,np.flatnonzero(breaks)+1):
                if len(group)<4:continue
                tick,body=t[group],k[group]
                p=xy[tick,body]
                side=code//16
                if (kit[tick,body]==side).sum()<2:continue
                # The exterior ball is contextual evidence only. No player
                # coordinate is copied from that measurement.
                prior=obs.edge_ball[start:tick[-1]+1]
                dots=(prior[:,:,:2]-ORIGIN)*SCALE
                dist=np.linalg.norm(dots-p[0],axis=2)
                close=(prior[:,:,2]>.68)&(dist<6.)
                good=np.flatnonzero(close.any(1))
                if len(good)<3:continue
                best=np.where(close,dist,999.).argmin(1)
                anchors=dots[good,best[good]]
                centre=np.median(anchors,axis=0)
                if (np.linalg.norm(anchors-centre,axis=1)<1.4).sum()<max(3,.7*len(anchors)):
                    continue
                approach=np.linalg.norm(p-centre,axis=1)
                # A thrower can stand still for several seconds, then walk
                # outside the line before entering. Verify the stationary
                # setup by a repeatable, independent kit and ball pairing.
                line=0. if centre[1]<34. else 68.
                sign=-1. if line==0. else 1.
                holding=np.isin(tick,start+good)
                throw=(holding.sum()>=3 and 5.<centre[0]<100. and .35<(centre[1]-line)*sign<4.2 and
                       ((p[:,1]-line)*sign>.9).all() and
                       np.median(approach)<3.15 and
                       np.ptp(p[holding,0])<2.1 and
                       (kit[tick,body]==side).sum()>=max(3,len(tick)*.5) and
                       np.median(np.abs(p[holding,0]-centre[0]))<1.6)
                if not throw and (approach[-1]>3.2 or approach[-1]+.6>approach[0]):continue
                # The release is a new, moving track entering from outside.
                # A teammate who is already standing inside the corner cannot
                # corroborate an extra sideline body.
                if throw:
                    same_side=(codes==code)&(abs(xy[t,k,0]-centre[0])<2.8)
                    duplicate=np.bincount(t[same_side]-start)>1
                    if duplicate.sum()>=2:
                        # Repeated, differently clipped boxes under the same
                        # marker leave the thrower's contact point unresolved.
                        continue
                    if not thrown_return(obs,hud,xy,valid,shirt,kit,side,
                                         int(tick[-1]),stop,p[-1],line,sign):
                        continue
                elif not inward_return(obs,hud,xy,valid,shirt,pointer,marker,side,
                                       code%16,int(tick[-1]),stop,p[-1]):
                    continue
                duplicates=(valid[tick]&(np.linalg.norm(xy[tick]-p[:,None],axis=2)<1.55)).any(1)
                observed[tick[~duplicates],body[~duplicates]]=True
    return observed


def thrown_return(obs,hud,xy,valid,shirt,kit,side,last,stop,point,line,sign):
    """Require a measured, isolated path from the throw line into play."""
    span=slice(max(0,last-2),last+1)
    occupied=valid[span]&(shirt[span]==side)
    if (occupied & (np.linalg.norm(xy[span]-point,axis=2)<3.7)).any():
        return False
    previous=point
    when=last
    release=None
    for t in range(last+1,min(stop,last+25)):
        if t-when>3:
            break
        inside=((kit[t]==side)&((shirt[t]<0)|(shirt[t]==side))&
                (obs.bodies[t,:,3]>.48))
        positions=xy[t,inside]
        distance=np.linalg.norm(positions-previous,axis=1)
        candidates=positions[distance<.55+1.30*(t-when)]
        if not len(candidates):
            scores=hud[t,:,2:4].astype(np.int16)
            high=(scores[:,side]>188)&(scores[:,side]>scores[:,1-side]+52)
            pos=(hud[t,high,:2]-ORIGIN)*SCALE
            candidates=pos[np.linalg.norm(pos-previous,axis=1)<.7+1.18*(t-when)]
        if len(candidates)>1:
            break
        if not len(candidates):
            continue
        previous=candidates[0]
        when=t
        if (previous[1]-line)*sign>.65:
            continue
        if release is None:
            release=previous
        elif ((previous[1]-line)*sign<=0. and
              np.linalg.norm(previous-point)>2. and
              np.linalg.norm(previous-release)>.55):
            return True
    return False


def inward_return(obs,hud,xy,valid,shirt,pointer,marker,side,colour,last,stop,point):
    span=slice(max(0,last-2),last+1)
    occupied=valid[span]&pointer[span]&(marker[span]==colour)&(shirt[span]==side)
    if (occupied & (np.linalg.norm(xy[span]-point,axis=2)<3.7)).any():
        return False
    previous=point
    when=last
    first=None
    for t in range(last+1,min(stop,last+6)):
        if t-when>2:
            break
        inside=(valid[t]&pointer[t]&(marker[t]==colour)&(shirt[t]==side)&
                (obs.bodies[t,:,3]>.45))
        positions=xy[t,inside]
        dots=hud[t]
        sides=dots[:,2:4].astype(np.int16)
        match=(sides[:,side]>185)&(sides[:,side]>sides[:,1-side]+28)
        world=(dots[match,:2]-ORIGIN)*SCALE
        distance=np.linalg.norm(positions-previous,axis=1)
        radius=.8+1.55*(t-when)
        if not (distance<radius).any():
            positions=world
            distance=np.linalg.norm(positions-previous,axis=1)
        candidates=positions[distance<radius]
        if len(candidates)>1:
            return False
        if not len(candidates):
            continue
        previous=candidates[0]
        when=t
        if first is None:
            first=previous
        elif (np.linalg.norm(first-previous)>.55 and
              np.linalg.norm(point-previous)>1.3 and
              (previous>=[0.,0.]).all() and (previous<=[105.,68.]).all()):
            return True
    return False
