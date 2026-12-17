"""Second, contrasting ball appearance model. Record numerical peaks only."""
from hashlib import sha256
import gzip
import json
from pathlib import Path
import time
import numpy as np
from .recovery_signals import source_id,location,encode,digest
from .scouting_refresh import digest as file_hash

WEIGHTS=Path(__file__).with_name("models")/"ball-dark-v1.pt"
BLOCK=1800


def identity(meta,blocks):
    reader=[file_hash(Path(__file__).with_name(f)) for f in (
        "scouting_ball_scan.py","camera_ball.py","scouting_capture.py","source_alignment.py","hls_streamer.py")]
    return dict(source=source_id(meta),camera=blocks,weights=file_hash(WEIGHTS),reader=reader,hz=30)


def peaks(net,batch):
    import torch
    from torch.nn import functional as F
    with torch.inference_mode():
        param=next(net.parameters())
        x=torch.from_numpy(batch).to(param.device).permute(0,3,1,2).to(param.dtype)
        heat=net((x-112)/64).sigmoid()
        h,w=heat.shape[-2:]
        heat[:,:,:int(.06*h)]=0
        heat[:,:,int(.95*h):]=0
        heat[:,:,:int(.15*h),:int(.18*w)]=0
        heat[:,:,int(.86*h):,:int(.27*w)]=0
        heat[:,:,int(.86*h):,int(.73*w):]=0
        heat[:,:,:,:6]=0
        heat[:,:,:,-6:]=0
        values,idx=(heat*(F.max_pool2d(heat,5,1,2)==heat)).flatten(1).topk(8)
        out=torch.stack([(idx%w).float()*960/w,(idx//w).float()*540/h,values],-1)
        return [[[u,v,round(q,4)] for u,v,q in row if q>=.25] for row in out.cpu().tolist()]


def read_block(path,index,checksum=None):
    raw=path.read_bytes()
    if checksum is not None and sha256(raw).hexdigest()!=checksum:raise ValueError("damaged ball scan")
    block=json.loads(gzip.decompress(raw))
    if (block.get("index")!=index or len(block["rows"])!=index[2]-index[1]
            or digest(block["rows"])!=block["checksum"]):
        raise ValueError("wrong ball scan")
    return block["rows"]


def load(db,meta,blocks):
    spec=identity(meta,blocks)
    path=location(db,meta)/"appearance"/digest(spec)
    manifest=path/"manifest.json"
    if not manifest.is_file():return
    m=json.loads(manifest.read_bytes())
    if m["spec"]!=spec:raise ValueError("unbound ball model")
    n=spec["source"]["count"]*5
    readings=[]
    for lo in range(0,n,BLOCK):
        readings.extend(read_block(path/f"{lo:06d}.json.gz",[path.name,lo,min(lo+BLOCK,n)],
                                   m["blocks"][str(lo)]))
    if len(readings)!=n:raise ValueError("incomplete appearance scan")
    return dict(rows=readings,checksum=digest(m))


def collect(db,meta,blocks):
    import torch
    from .camera_ball import load as model
    from .scouting_capture import decode
    from .scouting_name_scan import guard,resolve_twitch_hls_url
    guard()
    spec=identity(meta,blocks)
    path=location(db,meta)/"appearance"/digest(spec)
    if (path/"manifest.json").is_file():return load(db,meta,blocks)
    path.mkdir(exist_ok=True,parents=True)
    total=spec["source"]["count"]*5
    if not total or total%30 or len(blocks)!=(total+BLOCK-1)//BLOCK:raise ValueError("camera length")
    torch.set_num_threads(2)
    net=model("cuda",WEIGHTS)
    url,_=resolve_twitch_hls_url(spec["source"]["vod"],prefer_height=720)
    manifest=dict(spec=spec,blocks={})
    start=time.monotonic()
    for lo in range(0,total,BLOCK):
        guard()
        hi=min(total,lo+BLOCK)
        dest=path/f"{lo:06d}.json.gz"
        index=[path.name,lo,hi]
        if dest.exists():
            read_block(dest,index)
        else:
            rows=[]
            with decode(url,meta["start"]+lo/30,hi-lo) as stream:
                for t in range(lo,hi,12):
                    if (t-lo)%120==0:guard()
                    img=np.empty((min(12,hi-t),720,1280,3),np.uint8)
                    if stream.readinto(img)!=img.nbytes:raise OSError("incomplete appearance frame")
                    rows.extend(peaks(net,img))
            if len(rows)!=hi-lo:raise OSError("incomplete appearance block")
            guard()
            payload=encode(dict(index=index,rows=rows,checksum=digest(rows)))
            tmp=dest.with_suffix(".partial")
            tmp.write_bytes(gzip.compress(payload,compresslevel=2,mtime=0))
            tmp.replace(dest)
        manifest["blocks"][str(lo)]=file_hash(dest)
        print("Appearance",meta["id"],hi,total,round(time.monotonic()-start,1),flush=True)
    guard()
    if identity(meta,blocks)!=spec:raise ValueError("ball model changed")
    tmp=path/"manifest.partial"
    tmp.write_bytes(encode(manifest))
    tmp.replace(path/"manifest.json")
    return load(db,meta,blocks)
