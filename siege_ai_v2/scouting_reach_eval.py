"""Audit previously fixed reach envelopes on stable fragments of pinned replays."""
import argparse
import json
from pathlib import Path
import numpy as np
from .recovery_benchmark import sources,read
from .scouting_control import spans
from .scouting_identity import fragments
from .scouting_pitch import Pitch,LEAD,HORIZONS,COMPACT,EXPANDED
from .scout_evidence import goal_aftermath


def evaluate(frames):
    states=dict(states=[[a,b,"unknown"] for a,b in spans(frames,goal_aftermath(frames))])
    pitch=Pitch(frames,states,fragments(frames))
    result=[]
    for lag in (1,2,3,4,5,6,9,12,15,18):
        dt=lag/6
        valid=(pitch.track[lag:]==pitch.track[:-lag])&pitch.speed_ok[:-lag]
        valid&=pitch.direct[:-lag]&pitch.direct[lag:]
        a,k=np.where(valid)
        if not len(a):continue
        v=pitch.velocity[a,k]
        move=pitch.xy[a+lag,k]-pitch.xy[a,k]
        lead=float(np.interp(dt,HORIZONS,LEAD))
        residual=np.linalg.norm(move-v*lead,axis=1)
        low=float(np.interp(dt,HORIZONS,COMPACT))
        high=float(np.interp(dt,HORIZONS,EXPANDED))
        result.append(dict(ticks=lag,samples=len(a),lead=lead,
            compact=round(float(np.mean(residual<=low)),4),
            expanded=round(float(np.mean(residual<=high)),4),
            stationary_median=round(float(np.median(np.linalg.norm(move,axis=1))),3),
            predicted_median=round(float(np.median(residual)),3),
            q70_q95=np.percentile(residual,[70,95]).round(3).tolist()))
    return result


def audit(paths):
    for path in paths:
        d,rev=read(path)
        yield dict(fixture=d["id"],revision=rev,development=d["id"] in (1654178,1654168),
                   values=evaluate(d["frames"]))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    arg=p.parse_args()
    arg.out.write_text(json.dumps(list(audit(sources())),indent=2,allow_nan=False),encoding="utf8")
