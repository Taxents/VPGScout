"""Two-sided motion checks for the camera and HUD ball candidates.

The weak score on an individual HUD peak is insufficient to displace a
camera-ground path. Conversely, a brightness maximum can be a persistent
decoy. Resolve that case only with independent local evidence on both flanks.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, N_RADAR


def _distance(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def _learn_mark(c, centre, pixels):
    """Estimate a displaced painted spot from repeated camera pans.

    Geometry can have a small systematic offset from the canonical HUD.
    A pitch mark remains in one tight world cluster through multiple pans
    while its image position traverses the screen. Do not calibrate from
    an isolated free kick, a broadcast graphic or radar-supported play.
    """
    distance = _distance(c.ray_world-centre)
    close = ((distance < 3.) & (c.ray_q > .35)
             & (c.confidence[:, :N_IMAGE] > .64))
    t = np.flatnonzero(close.any(1))
    if len(t) < 48:
        return
    j = np.where(close[t], c.ray_q[t], 0.).argmax(1)
    xy = c.ray_world[t, j]
    paired = ((_distance(c.xy[t, N_IMAGE:]-xy[:, None]) < 1.65)
              & (c.quality[t, N_IMAGE:] > .5) & (c.conflict[t] < .5)).any(1)
    t, j, xy = t[~paired], j[~paired], xy[~paired]
    if len(t) < 48:
        return
    p = pixels[t, j, :2]
    votes = np.zeros(len(t), np.int8)
    moves = np.zeros(len(t), bool)
    for lag in (1, 2, 3, 4):
        same = ((t[lag:]-t[:-lag] <= 4) & (c.group[t[lag:]] == c.group[t[:-lag]])
                & (_distance(xy[lag:]-xy[:-lag]) < .58))
        pan = same & (_distance(p[lag:]-p[:-lag]) > 10.)
        votes[lag:] += same
        votes[:-lag] += same
        moves[lag:] |= pan
        moves[:-lag] |= pan
    moving = (votes >= 3) & moves
    if moving.sum() < 36:
        return
    mark = np.median(xy[moving], axis=0)
    tight = moving & (_distance(xy-mark) < .75)
    if (tight.sum() < max(36, .8*moving.sum()) or _distance(mark-centre) < .5
            or np.count_nonzero(np.diff(t[tight]) > 18) < 2
            or np.ptp(p[tight], axis=0).max() < 60.):
        return
    return mark


def reject_pitch_marks(c, scores, obs=None):
    """A penalty spot pans with the pitch and can beat screen-static checks."""
    ray = c.ray_world
    marks = [np.array([x, 34.]) for x in (11., 52.5, 94.)]
    if obs is not None and len(ray) >= 48:
        for i in (0, 2):
            adjusted = _learn_mark(c, marks[i], obs.ball[2::5])
            if adjusted is not None:
                marks.append(adjusted)
    for centre in marks:
        close = ((_distance(ray-centre) < .83) & (c.confidence[:, :N_IMAGE] > .53)
                 & (c.ray_q > 0))
        seen = close.any(1)
        if not seen.any():
            continue
        repeated = seen.astype(np.int8)
        for lag in (1, 2, 3):
            same = c.group[lag:] == c.group[:-lag]
            repeated[lag:] += same & seen[:-lag]
            repeated[:-lag] += same & seen[lag:]
        supported = ((_distance(c.xy[:, N_IMAGE:]-centre) < 1.9)
                     & (c.quality[:, N_IMAGE:] > .56) & (c.conflict < .45)).any(1)
        veto = close & ((repeated >= 4) & ~supported)[:, None]
        c.quality[:, :N_IMAGE][veto] = 0.
        c.ray_q[veto] = 0.
        scores[:, :N_IMAGE][veto] = 0.


def _anchors(c, flight):
    """Repeated ground agreement or a selected pair in a verified flight."""
    n = len(c.group)
    row = np.arange(n)
    camera, radar = c.xy[:, :N_IMAGE], c.xy[:, N_IMAGE:]
    delta = _distance(camera[:, :, None]-radar[:, None])
    w = c.quality[:, :N_IMAGE, None] * c.quality[:, None, N_IMAGE:]
    w *= np.exp(-.5 * (delta/1.5)**2)
    w *= (c.conflict[:, None, :] < .5)
    score = w.max(1)
    j = score.argmax(1)
    xy = radar[row, j].copy()
    match = score[row, j]
    separated = _distance(radar - xy[:, None]) > 3.
    competing = np.max(np.where(separated, score, 0), axis=1)
    strong = (match > .4) & (competing < .65*match)
    linked = ((c.group[1:] == c.group[:-1]) & strong[1:] & strong[:-1]
              & (_distance(np.diff(xy, axis=0)) < 6.65))
    anchors = np.r_[False, linked] | np.r_[linked, False]
    high = flight.slot >= 0
    xy[high] = flight.xy[high]
    return xy, anchors | high


def _competing_radar(c):
    """Identify distinct persistent hypotheses, not two pixels of one glyph."""
    p = c.xy[:, N_IMAGE:]
    good = (c.quality[:, N_IMAGE:] >= .69) & (c.conflict < .45)
    adjacent = (_distance(p[1:, :, None] - p[:-1, None]) < 4.65)
    adjacent &= ((c.group[1:] == c.group[:-1])[:, None, None]
                 & good[1:, :, None] & good[:-1, None])
    left = np.zeros_like(good)
    right = np.zeros_like(good)
    left[1:] = adjacent.any(2)
    right[:-1] = adjacent.any(1)
    # Four snapshots rule out many chance alignments in dense layouts.
    a = left & right
    linked = np.zeros_like(good)
    joint = adjacent & a[1:, :, None] & a[:-1, None]
    linked[1:] = joint.any(2)
    linked[:-1] |= joint.any(1)
    inner = linked.copy()
    linked[1:] |= (adjacent & inner[:-1, None]).any(2)
    linked[:-1] |= (adjacent & inner[1:, :, None]).any(1)
    rivals = linked[:, :, None] & linked[:, None]
    rivals &= _distance(p[:, :, None]-p[:, None]) > 4.
    return rivals.any(2)


def _corridors(track, c, flight, anchors, centre, scores):
    """Recover a measured path between flanks that agree across sensors.

    A chord alone cannot establish ball motion. Require corroborating peaks
    throughout the interval, including the middle, and no abrupt reversal.
    Weak observations admitted by this check always stay estimates.
    """
    starts = np.flatnonzero(anchors)
    left, right = starts[:-1], starts[1:]
    width = right-left
    keep = ((width > 1) & (width <= 18) & (c.group[left] == c.group[right])
            & (flight.slot[left] < 0) & (flight.slot[right] < 0))
    left, right = left[keep], right[keep]
    valid = np.zeros(len(centre), bool)
    if not len(left):
        return valid
    # Vectorise ragged intervals; no score is computed across a shot.
    clock = track.time
    width = right-left
    active = np.arange(19)[None] <= width[:, None]
    rows = np.minimum(left[:, None] + np.arange(19), right[:, None])
    u = (clock[rows]-clock[left, None])/(clock[right]-clock[left])[:, None]
    prior = centre[left, None] + (centre[right]-centre[left])[:, None]*u[:, :, None]
    radius = np.minimum(2.5, 1.55+.085*width)
    distance = _distance(c.xy[rows]-prior[:, :, None])
    raw = c.quality[rows].copy()
    raw[:, :, N_IMAGE:] *= (c.conflict[rows] < .45)
    close = distance < radius[:, None, None]
    quality = np.where(close, raw*np.exp(-.5*(distance/1.65)**2), 0.)
    candidate = quality.argmax(2)
    index = np.arange(len(left))[:, None]
    col = np.arange(19)[None]
    strength = quality[index, col, candidate]
    use = (strength > .33) & active
    interior = active & (col > 0) & (col < width[:, None])
    seen = (use & interior).sum(1)
    observed = np.where(use[:, :, None], c.xy[rows, candidate], prior)
    velocity = np.diff(observed, axis=1)
    speed = _distance(velocity)
    change = _distance(np.diff(velocity, axis=1))
    accepted = ((seen >= np.maximum(1, .7*(width-1)))
                & ((use & (u > .3) & (u < .7)).any(1) | (width <= 3))
                & (speed.max(1) < 6.85)
                & (np.where(interior[:, 1:-1], change, 0.).max(1) < 3.6)
                & ~((flight.slot[rows] >= 0) & interior).any(1))
    choose = accepted[:, None] & use & interior
    at, j = rows[choose], candidate[choose]
    valid[at] = True
    scores[at, j] = np.maximum(scores[at, j], .47+.22*strength[choose])
    far = _distance(c.xy[at] - c.xy[at, j, None]) > 4.0
    scores[at, :N_IMAGE+N_RADAR] *= np.where(far, .25, 1.)
    return valid


def _curved_camera(track, c, flight):
    """Reject an unmeasured depth that would make a loft look like a U-turn.

    Test a smooth, sustained displacement away from the optical centre and
    back. The implied elevation is used only as a veto on the apparent ground
    path. A single view cannot establish an airborne footprint or height.
    """
    from .ball import camera_origin
    n = len(c.group)
    invalid = np.zeros(n, bool)
    if n < 7:
        return invalid
    row = np.arange(n)
    camera = c.quality[:, :N_IMAGE]
    j = camera.argmax(1)
    xy = c.xy[row, j]
    paired = ((_distance(c.xy[:, N_IMAGE:]-xy[:, None]) < 2.)
              & (c.quality[:, N_IMAGE:] > .43) & (c.conflict < .45)).any(1)
    valid = ((camera[row, j] > .57) & (track.camera[:, 3] < 1.65)
             & (flight.slot < 0) & ~track.blocked)
    if valid.sum() < 7:
        return invalid
    origin, height = camera_origin(track.pose())
    clock = track.time
    # Compare overlapping 1.0 and 1.67 second spans. Short windows catch a
    # clean ascent or descent. Longer windows reject a sharp ground reversal.
    for width in (6, 10):
        if width >= n:
            continue
        starts = np.flatnonzero(valid[:-width] & valid[width:]
                                & (c.group[:-width] == c.group[width:]))
        t = starts[:, None] + np.arange(width+1)
        t = t[valid[t].all(1) & ~paired[t[:, 1:-1]].any(1)]
        if not len(t):
            continue
        duration = clock[t[:, -1]] - clock[t[:, 0]]
        u = (clock[t]-clock[t[:, :1]]) / duration[:, None]
        chord = xy[t[:, :1]] + (xy[t[:, -1:]]-xy[t[:, :1]])*u[..., None]
        offset = chord - xy[t]
        basis = 4.*u*(1.-u)
        apex = np.sum(offset*basis[..., None], axis=1)/(basis**2).sum(1)[:, None]
        residual = _distance(offset - apex[:, None]*basis[..., None])
        mid = t[:, width//2]
        ray = origin[mid]-xy[mid]
        coeff = (apex*ray).sum(1)/np.maximum(.1, (ray*ray).sum(1))
        apparent = 8.*height[mid]*coeff/(duration**2)
        step = np.diff(xy[t], axis=1)
        smooth = ((residual.max(1) < .75) & (_distance(apex) > 2.45)
                  & (apparent > 4.) & (apparent < 25.)
                  & (_distance(apex - coeff[:, None]*ray) < .35*_distance(apex))
                  & (_distance(step).max(1) < 6.85))
        invalid[t[smooth, 1:-1].ravel()] = True
    return invalid


def recover_covered(track, obs, c, flight, scores):
    """Follow a moving image peak *through* the translucent radar panel.

    The full image can see a dark ball through the overlay even when the
    small auxiliary crop was placed elsewhere. Use no masked peak without
    unmasked exposed endpoints and a consistent measured trajectory between.
    The extra observations remain estimates, never camera or HUD directs.
    """
    from .ball import in_bounds, paths

    pix = obs.ball[2::5]
    x, y, raw = pix.transpose(2, 0, 1)
    hidden = (np.abs(x-480.) < 120.) & (y > 418.)
    allowed = ((x > 270.) & (x < 690.) & (y > 353.) & (y < 506.) & (c.frozen <= 2)
               & (track.camera[:, 3, None] < 1.65) & ~track.blocked[:, None]
               & (obs.pts[2::5, None] != np.iinfo(np.int64).min)
               & (flight.slot[:, None] < 0) & in_bounds(c.ray_world))
    # A matched radar/camera point elsewhere takes precedence over the
    # apparent crossing. Prohibit paths through a known geometry outage.
    for a, b in track.meta.get("misregistered_hud", []):
        allowed[a:b] = False
    exposed = (scores[:, :N_IMAGE] > .63) & (c.quality[:, :N_IMAGE] > .36)
    # A true peak just above the panel often lacks native crop support. It
    # may extend the observed transit but cannot stand in for either flank.
    border = (np.abs(x-480.) < 120.) & (y > 392.) & ~exposed
    obscured = hidden | border
    active = allowed & np.where(obscured, raw > .87, exposed & (raw > .76))
    if not (active & hidden).any():
        return
    q = np.where(active, raw, 0.)
    cuts = np.flatnonzero(np.r_[True, np.diff(c.group) != 0, True])
    clock = track.time
    for a, b in zip(cuts[:-1], cuts[1:], strict=True):
        if b-a < 3 or not (active[a:b] & hidden[a:b]).any():
            continue
        for path in paths(c.ray_world[a:b], q[a:b], gate=.7, max_step=4.2,
                          skip=2, time=clock[a:b]):
            if len(path) < 3:
                continue
            stamps, slots = map(np.array, zip(*path))
            stamps += a
            clear = np.flatnonzero(~obscured[stamps, slots])
            for lo, hi in zip(clear[:-1], clear[1:], strict=True):
                if hi-lo < 2:
                    continue
                t, j = stamps[lo:hi+1], slots[lo:hi+1]
                width = t[-1]-t[0]
                if (not hidden[t, j].any() or width > 15 or len(t) < .75*(width+1)
                        or raw[t[1:-1], j[1:-1]].mean() < .92):
                    continue
                dt = np.diff(clock[t])[:, None]*6.
                pixels = pix[t, j, :2]
                xy = c.ray_world[t, j]
                velocity = np.diff(xy, axis=0)/dt
                turn = _distance(np.diff(velocity, axis=0))
                step = _distance(np.diff(pixels, axis=0)/dt)
                if (step.max() > 70. or step.mean() < 4.
                        or turn.max() > 3.25 or turn.mean() > 2.2):
                    continue
                dist = _distance(c.xy[t]-xy[:, None])
                rival = ((dist[:, N_IMAGE:] > 4.) & (scores[t, N_IMAGE:N_IMAGE+N_RADAR] > .76)
                         & (c.conflict[t] < .45))
                if rival.any():
                    continue
                # A reader of the translucent HUD can produce distant camera
                # ghosts; suppress them only under this two-sided test.
                at, k = t[1:-1], j[1:-1]
                scores[at, :N_IMAGE] *= np.where(dist[1:-1, :N_IMAGE] > 3.5, .28, 1.)
                scores[at, k] = .57+.135*raw[at, k]


def _panel_interference(track, c, flight, scores, anchors, resolved, conflicts):
    """Quarantine high-scoring HUD clutter near an implausible panel sweep.

    Several bright alternatives can translate across a banner in formation.
    The local time series can look smooth even when the candidate would be
    far outside a well-registered camera view. Require both a cluster of
    competing peaks and repeated lateral escape. An established optical
    match, a verified loft, or a two-sided motion corridor still wins.
    """
    from .ball_flight import project

    quality = c.quality[:, N_IMAGE:]
    strong = ((quality > .76) & (c.conflict < .45) & ~track.blocked[:, None]
              & (track.camera[:, 3, None] < 1.6))
    crowded = (strong.sum(1) >= 3) | (conflicts.sum(1) >= 2)
    if crowded.sum() < 3:
        return
    t, j = np.nonzero(strong)
    with np.errstate(invalid="ignore", divide="ignore"):
        pixels = project(c.xy[t, N_IMAGE+j], np.zeros(len(t)), track.pose(t))
    horizontal = np.full(strong.shape, np.nan, np.float32)
    horizontal[t, j] = pixels[:, 0]-480.
    outside = np.isfinite(horizontal) & (np.abs(horizontal) > 528.)
    escaped = outside.any(1)
    if escaped.sum() < 2:
        return
    noisy = crowded.astype(np.int8)
    distant = escaped.astype(np.int8)
    for lag in range(1, 8):
        same = c.group[lag:] == c.group[:-lag]
        noisy[lag:] += same & crowded[:-lag]
        noisy[:-lag] += same & crowded[lag:]
        distant[lag:] += same & escaped[:-lag]
        distant[:-lag] += same & escaped[lag:]
    local = ((noisy >= 3) & (distant >= 2) & ~anchors & ~resolved
             & (flight.slot < 0) & ~track.blocked)
    active = np.flatnonzero(local & (escaped | crowded))
    if not len(active):
        return
    d = _distance(c.xy[active, :N_IMAGE, None]-c.xy[active, None, N_IMAGE:])
    paired = ((d < 1.65) & (c.quality[active, :N_IMAGE, None] > .53)).any(1)
    # A legitimate in-view ball can remain perfectly centred throughout
    # a crowded HUD burst. Preserve it unless the same unsupported peak
    # is also moving rapidly away from centre into the edge of the view.
    prior = np.maximum(0, active-1)
    distance = _distance(c.xy[active, N_IMAGE:, None]-c.xy[prior, None, N_IMAGE:])
    distance = np.where(strong[prior, None], distance, np.inf)
    previous = np.take_along_axis(horizontal[prior], distance.argmin(2), axis=1)
    drift = np.abs(horizontal[active])-np.abs(previous)
    sweeping = ((distance.min(2) < 6.7) & (drift > 30.)
                & (np.abs(horizontal[active]) > 270.) & crowded[active, None]
                & (c.group[prior] == c.group[active])[:, None])
    unresolved = ((outside[active] | sweeping) & ~paired)
    q = scores[active, N_IMAGE:N_IMAGE+N_RADAR]
    q = np.where(unresolved, np.minimum(q, .65), q)
    scores[active, N_IMAGE:N_IMAGE+N_RADAR] = np.where(outside[active] & unresolved, 0., q)
    flight.uncertainty[active, N_IMAGE:N_IMAGE+N_RADAR] |= unresolved


def contextualize(track, c, flight, scores):
    """Adjust graph evidence in place and flag unresolved HUD ambiguity."""
    centre, anchors = _anchors(c, flight)
    n = len(centre)
    t = np.arange(n)
    conflicts = _competing_radar(c)
    resolved = _corridors(track, c, flight, anchors, centre, scores)
    _panel_interference(track, c, flight, scores, anchors, resolved, conflicts)
    # A distant decoy cannot be reached from two corroborated observations
    # in the available presentation time. Apply the same rule in both directions.
    left = np.maximum.accumulate(np.where(anchors, t, -1))
    right = np.minimum.accumulate(np.where(anchors, t, n)[::-1])[::-1]
    unreachable = np.zeros_like(c.quality, bool)
    clock = track.time
    for side in (left, right):
        at = np.clip(side, 0, n-1)
        nearby = ((at == side) & (c.group[t] == c.group[at]) & (np.abs(t-at) <= 3))
        distance = _distance(c.xy-centre[at, None])
        cap = 2.8 + 6.9*np.abs(clock-clock[at])*6
        unreachable |= nearby[:, None] & (distance > cap[:, None])
    scores[:, N_IMAGE:N_IMAGE+N_RADAR] *= np.where(unreachable[:, N_IMAGE:] & conflicts, .22, 1.)
    conflicts &= ~unreachable[:, N_IMAGE:]
    unresolved = ((conflicts.sum(1) >= 2) & ~resolved & ~anchors & (scores[:, :N_IMAGE].max(1) < .86))
    # Neither a bright icon nor an isolated image peak resolves two
    # simultaneously credible moving alternatives.
    curved = _curved_camera(track, c, flight) & ~anchors
    unresolved |= curved
    # At the two edges a continuation of an ambiguous arc is not direct
    # ground evidence, even where an isolated image peak scores highly.
    adjacent = np.zeros(n, bool)
    same = c.group[:-1] == c.group[1:]
    adjacent[1:] = curved[:-1] & same
    adjacent[:-1] |= curved[1:] & same
    flight.uncertainty[adjacent & ~anchors, :N_IMAGE] = True
    scores[unresolved] = 0.
    return unresolved

def reject_mark_excursions(track, obs, c, flight, scores):
    """Stop a single grazing sighting of a painted mark splitting a dribble.

    A changing viewpoint can put several images of the same penalty spot
    just outside its nominal radius. A mark must recur locally and the ball
    must have a separate, repeated observation on both sides. A static
    player, a supported flight or a nearby radar peak blocks suppression.
    """
    from .ball import ground

    n = len(c.group)
    if n < 7:
        return
    lens = (track.camera[:, 3] < 1.65) & ~track.blocked
    quality = c.quality[:, :N_IMAGE]
    row = np.arange(n)
    j = quality.argmax(1)
    xy = c.xy[row, j]
    strong = lens & (quality[row, j] > .63) & (scores[row, j] > .72)
    linked = (strong[:-1] & strong[1:] & (c.group[:-1] == c.group[1:])
              & (_distance(np.diff(xy, axis=0)) < 3.8))
    flanks = np.r_[False, linked] | np.r_[linked, False]
    if not flanks.any():
        return
    for goal in (11., 94.):
        centre = np.array([goal, 34.])
        near = (_distance(c.ray_world-centre) < 2.45)
        t, peak = np.nonzero(near & (quality > .28) & (scores[:, :N_IMAGE] > .43)
                             & lens[:, None] & (flight.slot < 0)[:, None])
        if not len(t):
            continue
        moving = flanks & (_distance(xy-centre) > 7.)
        left = np.maximum.accumulate(np.where(moving, row, -1))[t]
        right = np.minimum.accumulate(np.where(moving, row, n)[::-1])[::-1][t]
        ok = (left >= 0) & (right < n) & (t-left <= 5) & (right-t <= 5)
        t, peak, left, right = t[ok], peak[ok], left[ok], right[ok]
        if not len(t):
            continue
        point = c.ray_world[t, peak]
        before, after = xy[left]-point, xy[right]-point
        chord = _distance(xy[left]-xy[right])
        depth = np.minimum(_distance(before), _distance(after))
        ok = ((c.group[left] == c.group[right]) & (depth > 6.)
              & (chord < .65*depth) & (chord < 2.2*(right-left)))
        t, peak, point = t[ok], peak[ok], point[ok]
        if not len(t):
            continue
        sides = t[:, None]+np.array([-3, -2, -1, 1, 2, 3])
        window = np.clip(sides, 0, n-1)
        close = ((c.confidence[window, :N_IMAGE] > .47)
                 & (_distance(c.ray_world[window]-point[:, None, None]) < 1.05))
        repeated = ((sides == window) & lens[window] & (c.group[t, None] == c.group[window])
                    & close.any(2))
        real = ((_distance(c.xy[t, N_IMAGE:]-point[:, None]) < 1.9)
                & (c.quality[t, N_IMAGE:] > .46) & (c.conflict[t] < .6)).any(1)
        bodies = obs.bodies[t]
        feet = ground(bodies[:, :, :2], track.pose(t)[:, None])
        contact = ((_distance(feet-point[:, None]) < 1.75) & (bodies[:, :, 3] > .42)).any(1)
        veto = (repeated.sum(1) >= 3) & ~real & ~contact
        scores[t[veto], peak[veto]] = 0.

