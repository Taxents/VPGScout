"""Visible ball motion underneath a translucent score or radar panel.

The radar icon and the pitch ball can occupy the same image strip. Only
follow full-image peaks attached to an independently exposed trajectory.
A moving foot can corroborate an otherwise hidden peak. It is never a
substitute for a ball position and never confers possession or identity.
"""
from __future__ import annotations

import numpy as np

from .ball import BALL_BIT, N_IMAGE, ground, in_bounds, paths
from .ball_motion import _distance
from .smoother import commit
from .timeline import AIR


def _feet(obs, track, t, p, xy, *, relaxed=False):
    """Match a moving chain of detections near ground-level pitch peaks."""
    bodies = obs.bodies[t]
    height, score = bodies[:, :, 2], bodies[:, :, 3]
    delta = p[:, None]-bodies[:, :, :2]
    world = ground(bodies[:, :, :2], track.pose(t)[..., None, :])
    distance = _distance(xy[:, None]-world)
    radius, width, top, under = (2.5, 1.55, .50, .45) if relaxed else (1.68, 1.16, .35, .28)
    plausible = ((score > .42) & (height >= 14.) & (distance < radius)
                 & (abs(delta[:, :, 0]) < width*height)
                 & (delta[:, :, 1] > -top*height) & (delta[:, :, 1] < under*height))
    k = np.where(plausible, distance, np.inf).argmin(1)
    body = world[np.arange(len(t)), k]
    ok = plausible.any(1)
    dt = np.diff(track.time[t])
    delta = np.diff(body, axis=0)
    movement = np.diff(xy, axis=0)
    followed = (ok[1:] & ok[:-1] & (dt < .41) & (_distance(delta) < .56+12.8*dt)
                & (_distance(movement-delta) < .85+4.3*dt))
    return np.r_[False, followed] | np.r_[followed, False]


def _eligible(track, obs, c, t, j, points, raw, exposed):
    if len(t) < 6:
        return
    anchors = exposed[t]
    a, b = int(t[0]), int(t[-1])
    bounded = anchors[0] and anchors[-1]
    if (not (anchors[0] or anchors[-1]) or anchors[1:-1].any()
            or len(t) < .71*(b-a+1) or b-a > (36 if bounded else 21)):
        return
    hidden = ~anchors
    at, slot = t[hidden], j[hidden]
    confidence = raw[at, slot]
    if (len(at) < 4 or np.mean(confidence) < .8 or np.median(confidence) < .84
            or (confidence >= .88).sum() < 3):
        return
    xy = points[t, j]
    clock = track.time[t]
    dt = np.diff(clock)
    exposure = dt/np.diff(t)
    if exposure.min() < .09 or exposure.max() > .25:
        return
    steps = np.diff(xy, axis=0)/(dt[:, None]*6.)
    turns = _distance(np.diff(steps, axis=0))
    speed = _distance(steps)
    if (dt.max() > .53 or speed.max() > 4.25 or turns.max() > 3.65
            or turns.mean() > 1.7 or np.ptp(xy, axis=0).max() < 2.3):
        return
    # A missing peak can hide a hand-off, a raised throw or contact with
    # another player. A sparse one-ended trace needs a slower, contiguous
    # approach at such breaks. A pass between exposed endpoints is distinct.
    if not bounded:
        gap = np.diff(at) > 1
        span = np.diff(track.time[at])
        travel = _distance(np.diff(xy[hidden], axis=0))
        if (gap & (travel > .45 + 12.5*span)).any():
            return
    if np.max(xy[hidden, 1]) > 69.15:
        return
    y = xy[hidden, 1]
    sides = np.minimum(np.maximum.accumulate(y), np.maximum.accumulate(y[::-1])[::-1])
    if ((sides > 66.) & (sides-y > 3.3)).any():
        return
    pix = obs.ball[5*at+2, slot, :2]
    if (np.max(np.ptp(pix, axis=0)) < 14. or _distance(np.diff(pix, axis=0)).mean() < 4.):
        return
    matched = _feet(obs, track, at, pix, xy[hidden])
    radar = c.xy[at, N_IMAGE:]
    support = ((_distance(radar-xy[hidden, None]) < 1.55)
               & (c.quality[at, N_IMAGE:] >= .74) & (c.conflict[at] < .45)).any(1)
    # A pass between two open exposures may travel some distance away
    # from feet. With a single exposed endpoint demand a moving body
    # along most of the obscured path, including the unanchored end.
    if bounded:
        if ((matched | support).sum() < max(3, .30*len(at)) or
                (b-a >= 15 and confidence.mean() < .87)):
            return
    else:
        end = slice(-3, None) if anchors[0] else slice(None, 3)
        if ((matched | support).sum() < max(4, .54*len(at))
                or matched[end].sum() < 2 or np.mean(confidence) < .84):
            return
    # The second sensor may disagree on a single sample. Repeated coherent
    # alternatives defeat the attribution, even in a crowded radar strip.
    other = c.xy[at, :N_IMAGE]
    rival = ((_distance(other[:, :, None]-radar[:, None]) < 1.5)
             & (c.quality[at, :N_IMAGE, None] > .57)
             & (c.quality[at, None, N_IMAGE:] > .71)
             & (c.conflict[at, None] < .47)
             & (_distance(other-xy[hidden, None])[:, :, None] > 4.))
    if rival.any((1, 2)).sum() >= 2:
        return
    return at, xy[hidden]


def _accept(track, obs, c, t, j, points, raw, exposed):
    """Stop where either the moving foot or the optical sequence ends."""
    if exposed[t[0]] and exposed[t[-1]]:
        return _eligible(track, obs, c, t, j, points, raw, exposed)
    if not (exposed[t[0]] or exposed[t[-1]]):
        return
    forward = bool(exposed[t[0]])
    for n in range(min(len(t), 22), 5, -1):
        segment = slice(None, n) if forward else slice(-n, None)
        candidate = _eligible(track, obs, c, t[segment], j[segment], points, raw, exposed)
        if candidate is not None:
            return candidate


def _usable(track, obs, c, flight):
    present = obs.pts[2::5] != np.iinfo(np.int64).min
    rows = (present & ~track.blocked & ~track.ball_disputed & ~flight.depth_gap
            & (flight.slot < 0) & ~flight.uncertainty.all(1)
            & ((track.flags & AIR) == 0) & (track.camera[:, 3] < 1.65))
    for a, b in track.meta.get("misregistered_hud", []):
        rows[a:b] = False
    return rows


def _hidden(c, pix):
    x, y, raw = pix.transpose(2, 0, 1)
    return ((abs(x-480.) < 154.) & (y > 403.) & (y < 506.) & (raw >= .57)
            & (c.frozen <= 3) & in_bounds(c.ray_world))


def _moving(track, obs, c, t, j, strip):
    """Use local motion windows so a single interruption cannot settle a long run."""
    xy = c.ray_world[t, j]
    p = obs.ball[5*t+2, j]
    dt = np.diff(track.time[t])
    velocity = np.diff(xy, axis=0)/(dt[:, None]*6.)
    turns = _distance(np.diff(velocity, axis=0))
    travel = _distance(np.diff(p[:, :2], axis=0))
    aligned = _feet(obs, track, t, p[:, :2], xy, relaxed=True)
    native = (c.native[t, j] > .48).sum(1) >= 3
    exposed = native & (c.quality[t, j] > .72) & (p[:, 2] > .82)
    mask = np.zeros(len(t), bool)
    for length in (5, 8, 11):
        if len(t) < length:
            break
        w = np.arange(len(t)-length+1)[:, None]+np.arange(length)
        q = p[w, 2]
        motion = np.ptp(xy[w], axis=1).max(1)
        screen = np.ptp(p[w, :2], axis=1).max(1)
        bend = turns[w[:, :-2]].max(1)
        near_feet = aligned[w].sum(1) >= max(3, .45*length)
        carry = near_feet & (q.mean(1) > .84) & ((q > .88).sum(1) >= 2)
        # Repeated local-crop detections may continue through the strip.
        # A smooth free-running ball can instead inherit a visible optical
        # witness at its edge. Neither condition is a valid contact.
        native_chain = near_feet & (native[w].sum(1) >= 3) & (q.mean(1) > .72)
        entry = (exposed[w].any(1) & (q.mean(1) > .82) & (bend < 1.75)
                 & (motion > 3.) & (q.min(1) > .46) & (screen > 19.))
        wide = ((carry | native_chain | entry) & (motion > 1.8)
                & (strip[t, j][w].sum(1) >= 3)
                & (screen > 10.) & (xy[w, 1].max(1) <= 69.15)
                & (dt[w[:, :-1]].max(1) < .38) & (dt[w[:, :-1]].min(1) > .09)
                & (bend < 3.2) & (travel[w[:, :-1]].mean(1) > 3.))
        mask[w[wide]] = True
    return mask


def _open_sequence(track, c, scores, active):
    """Three native-supported optical peaks outweigh a hidden competitor."""
    shape = (len(active), N_IMAGE)
    aligned = np.zeros(shape, bool)
    high = ((scores[:, :N_IMAGE] > .91) & (c.confidence[:, :N_IMAGE] > .9)
            & (c.native.mean(2) > .71) & (c.frozen <= 3))
    if not high.any():
        return aligned
    clock = track.time
    rows = active[:, None]+np.arange(-3, 4)
    t = np.clip(rows, 0, len(clock)-1)
    valid = ((rows == t) & (c.group[t] == c.group[active, None]))
    available = high[t] & valid[:, :, None]
    potential = available.any(2).sum(1) >= 3
    if not potential.any():
        return aligned
    at = active[potential]
    near = t[potential]
    dt = np.abs(clock[at, None]-clock[near])
    distance = _distance(c.ray_world[at, None, :, None]-c.ray_world[near][:, :, None])
    close = distance < (1.55+35.*dt)[:, :, None, None]
    witness = close & available[potential, :, None, :]
    aligned[potential] = witness.any(3).sum(1) >= 3
    return aligned


def contradictions(track, obs, c, flight, scores):
    """Suppress a distant, unpaired alternative beside an obscured ball.

    A sustained hidden camera path can refute an isolated radar or shirt
    peak. It still cannot emit a position here. The exposed endpoint and
    the optical path are checked separately after ordinary association.
    """
    n = len(track.pts)
    veto = np.zeros(n, bool)
    pix = obs.ball[2::5]
    raw = pix[:, :, 2]
    usable = _usable(track, obs, c, flight)
    hidden = _hidden(c, pix) & usable[:, None] & (raw >= .67)
    if hidden.sum() < 3:
        return veto
    # The first exposed bearings either side of the panel can distinguish
    # a real optical passage from a single transient detected in the HUD.
    edge = ((abs(pix[:, :, 0]-480.) < 170.) & (pix[:, :, 1] > 385.)
            & (pix[:, :, 1] < 506.) & usable[:, None]
            & (raw > .86) & (c.quality[:, :N_IMAGE] > .68)
            & (c.native.mean(2) > .62))
    q = np.where(hidden | edge, raw, 0.)
    cuts = ~usable
    cuts[1:] |= ~usable[:-1] | (c.group[1:] != c.group[:-1])
    edges = np.flatnonzero(np.r_[True, cuts[1:], True])
    clock = track.time
    witness = np.full((n, 2), np.nan, np.float32)
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        if b-a < 5 or not hidden[a:b].any():
            continue
        for path in paths(c.ray_world[a:b], q[a:b], gate=.65, max_step=4.25,
                          skip=2, time=clock[a:b]):
            if len(path) < 5:
                continue
            t, j = map(np.array, zip(*path))
            t += a
            good = _moving(track, obs, c, t, j, hidden)
            witness[t[good]] = c.ray_world[t[good], j[good]]
    rows = np.flatnonzero(np.isfinite(witness[:, 0]))
    if not len(rows):
        return veto
    nearby = np.clip(rows[:, None] + np.arange(-2, 3), 0, n-1)
    elapsed = abs(clock[nearby]-clock[rows, None])
    ok = ((c.group[nearby] == c.group[rows, None]) & usable[nearby]
          & (elapsed < .4))
    # A distant unpaired predecessor cannot displace the whole chain.
    # Restrict the veto to physically unreachable positions outside it.
    sources = np.broadcast_to(rows[:, None], nearby.shape)[ok]
    active, index = np.unique(nearby[ok], return_inverse=True)
    far = _distance(c.xy[nearby[ok]]-witness[sources, None]) > (3.4+41.*elapsed[ok])[:, None]
    impossible = np.zeros((len(active), c.quality.shape[1]), bool)
    np.logical_or.at(impossible, index, far)
    other = c.xy[active, :N_IMAGE]
    radar = c.xy[active, N_IMAGE:]
    close = _distance(other[:, :, None]-radar[:, None]) < 1.65
    paired = (close & (c.quality[active, :N_IMAGE, None] > .52)
              & (c.quality[active, None, N_IMAGE:] > .62)
              & (c.conflict[active, None] < .47))
    independent = np.column_stack((paired.any(2), paired.any(1)))
    independent[:, :N_IMAGE] |= _open_sequence(track, c, scores, active)
    rivals = scores[active, :c.quality.shape[1]]
    remove = impossible & ~independent & (rivals >= .44)
    top = rivals.argmax(1)
    veto[active[remove[np.arange(len(active)), top] & ~independent.any(1)]] = True
    # A single isolated alternative between two disputed exposures is not
    # a certified touch. Reinstatement needs independent evidence here.
    trusted = np.zeros(n, bool)
    trusted[active] = independent.any(1)
    if n > 2:
        centre = (veto[:-2] & veto[2:] & usable[1:-1] & ~trusted[1:-1]
                  & (c.group[:-2] == c.group[2:]))
        veto[1:-1] |= centre
    scores[active, :c.quality.shape[1]] = np.where(remove, 0., rivals)
    return veto


def recover(track, obs, c, flight):
    """Offer optical estimates only on unfilled rows. Never cross a cut."""
    observed = track.supported[:, 22]
    usable = _usable(track, obs, c, flight)
    pix = obs.ball[2::5]
    raw = pix[:, :, 2]
    valid = usable & ~observed
    hidden = _hidden(c, pix) & valid[:, None]
    if not hidden.any():
        return
    near = ((_distance(c.xy[:, :N_IMAGE]-track.xy[:, 22, None]) < 1.8)
            & (c.quality[:, :N_IMAGE] > .58)).any(1)
    exposed = usable & observed & near & track.direct[:, 22]
    if not exposed.any():
        return
    q = np.column_stack((np.where(hidden, raw, 0.), exposed.astype(float)))
    points = np.concatenate((c.ray_world, track.xy[:, 22, None]), axis=1)
    limits = (~usable | (observed & ~exposed)).copy()
    limits[1:] |= ~usable[:-1] | (c.group[1:] != c.group[:-1]) | (observed[:-1] & ~exposed[:-1])
    cuts = np.flatnonzero(np.r_[True, limits[1:], True])
    clock = track.time
    for start, stop in zip(cuts[:-1], cuts[1:], strict=True):
        if stop-start < 6 or not exposed[start:stop].any() or not hidden[start:stop].any():
            continue
        for path in paths(points[start:stop], q[start:stop], gate=.55, max_step=4.25,
                          skip=3, time=clock[start:stop]):
            if len(path) < 6:
                continue
            t, j = map(np.array, zip(*path))
            t += start
            edges = np.unique(np.r_[0, np.flatnonzero(exposed[t]), len(path)-1])
            for lo, hi in zip(edges[:-1], edges[1:], strict=True):
                if hi-lo < 5:
                    continue
                rows = t[lo:hi+1]
                outcome = _accept(track, obs, c, rows, j[lo:hi+1], points, raw, exposed)
                if outcome is None:
                    continue
                at, xy = outcome
                a, b = int(at[0]), int(at[-1])+1
                if observed[a:b].any():
                    continue
                u = clock[a:b]
                path_xy = np.column_stack([np.interp(u, clock[at], xy[:, k]) for k in (0, 1)])
                if commit(track, 22, a, b, path_xy, 2.6, rows[0], rows[-1], 9):
                    track.disputes[a:b] |= BALL_BIT
                    observed[a:b] = True
