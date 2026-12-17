"""Read tiny overhead shirt names independently of controller visibility.

Only see text near a detected player head. Retain the source position,
never a crop. This is a shirt observation, never an exact account ID.
"""
import re
import gzip
import json
from hashlib import sha256
from pathlib import Path
from .recovery_signals import digest,encode,lineup,location
import cv2
import numpy as np


def patches(im,boxes,tick):
    if im.shape[:2]!=(720,1280):raise ValueError("unexpected overhead resolution")
    anchors=[(int(u*4/3),round((v-h)*4/3)) for u,v,h,q,*_ in boxes if 18<h<65 and q>.48]
    if not anchors:return
    mask=cv2.inRange(im,(149,167,149),(255,255,255))
    band=cv2.dilate(mask,np.ones((1,5),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(band,connectivity=8)
    for x,y,w,h,n in stats[1:]:
        if not (4<=h<=8 and 18<=w<=116 and n>=.60*w*h and 42<y<637 and 30<x<1240):continue
        x,y,w,h=map(int,(x,y,w,h))
        u,v=x+w//2,y+h//2
        close=[(abs(u-i),j-v)for i,j in anchors if abs(u-i)<22 and 11<=j-v<58]
        if not close:continue
        gap=min(close)[1]
        # A detached badge raises the name but not the physical triangle.
        shift=18 if gap>=37 else 0
        if shift and cv2.countNonZero(mask[y+h:y+h+22,u-10:u+11])<30:continue
        glyphs=mask[y:y+h,x+2:x+w-2]
        density=cv2.countNonZero(glyphs)/glyphs.size
        if not .25<density<.86 or np.count_nonzero(glyphs.any(0))<.64*(w-4):continue
        if cv2.countNonZero(mask[y-4:y,x:x+w])>8:continue
        if cv2.countNonZero(mask[y+h:y+h+3,x:x+w])>9:continue
        image=im[v-4:v+5,x:x+w]
        signal=cv2.min(image[:,:,0],image[:,:,2])
        text=255-cv2.convertScaleAbs(np.maximum(signal,92),alpha=1.85,beta=-92*1.85)
        pad=cv2.copyMakeBorder(text,1,1,2,2,cv2.BORDER_CONSTANT,value=255)
        crop=cv2.resize(pad,None,fx=5,fy=5,interpolation=cv2.INTER_CUBIC)
        yield dict(tick=tick,x=round(u*.75),y=round((v+shift)*.75),kind="caption",
                   star=bool(shift)),cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR)


def version():
    return sha256(b"".join(Path(__file__).with_name(k).read_bytes() for k in (
        "scouting_small_text.py","scouting_caption.py","recovery_ctc.py",
        "scouting_nameplates.py","source_alignment.py"))).hexdigest()


def folder(db,meta,checksum):
    return location(db,meta)/"shirt-text"/checksum


def sparse(meta,signals,labels):
    return bool(labels and len(labels["readings"])*12<len(meta["frames"]) and
                12*sum(bool(r["candidate"] or r["exact"]) for r in signals["focus"])<len(meta["frames"]))


def archive(db,meta,checksum):
    from .scouting_report_cache import selected,chunks
    base=folder(db,meta,checksum)
    if not (base/"active.txt").is_file():return
    key=selected(base)
    dest=base/key
    manifest=json.loads((dest/"manifest.json").read_bytes())
    spec=manifest["spec"]
    if spec["signals"]!=checksum or digest(spec)!=key:raise ValueError("unbound shirt observations")
    chunks(dest,manifest,len(meta["frames"]))
    return dest,manifest


def load(db,meta,signals):
    match=archive(db,meta,signals["checksum"])
    if not match:return
    dest,manifest=match
    people={p["uid"] for p in lineup(db,meta)}
    total=len(meta["frames"])//6*6
    seen=set()
    out=[]
    for start in range(0,total,360):
        end=min(total,start+360)
        record=json.loads(gzip.decompress((dest/f"{start:06d}.json.gz").read_bytes()))
        if record["index"]!=[dest.name,start,end]:raise ValueError("unknown shirt block")
        for r in record["readings"]:
            pos=(r["tick"],r["x"],r["y"])
            if (not all(type(v)==int for v in pos) or not start<=pos[0]<end
                    or not 0<pos[1]<960 or not 0<pos[2]<540 or pos in seen
                    or not all(r[k] is None or type(r[k])==int and r[k] in people for k in ("exact","candidate"))
                    or r["kind"]!="caption" or type(r["star"])!=bool or type(r["conflict"])!=bool
                    or not 0<=r["q"]<=1 or r["exact"] and r["q"]<.8
                    or not np.isfinite([r["relative"],r["margin"]]).all()
                    or r["tag"] is not None and not re.fullmatch("[a-z0-9]{3,20}",r["tag"])):
                raise ValueError("bad overhead shirt observation")
            seen.add(pos)
            out.append(r)
    return dict(checksum=digest(manifest),spec=manifest["spec"],readings=out)


def collect(db,source,meta,signals,labels):
    from .scouting_name_scan import guard,source_frames,resolve_twitch_hls_url
    from .scouting_caption import recognize
    from .scouting_contacts import measurement_folder
    from .recovery_signals import lexicon
    from .state_capture import load as measurements
    from .source_alignment import corrected
    from rapidocr_onnxruntime import RapidOCR
    if not sparse(meta,signals,labels):return
    guard()
    checksum=signals["checksum"]
    if checksum!=meta["scouting_provenance"]["signals"]:raise ValueError("unknown shirt input")
    reader=version()
    old=load(db,meta,signals)
    if old and old["spec"]["reader"]==reader:return old
    table,_=lexicon(db,meta)
    if not table:raise ValueError("missing fixture lexicon")
    rows=corrected(measurements(meta,measurement_folder(source)),signals)
    spec=dict(reader=reader,signals=checksum,table=digest(table))
    base=folder(db,meta,checksum)
    dest=base/digest(spec)
    dest.mkdir(parents=True,exist_ok=True)
    total=len(meta["frames"])//6*6
    blocks={}
    cv2.setNumThreads(1)
    url=ocr=None
    for start in range(0,total,360):
        guard()
        end=min(start+360,total)
        path=dest/f"{start:06d}.json.gz"
        index=[dest.name,start,end]
        if path.exists():
            try:
                raw=path.read_bytes()
                if json.loads(gzip.decompress(raw))["index"]==index:
                    blocks[str(start)]=sha256(raw).hexdigest()
                    continue
            except (OSError,ValueError,KeyError,EOFError):
                pass
        if url is None:
            url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
            ocr=RapidOCR(use_angle_cls=False,intra_op_num_threads=2,inter_op_num_threads=1)
        samples=[]
        for t,im in enumerate(source_frames(url,meta["start"]+start/6,end-start),start):
            samples.extend(patches(im,rows[5*t+2-t%2][3],t))
        readings=recognize(samples,ocr,table,guard)
        guard()
        raw=gzip.compress(encode(dict(index=index,readings=readings)),compresslevel=2,mtime=0)
        temp=path.with_suffix(".partial")
        temp.write_bytes(raw)
        temp.replace(path)
        blocks[str(start)]=sha256(raw).hexdigest()
        print(meta["id"],end,total,len(readings),sum(bool(r["exact"] or r["candidate"]) for r in readings),flush=True)
    guard()
    if reader!=version() or digest(lineup(db,meta))!=signals["spec"]["lineup"]:
        raise ValueError("roster or reader changed during shirt scan")
    temp=dest/"manifest.partial"
    temp.write_bytes(encode(dict(spec=spec,blocks=blocks)))
    temp.replace(dest/"manifest.json")
    tmp=base/"active.partial"
    tmp.write_text(dest.name,encoding="ascii")
    tmp.replace(base/"active.txt")
    return load(db,meta,signals)
