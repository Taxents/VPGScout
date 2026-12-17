"""Compile immutable review revisions from worker evidence, without a renderer."""
from collections import defaultdict, Counter
from pathlib import Path
import hashlib, json, zlib, sqlite3
from .replay_motion import distance


def compile_classic(d):
    tr,m=d["tracking"],d["motion"]
    key=d["track_key"]
    if any(v["track_key"]!=key for v in (m,d["ball_timeline"],d["control"],d["exchange_review"])):
        raise ValueError("Mixed track revisions")
    if d["ball_timeline"]["control_key"]!=d["exchange_review"]["control_key"]:
        raise ValueError("Mixed contact revisions")
    live=set(m["live_samples"])
    cuts=set(m["boundaries"])
    stops=set(m["ball_stops"])
    camera=defaultdict(list)
    for player in d["player_log"]["players"]:
        pos=player.get("position_review") or {}
        for gap in pos.get("bridges",[]):
            for t,xy in enumerate(gap["points"],gap["first"]+1):
                camera[t].append([pos["symbol"],*xy,gap["segment"],0])
    frames=[]
    states={}
    for a,b,state in d["ball_timeline"]["intervals"]:
        for t in range(a,b):
            states[t]=state
    for t,raw in enumerate(tr["frames"]):
        i=str(t)
        extra=m["fills"].get(i,{})
        changed={p[0]:p for p in m["replacements"].get(i,[])}
        team=[]
        for p in raw["team"]:
            k,x,y,seg,_=changed.get(p[0],p)
            team.append([k,x,y,2 if k in changed else 1,seg])
        for k,x,y,seg,_ in camera[t]+extra.get("team",[]):
            if len(team)<11 and all(p[0]!=k for p in team):
                team.append([k,x,y,2,seg])
        other=[[k,x,y,state,k] for state,rows in ((1,raw["other"]),(2,extra.get("other",[])))
               for x,y,k in rows]
        correction=m["ball_conflicts"].get(i)
        ball=correction or raw["ball"] or extra.get("ball")
        if i in m["withheld_ball_jumps"]:
            ball=None
        frames.append(dict(live=t in live,cut=t in cuts,team=team,other=other,
            ball=[*ball[:2],1 if raw["ball"] and not correction else 2] if ball else None,
            stop=t in stops,control=states.get(t,"unknown")))
    slots=[s for s in tr["slots"] if s["symbol"]>0]
    roster={r["uid"] for r in d["players"] if r["side"]==tr["side"] and r.get("uid")}
    votes=Counter(s.get("uid") for s in slots)
    identities=[]
    for s in slots:
        uid=s.get("uid")
        candidate=uid if uid in roster and votes[uid]==1 and s.get("exact_reads",0)>=2 else None
        identities.append(dict(symbol=s["symbol"],role=s["role"],candidate=candidate,
                           lobby_times=s.get("exact_times",[]),confirmed=None))
    episodes=[]
    for e in d["exchange_review"]["episodes"]:
        a,b=e["first"],e["last"]
        approaches=[{k:r[k] for k in ("track_id","kind","collection")}
                    for r in d["exchange_review"]["approaches"]
                    if r["last"]==a and (r.get("collection") or {}).get("samples",[None])[0]==b]
        span=e.get("prior_span")
        prior=d["control"]["spans"][span] if span is not None else {}
        marker=prior.get("marker") or {}
        previous=f'{e["previous_team"]} · track {marker["track"]}' if marker.get("track") is not None else e["previous_team"]
        pressure=", ".join(f'{r["track_id"]} {r["kind"]}' for r in approaches) or "Unknown"
        collectors={r["collection"].get("control_track") for r in approaches} - {None}
        collector=e["team"]+(" · track "+str(next(iter(collectors))) if len(collectors)==1 else "")
        rows=[["Previous control",a,previous],["Pressure candidates",a,pressure],
              ["Intervention",a,"Unknown"],["Collection",b,collector if e.get("second_contact") else "Unconfirmed"],
              ["Emergency cover",b,"Unknown"],["Cause of loss",a,"Unknown"]]
        episodes.append(dict({k:e.get(k) for k in ("first","last","team","previous_team","second_contact",
            "status","context","reason","source")},approaches=approaches,rows=rows))
    result=dict(id=d["match_id"],key=key,roles={str(s["symbol"]):s["role"] for s in slots},
        identities=identities,frames=frames,start=tr["start"],fps=tr["fps"],vod=d["vod"],
        title=" vs ".join(d["clubs"]),episodes=episodes,analysis_eligible=False,schema=2,
        side=tr["side"],clubs=d["clubs"])
    result["queue"]=gaps(result,d.get("camera",{}).get("radar_resets",[]))
    return result


def gaps(data,resets):
    frames=data["frames"]
    queue=[]
    for symbol,role in data["roles"].items():
        start=None
        for i,f in enumerate(frames+[dict(live=False,cut=True)]):
            absent=f["live"] and all(p[0]!=int(symbol) for p in f["team"])
            if start is not None and (not absent or f["cut"]):
                boundary=not start or frames[start]["cut"] or not frames[start-1]["live"] or not f["live"] or f["cut"]
                reset=any(r["first"]<i and r["return_frame"]>start for r in resets)
                kind="Team reset" if reset else "Play boundary" if boundary else "Brief loss" if i-start<=data["fps"] else "Long loss"
                queue.append(dict(role=role,first=start,last=i-1,category=kind,repeated=0,
                                  alone=sum(len(r["team"])==10 for r in frames[start:i])))
                start=None
            if absent and start is None:
                start=i
    return sorted(queue,key=lambda g:(-g["alone"],g["first"],g["role"]))


def disagreements(data,peaks):
    # Compare raw points with a sustained, unique run on the other flank.
    # A conflict is a review request only. Never move a saved observation.
    frames=data["frames"]
    issues=[]
    for t,f in enumerate(frames):
        if not f["live"]:
            continue
        for k,x,y,state,_ in f["team"]:
            if state!=1:
                continue
            for step in (1,-1):
                if not 0<=t+step*3<len(frames):
                    continue
                if any(p[0]==k and p[3]==1 for p in frames[t+step]["team"]):
                    continue
                # Require the chain to end on a raw sighting of this slot.
                returns=[p[1:3] for p in frames[t+3*step]["team"] if p[0]==k and p[3]==1]
                if len(returns)!=1:
                    continue
                paths=[[]]
                for j in range(1,4):
                    i=t+j*step
                    if not frames[i]["live"] or frames[max(i,i-step)]["cut"]:
                        break
                    pts=[(u,v) for u,v,q,total,label,_,other in peaks[i,k-4].tolist()
                         if q>=135 and label==k and total>=other]
                    paths=[path+[pt] for path in paths for pt in pts
                           if not path or distance(path[-1],pt)<=2.05]
                    if not paths:
                        break
                starts={path[0] for path in paths if len(path)==3 and distance(path[-1],returns[0])<=1.35}
                if len(starts)==1 and distance((x,y),next(iter(starts)))>3.1:
                    delta=round(distance((x,y),next(iter(starts))),2)
                    msg=f'{data["roles"][str(k)]} · {delta} m from adjacent colour peak'
                    f.setdefault("warnings",[]).append(msg)
                    issues.append(dict(first=t,last=t,source="conflict",reason=msg,status="unresolved",
                        context="Colour disagreement",previous_team="Raw marker",team="Candidate",
                        rows=[["Disputed anchor",t,msg],["Adjacent peak",t+step,"Same radar, no identity proof"]]))
    return issues


def encode(data):
    return json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(",",":")).replace("<","\\u003c").encode()


def publish(folder,data):
    if data["analysis_eligible"] or data["schema"]!=2 or data["fps"]!=6:
        raise ValueError("Invalid review contract")
    for f in data["frames"]:
        for side in ("team","other"):
            pts=f[side]
            if len({p[0] for p in pts})!=len(pts) or len(pts)>11:
                raise ValueError("Ambiguous frame")
    payload=encode(data)
    html=Path(__file__).with_name("shadow_review.html").read_bytes().replace(b"__DATA__",payload)
    for name,content in (("timeline.json",payload),("index.html",html)):
        with (folder/name).open("xb") as out:
            out.write(content)
    manifest=dict(fixture=data["id"],revision=hashlib.sha256(payload).hexdigest(),
                  crc=zlib.crc32(payload),frames=len(data["frames"]),analysis_eligible=False)
    with (folder/"manifest.json").open("xb") as out:
        out.write(encode(manifest))
    return manifest


def activate(root,folder):
    """Activate a fully written revision in the isolated review library only."""
    m=json.loads((folder/"manifest.json").read_bytes())
    payload=(folder/"timeline.json").read_bytes()
    d=json.loads(payload)
    if (hashlib.sha256(payload).hexdigest()!=m["revision"] or m["fixture"]!=d["id"]
            or d["analysis_eligible"] or len(d["frames"])!=m["frames"] or not (folder/"index.html").is_file()):
        raise ValueError("Incomplete review")
    db=sqlite3.connect(root/"review-library.sqlite")
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS revisions(id INTEGER,rev TEXT,path TEXT,PRIMARY KEY(id,rev))")
            db.execute("CREATE TABLE IF NOT EXISTS active(id INTEGER PRIMARY KEY, rev TEXT)")
            db.execute("INSERT OR REPLACE INTO revisions VALUES(?,?,?)",(d["id"],m["revision"],str(folder.relative_to(root))))
            db.execute("INSERT OR REPLACE INTO active VALUES(?,?)",(d["id"],m["revision"]))
    finally:
        db.close()
    return m["revision"]
