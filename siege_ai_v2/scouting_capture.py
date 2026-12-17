"""Bounded, ordered 30 Hz capture for the offline scouting importer.

The reader thread owns the pipe, CPU preparation runs ahead of one inference
thread, and the original numerical detectors stay in charge. A minute becomes
visible only after a successful decode, guard check and complete row count.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess
import time
import cv2
import numpy as np
from .state_capture import motion
from .source_alignment import seek
from .pixel_evidence import restore_hud
from .second_camera import shirt
from .field_registration import markings


def prepare(t,image,slanted=False,keep_mask=False):
    gray=cv2.cvtColor(cv2.resize(image,(480,270)),cv2.COLOR_BGR2GRAY)
    full=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    if slanted:
        from .scouting_hud import crop
        hud=crop(image)
    else:
        hud=restore_hud(image)
    small=cv2.resize(image,(960,540),interpolation=cv2.INTER_AREA) if t%2==0 else None
    mask=lines=None
    if t%5==2:
        mask=markings(image)
        segments=cv2.HoughLinesP(mask,1,np.pi/180,40,minLineLength=65,maxLineGap=8)
        lines=[] if segments is None else segments.reshape(-1,4)[:24].tolist()
    packed=image,gray,hud,full,small,lines
    return (*packed,mask) if keep_mask else packed


def feature(left,centre,right):
    image,_,_,gray,_,_=centre[:6]
    return cv2.merge((image,cv2.absdiff(left[3],gray),cv2.absdiff(right[3],gray)))


def batches(stream,first,end,lo,hi,pool,*,size=12,slanted=False,keep_mask=False):
    """Keep one batch in flight and three neighbouring frames on each side."""
    if not 0<=first<=lo<hi<=end or size<1:raise ValueError("invalid video block")
    def pull(i):
        image=np.empty((720,1280,3),np.uint8)
        if stream.readinto(image)!=image.nbytes:raise OSError(f"video ended at {i}")
        return image
    def read(a,b):
        work={}
        for i in range(a,b):
            im=pull(i)
            if lo-3<=i<hi+3:
                work[i]=(pool.submit(prepare,i,im,slanted,True) if keep_mask else
                         pool.submit(prepare,i,im,True) if slanted else pool.submit(prepare,i,im))
        return work
    pending={}
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix="broadcast") as pipe:
        cursor=first
        future=None
        for a in range(lo,hi,size):
            b=min(hi,a+size)
            if future is None:
                cursor=min(end,b+3)
                future=pipe.submit(read,first,cursor)
            pending.update(future.result())
            future=None
            if b<hi:
                stop=min(end,b+size+3)
                future=pipe.submit(read,cursor,stop)
                cursor=stop
            else:
                future=pipe.submit(read,cursor,end)
            images={t:item.result() for t,item in pending.items()}
            indices=list(range(a,b))
            start=max(a-3,first)
            finish=min(b+3,end)
            if not all(i in images for i in range(start,finish)):
                raise ValueError("camera context incomplete")
            yield indices,images
            pending={t:item for t,item in pending.items() if t>=b-3}
        future.result()


def observe(indices,images,nets,pool,guard,*,slanted=False):
    from . import fast_players,temporal_ball
    from .pair_shapes import infer
    radar,people,ball=nets
    low,high=min(images),max(images)
    def frame(t):return images[min(high,max(low,t))]
    def flow(t):return motion(frame(t-1)[1],frame(t)[1])
    def inputs(t):return feature(frame(t-3),frame(t),frame(t+3))
    guard()
    features=[pool.submit(inputs,t) for t in indices]
    velocities=[pool.submit(flow,t) for t in indices]
    if slanted:
        from .scouting_hud import white_discs,assign_discs
        glyphs=[pool.submit(white_discs,images[t][0][550:710,512:768]) for t in indices]
    bodies=iter(fast_players.detect(people,[images[t][4] for t in indices if t%2==0],.28))
    hud=infer(radar,[frame(t)[2] for t in range(indices[0]-1,indices[-1]+2)],guard)[1:-1]
    peaks=temporal_ball.peaks(ball,[f.result() for f in features])
    rows=[]
    for i,t in enumerate(indices):
        im,_,_,_,_,lines=images[t][:6]
        if slanted:hud[i]=assign_discs(hud[i],glyphs[i].result())
        players=None if t%2 else [p+shirt(im,p) for p in next(bodies)]
        rows.append([velocities[i].result(),peaks[i],
                     [p[:5].tolist() for p in hud[i] if max(p[2:5])>=130],players,lines])
    return rows


@contextmanager
def decode(url,start,n):
    from .hls_streamer import find_ffmpeg_exe
    begin,filters=seek(start,30)
    cmd=[find_ffmpeg_exe(),"-nostdin","-loglevel","error","-rw_timeout","25000000",
         "-ss",str(begin),"-threads","3","-i",url,"-an","-filter_threads","2",
         "-vf",filters+",scale=1280:720","-frames:v",str(n),"-pix_fmt","bgr24","-f","rawvideo","pipe:1"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        try:
            yield proc.stdout
            if proc.wait(timeout=20):raise OSError("incomplete camera decode")
        finally:
            if proc.poll() is None:proc.kill()
            proc.stdout.close()


def detectors(triangles=False):
    import torch
    from . import fast_players,temporal_ball
    from .temporal_radar import TemporalRadar
    net=TemporalRadar().to("cuda",memory_format=torch.channels_last).eval()
    weights="pair-triangles-v1.pt" if triangles else "pair-discs-v1.pt"
    net.load_state_dict(torch.load(Path(__file__).with_name("models")/weights,
                                   weights_only=True,map_location="cpu"))
    return net,fast_players.load(),temporal_ball.load("cuda")


def capture(d,path,heartbeat=lambda:None,*,overlap=None):
    import torch
    from .hls_streamer import resolve_twitch_hls_url
    from .gpu_bench import guard
    guard()
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    count=len(d["frames"])//6*30
    spec=dict(vod=str(d["vod"]),start=d["start"],hz=30,count=count,version=1)
    path=Path(path)
    path.mkdir(exist_ok=True,parents=True)
    meta=path/"source.json"
    if meta.exists() and json.loads(meta.read_bytes())!=spec:raise ValueError("different source")
    meta.write_text(json.dumps(spec))
    from .scouting_hud import SLOPE,MODES
    mode=(d.get("source_screen") or {}).get("hud_adapter")
    slanted=mode==SLOPE
    nets=detectors(True) if mode in MODES else detectors()
    url,height=resolve_twitch_hls_url(spec["vod"],prefer_height=720)
    print("Camera",spec,height,flush=True)
    start=time.monotonic()

    def save(lo,rows):
        hi=min(count,lo+1800)
        if len(rows)!=hi-lo:raise OSError("incomplete measurement block")
        guard()
        dest=path/f"{lo:06d}.json.gz"
        buf=json.dumps(rows,separators=(",",":")).encode()
        raw=gzip.compress(buf,compresslevel=2,mtime=0)
        tmp=dest.with_suffix(".partial")
        tmp.write_bytes(raw)
        tmp.replace(dest)
        if overlap is not None:overlap.checkpoint(lo,rows,raw)
        print(spec["vod"],hi,"/",count,round(time.monotonic()-start,1),flush=True)

    with ThreadPoolExecutor(max_workers=4,thread_name_prefix="vision") as pool:
        if overlap is not None:
            # One continuous decode, preserving the same three-frame context,
            # 12-image batches, and independently resumable minute records.
            lo,rows=0,[]
            with decode(url,spec["start"],count) as pipe:
                for indices,images in batches(pipe,0,count,0,count,pool,slanted=slanted,keep_mask=True):
                    if indices[0]%180==0:guard()
                    rows.extend(observe(indices,images,nets,pool,heartbeat,slanted=slanted))
                    overlap.observe(indices,images)
                    if len(rows)>=1800 or indices[-1]==count-1:
                        save(lo,rows)
                        lo+=len(rows)
                        rows=[]
            if lo!=count:raise OSError("incomplete camera")
            overlap.finish()
            return
        for lo in range(0,count,1800):
            guard()
            dest=path/f"{lo:06d}.json.gz"
            if dest.is_file():continue
            hi=min(count,lo+1800)
            first=max(0,lo-30)
            end=min(count,hi+30)
            rows=[]
            with decode(url,spec["start"]+first/30,end-first) as stream:
                for indices,images in batches(stream,first,end,lo,hi,pool,slanted=slanted):
                    if (indices[0]-lo)%180==0:guard()
                    rows.extend(observe(indices,images,nets,pool,heartbeat,slanted=slanted))
            save(lo,rows)
