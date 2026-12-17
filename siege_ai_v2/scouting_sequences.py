"""Bind tactical observations to defensible pieces of a track and source time.

All positions are 6 Hz, [start, end). A focus is a trace to inspect. A name
requires repeated matching visual cues on the exact fragment at the action.
"""
from collections import Counter
import numpy as np


def step(t,label,note):
    return {"at":int(t),"label":label,"note":note}


def team_play(phase,kind,title,detail,side,start,end,priority,*,spell=None,slot=None,target=None,person=None):
    return dict(phase=phase,kind=kind,title=title,detail=detail,side=side,start=start,end=end,
                priority=priority,spell=spell,slot=slot,target=target,person=person)


def combinations(pitch,spells,chains):
    for chain in chains:
        if chain["passes"]<2:continue
        a,b=chain["start"],chain["end"]-1
        if not pitch.continuous(a,b):continue
        sequence=[x for x in spells[chain["first"]:chain["last"]+1] if x["eligible"]]
        if len(sequence)<3 or any(s["slot"]//11!=chain["side"] for s in sequence):continue
        n=chain["passes"]
        title="Quick return pass" if chain["one_two"] else f"{n}-pass combination"
        note=f"Tracked {n} successive exchanges between teammates."
        if (gain:=chain["gain"]) is not None and abs(gain)>=3:
            note+=f" The ball finished {abs(gain):g} m {'further forward' if gain>0 else 'deeper'}."
        if chain["ending"]=="change":note+=" The next control was by the opposition."
        elif chain["ending"] in ("unresolved","end"):note+=" Later control was unclear."
        e=team_play("Link-up","combination",title,note,chain["side"],a,b+1,
              8 if chain["one_two"] else min(7,3+n),spell=chain["first"])
        e["steps"]=[]
        e["focus"]=[]
        for i,s in enumerate(sequence):
            action="Start" if i==0 else "Final touch" if i==len(sequence)-1 else f"Touch {i+1}"
            e["steps"].append(step(s["first"],action,
                    f"Control {i+1} of {len(sequence)}. "+pressure_note(s.get("pressure"))))
            interval=fragment(pitch,s["slot"],s["first"],s["first"],s["last"]+1)
            if interval:e["focus"].append([*interval,s["slot"],0])
        e["at"]=e["steps"][1]["at"]
        yield e


def pressure_note(p):
    from .scouting_press import detail
    return detail(p)


def flight_peaks(z):
    """Count separated height lobes. Never convert shape alone to a header."""
    peaks=[]
    for i,x in enumerate(z):
        if x<1.3 or i and z[i-1]>x or i+1<len(z) and z[i+1]>=x:continue
        if peaks:
            prev=peaks[-1]
            if i-prev<3 or min(z[prev],x)-min(z[prev:i+1])<1.1:
                if x>z[prev]:peaks[-1]=i
                continue
        peaks.append(i)
    return peaks


def flights(pitch,spells,windows):
    for window in windows:
        a,b=window["start"],window["end"]
        if not pitch.continuous(a,b-1):continue
        z=[(r.get("flight3d") or {}).get("z") or 0 for r in pitch.frames[a:b]]
        peaks=flight_peaks(z)
        peak=a+int(np.argmax(z))
        multi=len(peaks)>1
        first=window["first"]
        if first is not None:
            s=spells[first]
            if not (b<=s["first"]<=b+11 and pitch.continuous(a,s["first"])):first=None
        last=spells[first]["first"] if first is not None else None
        next_i=window["next"]
        if first is None or next_i is not None and not pitch.continuous(a,spells[next_i]["first"]):next_i=None
        title="Successive aerial paths" if multi else "Control after a flight" if first is not None else "Ball in the air"
        if multi:
            note=f"The reconstruction shows {len(peaks)} height peaks. A touch between them is possible."
        else:
            note=f"The airborne segment moved {window['travel']:g} m across the pitch."
        if first is not None:
            note+=f" The next measured control was {(last-b+1)/6:.1f} s after the last high sample."
            if next_i is not None:
                note+=" "+("The same side kept the next touch." if spells[next_i]["slot"]//11==s["slot"]//11
                             else "An opponent took the following touch.")
        else:note+=" No clear control was found at landing."
        until=spells[next_i]["first"]+1 if next_i is not None else last+1 if first is not None else b
        e=team_play("Aerial ball","flight",title,note,None,a,until,
                    5 if next_i is not None else 3 if first is not None else 1)
        e["focus"]=[]
        e["at"]=peak
        caption=f"Highest modelled point in this window, about {max(z):.1f} m. Height is an estimate."
        if z[0]>2 or z[-1]>2:caption+=" The camera may have missed part of the flight."
        e["steps"]=[step(a,"In flight","First high sample within this continuous view."),step(peak,"High point",caption)]
        for idx,label in [(first,"Next control"),(next_i,"Following touch")]:
            if idx is None:continue
            u=spells[idx]
            k,t=u["slot"],u["first"]
            e["steps"].append(step(t,label,pressure_note(u.get("pressure"))))
            span=fragment(pitch,k,t,t,min(until,u["last"]+1))
            if span:e["focus"].append([*span,k,0])
        yield e


def recoveries(pitch,control):
    """Follow individual movement after a change, keeping the prior shape separate."""
    recent={}
    for e in control["edges"]:
        if e["result"]!="change" or not (r:=e.get("response")):continue
        a,b=e["release"],e["received"]
        side=e["source"]//11
        if not pitch.continuous(a,b+12):continue
        people=[]
        for row in r["paths"]:
            j=row["slot"]
            distance=-row["first"]-row["second"]
            if (distance<6 or max(row["first"],row["second"])>-.8 or
                    not pitch.connected(b,b+12,j) or b-recent.get(j,-20)<12):continue
            if not pitch.direct[[b,b+6,b+12],j].all():continue
            people.append((distance,j,row))
        # One runner can assist another. The decision to move takes place
        # on a different timeline to the origin of the transition.
        for distance,j,row in sorted(people,reverse=True):
            recent[j]=b
            detail=f"The player moved {distance:.1f} m towards their own goal in the two seconds after the change."
            if row["central"]>=3:detail+=f" They also moved {row['central']:g} m closer to the centre."
            elif row["central"]<=-3:detail+=f" They moved {abs(row['central']):g} m towards the flank."
            if j==e["source"]:detail+=" The same track was near the previous control."
            item=team_play("Transition","recover","Recovery run",detail,side,b,b+13,4,slot=j,
                           target=e["target"],spell=e["i"],person=row["person"])
            item["steps"]=[step(b,"Change of side","The opposition gained control here."),
                step(b+6,"1 second",f"Moved {-row['first']:g} m towards goal in the first second."),
                step(b+12,"2 seconds",f"Moved another {-row['second']:g} m towards goal. This alone cannot establish marking responsibility.")]
            item["at"]=b+6
            yield item


def last_line(pitch,people,cover):
    for row in cover:
        response=row.get("response") or {}
        k=response.get("keeper")
        if not k:continue
        a,b,j=row["start"],row["end"],k["slot"]
        if not pitch.connected(a,b-1,j) or not pitch.direct[[a,b-1],j].all():continue
        gap=k["to_line"]-k["from_line"]
        if abs(gap)<3 and abs(k["after"]-k["initial"])<2:continue
        note=f"The gap between the two deepest players went from {k['from_line']:g} to {k['to_line']:g} m in 1.5 s."
        item=team_play("Defending","depth","Depth behind the line",note,row["side"],a,b,4,
             spell=row["spell"],person=people.within(j,a,b),slot=j,target=row["source"])
        item["at"]=b-1
        item["steps"]=[step(a,"Before",f"The deepest player was about {k['initial']:g} m from their goal line."),
                       step(b-1,"After",f"The same player finished {k['after']:g} m from goal. Depth alone does not establish a goalkeeper role.")]
        yield item


def fragment(pitch,slot,anchor,a,b):
    if slot is None or not 0<=anchor<len(pitch.track):return
    tag=pitch.track[anchor,slot]
    if tag<0:return
    loc=np.flatnonzero(pitch.track[a:b,slot]==tag)
    if len(loc):return [a+int(loc[0]),a+int(loc[-1])+1]


def annotate(e,pitch,people,spells,edges):
    if "focus" in e:return
    s=spells[e["spell"]]
    k=e["slot"]
    a,b=e["start"],e["end"]
    edge=edges.get(s["start"]) or {}
    # On a transfer the key visual evidence belongs to the release. On a
    # regain it belongs to the first touch, not to the previous player.
    if e["kind"] in ("receipt","regain","close","pressured"):at=s["first"]
    elif e["kind"] in ("alignment","screen") or k==s["slot"]:at=s["last"]
    else:at=a
    at=max(a,min(b-1,e.get("at",at)))
    e["at"]=at
    e["focus"]=[]
    own=fragment(pitch,k,at,a,b)
    if own:e["focus"].append([*own,k,0])
    person=e.get("person")
    if person:
        proof=fragment(pitch,k,at,person["first"],person["last"]+1)
        bound=people.within(k,*proof) if proof else None
        from .scouting_details import reading
        if (not own or not bound or bound["uid"]!=person["uid"] or
                not reading(pitch,people,k,at,bound)):
            e["person"]=None
            e["withheld"]="name and action do not share enough observations on a continuous track"
        else:
            e["person"]=dict(bound,context=True) if person.get("context") else bound
    if (target:=e.get("target")) is not None:
        link=edge.get("received",at) if target==edge.get("target") and k==s["slot"] else at
        if e["kind"]=="indirect":link=edge["via"]["tick"]
        if e["kind"]=="regain":link=a
        other=fragment(pitch,target,max(a,min(b-1,link)),a,b)
        if other:e["focus"].append([*other,target,1])
    from .scouting_press import attach
    attach(e,s,edge,spells)
    if e["kind"]=="regain":
        e["steps"]=[step(a,"Before","Last supported opposition control."),
                    step(s["first"],"Control",pressure_note(s.get("pressure")))]
        return
    if e.get("steps") or k!=s["slot"]:return
    steps=[]
    if a<=s["first"]<b:
        zone=s.get("zone")
        where=(" · ".join(zone).capitalize()+". ") if zone else ""
        steps.append(step(s["first"],"Control",where+pressure_note(s.get("pressure"))))
    if a<=s["last"]<b and s["last"]!=s["first"]:
        release=s.get("routes")
        note=pressure_note(s.get("release_pressure"))
        if release and release["options"]:
            n=len(release["options"])
            note+=f" Of {n} routes tested, {release['clear']} stayed clear across the speed assumptions."
        if (path:=edge.get("path")) and path.get("opponents_passed"):
            note+=f" The next control was beyond {path['opponents_passed']} opponents who started ahead of the ball."
        steps.append(step(s["last"],"Last touch",note))
    if e["kind"]=="indirect" and (via:=edge.get("via")):
        if via["state"]=="possible":
            steps.append(step(via["tick"],"Possible touch",
                f"{via['samples']} camera observations suggest a {round(via['angle'])}° turn. "
                "The ball was partly hidden. No personal outcome is assigned."))
        steps.append(step(edge["received"],"Next clear control",
            "The later possession does not identify who played the ball last."))
    if (next_t:=edge.get("received")) is not None and a<=next_t<b and edge["result"] in ("transfer","change"):
        note=pressure_note(spells[e["spell"]+1].get("pressure"))
        steps.append(step(next_t,"Next control",note))
    if len(steps)>1:e["steps"]=steps


def expand(pitch,control,tactics,people,events):
    spells=control["spells"]
    edges={e["start"]:e for e in control["edges"]}
    events.extend(combinations(pitch,spells,tactics["combinations"]))
    events.extend(flights(pitch,spells,tactics["aerials"]))
    events.extend(recoveries(pitch,control))
    events.extend(last_line(pitch,people,tactics["cover"]))
    from .scouting_incidents import add
    for e in events:
        annotate(e,pitch,people,spells,edges)
    add(pitch,control,tactics,events)
    for e in events:
        if any(not e["start"]<=s["at"]<e["end"] for s in e.get("steps",())):
            raise ValueError("review step outside sequence")
        if any(not e["start"]<=a<b<=e["end"] for a,b,_,_ in e["focus"]):
            raise ValueError("marker outside sequence")
    return dict(kinds=dict(Counter(e["kind"] for e in events)),
                withheld=sum(int("withheld" in e) for e in events))
