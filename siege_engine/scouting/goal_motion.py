"""Source peak bearings in front of a goal, independent of the possession model.

The observed path can propose a crossing, a sharp redirection or the end of
an approach. It never names an actor, infers an unseen touch or emits an
attempt. A floor intersection of a camera ray is not a measured footprint.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..tracking import pitch
from ..tracking.ball import ground
from ..tracking.timeline import CAMERA_OK, ORIGIN, SCALE


@dataclass(frozen=True, slots=True)
class Depth:
    """One compatible raw foot of a ray. Height remains a noisy estimate."""
    exposure: int
    radar_slot: int
    xy: tuple[float, float]
    z: float
    error: float


@dataclass(frozen=True, slots=True)
class Arrival:
    """Anonymous goal-area motion, never a shot, save, goal or credited touch.

    Positions and velocities refer to floor intersections of optical rays.
    Only depth rows include a simultaneous, compatible measured footprint.
    line_y is the range of possible approach bearings at playable heights.
    line_clear requires measured footprints on both sides, plus an
    optical passage even at bar height. It is not
    evidence that the ball was low, between the posts, or even in play.
    """
    sign: int
    start_tick: int
    end_tick: int
    start_exposure: int
    end_exposure: int
    start_time: float
    end_time: float
    kind: str
    incoming: tuple[float, float]
    outgoing: tuple[float, float] | None
    start_xy: tuple[float, float]
    end_xy: tuple[float, float]
    references: tuple[tuple[int, int], ...]
    after: tuple[tuple[int, int], ...]
    held_error: float
    depth: tuple[Depth, ...]
    body_samples: int
    line_y: tuple[float, float]
    line_error: float
    line_clear: bool
    registered: bool

    @property
    def samples(self):
        return len(self.references)

    @property
    def depth_samples(self):
        return len(self.depth)

    @property
    def end_z(self):
        if self.depth and self.depth[-1].exposure == self.end_exposure:
            return self.depth[-1].z


def _pair(xy):
    return float(xy[0]), float(xy[1])


def _distance(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def _clock(track, source):
    n = len(track.pts)
    if source.ball.shape != (5*n, 8, 3):
        raise ValueError("Unbound goal camera samples")
    if hasattr(source, "timestamps"):
        times = np.asarray(source.timestamps, dtype=float)
        if (source.match_id != track.meta["match_id"] or source.clock != "legacy_grid"
                or track.meta.get("clock") != "legacy_grid" or times.shape != (5*n,)
                or track.meta.get("origin_pts", 0) != 0
                or len(source.revision) != 64 or set(source.revision)-set("0123456789abcdef")
                or source.radar.shape != (5*n, 48, 5)
                or source.bodies.shape != ((5*n+1)//2, 32, 7)
                or not np.array_equal(track.pts, np.arange(n))
                or list(track.meta["timebase"]) != [1, 6]):
            raise ValueError("Unbound archived camera samples")
        seen = np.flatnonzero(np.isfinite(times))
        if not np.allclose(times[seen], (seen-2)/30., rtol=0., atol=1e-6):
            raise ValueError("Invalid archive exposure clock")
        return times, True
    meta = source.meta
    if (meta["match_id"] != track.meta["match_id"] or meta.get("clock") != "presentation"
            or track.meta.get("clock", "presentation") != "presentation"
            or any(meta.get(key) != track.meta.get(key) for key in ("vod", "start_us"))
            or list(meta["timebase"]) != list(track.meta["timebase"])
            or source.live.shape != (n,) or source.cut.shape != (n,)
            or source.pts.shape != (5*n,) or source.radar.shape != (n, 48, 5)
            or source.bodies.shape != (n, 32, 7)):
        raise ValueError("Unbound presentation camera samples")
    first = track.meta.get("origin_pts", track.pts[0])
    missing = np.iinfo(np.int64).min
    present = source.pts[2::5] != missing
    if (meta.get("origin_pts", first) != first
            or not np.array_equal(track.pts[present], source.pts[2::5][present])):
        raise ValueError("Invalid camera exposure alignment")
    num, den = track.meta["timebase"]
    if not (0 < num <= den):
        raise ValueError("Invalid presentation timebase")
    return np.where(source.pts == missing, np.nan, (source.pts.astype(float)-first)*num/den), False


@dataclass(slots=True)
class _View:
    times: np.ndarray
    pose: np.ndarray
    origin: np.ndarray
    height: np.ndarray
    group: np.ndarray
    quality: np.ndarray
    floor: np.ndarray
    legacy: bool
    radar_ok: np.ndarray
    metric: np.ndarray
    # One group per unambiguous approach. Keep the earlier measured path
    # when the best terminal view starts beyond the point of contact.
    approaches: tuple[tuple[Arrival,...], ...] = ()


def _view(track, source):
    """Bracket only the pose at a real exposure inside one continuous live clip."""
    times, legacy = _clock(track, source)
    n = len(track.pts)
    clock = track.time
    ok = (~track.blocked & ((track.flags & CAMERA_OK) != 0)
          & np.isfinite(track.camera).all(1) & (track.camera[:, 3] < 1.8)
          & (track.camera[:, 2] > 0) & (track.camera[:, 4] > 0)
          & (track.camera[:, 5] > 0))
    if not legacy:
        ok &= source.live
    cut = track.boundaries | ~ok
    if not legacy:
        cut |= source.cut
    dt = np.diff(clock)
    cut[1:] |= ~ok[:-1] | (dt < .08) | (dt > .25)
    group = np.cumsum(cut)
    a, phase = np.divmod(np.arange(5*n)-2, 5)
    b = a+(phase != 0)
    inside = (a >= 0) & (b < n)
    a, b = np.clip(a, 0, n-1), np.clip(b, 0, n-1)
    span = clock[b]-clock[a]
    u = (times-clock[a])/np.where(span > 0, span, 1.)
    valid = (inside & np.isfinite(times) & ok[a] & ok[b] & (group[a] == group[b])
             & ((a == b) | ((u > .01) & (u < .99))))
    u = np.where(valid, u, 0.)

    def blend(data):
        return data[a]+(data[b]-data[a])*u.reshape((-1,)+(1,)*(data.ndim-1))

    pose = blend(track.pose())
    with np.errstate(divide="ignore", invalid="ignore"):
        origin, height = pitch.camera_origin(track)
        origin, height = blend(origin), blend(height)
        floor = ground(source.ball[:, :, :2], pose[:, None])
    x, y, raw = source.ball.transpose(2, 0, 1)
    valid &= np.isfinite(height) & (height > 6.)
    interval = np.diff(times)
    valid[1:] &= ~(interval < .013)
    visible = ((raw >= .42) & (raw <= 1.) & (x > 12) & (x < 948)
               & (y > 43) & (y < 506) & ~((x >= 665) & (y < 149))
               & ~((x < 185) & (y < 90)) & ~((abs(x-480) < 120) & (y > 418)))
    quality = np.where(valid[:, None] & visible & np.isfinite(floor).all(2), raw, 0.)
    floor[~np.isfinite(floor).all(2)] = -1000.
    cuts = ~valid
    cuts[1:] |= ((group[a[1:]] != group[a[:-1]]) | ~valid[:-1]
                 | (interval < .013) | (interval > .061))
    radar_ok = ok.copy()
    for lo, hi in track.meta.get("misregistered_hud", ()):
        if not (0 <= lo < hi <= n):
            raise ValueError("Invalid HUD quarantine bounds")
        radar_ok[lo:hi] = False
    metric = pitch.coefficients(n, track.meta.get('pitch_metric', ()))
    return _View(times, pose, origin, height, np.cumsum(cuts), quality, floor, legacy,
                 radar_ok, metric)


def _bearing_windows(view, sign, width):
    """Use alternating measured exposures to propose and check a moving bearing."""
    f = view.floor
    distance = 105.-f[:, :, 0] if sign > 0 else f[:, :, 0]
    near = ((view.quality > .57) & (distance < 10.) & (distance > -5.)
            & (f[:, :, 1] > 13.) & (f[:, :, 1] < 46.))
    b, j = np.nonzero(near)
    a = b-width
    same = (a >= 0) & (view.group[np.maximum(a, 0)] == view.group[b])
    a, b, j = a[same], b[same], j[same]
    dt = view.times[b]-view.times[a]
    first = view.quality[a] > .55
    gain = distance[a]-distance[b, j, None]
    lateral = f[b, j, 1, None]-f[a, :, 1]
    viable = (first & (gain >= np.maximum(2.6, 8.5*dt[:, None]))
              & (gain < 46.*dt[:, None]) & (abs(lateral) < 1.65*gain+1.)
              & (gain**2+lateral**2 < (55.*dt[:, None])**2))
    k, i = np.nonzero(viable)
    if not len(k):
        return
    a, b, j, dt = a[k], b[k], j[k], dt[k]
    start, stop = f[a, i], f[b, j]
    t = a[:, None]+np.arange(width+1)
    seconds = view.times[t]-view.times[a, None]
    u = seconds/dt[:, None]
    line = start[:, None]+(stop-start)[:, None]*u[:, :, None]
    q = view.quality[t]
    difference = _distance(f[t]-line[:, :, None])
    merit = np.where(q > 0., q*np.exp(-.5*(difference/.56)**2), 0.)
    chosen = merit.argmax(2)
    chosen[:, 0], chosen[:, -1] = i, j
    ray = f[t, chosen]
    confidence = view.quality[t, chosen]
    # The first and last bearings define a chord. Fit only curvature on
    # alternate interior exposures. The other exposures are held out.
    basis = (u*(1.-u))[:, :, None]
    weights = np.where((confidence > 0.) & (_distance(ray-line) < 1.75), confidence, 0.)
    weights[:, 1::2] = 0.
    num = np.sum((ray-line)*(weights[:, :, None]*basis), axis=1)
    den = np.sum(weights*basis[:, :, 0]**2, axis=1)
    curve = num/np.maximum(den, .01)[:, None]
    # Bound acceleration to keep switching between static decoys from
    # passing as a single trajectory.
    limit = 22.*dt**2
    curve *= np.minimum(1., limit/np.maximum(_distance(curve), .01))[:, None]
    line += basis*curve[:, None]
    error = _distance(ray-line)
    good = (confidence > 0.) & (error < .93)
    train = good.copy()
    train[:, 1::2] = False
    held = good.copy()
    held[:, 0::2] = False
    complete = ((good.sum(1) >= .77*(width+1)) & (train.sum(1) >= min(4, width//2+1))
                & (held.sum(1) >= max(min(3, width//2), .65*(width//2)))
                & ((confidence*good).sum(1) >= .65*good.sum(1))
                & ~((~good[:, 1:]) & (~good[:, :-1])).any(1)
                & (np.where(held, error, 0).sum(1) <= .51*held.sum(1)))
    if width == 6:
        # A single missing exposure can straddle a real three-frame
        # run on either side. Use the other six only when all are sharp
        # and the bearing has progressed by several metres.
        complete |= ((good.sum(1) == 6) & (gain[k, i] >= 3.3)
                     & (train.sum(1) >= 3) & (held.sum(1) >= 2)
                     & (np.where(good, confidence, 1).min(1) > .54)
                     & ((confidence*good).sum(1) > 4.65)
                     & (np.where(held, error, 0).sum(1) < .33*held.sum(1)))
    if width == 4:
        complete &= ((confidence.min(1) >= .66) & (confidence.mean(1) >= .82)
                     & (gain[k, i] >= 3.) & (error.max(1) < .43))
    for row in np.flatnonzero(complete):
        valid = good[row]
        times = t[row, valid]
        slots = chosen[row, valid]
        duration = dt[row]
        delta = stop[row]-start[row]
        velocity = delta/duration
        speed = float(_distance(velocity))
        step = np.diff(ray[row, valid], axis=0)
        along = step @ velocity/speed
        if (not 12. <= speed < 50. or np.min(along) < -.39 or
                np.min(sign*step[:, 0]) < -.45 or
                (_distance(step) > .67+52.*np.diff(view.times[times])).any()):
            continue
        yield times, slots, velocity, float(error[row, held[row]].mean())

def _radar_xy(view, rows, ticks):
    grid = (rows[..., :2]-ORIGIN)*SCALE
    ab = view.metric[ticks]
    return grid*ab[..., None, :2]+ab[..., None, 2:]


def _registered(source, view, t):
    """Check the pose against independent feet and HUD player positions."""
    live = t[view.radar_ok[t//5]]
    if view.legacy:
        live = live[live%2 == 0]
        feet, radar = source.bodies[live//2], source.radar[live]
    else:
        live = live[live%5 == 2]
        feet, radar = source.bodies[live//5], source.radar[live//5]
    if len(live) < 2:
        return False
    bodies = ground(feet[:, :, :2], view.pose[live, None])
    glyph = _radar_xy(view, radar, live//5)
    body_ok = (feet[:, :, 3] >= .55) & (feet[:, :, 2] >= 14.)
    radar_ok = radar[:, :, 2:4].max(2) >= 155
    d = _distance(bodies[:, :, None]-glyph[:, None])
    d = np.where(body_ok[:, :, None] & radar_ok[:, None], d, np.inf)
    nearest = np.argmin(d, axis=2)
    same = np.take_along_axis(np.argmin(d, axis=1), nearest, axis=1)
    matched = (d.min(2) < 1.85) & (same == np.arange(d.shape[1]))
    score = matched.sum(1)
    return bool((score >= np.maximum(3, .43*body_ok.sum(1))).sum() >= max(2, len(live)*.6))


def _depth(view, source, t, j):
    """Match real HUD rows only. A second body icon is not a depth sensor."""
    valid = view.radar_ok[t//5]
    if not view.legacy:
        valid &= t%5 == 2
    t, j = t[valid], j[valid]
    if not len(t):
        return ()
    raw = source.radar[t if view.legacy else t//5]
    q = raw[:, :, 4].astype(float)/255.
    row, slot = np.nonzero(q >= .72)
    if not len(row):
        return ()
    # Each candidate needs a distinct, unambiguous footprint. Count at
    # most one match per exposure, even for adjacent high-scoring pixels.
    xy = _radar_xy(view, raw, t//5)
    delta = xy[row]-xy[row, slot, None]
    d = _distance(delta)
    overlap = ((raw[row, :, 2:4].max(2) >= 160) & (d < .90)).any(1)
    rival = ((d >= 1.5) & (q[row] >= q[row, slot, None]-.12)).any(1)
    p = view.floor[t, j]
    slope = (view.origin[t]-p)/view.height[t, None]
    ray = slope[row]
    diff = xy[row, slot]-p[row]
    z = (diff*ray).sum(1)/np.maximum(.05, (ray*ray).sum(1))
    error = _distance(diff-ray*np.maximum(z, 0.)[:, None])
    ok = (~overlap & ~rival & (z > -.45) & (z < 8.)
          & (error < np.minimum(1.40, .80+view.pose[t[row], 3]*.80)))
    result = {}
    for h in np.flatnonzero(ok):
        k, s = row[h], slot[h]
        i = int(t[k])
        if i not in result or result[i].error > error[h]:
            result[i] = Depth(i, int(s), _pair(xy[k, s]), max(0., float(z[h])), float(error[h]))
    return tuple(result.values())


def _body_count(source, view, references, end):
    """Only optical co-location on a real body exposure, never a touch."""
    count = 0
    for i, j in references:
        if abs(view.times[i]-view.times[end]) > .12:
            continue
        if view.legacy:
            if i%2:
                continue
            feet = source.bodies[i//2]
        else:
            if i%5 != 2:
                continue
            feet = source.bodies[i//5]
        x, y = source.ball[i, j, :2]
        h = feet[:, 2]
        near = ((feet[:, 3] >= .50) & (h >= 13.) & (h <= 95.)
                & (abs(feet[:, 0]-x) < .48*h) & (feet[:, 1]-y >= -.18*h)
                & (feet[:, 1]-y <= 1.30*h))
        count += int(np.count_nonzero(near) == 1)
    return count


def _follow(view, t, j, sign):
    """A direction change needs a measured second path sharing the endpoint."""
    b, slot = int(t[-1]), int(j[-1])
    start = view.floor[b, slot]
    hits = np.arange(b+1, min(len(view.times), b+10))
    hits = hits[view.group[hits] == view.group[b]]
    if len(hits) < 5:
        return None, None, ()
    s = view.times[hits]-view.times[b]
    x = view.floor[hits]-start
    q = view.quality[hits]
    r, k = np.nonzero((q >= .60) & (s[:, None] >= .14))
    if not len(r):
        return None, None, ()
    speed = x[r, k]/s[r, None]
    error = _distance(x[None]-speed[:, None, None]*s[None, :, None, None])
    merit = q[None]*np.exp(-.5*(error/.43)**2)
    choose = merit.argmax(2)
    choose[np.arange(len(r)), r] = k
    dist = np.take_along_axis(error, choose[:, :, None], axis=2)[:, :, 0]
    conf = np.take_along_axis(q[None], choose[:, :, None], axis=2)[:, :, 0]
    good = (conf > .45) & (dist < .73) & (np.arange(len(s)) <= r[:, None])
    enough = ((good.sum(1) >= np.maximum(5, .76*(r+1)))
              & (np.where(good, dist, 0).sum(1) < .41*good.sum(1))
              & ((good[:, :2]).any(1)) & (_distance(speed) < 41.))
    motions = []
    for h in np.flatnonzero(enough)[::-1]:
        ids, js = hits[good[h]], choose[h, good[h]]
        if (np.diff(ids) > 2).any():
            continue
        v = speed[h]
        path = view.floor[ids, js]-start
        kind = None
        if sign*v[0] < -5. and sign*path[-1, 0] < -1.32:
            if (sign*path[:, 0]).max() > .40 or (sign*np.diff(path[:, 0])).max() > .45:
                continue
            kind = "reversal"
        elif (_distance(v) < 2.4 and s[r[h]] >= .19 and _distance(path).max() < .76):
            kind = "arrested"
        refs = tuple((int(i), int(k)) for i, k in zip(ids, js))
        motions.append((kind, v, refs))
    for kind, velocity, refs in motions:
        if kind is None:
            continue
        # A second coherent but divergent continuation makes this change
        # ambiguous, even when it would not itself be a reversal or stop.
        if any(_distance(velocity-v) > 7. for _, v, _ in motions):
            break
        return kind, _pair(velocity), refs
    return None, None, ()


def _arrival(view, source, sign, t, j, velocity, held):
    a, b = int(t[0]), int(t[-1])
    xy = view.floor[t, j]
    goal = 105. if sign > 0 else 0.
    gain = (xy[-1, 0]-xy[0, 0])*sign
    distance = sign*(goal-xy[:, 0])
    # Stop an overlay travelling through a fast camera pan from becoming a
    # strike. Require observed movement on the display in its own right.
    px = source.ball[t, j, :2]
    if (_distance(px[-1]-px[0]) < 22 or np.ptp(px[:, 0]) < 14
            or distance[0] < 1.15 or gain < 2.85 or sign*velocity[0] < 9.0
            or distance[-1] > min(6.5, .30*abs(velocity[0]))
            or abs(velocity[1]) > 1.5*abs(velocity[0])+.25):
        return
    slope = (view.origin[t]-xy)/view.height[t, None]
    ratio = velocity[1]/velocity[0]
    at = xy[-1, 1]+ratio*(goal-xy[-1, 0])
    drift = slope[-1, 1]-ratio*slope[-1, 0]
    possible = np.array([at, at+2.44*drift])
    if possible.max() < 30.34 or possible.min() > 37.66:
        return
    depth = _depth(view, source, t, j)
    line_error = float(np.hypot(view.pose[b, 3], held)+.18)
    low, high = 0., 2.44
    if depth:
        last = depth[-1]
        age = view.times[b]-view.times[last.exposure]
        tolerance = max(.45, (line_error+last.error)/max(.4, abs(slope[-1, 1])))+10.*age
        low, high = max(low, last.z-tolerance), min(high, last.z+tolerance)
        if low > high:
            return
    line_y = tuple(sorted((float(at+low*drift), float(at+high*drift))))
    if line_y[1] < 30.34 or line_y[0] > 37.66:
        return
    # Do not count projection beyond x=105 alone, a predicted passage
    # through a missing interval, or a clamped display coordinate.
    elevated = distance-sign*slope[:, 0]*2.44
    margin = np.hypot(view.pose[t, 3], held)+.18
    clear = bool(len(depth) >= 2
                 and sign*(goal-depth[0].xy[0]) > .6
                 and sign*(depth[-1].xy[0]-goal) > .6
                 and abs(depth[-1].xy[1]-34.) <= 3.66
                 and depth[-1].z <= 2.44
                 and (np.minimum(distance, elevated)[:2] > margin[:2]).all()
                 and (np.maximum(distance, elevated)[-2:] < -margin[-2:]).all())
    if clear:
        for first, last in zip(depth, depth[1:]):
            dt = view.times[last.exposure]-view.times[first.exposure]
            delta = np.subtract(last.xy, first.xy)
            if (sign*delta[0] < -.5 or _distance(delta) > .85+48.*dt
                    or abs(last.z-first.z) > .55+15.*dt):
                clear = False
                break
    if clear:
        clear = _registered(source, view, t)
    kind, outgoing, after = _follow(view, t, j, sign)
    if clear:
        kind = "line_passage"
    elif kind is None:
        kind = "near_line" if distance[-1] <= 1.4 else "lost"
    refs = tuple((int(i), int(k)) for i, k in zip(t, j))
    count = _body_count(source, view, refs+after, b)
    if b-a == 4 and len(depth) == 0 and not (count or after):
        return
    return Arrival(sign, a//5, b//5, a, b, float(view.times[a]), float(view.times[b]),
                   kind, _pair(velocity), outgoing, _pair(xy[0]), _pair(xy[-1]),
                   refs, after, held, depth, count, line_y, line_error, clear, clear)


def _collapse(candidates, view, *, retain=False):
    """Reject simultaneous, comparably plausible but disjoint incoming paths."""
    def key(c):
        turn = c.kind in ("arrested", "reversal")
        # A contact belongs at the measured extremum, not several stationary
        # frames into a catch or after the first returning exposure.
        endpoint = (c.sign*c.end_xy[0]-c.held_error + .05*(c.samples+len(c.after))
                    if turn else c.end_exposure+.5*min(8, c.samples))
        return c.line_clear, turn, endpoint, c.samples, c.depth_samples, -c.held_error

    groups = []
    end = -1
    for c in sorted(candidates, key=lambda x: (x.sign, x.start_exposure)):
        if (not groups or groups[-1][0].sign != c.sign
                or view.group[c.start_exposure] != view.group[groups[-1][0].start_exposure]
                or c.start_exposure > end+4):
            groups.append([])
            end = c.end_exposure
        groups[-1].append(c)
        end = max(end, c.end_exposure)
    selected = []
    approaches=[]
    for group in groups:
        winner = max(group, key=key)
        path = dict(winner.references)
        for rival in group:
            if rival is winner:
                continue
            common = [(i, j) for i, j in rival.references if i in path]
            if len(common) < 4:
                continue
            if (max(_distance(view.floor[i, j]-view.floor[i, path[i]]) for i, j in common) > 2.4
                    and sum(j != path[i] for i, j in common) >= 4
                    and winner.depth_samples <= rival.depth_samples+1):
                break
        else:
            selected.append(winner)
            if retain:
                approaches.append(tuple(group))
    if retain:
        view.approaches=tuple(approaches)
    return sorted(selected, key=lambda x: x.start_exposure)


def detect(track, source):
    """Read fresh Observations or a verified ArchivePeaks bank in memory."""
    return bearings(track,source)[1]


def bearings(track, source):
    """Share the checked exposure clock and rays with the launch reader."""
    if source is None:
        return None, ()
    view = _view(track, source)
    candidates = []
    for sign in (-1, 1):
        for width in (4, 6, 8, 10, 14):
            for case in _bearing_windows(view, sign, width):
                result = _arrival(view, source, sign, *case)
                if result is not None:
                    candidates.append(result)
    results = []
    for c in _collapse(candidates, view, retain=True):
        rows = np.array([i for i, _ in c.references])
        results.append(replace(c, registered=c.line_clear or _registered(source, view, rows)))
    return view, tuple(results)
