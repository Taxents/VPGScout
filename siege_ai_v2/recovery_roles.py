"""Squad-screen evidence, kept separate from in-play track assignments.

A named position on the tactics board is a setup at a specific time. A
participant can swap during play and the avatar can have a different name.
"""
from collections import Counter,defaultdict
from math import dist
import re
from statistics import median


def key(label):
    return re.sub("[^A-Z0-9]","",(label or "").upper())


def episodes(rows):
    current=[]
    for r in sorted(rows,key=lambda x:x["tick"]):
        if current:
            prev=current[-1]
            if prev["tick"]==r["tick"]:raise ValueError("duplicate tactics frame")
            # A change in setup breaks an episode even without a cut.
            matching=sum(any(q["role"]==p["role"] and dist((q["x"],q["y"]),(p["x"],p["y"]))<=12
                              for q in prev["positions"]) for p in r["positions"])
            if (r["view"]!=prev["view"] or r["tick"]-prev["tick"]>18
                    or matching<min(len(r["positions"]),len(prev["positions"]))-1):
                yield current
                current=[]
        current.append(r)
    if current:yield current


def consensus(rows):
    groups=defaultdict(list)
    for row in rows:
        claimed=set()
        for p in row["positions"]:
            x,y=p["x"],p["y"]
            if not (85<=x<=720 and 105<=y<=395 and .45<=p["confidence"]<=1):continue
            zone=next((k for k in groups if dist((x,y),k)<12),(x,y))
            if zone in claimed:continue
            claimed.add(zone)
            groups[zone].append(p)
    points=[]
    for members in groups.values():
        role,n=Counter(p["role"] for p in members).most_common(1)[0]
        if n<max(2,.33*len(rows),.8*len(members)):continue
        samples=[p for p in members if p["role"]==role]
        labels=Counter(key(p["label"]) for p in samples if p.get("label") and (p["read"] or 0)>=.57)
        label,votes=labels.most_common(1)[0] if labels else (None,0)
        if votes<max(2,.55*sum(labels.values())):label=None
        # A captain badge can merge with the handle. Preserve both readings
        # and require observations with the badge absent before considering it.
        unprefixed=label[1:] if label and label.startswith("C") and labels[label[1:]] else None
        points.append(dict(role=role,label=label,votes=votes if label else 0,seen=n,
            unprefixed=unprefixed,
            x=round(median(p["x"] for p in samples)),y=round(median(p["y"] for p in samples))))
    if (len(points)>11 or len(points)<8 or sum(p["role"]=="GK" for p in points)!=1
            or sum(p["role"]=="CB" for p in points)<2):return []
    points.sort(key=lambda p:(p["x"],p["y"]))
    for p in points:
        r=p["role"]
        group=[q for q in points if q["role"]==r]
        p["lane"]=r
        if r in {"ST","CF","CAM","CM","CDM","CB"} and len(group) in (2,3) and len(points)==11:
            j=group.index(p)
            side=("LR" if len(group)==2 else "LCR")[j]
            p["lane"]=side+r if side!="C" or r=="CB" else r
    return sorted(points,key=lambda p:(p["y"],p["x"]))


def shape(points):
    """Describe the displayed role bands, never assume the shape observed during play."""
    if len(points)!=11:return
    bands=[{"LB","CB","RB"},{"CDM","LWB","RWB"},{"LM","CM","RM"},{"CAM"},{"LW","ST","RW","CF"}]
    counts=[sum(p["role"] in band for p in points) for band in bands]
    if sum(counts)!=10:return
    return "-".join(str(n) for n in counts if n)


def attribute(positions,people,clubs):
    names=defaultdict(set)
    for p in people:
        name=key(p["username"])
        if name:names[name].add(p["uid"])
    provisional={}
    for i,spot in enumerate(positions):
        label=spot["label"]
        if not label or len(label)<3:continue
        candidates=names.get(label,set())
        kind="exact"
        if (not candidates and spot.get("unprefixed") and len(spot["unprefixed"])>=3
                and spot["votes"]>=3):
            kind="badge"
            candidates=names.get(spot["unprefixed"],set())
        if not candidates and len(label)>=5:
            kind="partial"
            candidates={uid for name,ids in names.items() if label in name for uid in ids}
        if len(candidates)!=1:continue
        uid=next(iter(candidates))
        observed=next(p["position"] for p in people if p["uid"]==uid)
        if observed!=spot["role"]:continue
        provisional[i]=(uid,kind)
    counts=Counter(uid for uid,kind in provisional.values())
    sides=Counter(clubs[uid] for uid in counts if counts[uid]==1)
    if len(sides)!=1 or max(sides.values())<2:return None
    if not any(kind=="exact" and counts[uid]==1 for uid,kind in provisional.values()):return None
    side=next(iter(sides))
    for i,(uid,kind) in provisional.items():
        if counts[uid]==1 and clubs[uid]==side:
            positions[i].update(candidate=uid,match=kind)
    return side


def analyse(screen,people,clubs):
    if not screen:return []
    roster={p["uid"] for p in people}
    if set(clubs)!=roster or Counter(clubs.values())!={0:11,1:11}:
        raise ValueError("invalid diagram roster")
    results=[]
    for rows in episodes(screen["menus"]):
        if len(rows)<3 or rows[-1]["tick"]-rows[0]["tick"]<12:continue
        points=consensus(rows)
        if not points:continue
        side=attribute(points,people,clubs)
        results.append(dict(start=rows[0]["tick"],end=rows[-1]["tick"]+1,view=rows[0]["view"],
            samples=len(rows),side=side,shape=shape(points),positions=points,
            observed_at=[r["tick"] for r in rows],publication=False))
    return results
