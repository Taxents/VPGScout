"""Identify the incoming kick even when the strongest near-line run is its rebound.

Only original camera peaks, clocked feet, pitch registration and the local
direction of play can establish a release. Distinct credible launches in the
same approach are ambiguous. A second stage may later settle the outcome.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import numpy as np

from ..tracking.ball import ground
from . import contact_motion, goal_motion, keeper_deflections, optical_attempts, shot_restart, shots, strikes


@dataclass(frozen=True,slots=True)
class Kick:
    hit: strikes.Threat
    foot: int
    prior: tuple[int,int,int]
    velocity: tuple[float,float]
    residual: float
    # Personal evidence is optional. This always comes from a corroborated
    # control spell, never from a nearest-player guess or an observed goal.
    control: tuple[int,int,tuple[float,float]] | None

    @property
    def speed(self):
        return float(np.hypot(*self.velocity))

    @property
    def start(self):
        return self.hit.first if self.control is None else self.control[0]

    def audit(self):
        return dict(prior=self.prior, velocity=[round(x,3) for x in self.velocity],
                    residual=round(self.residual,3))


def _norm(delta):
    return np.sqrt(np.sum(delta*delta,axis=-1))


def _prior(w,s,v,q,slot,origin,pace):
    """Require an independent, slower pre-kick ball at the same tracked body."""
    for u in range(q-1,max(-1,q-8),-1):
        dt=v.times[q]-v.times[u]
        a=u//5
        if (v.group[u]!=v.group[q] or not .045<=dt<=.21 or not w.direct[a,slot]
                or not w.continuous(a,q//5) or w.owner[a] not in (-1,slot)
                or w.contact[a] not in (-1,slot)):
            continue
        bodies=contact_motion.exposure_feet(s,u,v.legacy)
        if bodies is None:
            continue
        points=ground(bodies[:,:2],v.pose[u])
        d=_norm(points-w.xy[a,slot])
        d[(bodies[:,3]<.55)|(bodies[:,2]<14.)]=np.inf
        i=int(d.argmin())
        if d[i]>1.8 or np.partition(d,1)[1]<d[i]+.3:
            continue
        others=_norm(w.xy[a,:22]-points[i])
        others[slot]=np.inf
        if np.any((others<d[i]+.4)&w.physical[a,:22]):
            continue
        gap=_norm(v.floor[u]-points[i])
        delta=_norm(v.floor[u]-origin)
        valid=(v.quality[u]>=.55)&(gap<1.95)&(delta<min(14.,.61*pace)*dt)
        if not valid.any():
            continue
        j=int(np.argmin(np.where(valid,gap,np.inf)))
        if np.any(valid&(_norm(v.floor[u]-v.floor[u,j])>.8)):
            continue
        if w.trace is not None and w.trace.owner[u] not in (-1,slot):
            continue
        if not v.legacy and u%5!=2:
            if (w.trace is None or w.trace.measured is None or w.trace.measured[u]!=slot
                    or w.trace.readings.ray[u]!=j or w.trace.readings.body[u]!=i
                    or w.trace.contested[u]):
                continue
        return u,j,i


def _departure(v,path,sign):
    """Fit the initial quarter second, excluding any later keeper deflection."""
    if len(path)<7:
        return
    q,k=np.asarray(path).T
    if (np.max(np.diff(q))>2 or v.group[q[0]]!=v.group[q[-1]]
            or np.min(v.quality[q,k])<.44 or v.quality[q,k].mean()<.76):
        return
    dt=v.times[q]-v.times[q[0]]
    if np.min(np.diff(dt))<.010 or not .188<=dt[-1]<=1.25:
        return
    first=dt<=.25
    dt=dt[first]
    xy=v.floor[q[first],k[first]]
    elapsed=dt-dt.mean()
    den=elapsed@elapsed
    if len(xy)<6 or den<=.01:
        return
    velocity=elapsed@(xy-xy.mean(0))/den
    start=xy.mean(0)-dt.mean()*velocity
    error=_norm(xy-start-velocity*dt[:,None])
    speed=_norm(velocity)
    dx,dy=velocity
    if (not 16.5<=speed<47. or dx*sign<12.5 or abs(dy)>1.5*abs(dx)
            or error.mean()>.44 or error.max()>.78):
        return
    goal=105. if sign>0 else 0.
    distance=(goal-start[0])*sign
    aim=start[1]+(goal-start[0])*dy/dx
    if not 3.8<=distance<=30. or abs(start[1]-34.)>=20.16:
        return
    if abs(aim-34.)>(5.4 if speed>=24. else 3.66):
        # A rising shot projects farther from the near touchline than
        # its shadow. Only allow the difference on a central, fast run
        # whose playable-height ray intersects the goal at the far end.
        ray=(v.origin[q[-1]]-v.floor[q[-1],k[-1]])/v.height[q[-1]]
        top=aim+2.44*(ray[1]-ray[0]*dy/dx)
        if (speed<28. or dx*sign<22. or abs(start[1]-34.)>8.
                or abs(top-34.)>3.1 or abs(aim-34.)>9.):
            return
    # The departure must also move on alternating exposures. A single
    # bad endpoint or a pair of competing rays cannot create the impulse.
    for leg in (slice(0,None,2),slice(1,None,2)):
        delta=xy[leg][-1]-xy[leg][0]
        if (delta@velocity<.6*(dt[leg][-1]-dt[leg][0])*speed**2
                or sign*delta[0]<1.1):
            return
    return velocity,float(error.mean())


def _lane(w,t,slot,point,velocity,goal):
    group=np.arange(11*(slot//11),11*(slot//11)+11)
    unit=velocity/_norm(velocity)
    seats=w.xy[t,group]-point
    ahead=seats@unit
    across=np.abs(seats[:,0]*unit[1]-seats[:,1]*unit[0])
    # A release aimed at a running team-mate remains a possible pass,
    # even if the keeper gets there first.
    return not np.any(w.physical[t,group]&(group!=slot)&(ahead>1.8)
                      &(ahead<(goal-point[0])/unit[0])&(across<1.6+.10*ahead))


def _candidate(w,s,v,m):
    sign=m.sign
    if (m.samples<6 or m.held_error>.49 or m.line_error>2. or m.end_time-m.start_time<.144
            or not 16.<=np.hypot(*m.incoming)<47. or m.incoming[0]*sign<10.):
        return
    path=strikes._extend(v,m)
    a,b=path[0][0]//5,m.end_tick
    sense=w.identity.direction[a:b+1]
    if not len(sense) or abs(sense[0])!=1 or np.any(sense!=sense[0]):
        return
    side=int(sense[0]!=sign)
    boot=strikes._boot(w.track,v,s,m,path,side,w.trace)
    if boot is None:
        return
    q,_=boot
    t=q//5
    path=tuple((u,k) for u,k in path if u>=q)
    goal=105. if sign>0 else 0.
    distance=(goal-m.end_xy[0])*sign
    if (not t<b or not w.continuous(t,b) or not -2.5<=distance<=4.5
            or abs(m.end_xy[1]-34.)>7. or (m.end_xy[0]-v.floor[q,path[0][1],0])*sign<3.):
        return
    departure=_departure(v,path,sign)
    if departure is None:
        return
    velocity,error=departure
    speed=_norm(velocity)
    if (speed<19. and (distance>2. or abs(m.end_xy[1]-34.)>4.)):
        return
    hit=strikes.Threat(side,m,path,boot)
    body=optical_attempts._contact(w,s,v,hit)
    if body is None:
        return
    _,slot,p=body
    if (w.owner[t] not in (-1,slot) or w.contact[t] not in (-1,slot)
            or not _lane(w,t,slot,p,velocity,goal)
            or np.any(w.contact[t+1:b+1]>=0)
            or any(t<r.tick<=b and r.slot is not None for r in w.pivots)):
        return
    incidental=False
    if w.trace is not None:
        touched=w.trace.owner[q:m.end_exposure]
        other=np.flatnonzero((touched>=0)&(touched!=slot))
        if len(other):
            # A single contact vote on a different camera peak can be
            # contradicted by a continuous independent bearing. Even then
            # it makes any personal credit unsafe.
            if len(other)!=1:
                return
            u=q+int(other[0])
            j=int(w.trace.owner[u])
            points=dict(path)
            if (not w.direct[u//5,j] or any(x not in points for x in range(u-2,u+3))
                    or _norm(v.floor[u,points[u]]-w.xy[u//5,j])<=2.65):
                return
            pos=np.array([v.floor[x,points[x]] for x in range(u-2,u+3)])
            if _norm(pos[2]-.5*(pos[0]+pos[4]))>.32:
                return
            incidental=True
    prior=_prior(w,s,v,q,slot,v.floor[q,path[0][1]],speed)
    if prior is None:
        return
    times=np.array([i for i,_ in path])
    if not goal_motion._registered(s,v,times):
        return
    hit=replace(hit,motion=replace(m,registered=True))
    spell=optical_attempts._at_launch(w,v,hit,body)
    control=None
    if not incidental and spell and spell[0]==t and spell[1]==slot:
        location=optical_attempts._orient(spell[2],sign)
        control=(t,slot,tuple(map(float,location)))
    return Kick(hit,slot,prior,tuple(map(float,velocity)),error,control)


def proposals(w,s,v):
    """Resolve competing views of one approach before looking at outcomes."""
    if s is None or v is None:
        return ()
    result=[]
    for group in v.approaches:
        candidates=[c for m in group if (c:=_candidate(w,s,v,m)) is not None]
        if not candidates:
            continue
        # A later exposure along the same ray is not a second touch.
        # Reject a second credible shooter or distinct pre-contact path.
        first=min(c.hit.boot[0] for c in candidates)
        if any(c.hit.boot[0]>first+3 or c.foot!=candidates[0].foot for c in candidates):
            continue
        early=[c for c in candidates if c.hit.boot[0]==first]
        best=max(early,key=lambda c:(len(c.hit.path),-c.residual,-c.hit.motion.held_error))
        if any(_norm(np.subtract(other.velocity,best.velocity))>6. for other in candidates):
            continue
        result.append(best)
    return tuple(sorted(result,key=lambda c:c.start))


def assess(w,s,v,kicks):
    """Keep earlier claims intact. Resolve independent kicks from measured outcomes."""
    incoming=(*w.arrivals,*w.team_attempts)
    complete=optical_attempts.ledger(w.finishes,w.score,w.orientation)
    result=[]
    for kick in kicks:
        hit=kick.hit
        t,b=kick.start,hit.last
        if (any(other is not kick and other.start<=b and other.hit.last>=t for other in kicks)
                or any(a.verified and a.start<=b and a.end>=t for a in incoming)):
            continue
        nearby=[a for a in incoming if a.start<=b and a.end>=t]
        if any(a.reason in ("possible_receiver","intervening_touch","cross_or_pass",
                            "contested_launch","trajectory_change")
               or (a.reason=="ball_not_released" and a.end<=b) for a in nearby):
            continue
        # If the coarse clock associates a returning ball with the original
        # carrier, the high-rate flight still cannot restore that person's
        # identity. Keep both that case and any non-spell kick anonymous.
        actor=origin=None
        if kick.control and not any(a.reason=="ball_not_released" for a in nearby):
            _,actor,origin=kick.control
        release=optical_attempts.Release(hit,t,actor,origin,"measured_departure")
        candidate=optical_attempts.judge(release,w.finishes,complete)
        if candidate is None or not w.continuous(t,candidate.end):
            continue
        candidate.data.update(departure=kick.audit(),speed=round(kick.speed,2))
        parry=keeper_deflections.read(w,s,v,kick)
        if parry is not None:
            if candidate.goal_at is not None or any(abs(f["at"]-parry.tick)<=10 for f in w.finishes):
                continue
            candidate=replace(candidate,end=parry.tick,outcome="failure",reason="keeper_parry",
                              keeper=parry.slot,save_at=parry.tick,save_end=parry.outgoing[-1][0]//5)
            candidate.data["deflection"]=parry.proof()
        elif candidate.outcome=="unresolved":
            # A restart cannot create a kick, assign an identity or imply
            # that a particular player saved or blocked the ball.
            setup=shot_restart.evidence(w,t,candidate.end,hit.side,source=s,view=v)
            if setup:
                candidate=replace(candidate,outcome="failure",reason="attempt_before_restart")
                candidate.data["restart"]=setup
        if shots.contradicts(incoming,t,hit.side,candidate.reason,candidate.end):
            continue
        result.append((kick,candidate))
    return tuple(result)
