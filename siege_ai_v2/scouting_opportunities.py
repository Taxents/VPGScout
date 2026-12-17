"""Anonymous defensive and restart review prompts. No position or intent inferred."""
from math import dist
from collections import Counter
from .scouting_actions import position,xy,SIDES,DIRECT,boundary
from .scouting_response import line,direct
from .scouting_space import direction


def rows(data,excluded):
    frames=data["frames"]
    for s in data["actions"]["spells"]:
        t=s["start"]
        carrier=s["slot"]
        side=1-carrier//11
        f=frames[t]
        sign=direction(f,side)
        if not sign or t<12:
            excluded["defence · unknown direction or short build-up"]+=1
            continue
        origin=position(f,carrier)
        depth=origin[0] if sign>0 else 105-origin[0]
        if depth>45:
            continue
        prior=frames[t-12:t+1]
        if any(boundary(r) or r.get("cut") or direction(r,side)!=sign for r in prior):
            excluded["defence · broken build-up"]+=1
            continue
        order=line(f,side,sign)
        deepest=order[0][1]
        if depth<=30:
            if all(line(r,side,sign)[0][1]==deepest and
                   line(r,side,sign)[1][0]-line(r,side,sign)[0][0]>=4 and
                   line(r,side,sign)[0][0]<17 and abs(position(r,deepest)[1]-34)<15
                   for r in prior):
                yield candidate(t,deepest,carrier,"goal protection")
            else:
                excluded["goal protection · unstable deepest player"]+=1
        defenders=sorted((dist(position(f,k),origin),k) for _,k in order[1:])
        distance,first=defenders[0]
        if distance>9 or not direct(f,first) or defenders[1][0]-distance<1:
            excluded["cover · unclear first defender"]+=1
            continue
        cover=[(dist(position(f,k),position(f,first)),k) for x,k in order[1:]
               if k!=first and x<depth and abs(position(f,k)[1]-34)<=20]
        if not cover or min(cover)[0]>18:
            excluded["cover · no nearby goal-side support"]+=1
            continue
        yield candidate(t,min(cover)[1],carrier,"defensive cover")
    for event in data.get("throws",[]):
        t=event["i"]
        if not 12<=t<len(frames)-12:
            excluded["throw · incomplete window"]+=1
            continue
        f=frames[t]
        if not f.get("ball") or f["ball"][2] not in DIRECT or not direction(f,0):
            excluded["throw · missing release evidence"]+=1
            continue
        ball=xy(f["ball"])
        near=sorted((dist(position(f,k),ball),k) for k in range(22))
        if min(ball[1],68-ball[1])>3 or near[0][0]>3 or near[1][0]-near[0][0]<1:
            excluded["throw · ambiguous thrower"]+=1
            continue
        carrier=near[0][1]
        options=[k for gap,k in near[1:] if k//11==carrier//11 and 4<=gap<=18]
        if not options:
            excluded["throw · no short outlet"]+=1
            continue
        yield candidate(t,options[0],carrier,"throw-in support")


def candidate(t,slot,carrier,kind):
    return dict(start=t,end=t+13,slot=slot,carrier=carrier,kind=kind,observed=True)


def supported(chunk,row):
    for k in (row["slot"],row["carrier"]):
        flags=[f[SIDES[k//11]][k%11][3] in DIRECT for f in chunk]
        if not all(flags[i] for i in (0,12,24)) or sum(flags)<19:
            return False
    return True


def context(data):
    """Keep ordered positions distinct from nominal lineup roles."""
    excluded=Counter()
    result=[]
    frames=data["frames"]
    for r in [*data["actions"]["movement"],*rows(data,excluded)]:
        t=r["start"]
        k=r["slot"]
        side=k//11
        sign=direction(frames[t],side)
        chunk=frames[max(t-12,0):t+13]
        if (len(chunk)!=25 or not sign or not r["observed"] or
                any(boundary(f) or f.get("cut") or direction(f,side)!=sign for f in chunk)
                or not supported(chunk,r)
                or any(i in data["aftermath"] for i in range(t-12,t+13))):
            excluded[r["kind"]+" · incomplete window"]+=1
            continue
        if any(dist(position(f,k),position(f,j))<1.8 for f in chunk
               for j in range(side*11,side*11+11) if k!=j):
            excluded[r["kind"]+" · crossing"]+=1
            continue
        samples=[]
        for i in (0,12,24):
            f=chunk[i]
            loc=position(f,k)
            depth=loc[0] if sign>0 else 105-loc[0]
            order=line(f,side,sign)
            rank=next(j for j,(_,slot) in enumerate(order,1) if slot==k)
            own=all(direct(f,slot) for _,slot in order)
            rivals=range((1-side)*11,(1-side)*11+11)
            opp=all(direct(f,slot) for slot in rivals)
            reference=105-line(f,1-side,-sign)[1][0]
            samples.append(dict(depth=round(depth,1),rank=rank if own else None,
                                line=round(order[1][0],1) if own else None,
                                relative=round(depth-reference,1) if opp else None,
                                separation=round(min(dist(loc,position(f,j)) for j in rivals),1) if opp else None))
        result.append(dict(slot=k,carrier=r["carrier"],start=t,kind=r["kind"],samples=samples))
    return dict(cases=sorted(result,key=lambda r:r["start"]),excluded=dict(excluded))
