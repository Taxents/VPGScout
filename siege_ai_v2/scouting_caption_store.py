"""Resume a fixture-scoped caption and controller colour pass without storing images."""
from collections import defaultdict, Counter
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re
import cv2
import numpy as np
from .recovery_signals import encode,digest,location,lineup,lexicon,load as primary
from .scouting_caption import recognize,targets
from .scouting_name_scan import guard,source_frames,resolve_twitch_hls_url


def version():
    return sha256(b"".join(Path(__file__).with_name(k).read_bytes() for k in (
        "scouting_caption_store.py","scouting_caption.py","recovery_ctc.py",
        "scouting_nameplates.py","source_alignment.py"))).hexdigest()


def folder(db,meta,signals):
    return location(db,meta)/"labels"/signals["checksum"]


def load(db,meta,signals):
    base=folder(db,meta,signals)
    if not (base/"active.txt").is_file():return
    key=(base/"active.txt").read_text(encoding="ascii")
    if not re.fullmatch("[a-f0-9]{64}",key):raise ValueError("invalid label revision")
    src=base/key
    manifest=json.loads((src/"manifest.json").read_bytes())
    spec=manifest["spec"]
    if spec["signals"]!=signals["checksum"] or key!=digest(spec):
        raise ValueError("wrong caption input")
    roster={r["uid"] for r in lineup(db,meta)}
    visible={(t,c,u,v) for t,i,c,q,u,v in signals["marks"]}
    result=dict(spec=spec,checksum=digest(manifest),readings=[],colours=[])
    n=len(meta["frames"])//6*6
    for start in range(0,n,360):
        end=min(start+360,n)
        raw=(src/f"{start:06d}.json.gz").read_bytes()
        if sha256(raw).hexdigest()!=manifest["blocks"][str(start)]:
            raise ValueError("damaged label measurements")
        block=json.loads(gzip.decompress(raw))
        if block["index"]!=[key,start,end]:raise ValueError("wrong label time")
        for r in block["readings"]:
            if (not start<=r["tick"]<end or
                (r["tick"],r["colour"],r["x"],r["y"]+10) not in visible
                or r["kind"] not in ("caption","platform")
                or not all(r[k] is None or r[k] in roster for k in ("exact","candidate"))
                or r["tag"] is not None and not re.fullmatch("[a-z0-9]{3,20}",r["tag"])
                or not 0<=r["q"]<=1 or r["exact"] and r["q"]<.8
                or type(r["conflict"])!=bool or not np.isfinite([r["relative"],r["margin"]]).all()):
                raise ValueError("unbound HUD label")
            result["readings"].append(r)
        for t,c,x,y,values in block["colours"]:
            if (not start<=t<end or (t,c,x,y) not in visible or len(values)!=6
                    or any(type(j)!=int or not 0<=j<=255 for j in values)):
                raise ValueError("unbound controller colour")
            result["colours"].append([t,c,x,y,values])
    return result


def colours(frame,marks):
    """Core and surrounding colour at the source resolution, for in-fixture calibration."""
    coords=sorted({(t,c,u,v) for t,k,c,q,u,v in marks if q>=.68 and 5<=u<955 and 5<=v<535})
    if not coords:return []
    positions=np.array([[u,v] for t,c,u,v in coords])
    x,y=np.rint((positions+.5)*4/3-.5).astype(int).T
    # Match the colored interior of the down-pointing triangle before
    # resampling, then keep the surrounding colour to account for compression.
    core=frame[y[:,None]+np.array([-2,-2,-2,-1,-1,-1,-1,-1,0,0,0,1]),
               x[:,None]+np.array([-1,0,1,-2,-1,0,1,2,-1,0,1,0])]
    edge=frame[y[:,None]+np.array([-3,-3,-1,-1,0,0,2,2]),
               x[:,None]+np.array([-4,4,-4,4,-3,3,-2,2])]
    features=np.concatenate([np.median(core,1),np.median(edge,1)],axis=1).round().astype(int)
    return [[*row,v] for row,v in zip(coords,features.tolist(),strict=True)]


def collect(db,source,meta,signals=None,*,refresh=False):
    from .scouting_instruments import load as instruments
    from rapidocr_onnxruntime import RapidOCR
    guard()
    cv2.setNumThreads(1)
    if signals is None:signals=primary(db,meta,source=source)
    if not signals:raise ValueError("missing camera source")
    if meta.get("scouting_provenance",{}).get("signals",signals["checksum"])!=signals["checksum"]:
        raise ValueError("unbound controller evidence")
    board=signals.get("instruments") or instruments(db,meta)
    if not board:raise ValueError("missing controller panel")
    source_hash=signals["checksum"]
    reader=version()
    if not refresh:
        done=load(db,meta,signals)
        if done and done["spec"]["reader"]==reader and done["spec"]["board"]==board["checksum"]:
            return done
    marks=defaultdict(list)
    for row in signals["marks"]:marks[row[0]].append(row)
    stars={r["t"]:r["stars"] for r in board["rows"] if r.get("stars")}
    table,_=lexicon(db,meta)
    if not table:raise ValueError("missing fixture lexicon")
    spec=dict(reader=reader,signals=source_hash,table=digest(table),board=board["checksum"])
    base=folder(db,meta,signals)
    dest=base/digest(spec)
    dest.mkdir(parents=True,exist_ok=True)
    total=len(meta["frames"])//6*6
    blocks={}
    url=ocr=None
    for start in range(0,total,360):
        guard()
        end=min(start+360,total)
        path=dest/f"{start:06d}.json.gz"
        index=[dest.name,start,end]
        if path.is_file() and not refresh:
            try:
                raw=path.read_bytes()
                if json.loads(gzip.decompress(raw))["index"]==index:
                    blocks[str(start)]=sha256(raw).hexdigest()
                    continue
            except (OSError,ValueError,KeyError,EOFError):
                pass
        readings=[]
        palette=[]
        if any(marks.get(t) for t in range(start,end)):
            if url is None:
                url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
                ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
            samples=[]
            for t,frame in enumerate(source_frames(url,meta["start"]+start/6,end-start),start):
                samples.extend(targets(frame,marks[t],stars.get(t,())))
                palette.extend(colours(frame,marks[t]))
            readings=recognize(samples,ocr,table,guard)
        data=dict(index=index,readings=readings,colours=palette)
        raw=gzip.compress(encode(data),compresslevel=2,mtime=0)
        temp=path.with_suffix(".partial")
        temp.write_bytes(raw)
        temp.replace(path)
        blocks[str(start)]=sha256(raw).hexdigest()
        print(meta["id"],end,total,len(readings),sum(bool(r["exact"]) for r in readings),flush=True)
    guard()
    if reader!=version() or digest(lineup(db,meta))!=signals["spec"]["lineup"]:
        raise ValueError("roster or reader changed during source pass")
    temp=dest/"manifest.partial"
    temp.write_bytes(encode(dict(spec=spec,blocks=blocks)))
    temp.replace(dest/"manifest.json")
    temp=base/"active.partial"
    temp.write_text(dest.name,encoding="ascii")
    temp.replace(base/"active.txt")
    return load(db,meta,signals)
