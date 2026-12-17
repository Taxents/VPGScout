"""Distinguish a nearby opponent from a closing gap.

The reference direction is the team's attack, not body orientation. We
observe separation, never whether a user pressed a button. A trend
requires agreeing changes over 0.5 s and the final sixth of a second.
"""
from math import dist

def geometry(pitch,t,k,rival,distance,closing):
    result={}
    if (t<1 or distance>6 or not pitch.connected(t-1,t,k)
            or not pitch.connected(t-1,t,rival)
            or not pitch.direct[t-1,k] or not pitch.direct[t-1,rival]):return result
    prev=pitch.xy[t-1,rival]-pitch.xy[t-1,k]
    now=pitch.xy[t,rival]-pitch.xy[t,k]
    sign=pitch.sign_for(t,k//11)
    if sign and sign==pitch.sign_for(t-1,k//11) and abs(now[0])>=1. and prev[0]*now[0]>0:
        result["relative"]="ahead" if now[0]*sign>0 else "behind"
    prior=dist(pitch.xy[t-1,rival],pitch.xy[t-1,k])
    result["near_twice"]=bool(distance<=3 and prior<=3.5)
    if (closing is not None and abs(closing)>=2 and t>=3 and
            pitch.direct[t-3:t+1,k].all() and pitch.direct[t-3:t+1,rival].all()
            and (prior-distance)*closing>0):
        result["trend"]="closing" if closing>0 else "opening"
    return result


def detail(q):
    if not q:return "The nearest opponent could not be established."
    where={"ahead":", further upfield","behind":", further back"}.get(q.get("relative"),"")
    more={"closing":" The distance was shrinking.","opening":" The distance was increasing."}
    return f"The closest measured opponent was {q['metres']:g} m away{where}."+more.get(q.get("trend"),"")


def fact(p,t,k,who):
    return dict(at=t,subject=k,rival=p["nearest"],gap=p["metres"],stage=who,
                relative=p.get("relative"),trend=p.get("trend"),tight=p["state"]=="tight")


def attach(event,s,edge,spells):
    """Tie spatial claims and search tags to an actual phase of the observation."""
    if (event["slot"]!=s["slot"] or event["kind"] in ("recover","regain") or
            not s["eligible"]):return
    first,last=s["first"],s["last"]
    k=s["slot"]
    facts=[]
    labels=[]
    for t,p,label in ((first,s.get("pressure"),"Receipt"),(last,s.get("release_pressure"),"Release")):
        if not p or not event["start"]<=t<event["end"] or facts and t==facts[0]["at"]:continue
        connected=any(a<=t<b and which==k and role==0 for a,b,which,role in event["focus"])
        if not connected:continue
        facts.append(fact(p,t,k,label))
        if p["state"]!="tight":continue
        labels.append("Close at receipt" if label=="Receipt" else "Close at release")
        if p.get("trend"):labels.append("Gap closing" if p["trend"]=="closing" else "Gap opening")
        if p.get("relative")=="ahead":labels.append("Close opponent ahead")
        if p.get("relative")=="behind":labels.append("Close opponent behind")
    if (edge and edge["result"]=="transfer" and event.get("target")==edge["target"]
            and event["start"]<=edge["received"]<event["end"]):
        next_spell=spells[s["index"]+1]
        q=next_spell.get("pressure")
        if q and next_spell["measured_first"]:
            facts.append(fact(q,edge["received"],edge["target"],"Receiver"))
            if q["state"]=="space":
                labels.append("Receiver in space")
                if (edge.get("path") or {}).get("forward",0)>=6:
                    labels.append("Forward to space")
            elif q["state"]=="tight":labels.append("Receiver under pressure")
            if any(f["tight"] for f in facts[:-1]) and q["state"]=="space":
                labels.append("Pressure to space")
        if (edge.get("path") or {}).get("to_zone",[None,None])[1] in ("left","right"):
            labels.append("Released wide")
    if len(facts)>=2 and facts[0]["stage"]=="Receipt" and facts[1]["stage"]=="Release":
        if facts[0]["rival"]!=facts[1]["rival"] and min(f["gap"]for f in facts[:2])<=3:
            labels.append("Nearest opponent changed")
    if facts:event["separation"]=facts
    if labels:event["tags"]=list(dict.fromkeys(labels))
