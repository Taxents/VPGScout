"""Compile and evaluate two complete recorded 11v11 scenes, without publishing statistics."""
from datetime import datetime,timezone
from collections import Counter
import json,time
from .pitch_inputs import load,LAB
from .check_pitch_first import challenge,counts,compare
from .pitch_first import solve,distance,ESTIMATE,CAMERA
from .revision import publish,activate,gaps
from .continuous_replay import complete,shots


def stabilize_roles(frames,symbols):
    """Keep the original symbol as evidence when its displayed binding is disputed."""
    disputed=0
    if not symbols:return disputed
    for lo,hi in shots(frames):
        last={}
        for t in range(lo,hi):
            f=frames[t]
            for slot,p in enumerate(f["team"]):
                symbol=p[0]
                if symbol not in symbols:continue
                prev=last.get(symbol)
                if prev:
                    u,j,xy=prev
                    if (t-u<=6 and j!=slot) or distance(xy,p[1:3])>.95+1.95*(t-u):
                        # A single contrary reading cannot move a name. Even a
                        # confirmed handover waits for a physically reachable time.
                        repeated=(t+1<hi and len(frames[t+1]["team"])==11
                                  and frames[t+1]["team"][slot][0]==symbol)
                        if not repeated or distance(xy,p[1:3])>.95+1.95*(t-u):
                            f.setdefault("disputed_roles",{})[str(slot)]=symbol
                            p[0]=-300-slot
                            evidence=f["supports"]["team"]
                            evidence[str(p[0])]=evidence.pop(str(symbol))
                            disputed+=1
                            continue
                last[symbol]=(t,slot,p[1:3])
    return disputed


def continuous(frames):
    runs=[]
    for i,f in enumerate(frames):
        if not (f["live"] and len(f["team"])==len(f["other"])==11 and f["ball"]):
            continue
        if f["ball"][2]==7 or any(p[3]==7 for p in f["team"]+f["other"]):
            continue
        if not runs or i!=runs[-1][1]+1 or f["cut"]:
            runs.append([i,i])
        else:
            runs[-1][1]=i
    return sorted(runs,key=lambda r:r[0]-r[1])


def audit(frames):
    prev=None
    stats=Counter()
    for i,f in enumerate(frames):
        if not f["live"] or f["cut"]:
            prev=None
        if not f["live"]:
            if f["team"] or f["other"] or f["ball"]:
                raise ValueError("Activity outside live play")
            continue
        for key in ("team","other"):
            for p in f[key]:
                if p[3]==ESTIMATE:
                    if not f["supports"].get(key,{}).get(str(p[0])):
                        raise ValueError("Estimate without support")
                    a,b=f["supports"][key][str(p[0])]
                    if not a<i<b or any(not frames[j]["live"] or frames[j]["cut"] for j in range(a+1,b+1)):
                        raise ValueError("Estimate crossed discontinuity")
                if prev:
                    q=next((x for x in prev[key] if x[0]==p[0] and x[4]==p[4]),None)
                    if q and distance(q[1:3],p[1:3])>3.16:
                        raise ValueError("Player jump")
                    if q and q[3]!=p[3]:
                        stats["source_transitions"]+=1
        if prev and f["ball"] and prev["ball"] and distance(f["ball"],prev["ball"])>7.401:
            raise ValueError("Ball jump")
        prev=f
    return stats


def compile_scene(scene,d,secondary=None):
    t0=time.perf_counter()
    before=counts(d["frames"])
    dual=None
    decisions={}
    if secondary is not None:
        from .dual_tracking import combine
        (groups,ball,fits,_,_),dual=combine(scene,secondary,decisions)
        d["dual"]=dual
    else:
        groups,ball,fits,_,_=solve(scene)
    elapsed=time.perf_counter()-t0
    alignment=compare(scene,groups,ball)
    d["pitch_first"]=True
    d["title"]+=" · Pitch first"
    d["projection_model"]=scene.model
    d["issues"]=[]
    from .pitch_first import depth_mask
    air=depth_mask(scene,fits)
    for t,f in enumerate(d["frames"]):
        f.pop("warnings",None)
        f.pop("candidates",None)
        f["cut"]=t in scene.cuts
        f["ball"]=ball[t]
        if t in air:
            f["air_projection"]=air[t]
        if t in decisions:
            f["other_view"]=decisions[t]
        f["supports"]={}
        if t in fits:
            scale,origin,n,e=fits[t]
            f["transform"]=[float(scale),origin.tolist(),n,e]
            if t in (scene.additional_poses or {}):
                f["supplemental_pose"]=True
        for side,key in enumerate(("team","other")):
            pts=groups[side][t]
            f[key]=[p[:5] for p in pts]
            f["supports"][key]={str(p[0]):p[5:] for p in pts}
    d["queue"]=gaps(d,[])
    checks=audit(d["frames"])
    after=counts(d["frames"])
    overlay=complete(d["frames"],{key:[row[s] for row in scene.radar]
                                 for s,key in enumerate(("team","other"))},scene)
    d["persistent_slots"]=True
    d["motion_guides"]=True
    overlay["disputed_roles"]=stabilize_roles(d["frames"],scene.symbols)
    for f in d["frames"]:
        for key in ("team","other"):
            retained={str(p[0]) for p in f[key]}
            f["supports"][key]={k:v for k,v in f["supports"][key].items() if k in retained}
            sources=f.get("other_view",{}).get(key)
            if sources:
                used={f["supports"][key][str(p[0])][0] for p in f[key] if p[3]==3}
                f["other_view"][key]={k:v for k,v in sources.items() if k in used}
    d["continuous"]=True
    counts(d["frames"])  # reject duplicate labels and overfull sides after reconstruction
    runs=continuous(d["frames"])
    if d.get("anonymous") or not d.get("episodes"):
        d["episodes"]=[dict(first=a,last=b,source="22 + ball",reason="Display only",
            status="anonymous",context="Continuous sample sequence",team="Side 2",previous_team="Side 1",
            rows=[["Start",a,"All positions observed or estimated"],["End",b,"No reference-only markers in this passage"]])
            for a,b in runs if b-a>=5]
        if not d["episodes"]:
            raise ValueError("No complete passage")
        for key in ("anchors","mask_tests"):
            d.pop(key,None)
    return dict(before=before,after=after,overlay=overlay,camera_checks=alignment,pixels=scene.pixels,dual=dual,
                field_transforms=sum(f[2]==-1 for f in fits.values()),
                direct_transforms=sum(bool(f[2]) for f in fits.values()),interpolated_transforms=sum(not f[2] for f in fits.values()),
                runtime_s=elapsed,checks=checks,longest=runs[:10])


def build():
    root=LAB/datetime.now(timezone.utc).strftime("pitch-first-%Y%m%dT%H%M%S%fZ")
    root.mkdir()
    print(root,flush=True)
    stats={}
    for name in ("siege","noir"):
        scene,d=load(name)
        out=root/name
        out.mkdir()
        result=stats[name]=compile_scene(scene,d)
        print(name,result,flush=True)
        publish(out,d)
        activate(root,out)
        (out/"Review.cmd").write_text('@echo off\n"%~dp0..\\..\\..\\target\\debug\\siege-studio.exe" --review "%~dp0."\n')
        result["challenge"]=challenge(scene)
        result["blackout"]=challenge(scene,blackout=True)
        (out/"evaluation.json").write_text(json.dumps(result,indent=2))
    (root/"results.json").write_text(json.dumps(stats,indent=2))
    return root


if __name__=="__main__":
    build()
