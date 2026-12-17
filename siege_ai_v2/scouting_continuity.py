"""Within-fragment identity context. No global colour-to-person mapping."""
from collections import Counter,defaultdict
from math import dist
import hashlib
import json
from .scouting_contacts import body_pixels
from .scouting_actions import DIRECT,SIDES,boundary


def sources(source,revision):
    return sorted((source.parent.parent/"scouting-controllers"/revision).glob("*.json"))


def observations(path,rev,block,raw,rows,meta):
    data=json.loads(path.read_bytes())
    first=block*360
    expected=dict(revision=rev,first=first,end=first+len(rows)//5,version=1,
                  block=hashlib.sha256(raw).hexdigest())
    if data["spec"]!=expected:
        raise ValueError("unbound controller evidence")
    yield from measured(data["marks"],first,expected["end"],rows,meta)


def measured(records,first,end,rows,meta):
    """Associate controller detections with their original camera block."""
    by_tick=defaultdict(list)
    for t,idx,c,q,x,y in records:
        if not first<=t<end or c not in (1,*range(4,15)) or not 0<=q<=1:
            raise ValueError("invalid marker")
        by_tick[t].append((idx,c,q,x,y))
    for t,markers in by_tick.items():
        f=meta["frames"][t]
        if boundary(f) or f.get("supplemental_pose") or not f.get("camera_pose") or any(len(f[k])!=11 for k in SIDES):
            continue
        model=meta["projection_model"]
        players=body_pixels(f,model)
        bodies=rows[(t-first)*5+2-t%2][3]
        counts=Counter((x,y) for _,_,_,x,y in markers)
        candidates=[]
        for idx,c,q,x,y in markers:
            if q<.68 or counts[x,y]!=1:
                continue
            if type(idx)!=int or not 0<=idx<len(bodies):
                raise ValueError("controller body reference is outside this frame")
            b=bodies[idx]
            if abs(b[0]-x)>11 or not 1<=b[1]-b[2]-y<=21:
                continue
            if any(j!=idx and p[3]>=.56 and abs(p[0]-x)<14
                   and 0<=p[1]-p[2]-y<=23 for j,p in enumerate(bodies)):
                continue
            order=sorted((dist(b[:2],p),k) for k,p in enumerate(players))
            error,k=order[0]
            if error>min(b[2]*.5,17) or order[1][0]<error+11 or f[SIDES[k//11]][k%11][3] not in DIRECT:
                continue
            candidates.append(dict(tick=t,slot=k,colour=c,score=q,x=x,y=y,shirt=b[4:]))
        totals=Counter(r["slot"] for r in candidates)
        for r in candidates:
            if totals[r["slot"]]==1:
                yield r


def paths(spans,markers):
    """Stop at a conflicting marker, contradictory kit, close crossing or missed detections."""
    by_slot=defaultdict(dict)
    for r in markers:
        by_slot[r["slot"]][r["tick"]]=r
    for a,b,k in spans:
        active=[]
        for t in range(a,b):
            r=by_slot[k].get(t)
            if r is None:
                continue
            if active and (t-active[-1]["tick"]>3 or r["colour"]!=active[-1]["colour"]
                           or r["kit"]==1-k//11):
                yield active
                active=[]
            if r["kit"]!=1-k//11:
                active.append(r)
        if active:
            yield active


def extend(spans,markers,anchors,reads):
    """Keep observed nameplate boundaries unchanged. Expose context separately."""
    direct=defaultdict(list)
    for r in reads:
        direct[r["slot"]].append(r)
    proposals=[]
    for track in paths(spans,markers):
        slot=track[0]["slot"]
        a,b=track[0]["tick"],track[-1]["tick"]+1
        if b-a<5:
            continue
        index={r["tick"]:r for r in track}
        for anchor in anchors:
            if anchor["slot"]!=slot:
                continue
            confirmed=[t for t in anchor["ticks"] if t in index and index[t]["kit"]==slot//11]
            if len(confirmed)<2:
                continue
            # White opponent markers are indistinguishable. They can support
            # short uninterrupted motion, never a link across missing bodies.
            limit=6 if track[0]["colour"]==1 else 18
            lo=max(a,confirmed[0]-limit)
            hi=min(b,confirmed[-1]+limit+1)
            if any(lo<=r["tick"]<hi and r["uid"]!=anchor["uid"] for r in direct[slot]):
                continue
            for start,end in ((lo,anchor["start"]),(anchor["end"],hi)):
                if end-start<2:
                    continue
                visible=[t for t in range(start,end) if t in index]
                if (len(visible)<.67*(end-start) or len(visible)<2
                        or sum(index[t]["kit"]==slot//11 for t in visible)<2):
                    continue
                if any(other["uid"]==anchor["uid"] and other["slot"]!=slot and
                       start<other["end"] and end>other["start"] for other in anchors):
                    continue
                proposals.append(dict(slot=slot,uid=anchor["uid"],start=start,end=end,
                                     anchor=anchor["start"],ticks=visible,colour=track[0]["colour"]))
    result=[]
    for r in proposals:
        if any(o is not r and (o["uid"]==r["uid"] or o["slot"]==r["slot"]) and
               o["start"]<r["end"] and r["start"]<o["end"] for o in proposals):
            continue
        if any(o["slot"]==r["slot"] and o["start"]<r["end"] and o["end"]>r["start"]
               for o in anchors):
            continue
        result.append(r)
    return sorted(result,key=lambda r:r["start"])
