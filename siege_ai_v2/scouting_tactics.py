"""Descriptive, time-linked tactical sequences for competitive 11v11 fixtures.

Control is an observed candidate. Player identity is a separate candidate.
Sequences do not publish player credit. Reports keep the eligible examples,
counterexamples, and missing evidence for each comparison.
"""
from collections import Counter,defaultdict
from itertools import groupby
from math import dist
from statistics import median
import numpy as np
from .scouting_observation import Evidence,describe
from .scouting_pitch import Pitch,count_bounds

MODEL="clubs-sequences-3"


def rounded(value):
    return round(float(value),1)


def sector(x,y):
    band="build" if x<35 else "middle" if x<70 else "final"
    zone="left" if y<14 else "inside left" if y<27 else "centre" if y<41 else "inside right" if y<54 else "right"
    return [band,zone]


def numbers(pitch,t,k):
    """Team protection at one instant, independent of how the action ends."""
    side=k//11
    p=pitch.oriented(t,side)
    if p is None or not pitch.direct[t].all():return
    teammates=range(side*11,side*11+11)
    rivals=range((1-side)*11,(1-side)*11+11)
    x,y=p[k]
    behind=[i for i in teammates if p[i,0]<x-1.5]
    forward=[i for i in rivals if p[i,0]<x-1.5]
    outlet=[i for i in forward if abs(34-p[i,1])<=15 and
            min(dist(p[j],p[i]) for j in teammates)>5]
    return dict(behind=len(behind),runners=len(forward),central=outlet,
                cover=[int(j) for j in sorted(behind,key=lambda i:dist(p[i],p[k]))[:2]])


def options(pitch,t,k):
    choices=pitch.options(t,k)
    if choices is None:return
    stats=Counter(c["state"] for c in choices)
    lead=[c["slot"] for c in choices if c.get("lead")=="clear"]
    return dict(clear=stats["clear"],screened=stats["screened"],sensitive=stats["sensitive"],
                forward=sum(c["state"]=="clear" and c["progress"]>=4 for c in choices),
                runners=lead,options=choices)


def pass_kind(pitch,edge):
    """Describe displacement separately from intent, quality and decision value."""
    a,b,k,j=edge["release"],edge["received"],edge["source"],edge["target"]
    side=k//11
    sign=pitch.sign_for(a,side)
    if not sign or pitch.sign_for(b,side)!=sign:return
    p,q=pitch.oriented(a,side),pitch.oriented(b,side)
    x,y=p[k]
    xx,yy=q[j]
    dx,dy=xx-x,yy-y
    switched=(min(y,yy)<18 and max(y,yy)>50)
    route=("switch" if switched else "box entry" if x<88.5<=xx and abs(yy-34)<20
            else "final third" if x<70<=xx else "forward" if dx>=6 else "back" if dx<=-4 else "across")
    riv=range((1-side)*11,(1-side)*11+11)
    broken=None
    # Count defenders observed ahead before the transfer and behind
    # afterwards. This is positional displacement, not a defensive line.
    if all(pitch.connected(a,b,i) for i in riv):
        broken=sum(bool(p[i,0]>x+1 and q[i,0]<xx-1) for i in riv)
    target=rounded(dist(p[j],q[j])) if pitch.connected(a,b,j) else None
    return dict(kind=route,from_zone=sector(x,y),to_zone=sector(xx,yy),forward=rounded(dx),
                across=rounded(dy),opponents_passed=broken,receiver_move=target)


def first_response(pitch,a,b,k,j,people):
    """Freeze the last arrangement before loss, then measure the next two seconds."""
    side=k//11
    sign=pitch.sign_for(a,side)
    if not sign or not pitch.continuous(a,b):return
    record=dict(prior=numbers(pitch,a,k),shape=pitch.shape(a,side),after=None,
                challenge=dist(pitch.xy[a,k],pitch.xy[b,j])<3,paths=[],handover=None)
    if (not pitch.continuous(b,b+12) or pitch.sign_for(b,side)!=sign
            or pitch.sign_for(b+12,side)!=sign):return record
    record["after"]=pitch.shape(b+12,side)
    p,q=pitch.oriented(b,side),pitch.oriented(b+12,side)
    # Follow the original ball winner, even if they release the ball.
    # Nearest-player changes describe proximity, never marking duties.
    for i in range(side*11,side*11+11):
        if not pitch.connected(b,b+12,i):continue
        row=dict(slot=i,pre=rounded(sign*(pitch.xy[a,i,0]-pitch.xy[a-6,i,0]))
                 if pitch.connected(a-6,a,i) else None,
            first=rounded(sign*(pitch.xy[b,i,0]-pitch.xy[b+6,i,0])),
            second=rounded(sign*(pitch.xy[b+6,i,0]-pitch.xy[b+12,i,0])),
            central=rounded(abs(p[i,1]-34)-abs(q[i,1]-34)),
            person=people.within(i,b,b+13))
        record["paths"].append(row)
    if pitch.connected(b,b+12,j):
        own=list(range(side*11,side*11+11))
        if pitch.direct[b,own].all() and pitch.direct[b+12,own].all():
            first=sorted((dist(p[i],p[j]),i) for i in own)
            last=sorted((dist(q[i],q[j]),i) for i in own)
            if (all(pitch.connected(b,b+12,i) for i in (first[0][1],last[0][1]))
                    and first[0][1]!=last[0][1] and max(first[0][0],last[0][0])<7
                    and min(first[1][0]-first[0][0],last[1][0]-last[0][0])>=1.):
                record["handover"]=[first[0][1],last[0][1]]
    return record


def enrich(pitch,control,people,clock):
    """Freeze the opportunity before attaching a later outcome."""
    spells=control["spells"]
    edges={e["start"]:e for e in control["edges"]}
    for index,s in enumerate(spells):
        a,b,k=s["first"],s["last"],s["slot"]
        side=k//11
        s["index"]=index
        e=edges.get(s["start"])
        s["outcome"]=e["result"] if e else "end"
        s["eligible"]=s["grade"]!="possible"
        if not s["eligible"]:continue
        p=pitch.oriented(a,side)
        s["zone"]=sector(*p[k]) if p is not None else None
        s["pressure"]=pitch.pressure(a,k)
        s["release_pressure"]=pitch.pressure(b,k)
        s["carry"]=(rounded(pitch.sign_for(a,side)*(pitch.xy[b,k,0]-pitch.xy[a,k,0]))
                    if pitch.sign_for(a,side) and pitch.connected(a,b,k) and s["measured_first"]
                    and s["measured_last"] else None)
        s["routes"]=options(pitch,b,k)
        if not e:continue
        if e["source"]!=k or index+1>=len(spells) or spells[index+1]["first"]!=e["received"]:
            raise ValueError("unbound exchange")
        e.update(i=index,clock=clock.at(b))
        if e["result"]=="transfer":
            e["path"]=pass_kind(pitch,e)
            if s["routes"] and pitch.connected(b,e["received"],e["target"]):
                chosen=next((x for x in s["routes"]["options"] if x["slot"]==e["target"]),None)
                if chosen:e["route_at_release"]=chosen
        if e["result"]=="change":
            e["response"]=first_response(pitch,b,e["received"],k,e["target"],people)


def combinations(pitch,control):
    """Link successive resolved spells. A gap never becomes an extra pass."""
    spells=control["spells"]
    active=[]
    changes={e["start"]:e for e in control["edges"]}
    for s in spells:
        if s["eligible"]:active.append(s)
        if s["outcome"] in ("transfer","retained"):continue
        if len(active)>1:
            links=[changes[step["start"]] for step in active[:-1]]
            passes=[e for e in links if e["result"]=="transfer"]
            if passes:
                a,b=active[0]["first"],active[-1]["last"]
                side=active[0]["slot"]//11
                sign=pitch.sign_for(a,side)
                seq=[passes[0]["source"]]+[e["target"] for e in passes]
                switch=any((e.get("path") or {}).get("kind")=="switch" for e in passes)
                gain=rounded(sign*(pitch.ball[b,0]-pitch.ball[a,0])) if sign and pitch.sign_for(b,side)==sign else None
                one_two=any(seq[i-2]==seq[i] and passes[i-1]["received"]-passes[i-2]["release"]<=16
                            for i in range(2,len(seq)))
                yield dict(start=a,end=b+1,first=active[0]["index"],last=active[-1]["index"],
                           side=side,slots=seq,passes=len(passes),gain=gain,switch=switch,
                           one_two=one_two,ending=active[-1]["outcome"],clock=active[0]["clock"])
        active=[]


def pressure_notes(control):
    """A challenge at receipt differs from an opponent arriving during a carry."""
    spells=control["spells"]
    for s in spells:
        if not s["eligible"]:continue
        early,late=s.get("pressure"),s.get("release_pressure")
        if early and early["state"]=="tight":s["pressure_phase"]="at receipt"
        elif late and late["state"]=="tight":
            s["pressure_phase"]=("arrived later" if early and early["metres"]-late["metres"]>=1.5
                                 else "at release")
        elif early and late:s["pressure_phase"]="outside 3 m"
        else:s["pressure_phase"]="unknown"
        s["exit"]=None
        if (s["pressure_phase"] in ("at receipt","arrived later","at release") and s["outcome"]=="transfer"):
            nxt=spells[s["index"]+1]
            if nxt.get("pressure"):
                s["exit"]="space" if nxt["pressure"]["state"]=="space" else "pressure nearby"


def offball(pitch,control,people,clock):
    """Deduplicate opportunities, including a player who stays short.

    The trigger uses positions and the pressure at the decision frame.
    A later observed response cannot make that trigger eligible.
    """
    prompts=[]
    skipped=Counter()
    recent={}
    for s in control["spells"]:
        if not s["eligible"] or not s["measured_first"]:continue
        t,k=s["first"],s["slot"]
        side=k//11
        p=pitch.oriented(t,side)
        if p is None:
            skipped["no direction"]+=1
            continue
        if not pitch.direct[t].all():
            skipped["incomplete initial picture"]+=1
            continue
        pressure=s.get("pressure")
        line=float(sorted(p[(1-side)*11:(2-side)*11,0])[-2])
        rivals=list(range((1-side)*11,(2-side)*11))
        for j in range(side*11,side*11+11):
            if k==j:continue
            x,y=p[j]
            gap=dist(p[k],p[j])
            room=min(dist(p[j],p[i]) for i in rivals)
            # Require visible space beyond the line and before the far byline.
            if (abs(y-34)>16 and x>p[k,0]+2 and x>=42 and x<89 and line<96
                and 2<line-x<15 and 7<=gap<=38 and room>=2):
                kind="wide run"
            elif (pressure and pressure["metres"]<4 and abs(y-34)<18
                    and 6<=gap<=21 and room>=2.5):
                kind="central outlet"
            else:continue
            if recent.get((kind,j),-100)>t-12:continue
            recent[kind,j]=t
            a,b=t,t+9
            event=dict(kind=kind,slot=j,side=side,start=t,end=t+1,source=k,spell=s["index"],
                       clock=s["clock"],before=rounded(line-x),separation=rounded(room),
                       outcome="unobserved",person=None)
            prompts.append(event)
            if not pitch.connected(a,b,j) or pitch.sign_for(b,side)!=pitch.sign_for(a,side):
                skipped["interrupted response"]+=1
                continue
            q=pitch.oriented(b,side)
            dx=rounded(q[j,0]-p[j,0])
            event.update(end=b+1,progress=dx,person=people.within(j,t,b+1))
            if kind=="wide run":
                if not pitch.direct[b,rivals].all():
                    skipped["last line missing"]+=1
                    continue
                last=float(sorted(q[rivals,0])[-2])
                event.update(after=rounded(last-q[j,0]),line_change=rounded(last-line))
                event["outcome"]=("beyond" if dx>=4 and q[j,0]>=last+1
                                else "advanced" if dx>=4 else "held or dropped")
            else:
                if not pitch.connected(t,b,k):
                    skipped["carrier crossing"]+=1
                    continue
                event["offer"]=rounded(gap-dist(q[j],q[k]))
                event["outcome"]=("shortened" if event["offer"]>=3 else "held distance"
                                  if event["offer"]>-3 else "moved away")
                event["own_approach"]=rounded(gap-dist(p[k],q[j]))
            if not s["routes"]:continue
            choice=next((x for x in s["routes"]["options"] if x["slot"]==j),None)
            if choice and s["last"]<=b:event["lane"]=choice["state"]
    return dict(observations=prompts,excluded=dict(skipped))


def defensive_windows(pitch,control,people):
    """Near-ball engagement, separate cover, and a deepest-player reference.

    The visible deepest player is not necessarily the registered keeper.
    A nearest-player change describes geometry, not an instruction to switch.
    """
    result=[]
    previous={}
    for s in control["spells"]:
        if not s["eligible"] or not s["measured_first"]:continue
        a,j=s["first"],s["slot"]
        side=1-j//11
        p=pitch.oriented(a,side)
        if p is None or p[j,0]>62:continue
        own=list(range(side*11,side*11+11))
        if not pitch.direct[a,own].all():continue
        nearest=sorted((dist(p[i],p[j]),i) for i in own)
        d,k=nearest[0]
        if d>8 or nearest[1][0]<d+1:continue
        depth=sorted((p[i,0],i) for i in own)
        gk=depth[0][1] if depth[1][0]-depth[0][0]>5 else None
        cover=sorted((dist(p[k],p[i]),i) for i in own
                  if i not in (k,gk) and p[i,0]<min(p[j,0],p[k,0])-1.
                  and abs(p[i,1]-34)<18)
        if not cover or cover[0][0]>18.:continue
        gap,m=cover[0]
        if len(cover)>1 and cover[1][0]-gap<1.:continue
        if previous.get((side,k,m),-100)>a-12:continue
        previous[side,k,m]=a
        row=dict(start=a,end=a+1,source=j,side=side,primary=k,cover=m,gap=rounded(gap),
                 distance=rounded(d),spell=s["index"],clock=s["clock"],response=None)
        result.append(row)
        b=a+9
        if (not all(pitch.connected(a,b,i) for i in (j,k,m))
                or pitch.sign_for(a,side)!=pitch.sign_for(b,side)):continue
        q=pitch.oriented(b,side)
        new=dist(q[k],q[j])
        other=dist(q[m],q[j])
        response=dict(first_gap=rounded(new),cover_gap=rounded(other),
                remained_behind=bool(q[m,0]<q[j,0]-1),
                primary_person=people.within(k,a,b+1),cover_person=people.within(m,a,b+1),
                switch=bool(new>other+1. and other<6.),keeper=None)
        if gk is not None and pitch.connected(a,b,gk):
            after=pitch.shape(b,side)
            if after and after["deepest"]==gk:
                response["keeper"]=dict(slot=gk,initial=rounded(p[gk,0]),after=after["depth"],
                            from_line=rounded(depth[1][0]-p[gk,0]),to_line=rounded(after["line"]-after["depth"]))
        row.update(end=b+1,response=response)
    return result


def aerials(pitch,control,clock):
    """Identify a modelled flight, the next control and a subsequent exchange."""
    frames=pitch.frames
    spells=control["spells"]
    ordered=np.array([s["first"] for s in spells])
    windows=[]
    for t,f in enumerate(frames):
        z=float((f.get("flight3d") or {}).get("z") or 0)
        if z<=.6 or pitch.segment[t]<0:continue
        if not windows or t-windows[-1][-1]>2 or not pitch.continuous(windows[-1][-1],t):
            windows.append([])
        windows[-1].append(t)
    for ticks in windows:
        if len(ticks)<3:continue
        a,b=ticks[0],ticks[-1]
        height=max(frames[t]["flight3d"]["z"] for t in ticks)
        if height<1.3:continue
        r=dict(start=a,end=b+1,clock=clock.at(a),apex=rounded(height),
               travel=rounded(dist(pitch.ball[a],pitch.ball[b])),first=None,next=None)
        i=int(np.searchsorted(ordered,b))
        if i<len(spells):
            s=spells[i]
            if (s["first"]-b<=12 and s["eligible"] and s["measured_first"] and
                    pitch.continuous(b,s["first"])):
                r["first"]=i
                if i+1<len(spells) and spells[i+1]["first"]-s["first"]<=15 and s["outcome"] in ("transfer","change"):
                    r["next"]=i+1
        yield r


def set_plays(frames,clock):
    rows=[]
    for phase,g in groupby(range(len(frames)),key=lambda t:frames[t].get("review_phase")):
        if not phase:continue
        ticks=list(g)
        a,b=ticks[0],ticks[-1]+1
        if rows and rows[-1]["kind"]==phase and a-rows[-1]["end"]<=3:
            rows[-1]["end"]=b
        else:rows.append(dict(kind=phase,start=a,end=b,clock=clock.at(a)))
    return rows


def summary(side,control,chains,off_ball,cover):
    spells=[s for s in control["spells"] if s["slot"]//11==side]
    valid=[s for s in spells if s["eligible"]]
    options=[s for s in valid if s.get("routes") is not None]
    transfers=[e for e in control["edges"] if e["source"]//11==side and e["result"]=="transfer"]
    pressure=[s for s in valid if s["pressure_phase"] in ("at receipt","arrived later","at release")]
    passages=[s for s in chains if s["side"]==side]
    observed=[e for e in off_ball["observations"] if e["side"]==side]
    defence=[e for e in cover if e["side"]==side]
    return dict(side=side,loss=count_bounds(spells),spells=len(spells),supported=len(valid),
            pressure=dict(Counter(s["pressure_phase"] for s in valid)),
            exits=dict(Counter(s["exit"] or s["outcome"] for s in pressure)),
            routes=dict(eligible=len(options),clear=sum(int(s["routes"]["clear"]>0) for s in options),
                     clear_forward=sum(int(s["routes"]["forward"]>0) for s in options)),
            routes_used=dict(Counter((e.get("path") or {}).get("kind","unlocated") for e in transfers)),
            transfer_count=len(transfers),carries=sum((s.get("carry") or 0)>=5 for s in valid),
            defence=dict(eligible=len(defence),observed=sum(bool(row["response"]) for row in defence),
                         switches=sum(bool(row["response"] and row["response"]["switch"]) for row in defence)),
            chains=sum(p["passes"]>=2 for p in passages),longest=max((p["passes"] for p in passages),default=0),
            one_twos=sum(p["one_two"] for p in passages),
            movement={kind:dict(Counter(r["outcome"] for r in observed if r["kind"]==kind))
                      for kind in ("wide run","central outlet")})


def analyse(frames,control,identity,clubs,fragments,clock,*,finishes=(),players=()):
    people=Evidence(frames,identity,clubs)
    describe(frames,control,clock,people)
    pitch=Pitch(frames,control,fragments)
    enrich(pitch,control,people,clock)
    pressure_notes(control)
    chains=list(combinations(pitch,control))
    movement=offball(pitch,control,people,clock)
    cover=defensive_windows(pitch,control,people)
    result=dict(model=MODEL,orientation=identity.get("orientation"),combinations=chains,finishes=list(finishes),
                movement=movement,cover=cover,aerials=list(aerials(pitch,control,clock)),
                phases=set_plays(frames,clock),
                teams=[summary(side,control,chains,movement,cover) for side in (0,1)],
                publication=False)
    from .scouting_structure import describe as structure
    for team in result["teams"]:
        team["structure"]=structure(pitch,control,team["side"])
    from .scouting_moments import index
    result.update(index(pitch,control,result,people,clock))
    from .scouting_scout import profiles
    result["profiles"]=profiles(pitch,control,result["moments"])
    from .scouting_details import attach
    attach(pitch,control,people,result,clock)
    if players:
        from .scouting_focus import collect
        result["focus"]=collect(pitch,control,people,result,clock,players,identity.get("withdrawn",()))
    return result
