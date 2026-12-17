"""Camera corroboration for the start of a release.

The fit uses the first 200 ms, independent of the next possessor, names,
official score or outcome. Require an unambiguous low bearing at a real
control and validate alternate exposures held out of the velocity fit.
A camera bearing can show the ball leaving. It cannot supply an unseen
reception, final pitch position, height or identity.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import contact_motion, goal_motion


@dataclass(frozen=True, slots=True)
class Bearing:
    tick: int
    slot: int
    velocity: tuple[float, float]
    references: tuple[tuple[int, int], ...]
    error: float
    separation: float
    depth: tuple = ()
    prior: tuple | None = None

    @property
    def last(self):
        return self.references[-1][0]//5

    def audit(self):
        proof = dict(clock="source_grid", references=self.references,
                     held_error=round(self.error, 3), separation=round(self.separation, 3))
        speed = tuple(round(x, 3) for x in self.velocity)
        if self.depth:
            proof.update(footprints=self.depth, prior=self.prior, pitch_velocity=speed)
        else:
            proof.update(floor_velocity=speed)
        return proof


def _norm(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def _lift(view, source, tick, slot, stamps, rays):
    """A rising ball's ground projection can move opposite to the real kick.

    Check the minimap footprints against the camera rays and a separately
    observed ball at the goalkeeper. Sparse penalty-box views may lack
    enough outfield shirts for a global pose check. In that case the
    displacement must be confirmed by both independent local sensors.
    """
    o = view.optical
    f = int(stamps[0])
    prev = f-5
    if (tick < 1 or view.keeper(tick,slot//11) != slot or view.owner[tick-1] != slot
            or not view.continuous(tick-1,tick) or o.group[prev] != o.group[f]
            or not view.direct[tick-1,slot] or not view.direct[tick-1,22]
            or not view.identity.follows(tick-1,tick,slot)):
        return
    prior = np.arange(prev-1,prev+3)
    if (prior[0]<0 or o.group[prior[0]] != o.group[f]
            or not np.all(o.radar_ok[prior//5])):
        return
    raw = o.floor[prior]
    distance = _norm(raw-view.xy[tick-1,22])
    nearest = np.where(o.quality[prior]>=.60,distance,np.inf)
    i,k = np.unravel_index(nearest.argmin(), nearest.shape)
    if nearest[i,k] > .94 or _norm(raw[i,k]-view.xy[tick-1,slot]) > 1.65:
        return
    # A real body must still be close to that earlier ball, independently
    # of the camera's registration to the far side of the pitch.
    phase = int(prior[i])
    bodies = contact_motion.exposure_feet(source,phase,o.legacy)
    if bodies is None:
        return
    projected = goal_motion.ground(bodies[:,:2],o.pose[phase])
    proximity = np.where((bodies[:,3]>=.55)&(bodies[:,2]>14.),
                         _norm(projected-raw[i,k]),np.inf)
    if proximity.min()>1.35 or np.partition(proximity,1)[1] < proximity.min()+.55:
        return
    depth = goal_motion._depth(o,source,stamps,rays)
    if (len(depth)<3 or depth[0].exposure>f+1
            or depth[-1].exposure-depth[0].exposure<4):
        return
    at = np.array([d.exposure for d in depth])
    z = np.array([d.z for d in depth])
    points = np.array([d.xy for d in depth])
    dt = o.times[at]-o.times[at[0]]
    if (dt[-1]<.125 or z[0]>2.5 or z[-1]-z[0]<.95
            or np.any(np.diff(z)<-.30) or z[-1]-z[0]>18.*dt[-1]
            or max(d.error for d in depth)>1.1):
        return
    # Endpoints predict the withheld interior. Avoid fitting through
    # duplicate centres or switching between unrelated HUD marks.
    velocity = (points[-1]-points[0])/dt[-1]
    residual = _norm(points-points[0]-dt[:,None]*velocity)
    if (residual.max()>.95 or not 11.<=_norm(velocity)<=42.
            or np.any(np.diff(points,axis=0)@velocity<=0.)
            or np.ptp(points[:,0])<2.1 or velocity[0]*view.sign(tick,slot//11)<8.):
        return
    # A kick must originate at the keeper in the short interval between
    # the original grounded ball and the first separated footprint.
    origins = view.xy[tick-1:tick+1,slot]
    span = float(o.times[at[0]]-o.times[phase])
    if not .05<=span<=.25:
        return
    distance = _norm(points[0]-origins)
    when = np.clip((points[0]-origins)@velocity/(velocity@velocity),0.,span)
    error = _norm(points[0]-origins-when[:,None]*velocity)
    if (distance.min()>3.8 or error.min()>1.5 or when.max()<.025
            or _norm(points[-1]-view.xy[tick+1,slot])<4.):
        return
    refs=tuple((d.exposure,d.radar_slot,round(d.z,3)) for d in depth)
    return tuple(map(float,velocity)), refs, (phase,int(k),int(proximity.argmin()))


def read(view, source):
    o = view.optical
    if o is None or source is None or not view.spells:
        return {}
    # Do not let a transient or contested boot supply a missing launch.
    starts = [(s.last, s.slot) for s in view.spells if s.strength >= 2 and s.last+2 < view.n]
    if not starts:
        return {}
    t, j = np.asarray(starts).T
    q = 5*t+2
    distance = _norm(o.floor[q]-view.xy[t, 22, None])
    cost = np.where(o.quality[q] >= .58, distance, np.inf)
    ray = cost.argmin(1)
    position = o.floor[q, ray]
    near = cost.min(1)
    different = _norm(o.floor[q]-position[:, None]) > .60
    rivals = np.where(different, cost, np.inf).min(1)
    good = ((o.group[q] == o.group[q+6]) & o.radar_ok[t] & (near <= 1.10)
            & (rivals > near+.55) & view.direct[t, j] & view.direct[t, 22]
            & ~view.no_ground[t] & (view.owner[t] == j)
            & (_norm(position-view.xy[t, j]) <= 1.85))
    if not good.any():
        return {}
    q, ray, t, j = (a[good] for a in (q, ray, t, j))
    result = {}
    legs = contact_motion._leg(o, q, ray, 1)
    speed = _norm(legs.velocity)
    for i in np.flatnonzero(legs.good & (speed >= 9.) & (speed <= 43.)):
        tick, slot, f = int(t[i]), int(j[i]), int(q[i])
        last = (f+6)//5
        if (not view.continuous(tick, last) or not view.direct[last, slot]
                or not view.identity.follows(tick, last, slot)
                or view.intervening(tick, last, slot)
                or view.contact[last] >= 0 or view.owner[last] >= 0):
            continue
        stamps = np.r_[f, f+1+np.flatnonzero(legs.hits[i])]
        rays = np.r_[ray[i], legs.rays[i, legs.hits[i]]]
        path = tuple(zip(map(int, stamps), map(int, rays), strict=True))
        if not contact_motion._camera_progress(source, path):
            continue
        lift = _lift(view,source,tick,slot,stamps,rays)
        if not lift and not goal_motion._registered(source, o, stamps):
            continue
        ball = o.floor[stamps, rays]
        end = ball[-1]
        gap = float(_norm(end-view.xy[last, slot]))
        if (gap < 2.40 or gap < _norm(ball[0]-view.xy[tick, slot])+1.20
                or _norm(end-ball[0]) < 2.15):
            continue
        if view.direct[last, 22]:
            delta = view.xy[last, 22]-view.xy[tick, 22]
            if (_norm(delta) < 1.3 or delta@legs.velocity[i] < .68*_norm(delta)*speed[i]):
                continue
        # The same ball cannot be released through a player who is already
        # on it. Competing contacts and an unregistered reset veto the fit.
        feet = view.trace
        if feet is not None:
            witnesses = [feet.owner, feet.measured]
            if any(a is not None and np.any((a[stamps] >= 0) & (a[stamps] != slot))
                   for a in witnesses):
                continue
            if feet.contested is not None and feet.contested[stamps].any():
                continue
        if any(f < z.exposure <= f+6 and z.slot != slot for z in view.pivots):
            continue
        other = np.delete(np.arange(22), slot)
        before = _norm(view.xy[tick, other]-ball[0])
        after = _norm(view.xy[last, other]-end)
        if (np.any(view.physical[tick, other] & (before < _norm(ball[0]-view.xy[tick,slot])+.55))
                or np.any(view.physical[last, other] & (after < 1.40))):
            continue
        if lift:
            velocity,depth,prior = lift
        else:
            velocity,depth,prior = tuple(map(float, legs.velocity[i])),(),None
        result[tick, slot] = Bearing(tick, slot, velocity, path, float(legs.error[i]), gap, depth, prior)
    return result


def unopposed_keeper(view, spell, sign, direction, speed):
    """Distinguish a prepared distribution from a pressured clearance.

    The ball must leave the goalkeeper's penalty area in its initial
    direction and a teammate must be reachable in the forward lane at
    release. Never infer intent from who receives it afterwards.
    """
    t, j = spell.last, spell.slot
    side = j//11
    if (not sign or speed < 10. or spell.strength < 2 or view.keeper(t, side) != j
            or t < 1 or not view.direct[t-1:t+1, j].all() or view.owner[t-1] != j
            or not view.identity.follows(t-1, t, j)):
        return False
    start = view.xy[t, 22]
    x = float(start[0]) if sign > 0 else 105.-float(start[0])
    if not 0. <= x <= 16.5 or abs(start[1]-34.) > 20.16 or direction[0]*sign < .25:
        return False
    # A direct identity with a different registered role overrides geometry.
    actor = view.identity.at(t, j)
    if actor is not None and view.identity.roster[actor.uid]["role"] != "GK":
        return False
    opponents = np.arange(11*(1-side), 11*(2-side))
    for k in (t-1,t):
        present = view.physical[k, opponents]
        if (present.sum() < 9 or np.any(_norm(view.xy[k, opponents[present]]-view.xy[k,22]) < 6.)):
            return False
        if not present.all() and k >= 2:
            gone = opponents[~present & view.physical[k-1, opponents]]
            if np.any(_norm(view.xy[k-1, gone]-view.xy[k,22]) < 9.):
                return False
    # A separate camera witness is mandatory for the extended lane.
    ray = view.launches.get((t,j))
    edge = view.edges.releases.get((t,j))
    if ray is None and edge is None:
        return False
    velocity = np.asarray(ray.velocity if ray else edge.departure.velocity)
    if velocity@direction < .90*_norm(velocity):
        return False
    team = np.arange(11*side, 11*(side+1))
    team = team[(team != j) & view.direct[t, team] & view.direct[t-1, team]]
    for receiver in team:
        if not view.identity.follows(t-1, t, int(receiver)):
            continue
        prior = view.xy[t, receiver]-view.xy[t-1, receiver]
        dt = view.seconds[t]-view.seconds[t-1]
        if not .08 <= dt <= .25 or _norm(prior) > dt*9.5:
            continue
        # Extrapolate only short, directly measured movement, with a
        # strict cross-track error. No future target is ever consulted.
        offset = view.xy[t, receiver]-start
        along = float(offset@direction)
        if not 5. < along < min(65., 3.2*speed):
            continue
        lead = offset+prior/dt*min(.80, along/speed)
        if (float(lead@direction) > 4. and abs(lead[0]*direction[1]-lead[1]*direction[0])
                < 2.75+.13*along):
            return True
    return False
