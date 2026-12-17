"""Display-only inferences. Never turn reconstructed movement into an event cue."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from .smoother import ball_boundaries, runs, local_path
from .neighbour import observed_rows, curved
from .occupancy import refine as refine_occupancy
from .timeline import REFERENCE, ESTIMATE, BRIDGE


def doubtful_return(z, observed, left, right, source=None):
    """Keep anonymous estimates when a gap cannot safely carry an identity.

    An isolated hit can stitch a series of short gaps into a long disappearance.
    Require direct velocity evidence on both flanks of every short bridge.
    """
    dt = right-left
    if dt > 4 or left == 0 or right+1 == len(z):
        return True
    if not (observed[left-1] and observed[left] and observed[right] and observed[right+1]):
        return True
    if source is not None and dt > 2 and source[left]!=source[right]:
        # A camera/radar handover needs a shared observation or a fresh cue.
        return True
    displacement = z[right]-z[left]
    before = displacement-dt*(z[left]-z[left-1])
    after = displacement-dt*(z[right+1]-z[right])
    # Compare integrated error in metres. Include sensor error and the
    # displacement allowed by 6 m/s² of acceleration over the missing time.
    bound = 1.5+3*(dt/6.)**2
    return np.dot(before,before)>bound**2 or np.dot(after,after)>bound**2


def sudden_switches(track, direct, boundaries):
    """Withhold identity through an implausible step between measured bodies."""
    measured = direct[:,:22]
    linked = measured[1:] & measured[:-1] & ~boundaries[1:,None]
    motion = np.diff(track.xy[:,:22], axis=0)
    speed2 = np.sum(motion*motion, axis=2)
    # An extreme individual sample or a sideways leap followed and preceded
    # by unrelated velocities may belong to a different measured footballer.
    # Keep both observations and break identity continuity only.
    uncertain = linked & (speed2>2.1**2)
    change = np.diff(motion, axis=0)
    bend = (np.sum(change*change, axis=2)>1.8**2) & linked[1:] & linked[:-1]
    uncertain[1:-1] |= (speed2[1:-1]>1.5**2) & bend[:-1] & bend[1:]
    noisy = (track.sigma[1:,:22]>=5) | (track.sigma[:-1,:22]>=5)
    uncertain[1:-1] |= noisy[1:-1] & (speed2[1:-1]>1.2**2) & bend[:-1] & bend[1:]
    t, j = np.nonzero(uncertain)
    np.bitwise_or.at(track.disputes, t+1, (1<<j).astype(np.uint32))


def competing_paths(track, direct, supported, boundaries):
    """Keep ambiguous positions anonymous under joint sensor uncertainty."""
    t, j = np.nonzero(supported[:,:22] & ~direct[:,:22])
    for i in range(0,len(t),16384):
        chunk=slice(i,i+16384)
        contest(track,direct,supported,boundaries,t[chunk],j[chunk])


def contest(track,direct,supported,boundaries,t,j):
    ids = (j//11*11)[:,None]+np.arange(11)
    other = t[:,None]
    movement = track.xy[t,j,None] - track.xy[other,ids]
    dist = np.sum(movement*movement,axis=2)
    sigma = np.hypot(track.sigma[t,j,None].astype(np.float32),track.sigma[other,ids])
    radius = .9+np.minimum(2.4,.30*sigma)
    within = ((dist < radius*radius) & (ids != j[:,None]) & supported[other,ids])
    row,col = np.nonzero(within)
    if not len(row):
        return
    at = t[row]
    k = ids[row,col]
    np.bitwise_or.at(track.disputes,at,(1<<j[row]).astype(np.uint32))
    # A stable direct track has evidence independent of the uncertain player.
    # Break it only on a genuine overlap, a gap or a velocity discontinuity.
    prev = np.maximum(0,at-1)
    following = np.minimum(len(boundaries)-1,at+1)
    stable = (direct[prev,k]&direct[at,k]&direct[following,k]&
              ~boundaries[at]&~boundaries[following]&(at!=following))
    bend = track.xy[prev,k]-2*track.xy[at,k]+track.xy[following,k]
    changed = (dist[row,col]<.9**2) | ~stable | (np.sum(bend*bend,axis=1)>1.15**2)
    np.bitwise_or.at(track.disputes,at[changed],(1<<k[changed]).astype(np.uint32))


def complete(track, *, withheld=None):
    """Fill physically possible gaps, with a stricter, separate identity mask.

    A pair crossing can leave two anonymous bodies visible while the mapping
    to accounts is unresolved. Both trajectories are kept. The dispute mask
    makes both paths ineligible for identity transfer through the crossing.
    """
    boundaries = track.boundaries
    ball_cuts = ball_boundaries(track)
    cuts = np.flatnonzero(boundaries)
    live = track.live
    supported = track.supported
    direct = track.direct
    sudden_switches(track, direct, boundaries)
    reliable = observed_rows(track, direct, boundaries)
    refinements = []
    for a,b in zip(cuts,np.r_[cuts[1:],len(boundaries)],strict=True):
        if not live[a]:
            continue
        for j in range(23):
            ball = j == 22
            z = track.xy[a:b,j]
            present = np.flatnonzero(supported[a:b,j])
            if not len(present):
                continue
            h = np.flatnonzero(np.diff(present)>1)
            for k in h:
                l,r = int(present[k]),int(present[k+1])
                n = r-l-1
                dist = np.linalg.norm(z[l]-z[r])
                if ball:
                    allowed = (n<=6 and dist<=min(6.7*(n+1),22)
                               and not ball_cuts[a+l+1:a+r+1].any())
                else:
                    # Interpolating through a verified non-player would
                    # recreate the very path the shirt and HUD vetoed.
                    if withheld is not None and withheld[a+l+1:a+r,j].any():
                        continue
                    # The native graph can connect samples at most 24 ticks
                    # apart. A later occupant of this slot starts a new path.
                    allowed = (n+1<=24 and dist<=min(2.94*(n+1),1.69*(n+1)+1.4))
                if not allowed:
                    continue
                lo = max(0,l-2)
                hi = min(len(z),r+3)
                if ball:
                    # Do not let a previous restart contribute a velocity
                    # sample to an otherwise unambiguous in-play bridge.
                    if ball_cuts[a+lo+1:a+l+1].any():
                        lo = l
                    if ball_cuts[a+r+1:a+hi].any():
                        hi = r+1
                if not supported[a+lo:a+l,j].all():
                    lo = l
                if not supported[a+r+1:a+hi,j].all():
                    hi = r+1
                path,sd = local_path(z,l+1,r,lo,hi,ball=ball)
                if (not ball and n>=9 and l-lo==2 and hi-r==3 and
                        direct[a+lo:a+l+1,j].all() and direct[a+r:a+hi,j].all()):
                    path,sd = curved(track,reliable,j,a+l,a+r,path,sd)
                    revised,uncertainty = refine_occupancy(track,reliable,j,a+l,a+r,path,sd)
                    if revised is not path:
                        refinements.append((a+l+1,a+r,j,revised,uncertainty))
                chain = np.vstack((z[l],path,z[r]))
                if np.any(np.linalg.norm(np.diff(chain,axis=0),axis=1)>(7.38 if ball else 2.97)):
                    path = np.linspace(z[l],z[r],n+2)[1:-1]
                sl = slice(a+l+1,a+r)
                if not ball:
                    if (doubtful_return(z,direct[a:b,j],l,r,track.source[a:b,j]) or
                            np.any(track.disputes[a+l:a+r+1]&(1<<j))):
                        track.disputes[sl] |= 1<<j
                z[l+1:r] = path
                track.source[sl,j] = BRIDGE if n<=8 else ESTIMATE
                # The local RTS model treats measured endpoints as fixed.
                # Preserve their absolute registration error in world units.
                floor = 4 if ball else max(4,track.sigma[a+l,j],track.sigma[a+r,j])
                track.sigma[sl,j] = np.clip(np.ceil((sd+.28)*10),floor,254)
                supported[sl,j] = True
                track.repairs.append([j,int(a+l+1),int(a+r),int(a+l),int(a+r),4])
            # Short one-sided extrapolation requires sequential genuine hits.
            for t,sign in ((int(present[0]),-1),(int(present[-1]),1)):
                back = t-sign
                if (not 0<=back<len(z) or not direct[a+t,j] or not direct[a+back,j]):
                    continue
                if ball and ball_cuts[a+max(t,back)]:
                    continue
                v = z[t]-z[back]
                speed = np.linalg.norm(v)
                if speed > (4.4 if ball else 1.8):
                    continue
                extent = min(t if sign<0 else b-a-1-t,2 if ball else 5)
                for step in range(1,extent+1):
                    pred = z[t]+v*((1-.74**step)/.26)
                    value = t+sign*step
                    if not ball and withheld is not None and withheld[a+value,j]:
                        break
                    if ball and ball_cuts[a+max(value,value-sign)]:
                        break
                    if np.any(pred<[-2,-2]) or np.any(pred>[107,70]):
                        break
                    z[value] = pred
                    track.source[a+value,j] = ESTIMATE
                    if ball:
                        track.sigma[a+value,j] = 6+step*12
                    else:
                        track.sigma[a+value,j] = min(254,max(6,int(track.sigma[a+t,j]))+6*step)
                        if (track.disputes[a+t]|track.disputes[a+back])&(1<<j):
                            track.disputes[a+value] |= 1<<j
                    supported[a+value,j] = True
                    track.repairs.append([j,int(a+value),int(a+value+1),int(a+back),int(a+t),5])
    competing_paths(track, direct, supported, boundaries)
    # Moving an estimate away from a teammate must not clear an ambiguity
    # that the unadjusted evidence raised. A new contest can only add masks.
    for a,b,j,path,uncertainty in refinements:
        track.xy[a:b,j] = path
        prior = track.sigma[a:b,j]
        prior[:] = np.maximum(prior,np.minimum(254,np.ceil((uncertainty+.28)*10)))
        track.disputes[a:b] |= 1<<j
        contest(track,direct,supported,boundaries,np.arange(a,b),np.full(b-a,j))
    return track


# A neutral anonymous 3-5-2 for completely unobserved tracks, shown as a
# reference only. The detector never assigns people to these coordinates.
BASE = np.array([[6,34],[27,14],[24,34],[27,54],[45,5],[43,24],[37,34],[43,44],
                 [45,63],[61,25],[61,43]],np.float32)


def display_references(track):
    """Complete the visual surface, leaving unobserved positions explicitly grey."""
    live = track.live
    boundaries = track.boundaries
    cuts = np.flatnonzero(boundaries)
    supported = track.supported
    for a,b in zip(cuts,np.r_[cuts[1:],len(boundaries)],strict=True):
        if not live[a]:
            continue
        for j in range(23):
            keep = np.flatnonzero(supported[a:b,j])
            if not len(keep):
                continue
            missing = np.flatnonzero(~supported[a:b,j])
            if len(missing):
                for axis in (0,1):
                    track.xy[a+missing,j,axis] = np.interp(missing,keep,track.xy[a+keep,j,axis])
                track.source[a+missing,j] = REFERENCE
                track.sigma[a+missing,j] = 255
        for side in range(2):
            slots = np.arange(side*11,(side+1)*11)
            found = supported[a:b,slots].any(0)
            if np.all(found):
                continue
            p = track.xy[a:b,slots[found]].mean(axis=0)
            reverse = np.median(p[:,0])>52.5 if len(p) else bool(side)
            shape = BASE.copy()
            if reverse:
                shape[:,0] = 105-shape[:,0]
            occupied = linear_sum_assignment(cdist(p,shape))[1] if len(p) else []
            free = np.delete(shape,occupied,axis=0)
            track.xy[a:b,slots[~found]] = free
            track.sigma[a:b,slots[~found]] = 255
            track.source[a:b,slots[~found]] = REFERENCE
        if not supported[a:b,22].any():
            xy = np.median(track.xy[a:b,:22],axis=1)
            track.xy[a:b,22] = xy
            track.source[a:b,22] = REFERENCE
            track.sigma[a:b,22] = 255
    return track
