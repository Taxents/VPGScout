"""Identify the first on-ball challenge, then follow that pair to its resolution.

An interception of a release is evaluated by the pass reader. A second
defender winning the ball is never evidence that the first defender won.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Engagement:
    start: int
    attacker: int
    defender: int
    sign: int
    wide: bool
    entry: str = "carry"
    approach: int | None = None


def _distance(delta):
    return float(np.hypot(*delta))


def _hidden(view,t,j,others,physical,limit):
    """Check players disappearing exactly at entry to the corridor."""
    absent=others[~physical[t,others]]
    if not len(absent):
        return False
    if len(absent)>2:
        return True
    for u in (t-1,t+1):
        if not view.continuous(min(u,t),max(u,t)):
            continue
        nearby=absent[physical[u,absent]]
        if len(nearby) and np.any(np.linalg.norm(view.xy[u,nearby]-view.xy[t,j],axis=1)<limit):
            return True
    return False


def _receiving(view,u,t,j):
    """A running reception needs a real incoming path and control at entry."""
    if (t-u<2 or view.contact[t]!=j or view.owner[t]!=j
            or not view.direct[t,22] or not view.direct[t,j]):
        return False
    # Do not backdate the duel to a loose pass or a previous tackle.
    controlled=(view.owner[u:t+1]==j)&(view.contact[u:t+1]==j)
    if controlled[0] or np.any((view.contact[u:t+1]>=0)&(view.contact[u:t+1]!=j)):
        return False
    a=u+int(np.argmax(controlled))
    if a<u+2 or not controlled[a-u:].all() or view.intervening(u,t,j):
        return False
    if not view.direct[a-2:t+1,22].all() or not view.direct[a-2:t+1,j].all():
        return False
    xy=view.xy
    approach=xy[a,22]-xy[a-2,22]
    distance=_distance(approach)
    slip=_distance(xy[a,22]-xy[a,j])
    if (slip>1.3 or distance<2.1 or _distance(xy[a-2,22]-xy[a-2,j])<2.65
            or (xy[a-1,22]-xy[a-2,22])@approach<.17*distance**2
            or (xy[a,22]-xy[a-1,22])@approach<.17*distance**2):
        return False
    # Two distinct measured controls, or an independently corroborated
    # reception at this tick. Future decisions never supply an entry.
    return bool(t>a or (a,j) in view.edges.arrivals or
                (view.trace is not None and view.trace.support(a,j)))


def _closing(view,t,u,j,k,s):
    """The defender can enter the forward route from the side of a runner."""
    xy=view.xy
    dt=view.seconds[t]-view.seconds[u]
    if not .13<=dt<=.74 or not view.direct[u:t+1,j].all() or not view.direct[u:t+1,k].all():
        return False
    motion=xy[t,j]-xy[u,j]
    defence=xy[t,k]-xy[u,k]
    final=xy[t,k]-xy[t,j]
    start=xy[u,k]-xy[u,j]
    if (s*motion[0]<.55 or _distance(final)>3.6 or _distance(start)-_distance(final)<.9
            or _distance(defence)>10.5*dt+.45 or _distance(motion)>10.5*dt+.45
            or -defence@start<.75*_distance(start)):
        return False
    relative=(motion-defence)/dt
    # Constant velocity predicts contact only from the two measured tracks
    # up to this point. It is never used to determine the winner.
    speed2=float(relative@relative)
    if speed2<2.25:
        return False
    dt_to_meeting=float(final@relative)/speed2
    return 0.<dt_to_meeting<=.65 and _distance(final-relative*dt_to_meeting)<1.9


def _shoulder(view,u,t,j,k):
    """Direct challenge alongside a moving carrier, including a lateral cut.

    The duel starts only once the ball is within the primary defender's
    reach. Parallel retreat, screening a receiver and chasing a loose ball
    do not suffice. All inputs end at the decision tick.
    """
    section=slice(u,t+1)
    if (t==u or not (view.contact[section]==j).all() or not (view.owner[section]==j).all()
            or not view.direct[section][:,[j,k,22]].all()):
        return False
    elapsed=view.seconds[t]-view.seconds[u]
    xy=view.xy
    advance=xy[t,j]-xy[u,j]
    chase=xy[t,k]-xy[u,k]
    walk,press=_distance(advance),_distance(chase)
    if (not .12<=elapsed<=.74 or walk<.70 or press<.60
            or max(walk,press)>10.5*elapsed+.4 or _distance(xy[t,j]-xy[t,22])>1.65):
        return False
    separation=_distance(xy[t,j]-xy[t,k])
    reach=_distance(xy[t,k]-xy[t,22])
    if separation>2.50 or reach>2.35:
        return False
    before=_distance(xy[u,j]-xy[u,k])
    # Either the second body has closed into reach or both have remained
    # side by side on the same line of travel through two tight touches.
    closing=before-separation>=.45 and _distance(xy[u,k]-xy[u,22])-reach>=.42
    paired=(before<=2.4 and advance@chase>=.55*walk*press
            and _distance(xy[u,k]-xy[u,22])<=2.55 and _distance(advance-chase)<=1.4)
    return bool(closing or paired)


def _press(view,t,j,s,opponents,physical,candidates):
    """A primary defender can reach a moving ball before the carrier advances.

    Check signed motion up to the entry frame only. A rear marker who has
    stayed clear of the ball is different from a second body contesting it.
    No forward run, subsequent release or turnover is required.
    """
    trace=view.trace
    if trace is None or t<1:
        return
    xy=view.xy
    for candidate in candidates:
        k=int(candidate)
        if (not view.direct[t,k] or view.keeper(t,k//11)==k
                or t-view.last_duel.get((j,k),-100)<13):
            continue
        head=xy[t,k]-xy[t,j]
        distance=_distance(head)
        reach=_distance(xy[t,k]-xy[t,22])
        if distance>3.35 or reach>3.10 or _distance(xy[t,22]-xy[t,j])>1.55:
            continue
        for u in range(max(t-3,0),t):
            section=slice(u,t+1)
            dt=view.seconds[t]-view.seconds[u]
            if (not .12<=dt<=.55 or not view.continuous(u,t)
                    or not (view.contact[section]==j).all() or not (view.owner[section]==j).all()
                    or not view.direct[section][:,[j,k,22]].all() or view.no_ground[section].any()
                    or not view.identity.follows(u,t,j) or not view.identity.follows(u,t,k)
                    or view.sign(u,j//11)!=s):
                continue
            start=xy[u,k]-xy[u,j]
            runner=xy[t,j]-xy[u,j]
            chase=xy[t,k]-xy[u,k]
            travel=_distance(xy[t,22]-xy[u,22])
            if (_distance(start)-distance<.72 or _distance(xy[u,k]-xy[u,22])-reach<.65
                    or max(_distance(runner),_distance(chase))>10.5*dt+.65
                    or max(_distance(runner),travel)<.75 or travel>12.*dt+.65
                    or _distance(chase)<.88 or -chase@start<.68*_distance(start)):
                continue
            relative=runner-chase
            if _distance(relative)<.7:
                continue
            if distance>2.25 or reach>1.85:
                when=(head@relative)/(relative@relative)
                if (not 0.<when*dt<=.51 or _distance(head-when*relative)>1.66
                        or reach>2.25 and (_distance(runner)<=.75 or s*runner[0]<=.25)):
                    continue
            # Two observed boot contacts on the original clock. Evidence
            # after t would bias entry toward eventual winners.
            span=slice(5*u+2,5*t+3)
            slots=trace.owner[span]
            hits=np.flatnonzero(slots==j)
            if (len(hits)<2 or np.any((slots>=0)&(slots!=j))
                    or trace.contested is not None and np.any(trace.contested[span])
                    or not np.isfinite(trace.timestamps[span][hits]).all()
                    or not .015<=np.ptp(trace.timestamps[span][hits])<=dt+.012):
                continue
            others=opponents[(opponents!=k)&physical[t,opponents]]
            d=xy[t,others]-xy[t,j]
            dist=np.linalg.norm(d,axis=1)
            ball=np.linalg.norm(xy[t,others]-xy[t,22],axis=1)
            near=others[(dist<=2.45)|(ball<=2.25)|((d[:,0]*s>=-.35)&(dist<=distance+1.25))]
            if any((xy[t,o,0]-xy[t,j,0])*s> -1.55 or not view.direct[section,o].all()
                   or np.min(np.linalg.norm(xy[section,o]-xy[section,22],axis=1))<2.35
                   or t-view.last_duel.get((j,int(o)),-100)<13 for o in near):
                continue
            return Engagement(t,j,k,s,bool(abs(xy[t,j,1]-34)>19),"pressing_challenge",u)


def _entries(view,physical):
    """Freeze the first goal-side defender in the carrier's measured route."""
    if not view.spells:
        return
    xy=view.xy
    for side in (0,1):
        opponents=np.arange((1-side)*11,(2-side)*11)
        times=np.flatnonzero((view.contact>=0)&(view.contact//11==side)
                             &view.direct[:,22]&~view.no_ground&(view.identity.direction!=0))
        if not len(times):
            continue
        carriers=view.contact[times]
        sign=view.identity.direction[times]*(1-2*side)
        relative=xy[times[:,None],opponents]-xy[times,carriers][:,None]
        length=np.linalg.norm(relative,axis=2)
        ahead=(relative[:,:,0]*sign[:,None]>=-.35)
        present=physical[times[:,None],opponents]
        feasible=present&ahead&(length<=4.5)
        for i in np.flatnonzero(feasible.any(1)):
            t=int(times[i])
            j=int(carriers[i])
            if not (view.direct[t,j] and view.owner[t]==j):
                continue
            if _hidden(view,t,j,opponents,physical,5.25):
                continue
            s=int(sign[i])
            for u in range(max(0,t-4),t):
                if (not view.continuous(u,t) or view.no_ground[u:t+1].any()
                        or not view.direct[u,j] or view.sign(u,side)!=s
                        or not view.identity.follows(u,t,j)
                        or np.any((view.contact[u:t+1]>=0)&(view.contact[u:t+1]!=j))):
                    continue
                received=view.owner[u]!=j or view.contact[u]!=j
                if received and not _receiving(view,u,t,j):
                    continue
                motion=xy[t,j]-xy[u,j]
                travelled=_distance(motion)
                if travelled<.70 or (received and motion[0]*s<-.1):
                    continue
                # Rank proximity to the carrier and to the forward lane.
                # A physically present player can veto an isolated duel
                # even without a name or an unambiguous track.
                direction=motion/travelled
                along=relative[i]@direction
                across=np.abs(relative[i,:,0]*direction[1]-relative[i,:,1]*direction[0])
                score=length[i]+.55*across
                lane=(along>=-.6)&((across<1.95)|(length[i]<=3.2))
                eligible=feasible[i]&(lane|(length[i]<=3.6))
                if not eligible.any():
                    continue
                r=int(np.argmin(np.where(eligible,score,np.inf)))
                k=int(opponents[r])
                others=present[i].copy()
                others[r]=False
                if np.any(others&((length[i]<=2.45)|(feasible[i]&(score<=score[r]+1.25)))):
                    continue
                if (not view.direct[t,k] or not view.direct[u,k] or not view.identity.follows(u,t,k)
                        or t-view.last_duel.get((j,k),-100)<13 or view.keeper(t,1-side)==k):
                    continue
                route=xy[u,k]-xy[u,j]
                before=_distance(route)
                ahead_route=(lane[r] and before-length[i,r]>=.38 and motion@route>=.55*before
                             and (motion[0]*s>=.15 or (length[i,r]<=2.5 and across[r]<=1.35)))
                if motion[0]*s>=-.1 and (ahead_route or _closing(view,t,u,j,k,s)):
                    if received and motion[0]*s<.5:
                        continue
                    basis="running_reception" if received else "carry" if ahead_route else "closing_marker"
                elif not received and _shoulder(view,u,t,j,k):
                    basis="shoulder_challenge"
                else:
                    continue
                yield Engagement(t,j,k,s,bool(abs(xy[t,j,1]-34)>19),basis,u)
                break
            else:
                if pair:=_press(view,t,j,s,opponents,physical,opponents[feasible[i]]):
                    yield pair


def _turned_away(view,pair,peak,b):
    """Direct, retained retreat from a closed lane. Never a possession gain."""
    t,j,k,s=pair.start,pair.attacker,pair.defender,pair.sign
    if peak is None or b-peak<3 or view.seconds[b]-view.seconds[peak]>1.35:
        return False
    xy=view.xy
    if ((xy[peak,j,0]-xy[t,j,0])*s<1.10 or (xy[peak,j,0]-xy[b,j,0])*s<2.25
            or (xy[peak,22,0]-xy[b,22,0])*s<2. or view.intervening(peak,b,j)):
        return False
    section=slice(peak,b+1)
    if (not view.direct[section][:,[j,k,22]].all() or not (view.contact[section]==j).all()
            or not (view.owner[section]==j).all()):
        return False
    runner=xy[section,j]
    marker=xy[section,k]-runner
    ball=xy[section,22]
    if (np.any(marker[:,0]*s<.35) or abs(marker[0,1])>1.75
            or np.any(np.linalg.norm(marker,axis=1)>4.5)
            or np.any(np.linalg.norm(ball-runner,axis=1)>1.65)):
        return False
    # A sidestep or a temporary check of the run cannot supply this result.
    return bool(np.max(np.diff(runner[:,0])*s)<=.25 and
                abs(runner[-1,1]-runner[0,1])<(runner[0,0]-runner[-1,0])*s)


def resolve(view,pair,released,physical,*,proof=None):
    """Judge a carry or a close takeaway with symmetric visibility rules."""
    t,j,k,s=pair.start,pair.attacker,pair.defender,pair.sign
    xy=view.xy
    end=t
    engaged=False
    peak=None
    last_carrier=t
    opponents=np.arange(11*(k//11),11*(k//11+1))
    others=opponents[opponents!=k]
    for b in range(t,min(view.n,t+14)):
        if (not view.continuous(t,b) or not view.identity.follows(t,b,k)
                or not view.identity.follows(t,b,j) or view.seconds[b]-view.seconds[t]>2.2
                or view.no_ground[b] or view.sign(b,j//11)!=s):
            return end,"unresolved","interrupted_engagement"
        end=b
        # A shot, clearance or attempted pass can never turn into a lost
        # take-on merely because this defender collected it afterwards.
        if (b,j) in released:
            return end,"unresolved","ball_released"
        owner=int(view.contact[b])
        if owner>=0 and owner not in (j,k):
            return end,"unresolved","pass_or_cover"
        if not (view.direct[b,j] and view.direct[b,k] and view.direct[b,22]):
            continue
        distance=_distance(xy[b,k]-xy[b,j])
        carrier=_distance(xy[b,22]-xy[b,j])
        marker=_distance(xy[b,22]-xy[b,k])
        if distance<=3.05 and carrier<=2.05 and marker<=2.35:
            engaged=True
        d=np.linalg.norm(xy[b,others]-xy[b,22],axis=1)
        if np.any(physical[b,others]&(d<2.25)) or _hidden(view,b,j,others,physical,3.0):
            return end,"unresolved","second_defender"
        if owner==k:
            if (view.owner[b]==k and engaged and marker<=1.7 and b-last_carrier<=5
                    and view.seconds[b]-view.seconds[last_carrier]<=.9
                    and view.direct[last_carrier:b+1,22].all()
                    and _distance(xy[b,22]-xy[last_carrier,22])<4.
                    and not view.intervening(last_carrier,b,j,k)):
                change=view.exchange.between(last_carrier,b,j,k)
                if change:
                    if proof is not None:
                        proof["exchange"]=change.audit()
                    if change.kind=="release":
                        return end,"unresolved","ball_released"
                    if change.kind!="exchange":
                        return end,"unresolved","competing_contact"
                return end,"success","primary_defender_recovery"
            return end,"unresolved","unconfirmed_takeaway"
        if owner!=j or view.owner[b]!=j:
            continue
        if b>last_carrier and (b-last_carrier>3 or view.intervening(last_carrier,b,j,k)):
            return end,"unresolved","interrupted_engagement"
        last_carrier=b
        advance=(xy[b,j,0]-xy[t,j,0])*s
        beyond=(xy[b,j,0]-xy[b,k,0])*s
        if (distance<=2.55 and marker<=2.35 and carrier<=1.65 and beyond<=-.35
                and (peak is None or (xy[b,j,0]-xy[peak,j,0])*s>0.)):
            peak=b
        if (engaged and advance>1.6 and beyond>1.3 and carrier<=1.7
                and (xy[b,22,0]-xy[b,k,0])*s>.7):
            return end,"failure","carrier_broke_through"
        if _turned_away(view,pair,peak,b):
            if proof is not None:
                proof.update(turn_tick=int(peak),retained=True)
            return end,"success","contained_turn"
    return end,"unresolved","no_individual_resolution"


def annotate(view):
    """Run after releases are known and before credit for recovery cover."""
    physical=view.track.supported
    released={(e.start,e.slot) for e in view.events if e.kind in ("pass","shot","clearance")}
    active={}
    for pair in _entries(view,physical):
        t,j,k=pair.start,pair.attacker,pair.defender
        if t<=active.get(j,-1):
            continue
        proof={}
        end,result,reason=resolve(view,pair,released,physical,proof=proof)
        view.last_duel[j,k]=t
        active[j]=end
        e=view.make("duel",t,end,k,result,reason,wide=pair.wide,attacker_slot=j,
                    entry=pair.entry,approach_tick=pair.approach,
                    last_defender=reason=="primary_defender_recovery" and
                    view._last_line(t,j//11,pair.sign,j,k),**proof)
        e.credit("attacker",view.identity.at(t,j))
