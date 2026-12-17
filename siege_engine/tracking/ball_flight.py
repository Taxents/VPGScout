"""Short local flight hypotheses tied to particular camera rays and HUD peaks.

A high image peak is not an elevation measurement. A moving footprint, a
compatible ray and a locally consistent 3D trajectory are required together.
The centre exposures seed candidate arcs. The two neighbouring 30 Hz phases
test their projected positions against the flat alternative. This is sensor
consistency, not independent ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ball import N_IMAGE, N_RADAR, camera_origin, in_bounds, lift
from .rotation import rotate
from .timeline import SCALE


def project(xy, z, pose):
    """Project metres onto the common 960x540 camera grid."""
    origin, height = camera_origin(pose)
    floor = origin + (xy-origin) / (1.-z/height)[..., None]
    delta = rotate(floor-pose[..., :2], pose, inverse=True) / (pose[..., 2, None]*SCALE)
    delta[..., 1] *= pose[..., 5]
    return np.array([480., 270.]) + delta / (1.-pose[..., 4]*delta[..., 1])[..., None]


@dataclass(slots=True)
class Flights:
    # slot is an exact radar candidate or the extra inferred path candidate.
    slot: np.ndarray
    ray: np.ndarray
    xy: np.ndarray
    z: np.ndarray
    score: np.ndarray
    uncertainty: np.ndarray
    anchors: np.ndarray
    depth_gap: np.ndarray
    radar_veto: np.ndarray

    @classmethod
    def empty(cls, n):
        return cls(np.full(n, -1, np.int16), np.full(n, -1, np.int16),
                   np.full((n, 2), np.nan, np.float32), np.full(n, np.nan, np.float32),
                   np.zeros(n, np.float32), np.zeros((n, N_IMAGE+N_RADAR), bool),
                   np.full((n, 2), -1, np.int32), np.zeros(n, bool), np.zeros(n, bool))


def _seeds(c, track):
    n = len(track.pts)
    row = np.arange(n)
    # No off-centre exposure enters the fit or selects the seed ray.
    image = np.where((c.ray_q > 0) & (c.frozen <= 3), c.confidence[:, :N_IMAGE], 0.)
    radar = c.confidence[:, N_IMAGE:]
    usable = ((c.height > .95) & (c.height < 16.) & (c.error < 1.65)
              & (image[:, None] > .45) & (radar[:, :, None] > .56)
              & (c.conflict[:, :, None] < .65)
              & (track.camera[:, 3, None, None] < 1.8) & ~track.blocked[:, None, None])
    weights = np.where(usable, image[:, None]*radar[:, :, None]*np.exp(-.5*(c.error/1.35)**2), 0.)
    best = weights.reshape(n, -1).argmax(1)
    j, k = best % N_IMAGE, best // N_IMAGE
    foot = c.xy[row, k+N_IMAGE]
    h = c.height[row, k, j]
    strength = weights[row, k, j]
    # A separate, comparably plausible ground ray, or two nearly tied and
    # materially different heights, leaves depth unidentified.
    ground = np.linalg.norm(c.ray_world-foot[:, None], axis=2)
    rival = np.max(np.where((ground < 1.8) & (j[:, None] != np.arange(N_IMAGE)), image, 0), 1)
    different = (np.abs(c.height-h[:, None, None]) > 1.2) | (np.arange(N_RADAR)[None, :, None] != k[:, None, None])
    second = np.where(different, weights, 0).max((1, 2))
    trust = ((strength > .28) & (rival < image[row, j]-.08) & (second < .85*strength))
    conflict = (strength > .28) & ~trust
    return j, k+N_IMAGE, np.column_stack((foot, h)), np.where(trust, strength, 0.), conflict


def _clock_and_pose(track, obs, group):
    """Use the actual timestamps of the held-out exposures. Never cross cuts."""
    n = len(group)
    row = np.arange(n)[:, None]
    phase = np.array([-1, 1])
    other = np.clip(row+phase, 0, n-1)
    indices = row*5+2+phase
    raw = obs.pts[indices]
    tick = track.time
    # Legacy timelines store 6 Hz decision ticks while the observations
    # retain a 30 Hz clock. Only the measured offset from this centre belongs
    # to the subframe. A missing exposure cannot be a timing witness.
    numerator, denominator = obs.meta["timebase"]
    centre = obs.pts[row*5+2]
    missing = np.iinfo(np.int64).min
    valid = ((raw != missing) & (centre != missing)
             & (group[row] == group[other]) & (row != other))
    offset = np.where(valid, raw, 0)-np.where(valid, centre, 0)
    at = tick[row] + offset * (numerator/denominator)
    u = (at - tick[row]) / np.where(valid, tick[other]-tick[row], 1.)
    valid &= (u > 0.) & (u < 1.)
    u[~valid] = 0.
    full = track.pose()
    pose = (1-u[..., None])*full[row] + u[..., None]*full[other]
    valid &= np.isfinite(pose).all(2) & (pose[:, :, 3] < 1.8)
    return at, pose, valid, obs.ball[indices]


def _basis(u):
    return np.stack((1.-u, u, 4.*u*(1.-u)), axis=-1)


def _fit(basis, values, weight):
    transpose = (basis*weight[..., None]).swapaxes(-1, -2)
    # The weak curvature prior stabilizes short, nearly linear horizontal
    # paths. The actual effective gravity is fitted from the observations.
    A = transpose @ basis + np.diag([1e-6, 1e-6, .035])
    return np.linalg.solve(A, transpose @ values)


def _checks(xyz, pose, pixels, valid):
    """Compare one best visual match per exposure for the arc and flat path."""
    with np.errstate(divide="ignore", invalid="ignore"):
        air = project(xyz[..., :2], xyz[..., 2], pose)
        ground = project(xyz[..., :2], np.zeros_like(xyz[..., 2]), pose)
    confident = pixels[..., 2] >= .55
    def residual(predicted):
        delta = predicted[..., None, :] - pixels[..., :2]
        return np.min(np.where(confident, np.linalg.norm(delta, axis=-1), np.inf), axis=-1)
    actual = residual(air)
    flat = residual(ground)
    available = valid & confident.any(-1) & np.isfinite(actual) & np.isfinite(flat)
    supported = available & (actual <= 15.) & (actual+5. < flat)
    return supported, available


def _validate(held, t, clock, duration, fit, *, start=None):
    at, pose, valid, pixels = held
    if start is None:
        start = clock[t[:, 0]]
    u = (at[t]-start[:, None, None]) / duration[:, None, None]
    valid = valid[t] & (u >= 0.) & (u <= 1.)
    xyz = np.einsum("ntkd,ndp->ntkp", _basis(u), fit)
    agrees, present = _checks(xyz, pose[t], pixels[t], valid)
    count = agrees.sum((1, 2))
    total = present.sum((1, 2))
    return (count >= np.maximum(4, .44*total)) & (agrees.any(2).sum(1) >= 3)


def _windows(track, obs, c, seed, held, length, result, *, starts=None):
    ray, slot, xyz, weight, conflict = seed
    clock = track.time
    end = length-1
    if starts is None:
        starts = np.flatnonzero((weight[:-end] > 0) & (weight[end:] > 0)
                                & (c.group[:-end] == c.group[end:]))
    if not len(starts):
        return
    t = starts[:, None] + np.arange(length)
    keep = (weight[t] > 0).sum(1) >= max(4, .58*length)
    t = t[keep]
    if not len(t):
        return
    duration = clock[t[:, -1]] - clock[t[:, 0]]
    u = (clock[t]-clock[t[:, :1]]) / duration[:, None]
    basis = _basis(u)
    observed = np.where((weight[t] > 0)[..., None], xyz[t], 0)
    fit = _fit(basis, observed, weight[t])
    error = np.linalg.norm(basis @ fit - observed, axis=-1)
    fit = _fit(basis, observed, weight[t]/(1.+(error/.85)**2))
    path = basis @ fit
    residual = np.linalg.norm(path-observed, axis=-1)
    agree = (weight[t] > 0) & (residual < 1.7)
    speed = np.linalg.norm(np.diff(path[:, :, :2], axis=1), axis=-1)
    travel = np.linalg.norm(path[:, 0, :2]-path[:, -1, :2], axis=1)
    gravity = 8*fit[:, 2, 2]/duration**2
    keep = (agree[:, 0] & agree[:, -1] & (agree.sum(1) >= np.maximum(4, .60*length))
            & (gravity > 1.5) & (gravity < 32.) & (speed.max(1) < 6.85)
            & (speed < 41.*np.diff(clock[t], axis=1)).all(1)
            & (travel > 2.2) & (path[:, :, 2].min(1) >= .53)
            & (path[:, :, 2].max(1) > 1.4) & (path[:, :, 2].max(1) < 16.)
            & in_bounds(path[:, :, :2]).all(1))
    if not keep.any():
        return
    ids = np.flatnonzero(keep)
    ids = ids[_validate(held, t[ids], clock, duration[ids], fit[ids])]
    if not len(ids):
        return
    # Each candidate's height still belongs to the selected ray through its
    # measured footprint. A bounded fill must have a compatible central ray
    # and two real radar anchors, with no interpolation past either anchor.
    times = t[ids]
    rows = times.ravel()
    measured = agree[ids].ravel()
    curve = path[ids].reshape(-1, 3)
    predicted = project(curve[:, :2], curve[:, 2], track.pose(rows))
    distance = np.linalg.norm(obs.ball[5*rows+2, :, :2]-predicted[:, None], axis=2)
    nearest = np.argmin(np.where(c.ray_q[rows] > .42, distance, np.inf), axis=1)
    index = np.arange(len(rows))
    # A rejected competing height is not a missing detection. Never rescue
    # such a conflict by replacing the measurements with the fitted path.
    eligible = ((weight[rows] == 0) & ~conflict[rows] & ~track.blocked[rows]
                & (distance[index, nearest] < 12.) & (c.ray_q[rows, nearest] > .42))
    use = measured | eligible
    chosen = np.where(measured, ray[rows], nearest)
    select = np.where(measured, slot[rows], N_IMAGE+N_RADAR)
    footprint = np.where(measured[:, None], xyz[rows, :2], curve[:, :2])
    z, error = lift(c.ray_world[rows, chosen], track.pose(rows), footprint)
    use &= (z > .85) & (z < 16.) & (np.abs(z-curve[:, 2]) < 1.2) & (error < 1.6)
    score = np.where(measured, .65+.32*weight[rows], .56+.12*c.ray_q[rows, chosen])
    merit = np.where(use, score + min(.03, length*.002), 0.)
    # Keep one path per tick. Overlapping windows corroborate the same
    # measurement and cannot inflate its confidence by repeated voting.
    order = np.argsort(-merit, kind="stable")
    unique = order[np.unique(rows[order], return_index=True)[1]]
    best = unique[merit[unique] > result.score[rows[unique]]]
    at = rows[best]
    result.score[at] = merit[best]
    result.slot[at] = select[best]
    result.ray[at] = chosen[best]
    result.xy[at] = footprint[best]
    result.z[at] = z[best]
    result.anchors[at] = times[best//length][:, [0, -1]]


def _chord_ends(track, obs, c, ray, xyz, stamps):
    """Bound the *fit* by a measured footprint and its own camera bearing.

    A quantized HUD centre can miss the optical ray across the direction of
    travel. At the measured height, move the fit towards that same ray just
    enough to remove the excess image residual, by at most one HUD cell.
    Keep direct XY/Z and the independent phase checks unchanged.
    """
    ends = xyz[stamps].copy()
    pose = track.pose(stamps)
    origin, top = camera_origin(pose)
    floor = c.ray_world[stamps, ray[stamps]]
    aligned = floor + (origin-floor)*(ends[:, :, 2]/top)[..., None]
    delta = aligned-ends[:, :, :2]
    offset = np.linalg.norm(delta, axis=2)
    projected = project(ends[:, :, :2], ends[:, :, 2], pose)
    actual = obs.ball[5*stamps+2, ray[stamps], :2]
    residual = np.linalg.norm(projected-actual, axis=2)
    fraction = np.maximum(0., 1.-9./np.maximum(residual, 1.))
    fraction = np.minimum(fraction, .64/np.maximum(offset, 1e-4))
    ends[:, :, :2] += delta*fraction[..., None]
    return ends


def _sparse(track, obs, c, seed, held, length, result, starts=None, *, release=False, delay=0):
    """Fit a missing HUD stretch using two actual depth measurements.

    Treat observed ground intersections as rays, not XY locations. Two
    measured endpoints fix a chord in world space. Fit height above that
    chord and a small transverse bend to the interior *image* measurements.
    The held-out exposures must prefer the resulting projection to a flat
    ball. Interior rows without a compatible radar peak never become direct.
    """
    ray, slot, xyz, weight, conflict = seed
    width = length-1
    if starts is None:
        starts = np.flatnonzero((weight[:-width] >= .41) & (weight[width:] >= .41)
                                & (c.group[:-width] == c.group[width:]))
    if not len(starts):
        return
    t = starts[:, None] + np.arange(length)
    sparse = ((weight[t[:, 1:-1]] == 0).sum(1) >= 2)
    missing = (result.slot[t] < 0).any(1)
    travel = np.linalg.norm(xyz[starts, :2]-xyz[starts+width, :2], axis=1)
    t = t[sparse & missing & (travel > 6.) & (travel < 6.6*width)]
    if not len(t):
        return
    clock = track.time
    a, b = t[:, 0], t[:, -1]
    origin_time = clock[a] + delay*(clock[a+1]-clock[a])
    duration = clock[b]-origin_time
    u = np.maximum(0., (clock[t]-origin_time[:, None])/duration[:, None])
    phi = 4.*u*(1.-u)
    ends = _chord_ends(track, obs, c, ray, xyz, np.column_stack((a, b)))
    chord = ends[:, :1] + (ends[:, 1:]-ends[:, :1])*u[..., None]
    poses = track.pose(t)
    z, error = lift(c.ray_world[t], poses[:, :, None], chord[:, :, None, :2])
    excess = z-chord[:, :, None, 2]
    prior = phi*duration[:, None]**2*9.81/8.
    allowed = ((c.ray_q[t] > 0) & (c.frozen[t] <= 3)
               & (c.confidence[t, :N_IMAGE] > .50) & (poses[:, :, 3, None] < 1.8))
    # For long releases, a chord through the endpoints can lie several
    # metres from the decelerating ball. The expanded search is only a
    # seed. The actual reprojections, timing and independent witness
    # requirements are stricter below.
    scale = 1.5+.25*duration[:, None]**2*phi if release else np.full_like(phi, 1.5)
    raw = c.confidence[t, :N_IMAGE]*np.exp(-.5*((excess-prior[..., None])/2.8)**2
                                             -.5*(error/scale[..., None])**2)
    score = np.where(allowed, raw, 0.)
    best = score.argmax(2)
    best[:, 0], best[:, -1] = ray[a], ray[b]
    i = np.arange(len(t))[:, None]
    j = np.arange(length)[None]
    strength = score[i, j, best]
    good = (strength > .23) & ~conflict[t]
    w = np.where(good, strength**2, 0.)
    denom = np.maximum(1e-4, np.sum(w*phi**2, axis=1))
    height = np.sum(w*phi*np.where(good, excess[i, j, best], 0.), axis=1)/denom
    gravity = height*8/duration**2
    # A pitch-aligned bend is observable perpendicular to the ray. Its
    # along-ray component is underdetermined and is absorbed by the fit in Z.
    origin, top = camera_origin(poses)
    floor = c.ray_world[t, best]
    direction = (origin-floor)/top[..., None]
    path_z = chord[:, :, 2] + phi*height[:, None]
    delta = floor+direction*path_z[..., None]-chord[:, :, :2]
    bend = (np.where(good[..., None], delta, 0.)*(w*phi)[..., None]).sum(1)/denom[:, None]
    fit = np.stack((ends[:, 0], ends[:, 1], np.column_stack((bend, height))), axis=1)
    path = _basis(u) @ fit
    projected = project(path[:, :, :2], path[:, :, 2], poses)
    residual = np.linalg.norm(obs.ball[5*t+2, best, :2]-projected, axis=2)
    if release:
        good = (allowed[i, j, best] & ~conflict[t] & (residual < 11.)
                & (c.ray_q[t, best] > .40) & (c.confidence[t, best] > .65))
    else:
        good &= residual < 13.
    # A contradictory central footprint defeats the fit even if most of
    # the other frames happen to align.
    measured = (weight[t] > .39)
    against = np.linalg.norm(path-xyz[t], axis=2)
    incompatible = measured & (against > 2.2)
    speed = np.linalg.norm(np.diff(path[:, :, :2], axis=1), axis=2)
    maximum = np.minimum(.85*duration**2, 4.5) if release else 2.4
    if release:
        # The correction must correspond to deceleration, not a U-turn,
        # lateral teleport or an implausible launch speed.
        travel = ends[:, 1, :2]-ends[:, 0, :2]
        length_m = np.linalg.norm(travel, axis=1)
        along = np.sum(travel*bend, axis=1)/np.maximum(length_m, .01)
        across = np.linalg.norm(bend-along[:, None]*travel/length_m[:, None], axis=1)
        impossible = (along < -.6) | (along > .16*length_m) | (across > 1.6)
        incompatible |= impossible[:, None]
    keep = ((good.sum(1) >= max(5, (.80 if release else .76)*length)) & good[:, 0] & good[:, -1]
            & (good & (phi > .83)).any(1) & ~incompatible.any(1)
            & (gravity > 3.) & (gravity < 24.) & (speed.max(1) < 6.8)
            & (speed < 41.*np.diff(clock[t], axis=1)).all(1)
            & (np.linalg.norm(bend, axis=1) < maximum) & (path_z.max(1) < 16.)
            & (path_z.max(1) > 2.) & in_bounds(path[:, :, :2]).all(1))
    ids = np.flatnonzero(keep)
    if not len(ids):
        return
    ids = ids[_validate(held, t[ids], clock, duration[ids], fit[ids], start=origin_time[ids])]
    if not len(ids):
        return
    # A lifted ray can also have a real, independent ground footprint.
    # Multiple such observations contradict a sparse arc even when its
    # optical reprojection is excellent. These readings were not used by
    # the fit and may include a ground touch or a ground pass.
    tr = t[ids]
    close = np.linalg.norm(c.xy[tr, N_IMAGE:]-floor[ids, :, None], axis=3) < 1.45
    grounded = (close & (c.quality[tr, N_IMAGE:] >= .65) & (c.conflict[tr] < .5)).any(2)
    contrary = (grounded & good[ids] & ~measured[ids] & (path_z[ids] > 1.3)
                & (np.linalg.norm(path[ids, :, :2]-floor[ids], axis=2) > 3.5))
    ids = ids[contrary.sum(1) < 2]
    if not len(ids):
        return
    take = good[ids] & (result.slot[t[ids]] < 0)
    ii, jj = np.nonzero(take)
    ii = ids[ii]
    rows = t[ii, jj]
    real = measured[ii, jj] & (against[ii, jj] < 1.5) & (ray[rows] == best[ii, jj])
    footprint = np.where(real[:, None], xyz[rows, :2], path[ii, jj, :2])
    chosen = best[ii, jj]
    z, cross = lift(c.ray_world[rows, chosen], track.pose(rows), footprint)
    use = ((z > .85) & (z < 16.) & (np.abs(z-path[ii, jj, 2]) < .8) & (cross < 1.35))
    merit = np.where(real, .65+.32*weight[rows], .56+.12*strength[ii, jj])
    merit = np.where(use, merit, 0.)
    order = np.argsort(-merit, kind="stable")
    unique = order[np.unique(rows[order], return_index=True)[1]]
    pick = unique[merit[unique] > result.score[rows[unique]]]
    at = rows[pick]
    result.score[at] = merit[pick]
    result.slot[at] = np.where(real[pick], slot[at], N_IMAGE+N_RADAR)
    result.ray[at] = chosen[pick]
    result.xy[at] = footprint[pick]
    result.z[at] = z[pick]
    result.anchors[at] = np.column_stack((a[ii[pick]], b[ii[pick]]))


def _touch_windows(track, obs, c, seed, held, result):
    """Test launch-to-landing arcs where the HUD vanishes during travel.

    Ground endpoints must have separate support at a visible body or a
    matched HUD position. A motion change alone is not contact. Only the
    intervening rays are eligible for a height, always as estimates in the
    absence of a measured airborne footprint.
    """
    from .ball_motion import _curved_camera
    from .smoother import runs

    curved = _curved_camera(track, c, result)
    if not curved.any():
        return
    from . import ball_bounces
    ball_bounces.propose(track, obs, c, seed, held, result, curved)
    n = len(track.flags)
    row = np.arange(n)
    ray, slot, xyz, weight, conflict = (v.copy() for v in seed)
    camera = c.quality[:, :N_IMAGE]
    j = camera.argmax(1)
    xy = c.xy[row, j]
    t = np.flatnonzero((camera[row, j] > .57) & (c.confidence[row, j] > .73)
                       & (track.camera[:, 3] < 1.65) & ~track.blocked & ~conflict)
    if len(t) < 2:
        return
    delta = np.linalg.norm(xy[t, None]-c.xy[t, N_IMAGE:], axis=2)
    matched = ((delta < 1.5) & (c.quality[t, N_IMAGE:] > .66) & (c.conflict[t] < .45)).any(1)
    feet = obs.bodies[t]
    pixels = obs.ball[5*t+2, j[t], :2]
    reach = (feet[:, :, :2]-pixels[:, None])/np.maximum(12., feet[:, :, 2:3])
    body = ((np.abs(reach[:, :, 0]) < .50) & (reach[:, :, 1] > -.22)
            & (reach[:, :, 1] < .29) & (feet[:, :, 3] > .48)).any(1)
    # A speed change ranks competing endpoints. It never suffices by itself.
    turn = np.zeros(n)
    step = np.diff(xy, axis=0)
    usable = ((np.linalg.norm(step, axis=1) < 6.85) & (c.group[1:] == c.group[:-1])
              & (camera[row, j][1:] > .52) & (camera[row, j][:-1] > .52))
    turn[1:-1] = np.where(usable[1:] & usable[:-1], np.linalg.norm(np.diff(step, axis=0), axis=1), 0.)
    # A projected airborne peak can cross a player's feet. Require an
    # observed break in motion before using a body without matching HUD.
    body &= turn[t] > 1.15
    rank = np.zeros(n)
    rank[t] = np.where(matched | body, .6*matched+.55*body+.48*np.minimum(turn[t], 3.), 0.)
    grounded = (rank > 0) & (weight < .41)
    ray[grounded] = j[grounded]
    xyz[grounded, :2] = xy[grounded]
    xyz[grounded, 2] = 0.
    weight[grounded] = 0.
    rank[weight >= .41] = 1.+weight[weight >= .41]
    visits = {}
    for lo, hi in runs(curved):
        lower = np.arange(max(lo-5, 0), min(lo+3, hi))
        upper = np.arange(max(hi-3, lo), min(hi+5, n))
        a = lower[rank[lower].argmax()]
        b = upper[rank[upper].argmax()]
        if (rank[a] < .55 or rank[b] < .55 or c.group[a] != c.group[b]
                or not 6 <= b-a <= 20 or not (grounded[a] or grounded[b])):
            continue
        visits.setdefault(int(b-a+1), []).append(int(a))
    for length, starts in visits.items():
        alternate = ray, slot, xyz, weight, conflict
        _sparse(track, obs, c, alternate, held, length, result, np.array(starts))


def _split_lofts(track, obs, c, seed, held, result):
    """Join independently observed ascent and descent when the apex vanishes.

    A long kick can leave the detector crop for several exposures. Require
    two genuine depth pairs on *each* side, a smooth 3D fit, independent
    off-centre rays on both flanks and a measured interior witness. An
    unseen height is never written, even when the footprint is still visible.
    """
    ray, slot, xyz, weight, conflict = seed
    anchors = np.flatnonzero((weight >= .44) & (xyz[:, 2] > 1.4))
    if len(anchors) < 4:
        return
    left, right = anchors[:-1], anchors[1:]
    width = right-left
    possible = ((width >= 4) & (width <= 13)
                & (c.group[left] == c.group[right])
                & (xyz[left, 2] >= 2.) & (xyz[right, 2] >= 2.))
    if not possible.any():
        return
    clock = track.time
    held_at, pose, valid, pixels = held
    for a, b in zip(left[possible], right[possible], strict=True):
        if (result.slot[a:b+1] >= 0).all():
            continue
        stamps = anchors[(anchors >= a-4) & (anchors <= b+4)
                         & (c.group[anchors] == c.group[a])]
        if ((stamps <= a).sum() < 2 or (stamps >= b).sum() < 2
                or xyz[stamps[0], 2] > xyz[a, 2]-.45
                or xyz[stamps[-1], 2] > xyz[b, 2]-.45):
            continue
        first, last = stamps[0], stamps[-1]
        span = clock[last]-clock[first]
        rows = np.arange(first, last+1)
        if span <= .6 or span > 3.8 or (np.diff(clock[rows]) > .25).any():
            continue
        u = (clock[rows]-clock[first])/span
        design = _basis(u)
        fit = np.linalg.lstsq(design[stamps-first], xyz[stamps], rcond=None)[0]
        gravity = 8.*fit[2, 2]/span**2
        if not (4. < gravity < 21. and np.linalg.norm(fit[2, :2])*8/span**2 < 9.):
            continue
        curve = design @ fit
        z = curve[:, 2]
        error = curve[stamps-first]-xyz[stamps]
        velocity = np.diff(curve[:, :2], axis=0)/np.diff(clock[rows])[:, None]
        speed = np.linalg.norm(velocity, axis=1)
        apex = rows[z.argmax()]
        if (not a <= apex <= b or not 2.8 < z.max() < 16. or z.min() < .9
                or not in_bounds(curve[:, :2]).all()
                or np.max(np.linalg.norm(error[:, :2], axis=1)) > 1.45
                or np.max(abs(error[:, 2])) > .86 or speed.min() < 6. or speed.max() > 41.
                or (velocity @ (curve[-1, :2]-curve[0, :2]) <= 0).any()):
            continue
        # The intermediate camera phases are held out of the depth fit.
        phase = _basis((held_at[rows]-clock[first])/span) @ fit
        witnessed = valid[rows] & (held_at[rows] >= clock[first]) & (held_at[rows] <= clock[last])
        agrees, seen = _checks(phase, pose[rows], pixels[rows], witnessed)
        if (agrees.sum() < max(6, .44*seen.sum()) or agrees[rows <= a].sum() < 2
                or agrees[rows >= b].sum() < 2 or agrees.any(1).sum() < 4):
            continue
        predicted = project(curve[:, :2], z, track.pose(rows))
        residual = np.linalg.norm(obs.ball[5*rows+2, :, :2]-predicted[:, None], axis=2)
        eligible = ((c.confidence[rows, :N_IMAGE] > .53) & (c.ray_q[rows] > .36)
                    & (c.frozen[rows] <= 3) & (track.camera[rows, 3, None] < 1.75))
        best = np.where(eligible, residual, np.inf).argmin(1)
        best[stamps-first] = ray[stamps]
        i = np.arange(len(rows))
        optical = (residual[i, best] < 15.) & eligible[i, best] & ~conflict[rows]
        # At the apex require a real camera or footprint measurement. Never
        # validate the missing segment on its two flanks alone.
        hud = c.xy[rows, N_IMAGE:]
        strong = (c.quality[rows, N_IMAGE:] >= .67) & (c.conflict[rows] < .45)
        near = np.linalg.norm(hud-curve[:, None, :2], axis=2) < 1.65
        centre = np.abs(clock[rows]-(clock[a]+clock[b])*.5) <= .26*(clock[b]-clock[a])
        if not ((optical | (near & strong).any(1)) & centre).any():
            continue
        camera = c.xy[rows, :N_IMAGE]
        flat = ((np.linalg.norm(camera[:, :, None]-hud[:, None], axis=3) < 1.5)
                & (c.quality[rows, :N_IMAGE, None] > .60) & strong[:, None])
        if flat.any() or (conflict[rows] & ~near.any(1)).any():
            continue
        measured = ((weight[rows] > .39) & (ray[rows] == best)
                    & (np.linalg.norm(xyz[rows, :2]-curve[:, :2], axis=1) < 1.65))
        foot = np.where(measured[:, None], xyz[rows, :2], curve[:, :2])
        h, transverse = lift(c.ray_world[rows, best], track.pose(rows), foot)
        optical &= (h > .85) & (h < 16.) & (np.abs(h-z) < .85) & (transverse < 1.35)
        if (optical[stamps-first].sum() < 4 or (optical[rows <= a].sum() < 2)
                or (optical[rows >= b].sum() < 2)):
            continue
        use = optical & (result.slot[rows] < 0)
        at = rows[use]
        result.ray[at] = best[use]
        result.slot[at] = np.where(measured[use], slot[at], N_IMAGE+N_RADAR)
        result.xy[at] = foot[use]
        result.z[at] = h[use]
        result.score[at] = np.where(measured[use], .65+.32*weight[at], .56+.12*c.ray_q[at, best[use]])
        result.anchors[at] = [first, last]
        # Missing camera phases can veto a false ground touch, but are
        # ineligible as a height measurement or a new XY candidate.
        unknown = (result.slot[rows] < 0) & (rows > a) & (rows < b)
        gap = rows[unknown]
        result.depth_gap[gap] = True
        result.uncertainty[gap, :] = True
        result.xy[gap] = curve[unknown, :2]


def _placed_launches(track, obs, c, seed, held, result):
    """Test the first visible motion after a confirmed in-field placement.

    The stationary group is isolated from open play. Its regular HUD readings
    can corroborate a nearby launch ray, but cannot supply an artificial
    contact. Two subsequent depth pairs and the ordinary held-out phase
    checks must validate this extension before it contributes any height.
    """
    from .timeline import RESTART

    setup = (track.flags & RESTART) != 0
    launch = np.flatnonzero(setup[:-1] & ~track.blocked[1:] & ~track.boundaries[1:])+1
    if not len(launch):
        return
    ray, slot, xyz, weight, conflict = seed
    visits = {}
    seen = []
    for t in launch:
        if (t < 3 or not setup[t-3:t].all() or conflict[t] or weight[t] > 0
                or track.camera[t, 3] >= 1.6 or result.slot[t] >= 0):
            continue
        before = np.arange(t-3, t)
        q = c.quality[before, N_IMAGE:]
        strong = (q >= .83) & (c.conflict[before] < .42)
        k = np.where(strong, q, 0).argmax(1)
        if not strong.any(1).all():
            continue
        measured = c.xy[before, N_IMAGE+k]
        centre = np.median(measured, axis=0)
        if (not (3. < centre[0] < 102. and 3. < centre[1] < 65.)
                or np.max(np.linalg.norm(measured-centre, axis=1)) > 1.25):
            continue
        d = np.linalg.norm(c.ray_world[t]-centre, axis=1)
        valid = ((d < 3.65) & (c.confidence[t, :N_IMAGE] > .79) & (c.ray_q[t] > .53)
                 & (c.frozen[t] <= 2) & in_bounds(c.ray_world[t]))
        if valid.sum() != 1:
            continue
        ends = np.arange(t+1, min(len(setup), t+13))
        ends = ends[(c.group[ends] == c.group[t]) & (weight[ends] >= .41) & (xyz[ends, 2] > 1.4)]
        if len(ends) < 2:
            continue
        j = int(valid.argmax())
        seen.append((t, j))
        for b in ends[1:]:
            if b-t >= 5 and xyz[b, 2] > 2.:
                visits.setdefault(int(b-t+1), []).append(int(t))
    if not visits:
        return
    ray, xyz = ray.copy(), xyz.copy()
    for t, j in seen:
        ray[t] = j
        xyz[t] = [*c.ray_world[t, j], 0.]
    recheck = ray, slot, xyz, weight, conflict
    for length, starts in visits.items():
        _sparse(track, obs, c, recheck, held, length, result, np.array(starts))
    # A missing first ray is not a grounded reception between a verified
    # launch and a measured rising arc. Keep any XY evidence as uncertain.
    for t, _ in seen:
        if result.anchors[t+2, 0] == t and result.slot[t+1] < 0 and result.z[t+2] > 2.:
            result.uncertainty[t+1, :] = True


def _question_ground(track, c, seed, result):
    """A missing piece of a loft cannot vote for its own flat projection.

    Two compatible elevated observations constrain the intervening frames
    even if the full fit fails. Do not recover height from this test. A
    separate camera and radar ground match can still establish a landing.
    """
    _, _, xyz, weight, _ = seed
    anchors = np.flatnonzero(weight > .28)
    a, b = anchors[:-1], anchors[1:]
    width = b-a
    distance = np.linalg.norm(xyz[b, :2]-xyz[a, :2], axis=1)
    clock = track.time
    possible = ((width > 1) & (width <= 12) & (c.group[a] == c.group[b])
                & (distance < 41.*(clock[b]-clock[a]))
                & (distance < 6.85*width) & (np.abs(xyz[a, 2]-xyz[b, 2]) < 3.9*width))
    if not possible.any():
        return
    a, b = a[possible], b[possible]
    # The endpoints alone can be unrelated coincidences. Look for actual
    # intervening rays consistent with a moving elevated footprint.
    times = np.minimum(a[:, None]+np.arange(1, 12), b[:, None])
    inside = times < b[:, None]
    duration = clock[b]-clock[a]
    u = (clock[times]-clock[a, None])/duration[:, None]
    line = xyz[a, None] + (xyz[b]-xyz[a])[:, None]*u[..., None]
    height, error = lift(c.ray_world[times], track.pose(times)[..., None, :], line[:, :, None, :2])
    excess = height-line[:, :, None, 2]
    maximum = 1.8 + 12.*(u*(1.-u))*duration[:, None]**2
    valid = ((height > .85) & (height < 16.) & (excess > -1.35)
             & (excess < maximum[..., None]) & (error < 2.45)
             & (c.ray_q[times] > .37) & (c.frozen[times] < 4))
    consistent = inside & valid.any(2)
    plausible = consistent.sum(1) >= np.maximum(1, .52*inside.sum(1))
    # A complete loss of the footprint sensor between plausible elevated
    # endpoints is intrinsically ambiguous, including when some intervening
    # camera rays are missing. Neither flat nor lifted depth is established.
    signal = ((c.quality[times, N_IMAGE:] >= .42) & (c.conflict[times] < .6)).any(2)
    plausible |= ~(inside & signal).any(1)
    rows = times[inside & plausible[:, None] & (result.slot[times] < 0)]
    close = np.linalg.norm(c.xy[rows, :N_IMAGE, None] - c.xy[rows, None, N_IMAGE:], axis=3)
    ground = ((close < 1.5) & (c.quality[rows, :N_IMAGE, None] > .57)
              & (c.quality[rows, None, N_IMAGE:] > .66) & (c.conflict[rows, None] < .45))
    rows = rows[~ground.any((1, 2))]
    result.depth_gap[rows] = True
    result.uncertainty[rows, :] = True


def proposals(track, obs, c):
    n = len(track.pts)
    result = Flights.empty(n)
    seed = _seeds(c, track)
    ray, slot, xyz, weight, conflict = seed
    if n < 4:
        return result
    # A single rejected rival cannot invalidate the selected ground path.
    # Consecutive depth ties, however, cannot support a ground contact.
    tied = conflict[:-1] & conflict[1:] & (c.group[:-1] == c.group[1:])
    result.uncertainty[np.r_[False, tied] | np.r_[tied, False], :] = True
    held = _clock_and_pose(track, obs, c.group)
    for length in (4, 5, 6, 8, 10, 13):
        if length <= n:
            _windows(track, obs, c, seed, held, length, result)
    for length in range(6, min(n, 19)+1):
        _sparse(track, obs, c, seed, held, length, result)
    _touch_windows(track, obs, c, seed, held, result)
    _split_lofts(track, obs, c, seed, held, result)
    _placed_launches(track, obs, c, seed, held, result)
    from . import ball_continuation
    ball_continuation.reconcile(track, c, result)
    ball_continuation.extend(track, obs, c, seed, held, result)
    from . import ball_optical
    ball_optical.apply(track, obs, c, seed, held, result)
    _question_ground(track, c, seed, result)
    ball_continuation.between(track, c, seed, result)
    ball_continuation.question(track, c, result)
    ball_continuation.unresolved_depth(track, c, seed, result)
    # Two consecutive plausible high rays are enough to question an apparent
    # ground contact, but do not by themselves establish a height.
    pair = ((weight[:-1] > .32) & (weight[1:] > .32) & (c.group[:-1] == c.group[1:])
            & (np.linalg.norm(np.diff(xyz[:, :2], axis=0), axis=1) < 6.9)
            & (np.abs(np.diff(xyz[:, 2])) < 3.2))
    rows = np.flatnonzero((np.r_[pair, False] | np.r_[False, pair]) & (result.slot < 0))
    result.uncertainty[rows, slot[rows]] = True
    result.uncertainty[rows, ray[rows]] = True
    # Absence of a measurement does not establish a landing. A nearby
    # measured height may make an immediate return to ground implausible.
    # Retain supported XY, withhold contact and never create synthetic z.
    ii = np.flatnonzero(result.slot >= 0)
    clock = track.time
    for lag in (-3, -2, -1, 1, 2, 3):
        at = np.clip(ii+lag, 0, n-1)
        high = ((result.z[ii] > 1.1 + 18.*np.abs(clock[ii]-clock[at]))
                & (c.group[ii] == c.group[at]) & (result.slot[at] < 0))
        result.uncertainty[at[high], :] = True
    return result

