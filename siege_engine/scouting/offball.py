"""Off-ball chances that begin after control starts, plus pressure on arrival.

A run's original marker is frozen at departure, before the runner accelerates.
The marker's later response cannot create or remove the opportunity. Closing a
receiver before the first touch is observed movement, never an inferred win.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .duels import _hidden


@dataclass(frozen=True)
class Departure:
    start: int
    runner: int
    marker: int
    holder: int
    sign: int
    line: float


def _distance(delta):
    return float(np.hypot(*delta))


def _depth(x, sign):
    return x if sign > 0 else 105 - x


def _reserve(mask, first, last, *slots):
    for j in slots:
        if j is not None and 0 <= j < 22:
            mask[max(0,first):last+1,j] = True


def _unbroken(view, first, last, slot):
    """A missing foot is tolerable only between measurements on the same fragment."""
    seen = view.direct[first:last+1,slot]
    return (view.identity.follows(first,last,slot) and seen[0] and seen[-1]
            and not np.any(~seen[:-1]&~seen[1:]))


def _check_credit(view, event, duty, slot, *, arrival=False):
    """Keep the original witness, never carry its UID to a newly named body."""
    witness = event.credits.get(duty)
    if witness is None:
        return
    a,b = event.start,event.end
    if _unbroken(view,a,b,slot):
        labels = view.identity.credits
        # A visible reassignment anywhere in the span contradicts either
        # the named foot or the assumption that this is the same player.
        conflict = any((other := labels.get((t,j))) is not None and
                       ((other.uid==witness.uid)!=(j==slot))
                       for t in range(a+1,b+1) for j in range(22))
        if not conflict:
            endpoint = view.identity.at(b,slot)
            if not arrival or (endpoint and endpoint.uid==witness.uid and endpoint.confidence>=.61):
                return
    del event.credits[duty]


def _reservations(view):
    """Do not turn an existing engagement or an emergency cover into a second duty."""
    occupied = np.zeros((view.n,22),bool)
    runners = np.zeros_like(occupied)
    for e in view.events:
        if e.kind in ("tracked","run"):
            j = e.data.get("runner_slot",e.slot)
            _reserve(runners,e.start-24,e.start+24,j)
            _reserve(occupied,e.start-2,e.end+2,e.slot,j)
        elif e.kind in ("duel","close_down"):
            other = e.data.get("attacker_slot",e.data.get("receiver_slot"))
            _reserve(occupied,e.start-6,e.end+6,e.slot,other)
        elif e.kind in ("won","lost","block","aerial","save","sweep","claim"):
            _reserve(occupied,e.start,e.end,e.slot,e.data.get("opponent_slot"))
    return occupied,runners


def _initial_marker(view, physical, t, j, opponents, depth, sign):
    """All detected rivals compete, even when a disputed one cannot be credited."""
    if _hidden(view,t,j,opponents,physical,7.):
        return None
    other = opponents[physical[t,opponents]]
    if len(other)<2:
        return None
    xy = view.xy[t]
    delta = xy[other]-xy[j]
    dist = np.linalg.norm(delta,axis=1)
    first,second = dist.argsort()[:2]
    k = int(other[first])
    if (dist[first]>6.2 or dist[second]<dist[first]+.7 or delta[first,0]*sign<-.35 or
            not view.direct[t,k] or abs(_depth(xy[k,0],sign)-depth)>=7.):
        return None
    # A deep isolated occupant of the goal area is not a runner's marker.
    x = _depth(xy[k,0],sign)
    if x>=99.5 and abs(xy[k,1]-34)<=9.16:
        return None
    return k


def departures(view, physical):
    """Find a genuine off-ball burst under a measured, already established holder.

    Observe four samples spanning half a second. The depth
    and original marker are chosen from the departure point alone. There is
    no requirement that this same defender still be closest at the trigger.
    """
    if view.n<5:
        return
    anchors = np.arange(1,view.n-3)
    holder = view.contact[anchors]
    valid = ((holder>=0)&(view.contact[anchors-1]==holder)&~view.blocked[anchors]&
             (view.identity.direction[anchors]!=0))
    times = anchors[valid]
    alerted = {}
    for side in (0,1):
        t = times[view.contact[times]//11==side]
        if not len(t):
            continue
        j = view.contact[t]
        opp = np.arange(11*(1-side),11*(2-side))
        us = np.arange(11*side,11*(side+1))
        sign = view.identity.direction[t]*(1-2*side)
        direct = view.direct
        here = view.xy[t,:22,0]
        x = np.where(sign[:,None]>0,here,105-here)
        pen = physical[t[:,None],opp]
        defence = np.where(pen,x[:,opp],-np.inf)
        line_slot = opp[np.argpartition(defence,-2,axis=1)[:,-2]]
        line = x[np.arange(len(t)),line_slot]
        front = x[:,us]
        gain = (view.xy[(t+3)[:,None],us,0]-here[:,us])*sign[:,None]
        held = np.linalg.norm(view.xy[t,j]-view.xy[t,22],axis=1)<=1.7
        chance = ((pen.sum(1)>=9)&(line>=43))[:,None]
        ahead = line[:,None]-front
        candidates = (chance&(us[None]!=j[:,None])&physical[t[:,None],us]&physical[(t+3)[:,None],us]
                      &(ahead>=.5)&(ahead<=7.5)&(gain>=1.8)&(gain<=5.4)
                      &(ahead-gain<=3.)&(front>=x[np.arange(len(t)),j,None]-4.))
        for i,col in zip(*np.nonzero(candidates),strict=True):
            a,r,h,s = int(t[i]),int(us[col]),int(j[i]),int(sign[i])
            b = a+3
            if (not view.continuous(a-1,b) or view.sign(b,side)!=s
                    or not .33<=view.seconds[b]-view.seconds[a]<=.65):
                continue
            # Freeze the onset even when a missing observation disqualifies
            # it. Retrying one tick later can transfer blame to the cover.
            if a-alerted.get(r,-100)<25:
                continue
            alerted[r] = a
            if (view.owner[a]!=h or not held[i] or view.no_ground[a] or not direct[a,22]
                    or not direct[a,h] or not direct[a,line_slot[i]] or not _unbroken(view,a,b,r)
                    or not view.identity.follows(a-1,a,h)):
                continue
            # Interrupted possession or receiving the ball before the burst
            # finishes would make this a carry rather than an off-ball run.
            touched = view.contact[a:b]
            owner = view.owner[a:b]
            if (((touched>=0)&(touched!=h)).any() or ((owner>=0)&(owner!=h)).any()
                    or view.intervening(a,b,h)):
                continue
            delta = np.diff(view.xy[a:b+1,r],axis=0)
            if np.min(delta[:,0]*s)<-.15 or np.max(np.linalg.norm(delta,axis=1))>2.:
                continue
            # Do not let a later defender who has already moved to cover
            # inherit an initially ambiguous or invisible responsibility.
            marker = _initial_marker(view,physical,a,r,opp,float(line[i]),s)
            if marker is not None:
                yield Departure(a,r,marker,h,s,float(line[i]))


def resolve(view, run, physical):
    """Observe the original contest until arrival, interruption or handoff."""
    a,r,k,s,line = run.start,run.runner,run.marker,run.sign,run.line
    defenders = np.arange(11*(k//11),11*(k//11+1))
    start_x = _depth(view.xy[a,r,0],s)
    end = a+2
    for b in range(a+3,min(a+11,view.n)):
        if (not view.continuous(a,b) or view.sign(b,r//11)!=s or
                not view.identity.follows(a,b,r) or view.seconds[b]-view.seconds[a]>1.8):
            return end,"unresolved","run_interrupted",False
        end = b
        touch = int(view.contact[b])
        if touch>=0 and touch//11!=r//11:
            return end,"unresolved","possession_changed",False
        at = _depth(view.xy[b,r,0],s)
        if at<line+1. or at-start_x<3.:
            if touch==r:
                return end,"unresolved","received_before_line",False
            continue
        if not _unbroken(view,a,b,r):
            return end,"unresolved","runner_unconfirmed",False
        if not _unbroken(view,a,b,k):
            return end,"unresolved","marker_unconfirmed",True
        delta = view.xy[b,k]-view.xy[b,r]
        lateral = abs(delta[1])
        lead = delta[0]*s
        if lead>=-.9 and lateral<4.2 and _distance(delta)<=4.5:
            return end,"success","stayed_goal_side",True
        if lead>=-1.6 and lateral<=5.5:
            return end,"unresolved","marginal_separation",True
        available = defenders[view.known[b,defenders]]
        if len(available)<10 or _hidden(view,b,r,defenders,physical,5.):
            return end,"unresolved","defensive_line_obscured",True
        others = defenders[physical[b,defenders]&(defenders!=k)]
        cover = view.xy[b,others]-view.xy[b,r]
        if np.any((cover[:,0]*s>=-.9)&(np.linalg.norm(cover,axis=1)<=4.2)):
            return end,"unresolved","cover_or_handoff",True
        now = _depth(view.xy[b,available,0],s)
        second = np.argpartition(now,-2)[-2]
        if not view.direct[b,available[second]]:
            return end,"unresolved","defensive_line_obscured",True
        if now[second]<line-1.6:
            return end,"unresolved","line_stepped_up",True
        return end,"failure","lost_runner",True
    return end,"unresolved","run_not_completed",False


def _track(view,physical,occupied,runners):
    candidates = sorted(departures(view,physical),key=lambda run:(run.start,run.runner))
    # Two runners competing for the same initial marker at once are a
    # responsibility ambiguity. Omitting either could blame the wrong man.
    for run in candidates:
        a,r,k = run.start,run.runner,run.marker
        if runners[a,r] or occupied[a:a+4,[r,k]].any():
            continue
        if any(other.marker==k and other.runner!=r and abs(other.start-a)<=3
               for other in candidates):
            continue
        end,result,reason,completed = resolve(view,run,physical)
        if occupied[a:end+1,[r,k]].any():
            continue
        _reserve(runners,a,a+24,r)
        _reserve(occupied,a,end+2,r,k)
        start = view.xy[a,k]-view.xy[a,r]
        advance = float(view.xy[a+3,r,0]-view.xy[a,r,0])*run.sign
        e = view.make("tracked",a,end,k,result,reason,runner_slot=r,delayed=True,
                      holder_slot=run.holder,depth=round(run.line,2),completed_run=completed,
                      burst_end=a+3,burst_gain=round(advance,2),initial_gap=round(_distance(start),2),
                      marker_lead=round(float(start[0])*run.sign,2))
        _check_credit(view,e,"actor",k)
        if completed:
            gain = float(view.xy[end,r,0]-view.xy[a,r,0])*run.sign
            e.data["runner_advance"] = round(gain,2)
            e.credit("runner",view.identity.at(a,r))
            _check_credit(view,e,"runner",r)
            if _unbroken(view,a,end,k):
                final = view.xy[end,k]-view.xy[end,r]
                e.data.update(arrival_gap=round(_distance(final),2),
                              arrival_lead=round(float(final[0])*run.sign,2),
                              arrival_lateral=round(abs(float(final[1])),2))


def _approach(view, a, t, j):
    """Verify an incoming ball, excluding carries, deflections and hidden reversals."""
    if not view.known[a:t+1,22].all():
        return
    owner = view.owner[a:t]
    prior = np.unique(owner[owner>=0])
    if len(prior)>1 or j in prior or (view.contact[a+2:t]>=0).any():
        return
    if view.intervening(a,t,int(prior[0]) if len(prior) else j,j):
        return
    ticks = a+np.flatnonzero(view.direct[a:t+1,22])
    ball = view.xy[ticks,22]
    route = np.linalg.norm(ball-view.xy[t,j],axis=1)
    travelled = _distance(ball[-1]-ball[0])
    dt = np.diff(view.seconds[ticks])
    if (travelled<3. or route[0]<3. or route[-1]>1.7 or np.max(np.diff(route))>.45
            or not 4.5<=view.speed(travelled,a,t)<=40. or np.any(dt<=0.)
            or np.any(np.linalg.norm(np.diff(ball,axis=0),axis=1)>45.*dt)):
        return
    return round(travelled,2)


def _press(view,physical,occupied):
    """A defender closes onto a receiver before the first grounded touch."""
    for spell in view.spells:
        j,t = spell.slot,spell.first
        a = t-4
        if (a<0 or not view.continuous(a,t) or view.no_ground[t] or view.owner[t]!=j
                or not view.direct[t,j] or not view.direct[a,j] or not view.direct[t,22]
                or not view.direct[a,22] or view.direct[a:t+1,22].sum()<4
                or not view.identity.follows(a,t,j) or not .50<=view.seconds[t]-view.seconds[a]<=.82
                or np.any(view.contact[a:t]==j)):
            continue
        sign = view.sign(t,j//11)
        side = 1-j//11
        if not sign or sign!=view.sign(a,j//11):
            continue
        travelled = _approach(view,a,t,j)
        if travelled is None:
            continue
        opponents = np.arange(side*11,(side+1)*11)
        rival = view.xy[t,opponents]-view.xy[t,j]
        length = np.linalg.norm(rival,axis=1)
        length[~physical[t,opponents]] = np.inf
        first,second = np.argsort(length)[:2]
        k = int(opponents[first])
        near = float(length[first])
        if (not 1.<=near<=3.5 or length[second]-near<1.2 or rival[first,0]*sign<-.35
                or not view.direct[t,k] or not view.direct[a,k] or not view.identity.follows(a,t,k)
                or _hidden(view,t,j,opponents,physical,5.25)
                or occupied[a:t+1,[j,k]].any() or view.direct[a:t+1,[j,k]].sum()<9):
            continue
        if _depth(view.xy[t,k,0],sign)>=99.5 and abs(view.xy[t,k,1]-34)<=9.16:
            continue
        delta = view.xy[a,j]-view.xy[a,k]
        far = _distance(delta)
        if not 4.2<=far<=10. or far-near<1.1:
            continue
        movement = view.xy[t,k]-view.xy[a,k]
        receiver = view.xy[t,j]-view.xy[a,j]
        closed = float(movement@delta)/far
        if (closed<1.2 or -(receiver@delta)/far>.6 or _distance(receiver)>2.2
                or np.max(np.linalg.norm(np.diff(view.xy[a:t+1,k],axis=0),axis=1))>1.9):
            continue
        _reserve(occupied,a,t+6,j,k)
        e = view.make("close_down",a,t,k,"observed","met_receiver",receiver_slot=int(j),
                      arrival_tick=int(t),initial_gap=round(far,2),arrival_gap=round(near,2),
                      closing_distance=round(closed,2),incoming_distance=travelled)
        _check_credit(view,e,"actor",k,arrival=True)


def annotate(view):
    """Append distinct measured duties after existing releases, runs and duels."""
    physical = view.track.supported
    occupied,runners = _reservations(view)
    _track(view,physical,occupied,runners)
    _press(view,physical,occupied)
