"""Train an appearance specialist on manually located Clubs balls.

Only use the listed first-half frames. All nearby players and indicators
are negatives outside a generous exclusion zone. Keep no image crops.
"""
import json
import time
from pathlib import Path
import cv2
import numpy as np
import torch
from torch.nn import functional as F
from .camera_ball import BallNet
from .scouting_name_scan import guard,source_frames
from .hls_streamer import resolve_twitch_hls_url
from .scouting_refresh import digest
from .recovery_benchmark import LAB

ANNOTATIONS=Path(__file__).with_name("models")/"ball-dark-labels.json"
PARENT=ANNOTATIONS.with_name("camera-ball-v3.pt")
SEED=20551214


def examples(annotations,rng,miner=None):
    pts={t:(x,y) for t,x,y in annotations['points']}
    first,last=min(pts),max(pts)
    if (len(pts)!=len(annotations['points']) or len(pts)<80 or not 300<=first<last<2640):
        raise ValueError("unbound calibration points")
    url,_=resolve_twitch_hls_url(annotations['vod'],prefer_height=720)
    pos,neg=[],[]
    # Decode once through a consistent first-half clock.
    for t,im in enumerate(source_frames(url,annotations['start']+50,last-299),300):
        if t not in pts:continue
        x,y=pts[t]
        def tile(u,v):return im[v-48:v+48,u-48:u+48].copy()
        if not (48<=x<=1232 and 48<=y<=672):raise ValueError("unbound camera location")
        pos.append(tile(x,y))
        if miner is not None:
            # The entire frame contains a single marked ball. Mine false
            # detections away from it, including faces, studs, flags and HUD.
            from .scouting_ball_scan import peaks
            for u,v,score in peaks(miner,im[None].copy())[0]:
                u=max(48,min(1232,round(u*4/3)))
                v=max(48,min(672,round(v*4/3)))
                if max(abs(x-u),abs(y-v))>=61:
                    neg.extend([tile(u,v)]*3)
        # Indicators, bright hair and bright boots on grass are hard negatives.
        ys,xs=np.where((im[:,:,0].astype(int)>im[:,:,1].astype(int)-9)|
                       (im[:,:,2].astype(int)>im[:,:,1].astype(int)+12))
        for idx in rng.integers(len(xs),size=95):
            u,v=int(xs[idx]),int(ys[idx])
            if not (48<=u<=1232 and 62<=v<=672) or max(abs(x-u),abs(y-v))<61:continue
            neg.append(tile(u,v))
            if len(neg)>=len(pos)*(42 if miner is not None else 28):break
        for u,v in rng.integers([60,80],[1220,670],size=(6,2)):
            if max(abs(x-u),abs(y-v))>=61:neg.append(tile(u,v))
    if len(pos)!=len(pts) or len(neg)<len(pts)*12:
        raise ValueError("missing camera calibration examples")
    print("Crops",len(pos),len(neg),flush=True)
    return [torch.from_numpy(np.stack(arr)).to("cuda").permute(0,3,1,2)for arr in (pos,neg)]



def train(dest,steps=1100,mine=None):
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:raise RuntimeError('GPU busy')
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    torch.backends.cudnn.allow_tf32=True
    cv2.setNumThreads(1)
    start=time.monotonic()
    from .camera_ball import load
    miner=load("cuda",mine) if mine is not None else None
    pos,neg=examples(json.loads(ANNOTATIONS.read_bytes()),np.random.default_rng(SEED),miner)
    net=BallNet()
    net.load_state_dict(torch.load(mine or PARENT,weights_only=True,map_location='cpu'))
    net.train().to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(net.parameters(),lr=.002)
    lr=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.0014 if mine else .002,total_steps=steps,pct_start=.1)
    batch=48
    yy,xx=torch.meshgrid(*([torch.arange(64,device='cuda')]*2),indexing='ij')
    def rand(*shape):return torch.rand((batch,*shape),device='cuda')
    for step in range(steps):
        if step%100==0:guard()
        imgs=torch.cat([v[torch.randint(len(v),(batch//2,),device='cuda')] for v in (pos,neg)]).float()
        scale=.77+rand(1,1)*.47 if mine else .69+rand(1,1)*.6
        cx,cy=16+rand(1,1)*32,16+rand(1,1)*32
        sx=(xx-cx)*scale*torch.sign(rand(1,1)-.5)
        sy=(yy-cy)*scale
        grid=torch.stack((sx+.5,sy+.5),dim=-1)/48
        inp=F.grid_sample(imgs,grid,align_corners=False,padding_mode='border')
        inp=(inp-112)*(.78+rand(1,1,1)*.48)+(rand(1,1,1)-.5)*35+(rand(3,1,1)-.5)*17
        inp+=torch.randn_like(inp)*2
        logits=net((inp/64).contiguous(memory_format=torch.channels_last))[:,0]
        d2=(xx[::2,::2]-cx)**2+(yy[::2,::2]-cy)**2
        d2[batch//2:]=1e6
        target=(d2<=4).float()
        loss=F.binary_cross_entropy_with_logits(logits,target,reduction='none')
        loss=(loss*(1-(-loss).exp()).square()*torch.where(target>0,5.,(d2>=10).float()))[:,3:-3,3:-3].mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        lr.step()
        if step%150==0:print(step,loss.item(),time.monotonic()-start,flush=True)
    if not torch.isfinite(loss):raise ValueError('Non-finite training loss')
    guard()
    path=Path(dest)
    tmp=path.with_suffix(".partial")
    torch.save(net.eval().cpu().state_dict(),tmp)
    tmp.replace(path)
    report=dict(weights=digest(path),labels=digest(ANNOTATIONS),parent=digest(mine or PARENT),seed=SEED,
                positives=len(pos),negatives=len(neg),steps=steps,loss=loss.item(),
                seconds=time.monotonic()-start,reserved_mib=torch.cuda.max_memory_reserved()//2**20)
    path.with_suffix(".json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(report,flush=True)


if __name__=="__main__":
    train(LAB/"dark.pt")
    train(LAB/"dark-mined.pt",850,mine=LAB/"dark.pt")
