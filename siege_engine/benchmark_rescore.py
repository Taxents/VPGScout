"""Replay a completed mixed queue from its checksummed numerical observations.

The original database is only opened for reading. Work is attributed to the
original job, so two separate source windows on a fixture stay distinguishable.
These diagnostics measure changes in support, never ground-truth accuracy.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits

from . import analysis
from .benchmark_sources import LAB
from .scouting.run import ALGORITHM
from .store import connect, context, digest
from .tracking.revision import algorithm
from .tracking.corner_audit import mask as missing_kicker
from .tracking.timeline import CAMERA_OK, Timeline, checksum
from .vision.observations import Observations


def single(root, name):
    child = root / name
    if not name or Path(name).name != name or child.resolve().parent != root or child.is_symlink():
        raise ValueError("Expected a single private path component")
    return child


def inventory(rows, inputs):
    jobs = {r["id"]:r for r in rows}
    keys = [r["job"] for r in inputs]
    if (len(jobs) != len(rows) or len(keys) != len(set(keys)) or not keys
            or set(keys) != {i for i,r in jobs.items() if "quality" in r}
            or any(r["mid"] == 1658021 for r in rows)
            or any(jobs[r["job"]]["mid"] != r["mid"] for r in inputs)):
        raise ValueError("Expected one cached observation per completed analysis")
    return jobs


def checked(c, root, entry, row):
    mid, uid = entry["mid"], entry["job"]
    folder = single(root, "measurements")
    path = single(folder,entry["name"])
    if path.suffix != ".npz" or checksum(path) != entry["sha256"]:
        raise ValueError("Unverified cached observations")
    ctx = context(c,mid)
    record = c.execute("""SELECT j.state,j.spec_json,j.source_key,r.source_key,r.source_type,
                           r.source_revision,r.roster_sha,r.report_key,r.timeline_path,r.timeline_sha
                        FROM studio_video_jobs j JOIN match_video_runs r
                        ON r.match_id=j.match_id AND r.source_type=j.source_type
                        WHERE j.match_id=? AND j.id=? AND r.revision_sha=?""",
                       (mid,uid,row["revision"])).fetchone()
    if not record:
        raise ValueError("Completion has no audited analysis")
    state, data, key, src, kind, sha, roster, report, relative, old_sha = record
    spec = json.loads(data)
    if (state!=row["state"] or digest(spec)!=key or spec["mid"]!=mid or entry["media"]!=sha
            or not ctx["sha"]==roster==entry["roster"]==spec["roster_sha"]):
        raise ValueError("Original job, roster or source does not match")
    obs = Observations.load(path)
    m = obs.meta
    if (m["match_id"]!=mid or m["clock"]!="presentation" or
            kind=="twitch_vod" and (m["vod"]!=src or src!=spec["vod"] or src!=row["recording"])):
        raise ValueError("Recording metadata changed")
    if "segments" not in m:
        actual = c.execute("""SELECT timebase_num,timebase_den,start_pts,end_pts
                               FROM vod_match_segments WHERE source_key=? AND match_id=?
                               AND source_type=? AND source_sha=?""",(src,mid,kind,sha)).fetchone()
        if actual != (*m["timebase"],m["origin_pts"],m["end_pts"]):
            raise ValueError("Video segment does not match the cached clock")
    elif kind!="local_file" or src!="pair:"+sha or not spec.get("second"):
        raise ValueError("Unverified paired recording")
    original = (root/"data"/relative).resolve(strict=True)
    if not original.is_relative_to(root/"data/timelines"):
        raise ValueError("Unexpected prior timeline")
    previous = Timeline.load(original,old_sha)
    if previous.summary()!=row["quality"]:
        raise ValueError("Recorded quality does not match source timeline")
    return ctx, obs, (kind,src,sha,report), previous


def event_counts(run):
    roles = {p[2]:p[4] for p in run.participants}
    events = {e[0]:(e[8],e[9]) for e in run.events}
    typed = Counter(k for k,y in events.values())
    resolved = Counter(k for k,y in events.values() if y in ("success","failure"))
    keepers, accounts, actors = set(),set(),set()
    for key,uid,duty,*_ in run.credits:
        k,y = events[key]
        accounts.add(uid)
        if duty=="actor" and y in ("success","failure"):
            actors.add(key)
            # The projection calls a keeper's pass an outlet. A keeper
            # duty on a goal is a shot faced, never an actual save.
            if roles[uid]=="GK" and k in ("claim","sweep","save","pass"):
                keepers.add(uid)
    return dict(events=dict(typed), resolved=dict(resolved), actors=len(actors),
                actor_duels=sum(events[k][0]=="duel" for k in actors),
                credited_accounts=len(accounts), keeper_actors=len(keepers), credits=len(run.credits))


def compare(prior, now):
    if (not np.array_equal(prior.pts,now.pts)
            or any(prior.meta.get(k)!=now.meta.get(k)
                   for k in ("match_id","timebase","origin_pts","start_us","vod"))):
        raise AssertionError("Reconstruction changed time or source")
    live = prior.live
    full = now.live & now.supported.all(1) & ~missing_kicker(now)
    old = live & prior.supported.all(1) & ~missing_kicker(prior)
    return dict(frozen_live=int(live.sum()), lost_live=int((live&~now.live).sum()),
                added_live=int((~live&now.live).sum()), prior=int(old.sum()),
                retained=int((old&full).sum()), gained=int((live&~old&full).sum()),
                lost=int((old&~full).sum()), frozen_supported=int((live&full).sum()))


def replay(name, source, *, lab=LAB):
    lab = lab.resolve(strict=True)
    root, dest = single(lab,source), single(lab,name)
    inputs = json.loads(single(single(root,"measurements"),"inputs.json").read_bytes())
    rows = [json.loads(s) for s in single(root,"jobs.jsonl").read_text(encoding="utf-8").splitlines()]
    receipt = json.loads(single(root,"result.json").read_bytes())
    jobs = inventory(rows,inputs)
    if receipt["jobs"]!=len(jobs) or receipt["analysed"]!=len(inputs):
        raise ValueError("Incomplete trial")
    dest.mkdir()
    analysis.initialize(None)
    version = algorithm()
    totals = defaultdict(Counter)
    issues = Counter()
    details = []
    db = single(single(root,"data"),"vpg_intelligence.sqlite")
    with closing(connect(db,read_only=True)) as c, (dest/"jobs.jsonl").open("x", encoding="utf-8") as log:
        for entry in inputs:
            row = jobs[entry["job"]]
            ctx, obs, params, before = checked(c,root,entry,row)
            run,report = analysis.reconstruct(dest,ctx,obs,*params)
            path = dest/run.header[15]
            track = Timeline.load(path,run.header[16])
            stats = track.summary()
            size = path.stat().st_size
            if (stats!=report["quality"] or stats["player_jumps"] or stats["ball_jumps"]
                    or size>3.5*(1<<20) or run.published and row["cohort"] in ("score_check","local_half")):
                raise AssertionError(f"Regression on job {entry['job']}")
            delta = compare(before,track)
            stages = row["stages"]
            media = dict(layout=obs.meta.get("layout"),model=obs.meta.get("model"),
                         resolution=[obs.meta.get("width"),obs.meta.get("height")],rate=stages.get("rate"))
            counts = event_counts(run)
            direct = track.direct[track.live]
            coverage = dict(poses=int((track.live&((track.flags&CAMERA_OK)!=0)).sum()),
                            direct_foot=int(direct[:,:22].sum()),direct_ball=int(direct[:,22].sum()))
            stage = report["solver_stages"]
            measures = dict(jobs=1, eligible=int(run.published), bytes=size,
                            solves=stage["tracking_s"]+stage["recognition_s"], seconds=report["solve_sec"],
                            **{k:v for k,v in stats.items() if k not in ("longest","match_id")},
                            **coverage, **delta, **{k:v for k,v in counts.items() if isinstance(v,int)},
                            attempts=counts["resolved"].get("shot",0))
            for group in ("all",row["cohort"],"layout:"+str(media["layout"]),"model:"+str(media["model"])):
                totals[group].update(measures)
            issues.update(report["issues"])
            result = dict(**entry,cohort=row["cohort"],source_revision=row["revision"],revision=run.revision,
                          timeline=run.header[15],timeline_sha=run.header[16],bytes=size,eligible=run.published,
                          media_info=media,delta=delta,coverage=coverage,events=counts,**report)
            print(json.dumps(result),file=log,flush=True)
            print(entry["job"],run.mid,stats["supported"],stats["live"],report["issues"],flush=True)
            details.append(result)
    algorithm.cache_clear()
    if version!=algorithm():
        raise ValueError("Tracking code changed during trial")
    result = dict(source=source,inputs_sha=checksum(root/"measurements/inputs.json"),tracking=version,
                  algorithm=ALGORITHM,groups={k:dict(v) for k,v in totals.items()},issues=dict(issues),
                  unanalysed=[{k:r[k] for k in ("mid","id","state","cohort")} for r in rows if "quality" not in r],
                  cohort=details)
    (dest/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(dict(totals["all"])),flush=True)
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",required=True)
    cli.add_argument("--name",required=True)
    with threadpool_limits(limits=1):
        replay(**vars(cli.parse_args()))
