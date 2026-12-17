"""Bounded native-frame second pass for pitch replay only. Never changes the ledger."""
from collections import Counter
from pathlib import Path
import cv2
import numpy as np
from .field_registration import fit_lines
from .pitch_first import match,distance


def hud_crop(frame,slanted=False):
    if slanted:
        from .perspective_radar import INVERSE,patch
        return cv2.warpPerspective(patch(frame)[:,22:278],INVERSE,(224,128))
    h,w=frame.shape[:2]
    return frame[round(h*566/720):round(h*694/720),round(w*528/1280):round(w*752/1280)]


def restore_hud(frame,slanted=False):
    region=hud_crop(frame,slanted)
    # The pitch underneath a translucent HUD is primarily low-frequency.
    # Retain colour and amplify only the local contrast of small glyphs.
    base=cv2.GaussianBlur(region,(0,0),max(2,region.shape[1]/70))
    recovered=cv2.addWeighted(region,1.55,base,-.55,0.)
    return cv2.resize(recovered,(224,128),interpolation=cv2.INTER_AREA)


def accept_hud(scene,rows,stats):
    selected={}
    for t,row in rows.items():
        sides=[[(int(p[0]),int(p[1]),int(p[c])) for p in row if p[c]>=185] for c in (2,3)]
        if any(len(side)>12 for side in sides):continue
        aligned=sum(len(match(sides[s],scene.radar[t][s],1.6)) for s in (0,1))
        opposite=sum(len(match(sides[s],scene.radar[t][1-s],1.6)) for s in (0,1))
        if aligned<5 or aligned<=opposite*2:continue
        balls=[(int(p[0]),int(p[1])) for p in row if p[4]>=218]
        selected[t]=(sides,balls[0] if len(balls)==1 else None)
    stats["hud_aligned"]=len(selected)
    for t,(sides,ball) in selected.items():
        near=[i for i in (t-1,t+1) if i in selected and max(i,t) not in scene.cuts]
        for s,pts in enumerate(sides):
            existing=scene.radar[t][s]
            confirmed={j for i in near for j,_ in match(pts,selected[i][0][s],1.8)}
            for j,(x,y,q) in enumerate(pts):
                if q<216 or len(existing)>=11 or any(distance((x,y),p)<1.9 for p in existing):continue
                if j not in confirmed:continue
                tag=None if s==0 and scene.symbols else -10000000-16*t-j
                existing.append([x,y,tag])
                stats["hud_added"]+=1
        if ball and not scene.radar_ball[t] and any(selected[i][1] and distance(ball,selected[i][1])<=6 for i in near):
            scene.radar_ball[t]=ball
            stats["hud_balls"]+=1


def accept_camera(scene,candidates,lines,stats):
    # Independent registration has to persist in time or agree with a HUD
    # constellation. A single white shirt or a mowing stripe cannot anchor it.
    from .anonymous_projection import rectify
    scene.lines={}
    for t,(scale,o,name,q) in lines.items():
        support=any(i in lines and max(t,i) not in scene.cuts and lines[i][2]==name
                    and distance(o,lines[i][1])<=4 and abs(scale-lines[i][0])<.009
                    for i in (t-1,t+1))
        aligned=0
        available=0
        for s,feet in enumerate(scene.feet[t]):
            if not feet:continue
            xy=rectify(np.array([p[:2] for p in feet]),scene.model["lens"],scene.model["ratio"])
            radar=scene.radar[t][s]
            available+=min(len(feet),len(radar))
            aligned+=len(match((xy*scale+o).tolist(),radar,2.4))
        if available>=7 and aligned<3:continue
        if aligned>=4 or (support and q>=.75):
            scene.lines[t]=lines[t]
            stats[name]+=1
    for t,row in candidates.items():
        if scene.camera_ball[t] or not row or t in (scene.flight or ()):continue
        p=row[0]
        if p[2]<.85 or len(row)>1 and p[2]-row[1][2]<.15:continue
        x,y,_=p
        if 388<=x<=572 and 416<=y<=526:continue
        adjacent=[i for i in (t-1,t+1) if i in candidates and max(i,t) not in scene.cuts]
        def compatible(i):
            other=candidates[i]
            return other and other[0][2]>=.55 and 1<=np.linalg.norm(np.subtract(other[0][:2],p[:2]))<=115
        if any(compatible(i) for i in adjacent):
            scene.camera_ball[t]=p
            stats["temporal_added"]+=1


def enrich(scene,store,progress=lambda:None,device=None):
    import torch
    from . import temporal_ball
    from .temporal_radar import TemporalRadar
    from .pair_shapes import infer
    if len(store)!=len(scene.live):raise ValueError("Frame store does not match replay")
    if device is None:
        device="cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0]>2*1024**3 else "cpu"
    def heartbeat():
        if device=="cuda":
            from .gpu_bench import guard
            guard()
        progress()
    heartbeat()
    net=temporal_ball.load(device)
    radar=TemporalRadar().eval().to(device,memory_format=torch.channels_last)
    weight="pair-discs-v1.pt" if scene.symbols else "pair-triangles-v1.pt"
    radar.load_state_dict(torch.load(Path(__file__).with_name("models")/weight,map_location="cpu",weights_only=True))
    stats=Counter()
    from .perspective_radar import probe
    slanted=probe(store,scene.live)
    stats["slanted"]=int(slanted)
    lines,balls,rows={},{},{}
    from .pitch_cues import cues
    scene.pitch_cues={}
    from .turf_motion import prepare,displacement
    scene.turf={}
    previous=None
    previous_tick=-2
    inputs=[]
    indices=[]
    def flush():
        if not inputs:return
        balls.update(zip(indices,temporal_ball.peaks(net,inputs),strict=True))
        inputs.clear()
        indices.clear()
    # Read each frame in chronological order. Retain at most one short batch.
    n=len(store)
    for start in range(0,n,24):
        heartbeat()
        hud=[]
        for t in range(max(start-1,0),min(start+25,n)):
            frame=store[t]
            hud.append(restore_hud(frame,slanted))
            if not (start<=t<start+24 and scene.live[t]):continue
            h,w=frame.shape[:2]
            scene.pitch_cues[t]=cues(frame)
            if t and scene.live[t-1] and t not in scene.cuts and min(map(len,scene.radar[t]))<8:
                if previous_tick!=t-1:previous=prepare(store[t-1])
                current=prepare(frame)
                motion=displacement(previous,current,scene.model)
                if motion:scene.turf[t]=motion
                previous,previous_tick=current,t
            stats[f"input_{w}x{h}"]+=1
            if abs(w/h-16/9)>.02:raise ValueError("Unexpected pitch aspect ratio")
            # Sample lines densely during radar loss and periodically for diagnostics.
            if min(map(len,scene.radar[t]))<8 or not scene.camera_ball[t] or t%24<2:
                fit=fit_lines(frame,scene.model)
                if fit:lines[t]=fit
            if not (0<t<n-1 and scene.live[t-1] and scene.live[t+1]
                    and t not in scene.cuts and t+1 not in scene.cuts):continue
            inputs.append(temporal_ball.features(store[t-1],frame,store[t+1]))
            indices.append(t)
            if len(inputs)>=max(1,min(6,4500000//(w*h))):flush()
        if len(hud)>=3:
            result=infer(radar,hud,lambda:None)
            for i,row in enumerate(result,max(0,start-1)):
                if (start<=i<start+24 and 0<i<n-1 and all(scene.live[i-1:i+2])
                        and i not in scene.cuts and i+1 not in scene.cuts):
                    rows[i]=row
    flush()
    stats.update(line_candidates=len(lines),temporal_samples=len(balls))
    scene.ball_peaks=balls
    accept_hud(scene,rows,stats)
    accept_camera(scene,balls,lines,stats)
    scene.pixels=dict(stats)
    return scene.pixels
