"""Anonymous observations of player symbols near an unoccupied goal.

A ring or a triangle can belong to an outfielder. The reader needs a separate
vote on the defending side, a single reachable vacancy, and an isolated sensor
measurement. These last observations cannot extend a trajectory or identify
a player. The analysis view removes them before any event decisions.
"""
from __future__ import annotations

from copy import copy
import numpy as np

from siege_engine.vision.goal_aperture import VERSION
from siege_engine.vision.triangle_probe import VERSION as EXTENDED
from . import pitch
from .ball import ground
from .ball_flight import project
from .keepers import orientation
from .marker_players import _distance
from .registration import trusted_radar
from .shot_edges import _boundaries
from .smoother import runs
from .timeline import ABSENT, CAMERA, CAMERA_OK, CUT, GOAL_MARKER, ORIGIN, RADAR, REFERENCE, SCALE


def _exposures(track, obs):
    good = ~track.blocked & obs.live & (track.pts == obs.pts[2::5])
    for first, _, last in track.meta.get("formation_resets", ()):
        good[first:last] = False
    for first, last in track.meta.get("misregistered_hud", ()):
        good[first:last] = False
    cut = _boundaries(track)
    cut[1:] |= ~good[1:] | ~good[:-1]
    return good, cut


def _proof(track, obs, good, cut):
    """Check the side against high-confidence primary readings in this shot."""
    marks = trusted_radar(track, obs.keeper_marks)
    hud = trusted_radar(track, obs.radar)
    context = copy(track)
    context.flags = track.flags.copy()
    context.flags[cut] |= CUT
    anchor = orientation(context, hud)
    t, end = np.nonzero(good[:, None] & (marks[:, :, 3] >= 225) & (marks[:, :, 4] < 20))
    shape = marks[t, end, 2]
    side = (shape >= 3).astype(int)
    centres = (marks[:, :, :2]-ORIGIN)*SCALE
    xy = centres[t, end]
    depth = np.where(end == 0, xy[:, 0], 105.-xy[:, 0])
    extended = obs.meta.get("keeper_marks", {}).get("aperture") == EXTENDED
    valid = ((anchor[t] >= 0) & ((anchor[t] ^ end) == side)
             & (abs(xy[:, 1]-34.) <= 9.))
    if extended:
        # Dark triangular centres can alias the box edge at the line.
        # Only a separate blue border and amber core authorize the
        # extended area, on an independent colour-side primary witness.
        dark = (shape == 3) & (depth <= 16.5)
        amber = (shape == 1) & (depth >= 17.8) & (depth <= 20.7)
        valid &= dark | amber
    else:
        valid &= (depth <= 16.5) & ((shape == 1) | (shape == 4))
    group = np.cumsum(cut)
    for step in (-1, 1):
        a = np.clip(t+step, 0, len(marks)-1)
        valid &= (group[t] == group[a]) & (a != t) & (marks[a, end, 2] == shape)
        valid &= np.linalg.norm(xy-centres[a, end], axis=1) <= 1.95
    # A penalty mark can be stable across a whole sequence.
    valid &= ~((abs(depth-11.) < 1.6) & (abs(xy[:, 1]-34.) < 1.8))
    return t[valid], end[valid], side[valid], xy[valid]


def _primary(obs, t, side, mark):
    """Prefer a unique primary centre. Nearby rivals veto either reading."""
    raw = obs.radar[t]
    points = (raw[:, :, :2]-ORIGIN)*SCALE
    d = _distance(mark, points)
    match = np.where(side[:, None] == 0, raw[:, :, 2], raw[:, :, 3])
    rival = np.where(side[:, None] == 0, raw[:, :, 3], raw[:, :, 2])
    same = (d <= 1.35) & (match >= 72) & (match.astype(float) >= 2.*rival+24)
    i = np.arange(len(t))
    available = same.any(1)
    k = np.where(same, d, np.inf).argmin(1)
    first = d[i, k]
    same[i, k] = False
    # At an exact match, one weak shoulder on the edge of the same symbol
    # can survive peak suppression. A second plausible centre is a veto.
    doubles = (same & ((d < 1.1) | (match >= 110) | (first[:, None] > .45))).any(1)
    paired = available & ~doubles
    xy = np.where(paired[:, None], points[i, k], mark)
    radius = np.minimum(d, _distance(xy, points))
    danger = (radius <= 2.1) & ((rival >= 64) | (raw[:, :, 4] >= 60))
    competing = (radius <= 3.5) & (match >= 120)
    competing[i, k] &= ~paired
    # The outer edge of a ring can generate a second, dim response several
    # pixels from the true centre. A weak peak needs agreement within one
    # diagonal pixel on the 194 by 106 HUD grid.
    weak_offset = paired & (match[i, k] < 110) & (first > .90)
    clear = ~doubles & ~weak_offset & ~(danger | competing).any(1)
    return xy, paired, clear


def _confirmed(obs, cut, t, end, side, xy, paired, clear):
    """Require a second reading of the centre or agreement on both flanks.

    The raw HUD response and the other marker classifier share the same
    image. They confirm local geometry, not an independent player identity.
    """
    marks = obs.keeper_marks
    n = len(marks)
    m = marks[t, end]
    raw = obs.radar[t]
    p = (m[:, :2]-ORIGIN)*SCALE
    d = _distance(p, (raw[:, :, :2]-ORIGIN)*SCALE)
    own = np.where(side[:, None] == 0, raw[:, :, 2], raw[:, :, 3])
    rival = np.where(side[:, None] == 0, raw[:, :, 3], raw[:, :, 2])
    near_primary = (d <= .90) & (own >= 55) & (rival < 40) & (raw[:, :, 4] < 32)
    closest = np.where(near_primary, d, np.inf).argmin(1)
    nearest = (raw[np.arange(len(t)), closest, :2]-ORIGIN)*SCALE
    exact = np.zeros(len(t), bool)
    clean = clear.copy()
    if getattr(obs, "glyphs", None) is not None:
        glyph = obs.glyphs[t]
        other = (glyph[:, :, :2]-ORIGIN)*SCALE
        radius = np.where(glyph[:, :, 2] == side[:, None], 3.5, 2.1)
        near = (_distance(p, other) <= radius) & (glyph[:, :, 3] > 0)
        same = ((m[:, None, :2] == glyph[:, :, :2]).all(2)
                & (glyph[:, :, 2] == side[:, None]) & (glyph[:, :, 3] >= 149))
        exact = (near & same).any(1)
        clean &= ~(near & ~same).any(1)
    current = (paired | near_primary.any(1) | exact) & clean
    centre = np.where(paired[:, None], xy, np.where(exact[:, None], p, nearest))
    witnesses = np.full((n, 2, 2), np.nan)
    witnesses[t, end] = centre
    checked = np.zeros((n, 2), bool)
    checked[t, end] = current
    conflict = np.zeros((n, 2), bool)
    conflict[t, end] = ~clean
    branch = np.cumsum(conflict, axis=0)
    index = np.arange(n, dtype=np.int32)[:, None]
    before = np.maximum.accumulate(np.where(checked, index, -1), axis=0)
    after = np.minimum.accumulate(np.where(checked, index, n)[::-1], axis=0)[::-1]
    group = np.cumsum(cut)
    both = np.ones(len(t), bool)
    one = np.zeros(len(t), bool)
    for table, step in ((before, -1), (after, 1)):
        at = table[t+step, end]
        a = np.clip(at, 0, n-1)
        distance = np.linalg.norm(witnesses[a, end]-p, axis=1)
        gap = abs(t-at)
        valid = ((at >= 0) & (at < n) & (group[t] == group[a])
                 & (marks[a, end, 2] == m[:, 2]) & (branch[t, end] == branch[a, end]))
        both &= valid & (distance <= .90) & (gap <= 12)
        one |= valid & (distance <= 1.75) & (gap <= 4)
    return clean, (current & one) | both


def _dense_path(marks, left, right, end, kind=4):
    """Count only one measured silhouette on a physically continuous path."""
    measured = (marks[:, :, 2] == kind) & (marks[:, :, 3] >= 225) & (marks[:, :, 4] < 20)
    n = len(marks)
    index = np.arange(n, dtype=np.int32)[:, None]
    before = np.maximum.accumulate(np.where(measured, index, -1), axis=0)
    prev = np.vstack([np.full((1, 2), -1), before[:-1]])
    raw = (marks[:, :, :2]-ORIGIN)*SCALE
    elapsed = index-prev
    distance = np.linalg.norm(raw-raw[prev, np.arange(2)], axis=2)
    broken = measured & (prev >= 0) & (distance > np.minimum(.75+1.6*elapsed, 2.2*elapsed))
    # A contiguous run of six completely missing readings (one second)
    # gives no evidence that the measured object is the same at both ends.
    broken |= elapsed > 6
    a = np.maximum(0, left+1)
    b = np.minimum(n, right)

    def count(condition):
        prefix = np.vstack([np.zeros((1, 2), np.int32), np.cumsum(condition, axis=0)])
        return prefix[b, end]-prefix[a, end]

    return (count(measured) >= .72*(b-a)) & ((b-a) >= 4) & (count(broken) == 0)


def _camera_hold(track, obs, group, left, right, t, j, end, dense):
    """Check a measured stationary silhouette between a camera foot and a dot.

    Edge cameras can lose the body while the same dark HUD triangle stays
    visible. Require the exact projected foot on one side, a strong isolated
    primary on the other, and repeated independent raw centres inside the
    interval. Every returned row still has its own full shape measurement.
    """
    ok = np.zeros(len(t), bool)
    n = len(track.pts)
    a, b = np.clip(left, 0, n-1), np.clip(right, 0, n-1)
    ca = track.source[a, j] == CAMERA
    cb = track.source[b, j] == CAMERA
    candidate = (dense & (left >= 0) & (right < n) & (group[a] == group[b])
                 & (b-a >= 12) & (b-a <= 120) & (ca != cb))
    if not candidate.any():
        return ok
    intervals = np.column_stack((a, b, j, end))
    for start, stop, slot, goal in np.unique(intervals[candidate], axis=0):
        cam, dot = start, stop
        if track.source[cam, slot] != CAMERA:
            cam, dot = dot, cam
        if track.source[dot, slot] != RADAR or track.sigma[cam, slot] > 10:
            continue
        pose = track.pose(cam)
        if not (pose[3] < 1. and track.flags[cam] & CAMERA_OK):
            continue
        z = track.xy[cam, slot]
        body = obs.bodies[cam]
        feet = ground(body[:, :2], pose)
        gap = np.linalg.norm(feet-z, axis=1)
        if not ((gap < .20) & (body[:, 3] >= .68)).any():
            continue
        if ((gap <= 2.1) & (body[:, 3] > .3)).sum() != 1:
            continue
        raw = obs.radar[dot]
        dz = np.linalg.norm((raw[:, :2]-ORIGIN)*SCALE-track.xy[dot, slot], axis=1)
        if ((dz < .80) & (raw[:, 3] >= 150) & (raw[:, 2] < 48) & (raw[:, 4] < 48)).sum() != 1:
            continue
        if ((dz < 2.1) & (raw[:, 2:5].max(1) >= 80)).sum() != 1:
            continue
        span = np.arange(start, stop+1)
        m = obs.keeper_marks[span, goal]
        strong = (m[:, 2] == 3) & (m[:, 3] >= 238) & (m[:, 4] <= 12)
        if not (strong[0] and strong[-1] and strong.mean() >= .85):
            continue
        measured = span[strong]
        xy = (m[strong, :2]-ORIGIN)*SCALE
        endpoints = track.xy[[start, stop], slot]
        if np.max(_distance(xy, endpoints[None])) > 1.8:
            continue
        # A fixed synthetic peak gives no evidence that the object moved.
        if (np.ptp(xy, axis=0) < .5).all():
            continue
        raw = obs.radar[measured]
        d = _distance(xy, (raw[:, :, :2]-ORIGIN)*SCALE)
        if ((d <= 2.1) & ((raw[:, :, 2] >= 64) | (raw[:, :, 4] >= 60))).any():
            continue
        rival = (d > 1.35) & (d <= 3.5) & (raw[:, :, 3] >= 120)
        if rival.any():
            continue
        close = ((d <= .90) & (raw[:, :, 3] >= 95) & (raw[:, :, 2] < 40)
                 & (raw[:, :, 4] < 32))
        close[[0, -1]] = False
        at = measured[close.sum(1) == 1]
        if len(at) < 3 or at[-1]-at[0] < 6 or not (raw[close, 3] >= 140).any():
            continue
        regular = track.supported[measured]
        regular[:, slot] = False
        if ((_distance(xy, track.xy[measured]) <= 2.1) & regular).any():
            continue
        ok |= candidate & (a == start) & (b == stop) & (j == slot) & (end == goal)
    return ok


def _continuity(track, obs, cut, t, j, end, xy, paired, confirmed):
    """Reserve every supported position. Only undisputed anchors can confirm."""
    n = len(track.pts)
    support = track.supported[:, :22]
    group = np.cumsum(cut)
    ticks = np.arange(n, dtype=np.int32)[:, None]
    before = np.maximum.accumulate(np.where(support, ticks, -1), axis=0)
    after = np.minimum.accumulate(np.where(support, ticks, n)[::-1], axis=0)[::-1]
    valid = np.ones(len(t), bool)
    for table, step in ((before, -1), (after, 1)):
        at = table[t, j]
        gap = abs(t-at)
        a = np.clip(at, 0, n-1)
        same = (at >= 0) & (at < n) & (group[t] == group[a])
        distance = np.linalg.norm(xy-track.xy[a, j], axis=1)
        valid &= ~same | (distance <= np.minimum(.75+1.6*gap, 2.2*gap))
        neighbour = t+step
        local = (_distance(xy, track.xy[neighbour, :22]) < 2.1) & support[neighbour]
        local[np.arange(len(t)), j] = False
        valid &= ~local.any(1)
    clean = ((track.disputes[:, None] >> np.arange(22, dtype=np.uint32)) & 1) == 0
    direct = track.direct[:, :22] & clean
    left = np.maximum.accumulate(np.where(direct, ticks, -1), axis=0)
    right = np.minimum.accumulate(np.where(direct, ticks, n)[::-1], axis=0)[::-1]
    both = np.ones(len(t), bool)
    short = np.zeros(len(t), bool)
    flanks = []
    for table in (left, right):
        at = table[t, j]
        a = np.clip(at, 0, n-1)
        gap = abs(at-t)
        here = (at >= 0) & (at < n) & (group[t] == group[a]) & (gap <= 90)
        z = track.xy[a, j]
        dist = np.linalg.norm(z-xy, axis=1)
        near = here & (dist <= np.minimum(8., .8+1.6*gap))
        raw = obs.radar[a]
        d = _distance(z, (raw[:, :, :2]-ORIGIN)*SCALE)
        own = np.where(j[:, None] < 11, raw[:, :, 2], raw[:, :, 3])
        other = np.where(j[:, None] < 11, raw[:, :, 3], raw[:, :, 2])
        isolated = ((d < 1.6) & (own >= 140) & (other < 64) & (raw[:, :, 4] < 65)).sum(1) == 1
        isolated &= ~((d <= 2.1) & ((other >= 85) | (raw[:, :, 4] >= 85))).any(1)
        both &= near & isolated
        short |= near & isolated & (gap <= 60) & (dist < 6.)
        flanks.append((z, here & isolated & (gap <= 12), dist))
    # A stationary pair of independent flanks on either side of a short
    # hole can expose a false ring shoulder. A new measurement well away
    # from both would imply an unsupported out-and-back excursion.
    (a, early, prior), (b, late, after) = flanks
    stationary = early & late & (np.linalg.norm(a-b, axis=1) <= 2.1)
    valid &= ~stationary | (np.minimum(prior, after) <= 2.1)
    # The unpaired measurement requires both independent flanks and
    # a dense sequence of the same silhouette across the interval.
    marks = obs.keeper_marks
    kind = 3 if obs.meta.get("keeper_marks", {}).get("aperture") == EXTENDED else 4
    dense = _dense_path(marks, left[t, j], right[t, j], end, kind)
    strong = (marks[t, end, 2] == kind) & (marks[t, end, 3] >= 238) & (marks[t, end, 4] <= 12)
    ordinary = confirmed & ((paired & short) | (both & dense & strong))
    if kind == 3:
        # This supplementary proof cannot relax any conflict veto.
        check = ~ordinary & valid & strong & ~paired & dense
        ordinary |= _camera_hold(track, obs, group, left[t, j], right[t, j], t, j, end, check)
    return valid & ordinary


def _positions(track, obs, appearance, t, end, side, mark, cut):
    """One anonymous vacancy. A camera measurement has priority everywhere."""
    support = track.supported[:, :22]
    missing = track.source[t, :22] == ABSENT
    j = missing.argmax(1)
    xy, paired, clear = _primary(obs, t, side, mark)
    accept = ((missing.sum(1) == 1) & (j//11 == side)
              & (((track.disputes[t] >> j) & 1) == 0) & clear)
    clean, confirmed = _confirmed(obs, cut, t, end, side, xy, paired, clear)
    accept &= clean
    ball_close = np.linalg.norm(xy-track.xy[t, 22], axis=1) < 2.1
    accept &= ~(track.supported[t, 22] & ball_close)
    pose = track.pose(t)
    good = ((pose[:, 3] < 1.45) & np.isfinite(pose).all(1) & ((track.flags[t] & CAMERA_OK) != 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        screen = project(xy, np.zeros(len(t)), pose)
    outside = ((screen[:, 0] < -35) | (screen[:, 0] > 995)
               | (screen[:, 1] < -28) | (screen[:, 1] > 570))
    accept &= good & outside & np.isfinite(screen).all(1)
    feet = ground(obs.bodies[t, :, :2], pose[:, None])
    accept &= ~((_distance(xy, feet) <= 2.1) & (obs.bodies[t, :, 3] > .3)).any(1)
    own = np.arange(22)[None]//11 == side[:, None]
    players = track.xy[t, :22]
    deep = np.where(end[:, None] == 0, players[:, :, 0], 105.-players[:, :, 0]) <= 21.
    deep &= abs(players[:, :, 1]-34.) <= 14.
    near = np.minimum(_distance(xy, players), _distance(mark, players)) <= 2.1
    accept &= ~(((deep & own) | near) & support[t]).any(1)
    if appearance is not None and appearance.withheld is not None:
        accept &= ~appearance.withheld[t, j]
    if appearance is not None and appearance.objections is not None:
        ticks, positions, _ = appearance.objections
        for i in np.where(accept & np.isin(t, ticks))[0]:
            if np.any(np.linalg.norm(positions[ticks == t[i]]-xy[i], axis=1) <= 2.1):
                accept[i] = False
    rows = np.flatnonzero(accept)
    t, j, xy = t[rows], j[rows], xy[rows]
    valid = _continuity(track, obs, cut, t, j, end[rows], xy, paired[rows], confirmed[rows])
    t, j, xy = t[valid], j[valid], xy[valid]
    unique = np.bincount(t, minlength=len(track.pts))[t] == 1
    tentative = np.full_like(track.xy[:, :22], np.nan)
    tentative[t, j] = xy
    for step in (-1, 1):
        edge = np.linalg.norm(xy-tentative[t+step, j], axis=1)
        unique &= ~np.isfinite(edge) | (edge <= 2.2)
    return t[unique], j[unique], xy[unique]


def _independent(obs, version):
    """Keep the original reader's geometry, flanks and decisions intact."""
    if version != EXTENDED:
        yield obs
        return
    m = obs.keeper_marks
    x = m[:, :, 0]
    extra = (m[:, :, 2] == 3) | ((x > 46) & (x < 176))
    for selector, aperture in ((~extra, VERSION), (extra, EXTENDED)):
        data = copy(obs)
        data.meta = {**obs.meta, "keeper_marks": {"aperture": aperture}}
        data.keeper_marks = np.where(selector[:, :, None], m, 0)
        yield data


def recover(track, obs, appearance):
    """Run after display references. A new measurement cannot seed any other."""
    version = obs.meta.get("keeper_marks", {}).get("aperture")
    if getattr(obs, "keeper_marks", None) is None or version not in (VERSION, EXTENDED):
        return 0
    raw = copy(track)
    raw.meta = track.meta.copy()
    raw.camera = pitch.raw_camera(track)
    raw.xy = pitch.raw_xy(track, track.xy).copy()
    raw.meta.pop("pitch_metric", None)
    raw.meta.pop("pitch_layout", None)
    raw.source = track.source.copy()
    grey = raw.source == REFERENCE
    raw.source[grey] = ABSENT
    raw.xy[grey] = np.nan
    good, cut = _exposures(raw, obs)
    accepted = []
    for source in _independent(obs, version):
        t, end, side, xy = _proof(raw, source, good, cut)
        if not len(t):
            continue
        t, j, xy = _positions(raw, source, appearance, t, end, side, xy, cut)
        if accepted:
            reserved = np.zeros(len(track.pts), bool)
            reserved[accepted[0][0]] = True
            spare = ~(reserved[t-1] | reserved[t] | reserved[t+1])
            t, j, xy = t[spare], j[spare], xy[spare]
        if len(t):
            accepted.append((t, j, xy))
    if not accepted:
        return 0
    t, j, xy = (np.concatenate(part) for part in zip(*accepted, strict=True))
    # Convert only the newly measured centres. Prior camera and pitch
    # calibration, ball, references, and all other slots remain unchanged.
    measured = pitch._transform(track, xy, t, False)
    track.xy[t, j] = measured
    track.source[t, j] = RADAR
    track.sigma[t, j] = 20
    np.bitwise_or.at(track.disputes, t, (1 << j).astype(np.uint32))
    for slot in np.unique(j):
        ticks = np.zeros(len(track.pts), bool)
        ticks[t[j == slot]] = True
        for a, b in runs(ticks):
            track.repairs.append([int(slot), int(a), int(b), -1, -1, GOAL_MARKER])
    return len(t)
