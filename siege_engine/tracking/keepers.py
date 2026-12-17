"""Use a sustained HUD trajectory to disambiguate a goalkeeper in an outfield colour."""
import numpy as np
from .timeline import ORIGIN, SCALE


def orientation(track, radar):
    p = (radar[:,:,:2]-ORIGIN)*SCALE
    x,y=p.transpose(2,0,1)
    home=np.minimum(x,105.-x)
    across=np.abs(y-34.)
    scores=radar[:,:,2:4]
    q=scores.max(2)
    side=scores.argmax(2)
    reverse=side^(x>52.5)
    near=(home<16.5)&(across<9.)&(q>185)&track.live[:,None]
    w=np.where(near,(q.astype(float)-120.)/135.*np.exp(-home/15.-across/6.),0.)
    votes=np.stack([np.where(reverse==j,w,0.).max(1) for j in (0,1)],axis=1)
    n=len(p);t=np.arange(n)
    cut=track.boundaries
    starts=np.maximum.accumulate(np.where(cut,t,0))
    stops=np.minimum.accumulate(np.r_[np.where(cut[1:],t[:-1]+1,n),n][::-1])[::-1]
    low,high=np.maximum(t-120,starts),np.minimum(t+121,stops)
    total=np.vstack([np.zeros((1,2)),np.cumsum(votes,axis=0)])
    strength=total[high]-total[low]
    good=(strength.max(1)>4.)&(strength.max(1)>2.*strength.min(1))
    return np.where(good,strength.argmax(1),-1)


def protected_glyphs(track, radar):
    """Vote on play direction using only measured positions inside a shot.

    An isolated weak reading or an outfielder racing into an occupied box
    provides no role evidence. A goalkeeper need not have a unique colour.
    """
    orient = orientation(track, radar)
    xy = ((radar[:, :, :2]-ORIGIN)*SCALE).astype(np.float32)
    n = len(xy)
    q = radar[:, :, 2:4]
    team = q.argmax(2)
    score = q.max(2)
    free = np.zeros_like(score, dtype=bool)
    t = np.arange(n)
    shot = np.cumsum(track.boundaries)
    for side in (0, 1):
        x = np.where(orient[:, None]==side, xy[:, :, 0], 105.-xy[:, :, 0])
        y = abs(xy[:, :, 1]-34.)
        near = np.where((team==side)&(score>150), x*x+y*y, 1e5)
        first = near.argmin(1)
        p = xy[t, first]
        d = np.sqrt(near[t, first])
        second = np.sqrt(np.partition(near, 1, axis=1)[:, 1])
        overlap = (((xy-p[:, None])**2).sum(2)<1.9**2) & (score>150)
        good = ((orient>=0)&(d<19.)&(x[t, first]<16.5)&(y[t, first]<16.5)&
                (second>d+2.)&(score[t, first]>=205)&(overlap.sum(1)==1))
        before, after = np.zeros(n, np.int8), np.zeros(n, np.int8)
        for lag in (1, 2, 3, 4):
            adjacent = ((shot[lag:]==shot[:-lag]) & good[lag:] & good[:-lag] &
                        (((p[lag:]-p[:-lag])**2).sum(1)<(.9+1.22*lag)**2))
            before[lag:] += adjacent
            after[:-lag] += adjacent
        protect = good & (before>0) & (after>0) & (before+after>=3)
        free[t[protect],first[protect]] = True
    return free
