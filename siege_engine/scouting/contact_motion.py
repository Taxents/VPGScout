"""Short body-linked ball motion on the original camera clock.

Only the first fraction of a second either side of a measured impulse is
examined. The two legs must each predict independent camera exposures. A
nearby foot does not establish a release, and a projected head-height peak
without measured depth cannot establish an aerial deflection.

This reader emits physical evidence only. It never mutates the trajectory,
selects an outcome, assigns a name or writes a possession state.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..tracking.ball import ground, in_bounds
from . import goal_motion as motion
from .contact import _body_clock, _body_rows, bound_feet


@dataclass(frozen=True, slots=True)
class Pivot:
    """One local velocity change and its original measurement references.

    On the ground, vectors refer to camera bearings intersecting the floor,
    not an estimate of height or range after launch. Aerial vectors require
    genuine measured footprints on both legs. Body references use exposure
    numbers, including for the 15 Hz archive bodies.
    """
    tick: int
    exposure: int
    time: float
    kind: str
    xy: tuple[float, float]
    body: tuple[int, int]
    slot: int | None
    incoming: tuple[float, float]
    outgoing: tuple[float, float]
    references: tuple[tuple[int, int], ...]
    depth: tuple[motion.Depth, ...]
    held_error: float
    checks: tuple[tuple[int, int], ...]
    basis: str

    def audit(self):
        return dict(clock="source_grid", kind=self.kind, contact=self.body,
                    references=self.references, checks=self.checks, basis=self.basis,
                    footprint=tuple((d.exposure, d.radar_slot) for d in self.depth),
                    held_error=round(self.held_error, 3),
                    incoming=tuple(round(v, 3) for v in self.incoming),
                    outgoing=tuple(round(v, 3) for v in self.outgoing))


def _norm(delta):
    return np.sqrt(delta[..., 0]**2+delta[..., 1]**2)


def _pair(xy):
    return float(xy[0]), float(xy[1])


def exposure_feet(source, q, legacy):
    """Return only real camera rows on this exposure, never a repeated body.

    The first four fields are foot x, y, height and confidence in both
    banks. Supplemental observations do not carry kit or colour fields.
    Their segment-local sampling phase is verified by Observations.
    """
    if q < 0 or q >= len(source.ball):
        return None
    if legacy:
        return None if q%2 else source.bodies[q//2]
    if q%5 == 2:
        return source.bodies[q//5]
    extra = getattr(source, "contact_feet", None)
    if extra is not None and (extra[q, :, 3] > 0).any():
        return extra[q]
    return None


def _markers(source, view, body_clock, verified):
    """Propose an exposure only where the original reader observed a body."""
    t, j = np.nonzero(view.quality >= .61)
    body = body_clock[t]
    inside = (t >= 6) & (t+6 < len(view.times))
    t, j = t[inside & body], j[inside & body]
    same = ((view.group[t-6] == view.group[t+6]) & view.radar_ok[t//5]
            & (view.pose[t, 3] < 1.65))
    t, j = t[same], j[same]
    bodies = _body_rows(source, t, view.legacy)
    pixel = source.ball[t, j, :2]
    h = bodies[..., 2]
    shift = (bodies[..., :2]-pixel[:, None])/np.maximum(12., h[..., None])
    x, y = shift.transpose(2, 0, 1)
    reliable = ((bodies[..., 3] >= .56) & (h >= 14.) & (h <= 95.))
    boot = reliable & (abs(x) < .5) & (y >= -.22) & (y <= .28)
    head = reliable & (abs(x) < .37) & (y >= .63) & (y <= 1.26)
    hit = boot | head
    row = np.flatnonzero(hit.sum(1) == 1)
    k = hit[row].argmax(1)
    foot = ground(bodies[row, k, :2], view.pose[t[row]])
    high = head[row, k]
    ok = (in_bounds(foot) & (high | (_norm(view.floor[t[row], j[row]]-foot) <= 1.6)))
    if verified is not None:
        side = t[row]%5 != 2
        ok[side] &= verified[t[row[side]], k[side]]
    return t[row][ok], j[row][ok], k[ok], foot[ok], high[ok]


@dataclass(slots=True)
class _Leg:
    good: np.ndarray
    velocity: np.ndarray
    error: np.ndarray
    rays: np.ndarray
    hits: np.ndarray


def _leg(view, t, j, sign):
    """Fit bearings at even offsets. Validate each leg at unused odd offsets."""
    n = len(t)
    if n > 1536:
        chunks = [_leg(view, t[i:i+1536], j[i:i+1536], sign) for i in range(0, n, 1536)]
        return _Leg(*(np.concatenate([getattr(part, field) for part in chunks])
                      for field in ("good", "velocity", "error", "rays", "hits")))
    empty = _Leg(np.zeros(n, bool), np.zeros((n, 2)), np.full(n, np.inf),
                 np.zeros((n, 6), int), np.zeros((n, 6), bool))
    end = t+sign*6
    origin = view.floor[t, j]
    elapsed = view.times[end]-view.times[t]
    delta = view.floor[end]-origin[:, None]
    speed = _norm(delta)/np.maximum(.01, abs(elapsed[:, None]))
    row, k = np.nonzero((view.quality[end] >= .56) & (abs(elapsed[:, None]) >= .146)
                        & (abs(elapsed[:, None]) < .255) & (speed <= 48.))
    if not len(row):
        return empty
    start = origin[row]
    stamps = t[row, None]+sign*np.arange(1, 7)
    seconds = view.times[stamps]-view.times[t[row], None]
    motion = delta[row, k]/elapsed[row, None]
    line = start[:, None]+motion[:, None]*seconds[..., None]
    difference = view.floor[stamps]-line[:, :, None]
    d2 = difference[..., 0]**2+difference[..., 1]**2
    q = view.quality[stamps]
    cost = np.where(q >= .48, q*np.exp((-.5/.38**2)*d2), 0.)
    chosen = cost.argmax(2)
    chosen[:, -1] = k
    actual = view.floor[stamps, chosen]
    confidence = view.quality[stamps, chosen]
    weight = np.where((_norm(actual-line) < .85) & (confidence >= .49), confidence, 0.)
    weight[:, ::2] = 0.
    num = np.sum((actual-start[:, None])*(seconds*weight)[..., None], axis=1)
    den = np.maximum(.001, (seconds**2*weight).sum(1))
    velocity = num/den[:, None]
    predict = start[:, None]+velocity[:, None]*seconds[..., None]
    error = _norm(actual-predict)
    hits = (confidence >= .49) & (error < .70)
    verified = hits[:, ::2]
    held = (verified*error[:, ::2]).sum(1)/np.maximum(1, verified.sum(1))
    quality = np.sum(hits*confidence, axis=1)
    valid = (hits[:, -1] & (hits.sum(1) >= 5) & (verified.sum(1) >= 2)
             & (quality >= .67*hits.sum(1)) & (held < .37)
             & (np.sum(error*hits, axis=1) < .34*hits.sum(1)))
    # Require actual progress along each fast bearing, not just two unrelated
    # flashes and a point that happens to lie between them.
    direction = velocity*sign
    progress = ((actual-start[:, None])*direction[:, None]).sum(2)
    progress /= np.maximum(1., _norm(direction)[:, None])
    steps = np.diff(progress, axis=1)
    stutter = (steps < -.38) & hits[:, 1:] & hits[:, :-1]
    valid &= ~(stutter.any(1) & (_norm(velocity) > 7.))
    merit = np.where(valid, quality/(1.+held), 0.)
    rank = np.zeros_like(speed)
    rank[row, k] = merit
    best = rank.argmax(1)
    best_score = rank[np.arange(n), best]
    alternative = _norm(delta-delta[np.arange(n), best, None]) > .95
    clear = np.where(alternative, rank, 0.).max(1) < .75*best_score
    retain = valid & clear[row] & (k == best[row])
    use = row[retain]
    empty.good[use] = True
    empty.velocity[use] = velocity[retain]
    empty.error[use] = held[retain]
    empty.rays[use] = chosen[retain]
    empty.hits[use] = hits[retain]
    return empty


def _kinematics(view, centres, rays):
    before = _leg(view, centres, rays, -1)
    after = _leg(view, centres, rays, 1)
    a, b = before.velocity, after.velocity
    left, right = _norm(a), _norm(b)
    change = _norm(a-b)
    cosine = np.sum(a*b, axis=1)/np.maximum(.1, left*right)
    release = (left <= 8.5) & (right >= 11.) & (right-left > 6.5)
    reception = (right <= 8.5) & (left >= 11.) & (left-right > 6.5)
    turn = (np.minimum(left, right) >= 6.5) & (cosine < .76)
    visible = before.good & after.good & (change >= 8.75)
    types = np.where(release, "release", np.where(reception, "reception", "turn"))
    return before, after, types, visible & (turn | release | reception)


def _path(row, t, j, before, after):
    stamps = t+np.arange(-6, 7)
    rays = np.r_[before.rays[row, ::-1], j, after.rays[row]]
    valid = np.r_[before.hits[row, ::-1], True, after.hits[row]]
    return stamps[valid], rays[valid]


def _other_foot(source, view, t, foot, k, phase, ray):
    """Match one extra measured body. A missing sample stays absent."""
    bodies = exposure_feet(source, phase, view.legacy)
    if bodies is None:
        return
    old = exposure_feet(source, t, view.legacy)[k]
    points = ground(bodies[:, :2], view.pose[phase])
    duration = abs(view.times[phase]-view.times[t])
    distance = _norm(points-foot)
    valid = ((bodies[:, 3] >= .53) & (bodies[:, 2] >= .72*old[2])
             & (bodies[:, 2] <= 1.4*old[2]) & (distance < .51+10.5*duration))
    if not valid.any():
        return
    nearest = np.where(valid, distance, np.inf)
    j = int(nearest.argmin())
    if np.partition(nearest, 1)[1] < nearest[j]+.49:
        return
    close = False
    if ray is not None:
        gap = _norm(points-view.floor[phase, ray])
        shift = (bodies[j, :2]-source.ball[phase, ray, :2])/bodies[j, 2]
        alternative = (bodies[:, 3] >= .45) & (gap < gap[j]+.42)
        alternative[j] = False
        close = bool(gap[j] <= 1.48 and abs(shift[0]) <= .53 and -.21 <= shift[1] <= .28
                     and not alternative.any())
    return int(phase), j, points[j], close


def _feet(source, view, t, k, foot, path, centre, body_clock, verified):
    readings = []
    observed = dict(path)
    for lag in range(1, 7):
        for phase in (t-lag, t+lag):
            if abs(phase-centre) > 6 or not body_clock[phase]:
                continue
            result = _other_foot(source, view, t, foot, k, phase, observed.get(phase))
            if result is not None:
                if verified is not None and phase%5 != 2 and not verified[phase, result[1]]:
                    continue
                readings.append(result)
    return readings


def _contact(view, t, ray, foot, kind, high, depth, checks):
    """Independent contact confirmation from feet, a footprint or both."""
    centre = next((d for d in depth if d.exposure == t), None)
    if high:
        if (centre is None or not 1.1 <= centre.z <= 3.1 or centre.error > 1.1
                or _norm(centre.xy-foot) > 1.75):
            return
        vectors = []
        for sign in (-1, 1):
            # Neither a bounce nor a smooth climb through a body can
            # establish a change of horizontal velocity in the air.
            side = [d for d in depth if 3 <= sign*(d.exposure-t) <= 6]
            if not side:
                return
            at = np.array([d.exposure for d in side])
            when = view.times[at]-view.times[t]
            xy = np.array([d.xy for d in side])-centre.xy
            speed = when @ xy/(when @ when)
            if (not 3. <= _norm(speed) < 43. or _norm(xy-when[:, None]*speed).max() > 1.25
                    or np.max(abs(np.asarray([d.z for d in side])-centre.z)/abs(when)) > 20.):
                return
            vectors.append(speed)
        a, b = vectors
        if _norm(a-b) < 8. or a@b >= .78*_norm(a)*_norm(b):
            return
        return "aerial", np.asarray(centre.xy), "airborne_footprints", vectors

    point = view.floor[t, ray]
    if centre is not None and (centre.z > .69 or _norm(centre.xy-point) > 1.7):
        return
    close = [phase for phase, _, _, at_ball in checks if at_ball]
    control = ((kind == "release" and any(s <= t-3 for s in close))
               or (kind == "reception" and any(s >= t+3 for s in close))
               or (kind == "turn" and any(s < t for s in close) and any(s > t for s in close)))
    paired = centre is not None and _norm(centre.xy-foot) <= 1.85
    if not paired and not control:
        return
    if paired and control:
        basis = "boot_and_footprint"
    else:
        basis = "footprint" if paired else "measured_boot"
    return kind, point, basis, None


def _departure(source, view, t, ray, path, checks, kind, before, after):
    """Distinguish a travelling ball from a foot, kit peak or painted spot.

    A pair of briefly switched markers can create an apparent velocity
    change. Require a clear, sustained departure on the fast leg even
    when the player's feet keep moving in that direction.
    """
    refs = dict(path)
    speed = max(_norm(before), _norm(after))
    sign = 1 if _norm(after) > _norm(before) else -1
    end = t+sign*6
    origin = view.floor[t, ray]
    endpoint = view.floor[end, refs[end]]
    travel = _norm(endpoint-origin)
    pixel = _norm(source.ball[end, refs[end], :2]-source.ball[t, ray, :2])
    if speed < 10.5 or travel < 2.12 or pixel < 14.:
        return False
    # A camera pan can slide an otherwise fixed image peak through
    # several metres. A genuine release must separate from the boot.
    measured = [(i, f) for i, _, f, _ in checks if (i-t)*sign >= 4 and i in refs]
    if not measured:
        return travel >= 2.9 and pixel >= 25.
    at, foot = measured[-1]
    if _norm(view.floor[at, refs[at]]-foot) < 1.65:
        return False
    # Never use the same stationary location on both sides of a
    # head fake as evidence of a one-touch ground redirection.
    if kind == "turn":
        start = t-sign*6
        if _norm(endpoint-view.floor[start, refs[start]]) < 1.2:
            return False
    return True


def _slot(track, view, at, xy, foot, checks, high, direct, supported, barrier):
    """Optional anonymous slot. Do not equate any slot with an account."""
    tick = at//5
    if not direct[tick, 22] or barrier[tick]:
        return
    dt = abs(track.time[tick]-view.times[at])
    ball = track.xy[tick, 22]
    if _norm(ball-xy) > 1.55+26.*dt:
        return

    def unique(phase, point):
        row = phase//5
        d = _norm(track.xy[row, :22]-point)
        cost = np.where(supported[row, :22], d, np.inf)
        j = int(cost.argmin())
        dt = abs(track.time[row]-view.times[phase])
        if (not direct[row, j] or cost[j] > 1.22+8.*dt
                or np.partition(cost, 1)[1] < cost[j]+.55):
            return
        return j

    slot = unique(at, foot)
    if slot is None:
        return
    distance = _norm(track.xy[tick, :22]-xy)
    other = supported[tick, :22].copy()
    other[slot] = False
    if (distance[slot] > 2.0+10.*dt
            or (other & (distance < distance[slot]+.50)).any()):
        return
    if not high:
        centre = _norm(track.xy[tick, :22]-ball)
        if (other & (centre <= np.minimum(2.1, centre[slot]+.53))).any():
            return
    # An unobserved challenger can still exclude unique ownership.
    absent = ~supported[tick, :22]
    if absent.any():
        for adjacent in (tick-1, tick+1):
            if (not 0 <= adjacent < len(track.pts)
                    or view.group[5*adjacent+2] != view.group[at]):
                continue
            near = _norm(track.xy[adjacent, :22]-xy)
            if (absent & supported[adjacent, :22] & (near < 2.4)).any():
                return
    seen = False
    for phase, _, point, _ in checks:
        if phase//5 == tick:
            continue
        actor = unique(phase, point)
        if actor is None:
            continue
        if actor != slot:
            return
        seen = True
    if seen:
        return slot


def _same_ball(track, view, t, path, direct, slot, before, after):
    """Check the selected peaks against true centre exposures on this leg."""
    fast = 1 if _norm(after) > _norm(before) else -1
    for exposure, ray in path:
        if exposure%5 != 2:
            continue
        row = exposure//5
        if not direct[row, 22]:
            continue
        beam = view.floor[exposure, ray]
        height = track.z[row]
        if np.isfinite(height):
            beam = beam+(view.origin[exposure]-beam)*(height/view.height[exposure])
        ball = track.xy[row, 22]
        if _norm(ball-beam) > 1.5:
            return False
        # A proposed fast leg cannot count as a departure from the
        # observed player when the identical boot still shadows the ball.
        if (fast*(exposure-t) >= 3 and direct[row, slot]
                and _norm(track.xy[row, slot]-ball) < .95):
            return False
    return True


def _filter(candidates):
    """Keep the strongest actual exposure of each isolated impulse."""
    ordered = sorted(candidates, key=lambda x: x.exposure)
    groups = []
    for pivot in ordered:
        if not groups or pivot.exposure-groups[-1][-1].exposure > 4:
            groups.append([])
        groups[-1].append(pivot)
    result = []
    for group in groups:
        winner = min(group, key=lambda x: (x.body[0] != x.exposure, x.held_error, -len(x.references)))
        if any(other.kind != winner.kind or _norm(np.asarray(other.xy)-winner.xy) > 1.9
               for other in group):
            continue
        if len({x.slot for x in group if x.slot is not None}) > 1:
            winner = replace(winner, slot=None)
        result.append(winner)
    return tuple(result)


def _ordered(view, t, path, a, b):
    """The fast side must advance with the clock at the exposure scale."""
    speed = max(_norm(a), _norm(b))
    sign = 1 if _norm(b) > _norm(a) else -1
    direction = (b if sign > 0 else -a)/speed
    order = [(i, k) for i, k in path if sign*(i-t) >= 0][::sign]
    u, j = np.asarray(order).T
    xy = view.floor[u, j]
    elapsed = np.abs(np.diff(view.times[u]))
    steps = np.diff(xy, axis=0)@direction
    rate = steps/(elapsed*speed)
    return (np.min(rate) > -.18 and np.max(rate) < 2.2
            and np.mean(np.abs(rate-1.)) < .43)


def _between(view, markers, body_clock):
    """An impulse can lie between the two genuine body exposures."""
    t, j, _, _, high = markers
    lookup = np.full(view.quality.shape, -1, np.int32)
    lookup[t[~high], j[~high]] = np.flatnonzero(~high)
    seen = (lookup >= 0).any(1)
    q, ray = np.nonzero(view.quality >= .64)
    phase = np.arange(len(body_clock))
    lo = np.maximum.accumulate(np.where(body_clock, phase, -1))[q]
    hi = np.minimum.accumulate(np.where(body_clock, phase, len(phase))[::-1])[::-1][q]
    inside = ((q >= 6) & (q+6 < len(view.times)) & ~body_clock[q]
              & (q-lo <= 5) & (hi-q <= 5))
    q, ray, lo, hi = q[inside], ray[inside], lo[inside], hi[inside]
    good = ((seen[lo] | seen[hi]) & (view.group[q-6] == view.group[q+6])
            & view.radar_ok[q//5] & (view.pose[q, 3] < 1.65))
    q, ray, lo, hi = q[good], ray[good], lo[good], hi[good]
    if not len(q):
        return
    before, after, kinds, use = _kinematics(view, q, ray)
    rows = np.flatnonzero(use)
    pre, post = q[rows]-lo[rows]-1, hi[rows]-q[rows]-1
    left = np.where(before.hits[rows, pre], lookup[lo[rows], before.rays[rows, pre]], -1)
    right = np.where(after.hits[rows, post], lookup[hi[rows], after.rays[rows, post]], -1)
    idx = np.where(kinds[rows] == "release", left,
                   np.where(kinds[rows] == "reception", right, np.where(pre <= post, left, right)))
    for row, body in zip(rows[idx >= 0], idx[idx >= 0], strict=True):
        other = hi[row] if t[body] < q[row] else lo[row]
        yield int(q[row]), int(ray[row]), body, int(other), before, after, row, str(kinds[row])


def _candidates(view, markers, body_clock):
    t, j, _, _, _ = markers
    before, after, kinds, use = _kinematics(view, t, j)
    for row in np.flatnonzero(use):
        yield int(t[row]), int(j[row]), row, None, before, after, row, str(kinds[row])
    yield from _between(view, markers, body_clock)


def _bracket(view, q, ray, stamp, body, foot, other, checks):
    """Two recorded boots bound the body. A chord can only veto an overlap."""
    second = next((point for i, _, point, _ in checks if i == other), None)
    if second is None:
        return
    u = (view.times[q]-view.times[stamp])/(view.times[other]-view.times[stamp])
    pos = view.floor[q, ray]
    centre = foot+u*(second-foot)
    if not 0. < u < 1. or _norm(pos-centre) > 1.31:
        return
    for i, target in ((stamp, foot), (other, second)):
        if _norm(pos-target) > 1.35+9.*abs(view.times[q]-view.times[i]):
            return
    # The impulse has no body measurement of its own. Preserve both
    # measured witnesses, never the temporary point along their chord.
    checks.append((int(stamp), int(body), foot, True))
    checks.sort(key=lambda c: abs(c[0]-q))
    return foot if stamp//5 == q//5 else second


def detect(track, source, *, view=None, trace=None):
    """Find local impulses from Observations or a verified ArchivePeaks bank."""
    if source is None:
        return ()
    if view is None:
        view = motion._view(track, source)
    else:
        times, legacy = motion._clock(track, source)
        if legacy != view.legacy or not np.array_equal(times, view.times, equal_nan=True):
            raise ValueError("Contact phases belong to another exposure clock")
    if trace is not None and getattr(source, "contact_feet", None) is not None:
        trusted = bound_feet(track, source, view, trace)
        body_clock, verified = trusted.body_clock, trusted.verified
    else:
        body_clock, verified = _body_clock(source, view)
    markers = _markers(source, view, body_clock, verified)
    t, _, k, foot, head = markers
    if not len(t):
        return ()
    direct = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
    supported = track.supported
    barrier = track.contact_blocked
    air_barrier = track.blocked | track.ball_disputed
    found = []
    for q, ray, origin, other, before, after, row, kind in _candidates(view, markers, body_clock):
        actual, actor = int(t[origin]), int(k[origin])
        high = bool(head[origin])
        stamps, slots = _path(row, q, ray, before, after)
        pixels = source.ball[stamps, slots, :2]
        if np.max(_norm(pixels-source.ball[q, ray, :2])) < 16.:
            continue
        path = tuple(zip(map(int, stamps), map(int, slots), strict=True))
        a, b = before.velocity[row], after.velocity[row]
        if not _ordered(view, q, path, a, b):
            continue
        depth = motion._depth(view, source, stamps, slots)
        if high and len(depth) < 3:
            continue
        position = foot[origin]
        checks = _feet(source, view, actual, actor, position, path, q, body_clock, verified)
        if other is not None:
            position = _bracket(view, q, ray, actual, actor, position, other, checks)
            if position is None:
                continue
        contact = _contact(view, q, ray, position, kind, high, depth, checks)
        if contact is None:
            continue
        kind, xy, basis, vectors = contact
        if basis == "measured_boot" and not _departure(source, view, q, ray, path, checks, kind, a, b):
            continue
        if not in_bounds(xy) or not motion._registered(source, view, stamps):
            continue
        slot = _slot(track, view, q, xy, position, checks, high, direct, supported,
                     air_barrier if high else barrier)
        if slot is not None and not _same_ball(track, view, q, path, direct, slot, a, b):
            slot = None
        held = float((before.error[row]+after.error[row])*.5)
        if vectors is not None:
            a, b = vectors
        found.append(Pivot(q//5, q, float(view.times[q]), kind, _pair(xy), (actual, actor), slot,
                           _pair(a), _pair(b), path, depth, held,
                           tuple((e, body) for e, body, _, _ in checks), basis))
    return _filter(found)


@dataclass(frozen=True, slots=True)
class TouchLeg:
    """A measured arrival at or departure from a controlled boot.

    Velocities follow the presentation clock, including for arrivals.
    A matching pivot is identified by its exposure to avoid a second vote.
    """
    exposure: int
    time: float
    velocity: tuple[float, float]
    references: tuple[tuple[int, int], ...]
    boot: tuple[int, int]
    separation: float
    held_error: float
    pivot: int | None

    def audit(self):
        return dict(exposure=self.exposure, velocity=tuple(round(x, 3) for x in self.velocity),
                    references=self.references, boot=self.boot, separation=round(self.separation, 3),
                    held_error=round(self.held_error, 3), pivot=self.pivot)


@dataclass(frozen=True, slots=True)
class TouchInterval:
    """Consecutive actual co-moving contacts. Both ends are inclusive.

    Each contact is (exposure, body index, ball index). A missing leg is
    unknown, never evidence of a failed pass, tackle or retained control.
    """
    first: int
    last: int
    slot: int
    contacts: tuple[tuple[int, int, int], ...]
    approach: TouchLeg | None
    departure: TouchLeg | None

    def audit(self):
        return dict(clock="source_grid", first=self.first, last=self.last, slot=self.slot,
                    contacts=self.contacts,
                    approach=None if self.approach is None else self.approach.audit(),
                    departure=None if self.departure is None else self.departure.audit())


def _screen_quality(source, view, readings):
    """Detect forward clock progress in actual pixels, independent of the pan."""
    rays = readings.ray
    q = np.arange(len(rays))
    xy = source.ball[q, rays, :2].astype(float)
    eligible = (rays >= 0)
    # A robust mobile five-frame micro-trajectory must visit at least four
    # nonduplicate bearings in temporal order. Its cadence is not fixed.
    a = q[:-4]
    b = a+4
    dt = view.times[b]-view.times[a]
    valid = (eligible[a] & eligible[b] & (view.group[a] == view.group[b])
             & (dt > .08) & (dt < .185))
    a, b = a[valid], b[valid]
    span = view.times[b]-view.times[a]
    phases = a[:, None]+np.arange(5)
    delta = xy[b]-xy[a]
    distance = _norm(delta)
    offset = xy[phases]-xy[a, None]
    direction = delta/np.maximum(.01, distance[:, None])
    progress = np.sum(offset*direction[:, None], axis=2)
    fraction = (view.times[phases]-view.times[a, None])/span[:, None]
    expected = fraction[..., None]*delta[:, None]
    residual = _norm(offset-expected)
    present = eligible[phases]
    displacement = np.diff(progress)
    consecutive = present[:, 1:] & present[:, :-1]
    measured = (displacement > .36) & consecutive
    forward = (displacement > -.45) | ~consecutive
    ordered = ((distance > 2.2) & (present.sum(1) >= 4) & forward.all(1)
               & (measured.sum(1) >= 2)
               & ((residual*present).sum(1) < np.maximum(3.2, distance*.43)))
    out = np.zeros(len(rays), bool)
    out[phases[ordered]] = True
    return out


def _camera_progress(source, path):
    q, j = np.asarray(path).T
    p = source.ball[q, j, :2]
    delta = p[-1]-p[0]
    distance = _norm(delta)
    if distance < 10.:
        return False
    steps = np.diff(p, axis=0)
    along = steps@(delta/distance)
    return (np.count_nonzero(along > .8) >= 4 and np.min(along) > -.6
            and distance >= .80*_norm(steps).sum())


def _anchored(source, view, stamps):
    if view.legacy:
        actual = stamps
    else:
        first = ((stamps[0]-2)//5)*5+2
        last = ((stamps[-1]+2)//5)*5+2
        actual = np.arange(first, last+1, 5)
    return motion._registered(source, view, actual)


def _co_moving(track, view, trace, readings):
    """Require three actual, unopposed observations over a tenth of a second."""
    from .contact import grounded

    r = readings
    centre, clash = grounded(track, track.direct, track.contact_blocked, track.boundaries)
    owner = trace.owner
    known = r.slot >= 0
    conflict = known & (owner >= 0) & (r.slot != owner)
    near = centre.repeat(5)
    conflict |= known & (near >= 0) & (r.slot != near)
    blocked = conflict | r.contested | (clash | track.contact_blocked).repeat(5)
    # A missing raw exposure can be withheld, a run of missing balls cannot.
    absent = r.ray < 0
    blocked[1:] |= absent[1:] & absent[:-1]
    q = np.flatnonzero(known & ~blocked)
    if len(q) < 3:
        return ()
    slot = r.slot[q]
    xy = view.floor[q, r.ray[q]]
    boot = r.boot[q]
    relative = xy-boot
    times = view.times[q]
    clock = np.diff(times)
    split = ((np.diff(q) > 4) | (np.diff(slot) != 0) | (np.diff(view.group[q]) != 0)
             | (np.diff(blocked.cumsum()[q]) != 0) | (clock <= .012) | (clock > .152)
             | (_norm(np.diff(boot, axis=0)) > 10.5*clock+.35)
             | (_norm(np.diff(relative, axis=0)) > .45+5.0*clock))
    for delay in (1, 2, 3):
        at = np.minimum(q[:-1]+delay, q[1:])
        split |= (owner[at] >= 0) & (owner[at] != slot[:-1])
    groups = np.r_[0, split.cumsum()]
    stable = np.zeros(len(q), bool)
    for count in (3, 4, 5):
        if len(q) < count:
            break
        a = np.arange(len(q)-count+1)
        b = a+count-1
        span = times[b]-times[a]
        valid = ((groups[a] == groups[b]) & (span >= .095) & (span <= .235)
                 & (_norm(xy[b]-xy[a]) <= 10.5*span)
                 & (_norm(relative[b]-relative[a]) <= .23+3.1*span))
        starts = a[valid]
        windows = starts[:, None]+np.arange(count)
        close = _norm(relative[windows])
        inside = ((close.mean(1) <= .87) & (close.min(1) <= .68)
                  & (q[windows]%5 != 2).any(1))
        stable[windows[inside]] = True
    bounds = np.flatnonzero(np.r_[True, split | ~stable[:-1] | ~stable[1:], True])
    return tuple(q[start:stop] for start, stop in zip(bounds[:-1], bounds[1:], strict=True)
                 if stop-start >= 3 and stable[start])


def _end_boot(track, source, view, readings, q, j, path, sign, direct, supported):
    """Check that the fast leg actually clears the same recorded boot."""
    origin = readings.boot[q]
    old = exposure_feet(source, q, view.legacy)[readings.body[q]]
    initial = _norm(view.floor[q, readings.ray[q]]-origin)
    for phase, ray in sorted(path, key=lambda a: -sign*(a[0]-q)):
        if sign*(phase-q) < 3:
            return
        if not view.legacy and phase%5 != 2:
            continue
        bodies = exposure_feet(source, phase, view.legacy)
        if bodies is None:
            continue
        a, rem = divmod(phase-2, 5)
        b = a+int(rem > 0)
        if not direct[a, j] or not direct[b, j]:
            continue
        u = 0. if a == b else (view.times[phase]-view.times[5*a+2])/(view.times[5*b+2]-view.times[5*a+2])
        players = track.xy[a, :22]+u*(track.xy[b, :22]-track.xy[a, :22])
        foot = ground(bodies[:, :2], view.pose[phase])
        distance = _norm(foot-players[j])
        credible = ((bodies[:, 3] >= .53) & (bodies[:, 2] >= .72*old[2])
                    & (bodies[:, 2] <= 1.4*old[2]) & np.isfinite(distance))
        costs = np.where(credible, distance, np.inf)
        k = int(costs.argmin())
        if costs[k] > 1.18 or np.partition(costs, 1)[1] < costs[k]+.48:
            continue
        actual = foot[k]
        other = supported[a, :22] & supported[b, :22]
        other[j] = False
        elapsed = abs(view.times[phase]-view.times[q])
        if ((other & (_norm(players-actual) < costs[k]+.50)).any()
                or _norm(actual-origin) > .42+10.5*elapsed):
            continue
        gap = _norm(actual-view.floor[phase, ray])
        if gap >= 1.65 and gap-initial >= 1.0:
            return (int(phase), k), float(gap)
        return


def _edges(track, source, view, readings, runs, pivots, sign, direct, supported):
    candidates = []
    for i, stamps in enumerate(runs):
        edge = stamps[-1] if sign > 0 else stamps[0]
        for q in stamps[abs(stamps-edge) <= 2]:
            if (q+6*sign < 0 or q+6*sign >= len(view.times)
                    or view.group[q] != view.group[q+6*sign]):
                continue
            sequence = stamps[((q-stamps)*sign >= 0) & (abs(q-stamps) <= 7)]
            if len(sequence) >= 3 and np.ptp(view.times[sequence]) >= .095:
                candidates.append((i, int(q), sequence))
    if not candidates:
        return {}
    phases = np.array([c[1] for c in candidates])
    leg = _leg(view, phases, readings.ray[phases], sign)
    best = {}
    kind = "release" if sign > 0 else "reception"
    blocked = track.contact_blocked
    for row in np.flatnonzero(leg.good & (_norm(leg.velocity) >= 8.0)):
        i, q, stable = candidates[row]
        j = int(readings.slot[q])
        ray = int(readings.ray[q])
        speed = leg.velocity[row]
        before = view.floor[stable, readings.ray[stable]]-view.floor[q, ray]
        times = view.times[stable]-view.times[q]
        slow = times @ before/(times @ times)
        if _norm(speed)-_norm(slow) < 3.2 or _norm(speed-slow) < 4.8:
            continue
        hits = leg.hits[row]
        stamps = q+sign*np.arange(1, 7)[hits]
        slots = leg.rays[row, hits]
        actual = readings.ray[stamps]
        if (np.any((actual >= 0) & (actual != slots)) or (actual >= 0).sum() < 4
                or actual[-1] < 0 or blocked[stamps//5].any()
                or np.any(readings.contested[stamps])
                or np.any((readings.slot[stamps] >= 0) & (readings.slot[stamps] != j))):
            continue
        distance = _norm(view.floor[stamps[-1], slots[-1]]-view.floor[q, ray])
        if distance < 1.65:
            continue
        path = tuple(sorted([(q, ray), *zip(map(int, stamps), map(int, slots), strict=True)]))
        if not _camera_progress(source, path):
            continue
        if not _ordered(view, q, path, slow if sign > 0 else speed, speed if sign > 0 else slow):
            continue
        if not motion._registered(source, view, np.unique(np.r_[stable, stamps])):
            continue
        witness = _end_boot(track, source, view, readings, q, j, path, sign, direct, supported)
        if witness is None:
            continue
        near = [p for p in pivots if abs(p.exposure-q) <= 4]
        if len(near) > 1 or any((p.slot is not None and p.slot != j)
                               or p.kind not in (kind, "turn") for p in near):
            continue
        overlap = near[0].exposure if near else None
        new = TouchLeg(q, float(view.times[q]), _pair(speed), path, *witness,
                       float(leg.error[row]), overlap)
        if i not in best or new.held_error < best[i].held_error:
            best[i] = new
    return best


def transitions(track, source, trace, *, view=None, pivots=()):
    """Measured contact intervals and optional independently observed edges.

    This requires inter-tick camera feet. The earlier five-phase bracket
    by itself remains useful as a veto, never as a new measured contact.
    """
    if source is None or trace is None:
        return ()
    times, legacy = motion._clock(track, source)
    if (trace.cadence != (2 if legacy else 1) or trace.owner.shape != times.shape
            or not np.array_equal(trace.timestamps, times, equal_nan=True)):
        raise ValueError("Contact trace belongs to another exposure clock")
    if view is None:
        view = motion._view(track, source)
    elif legacy != view.legacy or not np.array_equal(view.times, times, equal_nan=True):
        raise ValueError("Contact phases belong to another exposure clock")
    if not legacy and getattr(source, "contact_feet", None) is None:
        return ()
    readings = bound_feet(track, source, view, trace)
    runs = _co_moving(track, view, trace, readings)
    runs = tuple(x for x in runs if _anchored(source, view, x))
    if not runs:
        return ()
    direct = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
    supported = track.supported
    arms = [_edges(track, source, view, readings, runs, pivots, sign, direct, supported)
            for sign in (-1, 1)]
    moving = _screen_quality(source, view, readings)
    out = []
    for i, stamps in enumerate(runs):
        if i not in arms[0] and i not in arms[1]:
            if np.count_nonzero(moving[stamps]) < max(3, .60*len(stamps)):
                continue
            body = readings.boot[stamps]
            beam = view.floor[stamps, readings.ray[stamps]]
            foot_motion, ball_motion = body[-1]-body[0], beam[-1]-beam[0]
            span = view.times[stamps[-1]]-view.times[stamps[0]]
            if (min(_norm(foot_motion), _norm(ball_motion)) < .26
                    or foot_motion@ball_motion < .42*_norm(foot_motion)*_norm(ball_motion)
                    or _norm(foot_motion-ball_motion) > 4.2*span):
                continue
        contacts = tuple((int(q), int(readings.body[q]), int(readings.ray[q])) for q in stamps)
        out.append(TouchInterval(int(stamps[0]), int(stamps[-1]), int(readings.slot[stamps[0]]),
                                 contacts, arms[0].get(i), arms[1].get(i)))
    return tuple(out)


def _touch_checks(track, source, view, readings, q, slot, direct, path):
    """Confirm a moving boot again near its own measured player trajectory.

    Looking up the body nearest to the *initial* contact location can
    silently switch players after a fast first-time strike. Use the other
    direct positions of the same anonymous slot only to select measured
    feet. Keep an ambiguous or missing match out of the evidence.
    """
    refs = dict(path)
    evidence = []
    at = track.time
    for u in range(q-6, q+7):
        if u == q or u not in refs or not readings.body_clock[u]:
            continue
        lo, part = divmod(u-2, 5)
        hi = lo + int(part > 0)
        if (lo < 0 or hi >= len(at) or view.group[u] != view.group[q]
                or view.group[lo*5+2] != view.group[q]
                or view.group[hi*5+2] != view.group[q]
                or not direct[lo, slot] or not direct[hi, slot]):
            continue
        when = view.times[u]
        fraction = (when-at[lo])/(at[hi]-at[lo]) if hi > lo else 0.
        if not 0. <= fraction <= 1.:
            continue
        focus = track.xy[lo, slot] + fraction*(track.xy[hi, slot]-track.xy[lo, slot])
        body = exposure_feet(source, u, view.legacy)
        if body is None:
            continue
        feet = ground(body[:, :2], view.pose[u])
        distance = _norm(feet-focus)
        usable = (body[:, 3] > .57) & (body[:, 2] >= 15.) & (body[:, 2] <= 95.)
        if readings.verified is not None and u%5 != 2:
            usable &= readings.verified[u, :len(usable)]
        cost = np.where(usable, distance, np.inf)
        index = int(cost.argmin())
        if cost[index] > 1.16 or np.partition(cost, 1)[1] < cost[index] + .48:
            continue
        gap = _norm(feet[index]-view.floor[u, refs[u]])
        evidence.append((u, index, feet[index], bool(gap <= 1.4)))
    return evidence


def accelerations(track, source, trace, *, view=None):
    """Return one-touch acceleration evidence without choosing a shot.

    A moving incoming pass can be struck in almost the same direction.
    The ordinary release and turn readers intentionally exclude that case.
    Here a direct optical contact must be bound to the same current foot
    and slot in both the trace and a fresh geometric check. The optical
    legs each need held exposures and unambiguous measured separation.
    """
    if source is None or trace is None:
        return ()
    times, legacy = motion._clock(track, source)
    if (trace.cadence != (2 if legacy else 1) or trace.owner.shape != times.shape
            or not np.array_equal(trace.timestamps, times, equal_nan=True)):
        raise ValueError("Contact trace belongs to another exposure clock")
    if view is None:
        view = motion._view(track, source)
    elif legacy != view.legacy or not np.array_equal(view.times, times, equal_nan=True):
        raise ValueError("Contact phases belong to another exposure clock")
    readings = bound_feet(track, source, view, trace)
    q = np.arange(len(times))
    found = (readings.body_clock & ~readings.contested & (readings.slot >= 0)
             & (readings.slot == trace.owner) & (readings.ray >= 0) & (readings.body >= 0)
             & (q >= 6) & (q+6 < len(q)))
    q = q[found]
    valid = (view.group[q-6] == view.group[q+6]) & (view.pose[q, 3] < 1.65)
    q = q[valid]
    if not len(q):
        return ()
    j = readings.ray[q]
    same = (_norm(trace.ball[q]-view.floor[q, j]) < .52) & (view.quality[q, j] >= .68)
    q, j = q[same], j[same]
    if not len(q):
        return ()
    before, after, _, _ = _kinematics(view, q, j)
    a, b = before.velocity, after.velocity
    left, right = _norm(a), _norm(b)
    cosine = (a*b).sum(1)/np.maximum(.1, left*right)
    quick = ((left >= 9.) & (right >= 18.) & (right < 42.) & (right-left > 9.)
             & (right > 1.55*left) & (cosine >= .76)
             & before.good & after.good)
    if not quick.any():
        return ()
    direct = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
    supported = track.supported
    barrier = track.contact_blocked
    results = []
    for row in np.flatnonzero(quick):
        at, ray = int(q[row]), int(j[row])
        slot = int(readings.slot[at])
        foot = readings.boot[at]
        point = view.floor[at, ray]
        body = int(readings.body[at])
        if _norm(foot-point) > 1.0 or not in_bounds(point):
            continue
        stamps, slots = _path(row, at, ray, before, after)
        path = tuple(zip(map(int, stamps), map(int, slots), strict=True))
        if (len(stamps) < 11 or not _ordered(view, at, path, a[row], b[row])
                or not _same_ball(track, view, at, path, direct, slot, a[row], b[row])
                or not motion._registered(source, view, stamps)):
            continue
        # Both endpoints must be real. An already controlled dribble or
        # co-moving shirt peak is not a first-time redirection.
        if (np.any(trace.owner[at-6:at-2] == slot)
                or np.any(trace.owner[at+3:at+7] == slot)
                or _norm(view.floor[stamps[0], slots[0]]-foot) < 1.65
                or _norm(view.floor[stamps[-1], slots[-1]]-foot) < 2.8):
            continue
        depth = motion._depth(view, source, stamps, slots)
        if any(abs(d.exposure-at) <= 1 and (d.z > .69 or _norm(d.xy-foot) > 1.7)
               for d in depth):
            continue
        checks = _touch_checks(track, source, view, readings, at, slot, direct, path)
        actor = _slot(track, view, at, point, foot, checks, False, direct, supported, barrier)
        if (actor != slot or not _departure(source, view, at, ray, path, checks,
                                             "one_touch", a[row], b[row])):
            continue
        held = float(max(before.error[row], after.error[row]))
        results.append(Pivot(at//5, at, float(times[at]), "one_touch", _pair(point),
                             (at, body), slot, _pair(a[row]), _pair(b[row]), path, depth, held,
                             tuple((i, k) for i, k, _, _ in checks), "measured_boot"))
    return tuple(p for p in _filter(results) if p.slot is not None)
