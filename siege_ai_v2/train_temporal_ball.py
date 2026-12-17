"""Train only on screened first-half centres, reserve second-half checks."""
import json
import cv2
import numpy as np
import torch
from torch.nn import functional as F
from .temporal_ball import features,peaks,model,normalize,WEIGHTS
from .ball_data import frames,read
from .baseline import LAB,digest
from .gpu_bench import guard


def triplets(period,labels):
    required=sorted({i+d for i in labels for d in (-1,0,1)})
    cache={}
    for i,frame in frames(period,required):
        cache[i]=frame
        if i-1 in labels:
            yield i-1,features(cache[i-2],cache[i-1],frame)
        for t in list(cache):
            if t<=i-2: del cache[t]


def train():
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:
        raise RuntimeError("Insufficient GPU memory")
    cv2.setNumThreads(1)
    torch.manual_seed(1973)
    rng=np.random.default_rng(1973)
    labels={}
    for name in ("ball-centres.json","contact-centres.json"):
        d=read(name)
        assert d["period"]==1 and d["sha256"]==read("pilot.json")["files"][0]["sha256"]
        for t,x,y in d["points"]:
            assert t not in labels
            labels[t]=(x,y)
    pos,neg=[],[]
    for t,img in triplets(1,labels):
        x,y=labels[t]
        padded=np.pad(img,((48,48),(48,48),(0,0)),mode="edge")
        pos.append(padded[y:y+96,x:x+96].copy())
        ys,xs=np.where((img[:,:,1]>162)&(img[:,:,0]>128))
        for j in rng.integers(len(xs),size=22):
            u,v=xs[j],ys[j]
            if max(abs(x-u),abs(y-v))>54:
                neg.append(padded[v:v+96,u:u+96].copy())
    pools=[torch.from_numpy(np.stack(v)).permute(0,3,1,2).cuda() for v in (pos,neg)]
    net=model()
    # Initialize appearance filters from the first-half detector.
    base=torch.load(WEIGHTS.with_name("camera-ball-v3.pt"),map_location="cpu",weights_only=True)
    base["0.weight"]=F.pad(base["0.weight"],(0,0,0,0,0,2))
    net.load_state_dict(base)
    net.train().to("cuda",memory_format=torch.channels_last)
    opt=torch.optim.AdamW(net.parameters(),lr=.0005)
    steps=800
    sched=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.001,total_steps=steps,pct_start=.1)
    yy,xx=torch.meshgrid(*([torch.arange(64,device="cuda")]*2),indexing="ij")
    def rand():return torch.rand((48,1,1),device="cuda")
    for step in range(steps):
        if step%100==0:guard()
        imgs=torch.cat([p[torch.randint(len(p),(24,),device="cuda")] for p in pools]).float()
        scale=.55+rand()*.65
        cx,cy=16+rand()*32,16+rand()*32
        grid=torch.stack(((xx-cx)*scale*torch.sign(rand()-.5),(yy-cy)*scale),-1)
        batch=normalize(F.grid_sample(imgs,(grid+.5)/48,align_corners=False,padding_mode="border"))
        batch=batch*(.8+.4*rand()[:,None])+torch.randn_like(batch)*.035
        batch[:,:3]+=((rand()-.5)*.4)[:,None]
        pred=net(batch.contiguous(memory_format=torch.channels_last))[:,0]
        d2=(xx[::2,::2]-cx)**2+(yy[::2,::2]-cy)**2
        d2[24:]=1e6
        target=(d2<=4).float()
        loss=F.binary_cross_entropy_with_logits(pred,target,reduction="none")
        loss=(loss*(1-(-loss).exp()).square()*torch.where(target>0,5.,(d2>=10).float()))[:,3:-3,3:-3].mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
    guard()
    if not torch.isfinite(loss):raise ValueError("Invalid training loss")
    checks=read("ball-screening.json")
    assert checks["period"]==2 and digest(LAB/"ball-audit-points.json")==checks["points"]
    exclude={p["frame"] for p in checks["issues"]}
    test={i:(x,y) for i,x,y,_ in read("ball-audit-points.json") if i not in exclude}
    net.eval().half()
    metrics=dict(training=len(pos),negatives=len(neg),screened=len(test),top1=0,top8=0,threshold_hits=0,threshold_wrong=0)
    for i,img in triplets(2,test):
        row=peaks(net,[img])[0]
        good=[np.linalg.norm(np.subtract(p[:2],test[i]))<=5 for p in row]
        metrics["top1"]+=int(bool(good) and good[0])
        metrics["top8"]+=int(any(good))
        if row and row[0][2]>=.85:
            metrics["threshold_hits" if good[0] else "threshold_wrong"]+=1
    print(metrics,flush=True)
    if metrics["top8"]<.65*len(test):raise ValueError("Screened recall too low")
    out=WEIGHTS.with_suffix(".tmp")
    torch.save(net.float().cpu().state_dict(),out)
    out.replace(WEIGHTS)
    metrics["sha256"]=digest(WEIGHTS)
    (LAB/"temporal-ball-training.json").write_text(json.dumps(metrics,indent=2))


if __name__=="__main__":
    train()
