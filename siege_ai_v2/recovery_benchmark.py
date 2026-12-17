"""Paired, source-pinned development diagnostics. A coverage gain is not validation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import numpy as np
from .scouting_audit import DB,ROOT,TRIALS
from .scouting_actions import DIRECT,SIDES,decode
from .scout_evidence import goal_aftermath,tracking_quality
from .state_motion import measure
from .scouting_refresh import fresh,digest

LAB=ROOT/"validation"/"recovery-20261214"


def sources(database=DB):
    """Use trial inputs and registered intake revisions. Exclude stale trial exports."""
    from .scouting_report_cache import active_sources
    yield from active_sources(database,TRIALS)


def read(path):
    data=(path/"timeline.json").read_bytes()
    m=json.loads((path/"manifest.json").read_bytes())
    d=json.loads(data)
    if (hashlib.sha256(data).hexdigest()!=m["revision"] or d["id"]!=m["fixture"]
            or m["frames"]!=len(d["frames"]) or d["fps"]!=6 or not d["persistent_slots"]
            or m["analysis_eligible"] or d["analysis_eligible"]):
        raise ValueError("unbound or non-review source")
    return d,m["revision"]


def report(database,mid,revision):
    folder=database.parent/"scouting-evidence"/str(mid)
    record=json.loads((folder/"refresh.json").read_bytes())
    if record["revision"]!=revision or not fresh(folder,record["key"]):
        raise ValueError("inconsistent evidence")
    page=(folder/"index.html").read_text(encoding="utf8")
    data=json.JSONDecoder().raw_decode(page.split("const data=",1)[1])[0]
    if data["id"]!=mid or data["revision"]!=revision:
        raise ValueError("wrong fixture report")
    return data


def series(fs):
    """One row per broadcast tick, independent of how many tracks survived."""
    table=np.full((len(fs),23,3),np.nan)
    for i,f in enumerate(fs):
        if not f["live"]:continue
        if not f.get("ball") or any(len(f[k])!=11 for k in SIDES):
            raise ValueError("incomplete tracking contract")
        table[i]=[p[1:4] for k in SIDES for p in f[k]]+[f["ball"][:3]]
    live=np.asarray([f["live"] for f in fs],bool)
    t=table[live]
    if not np.isfinite(t).all() or not np.isin(t[:,:,2],range(1,8)).all():
        raise ValueError("invalid tracking state")
    return table,live


def classify(fs):
    table,live=series(fs)
    missing=table[:,:,2]==7
    profile=Counter()
    gaps=[]
    for i in np.flatnonzero(live):
        i=int(i)
        f=fs[i]
        n=int(missing[i,:22].sum())
        ball=bool(missing[i,22])
        if not (n or ball):continue
        kind="both" if n and ball else "player" if n else "ball"
        pose="mapped" if f.get("camera_pose") else "unmapped"
        profile[f"{kind}_{pose}"]+=1
        if (not gaps or f.get("cut") or gaps[-1]["end"]!=i or
                (gaps[-1]["kind"],gaps[-1]["pose"])!=(kind,pose)):
            gaps.append(dict(start=i,end=i,kind=kind,pose=pose,missing=0))
        gaps[-1]["end"]+=1
        gaps[-1]["missing"]+=n+int(ball)
    return dict(reasons=profile,missing_by_slot=missing.sum(0).tolist(),
                worst=sorted(gaps,key=lambda r:-r["missing"])[:25])


def spatial_changes(a,b):
    """Compare unordered same-side direct observations, never anonymous slot numbers.

    An unmatched point may reflect source disagreement or a missing measurement.
    No cross-frame identity matching is implied by these per-frame distances.
    """
    from scipy.optimize import linear_sum_assignment
    scale=np.array([105/194,68/106])
    summary={}
    for label,groups in (("players",(slice(0,11),slice(11,22))),("ball",(slice(22,23),))):
        x_direct=np.isin(a[:,:,2],DIRECT)
        y_direct=np.isin(b[:,:,2],DIRECT)
        x_total=y_total=0
        distances=[]
        for side in groups:
            left,right=a[:,side,:2]*scale,b[:,side,:2]*scale
            seen_x,seen_y=x_direct[:,side],y_direct[:,side]
            x_total+=int(seen_x.sum())
            y_total+=int(seen_y.sum())
            cost=np.linalg.norm(left[:,:,None]-right[:,None],axis=3)
            valid=seen_x[:,:,None]&seen_y[:,None]&(cost<=2.)
            for delta in np.where(valid,cost,100.):
                i,j=linear_sum_assignment(delta)
                distances.extend(v for v in delta[i,j] if v<100)
        summary[label]=dict(direct_before=x_total,direct_after=y_total,
            matched_within_2m=len(distances),unmatched_before=x_total-len(distances),
            unmatched_after=y_total-len(distances),
            median_matched_m=round(float(np.median(distances)),3) if distances else None)
    return summary


def paired(before,after,*,changes=False):
    if any(before[k]!=after[k] for k in ("id","vod","start","fps")):
        raise ValueError("cannot compare different broadcasts")
    a,l=series(before["frames"])
    b,m=series(after["frames"])
    cut_changes=[i for i,(f,g) in enumerate(zip(before["frames"],after["frames"],strict=True))
                 if bool(f.get("cut"))!=bool(g.get("cut"))]
    if not changes and (not np.array_equal(l,m) or cut_changes):
        raise ValueError("changed active mask or shot boundaries")
    a,b=a[l],b[l]
    # Keep every original live tick. A dropped tick counts as all positions lost.
    b[~m[l],:,2]=7
    result=dict(additional_live=int((m&~l).sum()),lost_live=int((l&~m).sum()),cut_changes=cut_changes,
                spatial=spatial_changes(a,b))
    for title,idx in (("players",slice(0,22)),("ball",slice(22,23)),("all",slice(0,23))):
        x,y=a[:,idx],b[:,idx]
        old,new=x[:,:,2]!=7,y[:,:,2]!=7
        old_all,new_all=old.all(1),new.all(1)
        delta=new.sum(1)-old.sum(1)
        result[title]=dict(before=int(old_all.sum()),after=int(new_all.sum()),
            gained=int((new_all&~old_all).sum()),lost=int((old_all&~new_all).sum()),
            positions_added=int(delta.clip(min=0).sum()),positions_lost=int((-delta).clip(min=0).sum()))
    return result


def summarize(path,database=DB):
    d,revision=read(path)
    fs=d["frames"]
    actions=decode(fs,goal_aftermath(fs))
    rates=tracking_quality(fs)
    out=dict(fixture=d["id"],vod=d["vod"],start=d["start"],fps=d["fps"],revision=revision,
             quality=rates,motion=measure(fs),gaps=classify(fs),outcomes=actions["outcomes"],
             breaks=actions["breaks"],samples=actions["sample_states"],publication=False)
    file=database.parent/"scouting-evidence"/str(d["id"])/"refresh.json"
    if file.exists() and json.loads(file.read_bytes())["revision"]==revision:
        data=report(database,d["id"],revision)
        if data["quality"]!=rates:
            raise ValueError("report does not describe the active tracks")
        intervals=(data.get("nameplates") or {}).get("intervals",[])
        covered=[s for s in actions["spells"] if any(r["slot"]==s["slot"] and r["start"]<=s["start"]
                                                     and r["end"]>=s["end"] for r in intervals)]
        out["nameplates"]=dict(intervals=len(intervals),participants=len({r["uid"] for r in intervals}),
            player_ticks=sum(r["end"]-r["start"] for r in intervals),covered=len(covered),
            resolved=sum(s["outcome"]!="unresolved" for s in covered))
        out["report"]=digest(file)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("paths",type=Path,nargs="*")
    args=parser.parse_args()
    records=[]
    for path in args.paths or sources():
        record=summarize(path)
        records.append(record)
        print(record["fixture"],record["quality"]["complete"],record["gaps"]["reasons"],record.get("nameplates"))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open("x",encoding="utf8") as file:
        json.dump(records,file,indent=2,allow_nan=False)
