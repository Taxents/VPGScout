"""Motion checks for a yellow HUD cross on a five-exposure clock."""
from __future__ import annotations

from dataclasses import dataclass, fields

import numpy as np

from ..vision.ball_cross import strength
from .timeline import ORIGIN, SCALE
from .ball import N_IMAGE, ground, in_bounds
from .ball_motion import _distance


@dataclass(slots=True)
class Cross:
    xy: np.ndarray
    raw: np.ndarray
    motion: np.ndarray
    separated: np.ndarray
    hits: np.ndarray
    residual: np.ndarray
    marker: np.ndarray
    visible: np.ndarray


def _exposure_times(pts, timebase):
    if (len(timebase) != 2 or not np.isfinite(timebase).all()
            or min(timebase) <= 0 or pts.dtype != np.int64):
        raise ValueError("Invalid cross timebase or presentation clock")
    missing = np.iinfo(np.int64).min
    clock = pts.reshape(-1, 5)
    valid = (clock != missing) & (clock[:, 2:3] != missing)
    t = np.where(valid, clock, 0)-np.where(valid, clock[:, 2:3], 0)
    seconds = (t*(timebase[0]/timebase[1])).astype(np.float32)
    expected = np.arange(-2, 3, dtype=np.float32)/30.
    valid &= abs(seconds-expected) <= .016
    return seconds, valid


def trace(peaks, pts, timebase, glyphs):
    """Fit a constant velocity over each 133 ms view and test every phase."""
    n = len(glyphs)
    if (peaks.shape != (5*n, 6, 6) or pts.shape != (5*n,)
            or glyphs.ndim != 3 or glyphs.shape[2] != 5):
        raise ValueError("Unbound HUD cross exposures")
    # Keep temporary 4×6×6 phase comparisons bounded, even for long VODs.
    if n > 1536:
        chunks = [trace(peaks[i*5:(i+1536)*5], pts[i*5:(i+1536)*5],
                        timebase, glyphs[i:i+1536]) for i in range(0, n, 1536)]
        return Cross(*(np.concatenate([getattr(chunk, f.name) for chunk in chunks])
                       for f in fields(Cross)))
    seconds, timed = _exposure_times(pts, timebase)
    q = strength(peaks).reshape(n, 5, 6)*timed[:, :, None]
    points = peaks.reshape(n, 5, 6, 6)
    xy = ((points[:, :, :, :2]-ORIGIN)*SCALE).astype(np.float32)
    j = np.array([0, 1, 3, 4])
    dt = seconds[:, j]
    middle = xy[:, 2]
    base = q[:, 2]
    # At most one neighboring observation per camera exposure. Off-phase
    # paths cannot invent a new central location or move that reading.
    offset = xy[:, j, None]-middle[:, None, :, None]
    distance = _distance(offset)
    allowed = (distance < .78+38.*abs(dt[:, :, None, None])) & (q[:, j, None] > .13)
    weights = np.where(allowed, q[:, j, None]*np.exp(-.5*(distance/2.5)**2), 0.)
    best = weights.argmax(3)
    tick = np.arange(n)[:, None, None]
    phase = np.arange(4)[None, :, None]
    candidate = np.arange(6)[None, None, :]
    index = (tick, phase, candidate, best)
    delta = offset[index]
    angular = np.where(allowed[index], q[tick, j[phase], best], 0.)
    dt = dt[:, :, None]
    weight = np.sum(angular*dt**2, axis=1)
    velocity = np.sum(delta*(angular*dt)[..., None], axis=1)/np.maximum(weight, 1e-6)[..., None]
    residual = _distance(delta-velocity[:, None]*dt[..., None])
    hits = (residual < .86) & (angular > .19)
    support = hits.sum(1)
    slopes = _distance(velocity)
    flank = hits[:, :2].any(1) & hits[:, 2:].any(1)
    mean = np.where(hits, angular, 0.).sum(1)/np.maximum(support, 1)
    error = np.where(hits, residual, 0.).sum(1)/np.maximum(support, 1)
    valid = (support >= 3) & flank & (slopes < 39.) & (base > .22)
    motion = np.where(valid, (.42*base+.58*mean)*np.exp(-.5*(error/.85)**2), 0.)
    winner = motion.argmax(1)
    at = np.arange(n), winner
    chosen = middle[at]
    far = _distance(middle-chosen[:, None]) > 1.65
    alternative = np.where(far, np.maximum(motion, .68*base), 0).max(1)
    separated = alternative < .8*motion[at]
    players = (glyphs[:, :, :2]-ORIGIN)*SCALE
    competing = ((glyphs[:, :, 2:4].max(2) >= 147)
                 & (_distance(players-chosen[:, None]) < 1.65)).any(1)
    marks = glyphs[:, :, 2:4].max(2) >= 147
    # A cluster of duplicate peaks at one foreground badge is not a HUD.
    span = (np.where(marks[:, :, None], players, -100.).max(1)
            -np.where(marks[:, :, None], players, 200.).min(1))
    visible = ((marks.sum(1) >= 9) & (span[:, 0] > 15.) & (span[:, 1] > 7.)
               & ((q > 0.).any(2).sum(1) >= 3))
    return Cross(chosen, base[at], motion[at], separated, support[at], error[at], competing, visible)


def measure(track, obs):
    """Keep local timing and HUD registration separate from play boundaries."""
    if obs.cross_ball is None:
        return None
    if (not np.array_equal(obs.meta["timebase"], track.meta["timebase"])
            or len(obs.live) != len(track.pts)):
        raise ValueError("Unbound HUD cross timeline")
    result = trace(obs.cross_ball, obs.pts, obs.meta["timebase"], obs.radar)
    result.visible &= ((obs.pts[2::5] == track.pts) & obs.live & ~track.blocked
                       & ~track.ball_disputed)
    for a, b in track.meta.get("misregistered_hud", ()):
        if not (0 <= a < b <= len(track.pts)):
            raise ValueError("Invalid HUD quarantine bounds")
        result.visible[a:b] = False
    return result


def _departure(track, c, cr, valid, b, centre, side):
    """Continue two measured outbound samples into two ordinary HUD ticks.

    A throw can travel parallel to the line before the standard reader sees
    it. Use a straight swept path only as a check on those four observations.
    Never emit the prediction, and never count two readers as two votes.
    """
    clock = track.time
    n = len(c.group)
    for first in range(b+1, min(b+4, n-2)):
        if c.group[first+1] != c.group[b]:
            break
        if not valid[first:first+2].all():
            continue
        p, q = cr.xy[first:first+2]
        dt = clock[first+1]-clock[first]
        if not .09 < dt < .25 or not 3.5 < _distance(q-p)/dt < 38.:
            continue
        if -side*(q[1]-centre[1]) < .38 or -side*(q[1]-p[1]) < -.15:
            continue
        for handoff in range(first+1, min(first+5, n-1)):
            rows = np.arange(handoff, handoff+2)
            if c.group[rows[-1]] != c.group[b] or not cr.visible[b+1:rows[-1]+1].all():
                break
            radar = c.xy[rows, N_IMAGE:]
            candidate = ((c.quality[rows, N_IMAGE:] >= .74) & (c.conflict[rows] < .48))
            if not candidate.any(1).all():
                continue
            for j in np.flatnonzero(candidate[1]):
                v = radar[1, j]
                if (_distance(v-centre) < 3.3 or -side*(v[1]-centre[1]) < 1.45
                        or side*(v[1]-(68. if side > 0 else 0.)) > .15):
                    continue
                velocity = (v-centre)/(clock[handoff+1]-clock[b])
                if not 3.5 < _distance(velocity) < 38.:
                    continue
                measured = np.stack((p, q))
                expected = centre+velocity*(clock[first:first+2]-clock[b])[:, None]
                if _distance(measured-expected).max() > 1.5:
                    continue
                expected = v-velocity*(clock[handoff+1]-clock[handoff])
                if (candidate[0] & (_distance(radar[0]-expected) < 1.35)).any():
                    return rows[-1]


def _overhead(track, obs, c, cr, ticks, centre):
    """Verify the actual raised ball, including a cropped far-side thrower."""
    from .ball import lift

    a, b = int(ticks[0]), int(ticks[-1])
    rows = np.arange(max(a-2, 0), b+1)
    rows = rows[(c.group[rows] == c.group[b]) & cr.visible[rows]
                & (_distance(cr.xy[rows]-centre) < 1.65)]
    if len(rows) < 5:
        return False
    pose = track.pose(rows)
    raw = obs.ball[5*rows+2]
    floor = ground(raw[:, :, :2], pose[:, None])
    h, err = lift(floor, pose[:, None], cr.xy[rows, None])
    x, y, prob = raw.transpose(2, 0, 1)
    ok = ((h > 1.30) & (h < 2.85) & (err < .90) & (prob >= .31)
          & (x > 135) & (x < 825) & (y > 26) & (y < 510)
          & (pose[:, 3, None] < 1.45))
    good = np.flatnonzero(ok.any(1))
    if (len(good) < 3 or rows[good[-1]] < b-8
            or np.where(ok, prob, 0.).max() < .56):
        return False
    peak = np.where(ok, prob, 0.).argmax(1)
    if np.std(h[good, peak[good]]) > .45:
        return False
    # Native optical support must include actual intermediate samples.
    j = rows[good, None]*5 + np.array([0, 1, 3, 4])
    _, timed = _exposure_times(obs.pts, obs.meta["timebase"])
    present = timed[rows[good]][:, [0, 1, 3, 4]]
    near = raw[good, peak[good], :2]
    delta = obs.ball[j, :, :2]-near[:, None, None]
    hits = ((_distance(delta) < 11.) & (obs.ball[j, :, 2] > .30)).any(2)
    return (present & hits).sum() >= 4



def _earlier(c, cr, edge, a, centre):
    """Continue a verified hold through matching edge measurements only."""
    if edge is None:
        return a
    xy, quality = edge
    start = last = a
    for i in range(a-1, max(-1, a-37), -1):
        if (c.group[i] != c.group[a] or not cr.visible[i]
                or quality[i] < .81 or _distance(xy[i]-centre) > 1.6):
            break
        if (cr.motion[i] > .45 and cr.separated[i] and not cr.marker[i]
                and _distance(cr.xy[i]-centre) > 1.75):
            break
        if cr.motion[i] > .30 and _distance(cr.xy[i]-centre) < 1.65:
            last = i
        if last-i > 3:
            break
        start = i
    return start



def _competing_flight(c, ticks, centre):
    """Three separate paired airborne sightings can veto a putative hold."""
    radar = c.xy[ticks, N_IMAGE:]
    h = c.height[ticks]
    fit = ((h > 1.25) & (h < 13.) & (c.error[ticks] < .95)
           & (c.ray_q[ticks, None] > .62))
    clear = ((c.quality[ticks, N_IMAGE:] >= .76) & (c.conflict[ticks] < .45)
             & (_distance(radar-centre) > 5.) & fit.any(2))
    if clear.any(1).sum() < 3:
        return False
    # Keep one coherent branch across three adjacent grid times.
    edges = (clear[:-1, :, None] & clear[1:, None]
             & (_distance(radar[1:, None]-radar[:-1, :, None]) < 6.7))
    return (edges[:-1].any(1) & edges[1:].any(2)).any()


def throws(track, obs, c, cr):
    """Identify a held touchline cross with a standing body and a departure."""
    from .ball_restarts import Setup, _edge_rows
    from .ball_setups import _contrary

    if cr is None:
        return
    x, y = cr.xy.T
    valid = (cr.visible & cr.separated & ~cr.marker & (cr.motion > .30))
    side = np.where(y < 34., -1, 1)
    margin = np.maximum(-y, y-68.)
    rows = np.flatnonzero(valid & (x > 3.) & (x < 102.) & (margin > .48) & (margin < 4.25))
    if len(rows) < 5:
        return
    edge = _edge_rows(track, obs)
    cuts = ((np.diff(c.group[rows]) != 0) | (np.diff(rows) > 3)
            | (abs(np.diff(x[rows])) > 1.95) | (abs(np.diff(y[rows])) > 2.05))
    for ticks in np.split(rows, np.flatnonzero(cuts)+1):
        a, b = int(ticks[0]), int(ticks[-1])
        if (len(ticks) < max(5, .65*(b-a+1)) or b-a > 72
                or not cr.visible[a:b+1].all() or np.median(cr.motion[ticks]) < .46):
            continue
        p = cr.xy[ticks]
        centre = np.average(p, axis=0, weights=cr.motion[ticks])
        if np.std(p, axis=0).max() > .81 or _distance(p-centre).max() > 1.65:
            continue
        end = _departure(track, c, cr, valid, b, centre, side[b])
        if end is None:
            continue
        bodies = obs.bodies[ticks]
        feet = ground(bodies[:, :, :2], track.pose(ticks)[:, None])
        distance = _distance(feet-p[:, None])
        nearby = ((distance < 2.45) & (bodies[:, :, 3] > .40)
                  & (bodies[:, :, 2] >= 13.) & (track.camera[ticks, 3, None] < 1.65)
                  & (side[b]*(feet[:, :, 1]-(68. if side[b] > 0 else 0.)) >= -.45))
        witness = np.flatnonzero(nearby.any(1))
        take = np.where(nearby[witness], distance[witness], np.inf).argmin(1)
        samples = feet[witness, take]
        seen = (len(witness) >= max(3, .40*len(ticks)) and ticks[witness[-1]] >= b-4
                and np.std(samples, axis=0).max() <= .90)
        if not seen and not _overhead(track, obs, c, cr, ticks, centre):
            continue
        if not in_bounds(centre):
            # Some layouts draw the carry icon outside the measurable grid.
            # Only use a measured second position. Never snap it to the line.
            valid_feet = samples[in_bounds(samples)]
            if len(valid_feet) < max(5, .55*len(ticks)):
                continue
            centre = np.median(valid_feet, axis=0)
        a = _earlier(c, cr, edge, a, centre)
        rows = np.arange(a, b+1)
        if _contrary(c, rows, centre) or _competing_flight(c, rows, centre):
            continue
        held = np.broadcast_to(centre, (b-a+1, 2)).copy()
        yield Setup(a, b, held, "cross_throw", int(end), 2.35)


def launches(track, obs, c, cr, holds):
    """Keep only observed outgoing samples after confirmed stationary holds."""
    from .ball import BALL_BIT
    from .ball_restarts import _edge_rows
    from .smoother import commit, runs

    if cr is None or not any(h.kind == "cross_throw" for h in holds):
        return
    clock = track.time
    edge = _edge_rows(track, obs)
    for hold in holds:
        if hold.kind != "cross_throw":
            continue
        b, end = hold.last, hold.departure
        rows = np.arange(b+1, end+1)
        if (c.group[rows[0]] != c.group[end] or not cr.visible[rows].all()
                or track.blocked[rows].any()):
            continue
        centre = hold.xy[-1]
        # Bind the departure to a selected, independent endpoint. A
        # subsequently resolved flight must never be replaced by this path.
        if not track.direct[end, 22] or track.ball_disputed[end]:
            continue
        velocity = (track.xy[end, 22]-centre)/(clock[end]-clock[b])
        if _distance(velocity) > 38.:
            continue
        expected = centre+velocity*(clock[rows]-clock[b])[:, None]
        xy = cr.xy[rows].copy()
        verified = ((cr.motion[rows] > .34) & cr.separated[rows] & ~cr.marker[rows]
                    & (_distance(xy-expected) < 1.55))
        if edge is not None:
            extra = (~verified & (edge[1][rows] >= .84)
                     & (_distance(edge[0][rows]-expected) < 1.35)
                     & ((cr.motion[rows] < .35) | (_distance(xy-expected) < 1.55)))
            xy[extra] = edge[0][rows[extra]]
            verified |= extra
        ordinary = ((c.quality[rows, N_IMAGE:] >= .80) & (c.conflict[rows] < .40)
                    & (_distance(c.xy[rows, N_IMAGE:]-expected[:, None]) < 1.35))
        j = np.where(ordinary, c.quality[rows, N_IMAGE:], 0.).argmax(1)
        need = (~verified & ordinary.any(1)
                & ((cr.motion[rows] < .35) | (_distance(xy-expected) < 1.55)))
        xy[need] = c.xy[rows[need], j[need]+N_IMAGE]
        verified |= need
        # A player glyph can hide the cross at the handoff itself. Preserve
        # an already-selected direct observation when it fits this path.
        direct = (track.direct[rows, 22] & ~track.ball_disputed[rows]
                  & (_distance(track.xy[rows, 22]-expected) < 1.65))
        xy[direct] = track.xy[rows[direct], 22]
        verified |= direct
        # Missing early readings cannot discredit the independently
        # witnessed tail. Stop at the gap and never fill the missing prefix.
        reject = np.flatnonzero(~verified | ~in_bounds(xy))
        if len(reject):
            keep = int(reject[-1])+1
            if len(rows)-keep < 3:
                continue
            rows, xy = rows[keep:], xy[keep:]
        fixed = track.supported[rows, 22]
        if (_distance(track.xy[rows[fixed], 22]-xy[fixed]) > 1.65).any():
            continue
        for start, stop in runs(~fixed):
            a, z = int(rows[start]), int(rows[stop-1])+1
            if commit(track, 22, a, z, xy[start:stop], 2.6, b, end, 10):
                # The launch may be aerial. Its 2D icon alone establishes
                # neither a height nor an eligible touch or possession.
                track.disputes[a:z] |= BALL_BIT
