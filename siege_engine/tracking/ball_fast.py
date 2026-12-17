"""Short rapid ball flights confirmed at both source and HUD cadence.

A whole rapid approach can fit between three grid centres. The conventional
longer ballistic fit would require a fourth paired centre after a deflection.
Use three actual simultaneous depth observations and independently check the
intervening exposures. This does not predict an impact, touch or outcome.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, N_RADAR, ground
from .ball_flight import project
from .ball_motion import _distance


def _pairs(track, c):
    """Select a single compatible moving ray and footprint per centre."""
    valid = ((c.confidence[:, None, :N_IMAGE] >= .64) & (c.ray_q[:, None] > .36)
             & (c.frozen[:, None] < 4) & (c.quality[:, N_IMAGE:, None] >= .69)
             & (c.conflict[:, :, None] < .42) & (c.error < 1.35)
             & (c.height > .72) & (c.height < 7.5)
             & (track.camera[:, 3, None, None] < 1.55)
             & ~track.blocked[:, None, None])
    t = np.flatnonzero(valid.any((1, 2)))
    score = c.confidence[t, None, :N_IMAGE]*c.quality[t, N_IMAGE:, None]
    score *= np.exp(-.5*(c.error[t]/1.05)**2)
    score = np.where(valid[t], score, 0.)
    best = score.reshape(len(t), N_IMAGE*N_RADAR).argmax(1)
    j, k = best%N_IMAGE, best//N_IMAGE
    confidence = score[np.arange(len(t)), k, j]
    chosen = c.xy[t, N_IMAGE+k]
    heights = c.height[t, k, j]
    different = ((abs(c.height[t]-heights[:, None, None]) > .9)
                 | (_distance(c.xy[t, N_IMAGE:]-chosen[:, None]) > 1.6)[:, :, None])
    competitor = np.where(different, score, 0.).max((1, 2))
    ground = ((_distance(c.xy[t, :N_IMAGE]-chosen[:, None]) < 1.6)
              & (c.quality[t, :N_IMAGE] > .57))
    use = (competitor < .68*confidence) & ~ground.any(1)
    return t[use], j[use], k[use]+N_IMAGE


def _verify(track, obs, c, t, j, k):
    """Check four independent time samples per leg, on the original clock."""
    left = t[:, :-1, None]
    index = 5*left+2+np.arange(1, 5)
    pts = obs.pts[index]
    a, b = obs.pts[5*left+2], obs.pts[5*left+7]
    missing = np.iinfo(np.int64).min
    valid = (a != missing) & (b != missing) & (a < pts) & (pts < b)
    delta = np.where(valid, pts, 0)-np.where(valid, a, 0)
    width = np.where(valid, b, 1)-np.where(valid, a, 0)
    u = delta/width
    numerator, denominator = obs.meta["timebase"]
    elapsed = width*(numerator/denominator)
    valid &= abs(elapsed - np.diff(track.time[t], axis=1)[..., None]) <= .034
    valid &= (abs(u-np.arange(1, 5)*.2) <= .13)

    def mix(x):
        return x[:, :-1, None]+np.diff(x, axis=1)[:, :, None]*u[..., None]

    centres = obs.ball[5*t+2, j, :2]
    targets = mix(centres)
    samples = obs.ball[index]
    strong = samples[..., 2] >= .55
    err = _distance(samples[..., :2]-targets[..., None, :])
    measured = np.where(strong, err, np.inf).min(3)
    flat = project(mix(c.xy[t, k]), np.zeros_like(u), mix(track.pose(t)))
    alternative = _distance(samples[..., :2]-flat[..., None, :])
    competing = np.where(strong, alternative, np.inf).min(3)
    good = valid & (measured <= 12.)
    prefer = good & (measured+5. < competing)
    distinct = np.diff(np.concatenate((a, pts, b), axis=2), axis=2) > 0
    return ((good.sum(2) >= 3).all(1) & (prefer.sum(2) >= 2).all(1)
            & (prefer.sum((1, 2)) >= 5) & distinct.all((1, 2)))


def windows(track, obs, c):
    """Three distinct measured centres at physically compatible velocities."""
    t, ray, slot = _pairs(track, c)
    a = np.flatnonzero((t[2:]-t[:-2] == 2) & (c.group[t[2:]] == c.group[t[:-2]]))
    rows = a[:, None]+np.arange(3)
    t, j, k = t[rows], ray[rows], slot[rows]
    if not len(t):
        return t, j, k
    dt = np.diff(track.time[t], axis=1)
    xy = c.xy[t, k]
    delta = np.diff(xy, axis=1)
    speed = _distance(delta)
    step = np.where(dt > 0., dt, 1.)
    velocity = delta/step[:, :, None]
    z = c.height[t, k-N_IMAGE, j]
    vz = np.diff(z, axis=1)/step
    screen = obs.ball[5*t+2, j, :2]
    d = _distance(np.diff(screen, axis=1))
    straight = (delta[:, 0]*delta[:, 1]).sum(1)
    use = (((dt >= .11) & (dt <= .24)).all(1)
           & (speed <= np.minimum(6.84, 41.*dt)).all(1)
           & (speed >= 1.65).all(1)
           & (_distance(xy[:, -1]-xy[:, 0]) > 5.2)
           & (straight > .86*speed[:, 0]*speed[:, 1])
           & (_distance(velocity[:, 1]-velocity[:, 0]) <= 15.)
           & (z.max(1) > 1.26) & (abs(vz).max(1) < 14.)
           & (np.diff(vz, axis=1)[:, 0] > -10.) & (np.diff(vz, axis=1)[:, 0] < 5.)
           & (d.min(1) >= 11.) & (_distance(screen[:, -1]-screen[:, 0]) >= 46.))
    t, j, k = t[use], j[use], k[use]
    if len(t):
        ok = _verify(track, obs, c, t, j, k)
        t, j, k = t[ok], j[ok], k[ok]
    return t, j, k


def seed(track, obs, c, flight):
    """Offer only fresh compatible selected pairs. Never replace a measured arc."""
    new = np.zeros(len(track.pts), bool)
    t, j, k = windows(track, obs, c)
    if not len(t):
        return new
    prior = flight.slot[t]
    close = (_distance(flight.xy[t]-c.xy[t, k]) < 1.65)
    use = (((prior < 0) | ((prior == k) & (flight.ray[t] == j))).all(1)
           & (~flight.depth_gap[t] | ~np.isfinite(flight.xy[t, 0]) | close).all(1)
           & ~flight.radar_veto[t].any(1))
    use &= ~track.supported[t, 22].any(1)
    t, j, k = t[use], j[use], k[use]
    if not len(t):
        return new
    best, pos = np.unique(t, return_index=True)
    missing = flight.slot[best] < 0
    at, pos = best[missing], pos[missing]
    ray, slot = j.ravel()[pos], k.ravel()[pos]
    flight.ray[at] = ray
    flight.slot[at] = slot
    flight.xy[at] = c.xy[at, slot]
    flight.z[at] = c.height[at, slot-N_IMAGE, ray]
    flight.anchors[at] = t[pos//3][:, [0, -1]]
    # The verified trajectory can choose the measurement. It cannot
    # increase a weak local observation to direct confidence.
    flight.score[at] = .69
    new[at] = True
    if len(at):
        _continue(track, obs, c, flight, new)
    return new


def constrain(c, flight, scores, new):
    """Keep the rapid measured path distinct from a nearby static peak."""
    t = np.flatnonzero(new)
    if not len(t):
        return
    k = flight.slot[t]
    keep = scores[t, k].copy()
    scores[t] = 0.
    scores[t, k] = keep
    for lag in (-1, 1):
        ind = np.clip(t+lag, 0, len(c.group)-1)
        same = (c.group[t] == c.group[ind]) & (flight.slot[ind] < 0)
        rows = ind[same]
        if not len(rows):
            continue
        d = _distance(c.xy[rows]-flight.xy[t[same], None])
        # Do not let an independent, simultaneous ground match disappear.
        q = c.quality[rows]
        near = _distance(c.xy[rows, :N_IMAGE, None]-c.xy[rows, None, N_IMAGE:])
        paired = ((near < 1.5) & (q[:, :N_IMAGE, None] > .55)
                  & (q[:, None, N_IMAGE:] > .66) & (c.conflict[rows, None] < .45))
        veto = (d > 7.38) & ~np.column_stack((paired.any(2), paired.any(1)))
        scores[rows, :N_IMAGE+N_RADAR] *= ~veto


def _continue(track, obs, c, flight, new):
    """Keep the original depth witnesses fixed while checking later rays."""
    from . import ball_optical
    from .ball_continuation import _ground
    from .ball_flight import _clock_and_pose

    direct = (flight.slot >= N_IMAGE) & (flight.slot < N_IMAGE+N_RADAR)
    stable = (flight.slot >= 0)
    n = len(stable)
    held = _clock_and_pose(track, obs, c.group)
    empirical = (flight.ray.copy(), flight.slot.copy(),
                 np.column_stack((flight.xy, flight.z)),
                 np.where(direct, flight.score, 0), np.zeros(n, bool))
    choices = c.ray_q.argmax(1)
    proposals = []
    for direction in (-1, 1):
        for end in np.flatnonzero(direct & (flight.z > 2.2)):
            if not (0 <= end+direction < n) or stable[end+direction]:
                continue
            history = end-direction*np.arange(4)
            history = history[(history >= 0) & (history < n)]
            history = history[np.logical_and.accumulate(
                direct[history] & (c.group[history] == c.group[end]))][::-1]
            if len(history) < 3 or not new[history].any():
                continue
            following = end+direction*np.arange(1, 6)
            following = following[(following >= 0) & (following < n)]
            ok = ((c.group[following] == c.group[end]) & ~stable[following]
                  & ~track.blocked[following] & ~_ground(c, following)
                  & (track.camera[following, 3] < 1.65))
            following = following[np.logical_and.accumulate(ok)]
            if len(following) < 2:
                continue
            following, angle = ball_optical._measured_rays(track, c, flight, history, following)
            choices[following] = angle
            for length in range(len(following), 1, -1):
                t = following[:length]
                match = ball_optical._check(track, obs, c, empirical, held, history, history,
                                            t, choices, direction)
                if match is None:
                    continue
                if (_distance(flight.xy[t]-match[0]) > 1.65).any():
                    continue
                proposals.append((t, history, *match))
                break
    ball_optical.merge(c, flight, proposals)
    new |= ~stable & (flight.slot >= 0)


def unresolved(track, obs, c, flight):
    """Forbid a flat splice through a continuing, unresolved high path.

    A deflection can change both horizontal and vertical speed. Once depth
    has disappeared, a string of camera rays moving through the same image
    neighbourhood is not a sequence of measured landings. An independently
    visible foot, HUD match or a new phase ends this veto.
    """
    from .ball_continuation import _ground

    valid = flight.slot >= 0
    n = len(valid)
    result = np.zeros(n, bool)
    clock = track.time
    if n < 4 or not valid.any():
        return
    possible = np.flatnonzero(valid & (flight.z >= 1.8))
    for direction in (-1, 1):
        end = possible[(possible >= 2) & (possible < n-2)]
        end = end[~valid[end+direction]]
        past = end[:, None]-direction*np.arange(3)
        ok = (valid[past].all(1) & (c.group[past[:, -1]] == c.group[end])
              & (flight.z[past].min(1) >= .9))
        end, past = end[ok], past[ok]
        if not len(end):
            continue
        target = end[:, None]+direction*np.arange(1, 8)
        rows = np.clip(target, 0, n-1)
        close = ((rows == target) & (c.group[rows] == c.group[end, None])
                 & ~valid[rows] & ~track.blocked[rows] & (track.camera[rows, 3] < 1.68))
        radar = (c.quality[rows, N_IMAGE:] >= .58) & (c.conflict[rows] < .45)
        close &= ~radar.any(2) & ~_ground(c, rows.ravel()).reshape(rows.shape)
        # A matched dribble on the floor can resolve the end of the flight.
        ray = c.ray_q[rows].argmax(2)
        xy = c.ray_world[rows, ray]
        feet = obs.bodies[rows]
        delta = _distance(ground(feet[..., :2], track.pose(rows)[..., None, :])-xy[:, :, None])
        body = ((delta < 1.6) & (feet[..., 3] > .50)).any(2)
        held = body[:, 1:] & body[:, :-1] & (_distance(np.diff(xy, axis=1)) < 2.65)
        close[:, 1:] &= ~held
        close[:, :-1] &= ~held
        close = np.logical_and.accumulate(close, axis=1)

        # The first three depth measurements supply only a conservative
        # lower height bound. If that runs out, require continuing optical
        # support through an already established uncertainty interval.
        span = np.abs(clock[end]-clock[past[:, -1]])
        dt = np.abs(clock[rows]-clock[end, None])
        rise = (flight.z[end]-flight.z[past[:, -1]])/span
        low = flight.z[end, None]-.55+(rise-7.5*span-1.6)[:, None]*dt-10.5*dt**2
        evidence = ((c.ray_q[rows, ray] > .50) & (c.frozen[rows, ray] < 4)
                    & (c.confidence[rows, ray] > .62))
        uncertain = flight.depth_gap[rows] | ((low > .8) & evidence)
        anchor = ((uncertain[:, :3].sum(1) >= 2)
                  | ((flight.slot[end] == N_IMAGE+N_RADAR) & (flight.z[end] > 2.5)
                     & uncertain[:, 0]))
        movement = _distance(np.diff(xy, axis=1))
        continuity = np.ones_like(close)
        continuity[:, 1:] = (movement <= 7.4) & (movement >= .30)
        continuation = (evidence & continuity) | flight.depth_gap[rows]
        connected = np.cumsum(~continuation, axis=1) <= 1
        check = close & (uncertain | (anchor[:, None] & evidence & connected))
        result[rows[check]] = True
    flight.uncertainty[result] = True
    flight.depth_gap[result] = True
