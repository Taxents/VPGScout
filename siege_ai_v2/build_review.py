"""Build isolated browser and desktop packages from frozen local observations."""
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter
import json,time
from .baseline import LAB
from .revision import compile_classic, publish, activate, disagreements
from .check_star_identity import page
from .reconstruct import select,clean,register,reconstruct,mask_test,gold,lane_test,assignment


def classic():
    d=compile_classic(page(LAB/"peak-review.html"))
    # Carry forward only experimental review annotations, never their positions.
    old=json.loads((LAB/"review-20261213T124029896212Z/timeline.json").read_bytes())
    if old["key"]!=d["key"]:
        raise ValueError("Mismatched annotations")
    for a,b in zip(d["frames"],old["frames"],strict=True):
        if a["live"] and (a["ball"]!=b["ball"] or any([v[:4] for v in a[k]]!=b[k] for k in ("team","other"))):
            raise ValueError("Viewer parity error")
        if "candidates" in b:
            a["candidates"]=b["candidates"]
    if [(g["role"],g["first"],g["last"],g["category"]) for g in d["queue"]]!=[
            (g["role"],g["first"],g["last"],g["category"]) for g in old["queue"]]:
        raise ValueError("Gap classification differs from viewer")
    for g,b in zip(d["queue"],old["queue"]):
        g["repeated"]=b["repeated"]
    d["peaks_key"]=old["peaks_key"]
    import numpy as np
    with np.load(LAB/"colour-peaks.npz") as pack:
        if str(pack["track_key"])!=d["peaks_key"]:
            raise ValueError("Mismatched peak revision")
        d["issues"]=disagreements(d,pack["values"])
    d["initial"]=next((i for i,e in enumerate(d["episodes"]) if e["first"]==3889 and e["last"]==3899),0)
    return d


def paired():
    from .check_shadow_tracks import inputs
    from .check_full_opponent import source
    s,raw,live,cuts,peer=inputs("noir")
    cuts=set(cuts)
    pair=source()
    periods=[(round((p["start"]-s["start"])*6),round((p["end"]-s["start"])*6)) for p in pair["periods"]]
    primary=[clean(select(row)) for row in raw]
    peer={t:clean(row) for t,row in peer.items()}
    valid,checks=register(primary,peer,live,cuts,periods)
    frames,supports=reconstruct(primary,peer,live,cuts,valid,context=True)
    comparison=Counter()
    spatial=Counter()
    for t,f in enumerate(frames):
        if not live[t]:
            continue
        comparison["tracked_only"]+=all(sum(p[4]=="primary" for p in side)==11 for side in f)
        comparison["with_locations"]+=all(sum(p[4]!="peer" for p in side)==11 for side in f)
        comparison["with_peer"]+=all(len(side)==11 for side in f)
        for side,group in enumerate(f):
            spatial["locations"]+=sum(p[4]=="location" for p in group)
            if t not in valid or t not in peer or len(peer[t][side])<5:
                continue
            # Compare before fusion. Do not count the same opposing marker twice.
            pts=[p for p in group if p[4]!="peer"]
            spatial["checked"]+=sum(p[4]=="location" for p in pts)
            for i,j,_ in assignment(pts,peer[t][side],1.6):
                spatial["near"]+=pts[i][4]=="location"
    ball=gold(raw,frames,live,cuts)
    def group(g):
        return [[k,x,y,3 if source=="peer" else 1,-1 if source=="location" else k] for x,y,k,q,source in g]
    rows=[dict(team=group(a),other=group(b),live=bool(live[t]),cut=t in cuts,
               ball=[*ball[t],1] if ball[t] else None,control="unknown") for t,(a,b) in enumerate(frames)]
    episodes=[]
    for t,side,k,a,b,basis in sorted(supports):
        episodes.append(dict(first=t,last=t,source=basis,reason="Location only",status="anonymous",
            team="Side "+str(side+1),previous_team="Opposing broadcast",context="No identity or possession claim",
            rows=[["Peer observation",t,f"Side {side+1} · fragment {k}"],
                  ["Earlier anchor",a,basis+" · spatial agreement only"],["Later anchor",b,basis+" · spatial agreement only"]]))
    if not episodes:
        raise ValueError("No supported paired passages")
    masks={"lane":lane_test(primary,peer,live,cuts,periods),"basis":Counter(v[-1] for v in supports),
           "spatial":spatial,"all_22":comparison}
    for length in (3,6,12):
        # Repeat registration without the challenge samples.
        blind=[[[],[]] if 6<=i%36<6+length else frame for i,frame in enumerate(primary)]
        accepted,_=register(blind,peer,live,cuts,periods)
        masks[length]=mask_test(primary,peer,live,cuts,accepted,length)
    return dict(schema=2,id=s["match_id"],vod=pair["views"][0]["vod"],start=s["start"],fps=6,
        title="Noir Nexo vs ACG Prolific · Anonymous",roles={},anonymous=True,queue=[],analysis_eligible=False,
        frames=rows,episodes=episodes,anchors=supports,peer_vod=pair["views"][1]["vod"],
        periods=pair["periods"],registration=checks,mask_tests=masks)


def build():
    folder=LAB/datetime.now(timezone.utc).strftime("reconstruction-%Y%m%dT%H%M%S%fZ")
    folder.mkdir()
    print(folder,flush=True)
    stats={}
    for name,loader in (("siege",classic),("noir",paired)):
        start=time.perf_counter()
        d=loader()
        out=folder/name
        out.mkdir()
        manifest=publish(out,d)
        activate(folder,out)
        (out/"Review.cmd").write_text('@echo off\n"%~dp0..\\..\\..\\target\\debug\\siege-studio.exe" --review "%~dp0."\n')
        live=[f for f in d["frames"] if f["live"]]
        counts={}
        for side in ("team","other"):
            c=Counter(p[3] for f in live for p in f[side])
            counts[side]=dict(primary=c[1],estimated=c[2],peer=c[3],absent=11*len(live)-sum(c.values()))
        stats[name]=dict(manifest,seconds=time.perf_counter()-start,counts=counts,
            live=len(live),complete=sum(len(f["team"])==len(f["other"])==11 for f in live),
            ball=sum(f["ball"] is not None for f in live),masks=d.get("mask_tests"),registration=d.get("registration"))
        print(name,counts,flush=True)
    (folder/"results.json").write_text(json.dumps(stats,indent=2))
    return folder


def from_worker(path,root):
    """Compile a completed classic lineup report without touching the original."""
    import hashlib
    root.mkdir(exist_ok=True,parents=True)
    digest=hashlib.sha256()
    for p in (path,Path(__file__),Path(__file__).with_name("revision.py"),Path(__file__).with_name("shadow_review.html")):
        digest.update(p.read_bytes())
    target=root/digest.hexdigest()
    if not target.exists():
        from tempfile import TemporaryDirectory
        data=compile_classic(page(path))
        if not data["episodes"]:
            raise ValueError("No reviewable control episodes")
        with TemporaryDirectory(dir=root) as tmp:
            sub=Path(tmp)/"completed"
            sub.mkdir()
            publish(sub,data)
            sub.rename(target)
    activate(root,target)
    return target


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--lineup",type=Path)
    parser.add_argument("--library",type=Path,default=LAB/"review-library")
    args=parser.parse_args()
    if args.lineup:
        print(from_worker(args.lineup,args.library))
    else:
        build()
