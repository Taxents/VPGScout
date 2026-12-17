"""Identify observable setup intervals without manufacturing a possession.

A stationary icon alone cannot mark a restart. Require a stable footprint,
independent bodies or pitch geometry and a corroborated departure. A throw
additionally requires a held image point at the same touchline body followed
by inward travel at both grid and native cadence. Every inserted location
remains an estimate. Regular HUD readings can still support a measured
placement. A cut, phase change or existing observation wins.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ball import N_IMAGE, ground, in_bounds
from .smoother import commit
from .timeline import ORIGIN, SCALE, RESTART, STOP


@dataclass(slots=True)
class Setup:
    first: int
    last: int                   # inclusive
    xy: np.ndarray
    kind: str
    departure: int
    sigma: float = 1.5


def _distance(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def _exit(c, last, centre):
    """Two strong, outward-moving observations after the stationary group."""
    for u in range(last+1, min(last+7, len(c.group)-1)):
        if c.group[u+1] != c.group[last]:
            break
        a, b = c.xy[u:u+2] - centre
        step = b[None]-a[:, None]
        dot = np.sum(a[:, None]*step, axis=-1)
        speed = _distance(step)
        valid = ((c.quality[u, :, None] > .63) & (c.quality[u+1, None] > .65)
                 & (_distance(a)[:, None] > .75) & (_distance(a)[:, None] < 5.2)
                 & (_distance(b)[None] > 1.8) & (_distance(b)[None] < 10.)
                 & (speed > .8) & (speed < 5.9) & (dot > .4))
        if valid.any():
            return u+1


def _extend(c, a, b, centre):
    """A competing reading can change the rank of the stationary icon."""
    rows = np.arange(max(0, b-105), min(a+106, len(c.group)))
    delta = _distance(c.xy[rows, N_IMAGE:]-centre)
    peak = c.quality[rows, N_IMAGE:]
    support = ((delta < 1.25) & (peak >= .74) & (c.conflict[rows] < .42)
               & (c.group[rows, None] == c.group[a]))
    active = np.flatnonzero(support.any(1))
    for group in np.split(active, np.flatnonzero(np.diff(active) > 3)+1):
        if len(group) and rows[group[0]] <= a and rows[group[-1]] >= b:
            k = np.where(support, peak-.21*delta, -1)[group].argmax(1)
            part = rows[group]
            return part, c.xy[part, k+N_IMAGE]
    return None


def stationary(track, c):
    """Repeated stable HUD maxima need field context and an observed exit."""
    xy = c.xy[:, N_IMAGE]
    good = ((c.quality[:, N_IMAGE] >= .78) & (c.conflict[:, 0] < .42)
            & ~track.blocked)
    rows = np.flatnonzero(good)
    if len(rows) < 6:
        return
    split = ((np.diff(rows) > 3) | (np.diff(c.group[rows]) != 0)
             | (_distance(np.diff(xy[rows], axis=0)) > 1.32))
    direct = track.direct[:, :22]
    processed = set()
    for part in np.split(rows, np.flatnonzero(split)+1):
        if len(part) < 6:
            continue
        a, b = int(part[0]), int(part[-1])
        if b-a > 105 or len(part) < .7*(b-a+1):
            continue
        centre = np.median(xy[part], axis=0)
        if (_distance(xy[part]-centre).max() > 1.35 or np.max(np.std(xy[part], axis=0)) > .53):
            continue
        expanded = _extend(c, a, b, centre)
        if expanded is None:
            continue
        part, samples = expanded
        a, b = int(part[0]), int(part[-1])
        if b-a > 105 or len(part) < .7*(b-a+1) or (a, b) in processed:
            continue
        processed.add((a, b))
        end = _exit(c, b, centre)
        if end is None:
            continue
        players = track.xy[part, :22]
        nearby = (_distance(players-centre) < 4.) & direct[part]
        x, y = centre
        # A corner must also match both teams gathering at that end.
        corner = min(abs(x), abs(x-105)) < 1.8 and min(abs(y), abs(y-68)) < 1.8
        if corner:
            area = ((players[:, :, 0] < 23.) if x < 52.5 else (players[:, :, 0] > 82.))
            sides = (area & direct[part]).reshape(len(part), 2, 11).sum(2)
            if np.sum((sides.min(1) >= 3) & (sides.sum(1) >= 9)) < .55*len(part):
                continue
        else:
            # Holding or shielding at a player's feet is still active play.
            # A stationary placement requires a run-up from clear separation.
            approach = np.where(direct[part], _distance(players-centre), np.inf).min(1)
            release = np.where(direct[b:end+1], _distance(track.xy[b:end+1, :22]-centre), np.inf)
            if (len(part) < 8 or nearby.sum(0).max() < .58*len(part)
                    or np.median(approach) < 1.85 or release.min() > 1.45):
                continue
        # Do not impose a stationary icon when a separate moving camera
        # point has repeated, independent support at another location.
        camera = c.xy[part, :N_IMAGE]
        other = c.xy[part, N_IMAGE+1:]
        alternate = ((_distance(camera[:, :, None]-other[:, None]) < 1.5)
                     & (c.quality[part, :N_IMAGE, None] > .63)
                     & (c.quality[part, None, N_IMAGE+1:] > .71)
                     & (_distance(other-centre)[:, None] > 4.))
        if alternate.any((1, 2)).sum() >= 3:
            continue
        held = np.column_stack([np.interp(np.arange(a, b+1), part, samples[:, j]) for j in (0, 1)])
        yield Setup(a, b, held, "corner" if corner else "stationary", end)


def _hand_evidence(obs, track, side):
    feet = obs.bodies[:, :, :4]
    x, y, h, q = feet.transpose(2, 0, 1)
    world = ground(feet[:, :, :2], track.pose()[:, None])
    line = 68. if side == 1 else 0.
    excess = side*(world[:, :, 1]-line)
    use = ((excess >= -.45) & (excess < 5.7) & (world[:, :, 0] > 3.)
           & (world[:, :, 0] < 102.) & (q >= .48) & (h > 14.) & (h < 67.)
           & (x > 135) & (x < 825) & ((y > 430) if side == 1 else (y < 228))
           & (track.camera[:, 3, None] < 1.75) & ~track.blocked[:, None]
           & (obs.pts[2::5, None] != np.iinfo(np.int64).min))
    t, j = np.nonzero(use)
    hand = np.zeros_like(q)
    ray = np.zeros_like(q, dtype=np.int16)
    pix = obs.ball[5*t+2]
    dx = np.abs(pix[:, :, 0]-x[t, j, None])
    dy = (y[t, j, None]-pix[:, :, 1])/h[t, j, None]
    matches = (dx < 6.+.56*h[t, j, None]) & (dy > .46) & (dy < 1.63)
    score = np.where(matches, pix[:, :, 2], 0.)
    hand[t, j] = score.max(1)
    ray[t, j] = score.argmax(1)
    return use, world, hand, ray


def _native_exit(obs, t, p, q, r):
    # The four crop phases can be absent, especially behind the HUD.
    # Require actual intermediate pixels, never duplicated boundary frames.
    hits = 0
    for u, first, last in ((t, p, q), (t+1, q, r)):
        idx = 5*u+2
        times = obs.pts[idx:idx+6]
        stamps = times[1:5]
        if times[0] == np.iinfo(np.int64).min or times[-1] <= times[0]:
            return False
        valid = (stamps > times[0]) & (stamps < times[-1])
        fraction = (np.where(valid, stamps, times[0])-times[0])/(times[-1]-times[0])
        predicted = first + (last-first)*fraction[:, None]
        other = obs.ball[idx+1:idx+5]
        hits += (((_distance(other[:, :, :2]-predicted[:, None]) < 11.)
                  & (other[:, :, 2] > .56)).any(1) & valid).sum()
    return hits >= 4


def _departures(obs, t, p, side):
    pts = obs.ball[5*(t+1)+2]
    nxt = obs.ball[5*(t+2)+2]
    step = pts[:, :2]-p
    leave = ((pts[:, 2] > .62) & (-side*step[:, 1] > 6.)
             & (-side*step[:, 1] < 67.) & (np.abs(step[:, 0]) < 106.))
    for j in np.flatnonzero(leave):
        v = nxt[:, :2]-pts[j, :2]
        follow = ((nxt[:, 2] > .63) & (-side*v[:, 1] > 4.)
                  & (-side*v[:, 1] < 64.) & (_distance(v-step[j]) < 33.))
        for k in np.flatnonzero(follow):
            if _native_exit(obs, t, p, pts[j, :2], nxt[k, :2]):
                return True
    return False


def throw_ins(track, obs, c):
    """Work backwards from an inward release, not from all sideline players."""
    for side in (-1, 1):
        use, world, hand, ray = _hand_evidence(obs, track, side)
        rows, slots = np.nonzero(hand >= .70)
        until = -1
        for t, j in zip(rows.tolist(), slots.tolist(), strict=True):
            if t <= until or t+2 >= len(use) or c.group[t+2] != c.group[t]:
                continue
            p = obs.ball[5*t+2, ray[t, j], :2]
            if not _departures(obs, t, p, side):
                continue
            lo = max(t-78, 0)
            tr = np.arange(lo, t+1)
            offset = np.abs(world[tr, :, 0]-world[t, j, 0])
            ok = use[tr] & (offset < 2.45) & (c.group[tr, None] == c.group[t])
            best = np.where(ok, hand[tr] + obs.bodies[tr, :, 3]*.27-.13*offset, -np.inf).argmax(1)
            eligible = ok.any(1)
            tr, best = tr[eligible], best[eligible]
            if len(tr) < 8:
                continue
            positions = world[tr, best, 0]
            breaks = (np.diff(tr) > 3) | (np.abs(np.diff(positions)) > 1.65)
            start = np.flatnonzero(breaks)[-1]+1 if breaks.any() else 0
            tr, best = tr[start:], best[start:]
            positions = positions[start:]
            hits = np.flatnonzero(hand[tr, best] >= .58)
            if len(hits) < 5:
                continue
            first = hits[0]
            tr, positions = tr[first:], positions[first:]
            a = int(tr[0])
            if (t-a < 7 or len(tr) < max(8, .68*(t-a+1)) or np.std(positions) > .95
                    or len(hits) < .23*(t-a+1) or np.max(np.diff(hits)) > 9):
                continue
            # A second stationary body near a line can be the official.
            # The inferred hold follows only the observed releasing body.
            xs = np.interp(np.arange(a, t+1), tr, positions)
            path = np.column_stack((xs, np.full(len(xs), 68. if side == 1 else 0.)))
            yield Setup(a, t, path, "throw", t+2)
            until = t+2


def _inward(c, last, centre, side):
    """Require two distinct, in-pitch sightings after an exterior hold."""
    for first in range(last+1, min(last+5, len(c.group))):
        if c.group[first] != c.group[last]:
            break
        for second in range(first+1, min(first+4, len(c.group))):
            if c.group[second] != c.group[last]:
                break
            a, b = c.xy[[first, second], N_IMAGE:]-centre
            delta = b[None]-a[:, None]
            dt = second-first
            q = c.quality[[first, second], N_IMAGE:]
            allowed = (q >= .69) & (c.conflict[[first, second]] < .48)
            inward = ((-side*delta[:, :, 1] > .36) & (-side*b[:, 1] > 1.1)
                      & (_distance(b)[None] > 1.75) & (_distance(a)[:, None] <= 6.7*(first-last))
                      & (_distance(delta) < 6.6*dt) & (np.sum(delta*a[:, None], axis=2) > -.35))
            if (inward & allowed[0, :, None] & allowed[1, None]).any():
                return second


def _edge_rows(track, obs):
    """Select one exterior HUD reading per tick, never count readers twice."""
    raw = getattr(obs, "edge_ball", None)
    if raw is None:
        return None
    xy = ((raw[:, :, :2]-ORIGIN)*SCALE).astype(np.float32)
    n = len(xy)
    x, y = xy.transpose(2, 0, 1)
    valid = (((y < 0.) | (y > 68.)) & (y >= -4.5) & (y <= 72.5)
             & (x >= -1.65) & (x <= 106.65)
             & ~track.blocked[:, None]
             & (obs.pts[2::5, None] != np.iinfo(np.int64).min))
    for a, b in track.meta.get("misregistered_hud", []):
        valid[a:b] = False
    q = np.where(valid, raw[:, :, 2], 0.)
    nearby = _distance(xy[:, :3, None]-xy[:, None, 3:]) < 1.5
    # Prefer agreement when the same HUD yields several remote maxima.
    # This tie-break never raises a peak's confidence or support count.
    consistent = np.column_stack(((nearby & (q[:, None, 3:] > .62)).any(2),
                                  (nearby & (q[:, :3, None] > .62)).any(1)))
    j = (q+.12*consistent).argmax(1)
    return xy[np.arange(n), j], q[np.arange(n), j]


def exterior(track, obs, c):
    """An exterior glyph, a co-located body, a static hold and real release.

    Edge pixels may be spectators, markers or players. Do not add them to
    open-play candidates. Keep only the stationary portion and record it as
    an estimate. A corner also requires both teams gathered at the same end.
    """
    readings = _edge_rows(track, obs)
    if readings is None:
        return
    xy, q = readings
    rows = np.flatnonzero(q >= .72)
    if len(rows) < 8:
        return
    same = ((np.diff(rows) <= 4) & (np.diff(c.group[rows]) == 0)
            & (_distance(np.diff(xy[rows], axis=0)) < 2.05))
    feet = ground(obs.bodies[:, :, :2], track.pose()[:, None])
    visible = ((obs.bodies[:, :, 3] >= .45) & (track.camera[:, 3, None] < 1.85)
               & (obs.bodies[:, :, 2] > 13.) & (obs.bodies[:, :, 2] < 70.))
    # A distant player can have consistently lower pixel confidence. Require
    # a substantially denser track and tighter proximity in that case.
    faint = ((obs.bodies[:, :, 3] >= .30) & (track.camera[:, 3, None] < 1.65)
             & (obs.bodies[:, :, 2] > 13.) & (obs.bodies[:, :, 2] < 70.))
    direct = track.direct[:, :22]
    for part in np.split(rows, np.flatnonzero(~same)+1):
        a, b = int(part[0]), int(part[-1])
        if b-a > 150 or len(part) < max(8, .70*(b-a+1)) or np.median(q[part]) < .84:
            continue
        centre = np.median(xy[part], axis=0)
        if (np.max(np.std(xy[part], axis=0)) > .85
                or np.quantile(_distance(xy[part]-centre), .9) > 1.55):
            continue
        side = 1 if centre[1] > 34 else -1
        end = _inward(c, b, centre, side)
        if end is None:
            continue
        # The goalkeeper and assistant referee can also wait at the edge.
        # Require a body in the same area, including just before the release.
        distance = _distance(feet[part]-centre)
        close = ((distance < 3.2) & visible[part]).any(1)
        repeated = ((distance < 2.4) & faint[part]).any(1)
        clear = close.sum() >= max(3, .15*len(part)) and close[part >= b-6].any()
        steady = repeated.sum() >= max(6, .65*len(part)) and repeated[part >= b-6].any()
        if not (clear or steady):
            continue
        x = centre[0]
        corner = min(abs(x), abs(x-105.)) < 1.8
        if corner:
            players = track.xy[part, :22]
            box = (players[:, :, 0] < 23.) if x < 52.5 else (players[:, :, 0] > 82.)
            count = (box & direct[part]).reshape(len(part), 2, 11).sum(2)
            if np.sum((count.min(1) >= 3) & (count.sum(1) >= 9)) < .55*len(part):
                continue
        elif not 3. <= x <= 102.:
            continue
        elif not in_bounds(centre):
            # A glyph can be drawn above the minimap to remain visible.
            # Do not clip it to the legal area. Require a second, stationary
            # in-range observation at the co-located thrower's actual feet.
            use = ((distance < 2.45) & visible[part] & in_bounds(feet[part])
                   & (side*(feet[part, :, 1]-(68. if side == 1 else 0.)) > -.4))
            seen = np.flatnonzero(use.any(1))
            if len(seen) < max(7, .55*len(part)) or part[seen[-1]] < b-4:
                continue
            indices = np.where(use[seen], distance[seen], np.inf).argmin(1)
            samples = feet[part[seen], indices]
            if np.std(samples, axis=0).max() > .83:
                continue
            centre = np.median(samples, axis=0)
        # A simultaneous camera and regular HUD path elsewhere invalidates
        # the margin interpretation, including during a crowded set piece.
        pts = c.xy[part]
        same_place = _distance(pts[:, :N_IMAGE, None]-pts[:, None, N_IMAGE:]) < 1.45
        other = same_place & (c.quality[part, :N_IMAGE, None] > .64)
        other &= ((c.quality[part, None, N_IMAGE:] > .72)
                  & (_distance(pts[:, None, N_IMAGE:]-centre) > 5.))
        if other.any((1, 2)).sum() >= 3:
            continue
        # Report the stable sensor centre. The corner arc is on the pitch,
        # whereas a thrower's feet can be beyond the paint.
        if corner:
            centre = np.clip(centre, [0., 0.], [105., 68.])
        held = np.broadcast_to(centre, (b-a+1, 2)).copy()
        yield Setup(a, b, held, "corner" if corner else "throw", end)


def apply(track, obs, c, *, extra=()):
    """Do not edit any existing supported location, phase, cut or live bit."""
    from .ball_setups import resets
    holds = sorted((*exterior(track, obs, c), *stationary(track, c), *throw_ins(track, obs, c),
                    *resets(track, obs, c), *extra),
                   key=lambda s: s.first)
    accepted = []
    occupied = track.supported[:, 22] | track.blocked | (track.disputes & (1 << 22) != 0)
    for hold in holds:
        a, b = hold.first, hold.last+1
        if occupied[a:hold.departure+1].any():
            continue
        if hold.kind == "placement":
            # The regular HUD remains visible. Preserve actual measurements
            # through the usual association path, and use the accepted
            # placement only to reject remote alternatives and block play.
            far = _distance(c.xy[a:b]-hold.xy[:, None]) > 1.65
            c.quality[a:b][far] = 0.
            c.ray_q[a:b][far[:, :N_IMAGE]] = 0.
        elif not commit(track, 22, a, b, hold.xy, np.full(b-a, hold.sigma), a, hold.departure,
                        10 if hold.kind == "cross_throw" else 8):
            continue
        track.flags[a:b] |= STOP | RESTART
        occupied[a:b] = True
        accepted.append(hold)
    return accepted

