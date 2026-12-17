"""Source-bound observations for 11v11 player profiles.

Every sample points to a specific marker, contact and tactical window. Only
resolved endpoints count. Absent observations are not evidence of zero skill.
"""
from collections import Counter, defaultdict
from math import dist
import numpy as np
from .scouting_matchups import (anchor, breaks_line, contest, distance, in_box,
                                     line_at, named_path, on_pitch, path, role_jobs, runs, through_lane, wide)
from .scouting_shots import major_goals, shots
from .scouting_form import GROUP

VERSION=1
TEXT=("text","handle","shirt","nickname","broadcast","joint")
TITLES={"outside":"Goal from outside the box", "angle":"Tight-angle goal",
        "low_xg":"Low-xG finish", "goal":"Clinical finish", "long_shot":"Long-range strike",
        "last":"Last-defender tackle", "save":"One-on-one save",
        "assist":"Line-breaking assist", "killer_pass":"High-xT killer pass",
        "line_break":"Line-breaking pass", "pressure_pass":"Progressive pass under pressure",
        "dribble":"Progressive dribble", "counter_stop":"Counter-attack stopped",
        "duel_win":"1v1 defensive win", "claim":"Commanding claim"}


def set_pair(e, key, slot, tick, pitch, people):
    proof=e.get("candidates",{}).get(key)
    if proof:
        if (proof["slot"]!=slot or proof["tick"]!=tick or not proof["direct"]
                or proof["offset"]!=0 or proof["readings"]<2):
            raise ValueError("unbound exchange observation")
        return proof
    return anchor(pitch,people,slot,tick)


def major(kind,tag,start,end,clock,point):
    if (kind not in TITLES or tag.get("offset")!=0 or tag.get("cue") not in TEXT
            or not tag.get("direct") or tag.get("readings",0)<2):
        return
    return dict(kind=kind,title=TITLES[kind],at=tag["tick"],end=end,
                start=start,clock=clock.at(tag["tick"]),slot=tag["slot"],
                cue=tag["cue"],point=[round(float(v),1) for v in point])


def gain_window(pitch,e,spells):
    """Distinguish a controlled intervention from an unclaimed loose ball."""
    s=spells[e["i"]+1]
    return (s["eligible"] and s["measured_first"] and s["measured_last"] and
            s["measured"]>=2 and not e["other"] and not e["unknown"] and
            pitch.connected(s["first"],s["last"],s["slot"]))


def one_on_one(pitch,row):
    side=row["slot"]//11
    t=row["tick"]
    setup=line_at(pitch,t,side)
    if setup is None or distance(row["point"])>18:
        return
    p,keeper,defs,_=setup
    if row["stop"] is not None and keeper!=row["stop"]:
        return
    if p[keeper,0]<=p[row["slot"],0] or dist(p[keeper],row["point"])>15:
        return
    if any(p[r,0]>p[row["slot"],0]-1.5 and dist(p[r],row["point"])<9 for r in defs):
        return
    return keeper


def collect(pitch,control,people,tactics,clock,players,withdrawn=()):
    players={p["uid"]:p for p in players}
    jobs=role_jobs(players.values())
    held=set(withdrawn)
    goals=[m for m in tactics["moments"] if m["kind"]=="finish"]
    steps=control["spells"]
    attempts=shots(pitch,people,steps,goals)
    edges={e["i"]:e for e in control["edges"] if "i" in e}
    rows=defaultdict(list)
    clips=defaultdict(list)
    seen=set()
    movements=[]
    releases={}

    def add(tag,key,ok,tick,*,point=None):
        if not tag or tag["uid"] in held or ok is None:
            return
        uid=tag["uid"]
        slot=tag["slot"]
        if (uid not in players or people.orientation not in (0,1)
                or not pitch.direct[tag["tick"],slot] or tag["readings"]<2):
            raise ValueError("observation without a measured identity")
        key_at=(uid,key,tick)
        if key_at in seen:
            return
        seen.add(key_at)
        # Include the exact cue, including any short bounded interpolation.
        record=[key,int(bool(ok)),int(tick),slot,tag["tick"],tag["first"],tag["last"],
                tag["cue"],tag["offset"]]
        if point is not None:
            record.append([round(float(x),1) for x in point])
        rows[uid].append(record)

    def feature(kind,tag,start,end,point):
        if not tag or tag["uid"] in held:
            return
        stop=min(len(pitch.frames)-1,end)
        item=major(kind,tag,max(0,start),stop,clock,point)
        if item and item["start"]<=item["at"]<stop:
            clips[tag["uid"]].append(item)

    runs(pitch,people,steps,add)
    recent={}
    for i,s in enumerate(steps):
        if not s["eligible"]:
            continue
        a,b,k=s["first"],s["last"],s["slot"]
        side=k//11
        edge=edges.get(i)
        p,q=pitch.oriented(a,side),pitch.oriented(b,side)
        if p is None or q is None or not pitch.connected(a,b,k):
            continue
        begin=anchor(pitch,people,k,a) if s["measured_first"] else None
        end=anchor(pitch,people,k,b) if s["measured_last"] else None
        # A box touch means one distinct measured control, never each frame.
        if (begin and in_box(p[k])) or (end and in_box(q[k])):
            tag=begin if begin and in_box(p[k]) else end
            if tag["tick"]-recent.get(tag["uid"],-100)>6:
                add(tag,"box",True,tag["tick"])
                recent[tag["uid"]]=tag["tick"]
        if (begin and s["measured_last"] and b-a>=3 and
                path(pitch,people,k,a,b,begin["uid"]) and s["travel_m"]>=4):
            add(begin,"carry",distance(p[k])-distance(q[k])>=8 or
                (not in_box(p[k]) and in_box(q[k])),a)
        duel=contest(pitch,people,s,edge)
        if duel is not None:
            at,arrived,j,lane,won,last=duel
            defender=named_path(pitch,people,j,at,arrived)
            if defender:
                add(defender,"duels",won,at)
                if lane:
                    add(defender,"wide",won,at)
                if (last and gain_window(pitch,edge,steps)
                        and not any(b<e["at"]<=arrived+30 for e in goals)):
                    tackle=set_pair(edge,"receiver",j,arrived,pitch,people)
                    player=players[defender["uid"]]
                    if (tackle and tackle["uid"]==defender["uid"] and
                            GROUP.get(player["position"],player["position"]) in ("CB","FB","WB","CDM")
                            and player.get("evidence")=="observed" and (player.get("tackles") or 0)>0):
                        feature("last",tackle,at-22,arrived+18,q[k])
            attacker=named_path(pitch,people,k,at,arrived)
            if attacker:
                add(attacker,"takeon",not won,at)
        if not edge or edge["result"] not in ("transfer","change"):
            continue
        j,r=edge["target"],edge["received"]
        if not pitch.continuous(b,r) or not pitch.direct[b,k] or not pitch.direct[r,j]:
            continue
        dest=pitch.oriented(r,side)
        if dest is None or pitch.sign[b]!=pitch.sign[r]:
            continue
        actor=set_pair(edge,"actor",k,b,pitch,people)
        target=set_pair(edge,"receiver",j,r,pitch,people)
        if actor and target and actor["uid"]==target["uid"]:
            continue
        same=edge["result"]=="transfer"
        if same!=(side==j//11):
            raise ValueError("unbound team change")
        if not same:
            add(actor,"lost",True,b)
            add(target,"won",True,r)
        start=q[k]
        goal=dest[j]
        ground=edge.get("flight",0)<1.2
        controlled=gain_window(pitch,edge,steps)
        crossing=(not ground and start[0]>=70 and wide(start) and
                  goal[0]>=88 and abs(goal[1]-34)<14 and edge["distance"]>=10)
        receiver=players.get(target["uid"]) if target else None
        if receiver and receiver["position"]=="GK" and not same and controlled:
            if crossing:
                add(target,"claims",True,r)
            if goal[0]<87 and goal[0]>65 and edge["distance"]>=10:
                add(target,"sweeps",True,r)
        if (not ground and edge["distance"]>=9 and target and controlled and
                pitch.pressure(r,j) and pitch.pressure(r,j)["metres"]<=2.5):
            # A contested aerial reception identifies the winner only.
            add(target,"aerial",True,r)
        if not same and controlled and edge["distance"]>=6 and ground:
            if pitch.direct[b,side*11:side*11+11].all() and through_lane(q,goal,k,side):
                add(target,"interceptions",True,r)
            if (start[0]>=91 and abs(start[1]-34)>10 and goal[0]<start[0]-1.5
                    and goal[0]>=81 and abs(goal[1]-34)<12):
                add(target,"cutstop",True,r)
        if not same and controlled and target:
            # Only reward an actual recovery, not being closest after the fact.
            before=[e for e in control["edges"] if e["result"]=="change"
                    and e["target"]//11==side and 2<=b-e["received"]<=40
                    and pitch.continuous(e["received"],r)]
            if before:
                trigger=before[-1]["received"]
                origin=pitch.oriented(trigger,side)
                if (origin is not None and goal[0]>49 and goal[0]-origin[before[-1]["target"],0]>=12
                        and not any(e["result"]=="change" and trigger<e["received"]<r for e in control["edges"])):
                    add(target,"counters",True,r)
            if start[0]>77 and goal[0]>=78:
                rival=pitch.pressure(a,k)
                if (rival and rival["nearest"]!=j and rival["metres"]<4 and
                        pitch.connected(a,b,rival["nearest"]) and pitch.connected(a,r,j) and
                        p[j,0]-p[rival["nearest"],0]>=3 and
                        q[k,0]-q[rival["nearest"],0]>=2 and dist(q[k],q[j])<5):
                    add(target,"cover",True,r)
        # Failed attempts count only if an actual teammate was down the lane.
        # Short tackles, shots and contacts in an unresolved crowd are omitted.
        if (edge["unknown"] or edge["other"] or edge["distance"]<4 or r-b<2
                or not same and (not pitch.direct[b,side*11:side*11+11].all()
                or not through_lane(q,goal,k,side) or
                any(abs(row["tick"]-b)<=2 for row in attempts))):
            continue
        add(actor,"passing",same,b)
        if (s.get("release_pressure") or {}).get("state")=="tight":
            add(actor,"pressure",same,b)
        if not same:
            continue
        forward=distance(start)-distance(goal)
        add(actor,"progressive",forward>=10 or (not in_box(start) and in_box(goal)),b)
        line=breaks_line(pitch,b,r,k,j)
        if line is not None:
            add(actor,"lines",line,b)
        if start[0]>=91 and abs(start[1]-34)>10 and goal[0]<=start[0]-1.5 and goal[0]>=81 and abs(goal[1]-34)<12:
            add(actor,"cutbacks",True,b)
        if in_box(start) or start[0]>65:
            if b-a<=6 and goal[0]<start[0]-1 and edge["distance"]<=16:
                add(actor,"layoff",True,b)
        releases[i]=(actor,target,line)
        move=[round(float(x),1) for x in (*start,*goal)]
        if actor and actor["uid"] not in held:
            add(actor,"move",True,b,point=move)
        movements.append([b,r,k,j,*move])

    for row in attempts:
        tag=row["tag"]
        t=row["tick"]
        if tag and tag["uid"] not in held:
            p=players[tag["uid"]]
            if ((p.get("shots") is not None and p["shots"]<=0)
                    or row["goal"] is not None and p.get("goals")==0):
                tag=None
        else:
            tag=None
        if tag:
            add(tag,"shot",row["goal"] is not None,t,point=row["point"])
        if (row["stop"] is not None or row["goal"] is not None):
            keeper=one_on_one(pitch,row)
            if keeper is not None:
                saved=row["stop"]==keeper
                keep=anchor(pitch,people,keeper,row["end"]) or anchor(pitch,people,keeper,t)
                if (keep and players[keep["uid"]]["position"]=="GK"
                        and path(pitch,people,keeper,t,row["end"],keep["uid"])):
                    add(keep,"stops",saved,t)
                    if (saved and (players[keep["uid"]].get("saves") or 0)>0
                            and not any(t<=e["at"]<=row["end"]+24 for e in goals)):
                        feature("save",keep,t-25,row["end"]+18,row["point"])
        index=row["index"]
        if index is None or index-1 not in releases:
            continue
        actor,target,line=releases[index-1]
        previous=edges[index-1]
        if (not actor or previous["target"]!=row["slot"] or t-previous["received"]>15
                or not pitch.continuous(previous["received"],t)):
            continue
        add(actor,"key",True,previous["release"],point=row["point"])
        if (line and tag and target and tag["uid"]==target["uid"] and row["goal"] is not None
                and (players[actor["uid"]].get("assists") or 0)>0
                and (players[tag["uid"]].get("goals") or 0)>0):
            feature("assist",actor,previous["release"]-20,row["end"]+12,row["point"])
    for kind,row in major_goals(attempts,players):
        feature(kind,row["tag"],row["tick"]-33,row["end"]+16,row["point"])

    # Keep one proof per distinct opportunity, independent of how many
    # descriptive tags the replay UI assigns to it.
    all_rows={}
    for uid,items in sorted(rows.items()):
        role=players[uid]["position"]
        key=GROUP.get(role,role)
        all_rows[str(uid)]={"job":jobs.get(uid,key),"role":key,
                            "events":sorted(items,key=lambda r:(r[2],r[0])),
                            "major":clips.get(uid,[])}
    model=training(pitch,steps,edges,attempts,goals)
    return dict(version=VERSION,people=all_rows,model=model)


def training(pitch,spells,edges,attempts,goals):
    # Anonymous controls only. Labelling a change of side requires a
    # supported exchange. An unresolved interruption is never a loss.
    controls=[]
    for i,s in enumerate(spells):
        if not s["eligible"] or not s["measured_first"]:
            continue
        a,k=s["first"],s["slot"]
        p=pitch.oriented(a,k//11)
        if p is None or not pitch.direct[a,k] or not on_pitch(p[k]):
            continue
        n=i
        while n in edges and edges[n]["result"] in ("transfer","retained"):
            n+=1
        e=edges.get(n)
        b=spells[n]["last"]
        if b-a>90:
            continue
        finish=any(0<=m["at"]-b<=12 and m["side"]==k//11 and m.get("evidence") in ("tracked","projection")
                   for m in goals)
        if not finish and (not e or e["result"]!="change"):
            continue
        controls.append([round(float(x),1) for x in p[k]]+[int(finish)])
    return dict(chances=[r["point"]+[int(r["goal"] is not None)] for r in attempts if on_pitch(r["point"])],
                controls=controls)
