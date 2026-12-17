"""Recover the physical pitch scale from the stream's measured straight lines.

The broadcast minimap is an excellent relative position sensor, but its drawn
pitch is not always exactly 194 by 106 pixels. Fit each dimension independently,
with no dependence on identities, outcomes or future observations. A distorted
or poorly observed view is left in its original coordinates.
"""
from __future__ import annotations

import numpy as np

from .ball import ground
from .timeline import ORIGIN, SCALE

AXES = ((0., 5.5, 16.5, 52.5, 88.5, 99.5, 105.),
        (0., 13.84, 24.84, 43.16, 54.16, 68.))
IDENTITY = np.array([1., 1., 0., 0.])
LAYOUTS = ('discs', 'triangles', 'white', 'tilted')
STEP = 90
WINDOW = 1080


def stripes(obs, track):
    """One vote per physical line per tick. Ignore converging duplicates."""
    rows = np.flatnonzero(track.live & (track.camera[:, 3] < 1.05) &
                          (obs.lines != 0).any((1, 2)))
    lines = obs.lines[rows].astype(float).reshape(-1, 24, 2, 2)
    projected = ground(lines, track.pose(rows)[:, None, None, :])
    x, y = projected.mean(axis=2).transpose(2, 0, 1)
    dx, dy = np.abs(projected[:, :, 1]-projected[:, :, 0]).transpose(2, 0, 1)
    u, v = np.abs(lines[:, :, 1]-lines[:, :, 0]).transpose(2, 0, 1)
    vertical = (v > 110) & (u < .7*v) & (dx < .70) & (dy >= 8) & (dx < .035*dy)
    horizontal = (u > 90) & (v <= 1.) & (dy < .20) & (dy < .025*dx)
    votes = []
    for axis, targets in enumerate(AXES):
        observed = x if axis == 0 else y
        target = []
        for line in targets:
            use = (vertical if axis == 0 else horizontal) & (abs(observed-line) < 2.7)
            if axis == 0:
                if line in (5.5, 99.5):
                    use &= (abs(y-34.) < 11.) & (dy < 24.)
                elif line in (16.5, 88.5):
                    use &= (abs(y-34.) < 23.) & (dy < 47.)
                else:
                    use &= (dy > 16.) & (abs(y-34.) < 29.)
            elif line in (24.84, 43.16):
                use &= (np.minimum(x, 105-x) < 6.) & (dx < 8.5)
            elif line in (13.84, 54.16):
                use &= (np.minimum(x, 105-x) < 15.) & (dx < 20.)
            else:
                use &= (x > 17.) & (x < 88.) & (dx > 8.)
            at = np.flatnonzero(use.any(1))
            if len(at):
                values = np.nanmedian(np.where(use[at], observed[at], np.nan), axis=1)
                target.append((line, rows[at], values))
        votes.append(target)
    return votes


def fit_axis(samples, axis, low, high):
    """Use widely spaced lines with repeated readings and independently stable medians."""
    labels, centres, counts = [], [], []
    for key, ticks, values in samples:
        a, b = np.searchsorted(ticks, (low, high))
        if b-a < 5 or ticks[b-1]-ticks[a] < 24:
            continue
        v = values[a:b]
        centre = np.median(v)
        deviation = abs(v-centre)
        if np.median(deviation) > .52:
            continue
        good = deviation < .80
        if good.sum() < max(5, .68*len(v)):
            continue
        labels.append(key)
        centres.append(np.median(v[good]))
        counts.append(int(good.sum()))
    if len(labels) < 3 or sum(counts) < 24:
        return None, 'too_few_stable_lines'
    target, actual = np.asarray(labels), np.asarray(centres)
    if np.ptp(target) < (38., 26.)[axis]:
        return None, 'insufficient_span'
    scale = ((actual-actual.mean()) @ (target-target.mean()) /
             np.sum((target-target.mean())**2))
    offset = np.median(actual-scale*target)
    error = abs(actual-(target*scale+offset))
    if not .988 < scale < (1.041, 1.099)[axis]:
        return None, 'scale_out_of_range'
    if error.max() > .47 or np.median(error) > .22:
        return None, 'inconsistent_lines'
    extent = (105., 68.)[axis]
    end = offset+(scale-1.)*extent
    if max(abs(offset), abs(end)) > (2.1, 3.40)[axis]:
        return None, 'offset_out_of_range'
    # Raw HUD dimensions are rounded outwards. Do not expand an uncertain
    # axis or introduce a correction smaller than the measurement noise.
    if scale < 1.:
        scale = 1.
        offset = np.median(actual-target)
        error = abs(actual-(target+offset))
        if error.max() > .47 or np.median(error) > .22:
            return None, 'inconsistent_lines'
    if np.mean(abs(actual-target))-np.mean(error) < .16:
        return None, 'below_resolution'
    return (1./scale, -offset/scale, sum(counts)), 'accepted'


def estimate(samples, n, *, decisions=None):
    """Use a causal local history, easing changes over the next 15 seconds."""
    result = []
    current = IDENTITY.copy()
    prior = IDENTITY.copy()
    last = np.full(2,-WINDOW)
    if decisions is not None:
        decisions.append([0,min(STEP,n),'warmup','warmup'])
    for start in range(STEP, n, STEP):
        stop = min(start+STEP, n)
        count = [0,0]
        goal = prior.copy()
        reasons = []
        for axis in (0,1):
            value, reason = fit_axis(samples[axis], axis, max(0,start-WINDOW), start)
            reasons.append(reason)
            select = slice(axis,4,2)
            if value is not None:
                scale, offset, count[axis] = value
                target = np.array([scale,offset])
                if start-last[axis] <= STEP*2:
                    target = .55*target+.45*prior[select]
                goal[select] = target
                last[axis] = start
            elif start-last[axis] > 4*STEP:
                goal[select] = IDENTITY[select]
        if decisions is not None:
            decisions.append([int(start),int(stop),*reasons])
        after = current + (goal-current)*((stop-start)/STEP)
        if not (np.array_equal(current,IDENTITY) and np.array_equal(after,IDENTITY)):
            result.append([int(start), int(stop), *np.round(current,8).tolist(),
                           *np.round(after,8).tolist(), *count])
        current = after
        prior = goal
    return result


def coefficients(n, rows):
    """Recover the reversible per-tick coordinate map from its stored knots."""
    data = np.tile(IDENTITY,(n,1))
    end = 0
    for a,b,*row in rows:
        if not (isinstance(a,int) and isinstance(b,int) and end <= a < b <= n
                and len(row) == 10):
            raise ValueError("Invalid pitch calibration interval")
        p = np.asarray(row[:4],float)
        q = np.asarray(row[4:8],float)
        if not (np.isfinite(p).all() and np.isfinite(q).all() and
                np.all((p[:2] >= .9) & (p[:2] <= 1.)) and
                np.all((q[:2] >= .9) & (q[:2] <= 1.)) and
                max(abs(p[2:]).max(), abs(q[2:]).max()) <= 3.5):
            raise ValueError("Invalid pitch calibration coefficients")
        data[a:b] = p+np.arange(b-a)[:,None]*(q-p)/(b-a)
        end = b
    return data


def _transform(track, xy, ticks, inverse):
    rows = track.meta.get('pitch_metric')
    if not rows:
        return xy
    model = coefficients(len(track.pts),rows)
    if ticks is not None:
        model = model[ticks]
    if model.ndim > 1:
        shape = (len(model),)+(1,)*(xy.ndim-2)+(4,)
        model = model.reshape(shape)
    if inverse:
        return (xy-model[...,2:])/model[...,:2]
    return xy*model[...,:2]+model[...,2:]


def radar_xy(track, radar, ticks=None):
    """Project full or selected raw HUD readings into the timeline's frame."""
    return _transform(track,(radar[...,:2]-ORIGIN)*SCALE,ticks,False)


def raw_xy(track, xy, ticks=None):
    """Undo calibration for sensor audits, keeping the original metre grid."""
    return _transform(track,xy,ticks,True)


def raw_camera(track, ticks=None):
    """Reconstruct sensor poses for replay against original HUD readings."""
    pose = track.camera if ticks is None else track.camera[ticks]
    rows = track.meta.get('pitch_metric')
    if not rows:
        return pose.copy()
    model = coefficients(len(track.pts),rows)
    if ticks is not None:
        model = model[ticks]
    raw = pose.astype(float)
    raw[...,:2] = (raw[...,:2]-model[...,2:])/model[...,:2]
    raw[...,2] /= model[...,0]
    raw[...,5] *= model[...,1]/model[...,0]
    return raw


def raw_pose(track, ticks=None):
    """Read the uncalibrated sensor pose, including any measured rotation."""
    from .rotation import expand
    return expand(track, raw_camera(track, ticks), ticks, calibrated=False)


def camera_origin(track, ticks=None):
    """Return the optical centre and height for a stored, calibrated timeline.

    The HUD's horizontal and vertical scales differ. Reducing the corrected
    pose to a square-pixel pinhole would move the optical centre, so recover
    the sensor pose, lift once, then apply the planar map to its viewpoint.
    """
    from .ball import camera_origin as from_pose
    origin, height = from_pose(raw_pose(track,ticks))
    return _transform(track,origin,ticks,False), height


def _hold_unsafe(track, rows, model, xy):
    """Freeze a changing map at the last safe tick through the end of one shot."""
    # Stopping a shaky calibration must never delete a measurement or move
    # an earlier point in time. Allow for quantisation on the durable grid.
    linked = track.supported
    cuts = track.boundaries
    linked = linked[1:] & linked[:-1] & ~cuts[1:,None]
    limits = np.array([3.]*22+[7.401])
    close = linked & (np.sum(np.diff(xy,axis=0)**2,axis=2) > (limits-.004)**2)
    changed = (model[1:] != model[:-1]).any(1)
    candidates = np.flatnonzero(close.any(1) & changed)+1
    if not len(candidates):
        return rows
    result = []
    end = 0
    starts = np.r_[np.flatnonzero(cuts),len(cuts)]
    for first in candidates:
        if first < end:
            continue
        result.extend(_clip(rows,end,first))
        end = starts[np.searchsorted(starts,first,side='right')]
        last = model[first-1].copy()
        model[first:end] = last
        xy[first:end] = track.xy[first:end]*last[:2]+last[2:]
        # A negative count denotes a motion-limited hold, never an anchor.
        result.append([int(first),int(end),*last.tolist(),*last.tolist(),-1,-1])
    return [*result,*_clip(rows,end,len(cuts))]


def apply(track, obs):
    """Change coordinates only. Association, confidence and provenance stay fixed."""
    if obs.meta.get('layout') not in LAYOUTS or track.meta.get('pitch_metric'):
        return
    rows = estimate(stripes(obs,track),len(track.pts))
    if not rows:
        return
    model = coefficients(len(track.pts),rows)
    xy = track.xy*model[:,None,:2]+model[:,None,2:]
    rows = _hold_unsafe(track, rows, model, xy)
    track.xy[:] = xy
    track.camera[:,:2] *= model[:,:2]
    track.camera[:,:2] += model[:,2:]
    track.camera[:,2] *= model[:,0]
    track.camera[:,5] *= model[:,0]/model[:,1]
    track.meta['pitch_metric'] = rows
    track.meta['pitch_layout'] = obs.meta['layout']


def _clip(rows, lo, hi):
    for a,b,*row in rows:
        start, stop = max(a,lo), min(b,hi)
        if start >= stop:
            continue
        if start == a and stop == b:
            yield [a,b,*row]
            continue
        p = np.asarray(row[:4],float)
        step = (np.asarray(row[4:8],float)-p)/(b-a)
        yield [int(start),int(stop),*(p+step*(start-a)).tolist(),
               *(p+step*(stop-a)).tolist(),*row[8:]]


def splice_metric(track, previous, first, last):
    """Match the coordinate audit to whichever solve owns each half-open interval."""
    n = len(track.pts)
    old = previous.meta.get('pitch_metric', ())
    new = track.meta.get('pitch_metric', ())
    rows = [*_clip(old,0,first), *_clip(new,first,last), *_clip(old,last,n)]
    if not rows:
        track.meta.pop('pitch_metric',None)
        track.meta.pop('pitch_layout',None)
        return
    track.meta['pitch_metric'] = rows
    if 'pitch_layout' not in track.meta:
        track.meta['pitch_layout'] = previous.meta['pitch_layout']
