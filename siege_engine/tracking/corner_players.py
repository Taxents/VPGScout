"""Recognise incompatible completeness claims during a measured corner.

An unoccupied kick site and a separately observed player there rule out
complete coverage. An official, a supporter or a loose controller pointer
cannot supply the missing player. Preserve all prior measurements even
when the contradiction cannot be resolved to a particular slot.
"""
from __future__ import annotations

from copy import copy
import numpy as np

from . import corner_sites, pitch
from .ball import ground
from .keepers import orientation
from .registration import trusted_radar
from .smoother import runs
from .timeline import CAMERA, CAMERA_OK, CORNER_FOOT, PHASE, REFERENCE


def _sequences(points, ticks, teams, group):
    dt = np.diff(ticks)
    d = np.linalg.norm(np.diff(points, axis=0), axis=1)
    broken = ((dt > 4) | (d > np.minimum(2.1*dt, .7+1.4*dt))
              | (teams[1:] != teams[:-1]) | (group[1:] != group[:-1]))
    return np.split(np.arange(len(ticks)), np.flatnonzero(broken)+1)


def _verified_camera(raw, obs, tick, feet):
    """Check that the other measurements came from this exposure and pose."""
    bodies = obs.bodies[tick, :, 3] > .55
    # Ground coordinates of an assigned camera foot survive only the
    # millimetre storage rounding. Enforce one-to-one correspondences here.
    valid = np.zeros(len(tick), bool)
    for start in range(0, len(tick), 128):
        span = slice(start, start+128)
        t = tick[span]
        delta = raw.xy[t, :22, None]-feet[span, None]
        match = (np.sum(delta*delta, axis=3) < .02**2) & bodies[span, None]
        match &= raw.source[t, :22, None] == CAMERA
        dispute = (raw.disputes[t, None] >> np.arange(22, dtype=np.uint32)) & 1
        match &= dispute[:, :, None] == 0
        exact = match & (match.sum(1, keepdims=True) == 1) & (match.sum(2, keepdims=True) == 1)
        valid[span] = exact.sum((1, 2)) >= 3
    return valid


def _observed(raw, obs, appearance, direction, row):
    a, b, _, x, y = row
    tick = np.arange(a, b+1)
    camera = raw.pose(tick)
    good = ((raw.flags[tick] & CAMERA_OK != 0) & (raw.flags[tick] & PHASE == 0)
            & (raw.pts[tick] == obs.pts[2::5][tick]) & obs.live[tick]
            & (camera[:, 3] < 1.35) & (direction[tick] >= 0))
    for first, _, last in raw.meta.get("formation_resets", ()):
        good &= (tick < first) | (tick >= last)
    for first, last in raw.meta.get("misregistered_hud", ()):
        good &= (tick < first) | (tick >= last)
    attacking = (direction[tick] ^ (x < 52.5))[:, None]
    body = obs.bodies[tick]
    feet = ground(body[:, :, :2], camera[:, None])
    good &= _verified_camera(raw, obs, tick, feet)
    distance = np.linalg.norm(feet-[x, y], axis=2)
    side = appearance.side[tick]
    colour = appearance.outfield[tick]
    indicator = obs.markers[tick]
    offset = body[:, :, 1]-body[:, :, 2]-indicator[:, :, 1]
    marked = ((indicator[:, :, 3] >= .67) & (indicator[:, :, 2] >= 1)
              & (indicator[:, :, 2] <= 14) & (abs(indicator[:, :, 0]-body[:, :, 0]) <= 10.)
              & (offset >= 3.) & (offset <= 24.))
    controlled = marked & (side == attacking)
    shirt = colour == attacking
    clear = (((side < 0) | (side == attacking)) & ((colour < 0) | shirt))
    eligible = (good[:, None] & (distance < 4.8) & (body[:, :, 1] > 25)
                & (body[:, :, 0] > 12) & (body[:, :, 0] < 948)
                & (body[:, :, 1] < 502) & (body[:, :, 2] >= 20)
                & (body[:, :, 3] > .31) & clear & (shirt | controlled))
    # Prefer the full body to a second, clipped torso. Two different
    # eligible players near the corner make the observed actor ambiguous.
    score = np.where(eligible, body[:, :, 3]+.25*controlled, -1.)
    i = np.arange(len(tick))
    j = score.argmax(1)
    selected = eligible[i, j]
    rivals = eligible.copy()
    rivals[i, j] = False
    pixels = abs(body[:, :, 0]-body[i, j, 0, None])
    selected &= ~(rivals & ((pixels > 8) | (body[:, :, 3] > .5))).any(1)
    if appearance.objections is not None:
        times, positions, _ = appearance.objections
        for k in np.flatnonzero(selected & np.isin(tick, times)):
            if np.any(np.linalg.norm(positions[times == tick[k]]-feet[k, j[k]], axis=1) < 2.1):
                selected[k] = False
    rows = np.flatnonzero(selected)
    j = j[rows]
    t = tick[rows]
    positions = feet[rows, j]
    s = attacking[rows, 0]
    q = body[rows, j, 3]
    kit = shirt[rows, j]
    marker = controlled[rows, j]
    strict = appearance.certain[t, j]
    group = np.cumsum(~good)[rows]
    for part in _sequences(positions, t, s, group):
        if len(part) < 4:
            continue
        # A controlled player, several distinct full shirts, or a longer
        # series of exact colour matches in a clipped camera crop.
        shown = (q[part] > .55) & (marker[part] | strict[part])
        team = (marker[part] & kit[part]).sum() >= 2
        shirted = (strict[part] & (q[part] > .55)).sum() >= 4
        clipped = (len(part) >= 9 and strict[part].sum() >= .85*len(part)
                   and t[part[-1]]-t[part[0]] >= 12
                   and distance[rows[part], j[part]].max() < 3.8)
        if not (team or shirted or clipped):
            continue
        # A shirt alone may expose a contradiction. An added foot also
        # needs the same measured controller during the run to the ball.
        codes = np.where(marker[part], indicator[rows[part], j[part], 2], 0)
        pointed = any(c > 0 and np.count_nonzero(codes == c) >= 3 for c in codes[-4:])
        yield t[part], j[part], positions[part], s[part], shown & pointed


def _cross_check(track, t, pos, site):
    """Keep the original observations. Do not select a slot to sacrifice."""
    supported = track.identity_supported[t, :22]
    distance = np.linalg.norm(track.xy[t, :22]-site, axis=2)
    clearance = np.linalg.norm(track.xy[t, :22]-pos[:, None], axis=2)
    return (supported.all(1) & (distance.min(1) >= 9.)
            & (clearance.min(1) >= 6.))


def _evidence(track, obs, appearance):
    corners = corner_sites.holds(track)
    if (not corners or appearance is None or appearance.outfield is None
            or obs.markers is None):
        return None, [], []
    raw = copy(track)
    raw.meta = track.meta.copy()
    raw.camera = pitch.raw_camera(track)
    raw.xy = pitch.raw_xy(track, track.xy)
    # Timeline.pose applies the metric axes to both yaw tangents. The
    # camera above has already been returned to the sensor metre grid.
    raw.meta.pop("pitch_metric", None)
    raw.meta.pop("pitch_layout", None)
    direction = orientation(raw, trusted_radar(raw, obs.radar))
    conflicts = []
    observed = []
    for row in corners:
        a, b, release, x, y = row
        for t, j, positions, team, strong in _observed(raw, obs, appearance, direction, row):
            seal = _cross_check(raw, t, positions, (x, y))
            observed.append((row, t, j, positions, team, strong, seal))
            hit = np.zeros(b-a+1, bool)
            hit[t[seal]-a] = True
            for first, stop in runs(hit):
                conflicts.append([a, b, release, int(a+first), int(a+stop-1)])
    return raw, conflicts, observed


def _return(raw, obs, app, row, end_point, side):
    """Two independent camera feet on one slot as the corner taker returns."""
    _, b, release, *_ = row
    stop = min(release+4, b+7, len(raw.pts))
    later = np.arange(b+1, stop)
    if len(later) < 2:
        return None
    good = ((raw.flags[later] & CAMERA_OK != 0) & (raw.flags[later] & PHASE == 0)
            & (raw.pts[later] == obs.pts[2::5][later]) & obs.live[later]
            & (raw.camera[later, 3] < 1.35))
    for first, last in raw.meta.get("misregistered_hud", ()):
        good &= (later < first) | (later >= last)
    for first, _, last in raw.meta.get("formation_resets", ()):
        good &= (later < first) | (later >= last)
    good &= ~(np.maximum.accumulate(raw.boundaries[later] | raw.blocked[later]))
    seen = (raw.source[later, :22] == CAMERA)
    close = np.linalg.norm(raw.xy[later, :22]-end_point, axis=2) < 2.4
    tracked = seen & close & good[:, None]
    slots = np.flatnonzero(tracked.any(0))
    if len(slots) != 1 or slots[0]//11 != side:
        return None
    slot = int(slots[0])
    measured = tracked[:, slot] & (((raw.disputes[later] >> slot) & 1) == 0)
    feet = ground(obs.bodies[later, :, :2], raw.pose(later)[:, None])
    same = np.linalg.norm(feet-raw.xy[later, slot, None], axis=2) < .02
    same &= (app.side[later] == side) | (app.outfield[later] == side)
    same &= (app.side[later] < 0) | (app.side[later] == side)
    same &= (app.outfield[later] < 0) | (app.outfield[later] == side)
    same &= (obs.bodies[later, :, 3] > .55)
    valid = measured & (same.sum(1) == 1)
    if not (valid[1:] & valid[:-1]).any():
        return None
    return slot


def _measured(raw, obs, app, row, t, j, points, team, strong):
    """A full boot and a visible run-up are required for an actual insertion."""
    if len(t) < 5 or t[-1]+1 < row[1] or not strong[-1]:
        return
    approach = np.linalg.norm(points-row[3:], axis=1)
    if (approach[-1] > 2.2 or np.median(approach[:-3]) < approach[-1]+.65
            or np.linalg.norm(points[-1]-points[0]) < 1.):
        return
    side = int(team[0])
    slot = _return(raw, obs, app, row, points[-1], side)
    if slot is None:
        return
    support = raw.supported[:, :22]
    group = slice(11*side, 11*side+11)
    free = ((raw.source[t, slot] == REFERENCE) & (support[t, group].sum(1) == 10)
            & (((raw.disputes[t] >> slot) & 1) == 0))
    limit = np.linalg.norm(raw.xy[t, :22]-points[:, None], axis=2)
    free &= ~((limit < 3.) & support[t]).any(1)
    valid = free & strong & (obs.bodies[t, j, 2] >= 22)
    valid &= ((points >= [-2.5, -3.2]) & (points <= [107.5, 71.2])).all(1)
    if app.withheld is not None:
        valid &= ~app.withheld[t, slot]
    # Every old support and all physical seams remain fixed. A candidate
    # which cannot be reached from either neighbour is ignored.
    n = len(raw.pts)
    index = np.arange(n)
    shot = np.cumsum(raw.boundaries)
    prior = np.maximum.accumulate(np.where(support[:, slot], index, -1))
    after = np.minimum.accumulate(np.where(support[:, slot], index, n)[::-1])[::-1]
    for table in (prior, after):
        at = table[t]
        near = np.clip(at, 0, n-1)
        same = (at >= 0) & (at < n) & (shot[near] == shot[t])
        gap = abs(t-at)
        distance = np.linalg.norm(raw.xy[near, slot]-points, axis=1)
        valid &= ~same | (distance <= np.minimum(.75+1.6*gap, 2.2*gap))
    for on in np.split(np.flatnonzero(valid), np.flatnonzero(np.diff(t[valid]) > 4)+1):
        if len(on) >= 3:
            yield slot, t[on], points[on], j[on]


def candidates(track, obs, appearance):
    raw, conflicts, rows = _evidence(track, obs, appearance)
    offered = []
    for row, t, j, pos, team, high, _ in rows:
        for addition in _measured(raw, obs, appearance, row, t, j, pos, team, high):
            offered.append((row, *addition))
    return conflicts, offered


def audit(track, obs, appearance):
    """Admit qualifying camera measurements only into vacant display slots."""
    conflicts, offered = candidates(track, obs, appearance)
    if conflicts:
        track.meta["corner_conflicts"] = conflicts
    added = 0
    for _, slot, ticks, points, _ in offered:
        track.xy[ticks, slot] = pitch._transform(track, points, ticks, False)
        track.source[ticks, slot] = CAMERA
        track.sigma[ticks, slot] = 22
        track.disputes[ticks] |= np.uint32(1 << slot)
        for group in np.split(ticks, np.flatnonzero(np.diff(ticks) != 1)+1):
            track.repairs.append([slot, int(group[0]), int(group[-1]+1), -1, -1, CORNER_FOOT])
        added += len(ticks)
    return added
