"""High-rate evidence for an observed keeper catch of an untyped delivery.

A camera bearing can approach the keeper and disappear into the keeper's
silhouette. Require a second trajectory of measured rays at the keeper's
torso, a moving ball marker and a separate, undisputed control. Do not assign
a launch type, a save, an originator or a result to the preceding play.
"""
from __future__ import annotations

import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.timeline import CAMERA
from . import goal_motion, keeper_clock

REVISION = "keeper-hold-1"


def _norm(p):
    return np.sqrt(np.sum(np.square(p), axis=-1))


def _clock(v, k, j, bodies):
    """Match moving feet elsewhere against the current and adjacent HUD grids."""
    lens = v.optical
    frames = 5*k+2
    if not goal_motion._registered(v.obs, lens, frames):
        return
    anchors = keeper_clock.landmarks(v.track, v.obs, v.identity.index, k)
    if len(anchors) < 2:
        return
    feet = v.obs.bodies[k]
    use = ((feet[:, :, 3] >= .62) & (feet[:, :, 2] >= 16.)
           & (_norm(bodies-v.xy[k, j, None]) > 1.25))
    scores = []
    for offset in (-1, 0, 1):
        times = k+offset
        rows = v.obs.radar[times]
        p = goal_motion._radar_xy(lens, rows, times)
        valid = use[:, :, None] & (rows[:, None, :, 2:4].max(3) >= 173)
        d = np.where(valid, _norm(bodies[:, :, None]-p[:, None]), np.inf)
        same = np.take_along_axis(d.argmin(1), d.argmin(2), axis=1)
        matched = (same == np.arange(bodies.shape[1])) & (d.min(2) <= .75)
        scores.append(matched.sum(1))
    # The instant of the catch must also win independently of the approach.
    left, actual, right = np.array(scores)[:, -3:]
    if actual.min() < 5 or actual.sum() < max(left.sum(), right.sum())+7:
        return
    return dict(other_feet=[int(s.sum()) for s in scores], exact_ticks=sorted(anchors))


def _rays(v, k, j, marker):
    """Triangulate each ray independently against both measured trajectories."""
    lens = v.optical
    frames = 5*k+2
    # Stay inside the measured bracket. Interpolated positions are used to
    # veto incompatible rays. They never supply additional observations.
    f = np.arange(frames[0], frames[-1]+1)
    def interpolate(points):
        return np.stack([np.interp(lens.times[f], lens.times[frames], a) for a in points.T], axis=1)
    floor = lens.floor[f]
    slope = (lens.origin[f, None]-floor)/lens.height[f, None, None]
    def height(points):
        diff = interpolate(points)[:, None]-floor
        z = (diff*slope).sum(2)/np.maximum(.05, np.square(slope).sum(2))
        return z, _norm(diff-slope*z[:, :, None])
    z, error = height(marker)
    body_z, body_error = height(v.xy[k, j])
    ok = ((lens.quality[f] >= .70) & (z >= .80) & (z <= 1.60)
          & (body_z >= .80) & (body_z <= 1.60) & (abs(z-body_z) < .25)
          & (error < .65) & (body_error < .8))
    if (ok.sum(1) > 1).any():
        return
    row, peak = np.nonzero(ok)
    if len(row) < 7 or 0 not in row or 5 not in row or np.max(np.diff(row)) > 2:
        return
    ts = lens.times[f[row]]
    p = floor[row, peak]
    speeds = _norm(np.diff(p, axis=0))/np.diff(ts)
    held = z[row, peak]
    if (ts[-1]-ts[0] < .20 or np.max(speeds) > 9. or np.ptp(held) > .52
            or _norm(p[-1]-p[0]) < .3):
        return
    return dict(rays=[(int(f[i]), int(r), round(float(z[i, r]), 3)) for i, r in zip(row, peak, strict=True)],
                max_speed=round(float(speeds.max()), 2))


def _join(lens, first, last):
    """The measured deceleration must continue between the two paths."""
    a, r = first
    b, s = last
    f = np.arange(a+1, b)
    u = (lens.times[f]-lens.times[a])/(lens.times[b]-lens.times[a])
    expected = lens.floor[a, r]+u[:, None]*(lens.floor[b, s]-lens.floor[a, r])
    ok = (lens.quality[f] >= .62) & (_norm(lens.floor[f]-expected[:, None]) < .85)
    if np.any(ok.sum(1) > 1) or np.count_nonzero(ok) < 3:
        return
    return [(int(f[i]), int(j)) for i, j in zip(*np.nonzero(ok), strict=True)]


def _movement(v, hit, t, j):
    lens, obs = v.optical, v.obs
    m = hit.motion
    k = np.arange(t-3, t+3)
    held = k[-3:]
    frames = k*5+2
    if (not m.registered or m.line_clear or m.kind not in ("lost", "arrested")
            or m.end_exposure != frames[2] or len(m.references) < 6
            or m.held_error > .35 or _norm(m.incoming) < 18.
            or v.track.blocked[k].any() or v.track.boundaries[k].any()
            or np.any(~obs.live[k] | obs.cut[k]) or not lens.radar_ok[k].all()
            or np.any(v.track.pts[k] != obs.pts[frames])
            or not np.isfinite(lens.times[frames]).all() or lens.group[frames[0]] != lens.group[frames[-1]]
            or np.any(lens.pose[frames, 3] > 1.) or not np.all(v.physical[k, :22])
            or not np.all(v.direct[k, j]) or np.any(v.track.source[k, j] != CAMERA)
            or np.max(v.track.sigma[k, j]) > 10 or not v.identity.follows(k[0], k[-1], j)
            or np.any(v.identity.index[k, j] != v.identity.index[t, j])
            or np.any(v.track.disputes[k] & (1 << j))
            or not np.all(v.identity.direction[k] == v.identity.direction[t])):
        return
    feet = obs.bodies[k]
    p = ground(feet[:, :, :2], lens.pose[frames, None])
    valid = (feet[:, :, 3] >= .55) & (feet[:, :, 2] >= 15.)
    gap = np.where(valid, _norm(p-v.xy[k, j, None]), np.inf)
    body = gap.argmin(1)
    if (np.max(gap.min(1)) > .10 or np.min(np.partition(gap, 1)[:, 1]) < 1.5
            or np.min(feet[np.arange(len(k)), body, 3]) < .7):
        return
    raw = obs.radar[k]
    xy = goal_motion._radar_xy(lens, raw, k)
    cost = _norm(xy-v.xy[k, j, None])
    likely = (raw[:, :, 4] >= 225) & (raw[:, :, 2:4].max(2) < 80)
    nearby = likely & (cost < 2.)
    if np.any(nearby[-4:].sum(1) != 1):
        return
    ids = np.argmax(nearby[-4:], axis=1)
    path = xy[-4:][np.arange(4), ids]
    ball = path[1:]
    exposures, peaks = np.asarray(m.references).T
    if (exposures[0] < frames[0] or np.any(np.diff(exposures) > 2)
            or np.any(np.diff(exposures) < 1) or lens.quality[exposures, peaks].min() < .5):
        return
    depth = goal_motion._depth(lens, obs, exposures, peaks)
    start = [d for d in depth if d.exposure == frames[1] and d in m.depth]
    if len(start) != 1 or start[0].error > .7:
        return
    # The fast incoming ray reaches the first isolated marker. Both slow
    # together on the subsequent exposures, beside the moving keeper.
    f, r = m.references[-1]
    floor = lens.floor[f, r]
    slope = (lens.origin[f]-floor)/lens.height[f]
    delta = path[0]-floor
    z = float(delta@slope/max(.05, slope@slope))
    if (f != frames[2] or lens.quality[f, r] < .75 or not .65 < z < 2.4
            or _norm(delta-slope*z) > .75 or not 3. < _norm(path[0]-start[0].xy) < 7.
            or _norm(np.asarray(start[0].xy)-v.xy[k[1], j]) < 4.
            or np.max(_norm(np.diff(path, axis=0))) > 1.7
            or np.max(_norm(ball-v.xy[held, j])) > .85
            or _norm(ball[-1]-ball[0]) < .6 or _norm(v.xy[held[-1], j]-v.xy[held[0], j]) < .65):
        return
    challenge = _norm(v.xy[k[-4:], :22]-path[:, None])
    challenge[:, j] = np.inf
    if np.min(challenge) < 1.55:
        return
    # Only the single measured ground confirmation can become an actor
    # timestamp. Disputed or missing ball positions never enter the proof.
    contacts = held[(v.owner[held] == j) & v.direct[held, 22] & ~v.no_ground[held]
                    & ~v.track.ball_disputed[held]]
    if not len(contacts) or np.any(_norm(v.xy[contacts, 22]-ball[contacts-t]) > .12):
        return
    if not (clock := _clock(v, k, j, p)) or not (hold := _rays(v, held, j, ball)):
        return
    join = _join(lens, m.references[-1], hold["rays"][0][:2])
    if not join:
        return
    return int(contacts[0]), dict(method=REVISION, first=int(k[0]), last=int(k[-1]),
            incoming=m.references, arrest=join, approach_height=round(z, 3), depth=int(start[0].radar_slot),
            ball_markers=list(map(int, ids)), bodies=list(map(int, body)), **hold, **clock)


def _candidate(v, hit):
    t = hit.last+1
    if t < 4 or t+3 >= v.n:
        return
    side = 1-hit.side
    j = v.keeper(t, side)
    if j is None or v.sign(t, side) != -hit.motion.sign:
        return
    c = v.identity.at(t, j)
    if c is None:
        return
    roster = v.identity.roster
    keepers = [u for u, row in roster.items() if row["side"] == side and row["role"] == "GK"]
    if (keepers != [c.uid] or roster[c.uid].get("withheld") or c.count < 2
            or not t-3 <= c.tick <= t+2):
        return
    for p in range(t-3, t+3):
        actor = v.identity.at(p, j)
        if (actor is None or actor.uid != c.uid or actor.slot != j or actor.confidence < .61
                or any((other := v.identity.credits.get((p, k))) and other.uid == c.uid
                       for k in range(22) if k != j)):
            return
    for e in v.events:
        if e.start <= t+3 and e.end >= t-3 and e.kind in (
                "claim", "catch", "sweep", "save", "shot", "goal", "block", "clearance"):
            return
    if any(other is not hit and other.first <= t+2 and other.last >= t-2 for other in v.threats):
        return
    if any(r.start <= t+2 and r.end >= t-2 for r in (*v.arrivals, *v.team_attempts)):
        return
    if v.owner[t-3] >= 0 and v.owner[t-3]//11 == side:
        return
    if v.intervening(t-2, t+2, j):
        return
    for chain in (v.owner, v.contact):
        local = chain[t-2:t+3]
        if np.any((local >= 0) & (local != j)):
            return
    scope = slice(5*(t-2), 5*(t+3))
    for slots in (v.trace.owner, v.trace.measured):
        if slots is not None and np.any((slots[scope] >= 0) & (slots[scope] != j)):
            return
    if v.trace.contested is not None and v.trace.contested[scope].any():
        return
    if proof := _movement(v, hit, t, j):
        at, data = proof
        return at, j, data


def annotate(v):
    """Report one observed catch only. No credit for the prior release."""
    if (v.obs is None or v.optical is None or v.optical.legacy or v.trace is None
            or v.orientation not in (0, 1) or len(v.identity.roster) != 22
            or v.obs.meta.get("clock") != "presentation"
            or any(sum(p["side"] == side for p in v.identity.roster.values()) != 11 for side in (0, 1))
            or any(v.obs.meta.get(key) != v.track.meta.get(key)
                   for key in ("match_id", "vod", "start_us", "origin_pts", "timebase"))):
        return 0
    count = 0
    for hit in v.threats:
        if found := _candidate(v, hit):
            at, j, proof = found
            v.make("catch", at, at, j, "observed", "keeper_holds_delivery", hold=proof)
            count += 1
    return count
