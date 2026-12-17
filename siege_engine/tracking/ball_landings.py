"""Cross-check an imaged flight against two contacts and a landing reticle.

The projected yellow + in FC Clubs can outlast an intended pass or disappear
before a header. It is a forecast, never the ball. Require separate observed
anchors at both ends. Fit centre bearings, check that the resulting arc would
reach the same patch of turf, then test the intervening 30 Hz exposures.
An accepted sample must itself contain a measured ball on the selected ray.
Only anonymous, disputed estimates may leave this module.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .ball import BALL_BIT, N_IMAGE, camera_origin, ground, in_bounds, lift
from .ball_flight import _basis, _checks, _clock_and_pose, project
from .ball_motion import _distance
from .smoother import commit, runs
from .timeline import AIR, CAMERA_OK


@dataclass(slots=True)
class Site:
    first: int
    last: int
    point: np.ndarray


@dataclass(slots=True)
class Anchor:
    tick: int
    ray: int
    xy: np.ndarray
    z: float
    radar: bool


@dataclass(slots=True)
class Arc:
    rows: np.ndarray
    span: float
    fit: np.ndarray
    path: np.ndarray
    sigma: np.ndarray
    cost: float


@dataclass(slots=True)
class Segment:
    arc: Arc
    measured: np.ndarray
    xyz: np.ndarray
    rays: np.ndarray


def _sites(track, obs, c, pose, valid):
    marks = obs.landing_marks
    visible = marks[:, :, 2] >= .86
    t = np.flatnonzero(valid & (visible.sum(1) == 1))
    if len(t) < 3:
        return
    selected = marks[t, visible[t].argmax(1)]
    xy = ground(selected[:, :2], pose[t])
    split = ((np.diff(t) > 3) | (_distance(np.diff(xy, axis=0)) > 1.5)
             | (np.diff(c.group[t]) != 0))
    for ix in np.split(np.arange(len(t)), np.flatnonzero(split) + 1):
        if len(ix) < 3 or not 2 <= t[ix[-1]] - t[ix[0]] <= 25:
            continue
        point = np.median(xy[ix], axis=0)
        # A screen-fixed controller or score graphic would move on the
        # ground. Require a moving camera and a stationary projected site.
        if (in_bounds(point) and np.ptp(selected[ix, :2], axis=0).max() > 5.
                and _distance(xy[ix] - point).max() < 1.2):
            yield Site(int(t[ix[0]]), int(t[ix[-1]]), point)


def _ordered(obs, c, times, eligible):
    """Select moving bearings with phases -2 and +2. Keep -1 and +1 unseen."""
    centres = obs.ball[2::5, :, :2]
    strength = .72 * c.confidence[:, :N_IMAGE] + .14 * (c.native[:, :, 0] + c.native[:, :, 3])
    possible = (eligible[:, None] & (c.ray_q > 0) & (c.frozen < 4)
                & (c.confidence[:, :N_IMAGE] > .52) & (strength > .4))
    dt = np.diff(times)
    adjacent = (c.group[1:] == c.group[:-1]) & (dt > .1) & (dt < .245)
    t, j, k = np.nonzero(possible[:-1, :, None] & possible[1:, None] & adjacent[:, None, None])
    start = centres[t, j]
    delta = centres[t+1, k] - start
    length = _distance(delta)
    world = _distance(c.ray_world[t+1, k] - c.ray_world[t, j]) / dt[t]
    take = (length > 2.2) & (length < 145.) & (world > 1.5) & (world < 40.)
    t, j, k = t[take], j[take], k[take]
    start, delta, length = start[take], delta[take], length[take]
    q = 5 * t[:, None] + 2 + np.array([0, 2, 3, 5])
    pts = obs.pts[q]
    missing = np.iinfo(np.int64).min
    valid = (pts != missing).all(1)
    pts = np.where(valid[:, None], pts, 0)
    valid &= (np.diff(pts, axis=1) > 0).all(1)
    u = (pts[:, 1:3] - pts[:, :1]) / np.maximum(pts[:, -1:] - pts[:, :1], 1)
    valid &= (abs(u - np.array([.4, .6])) < .12).all(1)
    expected = start[:, None] + delta[:, None] * u[:, :, None]
    bank = obs.ball[q[:, 1:3]]
    residual = _distance(bank[:, :, :, :2] - expected[:, :, None])
    cost = np.where(bank[:, :, :, 2] > .48, residual, np.inf)
    best = cost.argmin(2)
    ix = np.arange(len(t))[:, None], np.arange(2), best
    valid &= (cost[ix] < np.clip(.16 * length[:, None], 2., 5.)).all(1)
    step = bank[ix][:, 1, :2] - bank[ix][:, 0, :2]
    valid &= (step * delta).sum(1) > -.5 * length
    after = np.zeros_like(possible)
    before = np.zeros_like(possible)
    after[t[valid], j[valid]] = True
    before[t[valid] + 1, k[valid]] = True
    through = before & after
    return through, np.where(through, strength, 0.).argmax(1)


def _anchors(obs, c, pose, t):
    """Physical endpoint witnesses, with no identity or outcome information."""
    answer = defaultdict(list)
    peaks = obs.ball[t * 5 + 2]
    bodies = obs.bodies[t]
    neighbours = (c.native[t, :, 0] > .34) | (c.native[t, :, 3] > .34)
    visible = (neighbours & (c.ray_q[t] > 0) & (c.frozen[t] < 4) & (peaks[:, :, 2] > .23))
    reliable = (c.quality[t, N_IMAGE:] > .71) & (c.conflict[t] < .42)
    pairs = (visible[:, None] & reliable[:, :, None] & (c.error[t] < .95)
             & (c.height[t] > -.4) & (c.height[t] < 3.05))
    for r, k, j in zip(*np.nonzero(pairs), strict=True):
        i = t[r]
        answer[i].append(Anchor(int(i), int(j), c.xy[i, N_IMAGE+k],
                                max(.1, float(c.height[i, k, j])), True))

    # A body anchor needs agreement between apparent contact height on
    # the measured silhouette and the perspective lift through its foot.
    strong = (bodies[:, :, 3] > .49) & (bodies[:, :, 2] > 16.)
    dx = abs(peaks[:, :, None, 0] - bodies[:, None, :, 0])
    dy = bodies[:, None, :, 1] - peaks[:, :, None, 1]
    h = bodies[:, None, :, 2]
    contact = ((visible & (peaks[:, :, 2] > .46))[:, :, None] & strong[:, None]
               & (dx < .39 * h + 3.) & (dy > -.17 * h) & (dy < 1.65 * h)
               & ((dy < .26 * h) | (dy > .67 * h)))
    r, j, body = np.nonzero(contact)
    if not len(r):
        return answer
    rows = t[r]
    feet = ground(bodies[r, body, :2], pose[rows])
    high = dy[r, j, body] > .67 * bodies[r, body, 2]
    z, error = lift(c.ray_world[rows, j], pose[rows], feet)
    take = ((error < .85) & in_bounds(feet) & np.where(
        high, (z > 1.10) & (z < 3.0), (z > -.48) & (z < .64)))
    for k in np.flatnonzero(take):
        i, ray, xy = int(rows[k]), int(j[k]), feet[k]
        if any(a.radar and a.ray == ray and _distance(a.xy - xy) < 1.75 for a in answer[i]):
            continue
        answer[i].append(Anchor(i, ray, xy, max(.11, float(z[k])), False))
    return answer


def _unbroken(obs, c, anchors):
    """Reject bodies crossed by a ball with uninterrupted optical motion.

    The display can repeat a frame and a fast pan can almost halve apparent
    pixel speed. Test progress along each side separately. A common direction
    through the silhouette is stronger contrary evidence than a speed change.
    """
    t = np.array([a.tick for a in anchors])
    j = np.array([a.ray for a in anchors])
    if not len(t):
        return np.zeros(0, bool)
    m = np.arange(-4, 5)
    q = 5 * t[:, None] + 2 + m
    inside = (q >= 0) & (q < len(obs.pts))
    q = q.clip(0, len(obs.pts) - 1)
    data = obs.ball[q]
    pts = obs.pts[q]
    valid = inside & (c.group[q // 5] == c.group[t, None]) & (pts != np.iinfo(np.int64).min)
    start, end = data[:, 0], data[:, 8]
    centre = obs.ball[5 * t + 2, j, :2]
    first = centre[:, None] - start[:, :, :2]
    last = end[:, :, :2] - centre[:, None]
    left, right = _distance(first), _distance(last)
    aligned = ((first[:, :, None] * last[:, None]).sum(3)
               > .95 * left[:, :, None] * right[:, None])
    a = (left > 7.) & (left < 100.) & (start[:, :, 2] > .60)
    b = (right > 7.) & (right < 100.) & (end[:, :, 2] > .60)
    take = (a[:, :, None] & b[:, None] & aligned & valid[:, 0, None, None] & valid[:, 8, None, None]
            & (left[:, :, None] < 4.5 * right[:, None]) & (right[:, None] < 4.5 * left[:, :, None]))
    p, before, after = np.nonzero(take)
    rejected = np.zeros(len(t), bool)
    if not len(p):
        return rejected
    consistent = np.ones(len(p), bool)
    for side in (-1, 1):
        ray = -first[p, before] if side < 0 else last[p, after]
        delta = np.arange(1, 5)
        ids = 4 + side * delta
        peaks = data[p[:, None], ids]
        vector = peaks[:, :, :, :2] - centre[p, None, None]
        length = _distance(ray)
        axis = ray / length[:, None]
        along = (vector * axis[:, None, None]).sum(3)
        normal = abs(vector[:, :, :, 0] * axis[:, None, None, 1]
                     - vector[:, :, :, 1] * axis[:, None, None, 0])
        distance = along - length[:, None, None] * delta[None, :, None] / 4.
        observed = ((normal < 3.8) & (abs(distance) < 3. + .24 * length[:, None, None])
                    & (peaks[:, :, :, 2] > .56) & valid[p[:, None], ids, None])
        consistent &= observed.any(2).sum(1) >= 3
    rejected[p[consistent]] = True
    return rejected


def _fit(times, floor, slope, used, left, right):
    """Fit XYZ endpoints and midpoint curvature to independent bearing planes.

    For a measured ground intersection F, camera C and optical height H,
    the ball at height z lies on F + z*(C-F)/H. This gives two *linear*
    constraints for each exposure without assuming the ball is on the turf.
    The weak drag and gravity priors use the scale of measured Clubs flights.
    """
    span = times[-1] - times[0]
    basis = _basis((times - times[0]) / span)
    aperture = np.broadcast_to(np.eye(3)[:2], (used.sum(), 2, 3)).copy()
    aperture[:, :, 2] = -slope[used]
    planes = (basis[used, None, :, None] * aperture[:, :, None]).reshape(-1, 9)
    precision = np.tile([.5, .65], len(aperture))
    # Contact height and projection are related. Keep the centre-only
    # bearing in the fit, with wider tolerance than a simulator state.
    endpoints = np.r_[left.xy, left.z, right.xy, right.z]
    width = np.tile([.48, .48, .45], 2)
    travel = right.xy - left.xy
    length = _distance(travel)
    if not 6. < length < 36.5 * span:
        return
    direction = travel / length
    axes = np.array([[*direction, 0.], [-direction[1], direction[0], 0.], [0., 0., 1.]])
    drag = .035 * span
    prior = np.column_stack((drag * axes, -drag * axes, axes))
    prior[2, :6] = 0.
    expected = np.array([0., 0., 7.65 * span**2 / 8.])
    spread = np.array([.20 + .016 * span * length, .18 + .33 * span**2, .12 + .17 * span**2])
    matrix = np.vstack((planes / precision[:, None], np.eye(9)[:6] / width[:, None],
                        prior / spread[:, None]))
    rhs = np.r_[floor[used].ravel() / precision, endpoints / width, expected / spread]
    coefficients = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
    residual = matrix @ coefficients - rhs
    cost = float(residual @ residual)
    fit = coefficients.reshape(3, 3)
    path = basis @ fit
    g = 8. * fit[2, 2] / span**2
    if (cost > 1.6 * len(times) or not 4.8 < g < 12.5
            or not 3. < path[:, 2].max() < 14.5 or not in_bounds(path[:, :2]).all()
            or np.max(_distance(np.diff(path[:, :2], axis=0)) / np.diff(times)) > 36.5):
        return
    delta = (coefficients[:6] - endpoints).reshape(2, 3)
    if _distance(delta[:, :2]).max() > .92 or abs(delta[:, 2]).max() > .62:
        return
    # Uncertainty of horizontal displacement along the weakly observed
    # direction of each ray. A low residual alone cannot resolve depth.
    axis = slope / np.maximum(_distance(slope), .01)[:, None]
    derivative = (np.column_stack((axis, np.zeros(len(axis))))[:, None, :]
                  * basis[:, :, None]).reshape(-1, 9)
    covariance = np.linalg.inv(matrix.T @ matrix)
    sigma = ((derivative @ covariance * derivative).sum(1)).clip(0.)**.5
    if sigma.max() > 1.85:
        return
    return fit, path, sigma, cost


def _extrapolation(fit, span, site):
    """A heading can pre-empt the landing. Extrapolate only as a veto."""
    start, end, bend = fit[:, 2]
    delta = 4 * bend + end - start
    discriminant = delta**2 + 16 * bend * start
    if discriminant <= 0.:
        return
    impact = (delta + np.sqrt(discriminant)) / (8 * bend)
    if not -.04 <= (impact - 1.) * span <= .48:
        return
    projection = (_basis(np.array(impact)) @ fit)[:2]
    error = _distance(projection - site.point)
    if error < 2.1:
        return float(error)


def _flank_continues(track, obs, c, pose, times, arc):
    """Disprove a contact if the ball continues smoothly through a body."""
    first, last = arc.rows[[0, -1]]
    base = np.array([first, last])
    phase = np.arange(1, 8)
    q = base[:, None] * 5 + 2 + np.array([[-1], [1]]) * phase
    q = q.clip(0, len(obs.pts) - 1)
    left = ((q - 2) // 5).clip(0, len(times) - 1)
    right = (left + 1).clip(0, len(times) - 1)
    pts = obs.pts[q]
    same = ((pts != np.iinfo(np.int64).min) & (left < right)
            & (c.group[left] == c.group[base, None]) & (c.group[right] == c.group[base, None]))
    dt = np.where(same, pts, 0) - np.where(same, track.pts[base, None], 0)
    when = times[base, None] + dt * np.divide(*obs.meta["timebase"])
    alpha = (when - times[left]) / np.maximum(.05, times[right] - times[left])
    valid = same & (alpha >= -.05) & (alpha <= 1.05)
    camera = pose[left] + (pose[right] - pose[left]) * np.where(valid, alpha, 0.)[:, :, None]
    path = _basis(np.where(valid, (when - times[first]) / arc.span, 0.)) @ arc.fit
    with np.errstate(divide="ignore", invalid="ignore"):
        predicted = project(path[:, :, :2], path[:, :, 2], camera)
    peaks = obs.ball[q]
    close = _distance(peaks[:, :, :, :2] - predicted[:, :, None]) < 12.
    present = ((peaks[:, :, :, 2] > .50) & close).any(2) & valid
    return (present.sum(1) >= 4).any()


def _arc(track, obs, c, pose, times, held, ordered, best, site, left, right):
    a, b = left.tick, right.tick
    rows = np.arange(a, b + 1)
    rays = best[rows].copy()
    rays[[0, -1]] = left.ray, right.ray
    used = ordered[rows, rays]
    used[[0, -1]] = True
    if used.sum() < max(6, .52 * len(rows)):
        return
    clock = times[rows]
    span = clock[-1] - clock[0]
    if not .80 <= span <= 4.5 or (np.abs(np.diff(clock) - 1/6) > .065).any():
        return
    floor = c.ray_world[rows, rays]
    origin, top = camera_origin(pose[rows])
    slope = (origin - floor) / top[:, None]
    if not np.isfinite(slope).all():
        return
    result = _fit(clock, floor, slope, used, left, right)
    if result is None:
        return
    fit, path, sigma, cost = result
    offset = _extrapolation(fit, span, site)
    if offset is None:
        return
    z, error = lift(floor[used], pose[rows[used]], path[used, :2])
    pixels = obs.ball[5 * rows[used] + 2, rays[used], :2]
    predicted = project(path[used, :2], path[used, 2], pose[rows[used]])
    if (error.max() > 1.15 or abs(z - path[used, 2]).max() > .65
            or _distance(predicted - pixels).max() > 15.):
        return
    # The centre selection and fit above used no phase -1 or +1 ray.
    at, cameras, valid, observations = held
    u = (at[rows] - clock[0]) / span
    mask = valid[rows] & (u > 0) & (u < 1)
    matches, seen = _checks(_basis(u) @ fit, cameras[rows], observations[rows], mask)
    fraction = matches.sum() / max(1, seen.sum())
    if fraction < .64 or matches.any(1).mean() < .65:
        return
    score = cost + .5 * (offset / .8)**2 + 15. * (1. - fraction)
    arc = Arc(rows, span, fit, path, sigma, float(score))
    if not _flank_continues(track, obs, c, pose, times, arc):
        return arc


def _choose(obs, c, pose, times, arcs):
    """Retain measured centre rays with local temporal support and unique depth."""
    arcs.sort(key=lambda arc: arc.cost)
    best = arcs[0]
    rows = best.rows
    m = np.arange(-2, 3)
    q = 5 * rows[:, None] + m + 2
    pts = obs.pts[q]
    other = (rows[:, None] + np.sign(m)).clip(0, len(times) - 1)
    valid = ((pts != np.iinfo(np.int64).min) & (c.group[rows, None] == c.group[other]))
    dt = np.where(valid, pts, 0) - np.where(valid, pts[:, 2:3], 0)
    when = times[rows, None] + dt * np.divide(*obs.meta["timebase"])
    span = times[other] - times[rows, None]
    valid &= (m == 0) | (np.sign(span) == np.sign(m))
    alpha = (when - times[rows, None]) / np.where(valid & (m != 0), span, 1.)
    valid &= abs(alpha - abs(m) / 5.) < .12
    camera = pose[rows, None] + (pose[other] - pose[rows, None]) * np.where(valid, alpha, 0.)[:, :, None]
    u = (when - times[rows[0]]) / best.span
    valid &= (u >= 0) & (u <= 1)
    path = _basis(np.where(valid, u, .5)) @ best.fit
    with np.errstate(divide="ignore", invalid="ignore"):
        predicted = project(path[:, :, :2], path[:, :, 2], camera)
    peaks = obs.ball[q]
    distance = _distance(peaks[:, :, :, :2] - predicted[:, :, None])
    nearby = (peaks[:, :, :, 2] > .50) & (distance < 13.)
    choice = np.where(nearby, distance, np.inf).argmin(2)
    ix = np.arange(len(rows))[:, None], np.arange(5), choice
    measured = peaks[ix]
    delta = measured[:, :, :2] - predicted
    aligned = nearby[ix] & valid & (_distance(delta - delta[:, 2:3]) < 5.2)
    # The two held exposures must run forward through each measured
    # bearing. In a long pan the camera follows the apex, so a positional
    # residual alone can also accept a time-reversed image pair.
    motion = predicted[:, 3] - predicted[:, 1]
    observed = measured[:, 3, :2] - measured[:, 1, :2]
    length = _distance(motion)
    available = (nearby[ix][:, [1, 2, 3]] & valid[:, [1, 2, 3]]).all(1) & (length > 2.)
    along = (motion * observed).sum(1) / np.maximum(length, .01)
    forward = available & (along > .8)
    reverse = available & (along < -.8)
    if forward.sum() < 3 or reverse.sum() * 3 > forward.sum():
        return
    rays = choice[:, 2]
    selected = rows, rays
    support = (aligned[:, 2] & (aligned.sum(1) >= 3) & (aligned[:, [1, 3]].any(1))
               & (measured[:, 2, 2] > .54) & (c.frozen[selected] < 4) & (c.ray_q[selected] > .38))
    # Project onto the observed bearing. Never use a fitted XY on a row
    # without its own centre and agreeing time-offset measurements.
    floor = c.ray_world[selected]
    z, residual = lift(floor, pose[rows], best.path[:, :2])
    origin, top = camera_origin(pose[rows])
    xy = floor + (origin - floor) * (z / top)[:, None]
    support &= ((z > 1.) & (z < 14.5) & (abs(z - best.path[:, 2]) < .65)
                & (residual < 1.) & in_bounds(xy))
    support[reverse] = False
    support[[0, -1]] = False
    for other in arcs[1:]:
        if other.cost > best.cost + 8.:
            break
        overlap = np.intersect1d(rows, other.rows)
        a, b = overlap - rows[0], overlap - other.rows[0]
        support[a] &= _distance(best.path[a, :2] - other.path[b, :2]) <= 1.8
    if support.sum() >= max(4, .48 * (len(rows) - 2)):
        return Segment(best, support, np.column_stack((xy, z)), rays)


def _windows(site, others, through, c, ambiguous):
    """Find a moving image chain in the same take as a stationary site."""
    last = site.last
    t = np.arange(max(0, last - 23), min(len(through), last + 4))
    t = t[c.group[t] == c.group[last]]
    if len(t) < 7:
        return
    conflict = ambiguous[t].copy()
    for mark in others:
        if _distance(mark.point - site.point) > 2.:
            conflict |= (t >= mark.first) & (t <= mark.last)
    # A previous or competing mark may not be crossed, even if the
    # launch and reception pixels themselves are unambiguous.
    rejected = t[conflict]
    if len(rejected):
        t = t[(t > rejected[rejected < last].max(initial=-1))
              & (t < rejected[rejected >= last].min(initial=len(through)))]
        if len(t) < 7 or site.first < t[0]:
            return
    # The apex can pause in screen space as the camera catches up.
    # Join the search ranges across a brief pause without marking its
    # centre (or any gap) as an observed trajectory point.
    groups = []
    for i, j in runs(through[t]):
        if j - i < 2:
            continue
        if groups and i - groups[-1][1] <= 2:
            start, _, count = groups.pop()
            groups.append((start, j, count + j - i))
        else:
            groups.append((i, j, j - i))
    options = [(count, int(t[i])) for i, j, count in groups
               if count >= 4 and t[j-1] >= site.first - 2 and t[i] <= last - 2]
    if options:
        _, first = max(options)
        starts = t[(t >= first-5) & (t <= min(first, site.first+1))]
        ends = t[t >= last-1]
        return starts, ends


def proposals(track, obs, c):
    """Read only a bound marker bank with the correct presentation clock."""
    if getattr(obs, "landing_marks", None) is None:
        return
    obs._check_landing()
    if (obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])
            or len(obs.pts) != 5 * len(track.pts)):
        return
    pose = track.pose()
    valid = (track.live & ~track.blocked & ~track.ball_disputed & obs.live
             & ((track.flags & CAMERA_OK) != 0) & (pose[:, 3] < 1.7)
             & np.isfinite(pose).all(1) & (pose[:, 2] > 0)
             & (pose[:, 4] > 0) & (pose[:, 5] > 0)
             & (track.pts != np.iinfo(np.int64).min) & (track.pts == obs.pts[2::5]))
    for first, _, clear in track.meta.get("formation_resets", ()):
        valid[max(0, first-1):clear+1] = False
    sites = list(_sites(track, obs, c, pose, valid))
    if not sites:
        return
    local = np.zeros(len(valid), bool)
    for site in sites:
        local[max(0, site.last-23):site.last+4] = True
    times = track.time
    ordered, best = _ordered(obs, c, times, valid & local)
    through = ordered.any(1)
    anchors = _anchors(obs, c, pose, np.flatnonzero(local & valid))
    held = _clock_and_pose(track, obs, c.group)
    ambiguous = (obs.landing_marks[:, :, 2] >= .86).sum(1) > 1
    for site in sites:
        window = _windows(site, sites, through, c, ambiguous)
        if window is None:
            continue
        starts, ends = window
        left = [a for i in starts for a in anchors[i] if a.radar or not ordered[i, a.ray]]
        right = [a for i in ends for a in anchors[i] if (a.radar or not ordered[i, a.ray])
                 and _distance(a.xy - site.point) < 5.5]
        if not left or not right or len(left) * len(right) > 64:
            continue
        rejected = _unbroken(obs, c, left + right)
        right = [a for a, bad in zip(right, rejected[len(left):], strict=True) if a.radar or not bad]
        left = [a for a, bad in zip(left, rejected[:len(left)], strict=True) if a.radar or not bad]
        arcs = []
        for a in left:
            for b in right:
                if (b.tick - a.tick < 6 or not valid[a.tick:b.tick+1].all()
                        or obs.cut[a.tick+1:b.tick+1].any()):
                    continue
                arc = _arc(track, obs, c, pose, times, held, ordered, best, site, a, b)
                if arc is not None:
                    arcs.append(arc)
        if arcs:
            segment = _choose(obs, c, pose, times, arcs)
            if segment is not None:
                yield segment


def _compatible(c, flight, segment):
    """A strong incompatible footprint on this ray defeats the hypothesis."""
    arc, take = segment.arc, segment.measured
    rows = arc.rows[take]
    rays = segment.rays[take]
    point = segment.xyz[take]
    q = c.quality[rows, N_IMAGE:]
    reliable = ((q > .68) & (c.conflict[rows] < .45)
                & (c.error[rows, :, rays] < 1.65)
                & (c.height[rows, :, rays] > -.5) & (c.height[rows, :, rays] < 15.))
    if (reliable & (_distance(c.xy[rows, N_IMAGE:] - point[:, None, :2]) > 2.5)).any():
        return False
    # The putative contacts and even optically hidden interior positions
    # are part of the hypothesis. A crossing silhouette midway through a
    # separately observed flight is not a new launch.
    predicted = arc.path.copy()
    predicted[take] = point
    rows = arc.rows
    existing = flight.slot[rows] >= 0
    if (existing & ((_distance(flight.xy[rows] - predicted[:, :2]) > 2.3)
                    | (abs(flight.z[rows] - predicted[:, 2]) > .95))).any():
        return False
    return True


def recover(track, obs, c, flight):
    """Reserve verified airborne samples before apparent ground association."""
    for segment in proposals(track, obs, c):
        arc = segment.arc
        rows = arc.rows
        if track.supported[rows, 22].any() or not _compatible(c, flight, segment):
            continue
        # Keep independent high measurements in the original depth solver.
        take = segment.measured & (flight.slot[rows] < 0)
        if take.sum() < 4:
            continue
        for start, stop in runs(take):
            if stop - start < 3:
                continue
            xy = segment.xyz[start:stop, :2]
            sigma = np.maximum(2.7, 1.3 + 1.4 * arc.sigma[start:stop])
            a, b = int(rows[start]), int(rows[stop-1]) + 1
            if commit(track, 22, a, b, xy, sigma, rows[0], rows[-1], 15):
                track.disputes[a:b] |= BALL_BIT
                track.z[a:b] = segment.xyz[start:stop, 2]
                track.flags[a:b] |= AIR
