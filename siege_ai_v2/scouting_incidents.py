"""Pair the confirmed score with the play before it, in source time.

A change of side, a player who covers, the last measured control and the
finish can all have different subjects. None identifies the scorer. One
incident can be found from either team's view and carries no personal grade.
"""
import math
import numpy as np
from .scouting_actions import DIRECT,xy
from .scouting_sequences import step,team_play,fragment


def bind(data,cues):
    """Use only the scoreboard transitions already verified against this fixture."""
    finishes=data.get("phases",{}).get("finishes",[])
    if not finishes:return []
    lookup={}
    score=[0,0]
    for cue in cues:
        new=list(map(int,cue["display"].split("-")))
        if len(new)!=2:raise ValueError("invalid score")
        change=[a-b for a,b in zip(new,score)]
        if change not in ([1,0],[0,1]):raise ValueError("not a single goal")
        lookup[cue["display"]]=(cue["i"],change.index(1))
        score=new
    checked=[]
    for r in finishes:
        if r["display"] not in lookup:raise ValueError("score not present on this broadcast")
        read,club=lookup[r["display"]]
        t=r["at"]
        if (read!=r["read"] or not 0<=t<=read<len(data["frames"]) or not data["frames"][t]["live"]
                or checked and checked[-1]["read"]>=t):
            raise ValueError("misplaced scoring window")
        if "fade" in r:
            if data["frames"][t].get("finish_check")!=r:raise ValueError("unbound scoring window")
        elif r.get("basis")!="tracked" or not any(
                g["crossing"]==t and g["display"]==r["display"] and g["read"]==read
                for g in data["phases"]["goals"]):
            raise ValueError("unconfirmed scoring window")
        checked.append(dict(r,club=club))
    return checked


def before_window(frames,t,max_ticks=72):
    a=t
    while a>max(0,t-max_ticks):
        f=frames[a-1]
        if (not f["live"] or frames[a].get("cut") or f.get("stop")
                or f.get("review_phase") in ("post_goal","foul_closeup","kickoff")):break
        a-=1
    return a


def ingress(pitch,first,t,sign):
    """First measured entry into the box in the final attacking passage."""
    if not sign:return
    frames=pitch.frames
    prev=None
    last=None
    for i in range(first,t+1):
        f=frames[i]
        if (f.get("review_phase") or f["ball"][2] not in DIRECT or
                f.get("flight3d",{}).get("z",0)>.7):continue
        x,y=xy(f["ball"])
        if sign<0:x,y=105-x,68-y
        inside=x>=88.5 and abs(y-34)<20.16
        if prev and i-prev[0]<=4 and not prev[1] and inside:
            if x>87 and prev[2]<86.5:where="through the centre" if abs(y-34)<9 else "from the channel"
            elif abs(prev[3]-34)>20:where="from the flank"
            else:where="near the edge of the box"
            last=(i,where)
        prev=(i,inside,x,y)
    return last


def exposed(pitch,t,defending):
    """Count what is visible. Distinguish cover from the last player."""
    p=pitch.oriented(t,defending)
    if p is None or pitch.frames[t]["ball"][2] not in DIRECT:return
    ball=pitch.ball[t] if pitch.sign_for(t,defending)>0 else np.array([105.,68.])-pitch.ball[t]
    own=list(range(defending*11,defending*11+11))
    if pitch.direct[t,own].sum()<9:return
    unseen=11-int(pitch.direct[t,own].sum())
    measured=[i for i in own if pitch.direct[t,i]]
    behind=[i for i in measured if p[i,0]<ball[0]-1.25]
    cen=[i for i in behind if abs(p[i,1]-34)<12]
    nearest=sorted((math.dist(p[i],ball),i) for i in measured)
    return dict(observed=len(measured),behind=len(behind),central=len(cen),missing=unseen,
                nearest=round(nearest[0][0],1))


def visible_space(values):
    if not values:return "The defensive line was only partly visible."
    n=values["behind"]
    who="One defender was" if n==1 else f"{n} defenders were"
    if values["missing"]:who=f"At least {n} of the {values['observed']} measured defenders were"
    return f"{who} goal-side of the ball, including {values['central']} in the central 24 m. Counts include the deepest player."


def finish_event(pitch,control,moments,r,orientation):
    frames=pitch.frames
    t=r["at"]
    score=r["display"]
    attack=r["club"]^orientation if orientation in (0,1) else None
    a=before_window(frames,t)
    if r["basis"]=="penalty":
        a=max(a,t-22)
    sign=r.get("side")
    if attack is not None:
        signs={pitch.sign_for(i,attack) for i in range(a,t+1) if pitch.sign_for(i,attack)}
        if not sign and len(signs)==1:sign=next(iter(signs))
        # Never connect a contradictory pitch side to the scoreboard.
        if signs and sign and signs!={sign}:attack=None
    observed=[s for s in control["spells"] if s["eligible"] and a<=s["first"]<=s["last"]<=t]
    defending=[s for s in observed if attack is not None and s["slot"]//11!=attack]
    # A previous entry can have ended with an exit, another possession
    # or a successful recovery. Start the new attack at the last defence.
    recent=defending[-1]["last"] if defending else a
    box=ingress(pitch,recent,t,sign)
    anchor=box[0] if box else max(t-4,recent)
    text={"projection":"The ball path towards goal and the later score change agree.",
          "tracked":"The tracked approach and score change locate the finish.",
          "penalty":"Penalty setup, run-up and score change agree. The position in the net is uncertain.",
          "area":"The radar faded near goal. The exact crossing is unclear."}[r["basis"]]
    e=team_play("Goals","finish",f"Goal · {score}",text,attack,a,t+1,12)
    e.update(focus=[],at=t,scoring=r["club"],evidence=r["basis"],read=r["read"])
    steps=[]
    if r["basis"]=="penalty":
        steps.append(step(a,"Setup","The view faces the goal. The spot is a restart estimate."))
    else:
        earlier=[m for m in moments if a<=m["start"] and m["end"]<=t+1 and
                 m["kind"] in ("delivery_duel","retreat","change","regain","switch","entry","combination","escape")
                 and (attack is None or m["side"] is not None)]
        priority={"retreat":5,"delivery_duel":5,"change":4,"switch":3,"escape":3,"entry":3,"combination":2,"regain":1}
        # A previous change may have been reversed. Search for the latest
        # relevant event on each side, without claiming an unbroken chain.
        earlier=[m for m in earlier if attack is None or
            (m["side"]!=attack)==(m["kind"] in ("delivery_duel","retreat","change"))]
        chosen=sorted(earlier,key=lambda m:(priority[m["kind"]]+m["end"]/12.,m["end"]),reverse=True)
        chosen=next((m for m in chosen if m["start"]<t-1 and m["end"]>recent),None)
        if chosen:
            a=max(a,chosen["start"]-3)
            e["start"]=a
            e["earlier"]=(chosen["kind"],chosen["start"],chosen["slot"])
            e["focus"].extend(chosen["focus"])
            label="Earlier duel" if chosen["kind"]=="delivery_duel" else "Earlier play"
            steps.append(step(chosen["start"],label,chosen["detail"]))
            name=("Defending side lost control" if chosen["kind"]=="change" else chosen["title"])
            e["detail"]=f"{(t-chosen['start'])/6:.1f} s earlier · "+name+". "+text
        else:
            e["start"]=max(a,t-42 if box is None else min(box[0],t-42))
            if e["start"]<anchor-2:
                steps.append(step(e["start"],"Build-up","Follow the ball and check which passing lanes are open."))
        if attack is not None:
            e["protection"]=exposed(pitch,anchor,1-attack)
        if box and e["start"]<=box[0]<t:
            e["entry"]=box[1]
            steps.append(step(anchor,"Box entry","Ball entered "+box[1]+". "+visible_space(e.get("protection"))))
        spells=[s for s in observed if e["start"]<=s["first"]
                and t-s["last"]<=21 and s["last"]>anchor-12]
        if spells:
            s=spells[-1]
            k=s["slot"]
            cut=s["last"]
            if e["start"]<cut<t and not any(abs(v["at"]-cut)<2 for v in steps):
                detail="Last supported control in this view. The final touch may be missing."
                if attack is not None and k//11!=attack:detail="The defending side had the last clear control. The change of possession is unresolved."
                steps.append(step(cut,"Last control",detail))
                span=fragment(pitch,k,cut,s["first"],s["last"]+1)
                if span:e["focus"].append([*span,k,0])
    delay=(r["read"]-t)/6
    note=text+f" Score read {delay:.1f} s later. Scorer and assist unresolved."
    steps.append(step(t,"Finish",note))
    e["steps"]=sorted(steps,key=lambda v:v["at"])
    return e


def restarts(pitch,control):
    """Separate the restart and its subsequent control from open-play passes."""
    spells=control["spells"]
    for f in pitch.frames:
        r=f.get("placement_check")
        if not r or r["kind"] not in ("corner","throw_in") or r["resolution"]=="setup":continue
        t=r["held"]
        a=max(r["start"],t-15)
        end=t+1
        for u in range(t+1,min(len(pitch.frames),t+25)):
            v=pitch.frames[u]
            if not v["live"] or v.get("cut") or v.get("stop") or v.get("review_phase"):break
            end=u+1
        if end<t+3:continue
        s=next((s for s in spells if s["eligible"] and s["measured_first"] and t<s["first"]<end),None)
        kind=r["kind"]
        label="Throw-in" if kind=="throw_in" else "Corner"
        detail="The delivery took a second aerial path." if r["resolution"]=="two arcs" else "Release estimated from the setup and moving ball."
        e=team_play("Restarts",kind,label+" delivery",detail,None,a,end,5)
        e["focus"]=[]
        e["at"]=t
        e["steps"]=[step(a,"Setup","Taker and recipient are unconfirmed."),
                    step(t,"Release",detail)]
        if s:
            j=s["first"]
            e["end"]=j+1
            e["detail"]+=f" First clear control {(j-t)/6:.1f} s later."
            e["steps"].append(step(j,"Next control","The first measured control may follow a contest or deflection."))
            span=fragment(pitch,s["slot"],j,a,j+1)
            if span:e["focus"].append([*span,s["slot"],0])
        else:e["detail"]+=" No clear receipt within the observed window."
        yield e


def add(pitch,control,tactics,events):
    from .scouting_structure import examples
    moments=list(events)
    events.extend(finish_event(pitch,control,moments,r,tactics["orientation"])
                  for r in tactics.get("finishes",()))
    events.extend(restarts(pitch,control))
    events.extend(examples(pitch,tactics.get("teams",())))


def links(events):
    targets={(e["kind"],e["start"],e["slot"]):e for e in events}
    for e in events:
        prior=targets.get(e.pop("earlier",None))
        if not prior:continue
        e["related"]=prior["id"]
        prior["later_goal"]=e["id"]
