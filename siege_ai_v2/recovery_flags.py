"""Identify the corner quadrant using the targeting ray and two pitch edges."""
from hashlib import sha256
import json
from pathlib import Path
import cv2
import numpy as np
from .recovery_signals import digest,encode,source_id
from .recovery_phases import clusters
from .scouting_name_scan import guard,source_frames,resolve_twitch_hls_url


def detect(im):
    x=cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA)
    b,g,r=cv2.split(x[199:420,452:508].astype(np.int16))
    ray=((b-r>33)&(g-r>27)&(b>112))|((r-b>55)&(g-b>50)&(r>145))
    if (ray.any(1)).sum()<60:return
    img=x[186:505,210:750]
    gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
    edges=cv2.Canny(gray,45,95)
    lines=cv2.HoughLinesP(edges,1,np.pi/360,32,minLineLength=78,maxLineGap=19)
    if lines is None:return
    slope=set()
    bottom=set()
    for x0,y0,x1,y1 in lines.reshape(-1,4).tolist():
        dx=x1-x0
        dy=y1-y0
        if abs(dy)>89 and .105<abs(dx/dy)<1.15:
            cross=x0+(288-y0)*dx/dy
            if (max(y0,y1)>191 and 200<cross<390 and
                    96<gray[y0,x0] and 75<gray[y1,x1]):
                slope.add(-1 if dx/dy>0 else 1)
        if abs(dx)>85 and abs(dy/dx)<.35:
            h=y0+(270-x0)*dy/dx
            if not 246<h<325:continue
            if min(x0,x1)<231 and max(x0,x1)<397:bottom.add(1)
            if max(x0,x1)>324 and min(x0,x1)>121:bottom.add(-1)
    possible=bottom & slope
    if len(possible)==1:return next(iter(possible))


def windows(controls):
    ticks=[r["t"] for r in controls if any(s in ("CHANGEKICKTAKER","USESETPIECE") and q>=.56
                                         for s,q in r.get("prompts",[]))]
    for seq in clusters(ticks,33):
        if len(seq)>=2:yield max(0,seq[0]-12),min(len(controls),seq[-1]+13)


def spec(meta,instruments):
    return dict(source=source_id(meta),instruments=instruments["checksum"],
                version=sha256(Path(__file__).read_bytes()).hexdigest())


def path(db,meta,instruments):
    return db.parent/"scouting-flags"/(digest(spec(meta,instruments))+".json")


def save(db,meta,instruments,results):
    dest=path(db,meta,instruments)
    dest.parent.mkdir(exist_ok=True,parents=True)
    records={str(t):results[t] for a,b in windows(instruments["rows"]) for t in range(a,b) if t in results}
    data=dict(spec=spec(meta,instruments),records=records)
    tmp=dest.with_suffix(".partial")
    tmp.write_bytes(encode(dict(data,checksum=digest(data))))
    tmp.replace(dest)
    return load(db,meta,instruments)


def load(db,meta,instruments):
    dest=path(db,meta,instruments)
    if not dest.is_file():return
    value=json.loads(dest.read_bytes())
    key=value.pop("checksum")
    allowed={t for a,b in windows(instruments["rows"]) for t in range(a,b)}
    if (value["spec"]!=spec(meta,instruments) or digest(value)!=key or
            any(int(t) not in allowed or side not in (-1,1) for t,side in value["records"].items())):
        raise ValueError("unbound set-piece signals")
    return dict(checksum=key,flags={int(t):s for t,s in value["records"].items()})


def collect(db,meta,instruments):
    if old:=load(db,meta,instruments):return old
    guard()
    cv2.setNumThreads(1)
    url=None
    results={}
    for a,b in windows(instruments["rows"]):
        guard()
        if url is None:url,_=resolve_twitch_hls_url(meta["vod"],prefer_height=720)
        for t,frame in enumerate(source_frames(url,meta["start"]+a/6,b-a),a):
            if side:=detect(frame):results[t]=side
    return save(db,meta,instruments,results)
