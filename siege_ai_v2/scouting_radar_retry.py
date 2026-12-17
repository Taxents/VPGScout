"""Recover a low-opacity HUD if the first pass cannot seed tracking.

Require a verified fixture and a recognised marker layout. The retry uses the
same five-frame model as the full solve. Merge the two sets only once. Never
treat the retry as independent confirmation in later processing.
"""
from pathlib import Path
import subprocess
import numpy as np
from .scouting_refresh import digest
from .source_alignment import seek
from .recovery_radar import model,stream
from .scouting_name_scan import guard

def weights_for(layout):
    if layout not in ("white","discs","triangles"):
        raise ValueError("unrecognised HUD layout")
    return Path(__file__).with_name("models")/f"recovery-{layout}-v1.pt"


def crops(url,start,n):
    from .hls_streamer import find_ffmpeg_exe
    begin,filters=seek(start,6)
    cmd=[find_ffmpeg_exe(),"-nostdin","-loglevel","error","-rw_timeout","15000000",
         "-ss",str(begin),"-threads","2","-i",url,"-an","-filter_threads","1",
         "-vf",filters+",scale=1280:720,crop=224:128:528:566","-frames:v",str(n),
         "-pix_fmt","bgr24","-f","rawvideo","pipe:1"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        try:
            for i in range(n):
                if i%60==0:guard()
                buf=proc.stdout.read(224*128*3)
                if len(buf)!=224*128*3:raise OSError("incomplete HUD")
                yield np.frombuffer(buf,np.uint8).reshape((128,224,3))
            if proc.wait(timeout=20):raise OSError("radar decoder failed")
        finally:
            if proc.poll() is None:proc.kill()


def retry(spec,source,root):
    from .hls_streamer import resolve_twitch_hls_url
    from .scouting_intake import source_key,version
    guard()
    if (source["coverage"]["verified"] is not True
            or any(spec[k]!=source[k] for k in spec)):
        raise ValueError("unverified HUD retry")
    weights=weights_for(source["layout"])
    from .scouting_hud import SLOPE,crop,white_discs,assign_discs
    slanted=source.get("hud_adapter")==SLOPE
    key=source_key(dict(source=source_key(spec),primary=source["checksum"],weights=digest(weights),
                   registration=source.get("hud_reader"),
                   reader=version(["scouting_radar_retry.py","recovery_radar.py",
                                   "radar_observations.py","source_alignment.py"])))
    path=root/f"hud-{key}.npz"
    receipt=path.with_suffix(".sha256")
    n=spec["duration"]*6
    if not receipt.is_file():
        from .gpu_bench import guard as budget
        budget()
        url,_=resolve_twitch_hls_url(spec["vod"],prefer_height=720)
        net=model(weights)
        if slanted:
            from collections import deque
            from .scouting_name_scan import source_frames
            queue=deque()
            def images():
                for im in source_frames(url,spec["start"],n):
                    queue.append(white_discs(im[550:710,512:768]))
                    yield crop(im)
            rows=[assign_discs(row,queue.popleft(),include=False)
                  for row in stream(net,images(),budget)]
            if queue:raise ValueError("unbound HUD retry")
        else:
            rows=list(stream(net,crops(url,spec["start"],n),budget))
        if len(rows)!=n:raise ValueError("incomplete second HUD")
        tmp=path.with_suffix(".partial")
        with tmp.open("wb") as file:
            np.savez_compressed(file,key=key,points=np.concatenate(rows),
                    offsets=np.cumsum([0]+list(map(len,rows))))
        guard()
        tmp.replace(path)
        tmp.write_text(digest(path),encoding="ascii")
        tmp.replace(receipt)
    fingerprint=digest(path)
    if fingerprint!=receipt.read_text(encoding="ascii"):
        raise ValueError("damaged HUD retry")
    with np.load(path,allow_pickle=False) as data:
        a=data["points"]
        offsets=data["offsets"]
        if (str(data["key"])!=key or offsets.shape!=(n+1,) or offsets.dtype.kind not in "iu"
                or offsets[0]!=0 or offsets[-1]!=len(a) or a.dtype!=np.uint8 or a.shape[1:]!=(13,)
                or np.any(np.diff(offsets)<0) or np.any(np.diff(offsets)>56)):
            raise ValueError("unbound HUD retry")
        return np.split(a,offsets[1:-1]),dict(key=key,digest=fingerprint,
                layout=source["layout"],weights=digest(weights))
