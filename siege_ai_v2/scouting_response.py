"""Descriptive responses to candidate changes. Never assign tactical responsibility."""
from math import dist
from .scouting_actions import boundary,position,DIRECT,SIDES
from .scouting_space import direction
from .lane_review import measure


def direct(f,slot):
    return f[SIDES[slot//11]][slot%11][3] in DIRECT


def line(f,side,sign):
    """Measure from own goal. The second deepest player is the outfield reference."""
    order=sorted(((position(f,k)[0] if sign>0 else 105-position(f,k)[0]),k)
                 for k in range(side*11,side*11+11))
    return order


def shape(frames,start,end,side):
    if start<0 or end>len(frames) or start>=end:
        return
    window=frames[start:end]
    if any(boundary(f) or (i and f.get("cut")) for i,f in enumerate(window)):
        return
    sign=direction(window[0],side)
    if not sign or any(direction(f,side)!=sign for f in window):
        return
    lines=[line(f,side,sign) for f in window]
    return sign,lines


def depth(frames,t,side):
    context=shape(frames,t-6,t+13,side)
    if not context:
        return
    _,lines=context
    deepest=lines[0][0][1]
    if any(order[0][1]!=deepest or order[1][0]-order[0][0]<5 for order in lines):
        return
    checks=[0,6,18]
    if any(not all(direct(frames[t+i-6],slot) for _,slot in lines[i][:2]) for i in checks):
        return
    if sum(direct(frames[t+i-6],deepest) for i in range(19))<15:
        return
    return dict(slot=deepest,depth=[round(lines[i][0][0],1) for i in checks],
                line=[round(lines[i][1][0],1) for i in checks])


def transition(frames,s,excluded):
    """Separate pre-loss spacing, first recovery and later cover. No extrapolation across cuts."""
    a,b=s["end"]-1,s["received"]
    side=s["slot"]//11
    if type(a)!=int or type(b)!=int or a<6 or b+12>=len(frames):
        return
    if any(t in excluded for t in range(a-6,b+13)):
        return
    context=shape(frames,a-6,b+13,side)
    if not context:
        return
    sign,_=context
    start=position(frames[a],s["slot"])
    end=position(frames[b],s["target"])
    behind=[]
    for t,point in [(a,start),(b,end)]:
        if not all(direct(frames[t],k) for k in range(side*11,side*11+11)):
            behind.append(None)
            continue
        behind.append(sum(sign*(position(frames[t],k)[0]-point[0])<-1
                          for k in range(side*11,side*11+11)))
    recovery=[]
    for k in range(side*11,side*11+11):
        ts=[a-6,a,b,b+6,b+12]
        if (not all(direct(frames[t],k) for t in ts)
                or sum(direct(frames[t],k) for t in range(b,b+13))<11):
            continue
        # A nearby same-side crossing could swap the player responsible for a path.
        if any(dist(position(frames[t],k),position(frames[t],j))<1.8
               for t in range(a-6,b+13) for j in range(side*11,side*11+11) if j!=k):
            continue
        x=[position(frames[t],k)[0] for t in ts]
        recovery.append(dict(slot=k,pre_loss=round(sign*(x[1]-x[0]),1),
                             first=round(sign*(x[2]-x[3]),1),second=round(sign*(x[3]-x[4]),1)))
    return dict(start=a-6,end=b+13,slot=s["slot"],target=s["target"],received=b,
                behind=behind,recovery=recovery,deepest=depth(frames,b,side))


def outlet(frames,row):
    """Time when the straight route has visible space while the carrier remains in control."""
    k,carrier=row["slot"],row["carrier"]
    side=carrier//11
    rival=(1-side)*11
    states=[]
    from .scouting_actions import observation
    for t in range(row["start"],row["end"]):
        f=frames[t]
        if observation(f)!=carrier:
            break
        if not direct(f,k) or any(not direct(f,j) for j in range(rival,rival+11)):
            states.append(None)
            continue
        route=measure(position(f,carrier),position(f,k),{j:position(f,j) for j in range(rival,rival+11)})
        states.append(route["kind"] if route else None)
    if len(states)<3 or any(v is None for v in states):
        return
    open_ticks=[i for i,v in enumerate(states) if v=="Visible space"]
    return dict(first=states[0],first_open=open_ticks[0] if open_ticks else None,
                open_ticks=len(open_ticks),observed=len(states))


def responses(frames,actions,excluded):
    blocked=set(excluded)
    result=[]
    for s in actions.get("contacts") or []:
        if s["reason"]!="both endpoints supported":
            continue
        data=transition(frames,s,blocked)
        if data and (data["recovery"] or data["deepest"] or any(n is not None for n in data["behind"])):
            result.append(data)
    for row in actions["movement"]:
        if row["observed"] and row["kind"]=="central support":
            row["outlet"]=outlet(frames,row)
    return result
