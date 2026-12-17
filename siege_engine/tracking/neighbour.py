"""Use simultaneous observed turns as a weak prior for longer player gaps."""
from __future__ import annotations

import numpy as np
from .smoother import weights


def observed_rows(track, direct, boundaries):
    seen = direct[:, :22] & (((track.disputes[:,None]>>np.arange(22,dtype=np.uint32))&1)==0)
    return seen & (track.sigma[:,:22]<=6)


def curved(track, reliable, slot, l, r, default, sd):
    """Interpolate independently first, then test for a coordinated change of direction.

    Neighbours have to be directly measured at both ends and on the tick
    being used. The residual is how far the *other* player actually moved
    away from their own independent two-sided prediction. No estimated or
    disputed point is allowed to influence a later repair.
    """
    n=r-l-1
    if n<9 or n>24:
        return default,sd
    flanks=np.r_[l-2:l+1,r:r+3]
    team=np.arange(slot//11*11,(slot//11+1)*11)
    clear=reliable[flanks[:,None],team].all(0)
    # A disputed exit often indicates merely a long bridge. Its position
    # still needs a measured trajectory, even though its account is unknown.
    flank=track.xy[flanks,slot]
    if not np.isfinite(flank).all() or (track.sigma[flanks,slot]>8).any():
        return default,sd
    speeds=np.linalg.norm(np.diff(flank,axis=0)[[0,1,3,4]],axis=1)
    if speeds.max()>2.2:
        return default,sd
    mat,_=weights(n,2,2)
    own=mat@flank
    mates=team[clear & (team!=slot)]
    if len(mates):
        anchors=track.xy[flanks[:,None],mates].transpose(1,0,2)
        expected=mat@anchors
        actual=track.xy[l+1:r,mates].transpose(1,0,2)
        valid=reliable[l+1:r,mates].T
        residual=np.where(valid[:,:,None],actual-expected,0.)
        size=np.linalg.norm(residual,axis=2,keepdims=True)
        residual*=np.minimum(1,7./np.maximum(size,.001))
        # Favour nearby teammates running at similar speeds at both ends.
        motion=(anchors[:,[2,5]]-anchors[:,[0,3]])*.5
        ours=(flank[[2,5]]-flank[[0,3]])*.5
        velocity=((motion-ours)**2).sum((1,2))
        distance=((expected-own)**2).sum(2)
        w=valid*np.exp(-distance/(25.**2)-velocity[:,None])
        delta=(w[:,:,None]*residual).sum(0)/(.5+w.sum(0))[:,None]
        # Do not let a single new sensor row kink an otherwise smooth path.
        smooth=np.pad(delta,((1,1),(0,0)))
        own+=.75*(.25*smooth[:-2]+.5*smooth[1:-1]+.25*smooth[2:])
    path=np.vstack((flank[2],own,flank[3]))
    speed=np.linalg.norm(np.diff(path,axis=0),axis=1)
    if (speed.max()>2.45 or (own<[-1.5,-1.5]).any() or (own>[106.5,69.5]).any()
            or not np.isfinite(own).all()):
        return default,sd
    uncertainty=np.hypot(sd,.25*np.linalg.norm(own-default,axis=1))
    return own,uncertainty
