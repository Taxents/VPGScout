"""Searchable, conservative observations with explicit VOD and event boundaries.

The video search index is descriptive. It cannot change a VPG result or
write a personal score. One frame has one owner hypothesis at most.
"""
from collections import Counter
from math import dist
import numpy as np


def point_context(pitch,people,s):
    t,k=s["first"],s["slot"]
    a=max(0,t-1)
    b=min(len(pitch.frames)-1,s["last"]+1)
    person=s["person"]
    if (person or not pitch.connected(a,b,k) or s["grade"]=="possible"):return person
    near=people.within(k,a,b+1)
    if near and near["first"]<=s["last"] and near["last"]>=t:
        return dict(near,context=True)


def contested_receipt(pitch,spells,i):
    """Separate an observed delivery to a teammate's duel from an immediate loss."""
    if i+2>=len(spells):return
    s,mid,out=spells[i:i+3]
    if not (s["outcome"]=="unresolved" and mid["grade"]=="possible" and out["eligible"]
        and s["slot"]//11==mid["slot"]//11!=out["slot"]//11 and s["slot"]!=mid["slot"]):return
    a,b,c=s["last"],mid["first"],out["first"]
    if not 2<=b-a<=15 or not 1<=c-b<=18 or not pitch.continuous(a,c):return
    if not mid["feet"] or not out["feet"] or not s["measured_last"]:return
    k,j=mid["slot"],out["slot"]
    if not pitch.direct[b,k] or not pitch.direct[c,j]:return
    trail=pitch.ball[a:c+1]
    if dist(trail[0],trail[b-a])<5:return
    if any(f["ball"][2]==7 or (f.get("flight3d") or {}).get("z",0)>.6 for f in pitch.frames[a:c+1]):return
    if np.max(np.linalg.norm(np.diff(trail,axis=0),axis=1))>5.6:return
    if np.min(np.linalg.norm(trail[:b-a]-trail[b-a],axis=1))>4:return
    close=[t for t in range(b,c+1) if pitch.known[t,k] and pitch.known[t,j] and
        max(dist(pitch.xy[t,k],pitch.ball[t]),dist(pitch.xy[t,j],pitch.ball[t]))<2.35]
    if len(close)<3:return
    return dict(first=b,next=c,contest=len(close),target=k,rival=j)


def retreat(pitch,spells,i):
    """Find a ball path back towards goal, despite intervening contested control.

    The two endpoints can be clear while the owner in between is ambiguous.
    This event describes the ball in relation to the goal and nearby bodies.
    """
    s=spells[i]
    if not s["eligible"]:return
    k=s["slot"]
    b=s["last"]
    side=k//11
    sign=pitch.sign_for(b,side)
    if not sign:return
    goal=np.array([0.,34.]) if sign>0 else np.array([105.,34.])
    end=dist(pitch.ball[b],goal)
    if end>26 or not s["release_pressure"] or s["release_pressure"]["metres"]>3.5:return
    a=s["first"]
    earlier=False
    if i and a-spells[i-1]["last"]<=8 and spells[i-1]["slot"]==k and spells[i-1]["eligible"]:
        prev=spells[i-1]
        if pitch.continuous(prev["first"],b):
            a=prev["first"]
            earlier=True
    if b-a<3 or b-a>28 or not pitch.continuous(a,b):return
    gain=dist(pitch.ball[a],goal)-end
    if gain<4 or not 0<end<dist(pitch.ball[a],goal):return
    if any(f["ball"][2]==7 or (f.get("flight3d") or {}).get("z",0)>.6 for f in pitch.frames[a:b+1]):return
    separation=np.linalg.norm(pitch.xy[a:b+1,k]-pitch.ball[a:b+1],axis=1)
    if separation.max()>2.9 or np.mean(separation<1.6)<.66:return
    return dict(start=a,metres=round(gain,1),goal=round(end,1),
                uncertain=earlier or not pitch.connected(a,b,k) or s["contested"]>0)


def observation(phase,kind,title,detail,s,person,until,priority,*,start=None,target=None,slot=None):
    k=s["slot"] if slot is None else slot
    a=s["first"] if start is None else start
    return dict(phase=phase,kind=kind,title=title,detail=detail,slot=k,side=k//11,
                target=target,person=person,spell=s["index"],start=a,end=max(a+1,until),
                clock=s["clock"],priority=priority)


def ball_notes(pitch,control,people):
    spells=control["spells"]
    edges={e["start"]:e for e in control["edges"]}
    for i,s in enumerate(spells):
        if not s["eligible"]:continue
        k=s["slot"]
        person=point_context(pitch,people,s)
        e=edges.get(s["start"])
        travel=s.get("carry")
        kind=s["outcome"]
        phase="On the ball"
        rank=1
        finish=s["end"]
        target=None
        start=s["first"]
        if e and (turn:=e.get("via")):
            kind,title,rank="indirect","Possible intervening touch",8
            finish=e["received"]+1
            if turn["state"]=="possible":
                target=turn["slot"]
                who="a teammate" if target//11==k//11 else "an opponent"
                detail=(f"The ball changed direction near {who} while partly hidden. "
                        f"Two camera paths meet about {turn['metres']:g} m from their feet. "
                        "A direct exchange cannot be established.")
            else:
                detail="More than one player could have redirected the ball between the two controls."
        elif (p:=retreat(pitch,spells,i)):
            start=p["start"]
            phase,kind,title,rank="Transition","retreat","Back towards own goal",10
            detail=f"The ball moved {p['metres']} m closer to goal under pressure, ending {p['goal']} m out."
            if p["uncertain"]:detail+=" Control was contested during the move."
        elif (p:=contested_receipt(pitch,spells,i)):
            phase,kind,title,rank="Transition","delivery_duel","Delivery into a duel",10
            finish=p["next"]+1
            target=p["target"]
            detail="The ball reached a teammate and a nearby opponent. The next clear control was by the opposition. The exact loss is uncertain."
        elif s["grade"]=="redirect":
            kind,title,rank="redirect","First-time redirection",8
            detail=f"Two foot observations coincide with a {round(s['turn'])}° change in the ball path."
            if e and e["result"] in ("transfer","change"):
                target=e["target"]
                finish=e["received"]+1
                who="An opponent" if e["result"]=="change" else "A teammate"
                middle=" following a contest" if e.get("contested",0)>=2 else ""
                detail+=f" {who} had the next clear control{middle}, {(e['received']-e['release'])/6:.1f} s later."
            elif s["outcome"]=="unresolved":
                detail+=" The next control was unclear."
        elif e and e["result"]=="transfer":
            path=e.get("path") or {}
            finish=e["received"]+1
            target=e["target"]
            dx=path.get("forward")
            under=s["pressure_phase"] in ("at receipt","at release","arrived later")
            if under and dx is not None and dx>=6:
                kind,title,rank="escape","Forward under pressure",9
            elif under:
                kind,title,rank="release","Released under pressure",7
            elif path.get("kind")=="switch":
                kind,title,rank="switch","Switched sides",8
            elif path.get("kind") in ("box entry","final third"):
                kind,title,rank="entry","Into the box" if path["kind"]=="box entry" else "Into the final third",8
            elif dx is not None and dx>=8:
                kind,title,rank="forward","Forward transfer",6
            else:
                kind,title,rank="transfer","Teammate received",4
            detail=f"The ball travelled about {e['distance']} m between controls."
            if dx is not None and abs(dx)>=1:
                detail+=f" The receiver was {abs(dx):g} m {'further forward' if dx>0 else 'deeper'} than the passer."
            if s.get("exit")=="space":detail+=" The receiver had at least 6 m of room."
            if spells[i+1]["grade"]=="redirect":detail+=" The receiver redirected it first time."
        elif e and e["result"]=="change":
            phase,kind,title,rank="Transition","change","Opposition gained control",7
            target=e["target"]
            finish=e["received"]+1
            if e.get("contested",0)>=2:
                title="Opposition control after a duel"
                detail="Control was contested before the opposition came away with the ball. The exact touch that changed possession is unclear."
            else:
                detail="The next supported control was by an opponent."
            before=(e.get("response") or {}).get("prior")
            if before:detail+=f" Behind the ball were {before['behind']} teammates and {before['runners']} opponents."
        elif travel is not None and travel>=5:
            kind,title,rank="carry","Advanced with the ball",5
            detail=f"Forward displacement was {travel:g} m."
            if s["outcome"]=="unresolved":detail+=" The next touch was unclear."
        elif s["pressure_phase"] in ("at receipt","arrived later","at release"):
            kind,title,rank="pressured","Pressure near the ball",3
            pressure=s["pressure"] if s["pressure_phase"]=="at receipt" else s["release_pressure"]
            detail=f"The closest measured opponent was {pressure['metres']:g} m away."
            if s["outcome"]=="unresolved":detail+=" The next touch was unclear."
        else:
            kind,title="receipt","Observed control"
            detail=f"The ball was near the player’s feet in {s['body_samples']} camera samples." if s["body_samples"] else "The ball stayed close across multiple measured positions."
            if s["outcome"]=="unresolved":detail+=" The next touch was unclear."
        yield observation(phase,kind,title,detail,s,person,finish,rank,start=start,target=target)
        if e and e["result"]=="change":
            nxt=spells[i+1]
            duel=e.get("contested",0)>=2
            detail=("The ball was contested before this control. Who made the challenge is unclear."
                    if duel else "Control followed an opponent’s last observed touch.")
            if nxt["outcome"]=="transfer":detail+=" A teammate took the next pass."
            yield observation("Transition","regain","Control after a duel" if duel else "Control recovered",detail,nxt,
                              point_context(pitch,people,nxt),nxt["end"],7,start=e["release"],target=k)


def lane_position(pitch,t,k,target):
    """Observe alignment separately from counterfactual pass availability."""
    side=1-k//11
    defenders=slice(side*11,side*11+11)
    if not pitch.connected(t-2,t,target) or not pitch.connected(t-2,t,k):return
    if not pitch.direct[t-2:t+1,defenders].all():return
    centers=pitch.xy[t-2:t+1,k]
    routes=pitch.xy[t-2:t+1,target]-centers
    lengths=np.linalg.norm(routes,axis=1)
    if lengths.min()<8:return
    rays=routes/lengths[:,None]
    offsets=pitch.xy[t-2:t+1,defenders]-centers[:,None,:]
    along=np.sum(rays[:,None]*offsets,axis=2)
    lateral=np.linalg.norm(offsets-along[:,:,None]*rays[:,None],axis=2)
    eligible=(along>=3.)&(along<=lengths[:,None]-3.)
    within=np.where(eligible,lateral,100)
    j=int(np.argmin(within[-1]))
    if within[:,j].max()>1.4 or within[-1,j]>1.:return
    if np.min(np.delete(within[-1],j))<2.8:return
    slot=j+side*11
    if not pitch.connected(t-2,t,slot):return
    return slot,round(float(within[:,j].max()),1)


def screens(pitch,control,people):
    """Counterfactual straight-line route checks at release, by defending slot."""
    opportunities=Counter()
    examples=[]
    geometric=[]
    recent={}
    for s in control["spells"]:
        if not s["eligible"] or not s.get("routes"):continue
        t=s["last"]
        k=s["slot"]
        opp=1-k//11
        for line in s["routes"]["options"]:
            if line["progress"]<4 or not 16<=line["width"]<=52:continue
            opportunities[opp]+=1
            if (not line["sole_screen"] and s["first"]<=t-2
                    and (alignment:=lane_position(pitch,t,k,line["slot"]))):
                j,metres=alignment
                if recent.get((j,opp),-100)<=t-9:
                    recent[j,opp]=t
                    person=people.within(j,t-2,t+1)
                    detail=f"Within {metres:g} m of the line from carrier to a central option over three observations. Other defenders may also have influenced the route."
                    note=observation("Defending","alignment","Between player and outlet",detail,s,
                            person,t+1,5,start=t-2,target=line["slot"],slot=j)
                    note.update(carrier=k,route_state=line["state"])
                    geometric.append(note)
            if not line["sole_screen"]:continue
            j=line["reference"]
            if not pitch.connected(t-2,t,j) or not pitch.speed_ok[t,j]:continue
            if recent.get((j,opp),-100)>t-9:continue
            recent[j,opp]=t
            person=people.within(j,t-2,t+1)
            detail="The direct central route was screened across all tested pass speeds. Removing this defender opened it in the model."
            event=observation("Defending","screen","Covered a central passing lane",detail,s,
                  person,t+1,7,start=t-2,target=line["slot"],slot=j)
            event.update(carrier=k,margin=line["other_margin"])
            examples.append(event)
    return dict(evaluated=[opportunities[side] for side in range(2)],examples=examples,alignment=geometric)


def other_notes(control,tactics):
    spells=control["spells"]
    for row in tactics["movement"]["observations"]:
        if row["outcome"]=="unobserved":continue
        s=spells[row["spell"]]
        kind=row["kind"]
        title=("Beyond the line" if row["outcome"]=="beyond" else "Wide support") if kind=="wide run" else "Central support"
        detail=f"Over 1.5 s the player moved {abs(row['progress']):g} m {'forward' if row['progress']>=0 else 'back'}."
        if row["outcome"]=="beyond":detail+=" The run passed the observed defensive line."
        yield observation("Off the ball",kind,title,detail,s,row["person"],row["end"],
                          7 if row["outcome"]=="beyond" else 3,target=row["source"],slot=row["slot"])
    for row in tactics["cover"]:
        response=row["response"]
        if not response:continue
        s=spells[row["spell"]]
        for kind,k,p,detail in (
            ("cover",row["cover"],response["cover_person"],
             ("The second defender stayed goal-side of the initial carrier." if response["remained_behind"]
              else "The second defender was level with or ahead of the initial carrier after 1.5 s.")),
            ("close",row["primary"],response["primary_person"],
             f"The distance to the initial carrier changed from {row['distance']:g} to {response['first_gap']:g} m.")):
            title="Second defender" if kind=="cover" else "Nearest defender"
            if response["switch"]:detail+=" The nearer defender changed."
            yield observation("Defending",kind,title,detail,s,p,row["end"],7 if response["switch"] else 4,
                              target=row["source"],slot=k)


def index(pitch,control,tactics,people,clock):
    protection=screens(pitch,control,people)
    events=[*ball_notes(pitch,control,people),*protection["examples"],*protection["alignment"],
            *other_notes(control,tactics)]
    from .scouting_sequences import expand
    details=expand(pitch,control,tactics,people,events)
    events.sort(key=lambda r:(r["start"],-r["priority"],r["slot"] if r["slot"] is not None else -1))
    for i,event in enumerate(events):
        event["id"]=i
        event["clock"]=clock.at(event["at"] if event["kind"] in ("finish","regain","shape","throw_in","corner") else event["start"])
        p=event["person"]
        if p and p.get("context"):event["context"]=True
        if not 0<=event["start"]<event["end"]<=len(pitch.frames):
            raise ValueError("unbound review moment")
    from .scouting_incidents import links
    links(events)
    return dict(evaluated_routes=protection["evaluated"],screens=len(protection["examples"]),
                alignments=len(protection["alignment"]),moments=events,review_index=details)
