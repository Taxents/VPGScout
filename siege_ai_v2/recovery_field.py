"""Source-bound geometry for shots with a missing or obscured mini-map.

Cache numerical line fits and two-way optical flow independently of the player
assignment. The same geometry can be replayed against a later match solution.
"""
from pathlib import Path
from hashlib import sha256
import gzip
import json
import cv2
import numpy as np
from .field_registration import fit_lines
from .turf_motion import prepare,displacement
from .recovery_signals import encode,digest,source_id
from .scouting_name_scan import guard,resolve_twitch_hls_url,source_frames


def windows(requested, count, pad=9):
    """Include neighbouring controls. Bound each decode and overlap one observation."""
    groups=[]
    for t in sorted(set(requested)):
        if not 0<=t<count:
            raise ValueError("outside camera duration")
        a,b=max(0,t-pad),min(count,t+pad+1)
        if groups and groups[-1][1]+24>=a:
            groups[-1][1]=b
        else:
            groups.append([a,b])
    for a,b in groups:
        while b-a>360:
            yield a,a+360
            a+=359
        yield a,b


def extract(images,start,model):
    prev=None
    fits={}
    flow={}
    for t,im in enumerate(images,start):
        nxt=prepare(im)
        if prev is not None and (d:=displacement(prev,nxt,model)):
            flow[t]=d
        prev=nxt
        if fit:=fit_lines(im,model):
            s,o,name,q=fit
            fits[t]=[s,o.tolist(),name,q]
    return fits,flow


def read_block(raw,expected):
    block=json.loads(gzip.decompress(raw))
    if block["index"]!=expected:raise ValueError("different field window")
    _,start,end=expected
    result=[]
    for key in ("lines","flow"):
        values={}
        for name,value in block[key].items():
            t=int(name)
            if not start<=t<end or len(value)!=4:raise ValueError("invalid geometry window")
            scale,origin,kind,q=value
            if (len(origin)!=2 or not np.isfinite([*origin,scale,q]).all()
                    or key=="lines" and (not .04<=scale<=.17 or not 0<=q<=1
                        or kind not in ("circle","left","right"))
                    or key=="flow" and (not .94<scale<1.06 or type(kind)!=int or kind<6
                        or q<0 or t==start)):
                raise ValueError("invalid geometry")
            values[t]=value
        result.append(values)
    return result


def requested(meta):
    count=len(meta["frames"])//6*6
    return [t for t,f in enumerate(meta["frames"][:count]) if f["live"] and
            (not f.get("transform") or f.get("supplemental_pose")
             or f.get("ball") and f["ball"][2]==7)]


def collect(db,meta,need=None,*,prepared=None):
    """Only request windows that could benefit from independent calibration."""
    guard()
    cv2.setNumThreads(1)
    model=meta["projection_model"]
    n=len(meta["frames"])//6*6
    specs=list(windows(requested(meta) if need is None else need,n))
    code=sha256(b"".join(Path(__file__).with_name(k).read_bytes() for k in (
        "field_registration.py","turf_motion.py","anonymous_projection.py","source_alignment.py",
        "scouting_name_scan.py"))).hexdigest()
    spec=dict(schema=1,reader=code,source=source_id(meta),model=model,windows=specs)
    root=db.parent/"scouting-field"/digest(source_id(meta))
    key=digest(spec)
    folder=root/key
    folder.mkdir(exist_ok=True,parents=True)
    total=sum(b-a for a,b in specs)
    url=None
    checks={}
    path=folder/"manifest.json"
    previous=json.loads(path.read_bytes())["blocks"] if path.is_file() else {}
    scanned=0
    for a,b in specs:
        guard()
        dest=folder/f"{a:06d}.json.gz"
        index=[key,a,b]
        if dest.exists():
            try:
                raw=dest.read_bytes()
                value=sha256(raw).hexdigest()
                read_block(raw,index)
                if previous.get(str(a),value)==value:
                    checks[str(a)]=value
                    scanned+=b-a
                    continue
            except (OSError,ValueError,TypeError,KeyError,EOFError):
                pass
        for attempt in range(2):
            if prepared is not None:
                lines,flow=prepared.extract(a,b,model)
                break
            if url is None:url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
            try:
                lines,flow=extract(source_frames(url,meta["start"]+a/6,b-a),a,model)
                break
            except InterruptedError:
                raise
            except OSError:
                if attempt:raise
                url=None
        raw=gzip.compress(encode(dict(index=index,lines=lines,flow=flow)),compresslevel=2,mtime=0)
        read_block(raw,index)
        tmp=dest.with_suffix(".partial")
        tmp.write_bytes(raw)
        tmp.replace(dest)
        checks[str(a)]=sha256(raw).hexdigest()
        scanned+=b-a
        print("Field",meta["id"],scanned,total,len(lines),len(flow),flush=True)
    guard()
    tmp=folder/"manifest.partial"
    tmp.write_bytes(encode(dict(spec=spec,blocks=checks)))
    tmp.replace(path)
    pointer=root/"active.partial"
    pointer.write_text(key,encoding="ascii")
    pointer.replace(root/"active.txt")
    return folder


def load(db,meta):
    root=db.parent/"scouting-field"/digest(source_id(meta))
    pointer=root/"active.txt"
    if not pointer.is_file():return
    key=pointer.read_text(encoding="ascii")
    if len(key)!=64 or any(c not in "0123456789abcdef" for c in key):raise ValueError("bad field pointer")
    folder=root/key
    manifest=json.loads((folder/"manifest.json").read_bytes())
    spec=manifest["spec"]
    if spec["source"]!=source_id(meta) or digest(spec)!=key:raise ValueError("unbound field evidence")
    fits={}
    flow={}
    for a,b in spec["windows"]:
        if not (0<=a<b<=len(meta["frames"])//6*6 and b-a<=360):raise ValueError("invalid field length")
        raw=(folder/f"{a:06d}.json.gz").read_bytes()
        if sha256(raw).hexdigest()!=manifest["blocks"][str(a)]:raise ValueError("changed field evidence")
        l,v=read_block(raw,[key,a,b])
        fits.update(l)
        flow.update(v)
    return dict(lines=fits,flow=flow,model=spec["model"],checksum=digest(manifest))


if __name__=="__main__":
    import argparse
    from .scouting_audit import DB
    from .recovery_benchmark import read,sources
    p=argparse.ArgumentParser()
    p.add_argument("fixtures",nargs="*",type=int)
    args=p.parse_args()
    paths={json.loads((s/"manifest.json").read_bytes())["fixture"]:s for s in sources()}
    for mid in args.fixtures or list(paths):
        d,_=read(paths[mid])
        print(collect(DB,d),flush=True)
