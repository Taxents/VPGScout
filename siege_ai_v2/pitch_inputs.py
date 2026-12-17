"""Adapt stored tracker and camera detections to a common 6 Hz observation stream."""
from collections import defaultdict
import json
from .baseline import LAB
from .pitch_first import Scene
from .camera_pitch import calibration,aligned
from .revision import compile_classic
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

REFERENCE=LAB/"reconstruction-20261213T125818430401Z"


def continuous_camera(feet,live,cuts,radar=None):
    """Repeated reset flags can describe a single held camera shot.

    Isolated flags require agreement in both screen and field coordinates.
    Preserve shot entries in runs and every inactive interval.
    """
    confirmed={}
    for t in sorted(cuts):
        if not 1<=t<len(live) or not live[t] or not live[t-1]:continue
        repeated=t-1 in cuts and (t-2 in cuts or t+1 in cuts)
        if not repeated and (radar is None or t-1 in cuts or t+1 in cuts):continue
        counts=[]
        shifts=[]
        for side in (0,1):
            a,b=[np.asarray([p[:2] for p in feet[i][side]],float).reshape(-1,2) for i in (t-1,t)]
            cost=cdist(a,b)
            rows,cols=linear_sum_assignment(np.where(cost<=24,cost,1e4))
            pairs=[(i,j) for i,j in zip(rows,cols) if cost[i,j]<=24]
            counts.append(len(pairs))
            shifts.extend(b[j]-a[i] for i,j in pairs)
        if len(shifts)<3:continue
        spread=float(np.median(np.linalg.norm(shifts-np.median(shifts,axis=0),axis=1)))
        if not repeated:
            if min(counts)<3 or len(shifts)<8 or spread>6:continue
            from .pitch_first import match
            hud=[len(match(a,b,1.8)) for a,b in zip(radar[t-1],radar[t])]
            if min(hud)>=7 and sum(hud)>=16:
                confirmed[t]=[*counts,round(spread,3),*hud]
        elif min(counts)>=2 and len(shifts)>=7 and spread<=8:
            confirmed[t]=[*counts,round(spread,3)]
        elif radar is not None and spread<=5:
            from .pitch_first import match
            hud=[len(match(a,b,1.8)) for a,b in zip(radar[t-1],radar[t])]
            if min(hud)>=6 and sum(hud)>=16:
                confirmed[t]=[*counts,round(spread,3),*hud]
    return confirmed


def load(name):
    from .check_star_identity import page
    old=json.loads((REFERENCE/name/"timeline.json").read_bytes())
    directory={"siege":"colour-peak-worker-20261213T121549Z","noir":"continuity-noir-20261213T113644Z"}[name]
    root=next((LAB/directory).glob("auto_*"))
    d=page(root/"lineup.html")
    c=json.loads((root/"camera-control.json").read_bytes())
    capture=json.loads((LAB/"star-capture.json").read_bytes()) if name=="noir" else None
    scene,_=adapt(d,c,old,capture)
    if name=="noir":
        from .check_peer_motion import load as paired
        _,peer,_,_,raw=paired()
        recover_peaks(scene,raw)
        add_peer(scene,peer)
    return scene,old


def recover_peaks(scene,raw):
    """Revisit high-confidence HUD peaks rejected by fragment length filters."""
    from .solo_radar import select
    from .pitch_first import distance,match
    if len(raw)!=len(scene.live):
        raise ValueError("Radar peaks are out of sync")
    rows=[select(r) if ok else [[],[]] for r,ok in zip(raw,scene.live)]
    gold=[]
    for row,sides in zip(raw,rows):
        pts=[(int(p[0]),int(p[1])) for p in row if p[4]>=218]
        gold.append(pts[0] if len(pts)==1 and sum(map(len,sides))>=10 else None)
    for t,sides in enumerate(rows):
        near=[u for u in (t-1,t+1) if 0<=u<len(rows) and max(t,u) not in scene.cuts]
        if not scene.radar_ball[t] and gold[t] and any(
                gold[u] and distance(gold[t],gold[u])<=6 for u in near):
            scene.radar_ball[t]=gold[t]
        for side,pts in enumerate(sides):
            current=scene.radar[t][side]
            if not pts or len(pts)>11 or len(current)>=11:
                continue
            supported={i for u in near for i,j in match(pts,rows[u][side],1.9)}
            for i,(x,y,q) in enumerate(pts):
                if i not in supported or q<195 or len(current)>=11:
                    continue
                if all(distance((x,y),p)>1.65 for p in current):
                    # A unique negative key prevents a repeated detector index
                    # from implying the same player in the next frame.
                    current.append([x,y,-1-12*t-i])


def add_peer(scene,peer):
    """Only registered, continuous opposing radar sightings. No names."""
    from .peer_motion import runs
    from .pitch_first import match,distance
    aligned={t for t,row in peer.items() if 0<=t<len(scene.live) and scene.live[t]
             and sum(len(match(scene.radar[t][s],row[s],1.6)) for s in (0,1))>=5}
    # A registered secondary feed can survive a simultaneous primary HUD
    # dropout. Require clock confirmation on both sides within the same shot.
    trusted=set(aligned)
    ordered=sorted(aligned)
    for a,b in zip(ordered,ordered[1:]):
        if 1<b-a<=19 and all(i in peer and scene.live[i] and i not in scene.cuts for i in range(a+1,b+1)):
            trusted.update(range(a+1,b))
    for side in range(2):
        for path in runs(peer,side,len(scene.live),scene.cuts,scene.live):
            for t,p in path.items():
                if p[2]<195 or t-1 not in path or t+1 not in path:
                    continue
                if max(distance(p,path[u]) for u in (t-1,t+1))>2.2:
                    continue
                if t not in trusted:
                    continue
                seen=scene.peer[t,side]
                if all(distance(p,q)>1.5 for q in seen):
                    seen.append(list(p[:2]))


def adapt(d,c,old,capture=None):
    if (c["match_id"],c["offset"],c["fps"],d["vod"],list(c["resolution"]))!=(old["id"],old["start"],6,old["vod"],[960,540]):
        raise ValueError("Camera and radar do not share the same source")
    live=[f["live"] for f in old["frames"]]
    cuts={i for i,f in enumerate(old["frames"]) if f["cut"]} | set(c["cuts"])
    peer=defaultdict(list)
    fixed=()
    if d.get("tracking"):
        model=calibration(d,aligned(d))
        if not model:
            from .field_registration import DEFAULT
            model=dict(DEFAULT)
        tr=d["tracking"]
        fixed=tuple(sorted(map(int,old["roles"])))
        ours=("HOME","AWAY")[tr["side"]]
        marks=defaultdict(list)
        for t,team,k,q,x,y,*_ in c.get("body_marks",[]):
            if team==ours and q>=.75 and k in fixed:
                marks[t,x,y].append(k)
        feet=[]
        for t,frame in enumerate(c["feet"]):
            groups=[[],[]]
            for x,y,h,team in frame:
                if team not in ("HOME","AWAY") or h<10:
                    continue
                tag=marks.get((t,x,y),[])
                groups[int(team!=ours)].append([x,y,tag[0] if team==ours and len(tag)==1 else None])
            feet.append(groups)
        radar=[[[[x,y,k] for k,x,y,*_ in f["team"]],f["other"]] for f in tr["frames"]]
        balls=[f["ball"] if str(i) not in d["motion"].get("withheld_ball_jumps",{}) else None
               for i,f in enumerate(tr["frames"])]
    else:
        s=d["solo"]
        from .field_registration import DEFAULT
        model=s.get("camera_paths",{}).get("model") or dict(DEFAULT)
        if (capture["mid"],capture["vod"],capture["start"],capture["fps"])!=(old["id"],old["vod"],old["start"],6):
            raise ValueError("Unregistered player capture")
        feet=[]
        for r in capture["rows"]:
            groups=[[],[]]
            for k,q,x,y,h,*_ in r:
                if q>=.6 and (k==1 or k>=4):
                    groups[int(k==1)].append([x,y,None])
            feet.append(groups)
        if len(feet)==len(live)-1 and not live[-1]:
            feet.append([[],[]])
        radar=[[[p[:3] for p in side if p[3]>0] for side in f] for f in s["frames"]]
        balls=s["ball"]
        for t,f in enumerate(old["frames"]):
            for side,key in enumerate(("team","other")):
                peer[t,side]=[p[1:3] for p in f[key] if p[3]==3]
    if not all(len(g)==len(live) for g in (feet,radar,c["ball"],balls)):
        raise ValueError("Unaligned camera observations")
    for t,evidence in continuous_camera(feet,live,cuts,radar).items():
        old["frames"][t]["camera_continuity"]=evidence
        cuts.remove(t)
    # Classic ball_stops are vetoes on straight flight through a touch.
    # Keep real stop flags when the source has no supporting contact evidence.
    contacts={t for t,v in enumerate(c["contacts"]) if v}
    for t in contacts:
        f=old["frames"][t]
        if f.get("stop") and c["ball"][t] and live[t]:
            f["contact_boundary"]=True
            f["stop"]=False
    scene=Scene(radar,feet,c["ball"],balls,live,cuts,model,fixed,peer,
        {t for t,f in enumerate(old["frames"]) if f.get("stop")},{e["sample"] for e in c.get("flight_checks",[])})
    scene.contacts=contacts
    return scene,old


def worker_input(data,detail,marks=None,peer=None,raw=None):
    # Normalize dictionary sample indices exactly as in the saved worker JSON.
    d=json.loads(json.dumps(data,allow_nan=False))
    if d.get("tracking"):
        old=compile_classic(d)
        return adapt(d,detail,old)
    s=d["solo"]
    if not marks or s.get("layout")!="triangles":
        raise ValueError("No supported camera model")
    if s.get("analysis_eligible") or s["fps"]!=6 or s["match_id"]!=d["match_id"]:
        raise ValueError("Wrong anonymous timeline")
    cuts=set(detail["cuts"])|set(s.get("cuts",[]))
    frames=[dict(live=bool(ok),cut=i in cuts,control="unknown",
                 team=[],other=[],ball=None) for i,ok in enumerate(detail["live"])]
    old=dict(schema=2,id=d["match_id"],vod=d["vod"],start=s["start"],fps=6,
             title=" vs ".join(d["clubs"]),roles={},anonymous=True,queue=[],analysis_eligible=False,
             frames=frames,episodes=[])
    for path in (s.get("peer_paths") or {}).get("paths",[]):
        key=("team","other")[path["side"]]
        for t,p in enumerate(path["points"],path["first"]):
            frames[t][key].append([len(frames[t][key]),*p[:2],3,-1])
    scene,_=adapt(d,detail,old,dict(mid=d["match_id"],vod=d["vod"],start=s["start"],fps=6,rows=marks))
    if raw is not None:
        recover_peaks(scene,raw)
    if peer:
        add_peer(scene,peer)
    return scene,old
