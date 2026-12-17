"""Fixture-scoped footage associations for the scouting report.

Name text, controller trajectories and shirt evidence have different failure
modes. Keep their support windows separate. Nothing here authorizes a credit.
"""
from collections import Counter,defaultdict
from itertools import groupby
from .scouting_links import geometry,shirt_samples,check_shirts,groups,held_out
from .scouting_continuity import measured,extend
from .scouting_identity import solve
from .scouting_marker_identity import infer,crosscheck


def text_votes(records,clubs):
    """One vote per source image and person. An OCR variant is never a new vote."""
    grouped=defaultdict(list)
    for r in records:
        uid=r["exact"] or r["candidate"]
        if (r["conflict"] or uid is None or uid not in clubs
            or r["exact"] and r["candidate"] and r["exact"]!=r["candidate"]):
            continue
        grouped[r["tick"],uid].append(r)
    for (tick,uid),rows in grouped.items():
        if len({(r["x"],r["y"]) for r in rows})!=1:continue
        row=rows[0]
        yield dict(row,uid=uid,score=row["q"] if row["exact"] else None)


def orientation(anchors,clubs):
    """Only participants with a consistent match side can vote for field orientation."""
    votes=defaultdict(set)
    for r in anchors:
        votes[r["uid"]].add(clubs[r["uid"]]^(r["slot"]//11))
    counts=Counter(next(iter(s)) for s in votes.values() if len(s)==1)
    if not counts:return None
    best,n=counts.most_common(1)[0]
    return best if n>=3 and n>=4*counts[1-best] else None


def overlaps(a,b):
    return a["start"]<b["end"] and b["start"]<a["end"]


def conflicts(a,b):
    return ((a["uid"]==b["uid"])!=(a["slot"]==b["slot"])) and overlaps(a,b)


def resolve(frames,spans,clubs,anchors,markers,readings):
    """Match concurrent anonymous tracks jointly. Trim claims to the evidence window."""
    view=orientation(anchors,clubs)
    if view is None:return []
    roster={k:{uid for uid,club in clubs.items() if club^view==k} for k in (0,1)}
    cues=[]
    at=defaultdict(set)
    for group,family in ((anchors,"hud"),(markers,"controller")):
        for r in group:
            slot,uid=r["slot"],r["uid"]
            if uid not in roster[slot//11]:continue
            for t in r["ticks"]:
                cues.append(dict(tick=t,slot=slot,uid=uid,family=family,source=family))
                at[slot,uid].add(t)
    hypotheses=solve(frames,roster,cues,intervals=spans)
    out=[]
    for h in hypotheses:
        if h["verdict"]!="candidate":continue
        uid,slot=h["uid"],h["slot"]
        ticks=sorted(t for t in at[slot,uid] if h["start"]<=t<h["end"])
        for _,group in groupby(enumerate(ticks),lambda pair:pair[1]-pair[0]):
            run=[t for _,t in group]
            if len(run)<3:continue
            s=dict(uid=uid,slot=slot,start=run[0],end=run[-1]+1,ticks=run,
                   margin=round(h["margin"],2))
            if any(r["slot"]==slot and r["uid"]!=uid and s["start"]<=r["tick"]<s["end"]
                   for r in readings):continue
            if any(conflicts(s,r) for r in anchors+markers):continue
            out.append(s)
    return [s for s in out if not any(conflicts(s,o) for o in out)]


def annotate(intervals,readings):
    by_key={(r["tick"],r["slot"],r["uid"]):r["exact"] for r in readings}
    result=[]
    for r in intervals:
        exact=sum(bool(by_key.get((t,r["slot"],r["uid"]))) for t in r["ticks"])
        if not exact and len(r["ticks"])<4:continue
        result.append(dict(r,exact_ticks=exact,source="handle" if exact==len(r["ticks"])
                           else "mixed" if exact else "lexicon"))
    return result


def unique_focus(records):
    """The game can keep a name above a player after a pass. It is a visual cue only."""
    active=defaultdict(set)
    for r in records:
        if r["kit"]==r["slot"]//11:
            active[r["tick"]].add(r["slot"])
    return {t:next(iter(slots)) for t,slots in active.items() if len(slots)==1}


def build(meta,rows,signals,spans,clubs,*,players=None,lobby=None,diagrams=None):
    fs=meta["frames"]
    if len(rows)!=len(fs)//6*30:raise ValueError("incomplete body samples")
    if len(clubs)!=22 or Counter(clubs.values())!={0:11,1:11}:
        raise ValueError("incomplete fixture")
    from . import scouting_palette as palette
    labels,formats=palette.sightings(signals,players or [],lobby or {},meta["vod"])
    votes=list(text_votes(labels,clubs))
    by_position={(r["tick"],r["x"],r["y"]):r for r in votes}
    appearances=list(shirt_samples(meta,rows,0))
    markers=list(measured(signals["marks"],0,len(rows)//5,rows,meta))
    detected=[]
    seen=set()
    for hit in labels:
        t=hit["tick"]
        key=(t,hit["x"],hit["y"])
        if key in seen:continue
        seen.add(key)
        record=geometry(fs[t],meta["projection_model"],rows[5*t+2-t%2][3],hit)
        if not record:continue
        label=by_position.get(key)
        detected.append(dict(record,uid=label["uid"] if label else None,
                             origin=formats.get(key,"handle"),x=hit["x"],y=hit["y"],
                             exact=bool(label and label["exact"])))
    checked=check_shirts(appearances,detected+markers)
    plates=[r for r in checked if "colour" not in r]
    markers=[r for r in checked if "colour" in r]
    matched=[r for r in plates if r["uid"] is not None]
    exact=[r for r in matched if r["exact"]]
    anchors=groups(spans,exact,clubs)
    reliable=[r for r in matched if r["origin"]!="nickname"]
    all_text=annotate(groups(spans,reliable,clubs),reliable)
    # A CTC result cannot overrule a contradicting, independently repeated exact reading.
    text=[r for r in all_text if not any(conflicts(r,a) for a in anchors)]
    identity=orientation(anchors,clubs)
    view_source="handles" if identity is not None else None
    if identity is None:
        identity=orientation(text,clubs)
        if identity is not None:view_source="mixed"
    if identity is not None:
        text=[r for r in text if clubs[r["uid"]]^(r["slot"]//11)==identity]
    kinds={(r["tick"],r["slot"],r["uid"]):r["origin"] for r in matched}
    for r in text:
        if all(kinds[t,r["slot"],r["uid"]]=="shirt" for t in r["ticks"]):r["source"]="shirt"
    nickname=[r for r in groups(spans,matched,clubs) if identity is not None
              and clubs[r["uid"]]^(r["slot"]//11)==identity
              and all(kinds[t,r["slot"],r["uid"]]=="nickname" for t in r["ticks"])
              and not any(conflicts(r,a) for a in text+anchors)]
    raw=[r for r in signals["marks"] if fs[r[0]]["live"]]
    votes=[r for r in votes if fs[r["tick"]]["live"] and r.get("identity_kind") is None]
    # The colour map is trained outside each proposed interval. Score it only
    # against withheld exact text, keeping unconfirmed proposals out of the index.
    proposals=infer(spans,markers,raw,votes,clubs,text)
    comparison=crosscheck(spans,markers,raw,votes,clubs,exact) if proposals else {}
    leads=[r for r in proposals if comparison.get(r["uid"],{}).get("agreed",0)
           and not comparison[r["uid"]].get("disagreed")
           and not any(conflicts(r,a) for a in anchors)]
    resolved=resolve(fs,spans,clubs,text,leads,matched)
    calibrated,colour_tests=palette.infer(fs,spans,signals.get("captions"),markers,matched,
                                         clubs,identity,anchors+text+leads+nickname)
    context=extend(spans,markers,anchors,exact)
    diagnostics=held_out(spans,markers,exact,clubs)
    focus=unique_focus(plates)
    report=dict(samples=len(rows)//5,complete=all(not f["live"] for f in fs[len(rows)//5:]),
        observations=len(exact),conflicts=sum(r["kit"]==1-r["slot"]//11 for r in exact),
        controller_blocks=len(signals["spec"]["camera"]),controller_observations=len(markers),
        intervals=anchors,context=context,diagnostic=diagnostics,controller_leads=leads,
        comparison=comparison,text_windows=text,joint=resolved,orientation=identity,publication=False,
        orientation_evidence=view_source,nickname_windows=nickname,palette=calibrated,
        palette_tests=colour_tests,caption_measurements=len(signals.get("captions",{}).get("readings",[])),
        text_diagnostic=dict(proposals=len(votes),assigned=len(matched),exact=len(exact),
            contradictory_kits=sum(r["kit"]==1-r["slot"]//11 for r in matched),
            visual_focus=len(focus),source=signals["checksum"]))
    if players is not None:
        from .scouting_broadcast import build as broadcast
        report["broadcast"]=broadcast(meta,signals,spans,markers,players,lobby or {},
                                      diagrams or [],clubs,report)
    return report,focus
