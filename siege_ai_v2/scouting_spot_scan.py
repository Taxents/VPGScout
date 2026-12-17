"""Short targeted checks of the penalty mark during frontal cameras.

Only the observed location and shape of compact objects and the timing of
the approach are kept. The front camera cannot name a player or measure a
goal-line position. Run only on a view with repeated goal-frame detections.
"""
from pathlib import Path
import json
import cv2
import numpy as np
from .recovery_signals import source_id,location,digest,encode
from .scouting_refresh import digest as file_hash


def measurements(im):
    if im.shape!=(720,1280,3):raise ValueError("unexpected penalty view")
    # Estimate the local background independently on each scan line.
    patch=im[343:628,538:742].astype(np.int16)
    field=np.median(np.concatenate([patch[:,:28],patch[:,-28:]],axis=1),axis=1)
    delta=patch-field[:,None]
    b,g,r=cv2.split(patch)
    mask=((np.max(np.abs(delta),axis=-1)>28)&((g-b<26)|(g-r<8)|(g<48)))
    mask=cv2.morphologyEx(mask.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    objects=[]
    for x,y,w,h,n in cv2.connectedComponentsWithStats(mask)[2][1:].tolist():
        u,v=x+w/2+538,y+h/2+343
        if not (abs(u-640)<=28 and 6<=w<=37 and 6<=h<=37 and .56<=w/h<=1.68 and n>=.31*w*h):
            continue
        tint=patch[y:y+h,x:x+w]
        spread=int(np.max(tint)-np.min(tint))
        objects.append([u,v,w,h,n,spread])
    # Record the distance of an approaching foreground body to centre.
    bulk=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    near=105
    for x,y,w,h,n in cv2.connectedComponentsWithStats(bulk)[2][1:].tolist():
        if h>=42 and n>=375 and y+h>=56:
            near=min(near,max(0,102-x-w,x-102))
    return [near,sorted(objects,key=lambda p:abs(p[0]-640))[:6]]


def windows(meta,panels):
    n=len(panels)
    for cue in meta["source_screen"]["coverage"]["score_changes"]:
        t=round(float(cue["timestamp_s"])*6)
        if not 0<t<n:continue
        views=[i for i in range(max(0,t-176),t) if panels[i].get("goal")]
        if len(views)<12 or t-views[-1]>72:continue
        yield [views[0],min(n,t+1,views[-1]+37),t,cue["score"]]


def acquire(db,meta,panels,online):
    from .scouting_name_scan import guard,source_frames,resolve_twitch_hls_url
    ranges=list(windows(meta,panels["rows"]))
    if not ranges:return
    spec=dict(source=source_id(meta),windows=ranges,instruments=panels["checksum"],
              reader=[file_hash(Path(__file__).with_name(k)) for k in (
                  "scouting_spot_scan.py","source_alignment.py","scouting_name_scan.py")])
    folder=location(db,meta)/"penalty"
    path=folder/(digest(spec)+".json")
    if not path.is_file():
        if not online:raise FileNotFoundError("missing penalty camera observations")
        guard()
        url,_=resolve_twitch_hls_url(spec["source"]["vod"],prefer_height=720)
        values=[]
        for a,b,_,_ in ranges:
            rows=[measurements(im) for im in source_frames(url,meta["start"]+a/6,b-a)]
            if len(rows)!=b-a:raise OSError("incomplete penalty scan")
            values.append(rows)
        guard()
        payload=dict(spec=spec,values=values,checksum=digest([spec,values]))
        folder.mkdir(exist_ok=True,parents=True)
        tmp=path.with_suffix(".tmp")
        tmp.write_bytes(encode(payload))
        tmp.replace(path)
    data=json.loads(path.read_bytes())
    if data["spec"]!=spec or data["checksum"]!=digest([spec,data["values"]]):
        raise ValueError("unbound penalty observations")
    if any(len(o)!=b-a for (a,b,_,_),o in zip(ranges,data["values"],strict=True)):
        raise ValueError("wrong camera length")
    return data
