"""Local camera stabilization from registered feet and camera-relative motion.

The transform is only supported inside one continuous broadcast shot. A
sequence with no absolute registration never acquires a world position from
image flow alone. A robust banded fit controls false alignments and zoom.
"""
from __future__ import annotations

import numpy as np
from scipy.linalg import solveh_banded


def relative(observations, ray, valid, scale, cuts):
    """Estimate translation from the modal displacement of the visible cloud.

    A kit and height check limits cross-team matches. The centre of a pan can
    be biased by a coordinated run. This measurement is used only as a short
    relative constraint between independently registered endpoints.
    """
    count=len(ray)
    movement=np.zeros((count,2),np.float32)
    quality=np.zeros(count,np.float32)
    body=observations.bodies
    for lo in range(1,count,192):
        hi=min(count,lo+192)
        a,b=slice(lo-1,hi-1),slice(lo,hi)
        p,q=ray[a],ray[b]
        factor=(scale[a]+scale[b])*.5
        dx=(p[:,:,None,0]-q[:,None,:,0])*factor[:,None,None]
        dy=(p[:,:,None,1]-q[:,None,:,1])*factor[:,None,None]
        distance=dx*dx+dy*dy
        eligible=valid[a,:,None]&valid[b,None,:]&(distance<48.)
        i,j,k=np.nonzero(eligible)
        if not len(i):
            continue
        pa,pb=body[a][i,j],body[b][i,k]
        cd=((pa[:,4:7]-pb[:,4:7])**2).sum(1)
        accept=(cd<115**2)&(abs(pa[:,2]-pb[:,2])<.31*np.maximum(pa[:,2],pb[:,2]))
        i,j,k=i[accept],j[accept],k[accept]
        x,y=dx[i,j,k],dy[i,j,k]
        weight=np.minimum(pa[accept,3],pb[accept,3])/(1+cd[accept]/5400.)
        # Vectorised 1.35m Hough bins. Refine the winning bin on raw vectors.
        ix=np.rint(x/1.35).astype(int).clip(-5,5)+5
        iy=np.rint(y/1.35).astype(int).clip(-5,5)+5
        counts=np.bincount(i*121+ix+iy*11,weights=weight,minlength=(hi-lo)*121)
        best=counts.reshape(hi-lo,-1).argmax(1)
        mx=(best%11-5)*1.35
        my=(best//11-5)*1.35
        for radius in (2.1,1.65):
            error=(x-mx[i])**2+(y-my[i])**2
            weights=weight*(1.-np.minimum(error/(radius*radius),1.))
            mass=np.bincount(i,weights,minlength=hi-lo)
            mx=np.bincount(i,x*weights,minlength=hi-lo)/np.maximum(.05,mass)
            my=np.bincount(i,y*weights,minlength=hi-lo)/np.maximum(.05,mass)
        movement[b,0]=mx
        movement[b,1]=my
        quality[b]=np.clip((mass-1.6)/5.,0,1)
    quality[cuts]=0.
    return movement,quality


def system(y,mass,flow,reliable,continuous,smooth):
    """Banded normal equations for observations, velocity and acceleration."""
    n=len(mass)
    weight=reliable[1:]
    bend=smooth*(continuous[2:]&continuous[1:-1])
    diagonal=mass.copy()+1e-6
    diagonal[:-1]+=weight
    diagonal[1:]+=weight
    diagonal[:-2]+=bend
    diagonal[1:-1]+=4*bend
    diagonal[2:]+=bend
    a=np.zeros((3,n),np.float64)
    a[0]=diagonal
    a[1,:-1]=-weight
    a[1,:-2]-=2*bend
    a[1,1:-1]-=2*bend
    a[2,:-2]=bend
    rhs=mass[:,None]*y
    delta=flow[1:]*weight[:,None]
    rhs[1:]+=delta
    rhs[:-1]-=delta
    return solveh_banded(a,rhs,lower=True,check_finite=False,overwrite_ab=True,overwrite_b=True)


def brackets(anchors, cuts):
    """Closest eligible measurements in either direction of the same shot."""
    n = len(anchors)
    t = np.arange(n)
    left = np.maximum.accumulate(np.where(anchors,t,-1))
    right = np.minimum.accumulate(np.where(anchors,t,n)[::-1])[::-1]
    first = np.maximum.accumulate(np.where(cuts,t,0))
    end = np.minimum.accumulate(np.r_[np.where(cuts[1:],t[:-1]+1,n),n][::-1])[::-1]
    return left.clip(0,n-1),right.clip(0,n-1),left>=first,right<end


def static_motion(obs,pose,seed,cut,model,flow,reliable):
    """Use optical flow only as a relative observation, never as an origin."""
    from .timeline import SCALE
    motion = getattr(obs,"motion",None)
    if motion is None:
        return np.zeros(len(seed),bool)
    a,b,left,right = brackets(seed,cut)
    t = np.arange(len(seed))
    scale = model[:,2].copy()
    u = (t-a)/np.maximum(1,b-a)
    scale[left&right] = ((1-u)*pose[a,2]+u*pose[b,2])[left&right]
    for endpoint,one in ((a,left&~right),(b,right&~left)):
        near = one & (abs(t-endpoint)<=12)
        scale[near] = pose[endpoint[near],2]
    # Forward image translation has the opposite sign from the camera pan.
    dx,dy,count,error = motion.T
    lens = model[:,0]*scale
    shift = -motion[:,:2]*SCALE*(scale/(1+lens*dy))[:,None]
    shift[:,1] /= model[:,1]
    difference = np.linalg.norm(flow-shift,axis=1)
    use = (~cut & (count>=16) & (error>=0.) & (error<3.1)
           & (np.linalg.norm(shift,axis=1)<7.1)
           & ((reliable<.52) | (difference<2.45)))
    flow[use] = shift[use]
    reliable[use] = np.clip(count[use]/28.,.65,1.)
    return use


def displaced_hud(obs, camera, field, seed, cuts, flow):
    """Find a moving HUD from contradictions with the pitch, not its colour.

    A scrolling lineup banner can translate a perfectly coherent set of dots
    by half the pitch height. Camera/HUD agreement by itself cannot detect
    that. Demand repeated independent evidence from recognised markings or
    multiple feet projected far beyond a touchline. Stop at a new shot or at
    an independently consistent camera position.
    """
    from .timeline import SCALE
    from .smoother import runs

    n = len(seed)
    bodies = obs.bodies
    v = bodies[:, :, 1]-270.
    height = (camera[:, 1:2] + v*camera[:, 2:3]*SCALE[1] /
              ((1+camera[:, 4:5]*v)*camera[:, 5:6]))
    central = ((bodies[:, :, 3] > .65) & (v > -165.) & (v < 152.) &
               (abs(bodies[:, :, 0]-480.) < 365.))
    out = (central & ((height < -3.) | (height > 71.))).sum(1)
    impossible = (out >= 3) & (out > .23*central.sum(1))
    dx, dy = abs(field[:, :2]-camera[:, :2]).T
    contradicted = (dx < 3.3) & (dy > 15.) & (dy < 50.)
    witness = seed & (contradicted | impossible)
    marked = np.zeros(n, bool)
    if witness.sum() < 2:
        return marked
    a, _, left, _ = brackets(witness, cuts)
    t = np.arange(n)
    # A single dubious Hough fit cannot take a whole segment offline.
    neighbours = (witness[1:] & left[:-1] & ~cuts[1:] & (t[1:]-a[:-1] <= 24))
    if not neighbours.any():
        return marked
    paired = np.r_[False, neighbours]
    paired[a[:-1][neighbours]] = True
    a, b, left, right = brackets(paired, cuts)
    near = np.where(left & ((t-a <= b-t) | ~right), a, b)
    reach = abs(t-near)
    integral = np.cumsum(flow[:, 1], dtype=float)
    motion = integral-integral[near]
    error = abs(camera[:, 1]-camera[near, 1]-motion)
    # Bound accumulated drift. A jump to a different vertical band breaks
    # the quarantine even when a camera cut was not flagged by the source.
    contradiction = seed & (left | right) & (reach <= 36) & (error < 6.+.15*reach)
    consistent = seed & ((dx < 3.3) & (dy < 4.))
    good = seed & (~contradiction | consistent)
    # A spurious lock in a single frame of a moving graphic is not evidence
    # that the overlay has cleared. Confirm the return with a second pose.
    stable = good[:-1] & good[1:] & ~cuts[1:]
    good = consistent | np.r_[False,stable] | np.r_[stable,False]
    barriers = cuts | good
    barriers[1:] |= good[:-1]
    a, b, left, right = brackets(contradiction & ~consistent, barriers)
    marked |= (left & right) & (b-a <= 32)
    # The HUD animates into and out of the crop over a few frames. Exclude
    # the unregistered edge rows too, but never cross an intact registration.
    marked |= (left & (t-a <= 5)) | (right & (b-t <= 5))
    marked &= ~good
    for lo, hi in runs(marked):
        bounds = np.r_[lo, np.flatnonzero(cuts[lo+1:hi])+lo+1, hi]
        for start, end in zip(bounds[:-1], bounds[1:], strict=True):
            if not paired[start:end].any():
                marked[start:end] = False
    return marked


def field_chain(field, visible, cut, flow, reliable, optical):
    """Verify sparse absolute landmark fits against independent relative motion."""
    chain = np.zeros(len(visible), bool)
    spots = np.flatnonzero(visible)
    if len(spots) < 2:
        return chain
    a, b = spots[:-1], spots[1:]
    delta = b-a
    static = np.cumsum(optical)
    usable = np.cumsum(reliable > .14)
    integral = np.cumsum(flow, axis=0, dtype=float)
    origin = np.cumsum(cut)
    measured = field[b, :2]-field[a, :2]
    residual = np.linalg.norm(measured-integral[b]+integral[a], axis=1)
    bound = (origin[b] == origin[a]) & (abs(field[b, 2]-field[a, 2]) < .009+.00035*delta)
    linked = bound & (((delta == 1) & (residual < 2.1)) |
                      ((delta <= 8) & (usable[b]-usable[a] >= .8*delta) &
                       (residual < 1.65+.08*delta)) |
                      ((delta <= 24) & (static[b]-static[a] >= .85*delta) &
                       (residual < 1.85+.05*delta)))
    chain[a[linked]] = chain[b[linked]] = True
    return chain


def trusted_radar(track, radar):
    """Do not train shirt classes, or allocate a player, from displaced dots."""
    intervals = track.meta.get("misregistered_hud")
    if not intervals:
        return radar
    out = radar.copy()
    for a, b in intervals:
        out[a:b] = 0
    return out


def camera_breaks(positions, trusted, measured, cuts, flow, optical):
    """Disconnect incompatible goal and halfway clusters in the camera fit.

    Three independent marks on each side protect against single bad surveys.
    A minimap lock on an unrelated group can look stable for many frames,
    so neither body fits alone nor a fast pan can establish this break.
    """
    t = np.flatnonzero(trusted & measured)
    if len(t) < 6:
        return cuts, []
    a, b = t[:-1], t[1:]
    width = b-a
    shot = np.cumsum(cuts)
    integrated = np.cumsum(flow, axis=0, dtype=float)
    residual = np.linalg.norm(positions[b]-positions[a]-integrated[b]+integrated[a], axis=1)
    linked = (shot[a] == shot[b]) & (width <= 4) & (residual < 2.4)
    side = linked[:-1] & linked[1:]
    both = np.r_[False, False, side[:-1]] & np.r_[side[1:], False, False]
    centre = abs(positions[:, 0]-52.5) < 10.
    end = abs(positions[:, 0]-52.5) > 30.
    changed = (centre[a] & end[b]) | (end[a] & centre[b])
    signals = np.cumsum(trusted)
    valid = (both & changed & (signals[b]-signals[a] == 1) &
             (shot[a] == shot[b]) & (width <= 32) &
             (residual > np.maximum(12., 6.+width)))
    if not valid.any():
        return cuts, []
    split = cuts.copy()
    proposals = []
    for left, right in zip(a[valid], b[valid], strict=True):
        missing = np.flatnonzero(~optical[left+1:right+1])
        if len(missing):
            split[left+1+missing[0]] = True
            split[left+1+missing[-1]] = True
        elif np.linalg.norm(positions[right]-positions[left]) > 8.*(right-left):
            # A dissolve can superimpose even two perfectly static fields.
            split[left+1] = True
            split[right] = True
        else:
            continue
        proposals.append((int(left), int(right)))
    return split, proposals


def stabilize(track,obs,ray,valid,anchors,optics,*,survey=None):
    from .optics import landmarks
    from .smoother import runs
    from .timeline import CAMERA_OK
    from .viewpoint import quarantine
    n=len(anchors)
    pose=track.camera
    live=track.live
    cut=track.boundaries
    t=np.arange(n)
    seed=(anchors>=4)&live&np.isfinite(pose).all(1)
    scale=np.where(seed,pose[:,2],optics[:,2])
    flow,reliable=relative(obs,ray,valid,scale,cut)
    optical=static_motion(obs,pose,seed,cut,optics,flow,reliable)
    field=np.full_like(pose,np.nan)
    need=(live & ((anchors<7) | (pose[:,1]<19.) | (pose[:,1]>55.) | (pose[:,3]>1.15))
          & np.any(obs.lines!=0,axis=(1,2)))
    if need.any():
        field[need]=landmarks(obs.lines[need],optics[need])
    if survey is not None:
        measured = np.isfinite(survey[:, 0]) & live
        field[measured] = survey[measured]
    bad=displaced_hud(obs,pose,field,seed,cut,flow)
    if bad.any():
        track.meta["misregistered_hud"]=[[int(a),int(b)] for a,b in runs(bad)]
        seed[bad]=False
        anchors[bad]=0
    # A landmark camera must be corroborated through another frame of this
    # same shot. A singleton at the opposite goal must never become an anchor.
    is_field=np.isfinite(field[:,0])&live
    chain=field_chain(field,is_field,cut,flow,reliable,optical)
    agree=np.linalg.norm(field[:,:2]-pose[:,:2],axis=1)<3.
    replace=is_field&chain&(~seed | ((anchors<6)&~agree))
    pose[replace]=field[replace]
    # Calibrated feet remain direct observations. This geometric registration
    # alone is too uncertain for a named cue or a stand-alone action.
    pose[replace,3]=np.maximum(1.51,pose[replace,3])
    anchors[replace]=6
    seed|=replace
    track.meta["field_pose_anchors"]=int(replace.sum())
    track.meta["optical_constraints"]=int(optical.sum())
    if n<3 or not seed.any():
        invalid=~seed|(anchors<7)
        pose[invalid]=np.nan
        track.flags[invalid]&=np.uint8(255-CAMERA_OK)
        return
    raw=np.where(seed[:,None],pose[:,:3],0.).astype(float)
    raw[:,2]*=400.
    valid_pair=seed[1:]&seed[:-1]&~cut[1:]
    err=np.linalg.norm(np.diff(raw[:,:2],axis=0)-flow[1:],axis=1)
    # A long run of implausible four-point fits must not pull the next good
    # camera through a discontinuity. Require an adjacent agreement or an
    # independently strong registration.
    stable=(err<2.8)&valid_pair
    # A fitted four-point pair alone can be an unrelated cluster at kickoff.
    # Require either a three-frame run or an independent strong neighbour.
    triple=stable[1:] & stable[:-1]
    confirmed=(np.r_[triple,False,False] | np.r_[False,triple,False]
               | np.r_[False,False,triple])
    strong=(anchors>=7)&seed
    confirmed |= (np.r_[stable&strong[1:],False] | np.r_[False,stable&strong[:-1]]
                  | (replace & chain))
    trusted=seed&(strong|confirmed)
    weight=np.where(trusted,np.clip((anchors.astype(float)-2)/7,.25,1.6)/
                    np.maximum(.44,np.nan_to_num(pose[:,3],nan=3.))**2,0.)
    if survey is not None:
        # A chain of complete independently surveyed goal rectangles has
        # better relative precision than a partial outline. Keep the public
        # 1.51 m uncertainty floor for every field-only registration.
        weight[replace & measured] = 1.65
    velocity=np.column_stack((flow,np.zeros(n)))
    cut, proposals = camera_breaks(raw[:, :2], trusted, chain & (replace | agree),
                                   cut, flow, optical)
    continuous=~cut
    relative_weight=(.40+1.4*reliable+4.5*optical)*continuous
    # Warm starts for robust iterations use precise anchors only. Suppress
    # a false one-frame lock before its error can be propagated into a gap.
    mismatch=valid_pair&(err>4.5)
    isolated=np.r_[False,mismatch]&np.r_[mismatch,False]
    weight[isolated&~strong]=0.
    current=weight.copy()
    for _ in range(3):
        model=system(raw,current,velocity,relative_weight,continuous,.58)
        residual=np.linalg.norm(model[:,:2]-raw[:,:2],axis=1)
        current=weight/(1+(residual/1.45)**2)
    accepted=trusted&(residual<2.7)&(current>.07)
    a,b,left,right=brackets(accepted,cut)
    both=left&right
    integral=np.cumsum(flow,axis=0)
    count=np.cumsum(reliable>.14)
    closure=np.linalg.norm(integral[b]-integral[a]-raw[b,:2]+raw[a,:2],axis=1)
    span=b-a
    gap=both&~accepted&(span<=24)&(
        ((count[b]-count[a]>=.65*span)&(closure<=2.4+.12*span)) |
        ((span<=4)&(closure<=2.7)))
    camera_count=np.cumsum(optical)
    static=(camera_count[b]-camera_count[a]>=.9*span)
    gap|=both&~accepted&static&(span<=48)&(closure<=1.7+.035*span)
    # Require consistent zoom and plausible centre throughout each extension.
    gap&=(abs(raw[b,2]-raw[a,2])<5.6)
    supported=(accepted|gap)&(model[:,0]>-1)&(model[:,0]<106)&(model[:,1]>-2)&(
        model[:,1]<70)&(model[:,2]>.061*400)&(model[:,2]<.147*400)
    # Apply the calibrated zoom relationship also inside supported gaps.
    shape=np.empty((n,2))
    old_error=pose[:,3].copy()
    pose[:]=np.nan
    track.flags[:]&=np.uint8(255-CAMERA_OK)
    model[:,2]/=400
    pose[supported,:3]=model[supported]
    shape[:,0]=optics[:,0]*model[:,2]
    shape[:,1]=optics[:,1]
    pose[supported,4:]=shape[supported]
    pose[accepted&supported,3]=np.maximum(old_error,.38)[accepted&supported]
    bridge=gap&supported
    pose[bridge,3]=np.minimum(2.4,1.10+.07*np.minimum(t-a,b-t)[bridge]+.12*closure[bridge])
    locked=bridge&static
    pose[locked,3]=np.minimum(2.4,1.05+.035*np.minimum(t-a,b-t)[locked]+.12*closure[locked])
    by_field=bridge & (replace[a] | replace[b])
    pose[by_field,3]=np.maximum(pose[by_field,3],1.51)
    track.flags[supported]|=CAMERA_OK
    quarantine(track,obs,geometric=replace&supported)
    if proposals:
        # A camera split alone never edits a gameplay boundary.
        from .formations import kickoff_wipes
        resets = kickoff_wipes(track, obs, pose, proposals)
        if resets:
            track.meta["field_resets"] = resets
