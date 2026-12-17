"""Opposing changes on the observed ball and camera-boot clock.

Only an already observed candidate pair is queried. A release reading can
veto a claimed tackle, but it does not establish a pass, shot or intention.
A paired exchange describes a change at close quarters. It cannot replace
a control spell, an identity check or the opportunity denominator.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..tracking.ball import ground
from . import contact, contact_motion, goal_motion


SEPARATED = 1       # A fast, free segment before the challenger reaches it.
PAIRED = 2          # Both boots reach the ball between observed controls.
THIRD_BOOT = 3      # An independent third foot enters the same contest.
INCOMPATIBLE = 4    # Positive paths disagree about who or what was involved.


def _norm(v):
    return np.sqrt(v[..., 0]**2+v[..., 1]**2)


@dataclass(frozen=True, slots=True)
class Change:
    code: int
    start: int
    end: int
    carrier: int
    challenger: int
    references: tuple[tuple[int, int], ...]
    boots: tuple[tuple[int, int, int, int], ...]
    challenge: tuple[tuple[int, int, int, int], ...] = ()
    velocity: tuple[float, ...] = ()
    conflicts: tuple[int, ...] = ()
    pivot: int = -1

    @property
    def kind(self):
        if self.code == SEPARATED:
            return "release"
        if self.code == PAIRED:
            return "exchange"
        return "conflict"

    def audit(self):
        """Numerical exposure references, never shirt or account identities.

        The endpoints are 6 Hz control ticks. All other references are
        30 Hz (exposure, ball), (exposure, camera body, anonymous slot, ball)
        or a simultaneous (exposure, body, body, ball) pair. The two bodies of
        a challenge need not be uniquely ordered during physical overlap.
        The pivot is the measured response or separation, or -1 if absent.
        """
        return dict(code=self.code, endpoints=(self.start, self.end),
                    slots=(self.carrier, self.challenger), ball=self.references, pivot=self.pivot,
                    boots=self.boots, challenge=self.challenge,
                    velocity=tuple(round(x, 3) for x in self.velocity), conflicts=self.conflicts)


@dataclass(frozen=True, slots=True)
class _Foot:
    q: int
    k: int
    slot: int
    gap: float
    ray: int

    @property
    def ref(self):
        return self.q, self.k, self.slot, self.ray


def _two_feet(rows):
    """The same person must be seen twice, at least two source phases apart."""
    return any(2 <= h.q-f.q <= 4 for i, f in enumerate(rows) for h in rows[i+1:])


class Evidence:
    def __init__(self, track=None, source=None, trace=None, view=None, readings=None,
                 pivots=(), intervals=()):
        self.track, self.source, self.trace = track, source, trace
        self.view, self.read = view, readings
        self.pivots, self.intervals = pivots, intervals
        if track is None:
            return
        self.direct = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
        self.supported = track.supported
        self.blocked = track.contact_blocked
        self.cut = track.boundaries
        self.time = track.time
        self._moving = None
        self.grounded, _ = contact.grounded(track, track.direct, self.blocked, self.cut)

    def _feet(self, stamps, left, right):
        """Unique slot support and unordered pairs during the overlap itself."""
        view = self.view
        result, paired = [], []
        for phase in stamps[self.read.body_clock[stamps]]:
            q = int(phase)
            a, part = divmod(q-2, 5)
            b = a+int(part != 0)
            if a < 0 or b >= len(self.time):
                continue
            u = 0. if a == b else (view.times[q]-self.time[a])/(self.time[b]-self.time[a])
            players = self.track.xy[a, :22]+u*(self.track.xy[b, :22]-self.track.xy[a, :22])
            both = self.supported[a, :22] & self.supported[b, :22]
            eligible = self.direct[a, :22] & self.direct[b, :22]
            raw = contact_motion.exposure_feet(self.source, q, view.legacy)
            if raw is None:
                continue
            foot = ground(raw[:, :2], view.pose[q])
            point = view.floor[q, self.read.ray[q]]
            gap = _norm(foot-point)
            visible = ((raw[:, 3] >= .53) & (raw[:, 2] >= 14.) & (raw[:, 2] <= 95.)
                       & np.isfinite(gap))
            if not view.legacy and q%5 != 2:
                visible &= self.read.verified[q]
            if not visible.any():
                continue
            d = _norm(foot[:, None]-players[None])
            distance = np.where(visible[:, None] & both[None], d, np.inf)
            # A mutual nearest neighbour must be unambiguous in both
            # directions. A single measured foot cannot confirm two slots.
            best = distance.argmin(1)
            rival = np.partition(distance, 1, axis=1)[:, 1]
            close = np.flatnonzero(visible & (gap <= 4.))
            for k in close:
                j = int(best[k])
                cost = distance[k, j]
                if (not eligible[j] or cost > 1.28 or rival[k] < cost+.43
                        or distance[:, j].argmin() != k
                        or (len(distance) > 1 and np.partition(distance[:, j], 1)[1] < cost+.36)):
                    continue
                result.append(_Foot(q, int(k), j, float(gap[k]), int(self.read.ray[q])))
            # A tackle can bring two bodies close enough to make their
            # ordering ambiguous. Keep the pair, never label the crossing.
            near = np.flatnonzero(visible & (gap <= 1.58))
            if len(near) != 2 or not (both[left] and both[right]):
                continue
            x, y = near
            if min(gap[x], gap[y]) > .93 or _norm(foot[x]-foot[y]) < .49:
                continue
            other = both.copy()
            other[[left, right]] = False
            if (_norm(players[other]-point) < 1.95).any():
                continue
            score = min(max(d[x, left], d[y, right]), max(d[x, right], d[y, left]))
            if score <= 1.32:
                paired.append((q, int(x), int(y)))
        return result, tuple(paired)

    def _coupled(self, rows):
        """A passing ball near a stationary player must not imply control."""
        for n, anchor in enumerate(rows):
            for other in rows[n+1:]:
                lo, hi = anchor.q, other.q
                # A pair of ordinary 6 Hz centres is not a high-rate
                # control observation. Require a real intervening shoe.
                if not 2 <= hi-lo <= 4:
                    continue
                dt = self.view.times[hi]-self.view.times[lo]
                if not .045 <= dt <= .19:
                    continue
                travel = self.view.floor[hi, self.read.ray[hi]]-self.view.floor[lo, self.read.ray[lo]]
                boot = self.read.boot[hi]-self.read.boot[lo]
                if (_norm(travel) < 10.5*dt and _norm(boot) < 10.5*dt+.30
                        and _norm(travel-boot) <= .18+3.0*dt):
                    return True
        return False

    def _response(self, stamps, pairs):
        """Demand a visible change of ball motion at the simultaneous boots."""
        v, r = self.view, self.read
        # At the precise moment of contact the two silhouettes can merge.
        # Test real ball exposures bound by nearby observed pairs, never an
        # interpolated point on a player's path.
        paired = np.asarray([p[0] for p in pairs])
        choices = stamps[(stamps >= paired[0]) & (stamps <= paired[-1])]
        for q in choices[np.min(abs(choices[:, None]-paired), axis=1) <= 2]:
            velocities = []
            for sign in (-1, 1):
                offsets = sign*(stamps-q)
                observed = stamps[(offsets > 0) & (offsets <= 5)]
                if len(observed) < 3 or max(abs(observed-q)) < 4:
                    break
                dt = v.times[observed]-v.times[q]
                xy = v.floor[observed, r.ray[observed]]-v.floor[q, r.ray[q]]
                velocity = dt @ xy/(dt @ dt)
                if _norm(xy-dt[:, None]*velocity).max() > .52:
                    break
                velocities.append(velocity)
            if len(velocities) != 2:
                continue
            before, after = velocities
            if _norm(after-before) >= 3.8 and max(_norm(before), _norm(after)) >= 3.5:
                return int(q), tuple(map(float, np.r_[before, after]))
        return ()

    def _departure(self, a, b, j, k, stamps, feet, close):
        """Observe free ball motion *before* an opposing boot enters reach."""
        view = self.view
        centre = 5*a+2
        end = 5*b+2
        carrier = [f for f in close if f.slot == j and centre-8 <= f.q <= centre+2]
        arrival = [f for f in close if f.slot == k and end-2 <= f.q <= end+8]
        if not carrier or not arrival:
            return
        starts = stamps[(stamps >= centre-3) & (stamps <= centre+2)
                        & (stamps+6 <= min(end+1, arrival[0].q))]
        if not len(starts):
            return
        starts = starts[view.group[starts] == view.group[starts+6]]
        if not len(starts):
            return
        arms = contact_motion._leg(view, starts, self.read.ray[starts], 1)
        for row in np.flatnonzero(arms.good & (_norm(arms.velocity) > 10.5)):
            q = int(starts[row])
            prior = [f for f in carrier if q-8 <= f.q <= q+1]
            if not prior:
                continue
            valid = arms.hits[row]
            exposure = q+np.arange(1, 7)[valid]
            rays = arms.rays[row, valid]
            if not np.all(self.read.ray[exposure] == rays):
                continue
            path = ((q, int(self.read.ray[q])), *zip(map(int, exposure), map(int, rays), strict=True))
            speed = arms.velocity[row]
            if (not contact_motion._camera_progress(self.source, path)
                    or not contact_motion._ordered(view, q, path, np.zeros(2), speed)):
                continue
            opponents = [f for f in feet if f.slot == k and q-1 <= f.q <= q+4]
            if (not _two_feet(opponents) or min(f.gap for f in opponents) < 1.62
                    or max(f.gap for f in opponents) < 1.95):
                continue
            away = [f for f in feet if f.slot == j and q+4 <= f.q <= q+7
                    and f.gap >= max(1.7, prior[-1].gap+1.)]
            if not away or arrival[0].q < away[0].q-1:
                continue
            witnesses = [prior[-1], *opponents, away[0], arrival[0]]
            return path, tuple(f.ref for f in witnesses), tuple(map(float, speed))

    def between(self, a, b, j, k):
        """Query a proposed opposing transition at inclusive 6 Hz endpoints."""
        a, b, j, k = map(int, (a, b, j, k))
        if (self.track is None or not 0 <= a < b < len(self.time) or not 0 <= j < 22
                or not 0 <= k < 22 or j//11 == k//11 or self.time[b]-self.time[a] > .91
                or self.cut[a+1:b+1].any() or self.blocked[a:b+1].any()
                or self.grounded[a] != j or self.grounded[b] != k
                or not self.direct[a, j] or not self.direct[b, k]
                or not self.direct[a:b+1, 22].all()):
            return
        start, end = 5*a+2, 5*b+2
        v, r = self.view, self.read
        if v.group[start] != v.group[end]:
            return
        lo, hi = max(0, start-8), min(len(v.times), end+9)
        stamps = np.arange(lo, hi)
        stamps = stamps[(v.group[stamps] == v.group[start]) & (r.ray[stamps] >= 0)]
        middle = stamps[(stamps >= start) & (stamps <= end)]
        if (len(middle) < .65*(end-start+1) or np.diff(middle).max(initial=0) > 4
                or not goal_motion._registered(self.source, v, stamps)):
            return
        if self._moving is None:
            self._moving = contact_motion._screen_quality(self.source, v, r)
        feet, paired = self._feet(stamps, j, k)
        turning = np.count_nonzero(self._moving[stamps]) >= max(5, .45*len(stamps))
        close = [f for f in feet if r.slot[f.q] == f.slot and r.body[f.q] == f.k
                 and self.trace.owner[f.q] in (-1, f.slot)]
        refs = tuple((int(q), int(r.ray[q])) for q in middle)
        around = [f for f in feet if start-1 <= f.q <= end+2]
        for other in sorted({f.slot for f in around if f.slot not in (j, k)}):
            third = [f for f in around if f.slot == other and f.gap <= 1.30]
            if turning and _two_feet(third) and min(f.gap for f in third) <= .95:
                return Change(THIRD_BOOT, a, b, j, k, refs, tuple(f.ref for f in third))
        approach = self._departure(a, b, j, k, stamps, feet, close)
        if approach is not None:
            path, boots, speed = approach
            return Change(SEPARATED, a, b, j, k, path, boots, velocity=speed, pivot=path[0][0])
        if not turning or not self.direct[[a, b]][:, [j, k]].all():
            return
        observed = [f for f in close if f.slot == j and start-8 <= f.q <= start+2]
        received = [f for f in close if f.slot == k and end-2 <= f.q <= end+8]
        if (not self._coupled(observed) or not self._coupled(received)
                or observed[-1].q >= received[0].q):
            return
        contact_pair = tuple(p for p in paired if observed[-1].q <= p[0] <= received[0].q)
        if not contact_pair or (not v.legacy and not any(p[0]%5 != 2 for p in contact_pair)):
            return
        lower, upper = observed[-1].q, received[0].q
        ix = np.arange(lower, upper+1)
        other = self.trace.owner[ix]
        owners = r.slot[ix]
        if (np.any((other >= 0) & (other != j) & (other != k))
                or np.any((owners >= 0) & (owners != j) & (owners != k))):
            return
        measured = ix[r.ray[ix] >= 0]
        if len(measured) < .72*len(ix) or np.diff(measured).max(initial=0) > 3:
            return
        before = v.floor[lower, r.ray[lower]]
        after = v.floor[upper, r.ray[upper]]
        dt = v.times[upper]-v.times[lower]
        if dt < .08 or dt > .80 or _norm(after-before) > min(4.0, 8.5*dt):
            return
        response = self._response(stamps, contact_pair)
        if not response:
            return
        pivot, velocity = response
        # Include every ray used to estimate the local motion response,
        # even if it is just outside the original control window.
        actual = stamps[((stamps >= start) & (stamps <= end)) | (abs(stamps-pivot) <= 5)]
        refs = tuple((int(q), int(r.ray[q])) for q in actual)
        prior = {int(p.exposure) for p in self.pivots if p.kind == "release" and p.slot == j
                 and lower-3 <= p.exposure < upper}
        known = {int(x.departure.exposure) for x in self.intervals if x.slot == j
                 and x.departure is not None and lower-3 <= x.departure.exposure < upper}
        conflicts = tuple(sorted(prior | known))
        code = INCOMPATIBLE if conflicts else PAIRED
        boots = tuple(f.ref for f in observed+received)
        pairs = tuple((*p, int(r.ray[p[0]])) for p in contact_pair)
        return Change(code, a, b, j, k, refs, boots, pairs, velocity, conflicts, pivot)


def assess(track, source, trace, *, view=None, pivots=(), intervals=()):
    """Bind the physical evidence once. No high-rate boot stream means unknown."""
    if source is None or trace is None:
        return Evidence()
    times, legacy = goal_motion._clock(track, source)
    if view is None:
        view = goal_motion._view(track, source)
    elif legacy != view.legacy or not np.array_equal(times, view.times, equal_nan=True):
        raise ValueError("Exchange phases belong to another exposure clock")
    if not legacy and getattr(source, "contact_feet", None) is None:
        return Evidence()
    readings = contact.bound_feet(track, source, view, trace)
    return Evidence(track, source, trace, view, readings, pivots, intervals)
