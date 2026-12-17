"""An inspectable player sample. A control can support several descriptions.

Each count refers only to the distinct recorded examples, never a match
total. A single observed piece of play cannot vote twice for an outcome.
"""
from collections import Counter,defaultdict
from .scouting_structure import point

MOVEMENT={"wide run","central outlet","recover","cover","close","depth","screen","alignment"}
PRESSURE={"at receipt","at release","arrived later"}


def location(pitch,k,t,side):
    p=pitch.oriented(t,side)
    if p is None or not pitch.direct[t,k]:return
    xy=p[k]
    if 0<=xy[0]<=105 and 0<=xy[1]<=68:return point(xy)


def marker(pitch,s,e,edge):
    k=e["slot"]
    side=k//11
    at=e["at"]
    release=s["last"]
    on_ball=e["kind"] not in MOVEMENT
    first=s["first"]
    if on_ball and s["slot"]!=k:raise ValueError("unmatched carrier")
    if not any(j==k and who==0 and a<=at<b for a,b,j,who in e["focus"]):
        raise ValueError("unbound person in player sample")
    if not on_ball:
        return dict(id=e["id"],at=at,point=location(pitch,k,at,side),kind=e["kind"],
                    group="support" if e["phase"]=="Off the ball" else "defence")
    final=pitch.connected(at,release,k) and s["measured_last"]
    initial=pitch.connected(first,at,k) and s["measured_first"]
    # A receipt is located at the first touch. Displacement to a later
    # receiver is measured from the release, which can be several metres away.
    t=at
    row=dict(id=e["id"],at=t,point=location(pitch,k,t,side),
             group="control",kind=e["kind"],outcome="unclear",pressure="unknown")
    if final and initial:
        row["pressure"]=s["pressure_phase"]
    elif initial and s.get("pressure") and s["pressure"]["state"]=="tight":
        row["pressure"]="at receipt"
    elif final and s.get("release_pressure") and s["release_pressure"]["state"]=="tight":
        row["pressure"]="at release"
    if not final or not edge or edge["result"] not in ("transfer","change"):return row
    if (edge["source"]!=k or edge["release"]!=release or
            not pitch.continuous(release,edge["received"])):return row
    row["outcome"]="teammate" if edge["result"]=="transfer" else "opponent"
    if (not row["point"] or pitch.sign_for(t,side)!=pitch.sign_for(edge["received"],side)
            or pitch.sign_for(t,side)!=pitch.sign_for(release,side)):return row
    dest=location(pitch,edge["target"],edge["received"],side)
    origin=location(pitch,k,release,side)
    if dest is not None and origin is not None:
        if t!=release:row["releasePoint"]=origin
        row["dest"]=dest
        if row["outcome"]=="teammate":
            row["gain"]=(edge.get("path") or {}).get("forward")
    return row


def totals(markers):
    spells=[r for r in markers if r["group"]=="control"]
    moved=Counter(r["group"] for r in markers)
    classified=[r for r in spells if r["pressure"]!="unknown"]
    tight=[r for r in classified if r["pressure"] in PRESSURE]
    gains=[r["gain"] for r in spells if r.get("gain") is not None]
    def outcome(rows,key):return sum(r["outcome"]==key for r in rows)
    return dict(observed=len(markers),controls=len(spells),support=moved["support"],defence=moved["defence"],
                teammate=outcome(spells,"teammate"),opponent=outcome(spells,"opponent"),
                unclear=outcome(spells,"unclear"),measured=len(classified),tight=len(tight),
                kept=outcome(tight,"teammate"),under_change=outcome(tight,"opponent"),
                under_unclear=outcome(tight,"unclear"),
                directed=len(gains),advanced=sum(g>=6 for g in gains),
                located=sum(bool(q["point"]) for q in markers))


def profiles(pitch,control,moments):
    by_person=defaultdict(list)
    for e in moments:
        if e.get("person"):by_person[e["person"]["uid"]].append(e)
    spells=control["spells"]
    edges={e["start"]:e for e in control["edges"]}
    result={}
    for uid,events in by_person.items():
        observations={}
        for e in events:
            if e["slot"] is None or e["spell"] is None:raise ValueError("unbound player note")
            # A linked regain and a subsequent first touch are one
            # control. Prefer the release description when available.
            movement=e["kind"] in MOVEMENT
            group=("off" if movement else "control",e["spell"],e["slot"])
            current=observations.get(group)
            def value(row):
                return (row["kind"] not in ("regain","receipt") and not movement,
                        row["priority"],-row["id"])
            if current is None or value(e)>value(current):observations[group]=e
        markers=[]
        for e in observations.values():
            s=spells[e["spell"]]
            markers.append(marker(pitch,s,e,edges.get(s["start"])))
        markers.sort(key=lambda r:(r["at"],r["id"]))
        result[uid]=dict(points=markers,counts=totals(markers),
                         cues=dict(Counter(e["person"]["source"] for e in observations.values())))
    return result
