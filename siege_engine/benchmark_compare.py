"""Paired CPU re-evaluation of complete, re-captured queue jobs on identical clocks.

Read both measurements, bind to the original job, recording and roster, solve
with the same code, then compare on the original live denominator. No publication.
"""
from argparse import ArgumentParser
from contextlib import closing
import json

import numpy as np
from threadpoolctl import threadpool_limits

from . import analysis
from .benchmark_rescore import LAB,checked,compare,event_counts,inventory,single
from .benchmark_video import compare as changed_rows
from .store import connect
from .tracking.revision import algorithm
from .tracking.timeline import CAMERA_OK,Timeline,checksum
from .vision.observations import Observations


def _solve(directory,ctx,o,params):
    directory.mkdir()
    run,audit=analysis.reconstruct(directory,ctx,o,*params)
    path=directory/run.header[15]
    track=Timeline.load(path,run.header[16])
    stats=track.summary()
    if stats!=audit["quality"] or stats["player_jumps"] or stats["ball_jumps"]:
        raise AssertionError("Motion or serialization regression")
    return track,dict(layout=o.meta.get("layout"),reader=o.meta.get("radar_reader"),
                      measurements_revision=run.revision,timeline=run.header[15],
                      timeline_sha=run.header[16],size=path.stat().st_size,
                      direct_players=int(track.direct[:,:22].sum()),direct_ball=int(track.direct[:,22].sum()),
                      cameras=int((track.live&((track.flags&CAMERA_OK)!=0)).sum()),
                      reads=len(o.reads),eligible=run.published,events=event_counts(run),**audit)


def _input(base,meta,identity,ctx,prior):
    if (meta["match"]!=identity["mid"] or meta["job"]!=identity["job"] or
            meta["roster_sha"]!=ctx["sha"] or meta["source"]!=identity["media"]
            or meta["vod"]!=prior.meta["vod"] or len(meta["runs"])!=1):
        raise ValueError("Source, match, roster or extraction changed")
    path=single(base,f"{identity['mid']}-0.npz")
    sha=checksum(path)
    ref=meta["runs"][0]
    if "measurements_sha" in ref and ref["measurements_sha"]!=sha:
        raise ValueError("Capture checksum changed")
    case=Observations.load(path)
    changes=changed_rows(case,prior)
    # Older result files predate the optional side banks. Preserve their
    # exact required measurements and compare every additional recorded key.
    if "motion" not in ref["changed_rows"] and "edge_ball" not in ref["changed_rows"]:
        changes.pop("motion",None)
        changes.pop("edge_ball",None)
    if (not np.array_equal(prior.pts,case.pts)
            or any(case.meta.get(k)!=prior.meta.get(k) for k in (
                "match_id","timebase","clock","origin_pts","end_pts","start_us","vod","width","height"))
            or len(case.live)!=len(prior.live) or changes!=ref["changed_rows"]):
        raise ValueError("Clock, detector or reference mismatch")
    return case,sha


def run(name,captures,*,lab=LAB):
    lab=lab.resolve(strict=True)
    dest=single(lab,name)
    dest.mkdir()
    analysis.initialize(None)
    version=algorithm()
    records=[]
    for requested in captures:
        base=single(lab,requested)
        details=json.loads(single(base,"result.json").read_bytes())
        root=single(lab,details["source_queue"])
        rows=[json.loads(line) for line in (root/"jobs.jsonl").read_text(encoding="utf-8").splitlines()]
        entries=json.loads((root/"measurements/inputs.json").read_bytes())
        jobs=inventory(rows,entries)
        job=details["job"]
        entry=next(r for r in entries if r["job"]==job)
        with closing(connect(root/"data/vpg_intelligence.sqlite",read_only=True)) as db:
            ctx,prior,params,_=checked(db,root,entry,jobs[job])
        case,sha=_input(base,details,entry,ctx,prior)
        row=single(dest,requested)
        row.mkdir()
        a,old=_solve(row/"before",ctx,prior,params)
        b,new=_solve(row/"after",ctx,case,params)
        delta=compare(a,b)
        evidence=dict(capture=requested,source=details["source_queue"],measurements_sha=sha,
                      **entry,before=old,after=new,overlap=delta,
                      detector_changes=changed_rows(case,prior))
        records.append(evidence)
        (row/"metrics.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
        print(entry["mid"],job,old["layout"],new["layout"],new["reader"],
              "poses",old["cameras"],new["cameras"],"direct",old["quality"]["direct"],new["quality"]["direct"],
              "joint",delta["prior"],delta["frozen_supported"],delta["frozen_live"],
              "lost-live",delta["lost_live"],"added-live",delta["added_live"],new["issues"],flush=True)
    algorithm.cache_clear()
    if version!=algorithm():
        raise ValueError("Tracking code changed during trial")
    result=dict(tracking=version,records=records)
    (dest/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--captures",nargs="+",required=True)
    with threadpool_limits(limits=1):
        run(**vars(cli.parse_args()))
