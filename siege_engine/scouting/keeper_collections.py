"""Observed defensive collections after an independently verified goalkeeper control.

Bound the evidence to the uninterrupted incoming movement and retained contact.
Earlier spells can rule out a collection but cannot supply a touch, a recovery,
an opponent or an identity across a gap. These events leave every release,
shot, save, possession label and existing assignment untouched.
"""
from __future__ import annotations

import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.timeline import AIR, CAMERA, CAMERA_OK, ESTIMATE, RADAR
from . import goal_motion
from .keeper_clock import landmarks


REVISION = "keeper-collection-1"

def _norm(x):
    return np.sqrt(np.sum(np.square(x), axis=-1))


def _clash(v, first, last, j):
    """Exclude any other contact, same-team return or possible shot."""
    for e in v.events:
        if e.start > last+1 or e.end < first-1:
            continue
        if e.kind in ("claim", "sweep", "save", "shot", "goal", "block", "clearance"):
            return True
        if e.kind in ("pass", "control") and e.slot != j:
            return True
    for hit in v.threats:
        if hit.first <= last and hit.last >= first:
            return True
    for hit in (*v.arrivals, *v.team_attempts):
        if hit.start <= last and hit.end >= first:
            return True
    # A backpass is a contra-indication even if the transfer was unresolved.
    if any(s.slot//11 == j//11 and first-14 <= s.last < first for s in v.spells):
        return True
    if v.intervening(first, last, j):
        return True
    for chain in (v.owner, v.contact):
        window = chain[first:last+1]
        if np.any((window >= 0) & (window != j)):
            return True
    scope = slice(first*5, (last+1)*5)
    for chain in (v.trace.owner, v.trace.measured):
        if chain is not None:
            window = chain[scope]
            if np.any((window >= 0) & (window != j)):
                return True
    if v.trace.contested is not None and v.trace.contested[scope].any():
        return True
    return False


def _off_target(xy):
    """A stable bearing outside the posts even with either endpoint withheld."""
    for p in (xy, xy[1:], xy[:-1]):
        if np.ptp(p[:, 0]) < 3.:
            return False
        slope, intercept = np.linalg.lstsq(np.c_[p[:, 0], np.ones(len(p))], p[:, 1], rcond=None)[0]
        if not np.isfinite(slope+intercept) or abs(intercept-34.) < 4.2:
            return False
    return True


def _fit(time, points):
    t = time-time[-1]
    matrix = np.c_[np.ones(len(t)), t, .5*t*t]
    path = np.linalg.lstsq(matrix, points, rcond=None)[0]
    return path, float(_norm(matrix@path-points).max())


def _depth(v, ticks):
    optical = v.optical
    frames = ticks*5+2
    i, r = np.nonzero(optical.quality[frames] >= .55)
    raw = goal_motion._depth(optical, v.obs, frames[i], r)
    return {p.exposure//5: p for p in raw if p.error < .85 and
            _norm(np.asarray(p.xy)-v.xy[p.exposure//5, 22]) < .85}


def _glyphs(v, ticks):
    rows = v.obs.radar[ticks]
    xy = goal_motion._radar_xy(v.optical, rows, ticks)
    distance = _norm(xy-v.xy[ticks, 22, None])
    return rows, xy, np.where(distance <= .05, rows[:, :, 4], 0).max(1)


def _heights(v, ticks):
    """One compatible camera ray and HUD depth on each airborne exposure.

    Use the original ray and marker independently of the fitted height.
    A competing three-dimensional solution anywhere else vetoes this ray.
    """
    optical = v.optical
    frames = ticks*5+2
    rows, xy, scores = _glyphs(v, ticks)
    if np.min(scores) < 184:
        return
    results = []
    for i, t in enumerate(frames):
        markers = np.flatnonzero(rows[i, :, 4] >= 184)
        peaks = np.flatnonzero(optical.quality[t] >= .55)
        floor = optical.floor[t, peaks]
        slope = (optical.origin[t]-floor)/optical.height[t]
        delta = xy[i, markers, None]-floor
        z = (delta*slope).sum(2)/np.maximum(.05, np.square(slope).sum(1))
        cost = _norm(delta-slope*np.maximum(z, 0.)[:, :, None])
        r, k = np.nonzero((cost < 1.) & (z > -.45) & (z < 8.))
        if (len(r) != 1 or cost[r[0], k[0]] > .8 or
                _norm(xy[i, markers[r[0]]]-v.xy[ticks[i], 22]) > .05):
            return
        results.append((int(markers[r[0]]), int(peaks[k[0]]), round(float(z[r[0], k[0]]), 3)))
    return results


def _cross(v, ticks, j, ball):
    """A wing delivery, a continuous lofted arc and a retained catch."""
    u, held = ticks[:-3], ticks[-3:]
    path = ball[:-3]
    if (len(u) < 7 or not v.direct[ticks, 22].all()
            or np.any(v.track.source[ticks, 22] != RADAR)
            or np.any((v.track.flags[u] & AIR) == 0)
            or np.any(abs(ball[-3:, 1]-34.) >= 20.16)
            or not np.all((ball[-3:, 0] > 0) & (ball[-3:, 0] < 16.5))
            or path[0, 0] > 16.5 or abs(path[0, 1]-34.) <= 17.
            or abs(path[-1, 1]-34.) >= 9.16
            or abs(path[-1, 1]-path[0, 1]) < 14.
            or abs(path[-1, 1]-path[0, 1]) < 1.8*abs(path[-1, 0]-path[0, 0])
            or not _off_target(path)):
        return
    lateral = np.diff(path[:, 1])*np.sign(path[0, 1]-34.)
    if np.any(lateral >= -.5) or np.any(_norm(np.diff(path, axis=0)) > 5.):
        return
    heights = _heights(v, u)
    if heights is None:
        return
    z = np.asarray([r[2] for r in heights])
    peak = int(z.argmax())
    if (not 1 <= peak < len(z)-2 or z.min() < 1.75 or z[peak] < 3.2
            or z[peak]-z[-1] <= .9 or z[peak]-z[0] < .6
            or z[-1] > 3.1 or not np.allclose(v.track.z[u], z, atol=.15)):
        return
    # During descent, even an unassigned competing header is a veto.
    gap = _norm(v.xy[u, :22]-v.xy[u, 22, None])
    gap[:, j] = np.inf
    if np.any(gap.min(1) < np.where(z <= 3., 2.1, 1.)):
        return
    depth = _depth(v, u)
    if len(depth) < max(5, .65*len(u)) or u[-1] not in depth:
        return
    flight, error = _fit(v.seconds[u], np.c_[path, z])
    if not (error <= .75 and -16. <= flight[2, 2] <= -5. and flight[1, 2] < -2.):
        return
    # The catch itself can hide the ball in the keeper's HUD dot. Require
    # continued co-location, strong raw markers and no second playable body.
    if (np.min(_glyphs(v, held)[2]) < 218 or
            np.max(_norm(ball[-3:]-ball[-3])) > 1.2 or
            np.max(_norm(v.xy[held, j]-v.xy[held, 22])) > 1.25 or
            np.any(v.track.z[held] > 2.2)):
        return
    return dict(raw_arc=heights, independent_depth=sorted(depth), peak_m=round(float(z[peak]), 2),
                gravity=round(float(flight[2, 2]), 2), max_error_m=round(error, 3))


def _chased(v, ticks, j, side, sign):
    """A directly measured opponent running into the space behind the line."""
    rivals = np.arange(11*(1-side), 11*(2-side))
    x = v.xy[ticks[:, None], rivals, 0]
    if sign < 0:
        x = 105.-x
    to = v.xy[ticks, j, None]
    d = _norm(v.xy[ticks[:, None], rivals]-to)
    valid = v.direct[ticks[:, None], rivals].all(0)
    valid &= ((x[0]-x[-1] > 9.) & (d[-1] < 13.) & (d[0]-d[-1] > 12.)
              & (np.max(np.diff(x, axis=0), axis=0) < .55))
    return any(v.identity.follows(ticks[0], ticks[-1], int(r)) for r in rivals[valid])


def _sweep(v, ticks, j, ball, sign):
    """A forward run to an oncoming rolling ball under an opposing chase."""
    u = ticks[:-3]
    t = ticks[-3]
    body = v.xy[ticks, j] if sign > 0 else np.array([105., 68.])-v.xy[ticks, j]
    path = ball[:-3]
    if (len(u) < 9 or not np.all(v.direct[u[:-1], j])
            or not 16.5 <= ball[-3, 0] < 32. or not 0. < body[0, 0] <= 13.
            or body[-3, 0]-body[0, 0] < 4. or path[0, 0]-path[-1, 0] < 16.
            or abs(ball[-3, 1]-34.) > 16.
            or np.min(body[[-5, -3], 0]-v.track.sigma[ticks[[-5, -3]], j]/10.) <= 16.5
            or np.min(np.diff(body[:-4, 0])) < -.5
            or np.any(np.diff(path[:, 0]) > -.45)
            or np.any(v.track.flags[ticks] & AIR) or np.any(v.track.z[ticks] > .55)
            or not _chased(v, ticks[:-2], j, j//11, sign)):
        return
    direct = v.direct[u, 22]
    if not (direct[0] and direct[-1]) or np.count_nonzero(~direct) > 1:
        return
    depths = _depth(v, u)
    if len(depths) < 3 or max(depths)-min(depths) < 6 or any(p.z > .55 for p in depths.values()):
        return
    rows, xy, _ = _glyphs(v, u)
    # Fit only the strong direct centres. Hold any missing or weak centres
    # out entirely, then require a measured ball marker to agree with the
    # independent trajectory there. Neither can supply a contact.
    frames = 5*u+2
    close = _norm(v.optical.floor[frames]-v.xy[u, 22, None]) < .75
    quality = np.where(close, v.optical.quality[frames], 0.).max(1)
    strong = direct & (quality >= .7)
    if (not strong[0] or np.sum(strong) < len(u)-2 or not (strong[-1] or strong[-2])
            or not _off_target(path[strong])):
        return
    flight, error = _fit(v.seconds[u[strong]], path[strong])
    if (error > .65 or not -16. < flight[1, 0] < -4. or not 1. < flight[2, 0] < 14.
            or _norm(v.xy[t, j]-v.xy[t, 22]) > 1.35):
        return
    delta = v.seconds[u]-v.seconds[u[strong][-1]]
    predicted = np.c_[np.ones(len(u)), delta, .5*delta*delta]@flight
    if sign < 0:
        predicted = np.array([105., 68.])-predicted
    held = []
    for i in np.flatnonzero(~strong):
        d = _norm(xy[i]-predicted[i])
        q = rows[i, :, 4]
        matches = np.flatnonzero((q >= 210) & (d < .9))
        if (len(matches) != 1 or np.any((q >= 184) & (d >= .9) & (d < 7.5))
                or _norm(xy[i, matches[0]]-v.xy[u[i], 22]) > .8):
            return
        held.append((int(u[i]), int(matches[0]), round(float(d[matches[0]]), 3)))
    # The attacker and his marker must still be chasing, not in contention.
    gaps = _norm(v.xy[ticks, :22]-v.xy[ticks, 22, None])
    gaps[:, j] = np.inf
    if np.min(gaps) < 2.5 or np.min(gaps[-3:]) < 4.:
        return
    return dict(advance_m=round(float(body[-3, 0]-body[0, 0]), 2),
                independent_depth=sorted(depths), held_out_markers=held,
                max_error_m=round(error, 3))

def _retained(v, held, j, uid):
    """Two direct contacts and every intervening camera foot on one fragment."""
    if (not v.direct[held, j].all() or np.any(v.track.source[held, j] != CAMERA)
            or np.any(v.track.sigma[held, j] > 10)
            or not v.direct[held[0], 22] or v.owner[held[0]] != j
            or np.any(v.track.sigma[held[v.direct[held, 22]], 22] > 15)):
        return
    keep = held[(v.owner[held] == j) & v.direct[held, 22] & ~v.no_ground[held]]
    if len(keep) < 2 or keep[0] != held[0] or np.any(v.contact[keep] != j):
        return
    if np.max(_norm(v.xy[keep, 22]-v.xy[keep, j])) > 1.35:
        return
    for t in held:
        c = v.identity.at(t, j)
        if c is None or c.uid != uid or c.confidence < .61:
            return
    pose = v.track.pose(held)
    bodies = v.obs.bodies[held]
    cost = _norm(ground(bodies[:, :, :2], pose[:, None])-v.xy[held, j, None])
    plausible = (bodies[:, :, 3] >= .5) & (bodies[:, :, 2] >= 15.)
    if np.any(np.sum((cost < 1.) & plausible, axis=1) != 1):
        return
    nearest = np.where(plausible, cost, np.inf).argmin(1)
    if np.max(cost[np.arange(len(held)), nearest]) > .12:
        return
    other = _norm(v.xy[held, :22]-v.xy[held, 22, None])
    other[:, j] = np.inf
    if np.min(other) < 2.2:
        return
    # Ground controls must have their own measured ball. The free instant
    # between two such controls can instead have two adjacent original rays.
    for t in held:
        if v.track.source[t, 22] == RADAR:
            continue
        direct = v.direct[t, 22]
        if not direct and (t != held[1] or v.track.source[t, 22] != ESTIMATE):
            return
        i = 5*t+2
        f = np.arange(i-2, i+3)
        goal = v.optical
        close = (_norm(goal.floor[f]-v.xy[t, j]) <= 1.55)
        q = np.where(close, goal.quality[f], 0.).max(1)
        if not (q[:-1]*q[1:] >= .55).any() or (direct and q[2] < .65):
            return
    return dict(contacts=list(map(int, keep)), camera_bodies=list(map(int, nearest)))


def _proof(v, s, uid, kind):
    t, j = s.first, s.slot
    sign = v.sign(t, j//11)
    first, last = t-11, t+2
    if (not sign or first < 0 or last >= v.n or s.last < t+1 or s.strength < 2
            or v.keeper(t, j//11) != j or not v.direct[t, 22] or not v.direct[t, j]):
        return
    tr, obs, optical = v.track, v.obs, v.optical
    if kind == "claim":
        first = t
        while first > t-12 and first > 0 and tr.flags[first-1] & AIR and v.direct[first-1, 22]:
            if v.blocked[first-1] or tr.boundaries[first]:
                break
            first -= 1
        if t-first < 7:
            return
    ticks = np.arange(first, last+1)
    held = ticks[-3:]
    frames = ticks*5+2
    if (not v.continuous(first, last) or tr.boundaries[ticks].any()
            or v.blocked[ticks].any() or np.any(tr.disputes[ticks] & (1 << 22))
            or np.any(~obs.live[ticks] | obs.cut[ticks]) or np.any(~optical.radar_ok[ticks])
            or np.any((tr.flags[ticks] & CAMERA_OK) == 0)
            or np.any(optical.pose[frames, 3] > 1.1)
            or optical.group[frames[0]] != optical.group[frames[-1]]
            or np.any(tr.pts[ticks] != obs.pts[frames]) or not np.isfinite(optical.times[frames]).all()
            or np.any(v.identity.direction[ticks] != v.identity.direction[t])
            or not v.identity.follows(first, last, j)
            or np.any(v.identity.index[ticks, j] != v.identity.index[t, j])
            or not np.all(v.physical[ticks]) or not np.isfinite(v.xy[ticks]).all()
            or np.any((tr.disputes[ticks] & (1 << j)) != 0)
            or np.any(v.owner[first:t] >= 0)
            or _clash(v, first, last, j)):
        return
    actor = v.identity.at(t, j)
    if (actor is None or actor.slot != j or actor.uid != uid or actor.count < 2
            or not first <= actor.tick <= last or not v.direct[actor.tick, j]
            or _norm(v.xy[t-1, 22]-v.xy[t, j]) > 2.5):
        return
    # A track index can span a disagreement in the assignment table.
    # Require the local account witness and one-to-one physical ownership.
    for k in ticks:
        for slot in range(22):
            c = v.identity.credits.get((k, slot))
            if c is not None and (slot == j) != (c.uid == uid):
                return
    if not (control := _retained(v, held, j, uid)):
        return
    ball = v.xy[ticks, 22]
    if sign < 0:
        ball = np.array([105., 68.])-ball
    if kind == "claim":
        approach = _cross(v, ticks, j, ball)
    else:
        approach = _sweep(v, ticks, j, ball, sign)
    if not approach or not goal_motion._registered(obs, optical, frames):
        return
    markers = landmarks(tr, obs, v.identity.index, held)
    if not all(k in markers for k in held):
        return
    return dict(method=REVISION, first=int(first), last=int(last), hud_clock=[markers[k] for k in held],
                **control, **approach)


def annotate(v):
    """Append only measured collections, after every normal action is frozen."""
    obs = v.obs
    if (obs is None or v.trace is None or v.optical is None or v.optical.legacy
            or v.orientation not in (0, 1) or obs.meta.get("clock") != "presentation"
            or any(obs.meta.get(key) != v.track.meta.get(key)
                   for key in ("match_id", "vod", "start_us", "origin_pts", "timebase"))):
        return 0
    roster = v.identity.roster
    if any(sum(p["side"] == side for p in roster.values()) != 11 for side in (0, 1)) or len(roster) != 22:
        return 0
    keepers = {u for u, p in roster.items() if p["role"] == "GK"}
    if len(keepers) != 2 or {roster[u]["side"] for u in keepers} != {0, 1}:
        return 0
    controls = {(e.start, e.end, e.slot): e.credits.get("actor")
                for e in v.events if e.kind == "control"}
    count = 0
    for s in v.spells:
        t, j = s.first, s.slot
        actor = controls.get((t, s.last, j))
        if (actor is None or actor.uid not in keepers or actor != v.identity.at(t, j)
                or roster[actor.uid]["side"] != j//11 or roster[actor.uid].get("withheld")):
            continue
        kind = "claim" if t and v.track.flags[t-1] & AIR else "sweep"
        if proof := _proof(v, s, actor.uid, kind):
            reason = "descending_cross_held" if kind == "claim" else "free_ball_swept"
            v.make(kind, t, proof["contacts"][-1], j, "success", reason, collection=proof)
            count += 1
    return count
