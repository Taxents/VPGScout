"""Bind a frozen fixture, named evidence and timeline to a reproducible revision."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import re
import time
import numpy as np

from siege_ai_v2.scouting_matchups import role_jobs
from siege_ai_v2.scouting_focus import TITLES
from siege_engine import __version__
from siege_engine.store import canonical, digest
from siege_engine.tracking.timeline import Timeline, checksum, from_legacy
from siege_engine.vpg.taxonomy import norm_pos_group

from .archive_exposure import archived_cues
from .attribution import Attribution
from .events import Analyse, SUCCESS
from .value import label_possessions, samples

ALGORITHM = "clubs-3.17"
HEX = re.compile("[0-9a-f]{64}")


@dataclass
class Run:
    header: tuple
    participants: list
    events: list
    credits: list

    @property
    def mid(self):
        return self.header[0]

    @property
    def revision(self):
        return self.header[1]

    @property
    def published(self):
        return self.header[-2]=="PUBLISHED"


def lineup(ctx,orientation):
    if orientation not in (0,1):
        raise ValueError("No verified team orientation")
    people=[dict(uid=r[0],club=r[2],position=r[4],position_idx=r[5],team_formation=r[6])
            for r in ctx["roster"]]
    jobs=role_jobs(people)
    roster={}
    for p in people:
        uid=p["uid"]
        role=norm_pos_group(p["position"])
        if not role:
            raise ValueError("Unknown position in the fixture")
        roster[uid]=dict(side=ctx["teams"].index(p["club"])^orientation,
                         role=role,job=jobs.get(uid,role))
    return roster


def plain(obj):
    if isinstance(obj,dict):
        return {k:plain(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):
        return [plain(v) for v in obj]
    return obj.item() if isinstance(obj,np.generic) else obj


def major(e,roster):
    """Only direct and independently supported decisive moments qualify."""
    actor=e.credits.get("actor")
    if (actor is None or actor.tier!=1 or actor.confidence<.8 or actor.count<2
            or e.outcome!=SUCCESS):
        return None
    if e.kind=="shot" and e.reason=="score_change" and e.data.get("origin"):
        x,y=e.data["origin"]
        if x<88.5 or abs(y-34)>20.16:
            return "outside"
        if x>94 and abs(y-34)>12:
            return "angle"
    if e.kind=="duel" and e.data.get("last_defender") and roster[actor.uid]["role"] in ("CB","FB","WB"):
        return "last"
    if e.kind=="save" and e.data.get("isolated") and roster[actor.uid]["role"]=="GK":
        return "save"


def reconcile_finishes(ctx,events):
    """Use a complete provider result only as a veto, never to invent a name."""
    rejected=0
    by_id={row[0]:row for row in ctx["roster"]}
    complete=set()
    for i,club in enumerate(ctx["teams"]):
        side=[row for row in ctx["roster"] if row[2]==club]
        # All goals must already be accounted for. A missing grade is not
        # evidence that a player had no shot, assist or goal.
        if len(side)==11 and sum((row[7] or 0) for row in side)==ctx["score"][i]:
            complete.add(club)
    assigned=defaultdict(list)
    for event in events:
        if event.kind=="shot" and event.outcome==SUCCESS:
            for duty in ("actor","provider"):
                if duty in event.credits:
                    assigned[event.credits[duty].uid,duty].append(event)
    for (uid,duty),rows in assigned.items():
        p=by_id[uid]
        count=p[7 if duty=="actor" else 8]
        if (p[2] not in complete or len(p)<13 or not p[12] or count is None or count>=len(rows)):
            continue
        # An aggregate conflict cannot tell us which of two actions was right.
        # Withhold the disputed duty on both. Leave the team score intact.
        for event in rows:
            event.credits.pop(duty)
            event.data[duty+"_conflict"]="reported_total"
            rejected+=1
    return rejected


def compile_run(root,ctx,track,*,source,source_type,source_revision,report_key,
                orientation,cues,finishes=(),historic=None,observations=None,clocks=None,
                status="REVIEW",elapsed=0.,diagnostics=None,blocked=(),archive_trace=None,
                keeper_distributions=False):
    begin=time.monotonic()
    mid=ctx["mid"]
    if track.meta["match_id"]!=mid:
        raise ValueError("Timeline belongs to another fixture")
    track.validate()
    metrics=track.summary()
    if status=="PUBLISHED" and (metrics["player_jumps"] or metrics["ball_jumps"] or not metrics["live"]):
        raise ValueError("Motion gate failed")
    if status=="PUBLISHED" and orientation not in (0,1):
        raise ValueError("Cannot publish an unbound team")
    roster=lineup(ctx,orientation) if orientation in (0,1) else {}
    for uid in blocked:
        if uid in roster:
            roster[uid]["withheld"]=True
    # Keep the complete, hash-bound timeline for audit. Goal-end symbols
    # disputed for sporting decisions may not change possession or rewards.
    measured=track.analysis_view()
    identity=Attribution(measured,roster,cues)
    analysis=Analyse(measured,identity,historic=historic,finishes=finishes,orientation=orientation,
                     observations=observations,archive_trace=archive_trace,score=ctx["score"])
    events=analysis.build()
    conflicts=reconcile_finishes(ctx,events)
    label_possessions(events,analysis.groups,measured)
    rules=ALGORITHM
    if keeper_distributions:
        from .keeper_distributions import REVISION,attach
        rules=f"{ALGORITHM}+{REVISION}"
        distribution=attach(measured,analysis.obs,identity,events)
    if clocks is None:
        clocks={}
        for s in analysis.spells:
            if s.clock is not None:
                for tick in range(s.first,s.last+1):
                    clocks[tick]=s.clock
    evidence=dict(quality=metrics,training=samples(events),orientation=orientation,teams=ctx["teams"],
                  score=ctx["score"],start_us=track.meta.get("start_us",0),algorithm=rules,
                  refused=dict(identity.refused),result_conflicts=conflicts,diagnostics=diagnostics or {},
                  possession=analysis.path.summary(),
                  impulses=dict(observed=len(analysis.pivots),grounded=len(analysis.impulses)),
                  arrivals=dict(verified=sum(1 for m in analysis.arrivals if m.verified),
                                optical=len(analysis.bearings),registered=sum(m.registered for m in analysis.bearings),
                                team_attempts=len(analysis.team_attempts),
                                threats=len(analysis.threats),boots=sum(m.boot is not None for m in analysis.threats),
                                unconfirmed=sum(1 for m in analysis.arrivals if not m.verified)))
    if keeper_distributions:
        evidence["keeper_distributions"]=distribution
    info=plain(evidence)
    offsets=(np.rint(track.time*1e6).astype("int64")+int(track.meta.get("start_us",0)))
    staged=[]
    for e in events:
        if not 0<=e.start<=e.end<len(offsets):
            raise ValueError("Event outside the source range")
        body=dict(e.data,slot=e.slot)
        if (clip:=major(e,roster)):
            body["major"]=clip
        team=e.side if e.side is not None else e.data.get("side")
        side=(team^orientation) if team is not None and orientation in (0,1) else None
        clock=clocks.get(e.start)
        event=(e.start,e.end,int(offsets[e.start]),int(clock) if clock is not None else None,side,
               e.kind,e.outcome,e.reason,canonical(plain(body)))
        credits=[]
        for duty,cr in sorted(e.credits.items()):
            if roster[cr.uid]["side"]!=cr.slot//11 or cr.tier not in (1,2):
                raise ValueError("Cross-team or unverified credit")
            credits.append((cr.uid,duty,cr.slot,cr.tier,cr.confidence,cr.tick,cr.kind,canonical(plain(cr.proof()))))
        staged.append((event,plain(credits)))
    raw=[(uid,row["side"]^orientation,row["role"],row["job"],int(identity.by_uid[uid]))
         for uid,row in sorted(roster.items())]
    # The output hash binds the track, participant evidence and model rules.
    # This also makes redelivery of the same offline job idempotent.
    arrays=track.arrays()
    stamp=sha256()
    for name,value in sorted(arrays.items()):
        stamp.update(name.encode())
        stamp.update(value.tobytes())
    rev=digest([rules,source,source_type,source_revision,report_key,ctx["sha"],orientation,
                stamp.hexdigest(),raw,staged,status])
    relative=Path("timelines")/str(mid)/(rev+".npz")
    file_sha=track.save(Path(root)/relative)
    actions,attributed=[],[]
    for number,(event,credits) in enumerate(staged):
        key=sha256(f"{mid}/{rev}/{number}".encode()).hexdigest()[:32]
        actions.append((key,mid,rev,*event))
        attributed.extend((key,*cr) for cr in credits)
    header=(mid,rev,source,source_type,source_revision,ctx["sha"],report_key,__version__,
            ctx["league"],ctx["season"],ctx["date"],metrics["live"],metrics["supported"],metrics["direct"],
            metrics["longest"],relative.as_posix(),file_sha,round(elapsed+time.monotonic()-begin,4),status,
            canonical(info))
    return Run(header,[(mid,rev,*p) for p in raw],actions,attributed)


@dataclass
class ArchiveEvidence:
    record: dict
    summary: dict
    data: dict
    track: Timeline
    roster: dict
    cues: list
    diagnostic: dict


def read_archive(ctx,folder):
    """Authenticate private v2 evidence without executing the report or modifying it."""
    p=Path(folder)
    mid=ctx["mid"]
    record=json.loads((p/"refresh.json").read_bytes())
    if (record.get("staging_only") or mid!=record["fixture"] or not HEX.fullmatch(record["key"])
            or not HEX.fullmatch(record["revision"])):
        raise ValueError("Stale or incomplete report")
    def verified(name):
        blob=(p/name).read_bytes()
        if sha256(blob).hexdigest()!=record["files"][name]:
            raise ValueError(f"{mid} {name} has changed")
        return blob
    summary=json.loads(verified("insights.json"))
    page=verified("index.html").decode("utf-8")
    marker="const data="
    start=page.index(marker)+len(marker)
    d,_=json.JSONDecoder().raw_decode(page,start)
    del page
    if (d["id"]!=mid or summary["fixture"]!=mid or summary.get("publication") is not False
            or not d["revision"]==summary["revision"]==record["revision"]
            or d["fps"]!=6 or summary["fps"]!=6 or str(d["vod"])!=str(summary["vod"])
            or d["start"]!=summary["start"] or summary["date"]!=ctx["date"]
            or tuple(club["name"] for club in summary["clubs"])!=tuple(ctx["teams"])
            or tuple(summary["score"])!=tuple(ctx["score"])
            or summary["orientation"] not in (0,1)):
        raise ValueError(f"{mid} report and fixture disagree")
    roster={(p[0],p[2],p[4]) for p in ctx["roster"]}
    if (len(summary["players"])!=22 or len(d["players"])!=22
            or roster!={(int(u),ctx["teams"][p["side"]],p["role"]) for u,p in summary["players"].items()}
            or roster!={(p["uid"],p["club"],p["position"]) for p in d["players"]}):
        raise ValueError(f"{mid} participant roster changed")
    track=from_legacy(d)
    if track.summary()["live"]!=summary["live"]:
        raise ValueError("Live mask differs from the verified report")
    people=lineup(ctx,summary["orientation"])
    withdrawn={int(u) for u,user in summary["players"].items() if user.get("withdrawn")}
    withdrawn.update(int(uid) for uid in (d.get("nameplates") or {}).get("withdrawn", ()))
    for uid in withdrawn:
        if uid in people:
            people[uid]["withheld"]=True
    cues,diagnostic=archived_cues(p,ctx,d,track,people,summary)
    return ArchiveEvidence(record,summary,d,track,people,cues,diagnostic)


def archived(root,ctx,folder,*,sensor_root=None):
    begin=time.monotonic()
    archive=read_archive(ctx,folder)
    record,summary,d,track=archive.record,archive.summary,archive.data,archive.track
    blocked=[u for u,user in archive.roster.items() if user.get("withheld")]
    trace=None
    motion=dict(status="not_requested")
    if sensor_root is not None:
        from .archive_motion import optional
        trace,motion=optional(sensor_root,record["revision"],track,d,peaks=True)
    return compile_run(root,ctx,track,source=str(summary["vod"]),source_type="twitch_vod",
                       source_revision=record["revision"],report_key=record["key"],
                       orientation=summary["orientation"],cues=archive.cues,
                       finishes=d["tactics"].get("finishes",()),historic=d.get("control"),
                       status="PUBLISHED",elapsed=time.monotonic()-begin,blocked=blocked,archive_trace=trace,
                       diagnostics={"origin":"archived","receipt":record["files"]["index.html"],
                                    "identity":archive.diagnostic,"motion":motion})
