"""Cross-broadcast shape training on two first-half windows. No name or colour transfer."""
import json,time
import numpy as np
import cv2,torch
from torch.nn import functional as F
from .adapt_temporal import guard,crops,resolve_twitch_hls_url,TemporalRadar
from .check_shape_evidence import load
from .baseline import LAB,digest,save

PARENT=LAB/'radar-colour-discs.pt'
OUTPUT=LAB/'radar-transfer.pt'


def label(row,shift):
    # Strong centre with a two-pixel unlabelled margin to tolerate HUD registration noise.
    y=np.zeros((128,224),np.uint8)
    y[:11]=y[117:]=255
    y[:,:13]=y[:,211:]=255
    dots=[]
    for p in row.astype(int):
        x,v=p[:2]-shift
        cv2.circle(y,(x,v),4,255,-1)
        if p[2]>=205:dots.append((x,v,1))
        if p[3]>=205:dots.append((x,v,4))
    if len(dots)<14 or any(sum(k==kind for x,v,k in dots)>11 for kind in (1,4)):return
    for x,v,k in dots:
        if sum((x-a)**2+(v-b)**2<25 for a,b,_ in dots)==1:
            cv2.circle(y,(x,v),1,k,-1)
    return y


def train():
    guard()
    torch.set_num_threads(2)
    torch.manual_seed(1973)
    info=json.loads((LAB/'pair-review.json').read_text())
    url,_=resolve_twitch_hls_url(info['views'][1]['vod'],prefer_height=720)
    X,Y=[],[]
    for w in info['windows']:
        if w['start'] not in (1580,1696):continue
        rows=load(info,w,0)
        images=list(crops(url,round(w['alternate'],3),32,hz=6))
        for i in range(1,len(images)-1):
            target=label(rows[i],np.array(w['shift']))
            if target is None:continue
            X.append(np.concatenate(images[i-1:i+2],axis=2))
            Y.append(target)
    assert len(X)>150
    print('Training triplets',len(X),flush=True)
    inputs=torch.from_numpy(np.stack(X)).to('cuda').permute(0,3,1,2)
    targets=torch.from_numpy(np.stack(Y)).to('cuda')
    net=TemporalRadar()
    net.load_state_dict(torch.load(PARENT,map_location='cpu',weights_only=True))
    net.to('cuda',memory_format=torch.channels_last)
    steps=800
    opt=torch.optim.AdamW(net.parameters(),lr=.0002)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00045,total_steps=steps,pct_start=.1)
    start=time.monotonic()
    curves=[]
    net.eval()
    for i in range(steps):
        if i%50==0:guard()
        sel=torch.randint(len(inputs),(8,),device='cuda')
        u=inputs[sel].float()
        y=targets[sel].long()
        if i%2:u,y=u.flip(3),y.flip(2)
        if i%3:u=u.reshape(8,3,3,128,224).flip(1).reshape(8,9,128,224)
        u=u+torch.randn(8,3,1,1,device='cuda').repeat(1,3,1,1)*3+torch.randn_like(u)*1.2
        with torch.autocast('cuda',dtype=torch.bfloat16):
            sh,_=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
            ce=F.cross_entropy(sh,y,reduction='none',ignore_index=255)
            loss=(ce*(1-(-ce).exp())*torch.where(y>0,5.,1.)).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%100==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Invalid loss')
            curves.append([i,loss.item(),time.monotonic()-start])
            print(curves[-1],flush=True)
    torch.save(net.eval().cpu().state_dict(),OUTPUT.with_suffix('.partial'))
    OUTPUT.with_suffix('.partial').replace(OUTPUT)
    save(LAB/'shape-transfer-training.json',dict(steps=steps,examples=len(X),curves=curves,
        parent=digest(PARENT),weights=digest(OUTPUT),windows=[1580,1696],holdout=[2040,2212]))


if __name__=='__main__':train()
