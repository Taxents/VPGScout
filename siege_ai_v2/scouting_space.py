"""Descriptive movement windows. Direction inferred only from separated deep players."""
from math import dist
from statistics import median
from .scouting_actions import position, SIDES, DIRECT, boundary


def direction(f, side):
    if any(len(f[k])!=11 or any(p[3]==7 for p in f[k]) for k in SIDES):
        return None
    own,opp = [[position(f,11*s+j)[0] for j in range(11)] for s in (side,1-side)]
    if min(own)<22 and max(opp)>83 and min(own)+5<min(opp) and max(opp)-5>max(own):
        return 1
    if max(own)>83 and min(opp)<22 and max(own)-5>max(opp) and min(opp)+5<min(own):
        return -1


def lane(a,b,opponents):
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=dx*dx+dy*dy
    if length<16:
        return None
    gap=100
    for x,y in opponents:
        t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/length))
        gap=min(gap,dist((x,y),(a[0]+t*dx,a[1]+t*dy)))
    return round(gap,2)


def windows(frames,spells):
    """Describe two seconds from the first observed control. No role or intent assumed."""
    rows=[]
    for s in spells:
        t=s["start"]
        carrier=s["slot"]
        side=carrier//11
        chunk=frames[t:t+13]
        if len(chunk)<13 or any(boundary(f) or f.get("cut") for f in chunk[1:]):
            continue
        sign=direction(chunk[0],side)
        if not sign or any(direction(f,side)!=sign for f in chunk[1:]):
            continue
        f=chunk[0]
        opponents=[position(f,(1-side)*11+j) for j in range(11)]
        origin=position(f,carrier)
        last_line=sorted(sign*x for x,y in opponents)[-2]
        for j in range(11):
            slot=side*11+j
            if slot==carrier:
                continue
            start=position(f,slot)
            gap=lane(origin,start,opponents)
            if gap is None:
                continue
            if (abs(start[1]-34)>=18 and sign*(start[0]-origin[0])>=0
                    and 1<last_line-sign*start[0]<16):
                kind="wide movement"
            elif abs(start[1]-34)<12 and dist(origin,start)<24:
                kind="central support"
            else:
                continue
            samples=[r[SIDES[side]][j][3] in DIRECT for r in chunk]
            eligible=(samples[0] and samples[-1] and sum(samples)>=10
                      and all(p[3] in DIRECT for p in f[SIDES[1-side]]))
            delta=sign*(position(chunk[-1],slot)[0]-start[0])
            rows.append(dict(start=t,end=t+13,slot=slot,carrier=carrier,kind=kind,
                lane_m=gap if eligible else None,forward_m=round(delta,1) if eligible else None,
                observed=eligible))
    return rows
