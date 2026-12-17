"""Learn from high-visibility HUD passages plus real grass. Development use only."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import cv2
import numpy as np
import torch
from torch.nn import functional as F
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .pair_shapes import infer
from .recovery_radar import PARENT,model,stream
from .scouting_audit import ROOT

LAB=ROOT/"validation"/"recovery-20261214"
SEED=160722
TRAIN=("2953180100",1340,380)
TRIANGLES=("2952239231",5017,380)


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def target(rows,t):
    """Treat uncertain pixels as unlabelled. Require consistent adjacent detections."""
    y=np.zeros((128,224),np.uint8)
    y[:11]=y[117:]=255
    y[:,:13]=y[:,211:]=255
    centres=[]
    for p in rows[t].astype(int):
        x,v=p[:2]
        cv2.circle(y,(x,v),4,255,-1)
        k=2+int(np.argmax(p[2:5]))
        if p[k]<204:continue
        if k==3 and (p[12]-p[11]<12 or p[12]-p[10]<8):continue
        if k!=4 and not all(any(np.linalg.norm(q[:2]-p[:2])<=4 for q in rows[u] if q[k]>155)
                            for u in [t-1,t+1]):continue
        centres.append((x,v,{2:4,3:1,4:2}[k]))
    numbers=[sum(k==label for x,v,k in centres) for label in (1,4,2)]
    if not (8<=numbers[0]<=11 and 7<=numbers[1]<=11 and numbers[2]<=1):
        return
    for x,v,k in centres:
        if sum((x-a)**2+(v-b)**2<18 for a,b,_ in centres)==1:
            cv2.circle(y,(x,v),1,k,-1)
    return y


def prepare(source,parent):
    vod,start,seconds=source
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    raw=list(crops(url,start,seconds,hz=6))
    grass=list(crops(url,start,100,hz=6,left=276))
    teacher=TemporalRadar().to("cuda",memory_format=torch.channels_last).eval()
    teacher.load_state_dict(torch.load(parent,weights_only=True,map_location="cpu"))
    rows=infer(teacher,raw,guard)
    ids=[]
    labels=[]
    for i in range(2,len(rows)-2):
        if i%360==0:guard()
        y=target(rows,i)
        if y is not None:
            labels.append(y)
            ids.append(i)
    print("Teacher windows",len(ids),flush=True)
    if len(ids)<150:raise ValueError("insufficient clear examples")
    def tensor(frames):
        return torch.from_numpy(np.stack(frames)).to("cuda").permute(0,3,1,2)
    return tensor(raw),tensor(grass),torch.tensor(ids,device="cuda"),torch.from_numpy(np.stack(labels)).to("cuda")


def train(dest,steps,triangles=False):
    guard()
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<3*1024**3:
        raise RuntimeError("no suitable idle GPU")
    parent=PARENT.with_name("pair-triangles-v1.pt") if triangles else PARENT
    source=TRIANGLES if triangles else TRAIN
    optimize(dest,steps,source,parent,prepare(source,parent))


def optimize(dest,steps,source,parent,prepared,*,metadata=None):
    raw,bg,ids,labels=prepared
    net=model(parent=parent)
    opt=torch.optim.AdamW(net.parameters(),lr=.00012)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00037,total_steps=steps,pct_start=.1)
    start=time.monotonic()
    curves=[]
    n=12
    for i in range(steps):
        if i%60==0:guard()
        sel=torch.randint(len(ids),(n,),device="cuda")
        ts=torch.arange(-2,3,device="cuda")
        if i%2:ts=ts.flip(0)
        scene=raw[ids[sel,None]+ts].float()
        under=bg[torch.randint(len(bg)-4,(n,1),device="cuda")+2+ts].float()
        alpha=(.095+.58*torch.rand(n,1,1,1,1,device="cuda")**2) if i%5 else 1.
        u=(under+(scene-under)*alpha).flatten(1,2)
        u+=torch.randn_like(u)*1.25
        u+=torch.randn(n,3,1,1,device="cuda").repeat(1,5,1,1)*3
        y=labels[sel].long()
        # Real player kits, lines, shadows and broadcast overlays all occur in negatives.
        u[-2:]=under[-2:].flatten(1,2)
        y[-2:]=0
        if i%4<2:u,y=u.flip(3),y.flip(2)
        with torch.autocast("cuda",dtype=torch.bfloat16):
            sh,_=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
            ce=F.cross_entropy(sh,y,ignore_index=255,reduction="none")
            weight=torch.where(y==2,12.,torch.where(y>0,7.,1.))
            loss=(ce*(1-(-ce).exp())*weight).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%300==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError("invalid training loss")
            curves.append((i,round(loss.item(),6),round(time.monotonic()-start,2)))
            print(curves[-1],flush=True)
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix(".partial")
    torch.save(net.eval().cpu().state_dict(),tmp)
    tmp.replace(dest)
    stats=dict(parent=digest(parent),weights=digest(dest),seed=SEED,steps=steps,train=source,
               windows=len(ids),curves=curves,reserved_mib=torch.cuda.max_memory_reserved()//2**20)
    if metadata:stats.update(metadata)
    dest.with_suffix(".json").write_text(json.dumps(stats,indent=2),encoding="utf8")


def scan(net,vod,start,duration,left=528):
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    rows=list(stream(net,crops(url,start,duration,hz=6,left=left),guard))
    if len(rows)!=duration*6:raise ValueError("incomplete HUD")
    counts=np.array([np.sum(p[:,2:5]>=180,axis=0) for p in rows])
    print(vod,start,left,counts.mean(0).round(2),"two sides",int(np.sum(np.all(
        (counts[:,:2]>=8)&(counts[:,:2]<=11),axis=1))),"overfull",int(np.sum(np.any(counts[:,:2]>11,axis=1))),len(rows),flush=True)
    return rows


def capture(path,weights,vod,start,duration,left=528):
    guard()
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    obs=scan(model(weights),vod,start,duration,left)
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix(".partial")
    with tmp.open("wb") as file:
        np.savez_compressed(file,points=np.concatenate(obs),offsets=np.cumsum([0]+list(map(len,obs))),
                            vod=vod,start=start,hz=6,left=left,weights=digest(weights))
    tmp.replace(path)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--weights",type=Path,default=LAB/"discs.pt")
    parser.add_argument("--steps",type=int,default=3600)
    parser.add_argument("--triangles",action="store_true")
    parser.add_argument("--scan",nargs=4,metavar=("NAME","VOD","START","DURATION"))
    parser.add_argument("--left",type=int,default=528)
    args=parser.parse_args()
    if args.scan:
        name,vod,start,duration=args.scan
        capture(LAB/(name+".npz"),args.weights,vod,int(start),int(duration),args.left)
    else:
        if args.triangles and args.weights==LAB/"discs.pt":
            parser.error("use an independent output for the triangle reader")
        train(args.weights,args.steps,args.triangles)
