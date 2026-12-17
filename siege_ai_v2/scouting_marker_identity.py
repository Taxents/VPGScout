"""Cross-window controller hypotheses. No transfer across fixtures, no publication."""
from collections import Counter,defaultdict
from .scouting_continuity import paths


def witnesses(raw,reads):
    """Treat all peaks at one screen coordinate as a single triangle."""
    at=defaultdict(set)
    visible=defaultdict(Counter)
    for t,_,c,q,x,y in raw:
        if q>=.70:
            at[t].add((c,x,y))
    for t,row in at.items():
        for c,x,y in row:
            visible[c][t]+=1
    # Reject shared opponent markers and palette collisions across the entire match.
    usable={c for c,times in visible.items() if c!=1 and len(times)>=100
            and sum(v!=1 for v in times.values())/len(times)<.005}
    votes=defaultdict(lambda:defaultdict(set))
    for hit in reads:
        t=hit["tick"]
        near=[c for c,x,y in at[t] if abs(x-hit["x"])<=2 and 8.5<=y-hit["y"]<=11.5]
        if len(near)==1 and near[0] in usable and visible[near[0]][t]==1:
            votes[near[0]][hit["uid"]].add(t)
    return votes,visible


def infer(spans,markers,raw,reads,clubs,anchors):
    votes,visible=witnesses(raw,reads)
    orientation=defaultdict(set)
    for r in anchors:
        orientation[r["uid"]].add(clubs[r["uid"]]^(r["slot"]//11))
    mapping={}
    for c,people in votes.items():
        if len(people)!=1:
            continue
        uid,ticks=next(iter(people.items()))
        sides=Counter(next(iter(s)) for u,s in orientation.items() if u!=uid and len(s)==1)
        if len(sides)!=1 or max(sides.values())<2:
            continue
        side=clubs[uid]^next(iter(sides))
        if len(ticks)<5 or len({t//60 for t in ticks})<3:
            continue
        mapping[c]=(uid,side,ticks)
    identities=Counter(v[0] for v in mapping.values())
    results=[]
    for run in paths(spans,markers):
        c=run[0]["colour"]
        if c not in mapping:
            continue
        uid,side,ticks=mapping[c]
        slot=run[0]["slot"]
        if identities[uid]!=1 or slot//11!=side or len(run)<4:
            continue
        a,b=run[0]["tick"],run[-1]["tick"]+1
        # The proposed interval and its surrounding 10 seconds are never used
        # to learn a name. Test against the withheld observations separately.
        training={t for t in ticks if t<a-60 or t>=b+60}
        if len(training)<5 or len({t//60 for t in training})<3:
            continue
        if any(visible[c][t]>1 for t in range(a,b)):
            continue
        if sum(r["kit"]==side for r in run)<3 or len(run)<.70*(b-a):
            continue
        if any(r["start"]<b and a<r["end"] and (r["uid"]==uid or r["slot"]==slot)
               for r in anchors):
            continue
        results.append(dict(slot=slot,uid=uid,start=a,end=b,colour=c,
                            ticks=[r["tick"] for r in run],training=sorted(training)))
    return [r for r in results if not any(o is not r and (o["uid"]==r["uid"] or o["slot"]==r["slot"])
            and o["start"]<r["end"] and r["start"]<o["end"] for o in results)]


def crosscheck(spans,markers,raw,reads,clubs,checked):
    """Rebuild names and team orientation without any OCR from each held-out fold."""
    from .scouting_links import groups
    results=defaultdict(Counter)
    for fold in range(5):
        def held(t):
            return (t//180)%5==fold
        training=[r for r in reads if not held(r["tick"])]
        anchors=groups(spans,[r for r in checked if not held(r["tick"])],clubs)
        proposals=infer(spans,markers,raw,training,clubs,anchors)
        seen=set()
        for r in checked:
            t=r["tick"]
            if not held(t) or r["kit"]!=r["slot"]//11:
                continue
            for p in proposals:
                if not p["start"]<=t<p["end"] or p["slot"]!=r["slot"]:
                    continue
                key=(p["uid"],r["uid"],t//180)
                if key in seen:
                    continue
                seen.add(key)
                results[p["uid"]]["agreed" if p["uid"]==r["uid"] else "disagreed"]+=1
    return {uid:dict(counts) for uid,counts in results.items()}
