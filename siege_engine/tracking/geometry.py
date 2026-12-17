"""Shot-local registration of broadcast feet to the radar coordinate system."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .timeline import CAMERA_OK, ORIGIN, SCALE

LENS = .001225
RATIO = .43
SCALE_PRIOR = .0845
IMAGE = np.array([480.,270.])


def rays(uv, ratio=RATIO, lens=LENS):
    p = uv-IMAGE
    return (p*SCALE/[1,ratio])/(1+lens*p[:,1:2])


def initial(r, targets, scale, previous):
    """Vote for translation before matching. No global, cross-shot calibration."""
    if len(r)<4 or len(targets)<4:
        return None
    scales = scale*np.array([.89,1.,1.12,1.255])
    offsets = targets[None,None,:,:]-r[None,:,None,:]*scales[:,None,None,None]
    x = np.rint(offsets[:,:,:,0]/2.35).astype(int).clip(0,45)
    y = np.rint(offsets[:,:,:,1]/2.35).astype(int).clip(0,29)
    idx = np.arange(len(scales))[:,None,None]*46*30+y*46+x
    bins = np.bincount(idx.ravel(),minlength=len(scales)*46*30).reshape(len(scales),30,46)
    bins[:,:2] = bins[:,-2:] = 0
    bins[:,:,:2] = bins[:,:,-2:] = 0
    best = np.unravel_index(bins.argmax(),bins.shape)
    if bins[best] < 3:
        return None
    k,j,i = best
    centre = np.array([i*2.35,j*2.35])
    return centre,scales[k]


def align(r, targets, centre, scale, *, gate=3.0):
    distance = cdist(centre+scale*r,targets)
    p,q = linear_sum_assignment(np.minimum(distance,gate+1e-4))
    use = distance[p,q]<gate
    return p[use],q[use],distance[p[use],q[use]]


def fit(uv, targets, prior=None, velocity=None, lens=LENS, ratio=RATIO,
        *, nominal=SCALE_PRIOR, perspective=None):
    if min(len(uv),len(targets)) < 4:
        return
    r = rays(uv,ratio,lens)
    if prior is not None:
        centre = prior[:2] + (velocity if velocity is not None else 0)
        scale = prior[2]
        p,q,dist = align(r,targets,centre,scale)
    if prior is None or len(p) < 5 or np.median(dist)>1.65:
        seed = initial(r,targets,nominal,prior)
        if seed is None:
            return
        centre,scale = seed
        p,q,dist = align(r,targets,centre,scale)
    if len(p)<4:
        return
    if perspective is not None:
        lens = perspective * scale
        r = rays(uv,ratio,lens)
    a = r[p]
    b = targets[q]
    ma,mb = a.mean(0),b.mean(0)
    # A small pitch-scale prior stabilises narrow formations and keeper frames.
    scale = ((a-ma)*(b-mb)).sum() + 3500*scale
    scale /= ((a-ma)**2).sum()+3500
    centre = mb-ma*scale
    if not (.061 < scale < .147 and 0 <= centre[0] <= 105 and -1 <= centre[1] <= 69):
        return
    p,q,dist = align(r,targets,centre,scale,gate=2.1)
    if len(p)<4 or np.median(dist)>1.35:
        return
    return np.array([*centre,scale,max(float(np.median(dist)),.22),lens,ratio]),p,q


def line_update(lines, previous):
    """A long field line offers an independent check on horizontal camera drift."""
    if previous is None:
        return
    delta = lines[:,2:]-lines[:,:2]
    selected = (np.abs(delta[:,1])>95)&(np.abs(delta[:,0])<.48*np.abs(delta[:,1]))
    if not selected.any():
        return
    r = rays(lines[selected].reshape(-1,2),previous[5],previous[4]).reshape(-1,2,2)
    projected = previous[0]+r[:,:,0]*previous[2]
    axes = np.array([0.,5.5,16.5,52.5,88.5,99.5,105.])
    d = axes[None,:]-projected.mean(1)[:,None]
    error = np.abs(d)+np.abs(np.diff(projected,axis=1))
    pos = np.unravel_index(error.argmin(),error.shape)
    if error[pos]>2.0:
        return
    updated = previous.copy()
    updated[0] += d[pos]
    updated[3] = min(3.,updated[3]+.45)
    return updated


def _portable_register(track, observations, model):
    """Portable implementation used when the verified DLL is unavailable."""
    hits = np.zeros(len(track.pts),np.int16)
    live = track.live
    prior = velocity = None
    lost = 0
    boundaries = track.boundaries
    for t in range(len(track.pts)):
        if boundaries[t]:
            prior = velocity = None
            lost = 0
        if not live[t]:
            continue
        r = observations.radar[t]
        uv = observations.bodies[t]
        targets = (r[(r[:,2:4].max(1)>165),:2]-ORIGIN)*SCALE
        image = uv[(uv[:,3]>.40)&(uv[:,1]>55),:2]
        k, ratio, nominal = model[t]
        lens = k * (prior[2] if prior is not None else nominal)
        result = fit(image,targets,prior,velocity,lens,ratio,
                     nominal=nominal,perspective=k)
        weak = False
        if result is None and len(image)>=6:
            # A dim board can retain several spatially correct player peaks.
            # These are calibration constraints, not new direct player hits.
            dim = (r[r[:,2:4].max(1)>107,:2]-ORIGIN)*SCALE
            if len(dim)>len(targets) and len(dim)>=6:
                extra = fit(image,dim,prior,velocity,lens,ratio,
                            nominal=nominal,perspective=k)
                if extra is not None and len(extra[1])>=5 and extra[0][3]<1.05:
                    result = extra
                    weak = True
        if result is None:
            lost += 1
            if lost>3 or prior is None:
                prior = velocity = None
                continue
            new = line_update(observations.lines[t],prior)
            if new is None:
                continue
            prior = new
            velocity = None
        else:
            solution = result[0]
            hits[t] = len(result[1])
            if weak:
                # Require confirmation by a second, motion-consistent frame.
                hits[t] = min(hits[t],6)
                solution[3] = max(solution[3],.85)
            velocity = np.clip(solution[:2]-prior[:2],-3.,3.) if prior is not None else None
            prior = solution
            lost = 0
        track.camera[t] = prior
        track.flags[t] |= CAMERA_OK
    return hits


def register(track, observations):
    from . import field, pan
    from .registration import stabilize
    from .optics import calibrate
    track.camera[:] = np.nan
    track.yaw = None
    track.flags[:] &= np.uint8(255-CAMERA_OK)
    track.meta.pop("misregistered_hud",None)
    track.meta.pop("field_resets", None)
    live, cuts = track.live, track.boundaries
    model = calibrate(observations, live)
    bearing = pan.prepare(observations.lines, live, cuts, model)
    current = bearing.warp(observations, model, live) if bearing is not None else observations
    registered = field.camera(current, model, live, cuts)
    if registered is None:
        hits = _portable_register(track, current, model)
    else:
        poses,hits = registered
        track.camera[:] = poses
        track.flags[np.isfinite(poses[:,0])] |= CAMERA_OK
    survey = None
    if bearing is not None:
        bearing.refine(observations, track.camera, hits, live, cuts)
        current = bearing.warp(observations, model, live)
        survey = bearing.landmarks()
    body = current.bodies
    lens = model[:,0]*model[:,2]
    delta = body[:,:,:2]-IMAGE
    ray = delta*SCALE/(1+lens[:,None,None]*delta[:,:,1:2])
    ray[:,:,1] /= model[:,1:2]
    valid = (body[:,:,3]>.49)&(body[:,:,1]>55)&live[:,None]
    stabilize(track, current, ray.astype(np.float32), valid, hits, model, survey=survey)
    if bearing is not None:
        bearing.store(track)
    return track


def footprint(pose):
    pose = np.asarray(pose)
    if not np.isfinite(pose).all():
        return []
    corners = np.array([[0,0],[960,0],[960,540],[0,540]],float)
    if pose.shape[-1] == 8:
        from .ball import ground
        return ground(corners, pose).tolist()
    return (pose[:2]+rays(corners,pose[5],pose[4])*pose[2]).tolist()
