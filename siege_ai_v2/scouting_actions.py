"""Anonymous review candidates from persistent 6 Hz slots. Never publishes statistics."""
from collections import Counter
from itertools import groupby
from math import dist

SIDES = ("team", "other")
DIRECT = (1, 3, 4)


def xy(p):
    # Detector rows can be uint8. Widen before subtracting the pitch margin.
    return ((float(p[0])-14)*105/194, (float(p[1])-11)*68/106)


def boundary(f):
    return not f["live"] or any(f.get(k) for k in ("stop", "restart", "throw_fit", "net_fit","review_phase"))


def observation(f):
    if boundary(f):
        return "dead"
    if f.get("supplemental_pose"):
        return "unknown"
    b = f.get("ball")
    if not b or b[2] not in DIRECT:
        return "unknown"
    if (f.get("flight3d") or {}).get("z", 0) > .6:
        return "air"
    if any(len(f[k]) != 11 for k in SIDES):
        return "unknown"
    order = sorted((dist(xy(b), xy(p[1:])), s*11+i, p[3])
                   for s,k in enumerate(SIDES) for i,p in enumerate(f[k]))
    d, slot, source = order[0]
    if d > 1.65:
        return "free"
    if source not in DIRECT or slot in f.get("track_dispute",()):
        return "unknown"
    if order[1][0] < d+.7:
        return "contested"
    return slot


def position(f, slot):
    return xy(f[SIDES[slot//11]][slot%11][1:])


def decode(frames, excluded=()):
    """Half-open spells. No contact through cuts, reconstructed balls or unresolved challenges."""
    blocked = set(excluded)
    raw, segments = [], []
    segment = 0
    for i,f in enumerate(frames):
        state = "dead" if i in blocked else observation(f)
        if f.get("cut") or state == "dead":
            segment += 1
        raw.append(state)
        segments.append(segment)
    spells = []
    for (seg,slot), group in groupby(range(len(raw)), key=lambda t:(segments[t],raw[t])):
        ticks = list(group)
        if type(slot) != int or len(ticks)<3:
            continue
        a, b = ticks[0], ticks[-1]+1
        offsets = [tuple(x-y for x,y in zip(xy(frames[t]["ball"]),position(frames[t],slot))) for t in ticks]
        if any(dist(x,y)>1.8 for x,y in zip(offsets,offsets[1:])):
            continue
        travel = dist(position(frames[a],slot),position(frames[b-1],slot))
        spells.append(dict(start=a, end=b, slot=slot, segment=seg, carry_m=round(travel,1),
                           outcome="unresolved"))
    breaks = Counter()
    uncertain = []
    for left,right in zip(spells,spells[1:]):
        a,b = left["end"]-1,right["start"]
        same = left["slot"]//11==right["slot"]//11
        reason = None
        if left["segment"]!=right["segment"]:
            reason = "cut or stoppage"
        elif b-a>15:
            reason = "long gap"
        elif "unknown" in raw[a+1:b]:
            reason = "missing observation"
        elif any(type(v)==int for v in raw[a+1:b]):
            reason = "possible intervening touch"
        elif any(dist(xy(frames[t]["ball"]),xy(frames[t+1]["ball"]))>8 for t in range(a,b)):
            reason = "ball discontinuity"
        if reason and not same:
            breaks[reason]+=1
            if left["segment"]==right["segment"] and b-a<=15:
                uncertain.append(dict(start=left["start"],end=a+1,received=b,slot=left["slot"],
                                      target=right["slot"],review_end=right["end"],reason=reason))
        if reason or left["slot"]==right["slot"]:
            continue
        if same and ("contested" in raw[a+1:b] or dist(xy(frames[a]["ball"]),xy(frames[b]["ball"]))<3):
            continue
        left.update(outcome="transfer" if same else "turnover", target=right["slot"], received=b,
                    review_end=next((t for t in range(b,min(b+31,len(raw))) if segments[t]!=segments[b]),
                                    min(b+31,len(raw))))
    return dict(spells=spells,breaks=dict(breaks),uncertain=uncertain,
                sample_states=dict(Counter("near" if type(v)==int else v for v in raw)),
                outcomes=dict(Counter(s["outcome"] for s in spells)), publication=False)
