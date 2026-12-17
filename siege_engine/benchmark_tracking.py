"""Reproduce the 18-recording replay and the late field correction regression.

This is a frozen-mask CPU test. It excludes media fetch and inference, and
must not be reported as raw-video throughput or as a test of identity.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import statistics
import time

import numpy as np
from threadpoolctl import threadpool_limits

from .tracking.repair import reconstruct, temporal, measurements
from .tracking.revision import reconstruct as revise
from .tracking.timeline import Timeline
from .vision.observations import Observations

DEFAULT=Path(__file__).resolve().parents[1]/"siege-studio/validation/engine-v3-20261214"


def inputs(folder, mid, record, *, original_db=None):
    filename=f"{mid}.npz"
    x=Timeline.load(folder/"tracks-ref"/filename, record["sha"])
    if x.meta["match_id"]!=mid:
        raise ValueError("Reference and fixture differ")
    if original_db:
        o,r=measurements(original_db,Path(record["path"]),x)
    else:
        d=folder/"dark-measurements"/filename
        o=Observations.load(d if d.is_file() else folder/"measurements"/filename)
        with np.load(folder/"aux"/filename,allow_pickle=False) as archive:
            r=archive["recovery"]
    return x,o,r


def correction(obs,peaks,destination):
    # Disable an actual field detector in 50 frames at the far end of play.
    # No final reference positions are supplied to either solve.
    before=temporal(obs,peaks)
    ident="same-recording-1664573"
    baseline,_=revise(before,ident)
    a=destination/"original.npz"
    saved=Timeline.load(a,baseline.save(a))
    frames=np.rint(np.linspace(2440,2518,50)).astype(int)
    if not np.all((before.bodies[frames,:,3]>.3).any(1)):
        raise ValueError("Expected 50 original field frames")
    before.bodies=before.bodies.copy()
    before.bodies[frames]=0
    candidate,stats=revise(before,ident,previous=saved)
    b=destination/"corrected.npz"
    after=Timeline.load(b,candidate.save(b))
    fields=("pts","flags","source","xy","camera","sigma","z","disputes")
    same={k:bool(np.array_equal(getattr(saved,k)[:2440],getattr(after,k)[:2440],equal_nan=True))
          for k in fields}
    tail={k:bool(np.array_equal(getattr(saved,k)[2519:],getattr(after,k)[2519:],equal_nan=True))
          for k in fields}
    modified=np.any((after.source!=saved.source) | (np.linalg.norm(after.xy-saved.xy,axis=-1)>.001),axis=1)
    report=dict(removed=len(frames),first_change=stats.get("reused"),identical=same,identical_suffix=tail,
                changed_before=int(modified[:2440].sum()),changed_within=int(modified[2440:2519].sum()),changed_after=int(modified[2519:].sum()),
                motion=after.summary())
    print(report,flush=True)
    if (not all(same.values()) or not all(tail.values()) or report["first_change"]!=2440 or report["changed_before"]
            or not report["changed_within"] or report["changed_after"] or report["motion"]["player_jumps"] or report["motion"]["ball_jumps"]):
        raise AssertionError("Correction changed a frozen prefix or failed to exercise the solver")
    return report


def replay(folder,name,*,edit=False,original_db=None):
    folder=folder.resolve(strict=True)
    out=folder/name
    if not name or out.resolve().parent!=folder:
        raise ValueError("Choose a new test directory name")
    out.mkdir(exist_ok=False)
    reference=json.loads((folder/"tracks-ref/index.json").read_bytes())
    if edit:
        _,o,r=inputs(folder,1664573,reference["1664573"],original_db=original_db)
        result=correction(o,r,out)
    else:
        old,total=Counter(),Counter()
        rows=[]
        for key,record in sorted(reference.items()):
            mid=int(key)
            x,o,r=inputs(folder,mid,record,original_db=original_db)
            start=time.monotonic()
            y=reconstruct(x,o,r)
            elapsed=round(time.monotonic()-start,3)
            file=out/f"{mid}.npz"
            digest=y.save(file)
            checked=Timeline.load(file,digest)
            a,b=x.summary(),checked.summary()
            if (not np.array_equal(x.live,checked.live) or not np.array_equal(x.direct,checked.direct)
                    or not np.array_equal(x.xy[x.supported],checked.xy[x.supported])
                    or b["interruptions"]>a["interruptions"] or b["longest"]>a["longest"]
                    or b["supported"]<a["supported"] or b["player_jumps"] or b["ball_jumps"]
                    or file.stat().st_size>3.5*(1<<20)):
                raise AssertionError(f"Regression on {mid}")
            old.update(a)
            total.update(b)
            rows.append(dict(mid=mid,before=a,after=b,seconds=elapsed,bytes=file.stat().st_size,sha=digest))
            print(mid,b["supported"]-a["supported"],b["interruptions"]-a["interruptions"],
                  b["longest"]-a["longest"],elapsed,flush=True)
        if len(rows)!=18 or old["live"]!=95866 or old["supported"]!=85717:
            raise ValueError("The fixed evaluation set has changed")
        for counter in (old,total):
            del counter["match_id"]
        result=dict(before=old,after=total,cohort=rows,mean_seconds=statistics.mean(r["seconds"] for r in rows),
                    support=total["supported"]/total["live"])
        print(total,result["mean_seconds"],result["support"],flush=True)
    (out/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    if not edit and result["support"]<.90:
        raise AssertionError("Below the 90 percent replay target")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path,default=DEFAULT)
    cli.add_argument("--name",required=True)
    cli.add_argument("--correction",action="store_true")
    cli.add_argument("--original-db",type=Path)
    opt=cli.parse_args()
    with threadpool_limits(limits=1):
        replay(opt.folder,opt.name,edit=opt.correction,original_db=opt.original_db)
