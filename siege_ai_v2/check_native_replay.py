"""Re-read the original public VOD windows, retaining numeric evidence only."""
from datetime import datetime,timezone
from pathlib import Path
import json,sys,time
import cv2,numpy as np
from .pitch_inputs import load,LAB
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .pixel_evidence import enrich
from .build_pitch_first import compile_scene
from .revision import publish,activate,encode
from .check_pitch_first import challenge


def capture(scene,data,folder):
    import torch
    from .gpu_bench import guard
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    url,height=resolve_twitch_hls_url(str(data["vod"]),prefer_height=1080)
    if height not in (540,720,1080):raise ValueError("Unsupported native dimensions")
    n=len(scene.live)
    seconds=n//6
    if n%6 and (n%6!=1 or scene.live[-1]):raise ValueError("Unexpected partial sample")
    print("Reading",data["vod"],height,seconds,flush=True)
    stream=stream_hls_slice_to_memory(url,data["start"],seconds,6,height*16//9,height,False)
    store=stream["frames"]
    try:
        if len(store)==n-1 and not scene.live[-1]:
            store.append(store[n-2])
        if len(store)!=n:raise ValueError(f"Unaligned stream {len(store)} vs {n}")
        print("Decoded",len(store),flush=True)
        started=time.monotonic()
        checks=0
        def progress():
            nonlocal checks
            checks+=1
            if checks%40==0:print("Pixel batches",checks,round(time.monotonic()-started),flush=True)
        enrich(scene,store,progress)
    finally:
        store.close()
    print(scene.pixels,flush=True)
    payload=dict(fixture=data["id"],vod=data["vod"],start=data["start"],height=height,
                 radar=scene.radar,camera_ball=scene.camera_ball,radar_ball=scene.radar_ball,ball_peaks=scene.ball_peaks,
                 pitch_cues=scene.pitch_cues,
                 turf=scene.turf,
                 lines={t:[s,o.tolist(),k,v] for t,(s,o,k,v) in scene.lines.items()},pixels=scene.pixels)
    (folder/"sensors.json").write_bytes(encode(payload))


def restore(scene,d,path):
    raw=json.loads(path.read_bytes())
    if (raw["fixture"],raw["vod"],raw["start"],len(raw["radar"]))!=(d["id"],d["vod"],d["start"],len(scene.live)):
        raise ValueError("Wrong sensor capture")
    for k in ("radar","camera_ball","radar_ball","pixels"):
        setattr(scene,k,raw[k])
    scene.ball_peaks={int(t):row for t,row in (raw.get("ball_peaks") or {}).items()}
    scene.pitch_cues={int(t):row for t,row in (raw.get("pitch_cues") or {}).items()}
    scene.turf={int(t):row for t,row in (raw.get("turf") or {}).items()}
    scene.lines={int(t):(s,np.array(o),k,v) for t,(s,o,k,v) in raw["lines"].items()}


def build(source=None,other_file=None):
    root=LAB/datetime.now(timezone.utc).strftime("native-pitch-%Y%m%dT%H%M%S%fZ")
    root.mkdir()
    print(root,flush=True)
    stats={}
    secondary=None
    for name in ("siege","noir"):
        scene,d=load(name)
        out=root/name
        out.mkdir()
        cache=source and source/name/"sensors.json"
        if cache and cache.is_file():
            restore(scene,d,cache)
        else:
            capture(scene,d,out)
        if name=="noir" and other_file:
            from .second_camera import bound
            secondary=bound(json.loads(other_file.read_bytes()),d,scene.pitch_cues)
        result=stats[name]=compile_scene(scene,d,secondary)
        if result["dual"]:print("Dual",result["dual"],secondary.pixels,flush=True)
        print(name,result["overlay"],result["field_transforms"],flush=True)
        publish(out,d)
        activate(root,out)
        (out/"Review.cmd").write_text('@echo off\n"%~dp0..\\..\\..\\target\\debug\\siege-studio.exe" --review "%~dp0."\n')
        (out/"evaluation.json").write_bytes(encode(result))
    for name,result in stats.items():
        scene,d=load(name)
        cache=root/name/"sensors.json"
        restore(scene,d,cache if cache.is_file() else source/name/"sensors.json")
        if name=="noir" and secondary is not None:
            result["secondary_camera"]=secondary.pixels
            result["primary_outage"]=challenge(scene,True,secondary)
        # Reuse sensor captures only. The solver and overlay may have changed.
        result["challenge"]=challenge(scene)
        result["blackout"]=challenge(scene,True)
        (root/name/"evaluation.json").write_bytes(encode(result))
    (root/"results.json").write_bytes(encode(stats))


if __name__=="__main__":
    build(*(Path(k) for k in sys.argv[1:]))
