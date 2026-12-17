"""Fixture-scoped shirt text and controller evidence for candidate review.

No colour assignment carries over between VODs. A named controller observation
requires a visible triangle, a unique projected body, a matching kit and a
stable fragment. Withheld blocks test the mapping against visible names.
"""
from collections import Counter,defaultdict
from itertools import groupby
import re
import numpy as np
from scipy.spatial.distance import cdist
from .lobby import key
from .overhead import COLORS,KEYS
from .scouting_continuity import paths
from .scouting_caption import combined


def aliases(players,lobby,vod):
    for p in players:
        uid=p["uid"]
        names={key(p["username"])}
        same=[r for r in lobby.get(uid,()) if str(r["vod"])==str(vod)]
        names.update(r["alias"] for r in same if r.get("alias"))
        yield uid,names,bool(same)


def shirt_hint(name,names):
    """Only offer a short nickname when a repeated lobby card also exists."""
    if not name or name.isdigit():return
    matches={}
    for uid,words,verified in names:
        for word in words:
            if len(name)>=4 and word==name:
                matches[uid]="exact"
            elif len(name)>=6 and name in word and len(name)*2>=len(word):
                matches.setdefault(uid,"partial")
            elif (verified and len(name)>=3 and len(word)>=len(name)+2
                    and re.sub(r"^([a-z])\1{2,}",r"\1",word)==name):
                matches.setdefault(uid,"short")
    if len(matches)==1:return next(iter(matches.items()))


def sightings(signals,players,lobby,vod):
    """Merge a second platform reading and preserve a separate shirt-label channel."""
    additional=signals.get("captions",{}).get("readings",())
    if not additional:return signals["focus"],{}
    names=list(aliases(players,lobby,vod))
    suggestions=defaultdict(set)
    possible={}
    for r in additional:
        if r["kind"]!="caption" or r["conflict"]:continue
        tag=r["tag"]
        hint=shirt_hint(tag,names)
        if not hint:continue
        if any(u and u!=hint[0] for u in (r["exact"],r["candidate"])):continue
        suggestions[tag].add(r["tick"])
        possible[tag]=hint
    approved={tag:possible[tag] for tag,ticks in suggestions.items()
              if len(ticks)>=5 and max(ticks)-min(ticks)>=60}
    source={}
    additions=[]
    for r in additional:
        if r["kind"]=="platform":
            additions.append(r)
            continue
        h=approved.get(r["tag"])
        # A shirt label is never an exact platform nameplate. It may
        # corroborate a fixture handle while retaining its own status.
        uid=r["exact"] or r["candidate"]
        kind="shirt"
        if h and not r["conflict"] and uid in (None,h[0]):
            uid=h[0]
            if h[1]!="exact":kind="nickname"
        additions.append(dict(r,exact=None,candidate=uid,identity_kind=kind))
    rows=combined(signals["focus"],additions)
    for r in rows:
        if r.get("identity_kind") and r["candidate"] and not r["conflict"]:
            source[r["tick"],r["x"],r["y"]]=r["identity_kind"]
    return rows,source


def calibrate(frames,values):
    """Fit robust medians to the source-resolution triangle interiors.

    A nominal colour can straddle two compressed marker classes. Keep
    only a well-separated core. Never turn a white opponent into a name.
    """
    rows=[r for r in values if frames[r[0]]["live"]]
    if not rows:return {},{}
    x=np.array([v[4][:3] for v in rows],float)
    center=COLORS.copy().astype(float)
    for _ in range(6):
        distance=cdist(x,center)
        assignment=distance.argmin(1)
        for i in range(len(KEYS)):
            m=(assignment==i)&(distance[:,i]<52)
            if m.sum()>=100:center[i]=np.median(x[m],axis=0)
    distance=cdist(x,center)
    close=distance.argsort(1)
    ticks=defaultdict(Counter)
    cores={}
    for j,(t,c,u,v,_) in enumerate(rows):
        k,l=close[j,:2]
        if (c==1 or KEYS[k]==1 or distance[j,k]>32 or distance[j,l]-distance[j,k]<18
                or distance[j,k]>.52*distance[j,l]):continue
        cores[t,u,v]=KEYS[k]
        ticks[KEYS[k]][t]+=1
    diagnostics={k:dict(frames=len(v),duplicates=sum(n>1 for n in v.values()))
                 for k,v in ticks.items()}
    active={k for k,v in diagnostics.items() if v["frames"]>=100 and v["duplicates"]<=.01*v["frames"]}
    return {key:k for key,k in cores.items() if k in active and ticks[k][key[0]]==1},diagnostics


def identity_for(votes,lo,hi):
    """Leave a buffer around the entire observation block, even at the ends."""
    training={uid:[t for t in labels if t<lo-60 or t>=hi+60] for uid,labels in votes.items()}
    if not training:return
    uid=max(training,key=lambda k:len(training[k]))
    samples=training[uid]
    if len(samples)<6 or max(samples)-min(samples)<120 or len({t//60 for t in samples})<3:return
    if any(v for k,v in training.items() if k!=uid):return
    return uid,len(samples)


def infer(frames,spans,captions,markers,readings,clubs,orientation,anchors):
    """Require temporal validation of each colour before offering its sightings."""
    if not captions or orientation is None:return [],{}
    core,diag=calibrate(frames,captions["colours"])
    grouped=defaultdict(lambda:defaultdict(set))
    visible=defaultdict(list)
    kinds=defaultdict(set)
    for r in readings:
        t,k,uid=r["tick"],r["slot"],r["uid"]
        if r["kit"]!=k//11 or clubs[uid]^orientation!=k//11:continue
        visible[t,k].append((uid,r))
    candidate=[]
    for r in markers:
        t,k=r["tick"],r["slot"]
        colour=core.get((t,r["x"],r["y"]))
        if colour is None or r["kit"]!=k//11 or r["score"]<.70:continue
        candidate.append(dict(r,colour=colour))
        for uid,evidence in visible[t,k]:
            if abs(evidence["x"]-r["x"])>4 or abs(evidence["y"]+10-r["y"])>4:continue
            grouped[colour][uid].add(t)
            kinds[colour].add(evidence.get("origin","handle"))
    at={}
    for c,by_uid in grouped.items():
        diag[c]["observed"]=len(by_uid)
        for block in range((len(frames)+179)//180):
            answer=identity_for(by_uid,block*180,block*180+180)
            if answer:at[c,block]=answer
    counts=Counter((b,uid) for (c,b),(uid,n) in at.items())
    # A test counts once per time block, regardless of how long a player
    # stayed on the ball or how many OCR renderings agreed at that instant.
    agreements=defaultdict(set)
    failures=defaultdict(set)
    for r in candidate:
        t,c,k=r["tick"],r["colour"],r["slot"]
        h=at.get((c,t//180))
        if not h or counts[t//180,h[0]]!=1:continue
        for uid,_ in visible[t,k]:
            (agreements if h[0]==uid else failures)[c,h[0]].add(t//180)
    for c,uid in agreements.keys()|failures.keys():
        diag[c].update(uid=uid,agreed=len(agreements[c,uid]),disagreed=len(failures[c,uid]))
    by_uid=defaultdict(dict)
    by_slot=defaultdict(dict)
    for r in anchors:
        for t in r["ticks"]:
            by_uid[r["uid"]][t]=r["slot"]
            by_slot[r["slot"]][t]=r["uid"]
    offers=[]
    for run in paths(spans,candidate):
        k,c=run[0]["slot"],run[0]["colour"]
        for block,entries in groupby(run,lambda r:r["tick"]//180):
            h=at.get((c,block))
            if not h:continue
            uid,n=h
            if (clubs[uid]^orientation!=k//11 or counts[block,uid]!=1
                    or len(agreements[c,uid])<2 or failures[c,uid]):continue
            ticks=[r["tick"] for r in entries]
            a,b=ticks[0],ticks[-1]+1
            if len(ticks)<max(3,.65*(b-a)):continue
            if any(by_uid[uid].get(t,k)!=k or by_slot[k].get(t,uid)!=uid or
                   any(person!=uid for person,_ in visible[t,k]) for t in range(a,b)):continue
            origins=kinds[c]
            kind="nickname" if origins=={"nickname"} else "calibrated"
            offers.append(dict(uid=uid,slot=k,start=a,end=b,ticks=ticks,colour=c,
                 source=kind,training=n,checks=len(agreements[c,uid])))
    used=defaultdict(set)
    for w in offers:
        for t in range(w["start"],w["end"]):
            used[t,w["uid"]].add(w["slot"])
    unique=[w for w in offers if all(len(used[t,w["uid"]])==1 for t in range(w["start"],w["end"]))]
    return unique,diag
