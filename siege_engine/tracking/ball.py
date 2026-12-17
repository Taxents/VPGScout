"""Camera and HUD ball observations on the 6 Hz world grid.

All choices stay local to a continuous phase. Neither the four subframes
around a full image nor multiple readers of one glyph are independent votes.
A projected image point and a radar footprint are distinct hypotheses until
the selected trajectory identifies a compatible ray.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rotation import rotate
from .timeline import AIR, CAMERA, RADAR, SCALE, ORIGIN
from .smoother import ball_boundaries as boundaries, commit, runs

N_IMAGE = 8
N_RADAR = 4
BALL_BIT = np.uint32(1 << 22)


def components(track):
    starts = np.flatnonzero(boundaries(track))
    live = track.live
    for a, b in zip(starts, np.r_[starts[1:], len(live)], strict=True):
        if live[a]:
            yield int(a), int(b)


def ground(pixels, poses):
    delta = pixels - np.array([480, 270], np.float32)
    scale = poses[..., 2]
    lens = poses[..., 4]
    ratio = poses[..., 5]
    off = delta * scale[..., None] * SCALE / (1 + lens * delta[..., 1])[..., None]
    off[..., 1] /= ratio
    return rotate(off, poses) + poses[..., :2]


def camera_origin(pose):
    sin = np.clip(pose[..., 5] * SCALE[0] / SCALE[1], .1, .95)
    cos = np.sqrt(1 - sin**2)
    depth = pose[..., 2] * SCALE[0] * cos / (pose[..., 4] * sin)
    origin = pose[..., :2].copy()
    if pose.shape[-1] == 6:
        origin[..., 1] += depth * cos
    else:
        arm = np.stack((np.zeros_like(depth), depth * cos), axis=-1)
        origin += rotate(arm, pose)
    return origin, depth * sin


def lift(xy, pose, footprint):
    """Height and transverse error in metres from a perspective ray."""
    origin, height = camera_origin(pose)
    ray = origin - xy
    delta = footprint-xy
    denominator = np.maximum(ray[..., 0]**2+ray[..., 1]**2, 1e-4)
    z = (delta[..., 0]*ray[..., 0]+delta[..., 1]*ray[..., 1])/denominator
    residual = delta-ray*z[..., None]
    error = np.sqrt(residual[..., 0]**2+residual[..., 1]**2)
    return z * height, error


def in_bounds(xy):
    # Test the float32 values before graph association. Otherwise one stray
    # peak beyond a touchline can invalidate an entire correctly linked shot.
    x, y = xy[..., 0], xy[..., 1]
    return (x >= -2.49) & (x <= 107.49) & (y >= -2.49) & (y <= 70.49)


@dataclass(slots=True)
class Candidates:
    xy: np.ndarray            # [tick, image or radar, xy] ground alternatives
    quality: np.ndarray       # raw local support, before association
    confidence: np.ndarray    # detector confidence for that specific peak
    native: np.ndarray        # four subframe scores for each full image peak
    frozen: np.ndarray        # repeated screen positions in this shot
    conflict: np.ndarray      # competing HUD class at the footprint
    ray_world: np.ndarray     # unbounded ground intersection, can be off-pitch in flight
    ray_q: np.ndarray         # usable image ray, independent of ground bounds
    height: np.ndarray        # [tick, radar, image] inferred height on that ray
    error: np.ndarray         # transverse error of same pair
    group: np.ndarray         # cuts, live changes and restart isolation


def _radar_candidates(radar):
    """Take up to four spatially distinct local maxima in deterministic order."""
    n = len(radar)
    xy = ((radar[:, :, :2] - ORIGIN) * SCALE).astype(np.float32)
    raw = radar[:, :, 4].astype(np.float32) / 255
    raw[~in_bounds(xy) | (raw < .12)] = 0
    rows = np.arange(n)
    out = np.zeros((n, N_RADAR, 2), np.float32)
    quality = np.zeros((n, N_RADAR), np.float32)
    overlap = np.zeros_like(quality)
    glyph = radar[:, :, 2:4].max(2).astype(np.float32) / 255
    for k in range(N_RADAR):
        j = raw.argmax(1)
        out[:, k] = xy[rows, j]
        quality[:, k] = raw[rows, j]
        delta = xy - out[:, k, None]
        d2 = delta[:, :, 0]**2 + delta[:, :, 1]**2
        overlap[:, k] = np.where(d2 < .83**2, glyph, 0).max(1)
        raw[d2 < 1.65**2] = 0
    return out, quality, overlap


def _repeats(x, y, q, group):
    n = len(group)
    frozen = np.zeros_like(q, dtype=np.int16)
    for lag in (1, 2, 4, 8):
        if lag >= n:
            continue
        same = ((np.abs(x[lag:, :, None] - x[:-lag, None]) < 1.6)
                & (np.abs(y[lag:, :, None] - y[:-lag, None]) < 1.6)
                & (q[:-lag, None] > .3) & (q[lag:, :, None] > .3)
                & (group[lag:] == group[:-lag])[:, None, None])
        frozen[lag:] += same.any(2)
        frozen[:-lag] += same.any(1)
    return frozen


def _stationary_score(frozen):
    return np.where(frozen >= 5, .2, np.where(frozen >= 3, .65, 1.))


def _isolate_setups(track, obs, c):
    """Update just the pairs whose repeat history now crosses a restart."""
    old = c.group
    c.group = np.cumsum(boundaries(track))
    x, y, q = obs.ball[2::5].transpose(2, 0, 1)
    edited = np.zeros(len(old), bool)
    for lag in (1, 2, 4, 8):
        was = old[lag:] == old[:-lag]
        now = c.group[lag:] == c.group[:-lag]
        a = np.flatnonzero(now != was)
        if not len(a):
            continue
        b = a+lag
        paired = ((np.abs(x[a, :, None]-x[b, None]) < 1.6)
                  & (np.abs(y[a, :, None]-y[b, None]) < 1.6)
                  & (q[a, :, None] > .3) & (q[b, None] > .3))
        change = np.where(now[a, None], 1, -1).astype(np.int16)
        c.frozen[a] += paired.any(2)*change
        c.frozen[b] += paired.any(1)*change
        edited[a] = edited[b] = True
    t = np.flatnonzero(edited)
    conf = (.64*q[t]+.36*c.native[t].mean(2))*_stationary_score(c.frozen[t])
    c.ray_q[t] = np.where(c.ray_q[t] > 0, conf, 0.)
    c.quality[t, :N_IMAGE] = np.where(c.quality[t, :N_IMAGE] > 0, conf, 0.)


def candidates(observations, track):
    n = len(track.flags)
    data = observations.ball.reshape(n, 5, N_IMAGE, 3)
    central = data[:, 2]
    present = observations.pts.reshape(n, 5) != np.iinfo(np.int64).min
    live = track.live & present[:, 2]
    x, y, q = central.transpose(2, 0, 1)
    usable = ((x > 12) & (x < 948) & (y > 43) & (y < 506) & (q >= .20)
              & ~((x >= 665) & (y < 149)) & ~((x < 185) & (y < 90))
              & ~((np.abs(x - 480) < 120) & (y > 418)))
    group = np.cumsum(boundaries(track))
    frozen = _repeats(x, y, q, group)
    native = np.empty((n, N_IMAGE, 4), np.float32)
    for i, lag in enumerate((-2, -1, 1, 2)):
        others = data[:, 2 + lag]
        dist = ((x[:, :, None] - others[:, None, :, 0])**2
                + (y[:, :, None] - others[:, None, :, 1])**2)
        values = (others[:, None, :, 2] * np.exp(-.5 * dist / (12 * lag)**2)).max(-1)
        native[:, :, i] = np.where(present[:, 2+lag, None], values, 0.)
    conf = .64 * q + .36 * native.mean(2)
    # An uncorroborated static point may be a fixed screen decoration.
    # A true restart can still obtain support from a matching HUD position.
    conf *= _stationary_score(frozen)
    pose = track.pose()
    ray_world = ground(central[:, :, :2], pose[:, None, :]).astype(np.float32)
    conf[~usable | ~np.isfinite(ray_world).all(2) | ~live[:, None]] = 0
    radar, strength, conflict = _radar_candidates(observations.radar)
    strength[~live] = 0
    for a, b in track.meta.get("misregistered_hud", []):
        if not 0 <= a < b <= n:
            raise ValueError("Invalid HUD quarantine bounds")
        strength[a:b] = 0.
    with np.errstate(divide="ignore", invalid="ignore"):
        height, error = lift(ray_world[:, None, :, :], pose[:, None, None, :],
                             radar[:, :, None, :])
    xy = np.concatenate((ray_world, radar), axis=1)
    quality = np.column_stack((conf, strength))
    quality[~in_bounds(xy)] = 0
    xy[~np.isfinite(xy)] = -1000.
    return Candidates(xy, quality, np.column_stack((q, strength)), native, frozen, conflict,
                      ray_world, conf, height.astype(np.float32), error.astype(np.float32), group)


def paths(xy, q, *, gate=.47, skip=4, max_step=6.9, time=None, protected=None):
    """Sparse dynamic program over the measured alternatives in one shot.

    Velocities use the actual presentation clock in nominal six-Hz units.
    A skipped edge must also be feasible at the longest intermediate exposure
    interval, or its interpolation could invalidate a much longer good path.
    """
    from math import hypot

    n = len(q)
    t, j = np.nonzero(q >= gate)
    if not len(t):
        return []
    tick = np.arange(n) if time is None else np.asarray(time)*6.
    if len(tick) != n or not np.isfinite(tick).all() or np.any(np.diff(tick) <= 0):
        raise ValueError("Invalid ball presentation clock")
    mandatory = None
    if protected is not None and np.any(protected):
        # A skipped edge cannot replace an observed flight with a straight
        # interpolation across its measured footprint. Competing peaks on
        # that row remain eligible for the ordinary ambiguity checks.
        mandatory = np.cumsum(np.r_[False, protected]).tolist()
    delta = np.diff(tick)
    span = min(n-1, skip)
    widest = np.zeros((n, span+1))
    for k in range(1, span+1):
        widest[k:, k] = np.maximum(widest[k:, k-1], delta[:n-k])
    # Usually there are one or two surviving states on a row. Compact
    # once, instead of allocating several small NumPy arrays for every tick.
    first = np.searchsorted(t, t-span).tolist()
    last = np.searchsorted(t, t).tolist()
    x, y = xy[t, j].T.tolist()
    quality = q[t, j].tolist()
    ticks, row, slot, widest = tick.tolist(), t.tolist(), j.tolist(), widest.tolist()
    count = len(row)
    value = [0.]*count
    parent = [-1]*count
    vx, vy = [0.]*count, [0.]*count
    for i, current in enumerate(row):
        best = 0.
        for prev in range(first[i], last[i]):
            then = row[prev]
            if mandatory is not None and mandatory[current] > mandatory[then+1]:
                continue
            dt = ticks[current]-ticks[then]
            dx, dy = (x[i]-x[prev])/dt, (y[i]-y[prev])/dt
            speed = hypot(dx, dy)
            width = current-then
            if (speed > max_step or speed*dt > max_step*width
                    or speed*widest[current][width] > 7.35):
                continue
            turn = hypot(dx-vx[prev], dy-vy[prev]) if parent[prev] >= 0 else 0.
            edge = (.16 - .085*(width-1) - .010*speed**2
                    - .075*max(0., min(turn, 5.)-.75))
            score = value[prev]+edge
            if score > best:
                best = score
                parent[i], vx[i], vy[i] = prev, dx, dy
        value[i] = best+quality[i]-.40
    occupied = [False]*n
    result = []
    for end in sorted(range(count), key=value.__getitem__, reverse=True):
        if occupied[row[end]] or parent[end] < 0:
            continue
        chain = []
        weight = 0.
        i = end
        while i >= 0:
            chain.append((row[i], slot[i]))
            weight += quality[i]-.40
            prev = parent[i]
            if prev < 0 or any(occupied[row[prev]:row[i]]):
                break
            i = prev
        if len(chain) >= 2:
            result.append((weight, chain[::-1]))
            start, stop = chain[-1][0], chain[0][0]+1
            occupied[start:stop] = [True]*(stop-start)
    # A branch truncated by an already-selected path cannot keep credit
    # for the shared prefix. Resolve neighbouring conflicts on its own merit.
    return [path for _, path in sorted(result, key=lambda x: -x[0])]


def recover(track, obs, *, fresh=False):
    """Use actual camera / HUD evidence to reconstruct only unfilled ball rows."""
    from .association import calibrated
    from .ball_flight import proposals
    from .ball_motion import contextualize, reject_pitch_marks, recover_covered
    c = candidates(obs, track)
    if fresh:
        from . import ball_chroma
        from .ball_restarts import apply
        crosses = ball_chroma.measure(track, obs)
        holds = apply(track, obs, c, extra=ball_chroma.throws(track, obs, c, crosses))
        if holds:
            _isolate_setups(track, obs, c)
    scores = np.column_stack((calibrated(obs, track, c), np.zeros(len(track.pts), np.float32)))
    reject_pitch_marks(c, scores, obs)
    flight = proposals(track, obs, c)
    if fresh:
        from . import ball_curve, ball_fast
        fast = ball_fast.seed(track, obs, c, flight)
        ball_fast.unresolved(track, obs, c, flight)
        fast |= ball_curve.apply(track, obs, c, flight)
    points = np.concatenate((c.xy, flight.xy[:, None]), axis=1)
    air = np.flatnonzero(flight.slot >= 0)
    # A validated ray and its footprint form one joint hypothesis. Do not
    # keep competing ground projections of the same elevated image peak.
    scores[air, flight.ray[air]] = 0.
    scores[air, flight.slot[air]] = np.maximum(scores[air, flight.slot[air]], flight.score[air])
    recover_covered(track, obs, c, flight, scores)
    unresolved = contextualize(track, c, flight, scores)
    # A rejected flight window cannot justify treating a high camera ray
    # as a ground measurement. Independent XY witnesses may still remain.
    scores[flight.depth_gap, :N_IMAGE] = 0.
    scores[flight.radar_veto, N_IMAGE:N_IMAGE+N_RADAR] = 0.
    # A missing camera peak at the top of a verified long kick can leave
    # several unrelated HUD alternatives. The fitted curve is a gate only.
    # No position or elevation is emitted in the absence of a measurement.
    gap = np.flatnonzero(flight.depth_gap & np.isfinite(flight.xy).all(1))
    if len(gap):
        delta = np.linalg.norm(c.xy[gap, N_IMAGE:]-flight.xy[gap, None], axis=2)
        ok = (delta <= 1.65) & (c.quality[gap, N_IMAGE:] >= .67) & (c.conflict[gap] < .45)
        scores[gap, N_IMAGE:N_IMAGE+N_RADAR] = np.where(ok, .62, 0.)
    unclear = np.column_stack((flight.uncertainty, np.zeros(len(track.pts), bool)))
    panel_doubt = np.zeros(len(track.pts), bool)
    if fresh:
        from . import ball_panel
        panel_doubt = ball_panel.contradictions(track, obs, c, flight, scores)
    protected = np.zeros(len(track.pts), bool)
    if fresh:
        from .ball_motion import reject_mark_excursions
        reject_mark_excursions(track, obs, c, flight, scores)
        ball_fast.constrain(c, flight, scores, fast)
        protected[air] = (scores[air, flight.slot[air]] >= .44) & ((flight.z[air] > 1.35) | fast[air])
        from . import ball_placements
        placements = ball_placements.constrain(track, obs, c, flight, scores)
        if getattr(obs, "landing_marks", None) is not None:
            from . import ball_landings
            ball_landings.recover(track, obs, c, flight)
    supported = track.supported[:, 22].copy()
    # Block interpolation through unresolved alternatives in either mode.
    track.disputes[unresolved & ~track.blocked & ~supported] |= BALL_BIT
    clock = track.time
    rejected = []
    for start, stop in components(track):
        for first, last in runs(~supported[start:stop]):
            a, b = int(first+start), int(last+start)
            left, right = a > start, b < stop
            lo, hi = a-int(left), b+int(right)
            if hi-lo < 2:
                continue
            xy, q = points[lo:hi].copy(), scores[lo:hi].copy()
            for anchor in ([0] if left else []) + ([hi-lo-1] if right else []):
                xy[anchor, 0] = track.xy[lo+anchor, 22]
                q[anchor] = 0.
                q[anchor, 0] = 1.
            for path in paths(xy, q, gate=.44 if fresh else .55, time=clock[lo:hi],
                              protected=protected[lo:hi]):
                stamps, ids = map(np.array, zip(*path))
                conf = q[stamps, ids]
                measured = (stamps+lo >= a) & (stamps+lo < b)
                if not measured.any():
                    continue
                count = int(measured.sum())
                start_tick, end_tick = int(stamps[0]), int(stamps[-1])
                n = end_tick-start_tick+1
                anchors = int(start_tick == 0 and left) + int(end_tick == hi-lo-1 and right)
                strong = (conf[measured] > .77).sum()
                if not fresh and (count < max(2, 5-2*anchors) or strong < (1 if anchors else 3)
                                  or (not anchors and count/n < .65)):
                    continue
                z = xy[stamps, ids]
                if not fresh and not anchors and np.max(np.ptp(z, axis=0)) < 1.1:
                    continue
                lo_out, hi_out = max(a, start_tick+lo), min(b, end_tick+lo+1)
                if lo_out >= hi_out:
                    continue
                at = clock[lo_out:hi_out]
                series = np.column_stack([np.interp(at, clock[stamps+lo], z[:, j]) for j in (0, 1)])
                unc = 1.1+(1-np.interp(at, clock[stamps+lo], conf))*3
                if commit(track, 22, lo_out, hi_out, series, unc, start_tick+lo, end_tick+lo, 2):
                    t = stamps[measured]+lo
                    m = ids[measured]
                    flight_rows = t[(m == flight.slot[t]) & ~np.isfinite(track.z[t])]
                    track.z[flight_rows] = flight.z[flight_rows]
                    track.flags[flight_rows] |= AIR
                    if fresh:
                        alternate = (flight.slot[t] >= 0) & (m != flight.slot[t])
                        doubtful = unclear[t, m] | alternate | unresolved[t] | panel_doubt[t]
                        track.disputes[t[doubtful]] |= BALL_BIT
                        confident = (conf[measured] >= .72) & ~doubtful & (m < N_IMAGE+N_RADAR)
                        i = t[confident]
                        track.source[i, 22] = np.where(m[confident] >= N_IMAGE, RADAR, CAMERA)
                elif fresh and count >= 4 and not anchors:
                    rejected.append((stamps[measured]+lo, ids[measured]))
    # A missing central ray between measured high points cannot establish
    # a landing. Horizontal interpolation alone must not enable possession.
    uncertain = ((flight.uncertainty.all(1) | protected)
                 & ~supported & ~track.blocked & ~np.isfinite(track.z))
    flight_only = uncertain & ~track.ball_disputed
    track.disputes[uncertain] |= BALL_BIT
    if fresh:
        ball_panel.recover(track, obs, c, flight)
        ball_chroma.launches(track, obs, c, crosses, holds)
        track.disputes[panel_doubt & ~supported & ~track.direct[:, 22]] |= BALL_BIT
        if rejected:
            from . import ball_segments
            ball_segments.recover(track, obs, c, flight, scores, rejected, flight_only & ~panel_doubt)
        from . import ball_depth
        ball_depth.recover(track, obs, c, flight)
        ball_placements.recover(track, placements)
        from . import corner_sites
        corners = []
        if crosses is not None:
            from . import ball_corners
            corners = list(ball_corners.find(track, obs, c, crosses, flight))
            ball_placements.recover(track, corners, method=14)
        corner_sites.record(track, holds, corners)
        from . import ball_clearance
        ball_clearance.apply(track, obs, c, supported)
    added = ~supported & track.supported[:, 22] & ((track.disputes & BALL_BIT) != 0)
    track.sigma[added, 22] = np.maximum(25, track.sigma[added, 22])
    return track
