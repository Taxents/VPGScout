"""Link a first-person HUD to a visible body for a single public fixture.

A shirt panel identifies the feed. A star identifies its local marker.
Both must be visible and the reconstruction must support the same body.
No assignment survives a crossing or generates an individual statistic.
"""
from collections import Counter, defaultdict
from bisect import bisect_left
from .recovery_roles import key


def panel_consensus(rows):
    votes=defaultdict(set)
    for r in rows:
        if not (p:=r.get("owner")) or p[2]<.56 or len(p[0])<3:continue
        votes[p[0],p[1]].add(r["t"])
    if not votes:return None
    (tag,number),ticks=max(votes.items(),key=lambda item:len(item[1]))
    stamps=sorted(ticks)
    if (len(ticks)<max(6,.94*sum(len(v) for v in votes.values())) or stamps[-1]-stamps[0]<180
            or any(len(v)>=3 for k,v in votes.items() if k!=(tag,number))):return None
    # In the right panel the final digit of the tag can touch the shirt
    # number. Compare its entire string rather than choosing a new split.
    panels=[]
    for r in rows:
        left=r.get("left")
        right=r.get("right")
        if ((left and left[:2]==[tag,number])
            or (right and right[0]+str(right[1])==tag+str(number))):
            panels.append(r["t"])
    if len(set(panels))<6:return None
    return dict(tag=tag,number=number,reads=len(ticks),ticks=stamps,panel=len(set(panels)))


def corroborate(panel,players,lobby,diagrams,vod):
    matches={p["uid"] for p in players if key(p["username"])==panel["tag"]}
    matches.update(uid for uid,rows in lobby.items() if any(
        str(row["vod"])==str(vod) and key(row.get("alias",""))==panel["tag"] for row in rows))
    if len(matches)!=1:return None
    uid=next(iter(matches))
    if not any(p["uid"]==uid for p in players):return None
    sources=[]
    for row in lobby.get(uid,()):
        if str(row["vod"])==str(vod):sources.append(("lobby",row["role"]))
    for d in diagrams:
        for p in d["positions"]:
            if (p.get("candidate")==uid and p.get("match") in ("exact","badge")
                    and panel["tag"] in (p["label"],p.get("unprefixed"))):
                sources.append(("setup",p["lane"]))
    if not sources:return None
    return dict(uid=uid,confirmed_by=sorted({s for s,_ in sources}),roles=sorted({r for _,r in sources}))


def star_ticks(instruments,marks):
    """The star must be bound to the exact controller and source tick."""
    stars={}
    colours=Counter()
    for r in instruments:
        good=[v for v in r.get("stars",()) if v[4]>=45]
        if len(good)!=1:continue
        ix,c,u,v,_=good[0]
        if c<=1:continue
        stars[r["t"]]=(ix,c,u,v)
        colours[c]+=1
    if not colours:return None,{}
    colour,votes=colours.most_common(1)[0]
    if votes<max(30,.97*sum(colours.values())):return None,{}
    checked=defaultdict(list)
    for t,ix,c,q,u,v in marks:
        if c==colour and q>=.70 and stars.get(t)==(ix,c,u,v):
            checked[t].append((c,u,v))
    return colour,{t:k[0] for t,k in checked.items() if len(k)==1}


def prominent(rows):
    """Deduplicate consecutive game feedback. A toast can trail the action."""
    groups=defaultdict(list)
    for row in rows:
        for code,q in row.get("prompts",()):
            if (q<.66 or code.startswith(("MOVE","USE","SETPIECE","CALL","WALL","JUMP",
                                          "INSIDE","CHANGEKICK"))):continue
            entries=groups[code]
            if not entries or row["t"]-entries[-1][-1]>9:entries.append([])
            if not entries[-1] or row["t"]!=entries[-1][-1]:entries[-1].append(row["t"])
    return sorted((dict(code=code,start=ticks[0],end=ticks[-1]+1,reads=len(ticks))
                   for code,runs in groups.items() for ticks in runs if len(ticks)>=2),
                  key=lambda p:p["start"])


def candidate_windows(spans,markers,stars,ticks,uid,side,conflicts):
    confirmed=defaultdict(set)
    veto=defaultdict(set)
    for r in conflicts:
        if r["uid"]==uid:
            for t in r["ticks"]:veto[t].update(k for k in range(side*11,side*11+11) if k!=r["slot"])
        elif r["slot"]//11==side:
            for t in r["ticks"]:veto[t].add(r["slot"])
    for r in markers:
        t,k=r["tick"],r["slot"]
        if (k//11!=side or r["kit"]!=side or k in veto[t]
                or stars.get(t)!=(r["colour"],r["x"],r["y"])):continue
        i=bisect_left(ticks,t-36)
        if i<len(ticks) and ticks[i]<=t+36:confirmed[t].add(k)
    single={t:next(iter(v)) for t,v in confirmed.items() if len(v)==1}
    proposals=[]
    for a,b,k in spans:
        if k//11!=side:continue
        track=[]
        for t in range(a,b+1):
            if t==b or k in veto[t] or (t in single and single[t]!=k) or (track and t-track[-1]>2):
                if len(track)>=3:
                    proposals.append(dict(start=track[0],end=track[-1]+1,slot=k,uid=uid,
                                          ticks=track,source="broadcast"))
                track=[]
            if t<b and single.get(t)==k:track.append(t)
    return sorted(proposals,key=lambda x:x["start"])


def build(meta,signals,spans,markers,players,lobby,diagrams,clubs,identity):
    rows=(signals.get("instruments") or {}).get("rows",())
    report=dict(feedback=prominent(rows),windows=[],publication=False)
    if not rows:return report
    panel=panel_consensus(rows)
    if not panel:return report
    report["panel"]={k:v for k,v in panel.items() if k!="ticks"}
    who=corroborate(panel,players,lobby,diagrams,meta["vod"])
    if not who or identity["orientation"] is None:return report
    report.update(who)
    side=clubs[who["uid"]]^identity["orientation"]
    c,hits=star_ticks(rows,signals["marks"])
    if c is None:return report
    conflicts=identity["intervals"]+identity["text_windows"]
    windows=candidate_windows(spans,markers,hits,panel["ticks"],who["uid"],side,conflicts)
    report.update(colour=c,side=side,gold_frames=len(hits),windows=windows,
                  visible=sum(len(r["ticks"]) for r in windows))
    return report
