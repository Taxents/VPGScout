"""Recover independently observed parts of a rejected ball trajectory.

A bad peak next to an accepted path can invalidate a long independent camera
sequence. Recheck only the actual measurements in its interior, after all
ordinary paths have had their opportunity. No prediction becomes a point.
"""
from __future__ import annotations

import numpy as np

from .ball import BALL_BIT, N_IMAGE, N_RADAR, in_bounds
from .ball_motion import _distance
from .ball_fast import _verify
from .ball_panel import _feet
from .smoother import commit, runs
from .timeline import AIR


def _anchors(track, t, xy, supported, group):
    """Test reachability from the established endpoints on both sides."""
    ok = np.ones(len(t), bool)
    blocked = False
    clock = track.time
    a, b = int(t[0]), int(t[-1])
    available = np.flatnonzero(supported)
    at = int(np.searchsorted(available, a))
    for edge, sign, index in ((a, -1, at-1), (b, 1, at)):
        if not 0 <= index < len(available):
            continue
        prior = available[index]
        if group[prior] != group[edge]:
            continue
        dt = abs(clock[t]-clock[prior])
        reach = np.minimum(6.7*abs(t-prior), .5+38.*dt)
        bad = _distance(xy-track.xy[prior, 22]) > reach
        if abs(prior-edge) == 1 and bad[0 if sign < 0 else -1]:
            blocked = True
        ok &= ~bad
    return ok if blocked else np.zeros(len(t), bool)


def _evidence(track, obs, c, t, j, xy):
    """Require time-aligned camera support and an independent HUD or foot."""
    delta = _distance(c.ray_world[t]-xy[:, None])
    quality = c.quality[t, :N_IMAGE]
    match = (delta <= 1.48) & (quality > .52)
    ray = np.where(match, quality, 0.).argmax(1)
    # Keep an original camera choice tied to that exact measured ray.
    # A HUD choice can be checked against any compatible optical bearing.
    ray = np.where(j < N_IMAGE, j, ray)
    selected = match[np.arange(len(t)), ray]
    native = c.native[t, ray]
    phases = obs.pts.reshape(-1, 5)[t]
    good = phases != np.iinfo(np.int64).min
    dt = (np.where(good, phases, 0)-track.pts[t, None])*(track.meta["timebase"][0]/track.meta["timebase"][1])
    valid = good & (abs(dt-np.arange(-2, 3)/30.) <= .016)
    hits = (native >= .45) & valid[:, [0, 1, 3, 4]]
    exposed = (selected & (c.frozen[t, ray] < 4)
               & hits[:, :2].any(1) & hits[:, 2:].any(1)
               & (phases[:, 2] == track.pts[t]) & (track.camera[t, 3] < 1.65))
    radar = ((c.quality[t, N_IMAGE:] >= .67) & (c.conflict[t] < .45)
             & (_distance(c.xy[t, N_IMAGE:]-xy[:, None]) <= 1.48)).any(1)
    image = obs.ball[5*t+2, ray, :2]
    feet = _feet(obs, track, t, image, xy)
    strong = exposed & (c.quality[t, ray] >= .76) & (hits.sum(1) >= 3)
    return exposed & radar, strong & feet, strong, ray


def _ordered(track, obs, t, ray):
    """Check true subframe progress between neighbouring measured bearings."""
    if len(t) < 3 or np.any(np.diff(t) != 1):
        return False
    pixels = obs.ball[5*t+2, ray, :2]
    q = 5*t[:-1, None]+2+np.arange(6)
    pts = obs.pts[q]
    if (np.any(pts == np.iinfo(np.int64).min) or np.any(np.diff(pts, axis=1) <= 0)
            or not np.array_equal(pts[:, 0], track.pts[t[:-1]])
            or pts[-1, -1] != track.pts[t[-1]]):
        return False
    u = (pts-pts[:, :1])/(pts[:, -1:]-pts[:, :1])
    if (abs(u-np.arange(6)/5.) > .13).any():
        return False
    delta = np.diff(pixels, axis=0)
    length = _distance(delta)
    target = pixels[:-1, None]+delta[:, None]*u[..., None]
    frames = obs.ball[q]
    error = _distance(frames[..., :2]-target[:, :, None])
    cost = np.where(frames[..., 2] >= .48, error, np.inf)
    ix = np.arange(len(delta))[:, None], np.arange(6)[None, :], cost.argmin(2)
    hit = cost[ix] < np.clip(.16*length[:, None], 2., 5.)
    measured = frames[ix][..., :2]
    direction = delta/np.maximum(length[:, None], .1)
    progress = ((measured-pixels[:-1, None])*direction[:, None]).sum(2)
    steps = np.diff(progress)
    linked = hit[:, 1:] & hit[:, :-1]
    good = ((length > 2.2) & (hit.sum(1) >= 5) & (hit[:, 0] & hit[:, -1])
            & ((steps > -.5) | ~linked).all(1) & (((steps > .35) & linked).sum(1) >= 3))
    return (good.sum() >= .65*len(good)
            and not (~good[2:] & ~good[1:-1] & ~good[:-2]).any())


def _segments(t, xy, clock, paired, carried, camera, valid):
    """Sparse endpoints, cuts and abrupt changes break a camera run."""
    use = np.flatnonzero(valid & (paired | carried | camera))
    if len(use) < 4:
        return
    dt = np.diff(clock[t[use]])
    speed = _distance(np.diff(xy[use], axis=0))/np.maximum(.001, dt)
    exposed = paired[use[1:]] & paired[use[:-1]]
    cuts = ((np.diff(t[use]) != 1) | (dt < .09) | (dt > .25)
            | (speed > np.where(exposed, 23., 12.5)))
    for segment in np.split(use, np.flatnonzero(cuts)+1):
        if len(segment) < 4:
            continue
        evidence = np.flatnonzero((paired | carried)[segment])
        if len(evidence) < 3:
            continue
        for seq in np.split(evidence, np.flatnonzero(np.diff(evidence) > 2)+1):
            if len(seq) < 3:
                continue
            rows = segment[seq[0]:seq[-1]+1]
            if len(rows) < 4 or np.ptp(xy[rows], axis=0).max() < 1.15:
                continue
            direction = np.diff(xy[rows], axis=0)/(6.*np.diff(clock[t[rows]])[:, None])
            acceleration = _distance(np.diff(direction, axis=0))
            if acceleration.max() <= 2.8 and acceleration.mean() <= 1.55:
                yield rows
                continue
            # A real kick can turn the trajectory abruptly. Recheck each
            # straight flank without letting the turn support either one.
            splits = np.flatnonzero(acceleration > 2.8)+2
            for sub in np.split(rows, splits):
                if len(sub) < 4 or not paired[sub].all() or np.ptp(xy[sub], axis=0).max() < 1.15:
                    continue
                motion = np.diff(xy[sub], axis=0)/(6.*np.diff(clock[t[sub]])[:, None])
                if _distance(np.diff(motion, axis=0)).mean() <= 1.55:
                    yield sub


def _lifted(track, obs, c, flight, t, j, usable):
    """Test actual paired heights and the four off-centre images on each leg."""
    ray = flight.ray[t]
    z = flight.z[t]
    rows = np.flatnonzero(usable & (flight.slot[t] == j) & (j >= N_IMAGE)
                          & (j < N_IMAGE+N_RADAR) & (ray >= 0)
                          & (z > 1.1) & (z < 9.) & ~flight.radar_veto[t])
    at, radar, image = t[rows], j[rows]-N_IMAGE, ray[rows]
    okay = ((c.quality[at, j[rows]] >= .72) & (c.conflict[at, radar] < .42)
            & (c.ray_q[at, image] >= .50) & (c.frozen[at, image] < 4)
            & (c.error[at, radar, image] <= 1.)
            & (abs(z[rows]-c.height[at, radar, image]) < .35)
            & (obs.pts[5*at+2] == track.pts[at]))
    rows = rows[okay]
    if len(rows) < 3:
        return
    start = np.flatnonzero(t[rows[2:]]-t[rows[:-2]] == 2)
    if not len(start):
        return
    ix = rows[start[:, None]+np.arange(3)]
    frames, slots, peaks = t[ix], j[ix], ray[ix]
    dt = np.diff(track.time[frames], axis=1)
    movement = np.diff(c.xy[frames, slots], axis=1)
    length = _distance(movement)
    vz = np.diff(z[ix], axis=1)/np.maximum(.001, dt)
    smooth = (((dt >= .11) & (dt <= .24)).all(1)
              & ((length > .6) & (length < 37.*dt)).all(1)
              & ((movement[:, 0]*movement[:, 1]).sum(1) > .72*length[:, 0]*length[:, 1])
              & (_distance(np.diff(movement, axis=1)[:, 0]) < 2.)
              & (abs(vz).max(1) < 12.) & (np.diff(vz, axis=1)[:, 0] < 4.))
    if not smooth.any():
        return
    keep = _verify(track, obs, c, frames[smooth], peaks[smooth], slots[smooth])
    measured = np.zeros(len(t), bool)
    measured[ix[smooth][keep]] = True
    for a, b in runs(measured):
        # Consecutive candidate rows need not be adjacent in the video.
        step = np.arange(a, b)
        yield from np.split(step, np.flatnonzero(np.diff(t[step]) > 1)+1)


def recover(track, obs, c, flight, scores, rejected, flight_only):
    """Retain measured location only, never touch or identity evidence."""
    if (obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])):
        return
    supported = track.supported[:, 22]
    blocked = track.blocked | (track.ball_disputed & ~flight_only) | ((track.flags & AIR) != 0)
    for begin, _, clear in track.meta.get("formation_resets", ()):
        blocked[max(0, begin-1):clear+1] = True
    clock = track.time
    for t, j in rejected:
        if (len(t) < 4 or np.any(np.diff(t) <= 0)
                or np.any(c.group[t] != c.group[t[0]]) or supported[t[0]:t[-1]+1].any()):
            continue
        observed = j < N_IMAGE+N_RADAR
        col = np.where(observed, j, 0)
        xy = np.where(observed[:, None], c.xy[t, col], flight.xy[t])
        usable = _anchors(track, t, xy, supported, c.group)
        usable &= (observed & obs.live[t] & ~blocked[t] & (scores[t, j] >= .71) & in_bounds(xy)
                   & ~flight.uncertainty[t, col] & ~flight.depth_gap[t])
        if (flight.slot[t] >= 0).any():
            for seg in _lifted(track, obs, c, flight, t, j, usable):
                if not _ordered(track, obs, t[seg], flight.ray[t[seg]]):
                    continue
                a, b = int(t[seg[0]]), int(t[seg[-1]]+1)
                if commit(track, 22, a, b, xy[seg], 2.6, a, b-1, 11):
                    track.disputes[a:b] |= BALL_BIT
                    track.z[a:b] = flight.z[a:b]
                    track.flags[a:b] |= AIR
                    supported[a:b] = True
        usable &= (flight.slot[t] < 0) & ~flight_only[t]
        if usable.sum() < 4:
            continue
        paired, carried, camera, ray = _evidence(track, obs, c, t, j, xy)
        for seg in _segments(t, xy, clock, paired, carried, camera, usable):
            if not _ordered(track, obs, t[seg], ray[seg]):
                continue
            a, b = int(t[seg[0]]), int(t[seg[-1]]+1)
            if commit(track, 22, a, b, xy[seg], 2.6, a, b-1, 11):
                track.disputes[a:b] |= BALL_BIT
                supported[a:b] = True
