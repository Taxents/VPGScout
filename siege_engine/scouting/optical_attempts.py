"""Evaluate short attacking releases independently of the possession outcome.

A 30 Hz ball can disappear behind a keeper, an overlay or the net between
two 6 Hz samples. Use the actual camera path and a witnessed attacking foot.
A visible high-speed approach alone remains anonymous sensor evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from ..tracking.ball import ground
from . import contact_motion, shots, strikes


@dataclass(frozen=True,slots=True)
class Release:
    threat: strikes.Threat
    start: int
    slot: int | None
    origin: tuple[float,float] | None
    proof: str


def _distance(v):
    return float(np.hypot(*v))


def _orient(p,sign):
    return p if sign>0 else np.array([105.,68.])-p


def _contact(view,source,optic,hit):
    """Match the measured body to a unique direct foot and ball on the timeline."""
    if not hit.boot:
        return
    q,k=hit.boot
    bodies=contact_motion.exposure_feet(source,q,optic.legacy)
    if bodies is None or k<0 or k>=len(bodies) or bodies[k,3]<.55:
        return
    boot=ground(bodies[k,:2],optic.pose[q])
    t=q//5
    delta=np.linalg.norm(view.xy[t,:22]-boot,axis=1)
    delta[~view.physical[t,:22]]=np.inf
    j=int(delta.argmin())
    if (j//11!=hit.side or not view.direct[t,j] or delta[j]>1.35
            or np.partition(delta,1)[1]<delta[j]+.60):
        return
    return t,j,boot


def _at_launch(view,optic,hit,foot):
    """Link only the very end of one measured spell to the incoming ray.

    An optical foot without a resolved spell can still establish a team
    attempt. Never infer the shooter from the final score or a goal total.
    """
    if not view.spells:
        return
    q,j=hit.path[0]
    t=q//5
    p=optic.floor[q,j]
    sign=hit.motion.sign
    possible=[]
    for s in view.spells:
        b,k=s.last,s.slot
        if not (t-2<=b<=t+1 and k//11==hit.side and b<hit.last
                and view.continuous(b,hit.last) and view.direct[b,22] and view.direct[b,k]):
            continue
        if foot and (foot[1]!=k or not view.identity.follows(min(foot[0],b),max(foot[0],b),k)):
            continue
        origin=view.xy[b,22]
        dt=optic.times[q]-view.seconds[b]
        if (not -.12<=dt<=.39 or _distance(origin-view.xy[b,k])>1.65
                or view.no_ground[b] or view.owner[b]!=k):
            continue
        if not foot and (s.strength<2 and b not in view.impulses):
            continue
        # The projection of a departing airborne ball can move vertically
        # in the image. Compare against its feasible low-height envelope.
        ray=(optic.origin[q]-p)/optic.height[q]
        speed=np.asarray(hit.motion.incoming)
        predicted=origin+speed*dt
        zmax=min(3.,.45+13.*max(dt,0.))
        height=np.clip((predicted-p)@ray/max(.1,ray@ray),0.,zmax)
        err=_distance(predicted-(p+height*ray))
        if err>1.45+4.*abs(dt):
            continue
        if foot and _distance(origin-foot[2])>2.2:
            continue
        if view.intervening(b,hit.last,k):
            continue
        segment=view.contact[b+1:hit.last]
        if np.any((segment>=0)&(segment!=k)):
            continue
        if b+1<hit.last and np.any(segment[1:]==k):
            continue
        possible.append((b,k,origin))
    if len(possible)==1:
        return possible[0]


def propose(view,source,optic,hit):
    """One deterministic trigger before the fate of the shot is read."""
    m=hit.motion
    if (not m.registered or not hit.path or m.held_error>.49 or m.line_error>2.0
            or m.samples<6 or m.end_time-m.start_time<.144 or hit.first>=hit.last
            or view.sign(hit.first,hit.side)!=m.sign or not view.continuous(hit.first,hit.last)):
        return
    speed=math.hypot(*m.incoming)
    if not (18.5<=speed<47. and m.sign*m.incoming[0]>=12.5
            and abs(m.incoming[1])<=1.30*abs(m.incoming[0])):
        return
    if (m.line_y[0]>37.66 or m.line_y[1]<30.34 or not -4.5<=_orient(
            np.asarray(m.end_xy),m.sign)[0]-105.<=5.):
        return
    foot=_contact(view,source,optic,hit)
    # Two short independent optical runs cannot establish a personal
    # action or a calibrated shot origin across their missing exposures.
    spell=None if hit.gap else _at_launch(view,optic,hit,foot)
    if not foot and not spell:
        return
    if spell:
        t,slot,start=spell
        proof="control_and_body" if foot else "control_and_path"
    else:
        t,_,start=foot
        slot=None
        proof="bracketed_body_and_path" if hit.gap else "body_and_path"
    at=_orient(start,m.sign)
    finish=_orient(np.asarray(m.end_xy),m.sign)
    if (not 68.<=at[0]<=102.8 or abs(at[1]-34.)>=18.5 or finish[0]-at[0]<3.2
            or abs(finish[1]-34.)>12.):
        return
    if t<0 or t>=hit.last or not view.continuous(t,hit.last):
        return
    if hit.gap and (np.any(view.contact[t+1:hit.last+1]>=0)
                    or any(t<p.tick<=hit.last for p in view.pivots)):
        return
    # A runner collecting the ball in front of goal makes a through ball
    # or cross plausible. Suppress the attribution even if the runner has
    # no current name. The contact is not transferable to the passer.
    other=view.contact[t+1:hit.last+1]
    if np.any((other>=0)&(other//11==hit.side)&(other!=slot if slot is not None else True)):
        return
    if any(p.tick>t+1 and p.tick<=hit.last and p.slot is not None and
           p.slot//11==hit.side and p.slot!=slot for p in view.pivots):
        return
    if not foot and (speed<21. or hit.last-t<2 or abs(at[1]-34.)>15.5):
        return
    if m.sign*(m.end_xy[0]-(105. if m.sign>0 else 0.))<-2.5 and speed<22.:
        return
    # Only independently measured ball origins may enter calibration.
    origin=tuple(map(float,at)) if slot is not None else None
    return Release(hit,t,slot,origin,proof)


def short_release(view,hit):
    """A close strike may have no earlier control in the six-Hz clock.

    The team contact has already passed the source boot check. The ball
    still has to leave it on a fast stable bearing into the goalmouth.
    No scoreboard fields, name, or subsequent control can supply this.
    """
    m=hit.motion
    if (not hit.boot or not m.registered or m.kind!="near_line"
            or m.held_error>.49 or m.line_error>2. or m.end_time-m.start_time<.144
            or m.samples<6 or not hit.first<hit.last or not view.continuous(hit.first,hit.last)
            or view.sign(hit.first,hit.side)!=m.sign):
        return
    q=hit.boot[0]
    rows=[t for t,_ in hit.path if t>=q]
    if (len(rows)<6 or rows[0]!=q or rows[-1]!=m.end_exposure
            or any(not 1<=b-a<=2 for a,b in zip(rows,rows[1:]))):
        return
    dx,dy=m.incoming
    left=105. if m.sign>0 else 0.
    x,y=m.start_xy
    end,across=m.end_xy
    distance=(left-x)*m.sign
    if (not 18.5<=math.hypot(dx,dy)<47. or dx*m.sign<12.5
            or not 2.8<=distance<=13. or abs(y-34.)>10.
            or not -2.6<=(end-left)*m.sign<=4.5 or (end-x)*m.sign<2.8
            or abs(across-34.)>5.5 or m.line_y[0]>37.66 or m.line_y[1]<30.34):
        return
    # Very oblique balls need a short, central target. A byline delivery
    # across the box is otherwise indistinguishable from an attempted cross.
    aim=y+(left-x)*dy/dx
    if (abs(dy)>1.65*abs(dx) or (abs(dy)>1.10*abs(dx)
            and (distance>7.5 or abs(aim-34.)>2.5 or abs(across-34.)>2.5))):
        return
    if (np.any(view.contact[hit.first+1:hit.last+1]>=0)
            or any(hit.first<p.tick<=hit.last for p in view.pivots)
            or any(a.start<=hit.last and a.end>=hit.first and
                   (a.verified or a.reason in ("trajectory_change","ball_not_released",
                    "possible_receiver","intervening_touch","cross_or_pass","contested_launch"))
                   for a in view.arrivals)):
        return
    return Release(hit,hit.first,None,None,"close_body_and_path")


def ledger(markers,score,orientation):
    """A complete sequence of observed changes can rule out a further goal.

    An unobserved, duplicated or delayed change makes a negative label
    unsafe. A 0-0 database record alone is never score evidence.
    """
    if not markers or not score or orientation not in (0,1) or len(markers)!=sum(score):
        return False
    seen=[0,0]
    last=-1
    for f in sorted(markers,key=lambda r:r["at"]):
        t=f["at"]
        if (t<=last or f.get("side") not in (0,1) or f.get("read") is None
                or not -1<=f["read"]-t<=108):
            return False
        last=t
        seen[f["side"]^orientation]+=1
        if f.get("display")!=f"{seen[0]}-{seen[1]}":
            return False
    return tuple(seen)==tuple(score)


def judge(release,markers,complete):
    hit=release.threat
    m=hit.motion
    neighbours=[f for f in markers if abs(f["at"]-hit.last)<=8]
    goal_at=None
    outcome,reason="unresolved","optical_result_unconfirmed"
    if neighbours:
        if len(neighbours)!=1 or strikes.scored([hit],markers,neighbours[0]) is None:
            return
        goal_at=int(neighbours[0]["at"])
        outcome,reason="success","score_change"
    elif complete:
        outcome,reason="failure","attempt_without_goal"
    details=dict(optical=hit.audit(),release=release.proof,
                 speed=round(math.hypot(*m.incoming),2))
    if release.origin is not None:
        details["origin"]=np.round(release.origin,3).tolist()
    if release.slot is None:
        details["actor_withheld"]="optical_team_only"
    return shots.Attempt(release.start,max(hit.last,goal_at or 0),hit.side,release.slot,
                         outcome,reason,details,verified=True,goal_at=goal_at)


def read(view,source,optic,score):
    if source is None or optic is None or not view.threats:
        return (),()
    proposals=[]
    for hit in view.threats:
        r=propose(view,source,optic,hit)
        if r is not None:
            proposals.append(r)
    accepted=[]
    team=[]
    complete=ledger(view.finishes,score,view.orientation)
    for r in proposals:
        hit=r.threat
        if any(other is not r and other.start<=hit.last and other.threat.last>=r.start
               for other in proposals):
            continue
        if any(a.verified and a.start<=hit.last and a.end>=r.start for a in view.arrivals):
            continue
        if any(a.side==hit.side and a.start==r.start and a.reason in
               ("intervening_touch","ball_not_released","possible_receiver","cross_or_pass",
                "contested_launch","trajectory_change") for a in view.arrivals):
            continue
        candidate=judge(r,view.finishes,complete)
        if candidate is None:
            continue
        if candidate.slot is None:
            team.append(candidate)
        else:
            accepted.append(candidate)
    return tuple(accepted),tuple(team)
