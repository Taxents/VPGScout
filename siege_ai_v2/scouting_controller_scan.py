"""Collect controller triangles at detected bodies on the source frame grid."""
import gzip
import hashlib
import json
from pathlib import Path
import sys
import cv2
from .scouting_audit import TRIALS
from .scouting_contacts import measurement_files
from .scouting_name_scan import guard,source_frames
from .overhead import marker


def frame_marks(rows,i,t,frame):
    image=cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
    for k,body in enumerate(rows[i*5+2-i%2][3]):
        if body[3]<.56:
            continue
        hit=marker(image,*body[:3])
        if hit:
            yield [t,k,*hit]


def block(payload,first,rev):
    rows=json.loads(gzip.decompress(payload))
    if not rows or len(rows)%5 or len(rows)>1800:
        raise ValueError("invalid camera block")
    spec=dict(revision=rev,first=first,end=first+len(rows)//5,version=1,
              block=hashlib.sha256(payload).hexdigest())
    return rows,spec


def save_marks(target,spec,found):
    target.parent.mkdir(exist_ok=True,parents=True)
    temp=target.with_suffix(".partial")
    temp.write_text(json.dumps(dict(spec=spec,marks=found),separators=(",",":")),encoding="utf8")
    temp.replace(target)


def scan(source,offline=False):
    guard()
    cv2.setNumThreads(1)
    raw=(source/"timeline.json").read_bytes()
    meta=json.loads(raw)
    rev=hashlib.sha256(raw).hexdigest()
    if rev!=json.loads((source/"manifest.json").read_bytes())["revision"] or meta["fps"]!=6:
        raise ValueError("unbound source")
    files=measurement_files(source,meta)
    if not files:
        raise ValueError("missing camera measurements")
    folder=source.parent.parent/"scouting-controllers"/rev
    folder.mkdir(exist_ok=True,parents=True)
    from .hls_streamer import resolve_twitch_hls_url
    url=None
    for j,path in enumerate(files[1:]):
        guard()
        payload=path.read_bytes()
        first=j*360
        rows,spec=block(payload,first,rev)
        n=len(rows)//5
        target=folder/f"{first:06d}.json"
        if target.is_file():
            try:
                cached=json.loads(target.read_bytes())
                if cached["spec"]==spec and isinstance(cached["marks"],list):
                    continue
            except (ValueError,TypeError,KeyError):
                pass
        if offline:
            raise FileNotFoundError("missing controller observations")
        if not url:
            url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
        found=[]
        for i,frame in enumerate(source_frames(url,meta["start"]+first/6,n)):
            t=first+i
            if not meta["frames"][t]["live"]:
                continue
            found.extend(frame_marks(rows,i,t,frame))
        save_marks(target,spec,found)
        print(source.name,first+n,len(found),flush=True)


if __name__=="__main__":
    try:
        for name in sys.argv[1:]:
            scan(TRIALS/name)
    except InterruptedError:
        raise SystemExit(75)
