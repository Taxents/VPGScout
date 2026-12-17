"""Lift moving camera peaks only with spatially coherent HUD footprints.

Separated pairs initialise a robust fit. Its two acceleration priors describe
the observed scale of bend on measured Clubs flights. They do not determine
depth on their own. At least three distinct footprint timestamps, actual
camera bearings and separate 30 Hz phases must agree. Add estimates only,
even when the fitted path supersedes one isolated, contradictory footprint.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, N_RADAR, camera_origin, in_bounds
from .ball_flight import _basis, _checks, _clock_and_pose, project
from .ball_motion import _curved_camera, _distance
from .smoother import runs


def _hypotheses(clock, floor, slope, radar, z, possible):
    """Use separated pairs to find inliers. Clock seconds determine the bend."""
    t, k = np.nonzero(possible)
    # A crowd of equally possible bearings is underdetermined. Bound
    # pair enumeration as well as preventing a peak at every marker.
    if len(t) > 2*len(clock):
        return
    a, b = np.triu_indices(len(t), 1)
    left, right = t[a], t[b]
    width = clock[right]-clock[left]
    span = clock[-1]-clock[0]
    ok = width >= max(.6, .48*span)
    if not ok.any():
        return
    a, b = a[ok], b[ok]
    left, right = t[a], t[b]
    h = z[t, k]
    dt = clock[None, :]-clock[left, None]
    duration = clock[right, None]-clock[left, None]
    between = h[a, None]+(h[b]-h[a])[:, None]*dt/duration
    estimates = (between[:, None, :] + np.array([3.2, 4., 5.])[None, :, None]
                 * (dt*(duration-dt))[:, None, :]).reshape(-1, len(clock))
    # Never let two readers of the same glyph provide two votes.
    xy = floor[None]+slope[None]*estimates[..., None]
    delta = _distance(xy[:, :, None]-radar[None])
    distance = np.where(possible[None], delta, 200.)
    ids = distance.argmin(2)
    strong = distance.min(2) < 1.55
    valid = ((strong.sum(1) >= 3) & (estimates.min(1) > -1.)
             & (estimates.max(1) > 2.1) & (estimates.max(1) < 15.5))
    if not valid.any():
        return
    patterns = np.unique(np.where(strong[valid], ids[valid], -1), axis=0)
    for choice in patterns:
        rows = np.flatnonzero(choice >= 0)
        if clock[rows[-1]]-clock[rows[0]] >= max(.6, .48*span):
            yield rows, choice[rows]


def _solve(basis, span, floor, slope, t, radar):
    """Weighted least squares with projective, footprint and acceleration terms."""
    n = len(floor)
    # Unknowns are the XYZ endpoints followed by the XYZ midpoint bend.
    aperture = np.broadcast_to(np.eye(3)[:2], (n, 2, 3)).copy()
    aperture[:, :, 2] = -slope
    camera = (basis[:, None, :, None]*aperture[:, :, None]).reshape(-1, 9)
    footprint = (basis[t, None, :, None]*np.eye(3)[None, :2, None]).reshape(-1, 9)
    # In a drag-limited pass the midpoint is slightly ahead of its chord.
    drag = .037*span
    prior = np.column_stack((drag*np.eye(3), -drag*np.eye(3), np.eye(3)))
    prior[2, :6] = 0.
    spread = .24+.45*span**2
    deviation = np.array([spread, spread, .2+.24*span**2])
    expected = np.array([0., 0., 7.8*span**2/8.])
    system = np.vstack((camera/.44, footprint/.65, prior/deviation[:, None]))
    observed = np.r_[floor.ravel()/.44, radar.ravel()/.65, expected/deviation]
    return np.linalg.lstsq(system, observed, rcond=None)[0].reshape(3, 3)


def _paths(track, obs, c, held, rows, selected):
    clock = track.time[rows]
    span = clock[-1]-clock[0]
    j = selected[rows]
    z = c.height[rows, :, j]
    close = c.error[rows, :, j]
    quality = c.quality[rows, N_IMAGE:]
    possible = ((quality > .57) & (c.conflict[rows] < .54) & (close < 1.45)
                & (z > .7) & (z < 15.5))
    if possible.any(1).sum() < 3:
        return
    floor = c.ray_world[rows, j]
    poses = track.pose(rows)
    origin, top = camera_origin(poses)
    slope = (origin-floor)/top[:, None]
    radar = c.xy[rows, N_IMAGE:]
    basis = _basis((clock-clock[0])/span)
    strong = (quality > .76) & (c.conflict[rows] < .45)
    ground = ((_distance(floor[:, None]-radar) < 1.5) & strong).any(1)
    centre = obs.ball[5*rows+2, j, :2]
    alternatives = (_distance(obs.ball[5*rows+2, :, :2]-centre[:, None]) > 12.)
    rivals = (alternatives & (c.ray_q[rows] > .62)
              & (c.ray_q[rows] > .78*c.ray_q[rows, j, None])).any(1)
    if rivals.sum() >= 2:
        return
    at, held_pose, valid, peaks = held
    u = (at[rows]-clock[0])/span
    held_basis = _basis(u)
    held_valid = valid[rows] & (u > 0) & (u < 1)
    for witnesses, k in _hypotheses(clock, floor, slope, radar, z, possible):
        if strong[witnesses, k].sum() < 2:
            continue
        actual = radar[witnesses, k]
        fit = _solve(basis, span, floor, slope, witnesses, actual)
        travel = fit[1, :2]-fit[0, :2]
        length = _distance(travel)
        gravity = 8.*fit[2, 2]/span**2
        if not (6. < length < 38.*span and 4.5 < gravity < 12.5):
            continue
        bend = fit[2, :2]
        parallel = np.dot(travel, bend)/length
        cross = _distance(bend-parallel*travel/length)
        if not (-.7 < parallel < .75+.075*span*length and cross < .62+.55*span**2):
            continue
        path = basis @ fit
        xyz = path.copy()
        xyz[:, :2] = floor+slope*path[:, 2, None]
        if (path[:, 2].min() < -.45 or not 2.15 < path[:, 2].max() < 15.5
                or not in_bounds(xyz[:, :2]).all() or (ground & (path[:, 2] > 1.3)).any()):
            continue
        offset = _distance(path[:, :2]-xyz[:, :2])
        reprojection = _distance(centre-project(path[:, :2], path[:, 2], poses))
        error = _distance(xyz[witnesses, :2]-actual)
        if (error.max() > 1.65 or np.median(error) > 1.05
                or offset.max() > 1.38 or np.median(offset) > .6
                or reprojection.max() > 14.5 or np.median(reprojection) > 7.):
            continue
        speed = _distance(np.diff(xyz[:, :2], axis=0))
        if (speed > np.minimum(6.75, 40.*np.diff(clock))).any():
            continue
        matches, seen = _checks(held_basis @ fit, held_pose[rows], peaks[rows], held_valid)
        if (matches.sum() < max(7, .60*seen.sum(), .95*len(rows))
                or matches.any(1).sum() < .64*len(rows)):
            continue
        score = len(witnesses)+.35*strong[witnesses, k].sum()-np.mean(error)-np.mean(offset)
        yield score, xyz, matches.any(1) & ~rivals, rows[witnesses]


def _reconcile(c, flight, rows, xyz, visible, witnesses, ray):
    valid = (visible & (xyz[:, 2] > .94) & (rows >= witnesses[0]-2) & (rows <= witnesses[-1]+2))
    if valid.sum() < 4:
        return
    occupied = flight.slot[rows] >= 0
    direct = occupied & (flight.slot[rows] < N_IMAGE+N_RADAR)
    diff = _distance(xyz[:, :2]-flight.xy[rows])
    dz = abs(xyz[:, 2]-flight.z[rows])
    conflict = valid & direct & ((diff > 2.45) | (dz > 1.1))
    take = valid & ~occupied
    if conflict.any():
        # One isolated reader can briefly jump to a player on the same
        # camera bearing. Removing a measured pair requires independent
        # footprint support on both sides and a substantial vertical error.
        if conflict.sum() > 1 or len(witnesses) < 5:
            return
        i = int(np.flatnonzero(conflict)[0])
        t = rows[i]
        if (witnesses[1] >= t or witnesses[-2] <= t or diff[i] < 5.5 or dz[i] < 1.55
                or flight.ray[t] != ray[t] or c.quality[t, flight.slot[t]] > .93):
            return
        take |= valid & (~direct | conflict)
    elif (valid & occupied & ~direct & ((diff > 2.8) | (dz > 1.2))).any():
        return
    if not take.any():
        return
    path = np.where(take[:, None], xyz[:, :2], flight.xy[rows])
    links = (take | occupied)[1:] & (take | occupied)[:-1]
    if (_distance(np.diff(path, axis=0))[links] > 6.8).any():
        return
    return take


def apply(track, obs, c, flight):
    """Return a mask of new estimates for protection in the path solver."""
    from .ball_flight import Flights

    fresh = np.zeros(len(c.group), bool)
    curved = _curved_camera(track, c, Flights.empty(len(c.group)))
    if not curved.any():
        return fresh
    ray = c.quality[:, :N_IMAGE].argmax(1)
    held = _clock_and_pose(track, obs, c.group)
    for a, b in runs(curved):
        if b-a < 5 or b-a > 22:
            continue
        rows = np.arange(a-1, b+1)
        if ((flight.slot[rows] >= 0).all() or c.group[a-1] != c.group[b]
                or track.blocked[rows].any()):
            continue
        paths = sorted(_paths(track, obs, c, held, rows, ray), key=lambda x: -x[0])
        if not paths:
            continue
        score, xyz, visible, witnesses = paths[0]
        # A short subset of the same observations can fit a different
        # bend at one edge. Keep only the exposure times where materially
        # competitive paths still agree. A second coherent depth track
        # therefore removes support throughout the ambiguous span.
        for other, alternative, _, _ in paths[1:]:
            if other < min(score-.8, .70*score):
                break
            visible &= _distance(xyz[:, :2]-alternative[:, :2]) <= 1.8
        valid = _reconcile(c, flight, rows, xyz, visible, witnesses, ray)
        if valid is None:
            continue
        use = rows[valid]
        flight.slot[use] = N_IMAGE+N_RADAR
        flight.ray[use] = ray[use]
        flight.xy[use] = xyz[valid, :2]
        flight.z[use] = xyz[valid, 2]
        flight.score[use] = .64
        flight.anchors[use] = witnesses[[0, -1]]
        flight.depth_gap[use] = False
        fresh[use] = True
        # The same contour can include a high ray without a second
        # exposure. Its model is a veto only. A compatible radar witness
        # can retain XY but a flat camera fallback is not a measured touch.
        pending = (flight.slot[rows] < 0) & (xyz[:, 2] > 1.15)
        remaining = rows[pending]
        flight.uncertainty[remaining] = True
        flight.depth_gap[remaining] = True
        flight.xy[remaining] = xyz[pending, :2]
    if fresh.any():
        _flanks(c, flight, fresh)
    return fresh


def _flanks(c, flight, fresh):
    from .ball_continuation import _ground

    # A formerly blocked neighbour can become reachable through the new
    # height. Do not promote it to direct camera without ground agreement.
    n = len(fresh)
    actual = np.flatnonzero(fresh)
    rows = np.clip(actual[:, None]+np.array([-2, -1, 1, 2]), 0, n-1)
    same = (c.group[actual, None] == c.group[rows]) & (flight.slot[rows] < 0)
    near = np.unique(rows[same])
    weak = near[~_ground(c, near)]
    flight.uncertainty[weak, :N_IMAGE] = True

    # A long release can move more than four metres in one exposure.
    # Check the two farther shoulders as well when the apparent floor
    # speed itself is evidence for an unresolved lift.
    rows = np.clip(actual[:, None]+np.array([-4, -3, 3, 4]), 0, n-1)
    inner = rows+np.sign(actual[:, None]-rows)
    same = (c.group[actual, None] == c.group[rows]) & (flight.slot[rows] < 0)
    outer, inner = rows[same], inner[same]
    j = c.quality[outer, :N_IMAGE].argmax(1)
    k = c.quality[inner, :N_IMAGE].argmax(1)
    fast = ((c.quality[outer, j] > .52) & (c.quality[inner, k] > .52)
            & (_distance(c.xy[outer, j]-c.xy[inner, k]) > 4.5) & ~_ground(c, outer))
    flight.uncertainty[outer[fast], j[fast]] = True
