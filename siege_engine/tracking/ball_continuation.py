"""Keep a verified flight separate from its apparent ground projection.

A new height requires another compatible HUD observation and the ordinary
independent optical tests. Beyond those observations a plausible continuation
can veto a flat interpretation, but cannot create any coordinates or height.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, N_RADAR, lift
from .ball_motion import _distance


def _ground(c, rows):
    camera = c.xy[rows, :N_IMAGE]
    radar = c.xy[rows, N_IMAGE:]
    return ((_distance(camera[:, :, None]-radar[:, None]) < 1.45)
            & (c.quality[rows, :N_IMAGE, None] > .58)
            & (c.quality[rows, None, N_IMAGE:] > .71)
            & (c.conflict[rows, None] < .43)).any((1, 2))


def reconcile(track, c, result):
    """Reject a competing depth spike *inside* a longer observed loft.

    Two neighboring selections already share one validated bounding arc.
    Another window may instead grab a decoy at a different height when raw
    radar peaks cross. Preserve the surrounding path. A contradictory depth
    has no right to direct or elevation credit on the contested exposure.
    """
    t = np.flatnonzero(result.slot >= 0)
    if len(t) < 3:
        return
    left, centre, right = t[:-2], t[1:-1], t[2:]
    ls, rs = result.anchors[left], result.anchors[right]
    possible = ((ls == rs).all(1) & (ls[:, 0] <= left) & (ls[:, 1] >= right)
                & (ls[:, 1]-ls[:, 0] >= 5) & (right-left <= 5)
                & (ls != result.anchors[centre]).any(1)
                & (c.group[left] == c.group[right]))
    left, centre, right = left[possible], centre[possible], right[possible]
    if not len(centre):
        return
    clock = track.time
    dt = clock[right]-clock[left]
    u = (clock[centre]-clock[left])/dt
    xy = result.xy[left]+(result.xy[right]-result.xy[left])*u[:, None]
    z = result.z[left]+(result.z[right]-result.z[left])*u+4.9*u*(1-u)*dt**2
    delta = _distance(result.xy[centre]-xy)
    bad = ((delta > 2.6+.5*dt**2) & (abs(z-result.z[centre]) > .95)
           & (z > .95))
    rows = centre[bad]
    result.uncertainty[rows, :] = True
    result.depth_gap[rows] = True
    result.xy[rows] = xy[bad]
    result.slot[rows] = result.ray[rows] = -1
    result.z[rows] = np.nan
    result.score[rows] = 0.
    result.anchors[rows] = -1


def extend(track, obs, c, seed, held, result):
    """Test one extra measured depth anchor against the existing arc.

    Use a single frozen copy of prior flight evidence. An extension cannot
    seed the next extension, nor can a fitted point become a direct sensor
    measurement. Each window must include a real prior depth observation.
    """
    from .ball_flight import Flights, _windows

    ray, slot, xyz, weight, conflict = seed
    valid = result.slot >= 0
    direct = (valid & (result.slot == slot) & (result.ray == ray) & (weight > .41)
              & (result.slot < N_IMAGE+N_RADAR))
    extra = ((weight >= .44) & (xyz[:, 2] > 1.35) & ~valid & ~conflict)
    if not extra.any() or not direct.any():
        return
    n = len(valid)
    candidate = Flights.empty(n)
    rays, slots, points, weights = ray.copy(), slot.copy(), xyz.copy(), weight.copy()
    rays[valid], slots[valid] = result.ray[valid], result.slot[valid]
    points[valid, :2] = result.xy[valid]
    points[valid, 2] = result.z[valid]
    weights[valid & ~direct] = .42
    augmented = rays, slots, points, weights, conflict
    trials = {}
    extra_rows = np.flatnonzero(extra)
    clock = track.time
    for direction in (-1, 1):
        for lag in (1, 2, 3, 4):
            t = extra_rows
            a = t-direction*lag
            previous = a[:, None]-direction*np.arange(4)
            inside = ((previous >= 0) & (previous < n)).all(1)
            t, a, previous = t[inside], a[inside], previous[inside]
            same = (c.group[t] == c.group[previous[:, -1]]) & valid[previous].all(1)
            gap = t[:, None]-direction*np.arange(1, lag)
            same &= ~valid[gap].any(1)
            t, a, previous = t[same], a[same], previous[same]
            if not len(t):
                continue
            delta = xyz[t]-points[a]
            before = points[a]-points[previous[:, -1]]
            dt = np.abs(clock[t]-clock[a])
            prior_dt = np.abs(clock[a]-clock[previous[:, -1]])
            likely = ((_distance(delta[:, :2]) < 41.*dt) & (abs(delta[:, 2]) < 17.*dt)
                      & (_distance(delta[:, :2]-before[:, :2]*(dt/prior_dt)[:, None]) < 2.+.72*lag)
                      & (np.sum(delta[:, :2]*before[:, :2], axis=1) > 0.))
            t, a = t[likely], a[likely]
            if not len(t):
                continue
            moving = t[:, None]-direction*np.arange(lag)
            clean = ~_ground(c, moving.ravel()).reshape(moving.shape).any(1)
            t, a = t[clean], a[clean]
            for length in (4, 6, 8, 10):
                sub = a[:, None]-direction*np.arange(length)
                good = ((sub >= 0) & (sub < n)).all(1)
                sub = sub[good]
                covered = valid[sub].all(1) & direct[sub].any(1)
                covered &= c.group[t[good]] == c.group[sub[:, -1]]
                if covered.any():
                    start = np.minimum(sub[covered, -1], t[good][covered])
                    trials.setdefault(length+lag, []).append(start)
    for length, parts in trials.items():
        starts = np.unique(np.concatenate(parts))
        _windows(track, obs, c, augmented, held, length, candidate, starts=starts)
    # A rejected new endpoint cannot certify an interior segment. There is
    # no new depth measurement on that side if its ray does not fit.
    t = np.flatnonzero((candidate.slot >= 0) & ~valid)
    if not len(t):
        return
    anchors = candidate.anchors[t]
    end = np.where(extra[anchors[:, 0]], anchors[:, 0], anchors[:, 1])
    use = ((candidate.slot[end] == slot[end]) & (candidate.ray[end] == ray[end])
           & extra[end])
    t = t[use]
    for key in ("slot", "ray", "xy", "z", "score", "anchors"):
        getattr(result, key)[t] = getattr(candidate, key)[t]


def between(track, c, seed, result):
    """A missing depth between two high observations does not prove a landing.

    An unconfirmed endpoint needs a second adjacent depth pair to even
    qualify for this veto. Tag uncertainty only, without choosing a ray or
    generating a horizontal location. A real ground match breaks the veto.
    """
    _, _, xyz, w, _ = seed
    confirmed = result.slot >= 0
    if not confirmed.any():
        return
    clock = track.time
    high = ((w > .45) & (xyz[:, 2] > 1.8) & ~result.depth_gap & ~track.blocked)
    span = np.diff(clock)
    pair = (high[:-1] & high[1:] & (c.group[:-1] == c.group[1:])
            & (_distance(np.diff(xyz[:, :2], axis=0)) < 41.*span)
            & (abs(np.diff(xyz[:, 2])) < 17.*span))
    observed = confirmed | (np.r_[False, pair] | np.r_[pair, False])
    at = np.flatnonzero(observed)
    a, b = at[:-1], at[1:]
    valid = ((b-a > 1) & (b-a <= 4) & (c.group[a] == c.group[b])
             & (confirmed[a] | confirmed[b]))
    a, b = a[valid], b[valid]
    if not len(a):
        return
    xy = np.where(confirmed[:, None], result.xy, xyz[:, :2])
    z = np.where(confirmed, result.z, xyz[:, 2])
    dt = clock[b]-clock[a]
    ok = ((np.minimum(z[a], z[b]) > 1.8) & (np.abs(z[a]-z[b]) < 17.*dt)
          & (dt <= .72) & (_distance(xy[a]-xy[b]) < 41.*dt))
    a, b = a[ok], b[ok]
    if not len(a):
        return
    times = np.minimum(a[:, None]+np.arange(1, 4), b[:, None])
    inside = times < b[:, None]
    ground = _ground(c, times.ravel()).reshape(times.shape)
    valid = ~(inside & (ground | track.blocked[times])).any(1)
    result.uncertainty[times[valid][inside[valid]], :] = True


def question(track, c, result):
    """A smooth high continuation may not splice into an unsupported flat ray."""
    valid = result.slot >= 0
    count = len(valid)
    if count < 5 or not valid.any():
        return
    clock = track.time
    for direction in (-1, 1):
        ends = np.flatnonzero(valid & (result.z > 2.2))
        past = ends[:, None]-direction*np.arange(4)
        future = ends[:, None]+direction*np.arange(1, 8)
        good = ((past >= 0) & (past < count)).all(1)
        ends, past, future = ends[good], past[good], future[good]
        now = np.clip(future, 0, count-1)
        good = (valid[past].all(1) & (c.group[past[:, -1]] == c.group[ends])
                & ~valid[now[:, 0]])
        ends, past, now, future = ends[good], past[good], now[good], future[good]
        if not len(ends):
            continue
        dt = np.abs(clock[now]-clock[ends, None])
        span = np.abs(clock[ends]-clock[past[:, -1]])
        velocity = (result.xy[ends]-result.xy[past[:, -1]]) / span[:, None]
        predicted = result.xy[ends, None]+velocity[:, None]*dt[:, :, None]
        rise = (result.z[ends]-result.z[past[:, -1]])/span
        # A conservative drop bound accommodates natural deceleration and
        # noise at the last measured height. A true ground match wins.
        low = (result.z[ends, None]-.6+(rise-8.*span-1.6)[:, None]*dt-10.5*dt**2)
        high = result.z[ends, None]+1.2+(rise+2.)[:, None]*dt
        z, err = lift(c.ray_world[now], track.pose(now)[..., None, :], predicted[:, :, None])
        continued = ((z > np.maximum(.85, low[:, :, None]-1.)) & (z < high[:, :, None]+1.2)
                     & (err < 1.7+1.6*dt[:, :, None]) & (c.ray_q[now] > .42)
                     & (c.frozen[now] <= 3) & (track.camera[now, 3, None] < 1.7))
        available = ((c.group[now] == c.group[ends, None]) & ~valid[now]
                     & (dt > 0.) & ~track.blocked[now] & (future == now))
        available &= ~_ground(c, now.ravel()).reshape(now.shape)
        available = np.logical_and.accumulate(available, axis=1)
        certain = (low > .75) & continued.any(2)
        # Once the conservative height bound runs out, only a sustained
        # continuation along the same ray family can exclude a flat path.
        # The test below emits no point. It gates real alternatives only.
        high_ray = (continued & (z > 1.65) & (err < 1.35+1.35*dt[:, :, None])
                    & (c.ray_q[now] > .58)).any(2)
        series = np.cumsum(~high_ray, axis=1) <= 1
        series &= high_ray & (np.cumsum(certain, axis=1) >= 1)
        series &= (np.cumsum(high_ray, axis=1) >= 2)
        series &= (dt <= 1.02) & (result.z[ends, None] > 4.)
        veto = available & (certain | series)
        rows = now[veto]
        result.uncertainty[rows, :] = True
        result.depth_gap[rows] = True
        # A nearby measured footprint with uncertain height is preferable
        # to a distant bright rival. No position is committed by this gate.
        local = ~np.isfinite(result.xy[rows]).all(1)
        rows, centre = rows[local], predicted[veto][local]
        delta = _distance(c.xy[rows, N_IMAGE:]-centre[:, None])
        plausible = ((delta < 2.25) & (c.quality[rows, N_IMAGE:] >= .72)
                     & (c.conflict[rows] < .45))
        alone = plausible.sum(1) == 1
        centre[alone] = c.xy[rows[alone], N_IMAGE+plausible[alone].argmax(1)]
        result.xy[rows[alone]] = centre[alone]
        result.radar_veto[rows[~alone]] = True


def unresolved_depth(track, c, seed, result):
    """Three credible nearby depth pairs preclude an unqualified flat choice.

    A short outage can leave too few points to validate the loft. There is
    no evidence for a landing unless another sensor supports it. Question
    only the unpaired camera choices in the adjacent half-second. The veto
    cannot produce a height, bridge a cut or remove a matched ground point.
    """
    _, _, xyz, w, _ = seed
    found = (w > .28) & (xyz[:, 2] > 1.) & ~track.blocked
    if len(found) < 4 or found.sum() < 3:
        return
    clock = track.time
    span = np.diff(clock)
    step = ((c.group[1:] == c.group[:-1]) & found[1:] & found[:-1]
            & (_distance(np.diff(xyz[:, :2], axis=0)) < np.minimum(6.85, 41.*span))
            & (abs(np.diff(xyz[:, 2])) < 3.2))
    centre = np.flatnonzero(step[1:] & step[:-1])+1
    if not len(centre):
        return
    n = len(found)
    for direction in (-1, 1):
        end = centre+direction
        missing = end+direction
        possible = (missing >= 0) & (missing < n)
        end = end[possible]
        end = end[~found[end+direction]]
        next_rows = np.clip(end[:, None]+direction*np.arange(1, 4), 0, n-1)
        if not len(next_rows):
            continue
        valid = ((c.group[next_rows] == c.group[end, None]) & ~track.blocked[next_rows]
                 & (result.slot[next_rows] < 0) & (abs(clock[next_rows]-clock[end, None]) <= .55))
        matched = _ground(c, next_rows.ravel()).reshape(next_rows.shape)
        valid = np.logical_and.accumulate(valid & ~matched, axis=1)
        rows = next_rows[valid]
        # An alternative camera ray can be a real player touch. Without
        # footprint evidence, its depth is unresolved until the break.
        no_hud = ~((c.quality[rows, N_IMAGE:] > .43) & (c.conflict[rows] < .6)).any(1)
        disputed = rows[no_hud]
        result.uncertainty[disputed, :] = True
        result.depth_gap[disputed] = True
