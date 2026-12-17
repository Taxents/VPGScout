"""Read shots backwards from measured arrivals, independently of possession spells.

A score marker can settle the outcome of a measured strike. It cannot provide
a missing launch, resolve a contested touch, or turn a cross into an attempt.
Anonymous candidates are for diagnostic review only, never individual credit.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

import numpy as np

from ..tracking.timeline import AIR
from . import contact, contact_motion, goal_motion


@dataclass(frozen=True, slots=True)
class Attempt:
    start: int
    end: int
    side: int
    slot: int | None
    outcome: str
    reason: str
    data: dict
    verified: bool = False
    keeper: int | None = None
    save_at: int | None = None
    save_end: int | None = None
    goal_at: int | None = None


@dataclass(frozen=True, slots=True)
class Intent:
    """Initial travel in the attacking team's 105 by 68 metre frame."""
    origin: tuple[float, float]
    velocity: tuple[float, float]
    aim: float
    witnesses: tuple[int, int]

    @property
    def speed(self):
        return math.hypot(*self.velocity)


def controlled(view, spell, sign, until):
    """Freeze a grounded launch using just the first two measured positions.

    The receiving team, keeper, subsequent flight and board are deliberately
    absent from the inputs used here. A cut, another touch or missing initial
    evidence truncates the observation. No following action supplies a kick.
    """
    t, j = spell.last, spell.slot
    if (sign not in (-1, 1) or not view.direct[t, 22] or not view.direct[t, j]
            or view.no_ground[t] or _length(view.xy[t, j]-view.xy[t, 22]) > 2.15):
        return
    start = view.xy[t, 22]
    x, y = start if sign > 0 else (105.-start[0], 68.-start[1])
    if not (63. < x < 104.65 and abs(y-34.) < 19.):
        return
    a = b = None
    for k in range(t+1, min(t+4, until+1, view.n)):
        if not view.continuous(t, k) or not view.known[k, 22]:
            return
        if view.direct[k, 22]:
            if a is None:
                a = k
            else:
                b = k
                break
    if b is None:
        return
    dt = view.seconds[b]-view.seconds[t]
    if not .16 <= dt <= .54:
        return
    first = sign*(view.xy[a, 22]-start)
    last = sign*(view.xy[b, 22]-view.xy[a, 22])
    change = first+last
    dx, dy = change
    speed = _length(change)/dt
    if (dx <= .90 or not 8.5 <= speed <= 45. or _length(first) < .6
            or _length(last) < .6 or first@last < .48*_length(first)*_length(last)):
        return
    aim = float(y+dy*(105.-x)/dx)
    # A release nearly parallel to the goal line is usually a delivery
    # across the face. Keep it out of the spell fallback on either outcome.
    if (abs(aim-34.) > 7. or abs(dy) > 1.95*dx
            or (abs(y-34.) > 13. and speed < 17.)):
        return
    # A pass between two attackers often points at goal for the first
    # two observations. Its interception is not a blocked shot. Use only
    # the players and departure observed before deciding the outcome.
    remaining = (105.-x)*_length(change)/dx
    if remaining > 21. and (speed < 21. or (remaining > 31. and speed < 25.)):
        return
    team = np.arange(11*(j//11),11*(j//11+1))
    team = team[team != j]
    displacement = sign*(view.xy[t,team]-start)
    bearing = change/_length(change)
    along = displacement@bearing
    across = abs(displacement[:,0]*bearing[1]-displacement[:,1]*bearing[0])
    receivers = ((along > 1.8) & (along < remaining-.3)
                 & (across < np.minimum(3.75,1.55+.105*along)))
    if np.any(view.physical[t,team] & receivers):
        return
    return Intent((float(x), float(y)), tuple(map(float, change/dt)), aim, (a, b))


def first_approach(view, spell, sign, intent, end):
    """Keep the incoming flight only. A later kick cannot settle this one.

    Two points at the mouth, several seconds apart, can belong to entirely
    different players. Stop on the first stall, reversal or discontinuity.
    A nearby teammate on the incoming path vetoes personal shot credit.
    """
    t, j = spell.last, spell.slot
    if end < intent.witnesses[-1]:
        return ()
    mates = np.arange(11*(j//11),11*(j//11+1))
    mates = mates[mates != j]
    bearing = np.asarray(intent.velocity)/intent.speed
    previous = t
    observations = []
    for k in range(t+1, end+1):
        if (not view.continuous(t,k) or not view.known[k,22]
                or view.sign(k,j//11) != sign):
            break
        if not view.direct[k,22]:
            continue
        elapsed = view.seconds[k]-view.seconds[previous]
        step = sign*(view.xy[k,22]-view.xy[previous,22])
        if not .08 <= elapsed <= .43 or _length(step) > 46.*elapsed:
            break
        if k > intent.witnesses[-1] and (
                step@bearing < max(.2,4.2*elapsed) or step[0] < -.25
                or step@bearing < .43*_length(step)):
            break
        if not view.no_ground[k]:
            gap = np.linalg.norm(view.xy[k,mates]-view.xy[k,22],axis=1)
            if np.any((gap < 1.45) & view.physical[k,mates]):
                return ()
        observations.append(k)
        previous = k
        x = view.xy[k,22,0]
        if (x > 105.15 if sign > 0 else x < -.15):
            break
    if not observations or observations[-1] < intent.witnesses[-1]:
        return ()
    return tuple(observations)


def block_contact(view, spell, foot, sign, intent, path):
    """Require a threatening strike and a measured deflection at this defender.

    An opponent standing over the ball later is a possession observation.
    To credit a block, require a fast, still on-target arrival, an independent
    contact and an immediate, visible change of motion at that same boot.
    """
    b, k = foot.first, foot.slot
    if (b-spell.last > 7 or len(path) < 2 or path[-1] != b or path[-2] != b-1
            or intent.speed < 21. or abs(intent.aim-34.) > 3.66
            or b+1 >= view.n or not view.continuous(b-1,b+1)
            or not view.direct[b-1:b+2][:,[k,22]].all()
            or view.no_ground[b] or view.owner[b] != k
            or view.trace is None or not view.trace.support(b,k)
            or not view.identity.follows(b-1,b+1,k)):
        return False
    line = view.xy[b-1:b+2,22]
    dt = np.diff(view.seconds[b-1:b+2])
    if np.any((dt < .08) | (dt > .25)):
        return False
    incoming, leaving = sign*np.diff(line,axis=0)/dt[:,None]
    pace = _length(incoming)
    p = line[1] if sign > 0 else (105.,68.)-line[1]
    if (p[0] < 81. or incoming[0] < 11. or pace < 15.
            or abs(p[1]+(105.-p[0])*incoming[1]/incoming[0]-34.) > 3.66
            or _length(leaving) > .55*pace or incoming@leaving > .20*pace**2):
        return False
    gap = np.linalg.norm(view.xy[b,:22]-line[1],axis=1)
    known = view.physical[b,:22].copy()
    known[k] = False
    if gap[k] > 1.25 or np.any(known & (gap < max(1.7,gap[k]+.6))):
        return False
    keeper = view.keeper(b,k//11)
    return (keeper is not None and keeper != k and view.direct[b,keeper]
            and gap[keeper] > 2.45)


def _length(vector):
    return math.hypot(*vector)


def _impulse(before, after):
    """The ball must visibly change velocity, including on a first-time shot."""
    a, b = _length(before), _length(after)
    if not (a <= 45 and 10 <= b <= 45):
        return False
    turn = a >= 5 and before @ after < .70*a*b
    acceleration = b >= max(a+6.5, 1.53*a)
    return bool(turn or acceleration)


def _native(trace, tick, slot, sign, clock, outgoing):
    """Locate a velocity change at two or more distinct camera/foot contacts.

    The contact may fall between selected 6 Hz samples. Use the actual observed
    ball rays on each side, without manufacturing missing phases.
    """
    if trace is None:
        return None
    centre = 5*tick+2
    indices = np.arange(centre-2, centre+3)
    times, ball = trace.timestamps, trace.ball
    hits = indices[trace.owner[indices] == slot]
    if len(hits) < 2:
        return None
    best = None
    for q in hits:
        if not (np.isfinite(times[q]) and abs(times[q]-clock[tick]) <= .083):
            continue
        step=trace.cadence
        adjacent = hits[(abs(hits-q) == step) & (abs(times[hits]-times[q]) <= .051*step)
                        & ((times[hits]-times[q])*(hits-q) >= .015)]
        if not len(adjacent):
            continue
        # The same foot needs two real, measured exposures. Include no
        # observation beyond the tracked neighbours or across a cut.
        if not np.isfinite(ball[np.r_[q, adjacent]]).all():
            continue
        left = np.arange(centre-5, q-1)
        right = np.arange(centre+5, q+1, -1)

        def flank(rows, direction):
            dt = (times[rows]-times[q])*direction
            choices = rows[(dt >= .055) & (dt <= .20) & np.isfinite(ball[rows]).all(1)]
            if not len(choices):
                return
            k = choices[0]
            return sign*(ball[k]-ball[q])/(times[k]-times[q])

        before, after = flank(left, -1), flank(right, 1)
        if before is None or after is None or not _impulse(before, after):
            continue
        if after @ outgoing < .84*_length(after)*_length(outgoing):
            continue
        strength = _length(after-before)
        if best is None or best[0] < strength:
            best = (strength, int(q), int(len(hits)))
    return best


class _Reader:
    def __init__(self, track, direction, trace, finishes, keeper, observations=None, optical=None):
        self.trace, self.keeper = trace, keeper
        self.track,self.obs=track,observations
        self.optical,self.accelerations=optical,None
        self.n = len(track.pts)
        self.direction = np.asarray(direction)
        if self.direction.shape != (self.n,):
            raise ValueError("Shot directions do not match the track")
        if trace is not None and (len(trace.owner) != 5*self.n or
                trace.ball.shape != (5*self.n, 2) or len(trace.timestamps) != 5*self.n):
            raise ValueError("Shot exposures do not match the track")
        self.finishes = tuple(finishes)
        self.xy, self.clock = track.xy, track.time
        self.known = track.supported
        self.disputed = (track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) != 0
        self.direct = track.direct & ~self.disputed
        self.active = self.known[:, 22] & ~track.blocked & ~track.ball_disputed
        self.measured = self.active & self.direct[:, 22]
        self.ground = self.measured & ~track.contact_blocked
        self.air = ((track.flags & AIR) != 0) | (track.z > .60)
        self.z = track.z
        dt = np.diff(self.clock)
        travel = np.linalg.norm(np.diff(self.xy[:, 22], axis=0), axis=1)
        breaks = track.boundaries | ~self.active
        breaks[1:] |= (~self.active[:-1] | (dt < .08) | (dt > .25)
                       | (travel > 7.401) | (travel > 45*dt)
                       | (self.direction[1:] != self.direction[:-1]))
        self.group = np.cumsum(breaks)
        self.range = np.linalg.norm(self.xy[:, :22]-self.xy[:, 22:23], axis=2)
        self.range[~self.known[:, :22]] = np.inf
        self.near = np.argsort(self.range, axis=1, kind="stable")[:, :2]
        self.redirects = contact.redirections(track)

    def unique(self, t, j, radius):
        """A missing or disputed actor and a competing nearby foot both veto."""
        a, b = self.near[t]
        if (j != a or not self.direct[t, j] or self.range[t, j] > radius
                or self.range[t, b] <= self.range[t, j]+.55):
            return False
        # A player hidden exactly at contact is still a competing hypothesis.
        for k in (t-1, t+1):
            if k < 0 or k >= self.n or self.group[t] != self.group[k]:
                continue
            lost = ~self.known[t, :22] & self.known[k, :22]
            if lost.any() and np.any(np.linalg.norm(self.xy[k, :22][lost]-self.xy[t, 22], axis=1) < 2.4):
                return False
        return True

    def held(self, t, j):
        """An earlier measured close touch, not a ball crossing a runner."""
        for k in range(t-1, max(-1, t-4), -1):
            if (self.group[k] != self.group[t] or not self.ground[k] or self.disputed[k, j]
                    or self.near[k, 0] != j or self.range[k, j] > 1.8
                    or self.range[k, self.near[k, 1]] <= self.range[k, j]+.55):
                break
            if self.direct[k, j]:
                before = self.xy[k, 22]-self.xy[k, j]
                now = self.xy[t, 22]-self.xy[t, j]
                return not (before @ now < 0 and _length(now-before) > 1.8)
        return False

    def markers(self, b):
        # The board can first identify the approach one observation before
        # the crossing. It may never associate across a replay or stoppage.
        return [f for f in self.finishes if abs(int(f["at"])-b) <= 1
                and 0 <= int(f["at"]) < self.n and self.group[int(f["at"])] == self.group[b]]

    def native_flight(self, q, b):
        """For a very close shot, require three actual intermediate rays.

        The interpolated 6 Hz segment is only a comparison, never counted
        among the measured exposures. Reject a stalled or reversing path.
        """
        end = 5*b+2
        seen = np.arange(q, end+1)
        clock, ball = self.trace.timestamps, self.trace.ball
        measured = np.isfinite(clock[seen]) & np.isfinite(ball[seen]).all(1)
        if not measured[0] or not measured[-1] or measured[1:-1].sum() < 3:
            return False
        seen = seen[measured]
        dt = np.diff(clock[seen])
        if (dt < .015).any() or (dt > .073).any() or abs(clock[end]-self.clock[b]) > 1e-4:
            return False
        v = (ball[end]-ball[q])/(clock[end]-clock[q])
        if not 11.5 <= _length(v) <= 45:
            return False
        expected = ball[q]+(clock[seen]-clock[q])[:, None]*v
        return bool(np.max(np.linalg.norm(expected-ball[seen], axis=1)) <= .55 and
                    (np.diff(ball[seen], axis=0) @ v > 0).all())

    def keeper_action(self, b, side, p):
        """Require unique direct keeper contact plus a controlled stop or parry."""
        if self.keeper is None or b+1 >= self.n or self.group[b+1] != self.group[b]:
            return
        j = self.keeper(b, 1-side)
        if j is None or j//11 != 1-side or not self.unique(b, j, 1.65):
            return
        if not self.measured[b+1] or self.z[b] > 2.44:
            return
        if self.air[b] and not np.isfinite(self.z[b]):
            return
        if (self.known[b-1, j] and
                _length(self.xy[b, j]-self.xy[b-1, j]) > min(3., 17*(self.clock[b]-self.clock[b-1]))):
            return
        if self.known[b+1, j] and _length(self.xy[b+1, j]-self.xy[b, j]) > 3.:
            return
        # A slowed deflection continuing into the net is not a keeper stop.
        for k in range(b+1, min(self.n, b+4)):
            if self.group[k] != self.group[b]:
                break
            if (self.measured[k] and p[k, 0] >= 104.3 and abs(p[k, 1]-34) < 4.1):
                return
        keeper = int(j)
        incoming = (p[b]-p[b-1])/(self.clock[b]-self.clock[b-1])
        outgoing = (p[b+1]-p[b])/(self.clock[b+1]-self.clock[b])
        speed, away = _length(incoming), _length(outgoing)
        if speed < 9 or incoming[0] <= 2:
            return
        # Repeated close measurements of the same keeper and ball are
        # needed for a catch. A low-speed frame alone is not a save.
        if (away <= min(6., .46*speed) and self.ground[b+1]
                and self.unique(b+1, j, 1.65) and self.keeper(b+1, 1-side) == j):
            return "keeper_stop", keeper, b+1
        if away < 4.5 or incoming @ outgoing > .28*speed*away:
            return
        if (p[b, 0] > 103.35 or self.range[b, j] > 1.35
                or not self.direct[b-1, j] or self.keeper(b-1, 1-side) != j):
            return
        # A return from the post or crossbar is not keeper motion. Require
        # directed keeper movement towards the arrival before the rebound,
        # plus a second departing ball measurement on the new bearing.
        old = _length(self.xy[b-1, j]-self.xy[b, 22])
        if old-self.range[b, j] < .25 or b+2 >= self.n:
            return
        if self.group[b+2] != self.group[b] or not self.measured[b+2]:
            return
        exit_leg = p[b+2]-p[b+1]
        if _length(exit_leg) < .57 or exit_leg @ outgoing < .58*away*_length(exit_leg):
            return
        return "keeper_parry", keeper, b+1

    def line_evidence(self, b, sign, p):
        """A clamped HUD glyph at x=105 alone does not establish an exit."""
        x = p[b, 0]
        if x > 105.15:
            return "measured_exit"
        if self.trace is not None and x >= 104.30:
            q = 5*b+2
            # Include only independently observed camera phases belonging
            # to this continuous approach, never an extrapolated endpoint.
            last = q+3 if b+1 < self.n and self.group[b+1] == self.group[b] else q+1
            timing = self.trace.timestamps[q-3:last]
            xx = self.trace.ball[q-3:last, 0]
            if sign < 0:
                xx = 105-xx
            seen = np.flatnonzero(np.isfinite(xx) & np.isfinite(timing)
                                  & (abs(timing-self.clock[b]) <= .11))
            if len(seen) >= 3:
                at, dx = timing[seen], xx[seen]
                if (dx[0] < 105 and dx[-1] > 105.20 and (np.diff(dx) > .05).all()
                        and (np.diff(at) >= .015).all() and (np.diff(at) <= .075).all()
                        and ((np.diff(dx)/np.diff(at)) <= 45.).all()):
                    return "native_exit"
        return "edge_sample" if x >= 104.85 else "approach_only"

    def arrival(self, b, side, sign, p):
        """Resolve the actual crossing or measured change at the keeper."""
        markers = self.markers(b)
        x, y = p[b]
        if x >= 104.30:
            dx = x-p[b-1, 0]
            if dx <= .40:
                return "line_uncertain", None, None
            line = y + (105-x)*(y-p[b-1, 1])/dx
            if self.z[b] > 2.44 or (self.air[b] and not np.isfinite(self.z[b])):
                return "height_uncertain", None, None
            if x >= 105 and self.air[b-1]:
                if not np.isfinite(self.z[b-1]):
                    return "height_uncertain", None, None
                ratio = (x-105)/dx
                height = ratio*self.z[b-1]+(1-ratio)*(self.z[b] if np.isfinite(self.z[b]) else 0.)
                if height > 2.44:
                    return "height_uncertain", None, None
            if abs(line-34) <= 3.66:
                if (len(markers) == 1 and markers[0].get("side") == side
                        and markers[0].get("direction", sign) == sign):
                    return "score_change", None, int(markers[0]["at"])
                return "goal_line_unconfirmed", None, None
            if (self.line_evidence(b, sign, p) in ("measured_exit", "native_exit")
                    and abs(line-34) > 4.25 and not markers):
                return "wide_of_goal", None, None
            return "line_uncertain", None, None
        if markers:
            return "line_uncertain", None, None
        return self.keeper_action(b, side, p) or ("unverified_stop", None, None)

    def path(self, t, b, j, g, p):
        if self.trace is not None and self.trace.intervening(t, b, j, g if g is not None else -1):
            return "intervening_touch"
        if self.range[b, j] < 1.65 or np.any(self.range[t+2:b, j] < 1.35):
            return "ball_not_released"
        if b-t <= 1:
            return None
        # A supported gap can connect observations. It cannot provide a
        # direct arrival or replace a missing run of flight measurements.
        direct = self.measured[t:b+1]
        if np.any(~direct[1:] & ~direct[:-1]):
            return "unobserved_flight"
        delta = p[b]-p[t]
        section = p[t+1:b]-p[t]
        residual = abs(section[:, 1]*delta[0]-section[:, 0]*delta[1])/_length(delta)
        if residual.max() > min(2.5, .82+.065*_length(delta)):
            return "trajectory_change"
        along = np.diff(p[t:b+1], axis=0) @ delta / _length(delta)
        if np.min(along/np.diff(self.clock[t:b+1])) < 3.5:
            return "trajectory_change"
        # A redirect at any other foot breaks the link. An intervening
        # attacking foot can be a new scorer even without an established spell.
        if self.redirects[t+1:b].any():
            return "intervening_touch"
        mates = np.arange(j//11*11, j//11*11+11)
        mates = mates[mates != j]
        close = self.range[t+1:b, mates] <= 1.13
        if np.any(close & ~self.air[t+1:b, None]):
            return "intervening_touch"
        return None

    def one_touch(self, t, j, sign, incoming, outgoing):
        """A fast first-time kick can have exactly one measured boot frame.

        Require both high-rate legs to agree with independently measured
        pitch positions. A single nearby foot or a change in speed alone
        is insufficient. This proof supplies no result or keeper action.
        """
        if self.trace is None or self.range[t,j]>1. or self.trace.owner[5*t+2]!=j:
            return
        source=self.obs if self.obs is not None else getattr(self.trace,"peaks",None)
        if source is None:
            return
        if self.accelerations is None:
            if self.optical is None:
                self.optical=goal_motion._view(self.track,source)
            self.accelerations=contact_motion.accelerations(
                self.track,source,self.trace,view=self.optical)
        pivots=[p for p in self.accelerations if abs(p.tick-t)<=1]
        if len(pivots)!=1:
            return
        pivot=pivots[0]
        if (pivot.slot!=j or pivot.tick!=t or pivot.exposure!=5*t+2
                or not abs(pivot.time-self.clock[t])<=.012):
            return
        # A local HUD offset must already be present on the measured
        # incoming ray. A camera switch or a new offset at contact fails.
        offset=self.xy[t,22]-pivot.xy
        if not _length(offset)<.80:
            if (self.optical is None or not _length(offset)<1.50
                    or not self.measured[t-1]
                    or self.track.source[t-1,22]!=self.track.source[t,22]):
                return
            q=pivot.exposure-5
            refs=[k for at,k in pivot.references if at==q]
            if (len(refs)!=1 or not _length(
                    self.xy[t-1,22]-self.optical.floor[q,refs[0]]-offset)<.40):
                return
        for recorded,observed in ((pivot.incoming,incoming),(pivot.outgoing,outgoing)):
            velocity=sign*np.asarray(recorded)
            speed=_length(velocity)
            if (not .72*speed<=_length(observed)<=1.30*speed
                    or not velocity@observed>=.92*speed*_length(observed)):
                return
        return pivot

    def launch(self, t, b, side, sign, p, arrival):
        if not self.ground[t] or not self.ground[t-1] or self.group[t-1] != self.group[t]:
            return
        x, y = p[t]
        if not (63 < x < 103.8 and abs(y-34) < 19):
            return
        delta = p[b]-p[t]
        length = _length(delta)
        if delta[0] < 1.3 or length < 3.0 or length/(self.clock[b]-self.clock[t]) < 8.5:
            return
        k = t+1
        if not self.measured[k]:
            k += 1
        if k > b or not self.measured[k]:
            return
        outgoing = (p[k]-p[t])/(self.clock[k]-self.clock[t])
        incoming = (p[t]-p[t-1])/(self.clock[t]-self.clock[t-1])
        if outgoing[0] <= 2 or not _impulse(incoming, outgoing):
            return
        early = min(t+3, b)
        if not self.measured[early]:
            early -= 1
        if early <= t or not self.measured[early]:
            return
        heading = p[early]-p[t]
        speed = _length(heading)/(self.clock[early]-self.clock[t])
        if speed < 11.5 or heading[0] < .85 or heading @ delta <= .78*_length(heading)*length:
            return
        aim = y+heading[1]*(105-x)/heading[0]
        if abs(aim-34) > 8.5:
            return
        j = int(self.near[t, 0])
        if j//11 != side or self.range[t, j] > 1.85:
            return
        held = self.held(t, j)
        native = _native(self.trace, t, j, sign, self.clock, outgoing)
        reason, g, at = arrival
        data = dict(origin=[round(float(x), 3), round(float(y), 3)],
                    speed=round(float(speed), 2), aim=round(float(aim), 2),
                    air=bool(self.air[t:b+1].any()), motion=True,
                    one_touch=not held, native_count=native[2] if native else 0)
        if p[b, 0] > 102:
            data["line_evidence"] = self.line_evidence(b, sign, p)
            data["arrival_x"] = round(float(p[b, 0]), 3)
        if native is not None:
            data["strike_phase"] = native[1]-5*t-2
            if self.trace.cadence==2:
                data["strike_clock"]="legacy_grid"

        def uncertain(why):
            return Attempt(t, b, side, None, "unresolved", why, data)

        if not self.unique(t, j, 1.85):
            return uncertain("contested_launch")
        impulse=None
        if not held and native is None and b>=t+2:
            impulse=self.one_touch(t,j,sign,incoming,outgoing)
            if impulse is not None:
                data.update(acceleration=impulse.audit(),strike_phase=impulse.exposure-5*t-2)
        if not held and native is None and impulse is None:
            carry=contact.camera_carry(self.track,self.obs,t,j)
            if not carry:
                return uncertain("unconfirmed_launch")
            data.update(camera_carry=carry,one_touch=False)
            if carry=="team":
                data["actor_withheld"]="disputed_approach"
            held=True
        if not held and self.range[t, j] > 1.55:
            return uncertain("unconfirmed_launch")
        if self.measured[t+1:b+1].sum() < 2:
            if b != t+1 or native is None or not self.native_flight(native[1], b):
                return uncertain("short_flight")
            data["native_flight"] = True
        invalid = self.path(t, b, j, g, p)
        if invalid:
            return uncertain(invalid)
        if reason == "score_change":
            if abs(delta[1]) > 1.95*delta[0] or abs(aim-34) > 5.2 or at <= t:
                return uncertain("crossing_angle")
            return Attempt(t, b, side, j, "success", reason, data, True, goal_at=at)
        if reason == "wide_of_goal":
            if speed < 15 or abs(delta[1]) > 1.10*delta[0] or abs(aim-34) > 7.5:
                return uncertain("wide_or_cross")
            return Attempt(t, b, side, j, "failure", reason, data, True)
        if g is not None:
            # Both the initial velocity and final pre-contact line must
            # threaten the goal. A fast cross caught in the box is not a save.
            final = p[b]-p[max(t, b-2)]
            if final[0] < .75:
                return uncertain("cross_or_pass")
            end_aim = p[b, 1]+final[1]*(105-p[b, 0])/final[0]
            if (speed < 13.5 or abs(aim-34) > 3.66 or abs(end_aim-34) > 3.66
                    or abs(delta[1]) > 1.10*delta[0]):
                return uncertain("cross_or_pass")
            # A teammate in line immediately beyond the keeper is a
            # plausible receiver of a through ball. Do not infer intent.
            mates = np.arange(side*11, side*11+11)
            rel = sign*(self.xy[b, mates]-self.xy[b, 22])
            ahead = rel @ final/_length(final)
            across = abs(rel[:, 1]*final[0]-rel[:, 0]*final[1])/_length(final)
            if np.any((mates != j) & self.known[b, mates] & (ahead > 0) & (ahead < 7.)
                      & (across < 1.9) & (rel[:, 0]+p[b, 0] < 104.8)):
                return uncertain("possible_receiver")
            return Attempt(t, b, side, j, "failure", reason, data, True, int(g), b, at)
        return uncertain(reason)

    def read(self, sign):
        p = self.xy[:, 22] if sign > 0 else np.array([105., 68.])-self.xy[:, 22]
        motion = np.diff(p, axis=0)
        speed = np.linalg.norm(motion, axis=1)/np.maximum(.001, np.diff(self.clock))
        approach = (self.measured[1:] & self.measured[:-1]
                    & (self.group[1:] == self.group[:-1])
                    & (abs(self.direction[1:]) == 1) & (p[1:, 0] >= 88.5)
                    & (abs(p[1:, 1]-34) <= 8.5) & (motion[:, 0] > .40) & (speed >= 8.))
        # Prefer an actual goal-line crossing to a nearby pre-crossing sample.
        crossed = (p[1:, 0] > 105.15) & (p[:-1, 0] <= 105.15)
        close = (p[1:, 0] >= 104.30) & (p[1:, 0] <= 105.15)
        close[:-1] &= ~approach[1:]
        changed = np.zeros_like(approach)
        # A slowdown/turn is a three-observation decision. In particular
        # the next display coordinate may be a disputed reference after
        # the ball has gone out of view, or the first frame of another shot.
        changed[:-1] = (self.measured[2:] & (self.group[2:]==self.group[1:-1])
                        & ((speed[1:] <= .46*speed[:-1]) |
                           (np.sum(motion[1:]*motion[:-1], axis=1) <= 0)))
        changed &= p[1:, 0] < 104.30
        for b in np.flatnonzero(approach & (crossed | close | changed))+1:
            b = int(b)
            side = int(self.direction[b] != sign)
            arrival = self.arrival(b, side, sign, p)
            possible = []
            for t in range(b-1, max(0, b-19), -1):
                if self.group[t] != self.group[b] or self.clock[b]-self.clock[t] > 2.70:
                    break
                candidate = self.launch(t, b, side, sign, p, arrival)
                if candidate is not None:
                    possible.append(candidate)
            if possible:
                # The last measured touch takes priority over an earlier
                # provider. Never count multiple windows for one arrival.
                yield max(possible, key=lambda a: (a.verified, a.start))


def contradicts(arrivals, t, side, reason, end):
    """Reject a contradictory spell outcome before assigning any duties.

    The motion reader and possession reader have different recall. Absence of
    a motion candidate is not a veto. A demonstrated competing touch, an
    implausible path or a missing exit cannot be repaired by an older spell.
    """
    for a in arrivals:
        if a.side != side or abs(t-a.start) > 1:
            continue
        if a.verified:
            if a.reason != reason:
                return True
            continue
        if a.reason == "contested_launch" and (a.start == t or reason != "score_change"):
            return True
        if reason == "wide_of_goal":
            if a.data.get("line_evidence") in ("approach_only", "edge_sample"):
                return True
        if reason == "keeper_stop" and abs(a.end-end) <= 1:
            if a.reason in ("unverified_stop", "cross_or_pass", "possible_receiver"):
                return True
        if reason == "score_change" and abs(a.end-end) <= 1:
            if a.reason in ("goal_line_unconfirmed", "line_uncertain", "crossing_angle"):
                return True
        if reason in ("score_change", "wide_of_goal", "keeper_stop", "attempt_without_goal"):
            if a.reason in ("intervening_touch", "trajectory_change", "ball_not_released",
                            "unobserved_flight", "height_uncertain", "short_flight"):
                return True
    return False


def detect(track, direction, *, trace=None, observations=None, finishes=(), keeper=None, optical=None):
    """Return unique measured attempts and anonymous review candidates.

    direction is team 0's attacking sign at each tick. The finishes already
    use the local player-slot side 0/1, with optional direction -1/+1.
    keeper(t, side) identifies a corroborated directly tracked keeper.
    This reader does not mint individual identities or read provider totals.
    """
    if trace is None and observations is not None:
        trace = contact.trace(track, observations)
    reader = _Reader(track, direction, trace, finishes, keeper, observations, optical)
    candidates = sorted((*reader.read(1), *reader.read(-1)), key=lambda a: (a.start, a.end))
    result = []
    for a in candidates:
        if result and a.start <= result[-1].start+1 and a.side == result[-1].side:
            if ((a.verified and not result[-1].verified) or
                    (not result[-1].verified and a.end > result[-1].end)):
                result[-1] = a
            continue
        if (result and result[-1].reason == "keeper_parry" and result[-1].side == a.side
                and 0 < a.start-result[-1].end <= 9
                and reader.group[a.start] == reader.group[result[-1].end]):
            a = replace(a, data={**a.data, "rebound": True})
        result.append(a)
    return result
