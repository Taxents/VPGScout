"""Role-specific evidence from already measured 11v11 decisions.

The thresholds below describe geometry, elapsed time and possession. They
never consult an account's aggregate goals, save count, position grade or
the desired number of opportunities. A recovering player is kept separate
from the defender initially responsible for the runner.
"""
from __future__ import annotations

import numpy as np

from ..tracking.timeline import AIR


def _keeper(view,shot,saves):
    """Use the same keeper at launch rule for either on-target outcome."""
    t,b,j=shot.start,shot.end,shot.slot
    if j is None or shot.reason not in ("score_change","keeper_stop","keeper_parry"):
        return
    side=j//11
    k=view.keeper(t,1-side)
    if (k is None or not view.continuous(t,b) or not view.identity.follows(t,b,k)
            or not view.known[t:b+1,k].all() or not view.direct[t,k]):
        return
    proof=view.identity.at(t,k)
    if not proof or view.identity.roster[proof.uid]["role"]!="GK":
        return
    save=saves.get(t)
    if shot.reason=="score_change":
        if shot.outcome!="success" or save is not None:
            return
        outcome="failure"
    else:
        if (shot.outcome!="failure" or save is None or save.slot!=k or save.start!=b
                or not view.direct[b,k] or save.outcome!="success"):
            return
        other=save.credits.get("actor")
        if other is None or other.uid!=proof.uid:
            return
        outcome="success"
    shot.credit("keeper",proof)
    shot.data.update(keeper_result=outcome,keeper_slot=k,
                     isolated=view._last_line(t,side,view.sign(t,side),j))


def _return_ball(view,event,previous):
    """Recognize a short pressured layoff to a supporting runner."""
    if event.outcome!="success" or not event.data.get("pressure") or previous is None:
        return
    last=previous.end
    x=event.data.get("origin")
    y=event.data.get("destination")
    if (not x or not y or x[0]<52.5 or y[0]>x[0]+1.5 or
            not 2.5<=np.linalg.norm(np.subtract(y,x))<=14):
        return
    if (previous.outcome!="success" or previous.data.get("receiver_slot")!=event.slot
            or not view.continuous(last,event.start)
            or view.seconds[event.start]-view.seconds[last]>1.2
            or not view.identity.follows(last,event.start,event.slot)
            or not (view.contact[last:event.start+1]==event.slot).all()):
        return
    if (start:=previous.data.get("origin")) and x[0]-start[0]>=5:
        event.data["layoff"]=True


def _cutback(view,event,gain):
    if gain is None or event.outcome!="failure" or not gain.data.get("interception"):
        return
    start,end=event.data.get("origin"),event.data.get("destination")
    if (not start or not end or start[0]<=92 or abs(start[1]-34)<=12
            or not 86<end[0]<start[0]-1.5 or abs(end[1]-34)>=10):
        return
    # A measured intercept has to occur on a route to an attacking foot.
    # A wild ball across the box is not a successful cutback defence.
    j=event.slot
    sign=view.sign(event.start,j//11)
    mates=np.arange((j//11)*11,(j//11+1)*11)
    mates=mates[(mates!=j)&view.direct[event.start,mates]]
    if not len(mates) or not sign:
        return
    point=view.xy[event.start,mates]
    if sign<0:
        point=np.array([105.,68.])-point
    delta=np.subtract(end,start)
    ahead=(point-end)@(delta/np.linalg.norm(delta))
    across=np.abs((point[:,0]-end[0])*delta[1]-(point[:,1]-end[1])*delta[0])/np.linalg.norm(delta)
    if np.any((ahead>=-.5)&(ahead<=8)&(across<=2.4)):
        gain.data["cutback_stopped"]=True


def _cover(view,gain,duel,loss):
    """Verify a second defender's recovery after a measured first-line loss."""
    if duel is None or not loss or loss.reason!="controlled_takeaway":
        return
    j=duel.data["attacker_slot"]
    k=gain.slot
    if (loss.slot!=j or duel.slot==k or duel.side!=gain.side or loss.start<duel.end
            or view.seconds[gain.start]-view.seconds[duel.end]>2.5
            or not view.continuous(duel.start,gain.start)
            or not view.identity.follows(duel.start,gain.start,k)
            or not view.identity.follows(duel.start,gain.start,j)):
        return
    if not (view.direct[duel.start,k] and view.direct[gain.start,k] and
            np.all(view.contact[duel.end:loss.start+1]==j)):
        return
    if (np.linalg.norm(view.xy[duel.start,k]-view.xy[duel.start,j])>4.5 and
            np.linalg.norm(view.xy[gain.start,k]-view.xy[gain.start,j])<=2.8):
        gain.data.update(cover_stop=True,initial_duel=duel.start)
        duel.data["covered_at"]=gain.start


def _counter(view,gain,loss,previous,events):
    """A rapid advance following an identified turnover, then a confirmed stop."""
    if not loss or previous is None or previous.side!=loss.side or previous.start>=loss.start:
        return
    t,b=previous.start,loss.start
    if (view.seconds[gain.start]-view.seconds[t]>5 or not view.continuous(t,gain.start)
            or not view.known[t:gain.start+1,22].all()):
        return
    sign=view.sign(t,previous.side)
    if not sign or sign!=view.sign(b,previous.side):
        return
    x=view.xy[[t,b],22,0]
    if (x[1]-x[0])*sign<14 or (x[0] if sign>0 else 105-x[0])>63:
        return
    rivals=np.arange(gain.side*11,(gain.side+1)*11)
    if (not view.known[t,rivals].all() or
            np.count_nonzero((view.xy[t,rivals,0]-x[0])*sign<-1)<4):
        return
    # Every break between holders requires a successful same-side release.
    cursor,holder=t,previous.slot
    for action in events:
        if not t<=action.start<b or action.kind not in ("control","pass","shot","clearance"):
            continue
        if action.slot!=holder or action.start>cursor+1:
            return
        if action.kind=="pass" and action.outcome=="success":
            holder=action.data.get("receiver_slot")
        elif action.kind!="control":
            return
        cursor=max(cursor,action.end)
    if cursor>=b and holder==loss.slot:
        gain.data.update(counter_stopped=True,transition_tick=t)


def _aerials(view):
    """Freeze a contested head-height turn, then inspect the first grounded touch."""
    track=view.track
    available=track.supported
    z=track.z
    air=((track.flags&AIR)!=0)&np.isfinite(z)
    good=air&view.direct[:,22]&~view.blocked
    candidates=np.flatnonzero(good[1:-1]&(z[1:-1]>=1.4)&(z[1:-1]<=2.45)
                              &good[:-2]&view.direct[2:,22])+1
    last=-100
    for t in candidates:
        if t-last<6 or not view.continuous(t-1,t+1) or z[t-1]<z[t]-.2:
            continue
        p=view.xy[t-1:t+2,22]
        dt=np.diff(view.seconds[t-1:t+2])
        if (dt<.08).any() or (dt>.25).any():
            continue
        a,b=np.diff(p,axis=0)/dt[:,None]
        speed=np.linalg.norm(a),np.linalg.norm(b)
        if not (6<=speed[0]<=40 and 4<=speed[1]<=35 and a@b<.60*speed[0]*speed[1]):
            continue
        d=np.linalg.norm(view.xy[t,:22]-p[1],axis=1)
        # A nearby disputed player remains a rival even when a name cannot
        # be assigned. An entirely hidden local contest is not adjudicated.
        d[~available[t,:22]]=np.inf
        j,k,other=map(int,np.argsort(d)[:3])
        if (j//11==k//11 or d[j]>.95 or d[k]>2.4 or d[k]-d[j]<.65
                or d[other]<=2.4
                or not view.direct[t,j] or not view.direct[t,k]
                or view.keeper(t,j//11)==j or view.keeper(t,k//11)==k):
            continue
        until=min(t+10,view.n)
        contacts=np.flatnonzero(view.contact[t+1:until]>=0)
        if not len(contacts):
            continue
        end=int(t+1+contacts[0])
        receiver=int(view.contact[end])
        if (not view.continuous(t,end) or not view.known[t:end+1,22].all()
                or not view.direct[end,receiver] or not view.direct[end,22]
                or view.no_ground[end] or view.seconds[end]-view.seconds[t]>1.5
                or view.intervening(t,end,j,receiver)):
            continue
        # A player label alone never establishes the landing. The same
        # proximity, competing-boot and continuity checks apply to both sides.
        delta=view.xy[end,:22]-view.xy[end,22]
        gap=np.linalg.norm(delta,axis=1)
        gap[~available[end,:22]]=np.inf
        distance=gap[receiver]
        gap[receiver]=np.inf
        if distance>1.65 or gap.min()<distance+.55:
            continue
        kept=receiver//11==j//11
        view.make("aerial",int(t),end,j,"success" if kept else "failure",
                  "contested_redirection" if kept else "opponent_collected_header",
                  control_result="aerial_won" if kept else "aerial_lost",
                  height=round(float(z[t]),2),opponent_slot=k,receiver_slot=receiver)
        last=t


def annotate(view):
    """Attach independent duties once, before credit reconciliation and valuation."""
    events=view.events
    saves={e.data.get("shot"):e for e in events if e.kind=="save"}
    gains={(e.data.get("loss_tick"),e.start):e for e in events if e.kind=="won"}
    losses={(e.start,e.end):e for e in events if e.kind=="lost"}
    last_gain=last_duel=last_pass=None
    for e in events:
        if e.kind=="shot":
            _keeper(view,e,saves)
        elif e.kind=="pass":
            _return_ball(view,e,last_pass)
            _cutback(view,e,gains.get((e.start,e.end)))
            last_pass=e
        elif e.kind=="duel" and e.outcome=="failure":
            last_duel=e
        elif e.kind=="won":
            loss=losses.get((e.data.get("loss_tick"),e.start))
            _cover(view,e,last_duel,loss)
            _counter(view,e,loss,last_gain,events)
            last_gain=e
    _aerials(view)
