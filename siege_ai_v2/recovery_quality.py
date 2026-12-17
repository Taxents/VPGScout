"""Anonymous pitch consistency diagnostics on interleaved source frames.

Some measurements are also used by the solver. These checks detect disagreement
and are not independent identity, accuracy or publication tests.
"""
from collections import Counter
import json
from pathlib import Path
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import Pose,ORIGIN,METRES
from .state_observations import pairs
from .state_motion import table
from .scouting_actions import DIRECT,boundary
from .recovery_overlay import remove


def substep(f,g,step):
    a=table(f)
    b=table(g)
    pos=(1-step/5)*a[:,:2]+step/5*b[:,:2]
    for j,path in f.get("motion30",[]):
        pos[j]=path[step-1]
    z=0.
    if f.get("flight3d",{}).get("samples"):
        pos[22]=f["flight3d"]["samples"][step-1][:2]
        z=f["flight3d"]["samples"][step-1][2]
    elif f.get("flight3d") or g.get("flight3d"):
        z=f.get("flight3d",{}).get("z",0)*(1-step/5)+g.get("flight3d",{}).get("z",0)*step/5
    return (pos-ORIGIN)*METRES,z,(a[:,2]!=7)&(b[:,2]!=7)


def probe(d,rows,baseline=None):
    """Match directly against unique bodies between the 6 Hz samples."""
    frames=d["frames"]
    model=d["projection_model"]
    base=frames if baseline is None else baseline
    stats=Counter()
    by_tick={}
    errors=[]
    for t,(f,g) in enumerate(zip(frames,frames[1:])):
        step=2-t%2
        i=5*t+2+step
        if (i>=len(rows) or not base[t]["live"] or not base[t+1]["live"]
                or base[t+1]["cut"]):continue
        obs,peaks=rows[i][3],rows[i][1]
        anchors=[p for p in obs if p[3]>=.85 and p[2]>=15 and 15<p[0]<945 and 40<p[1]<520]
        stats["bodies"]+=len(anchors)
        stats["ticks"]+=1
        if not (f["live"] and g["live"] and not g["cut"] and f.get("camera_pose") and g.get("camera_pose")):
            continue
        pose=np.array(f["camera_pose"])*(1-step/5)+np.array(g["camera_pose"])*step/5
        cam=Pose(pose[:2],pose[2],model["lens"],model["ratio"],pose[3])
        pos,z,valid=substep(f,g,step)
        xyz=np.column_stack([pos,np.r_[np.zeros(22),z]])
        pixels=cam.project(xyz)
        visible=(pixels[:,0]>15)&(pixels[:,0]<945)&(pixels[:,1]>40)&(pixels[:,1]<520)&valid
        xy=pos[:22][visible[:22]]
        stats["visible"]+=len(xy)
        stats["poses"]+=1
        if anchors:
            cost=cdist(cam.ground(np.array(anchors)[:,:2]),xy)
            found=pairs(cost,1.5)
            stats["matched_bodies"]+=len(found)
            errors.extend(float(cost[k,j]) for k,j in found)
        if not visible[22] or boundary(f) or boundary(g):
            continue
        strong=[p for p in peaks if p[2]>=.82 and not (388<p[0]<572 and p[1]>=416)]
        if not strong:continue
        order=sorted((float(np.linalg.norm(pixels[22]-p[:2])),p[2]) for p in strong)
        err=order[0][0]
        stats["ball_testable"]+=1
        stats["ball_close"]+=int(err<=14)
        stats["ball_far"]+=int(err>65)
        by_tick[t]=round(err,1)
    if errors:stats["median_matched_m"]=round(float(np.median(errors)),3)
    return dict(stats=dict(stats),by_tick=by_tick)


def compare(original,candidate,rows):
    fs=original["frames"]
    clean,overlay=remove(rows,[f["live"] for f in fs])
    a=probe(original,clean)
    b=probe(candidate,clean,fs)
    both=set(a["by_tick"])&set(b["by_tick"])
    improved=[t for t in both if a["by_tick"][t]>65 and b["by_tick"][t]<=14]
    worsened=[t for t in both if a["by_tick"][t]<=14 and b["by_tick"][t]>65]
    return dict(before=a["stats"],after=b["stats"],common=len(both),improved=sorted(improved),
                worsened=sorted(worsened),overlay=overlay)


if __name__=="__main__":
    from .recovery_benchmark import sources,read,LAB
    from .scouting_contacts import measurement_folder
    from .state_capture import load
    import sys
    for target in map(Path,sys.argv[1:]):
        new,_=read(target)
        path=next(p for p in sources() if json.loads((p/"manifest.json").read_bytes())["fixture"]==new["id"])
        old,_=read(path)
        result=compare(old,new,load(old,measurement_folder(path)))
        print(new["id"],result["before"],result["after"],result["common"],
              len(result["improved"]),len(result["worsened"]),flush=True)
        (target/"consistency.json").write_text(json.dumps(result,indent=2),encoding="utf8")
