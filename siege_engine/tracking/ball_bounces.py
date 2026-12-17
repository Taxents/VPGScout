"""Camera-only releases followed by repeated, independently visible bounces.

A smooth curve in the image does not identify a world path. Require a release
at an observed body and two downward-to-upward changes along the camera ray.
A separately observed, lower arc between those changes distinguishes a
rebound from a pass curling along the ground. The selected height remains
an estimate. No body receives possession credit from this test.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, camera_origin, lift
from .ball_motion import _distance
from .smoother import runs


def _witness(held, track, obs, j, b):
    """Check the break at an exposure with independent native-rate samples."""
    at, _, valid, pixels = held
    rows = np.arange(b-1, b+2)
    other = rows[:, None]+np.array([-1, 1])
    centre = obs.ball[5*rows+2, j[rows], :2]
    flank = obs.ball[5*other+2, j[other], :2]
    clock = track.time
    u = (at[rows]-clock[rows, None])/(clock[other]-clock[rows, None])
    expected = centre[:, None]+(flank-centre[:, None])*u[..., None]
    d = _distance(pixels[rows, :, :, :2]-expected[:, :, None])
    hits = ((pixels[rows, :, :, 2] > .61) & (d < 8.)).any(2) & valid[rows]
    return hits.sum() >= 4 and hits[1].any() and (hits[1].all() or hits.sum() >= 5)


def _impulses(track, c, xy, valid):
    """Signed change in apparent vertical velocity, with transverse veto."""
    clock = track.time
    delta = np.diff(xy, axis=0)/np.diff(clock)[:, None]
    moving = (valid[1:] & valid[:-1] & (c.group[1:] == c.group[:-1])
              & (_distance(delta) < 41.))
    rows = np.flatnonzero(moving[1:] & moving[:-1])+1
    impulse = np.zeros(len(valid))
    if not len(rows):
        return impulse
    origin, top = camera_origin(track.pose(rows))
    direction = (origin-xy[rows])/top[:, None]
    step = delta[rows-1]-delta[rows]
    vertical = np.sum(step*direction, axis=1)/np.maximum(.05, np.sum(direction**2, axis=1))
    transverse = _distance(step-vertical[:, None]*direction)
    plausible = ((vertical > 2.4) & (vertical < 23.) & (_distance(step) > 8.)
                 & (transverse < 2.7+.47*_distance(step)))
    impulse[rows] = np.where(plausible, vertical, 0.)
    return impulse


def _rebound(track, c, xy, valid, b, d):
    """A second, lower arc with forward travel between the two impulses."""
    rows = np.arange(b, d+1)
    if not valid[rows].all() or c.group[b] != c.group[d]:
        return False
    clock = track.time
    span = clock[d]-clock[b]
    u = (clock[rows]-clock[b])/span
    chord = xy[b] + (xy[d]-xy[b])*u[:, None]
    z, cross = lift(xy[rows], track.pose(rows), chord)
    phi = 4.*u*(1.-u)
    peak = np.dot(phi, z)/np.dot(phi, phi)
    gravity = 8.*peak/span**2
    distance = _distance(xy[d]-xy[b])
    return (3.8 < gravity < 24. and .32 < peak < 3.8 and distance > 2.3
            and distance < 38.*span and np.max(cross) < 1.25
            and np.max(abs(z-phi*peak)) < .42)


def _events(track, obs, c, held, curved):
    """Find a launch at a body followed by two independently measured breaks."""
    n = len(curved)
    quality = c.quality[:, :N_IMAGE]
    row = np.arange(n)
    j = quality.argmax(1)
    xy = c.xy[row, j]
    valid = ((quality[row, j] > .56) & (c.confidence[row, j] > .70)
             & (track.camera[:, 3] < 1.65) & ~track.blocked)
    pixel = obs.ball[5*row+2, j, :2]
    feet = obs.bodies
    delta = (feet[:, :, :2]-pixel[:, None])/np.maximum(12., feet[:, :, 2:3])
    body = ((abs(delta[:, :, 0]) < .46) & (delta[:, :, 1] > -.21)
            & (delta[:, :, 1] < .29) & (feet[:, :, 3] > .47)).any(1)
    radar = c.xy[:, N_IMAGE:]
    ground = ((_distance(xy[:, None]-radar) < 1.45)
              & (c.quality[:, N_IMAGE:] > .71) & (c.conflict < .45)).any(1)
    impulse = _impulses(track, c, xy, valid)
    first = (body & valid) | ground
    for lo, hi in runs(curved):
        candidates = np.arange(max(lo-5, 1), min(lo+1, hi))
        before = np.maximum(0, candidates-1)
        support = (first[before] & (_distance(xy[before]-xy[candidates]) < 2.2)
                   & (c.group[before] == c.group[candidates]))
        prior = first[candidates] & valid[candidates] & (support | ground[candidates])
        if not prior.any():
            continue
        a = int(candidates[prior][-1])
        for b in range(max(a+7, hi-1), min(a+21, hi+5, n-4)):
            if (c.group[b] != c.group[a] or impulse[b] < 4. or body[b]
                    or _distance(xy[b]-xy[a]) < 8. or not _witness(held, track, obs, j, b)):
                continue
            for d in range(b+3, min(b+10, n-2)):
                if (impulse[d] <= 0. or impulse[d] > impulse[b]*1.35
                        or not _rebound(track, c, xy, valid, b, d)):
                    continue
                travel = xy[b]-xy[a]
                after = xy[d]-xy[b]
                if (np.dot(travel, after) < .66*_distance(travel)*_distance(after)
                        or not _witness(held, track, obs, j, d)):
                    continue
                yield a, b, d, int(j[a]), int(j[b])
                break


def _launch_delay(track, c, a, point):
    """Allow one obscured interval between the last held ray and the loft.

    A pair of measured outgoing rays must project back to the held location
    one exposure later. Never emit a measurement at that missing tick.
    """
    if np.any((c.ray_q[a+1] > .45) & (_distance(c.ray_world[a+1]-point) < 7.)):
        # When both shoulders are visible, locate the break between grid
        # ticks from the incoming and outgoing velocity. The two lines must
        # agree at that instant to within the uncertainty of a single ray.
        rows = np.array([a-1, a+1, a+2])
        j = c.quality[rows, :N_IMAGE].argmax(1)
        if ((c.group[rows] != c.group[a]).any() or (c.quality[rows, j] < .65).any()):
            return 0.
        previous, after, later = c.ray_world[rows, j]
        clock = track.time
        dt = clock[a+1]-clock[a]
        incoming = (point-previous)*dt/(clock[a]-clock[a-1])
        outgoing = (later-after)*dt/(clock[a+2]-clock[a+1])
        delta = outgoing-incoming
        change = _distance(delta)
        if change < 1.8 or _distance(incoming) > 2.15 or _distance(outgoing) > 41.*dt:
            return 0.
        fraction = float(np.dot(outgoing-(after-point), delta)/change**2)
        miss = _distance(point+fraction*incoming-(after-(1.-fraction)*outgoing))
        if .16 <= fraction <= .86 and miss < .63 and _distance(incoming)*fraction < .85:
            return fraction
        return 0.
    rows = np.array([a+2, a+3])
    j = c.quality[rows, :N_IMAGE].argmax(1)
    if (c.quality[rows, j] < .68).any():
        return 0
    p, q = c.ray_world[rows, j]
    now = track.time
    dt = now[a+3]-now[a+2]
    prior = p-(q-p)*(now[a+2]-now[a+1])/dt
    return int(_distance(prior-point) < 1.55 and .7 < _distance(q-p) < 41.*dt)


def propose(track, obs, c, seed, held, result, curved):
    """Fit the first flight and test every selected sample against held rays."""
    from .ball_flight import _sparse

    ray, slot, xyz, weight, conflict = seed
    for a, b, d, j, k in _events(track, obs, c, held, curved):
        if (conflict[a] or conflict[b] or weight[a] > .40 or weight[b] > .40
                or (result.slot[a:b+1] >= 0).any()):
            continue
        rays, points, weights = ray.copy(), xyz.copy(), weight.copy()
        rays[a], rays[b] = j, k
        points[[a, b], :2] = c.xy[[a, b], [j, k]]
        points[[a, b], 2] = 0.
        weights[[a, b]] = 0.
        alternate = rays, slot, points, weights, conflict
        delay = _launch_delay(track, c, a, points[a, :2])
        _sparse(track, obs, c, alternate, held, b-a+1, result, np.array([a]),
                release=True, delay=delay)
        if (result.slot[a:b] >= 0).any():
            # The first impact and rebound do not establish a grounded touch.
            result.uncertainty[b:d, :] = True
            if delay == 1:
                result.uncertainty[a+1, :] = True
