"""11v11 opportunities on nominal 105 x 68 coordinates, sampled at 6 Hz.

Determine the initial opponent and line before measuring any response. An
emergency covering player never inherits the original marker's opportunity.
An ambiguous exchange, rotation, camera cut or identity switch is omitted.
"""
from math import dist, hypot
import numpy as np
from .scouting_actions import DIRECT
from .scouting_details import reading


def role_jobs(players):
    """Treat a position index as a team-sheet job only on a complete side."""
    sides = {}
    for p in players:
        sides.setdefault(p["club"], []).append(p)
    jobs = {}
    for team in sides.values():
        shapes = {p.get("team_formation") for p in team}
        slots = {p.get("position_idx") for p in team}
        if (len(team) != 11 or len({p["uid"] for p in team}) != 11
                or len(slots) != 11 or len(shapes) != 1
                or not slots.issuperset(range(1,11)) or not slots.intersection((-1,0))
                or any((p["position_idx"] in (-1,0))!=(p["position"]=="GK") for p in team)):
            continue
        shape = (next(iter(shapes)) or "").strip()
        if not shape:
            continue
        cbs = {p["position_idx"] for p in team if p["position"] == "CB"}
        dms = sum(p["position"] == "CDM" for p in team)
        for p in team:
            pos, slot, uid = p["position"], p["position_idx"], p["uid"]
            if pos == "CB":
                if shape.startswith("3-") and cbs == {1,2,3}:
                    jobs[uid] = "CCB" if slot == 2 else "WCB"
                elif shape.startswith("4-") and cbs == {2,3}:
                    jobs[uid] = "CB4"
            elif pos == "CDM" and dms in (1,2):
                jobs[uid] = f"DM{dms}"
            elif pos in ("LM", "RM") and shape.startswith("3-"):
                jobs[uid] = "WM3"
    return jobs


def anchor(pitch, people, slot, tick, *, strict=False):
    """Two consistent, direct identity readings on an unbroken track.

    A short sandwich is permitted for observations, never a highlight.
    No name is carried over a cut, dispute, identity change or another slot.
    """
    if not pitch.direct[tick,slot]:
        return
    a, b = tick, tick
    while tick-a<3 and pitch.connected(a-1,tick,slot):
        a -= 1
    while b-tick<3 and pitch.connected(tick,b+1,slot):
        b += 1
    p = people.within(slot, a, b+1)
    proof = reading(pitch, people, slot, tick, p)
    if not proof or proof["offset"] != 0 and (strict or abs(proof["offset"]) > 2
            or not proof["first"] < tick < proof["last"]):
        return
    uid = p["uid"]
    for t in range(proof["first"],proof["last"]+1):
        if not pitch.direct[t,slot] or people.by_uid[uid].get(t, (slot,))[0] != slot:
            return
    return dict(uid=uid, slot=slot, tick=tick, **proof)


def path(pitch, people, slot, start, end, uid=None):
    if (not pitch.connected(start,end,slot) or not pitch.direct[start:end+1,slot].all()
            or not pitch.sign[start] or not (pitch.sign[start:end+1] == pitch.sign[start]).all()):
        return False
    if np.linalg.norm(np.diff(pitch.xy[start:end+1,slot], axis=0), axis=1).max(initial=0)>2.6:
        return False
    for t in range(start,end+1):
        if (t,slot) in people.disputes:
            return False
        hit = people.by_slot[slot].get(t)
        if uid is not None and (hit and hit[0]!=uid or people.by_uid[uid].get(t,(slot,))[0]!=slot):
            return False
    return True


def opponents(side):
    other = (1-side)*11
    return range(other, other+11)


def on_pitch(pt):
    return 0 <= pt[0] <= 105 and 0 <= pt[1] <= 68


def in_box(pt):
    return 88.5 <= pt[0] <= 105 and abs(pt[1]-34) <= 20.16


def wide(pt):
    return bool(abs(pt[1]-34) >= 17)


def distance(pt):
    return hypot(105-pt[0],pt[1]-34)


def line_at(pitch,t,side):
    """Second deepest opponent. The actual keeper need not be deepest."""
    points = pitch.oriented(t, side)
    rivals = opponents(side)
    if points is None or not pitch.direct[t,rivals].all():
        return
    order = sorted(rivals, key=lambda j:points[j,0], reverse=True)
    if points[order[0],0]-points[order[1],0]<4:
        return
    return points, order[0], order[1:], float(points[order[1],0])


def runner(pitch, people, t, side, slot, carrier, initial):
    """A forward sprint from in front of the line to beyond it in 1.5 s."""
    p, keeper, defenders, line = initial
    end = t+9
    start_x, start_y = p[slot]
    if (slot==carrier or not 54<=line<=94 or not 0.75<=line-start_x<=10
            or p[carrier,0] > line-1 or not 0 < line-p[carrier,0] < 47
            or not path(pitch, people, slot,t,end)):
        return
    final = line_at(pitch,end,side)
    if final is None or final[1]!=keeper:
        return
    q, _, _, new_line = final
    # Hold the starting line fixed too, so stepping out cannot fabricate a run.
    if (q[slot,0] < max(line+1.5, new_line-3.0) or q[slot,0]-start_x<5
            or abs(q[slot,1]-start_y)>10 or not on_pitch(q[slot])):
        return
    # Freeze the single, goal-side defender at the trigger. A second possible
    # owner in the same lane makes this a team action only.
    assignments = sorted((dist(p[j],p[slot]),j) for j in defenders
                         if p[j,0] >= start_x-0.8 and abs(p[j,1]-start_y)<6.5)
    marker = None
    outcome = None
    if assignments and assignments[0][0] <= 8 and (
            len(assignments) == 1 or assignments[1][0] > assignments[0][0]+2):
        marker = assignments[0][1]
        if path(pitch, people, marker, t, end):
            gap = dist(q[marker],q[slot])
            other = min(dist(q[j],q[slot]) for j in defenders if j!=marker)
            if gap<=4.2 and q[slot,0]-q[marker,0]<=3.2 and q[marker,0]-p[marker,0]>=2:
                outcome = True
            elif gap>=6 and q[slot,0]-q[marker,0]>4 and other>5.5:
                # A switch of runner or successful handover is inconclusive.
                other_runs = [j for j in range(side*11,side*11+11) if j not in (carrier,slot)]
                if pitch.direct[end,other_runs].all() and all(dist(q[j],q[marker])>5 for j in other_runs):
                    outcome = False
    return marker, outcome


def runs(pitch,people,spells,add):
    last = {}
    for s in spells:
        t, carrier = s["first"], s["slot"]
        side = carrier//11
        if not (s["eligible"] and s["measured_first"] and pitch.direct[t,carrier]
                and pitch.frames[t]["ball"][2] in DIRECT and pitch.continuous(t,t+9)):
            continue
        initial = line_at(pitch,t,side)
        if initial is None:
            continue
        for slot in range(side*11,side*11+11):
            if last.get(slot,-100)+15>=t:
                continue
            result = runner(pitch,people,t,side,slot,carrier,initial)
            if result is None:
                continue
            marker,tracked = result
            last[slot] = t
            for key, who, value in (("runs",slot,True),("tracked",marker,tracked)):
                if value is None:
                    continue
                tag = named_path(pitch,people,who,t,t+9)
                if tag:
                    add(tag,key,value,t)


def named_path(pitch,people,k,a,b):
    """Only carry a name within this measured, uncontested marker fragment."""
    if not path(pitch,people,k,a,b):
        return
    for t in (a,b,*range(a+1,b)):
        if t not in people.by_slot[k]:
            continue
        tag=anchor(pitch,people,k,t,strict=True)
        if tag and path(pitch,people,k,a,b,tag["uid"]):
            # Reject an unlabelled crossover with another teammate.
            mates=[j for j in range((k//11)*11,(k//11)*11+11) if j!=k]
            for i in range(a,b+1):
                if i in people.by_slot[k]:
                    continue
                if (not pitch.known[i,mates].all() or
                        any(dist(pitch.xy[i,k],pitch.xy[i,j])<(1.9 if pitch.direct[i,j] else 4.) for j in mates)):
                    return
            return tag


def contest(pitch,people,spell,next_edge):
    """Follow a primary defender from the approach to a measured outcome.

    A retained dribble can last longer than its 1v1. Conversely a duel
    can end after the last secure touch, inside a loose-ball interval.
    Require positive evidence at both ends and reject a third challenger.
    """
    k,a,b = spell["slot"],spell["first"],spell["last"]
    side=k//11
    if not spell["eligible"] or a>b or not pitch.continuous(a,b):
        return
    edge = next_edge if next_edge and next_edge["result"]=="change" else None
    won_at = edge["received"] if edge else None
    for t in range(a,b+1):
        if (not pitch.direct[t,k] or pitch.frames[t]["ball"][2] not in DIRECT
                or dist(pitch.xy[t,k],pitch.ball[t])>2.05):
            continue
        setup=line_at(pitch,t,side)
        if setup is None:
            continue
        p,keeper,defs,_=setup
        if p[k,0]<43:
            continue
        ordered=sorted((dist(p[j],p[k]),j) for j in defs)
        d,j=ordered[0]
        if (not 1.15<=d<=6.2 or ordered[1][0]<max(5.5,d+2.25)
                or not -0.5<=p[j,0]-p[k,0]<=6 or dist(p[keeper],p[k])<6):
            continue
        lane=wide(p[k])
        horizon=min(b,t+12)
        recovery=(edge and won_at-t<=12 and 1<=won_at-b<=5 and edge["target"]==j
                  and edge["distance"]<=5.5 and not edge["other"] and not edge["unknown"]
                  and edge["contested"]<=3 and edge["flight"]<1.2
                  and pitch.continuous(t,won_at))
        if recovery:
            horizon=won_at
        close=None
        for u in range(t,horizon+1):
            if (not pitch.connected(t,u,k) or not pitch.connected(t,u,j) or
                    not pitch.direct[u,j] or not pitch.direct[u,k] or pitch.sign[t]!=pitch.sign[u]):
                break
            q=pitch.oriented(u,side)
            gap=dist(q[k],q[j])
            if not pitch.known[u,list(defs)].all() or any(
                    dist(q[h],q[k])<(3.2 if pitch.direct[u,h] else 5.2) for h in defs if h!=j):
                break
            measured=pitch.frames[u]["ball"][2] in DIRECT
            if gap<=2.9 and measured and min(dist(pitch.xy[u,h],pitch.ball[u]) for h in (k,j))<=2.1:
                close=u
            if close is None:
                continue
            if (u<=b and measured and u-t>=3 and q[k,0]-p[k,0]>=3.8
                    and q[k,0]-q[j,0]>=2.25 and gap>=3.2
                    and dist(pitch.xy[u,k],pitch.ball[u])<=1.95 and u-close>=1
                    and path(pitch,people,k,t,u) and path(pitch,people,j,t,u)):
                return t,u,j,lane,False,False
            if (recovery and u==won_at and measured and u-close<=4
                    and dist(pitch.xy[u,j],pitch.ball[u])<=1.95
                    and path(pitch,people,k,t,u) and path(pitch,people,j,t,u)):
                # Assess last-defender status before the recovery, with all
                # potential cover and the goal-side keeper directly observed.
                v=pitch.oriented(b,side)
                last=(not lane and distance(v[k])<23 and abs(v[k,1]-34)<=12
                      and pitch.direct[b,list(defs)].all() and pitch.direct[b,keeper]
                      and v[keeper,0]-v[k,0]>4 and dist(v[k],v[j])<3
                      and all(v[m,0]<v[k,0]-1.5 or dist(v[m],v[k])>12 for m in defs if m!=j))
                return t,u,j,lane,True,bool(last)


def breaks_line(pitch,a,b,k,j):
    """A pass across a compact group on both sides of the passing corridor."""
    side=k//11
    rivals=list(opponents(side))
    if (not pitch.direct[a,rivals].all() or not pitch.direct[b,rivals].all()
            or not all(pitch.connected(a,b,r) for r in rivals)):
        return
    p,q=pitch.oriented(a,side),pitch.oriented(b,side)
    if p is None or q is None or q[j,0]-p[k,0]<8:
        return False
    cuts=[]
    for r in rivals:
        if p[r,0] < p[k,0]+2 or p[r,0]>q[j,0]-2 or q[r,0]>=q[j,0]-1:
            continue
        portion = (p[r,0]-p[k,0])/(q[j,0]-p[k,0])
        delta = p[r,1]-(p[k,1]+portion*(q[j,1]-p[k,1]))
        cuts.append((p[r,0],delta))
    return any(abs(x-xx)<=4 and -12<=y<=0 and 0<=yy<=12 and 4<=yy-y<=19
               for x,y in cuts for xx,yy in cuts)


def through_lane(p,q,k,side):
    """An intercepted release must have a plausible teammate down its path."""
    step=q-p[k]
    length=float(np.linalg.norm(step))
    if length<5:
        return False
    unit=step/length
    for j in range(11*side,11*side+11):
        if j==k or not np.isfinite(p[j]).all():
            continue
        x,y = p[j]-p[k]
        ahead=x*unit[0]+y*unit[1]
        across=abs(x*unit[1]-y*unit[0])
        if length-2<=ahead<=length+14 and across<=min(6,1.8+0.18*ahead):
            return True
    return False
