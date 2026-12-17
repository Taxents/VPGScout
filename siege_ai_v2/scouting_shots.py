"""Identify the launch before assigning a shot or awarding a major moment.

Follow the trajectory back from the net. The last named control may belong
to a provider, even if they also scored in that fixture. Never use a VPG
goal or assist by itself to decide who owned a particular release.
"""
from collections import Counter
from math import atan2, degrees, dist, hypot
import numpy as np
from .scouting_actions import DIRECT, xy
from .scouting_matchups import anchor, distance, in_box, on_pitch, path


def project(frame, sign):
    ball = frame.get("ball")
    if not ball or ball[2] not in DIRECT or frame.get("supplemental_pose"):
        return
    x,y = xy(ball)
    return (x,y) if sign>0 else (105-x,68-y)


def aperture(x,y):
    # Angle subtended by the goal, in degrees. No pro-football coefficients.
    return degrees(atan2(37.66-y,105-x)-atan2(30.34-y,105-x))


def attempt(pitch,t,slot):
    """Look for a goal-bound launch followed by the net, an exit or a stop.

    Require raw measurements of the launch, direction and endpoint. Crosses
    that run across goal or end at a teammate remain unclassified.
    """
    side=slot//11
    sign=pitch.sign_for(t,side)
    frame=pitch.frames[t]
    if not sign or frame.get("cut"):
        return
    p=project(frame,sign)
    if p is None or not on_pitch(p) or p[0]<65 or p[0]>=103.5:
        return
    # The last measured foot contact can precede take-off by one tick.
    # Require a measured ball throughout that interval and no other teammate.
    when=t if pitch.direct[t,slot] else t-1
    if not pitch.direct[when,slot] or not pitch.continuous(when,t):
        return
    contact=project(pitch.frames[when],sign)
    if contact is None or dist(p,contact)>2:
        return
    origin=pitch.oriented(when,side)[slot]
    if dist(origin,contact)>1.85 or distance(p)>37 or dist(origin,p)>3.3:
        return
    if any(not pitch.known[t,r] or dist(pitch.oriented(t,side)[r],p)<2.3
           for r in range(side*11,side*11+11) if r!=slot):
        return
    trail=[p]
    for j in range(t+1,min(t+15,len(pitch.frames))):
        f=pitch.frames[j]
        if f.get("cut") or not f.get("live") or f.get("restart") or f.get("throw_fit"):
            break
        q=project(f,sign)
        if q is None or dist(q,trail[-1])>7.5:
            break
        trail.append(q)
        if q[0]>=104 or q[0]<trail[-2][0]-0.8:
            break
    if len(trail)<3:
        return
    # The first measured displacement must actually leave the player's feet.
    if dist(p,trail[1])<1.6 or dist(p,trail[2])<4 or trail[2][0]<p[0]+1.6:
        return
    g=trail[2]
    crossing=p[1]+(105-p[0])*(g[1]-p[1])/(g[0]-p[0])
    if abs(crossing-34)>8:
        return
    keeper=None
    for i,(x,y) in enumerate(trail[1:],1):
        j=t+i
        if x>=103.7 and abs(y-34)<10 and i>=2:
            return dict(tick=t,slot=slot,end=j,point=[round(v,1) for v in p],
                        mouth=round(y,1),stop=None)
        if not pitch.continuous(t,j) or pitch.sign_for(j,side)!=sign:
            return
        coords=pitch.oriented(j,side)
        gap=np.linalg.norm(coords-[x,y],axis=1)
        # A disappearing shooter or a distant occluded defender does not
        # veto the ball flight. A potential intervening teammate still does.
        if any(not pitch.known[j,r] or not pitch.direct[j,r] and gap[r]<3
               for r in range(side*11,side*11+11) if r!=slot):
            return
        for other in np.flatnonzero(gap<1.7):
            if other==slot:
                if i>1:
                    return
            elif other//11==side:
                return
            elif x>94 and abs(y-34)<10:
                rivals=range((1-side)*11,(1-side)*11+11)
                if coords[other,0]>=max(coords[r,0] for r in rivals)-0.25:
                    keeper=int(other)
                elif i>1:
                    return
            elif i>1:
                return
        if keeper is not None and i>=2 and i+1<len(trail) and (
                trail[i+1][0]<x-0.8 or dist((x,y),trail[i+1])<1):
            if abs(crossing-34)<=4.5:
                return dict(tick=t,slot=slot,end=j,point=[round(v,1) for v in p],
                            mouth=None,stop=keeper)
            return
        if i>=2 and (x<=trail[i-1][0]+0.3 or dist(trail[i-1],(x,y))<1.3):
            return


def shots(pitch,people,spells,goals):
    # Look at every player close to a launch. A single-touch redirect may
    # be too brief to form a high-confidence spell, but still veto a name.
    candidates=[]
    for t in range(1,len(pitch.frames)-2):
        if pitch.segment[t]<0 or pitch.frames[t]["ball"][2] not in DIRECT:
            continue
        x,y=pitch.ball[t]
        if 40<x<65:
            continue
        if not pitch.continuous(t,t+1) or dist(pitch.ball[t],pitch.ball[t+1])<1.6:
            continue
        near=np.linalg.norm(pitch.xy[t]-pitch.ball[t],axis=1)
        prior=np.linalg.norm(pitch.xy[t-1]-pitch.ball[t-1],axis=1)
        for k in np.flatnonzero((pitch.direct[t] & (near<=1.85)) |
                               (~pitch.direct[t] & pitch.direct[t-1] & (prior<=1.85))):
            test=attempt(pitch,t,int(k))
            if test:
                test["near"]=float(near[k] if pitch.direct[t,k] else prior[k]+0.5)
                candidates.append(test)
    group=[]
    batches=[]
    for row in candidates:
        if group and (row["tick"]-group[0]["tick"]>4 or row["slot"]//11!=group[0]["slot"]//11):
            batches.append(group)
            group=[]
        group.append(row)
    if group:
        batches.append(group)
    results=[]
    for group in batches:
        # Multiple plausible teammates cannot be resolved by a leaderboard.
        if len({r["slot"] for r in group})!=1:
            continue
        row=min(group,key=lambda r:(r["near"],-r["tick"]))
        t,k=row["tick"],row["slot"]
        matches=[e for e in goals if e.get("side")==k//11 and e.get("evidence") in ("projection","tracked")
                 and abs(e["at"]-row["end"])<=3 and e["at"]>t]
        if len(matches)>1:
            continue
        goal=matches[0] if matches else None
        nearby=[e for e in goals if t-6<=e["at"]<=t+25]
        if goal is None and (nearby or row["stop"] is None and abs(row["mouth"]-34)<=4.5):
            # A ball near the net in an unconfirmed score window is not a miss.
            continue
        if goal and (row["stop"] is not None or abs(row["mouth"]-34)>5.2):
            continue
        if results and t-results[-1]["tick"]<8:
            continue
        measured=t if pitch.direct[t,k] else t-1
        recent=[s for s in spells if s["slot"]==k and s["eligible"] and
                s["first"]<=measured and measured-1<=s["last"]<=measured+1
                and pitch.connected(s["first"],measured,k)]
        spell=recent[-1] if recent else None
        # Observing an anonymous attempt is sufficient to train the model.
        # Attribution additionally requires the same stable, named control.
        tag=None
        if spell:
            release=spell["last"]
            # A shot starts at the last measured touch. An accelerating
            # ball can outlive the shooter's track. Never carry the name
            # to an unseen player, or past another possible touch.
            delayed = (goal is not None and release==t-1 and not pitch.direct[t,k]
                       and pitch.continuous(release,t) and (t,k) not in people.disputes
                       and pitch.known[release].all() and all(
                           dist(pitch.xy[release,r],pitch.ball[release])>(
                               2.6 if pitch.direct[release,r] else 5.2)
                           for r in range(22) if r!=k))
            if delayed or path(pitch,people,k,min(release,t),max(release,t)):
                tag=anchor(pitch,people,k,measured,strict=True) or anchor(pitch,people,k,release,strict=True)
                if tag and (abs(tag["tick"]-t)>1 or not path(
                        pitch,people,k,max(spell["first"],release-3),
                        release if delayed else max(t,release),tag["uid"])):
                    tag=None
        if tag and tag["tick"]<t:
            row["point"]=[round(v,1) for v in project(pitch.frames[tag["tick"]],pitch.sign_for(t,k//11))]
        row.pop("near",None)
        row.update(goal=goal["id"] if goal else None,tag=tag,
                   index=spell["index"] if spell else None)
        results.append(row)
    return results


def major_goals(attempts,players):
    budget=Counter()
    for shot in attempts:
        if shot["goal"] is not None and shot["tag"]:
            budget[shot["tag"]["uid"]]+=1
    for shot in attempts:
        tag=shot["tag"]
        if not tag or shot["goal"] is None or tag["cue"] not in (
                "text","handle","shirt","nickname","broadcast","joint"):
            continue
        uid=tag["uid"]
        person=players.get(uid)
        if (not person or person.get("evidence")!="observed" or
                (person.get("goals") or 0)<budget[uid] or
                (person.get("shots") or 0)<budget[uid]):
            continue
        x,y=shot["point"]
        # Leave a margin around the lines. A wide finish inside the box is
        # never described as a long-range strike.
        if x<87 or abs(y-34)>21.66:
            kind="outside"
        elif in_box((x,y)) and abs(y-34)>10 and aperture(x,y)<=18 and hypot(105-x,34-y)>=12:
            kind="angle"
        else:
            continue
        yield kind,shot
