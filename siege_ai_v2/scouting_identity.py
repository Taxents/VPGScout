"""Offline identity assignment within stable fragments. No publication authority."""
from itertools import groupby
from math import dist
import numpy as np
from scipy.optimize import linear_sum_assignment
from .scouting_actions import SIDES, DIRECT, position, boundary


def fragments(frames):
    """Split both sides at resets. Break a slot at crossings or weak observations."""
    previous = {}
    starts = {}
    for t,f in enumerate(frames):
        current = {}
        if not boundary(f) and all(len(f[k])==11 for k in SIDES):
            for side,k in enumerate(SIDES):
                for i,p in enumerate(f[k]):
                    if p[3] not in DIRECT:
                        continue
                    slot = side*11+i
                    if slot in f.get("track_dispute",()):
                        continue
                    loc = position(f,slot)
                    if any(j!=i and dist(loc,position(f,side*11+j)) < 1.8 for j in range(11)):
                        continue
                    current[slot] = loc
        for slot,loc in previous.items():
            if (f.get("cut") or slot not in current or dist(loc,current[slot])>3):
                yield (starts.pop(slot),t,slot)
        for slot in current:
            starts.setdefault(slot,t)
        previous = current
    for slot,start in starts.items():
        yield (start,len(frames),slot)


def solve(frames, roster, anchors, *, intervals=None):
    """Assign overlapping intervals jointly, with a private unknown option per track.

    An anchor references an independently identified observation. Repeated reads of
    one source frame count once. Uncalibrated automatic matches remain candidates.
    """
    if set(roster)!=set(range(2)) or set(roster[0]) & set(roster[1]):
        raise ValueError("ambiguous lineup")
    seen = set()
    observations = [[] for _ in range(22)]
    for a in anchors:
        uid,slot,t = a["uid"],a["slot"],a["tick"]
        if (type(uid)!=int or uid<=0 or type(slot)!=int or not 0<=slot<22
                or type(t)!=int or not 0<=t<len(frames) or uid not in roster[slot//11]
                or not a["source"] or a["family"] not in ("controller","hud","review")):
            raise ValueError("invalid anchor")
        key = (t,slot,uid,a["source"])
        if key not in seen:
            observations[slot].append(a)
            seen.add(key)
    result = []
    spans = sorted(fragments(frames) if intervals is None else intervals)
    for side in range(2):
        ids = sorted(roster[side])
        active = []
        for start, end, slot in spans:
            if slot//11!=side:
                continue
            cues = [a for a in observations[slot] if start<=a["tick"]<end]
            if cues:
                active.append((start,end,slot,cues))
        bounds = sorted({t for a,b,*_ in active for t in (a,b)})
        for left,right in zip(bounds,bounds[1:]):
            rows = [r for r in active if r[0]<=left and r[1]>=right]
            if not rows:
                continue
            scores = np.zeros((len(rows),len(ids)+len(rows)))
            for i,(_,_,slot,cues) in enumerate(rows):
                for j,uid in enumerate(ids):
                    scores[i,j] = len({c["tick"] for c in cues if c["uid"]==uid})
            def assign(matrix):
                ii,jj = linear_sum_assignment(matrix,maximize=True)
                return jj,float(matrix[ii,jj].sum())
            best,total = assign(scores)
            for i,(_,_,slot,cues) in enumerate(rows):
                j = best[i]
                if j>=len(ids) or not scores[i,j]:
                    continue
                other = scores.copy()
                other[i,j] = -1
                margin = total-assign(other)[1]
                families = {c["family"] for c in cues}
                conflict = len({c["uid"] for c in cues})!=1
                stable = margin>=2 and not conflict and len(families)>=2
                result.append(dict(slot=slot,start=left,end=right,uid=ids[j] if stable else None,
                    margin=margin,verdict="candidate" if stable else "unknown",
                    sources=sorted({c["source"] for c in cues})))
    return sorted(result,key=lambda r:(r["start"],r["slot"]))
