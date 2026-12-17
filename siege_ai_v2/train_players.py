"""Distil player centres on a fixed development subset. No second half samples."""
import time,cv2,torch
import numpy as np
from torch.nn import functional as F
from .baseline import LAB,digest,save
from .ball_data import read,frames
from .fast_players import PlayerNet,MODEL,W,H
from .gpu_bench import guard


def training_indices(teacher):
    manifest=read('pilot.json')
    if teacher['files']!=[p['sha256'] for p in manifest['files']]:raise ValueError('Different teacher fixture')
    excluded=[e['corrected_s'] for e in read('pilot-labels.json')['edits'] if e['id'].startswith('M1')]
    return [i for i in range(0,manifest['files'][0]['frames']//5,5)
            if len(teacher['rows'][i])>=7 and min(abs(i/6-t) for t in excluded)>10]


def dataset():
    teacher=read('camera-players.json')
    indices=training_indices(teacher)
    video=torch.empty((len(indices),H,W,3),device='cuda',dtype=torch.uint8)
    labels=np.full((len(indices),32,4),-1000.,np.float32)
    for k,(i,f) in enumerate(frames(1,indices)):
        if k%60==0:guard()
        pts=[[x,y-.5*h,h,q] for x,y,h,q,*_ in teacher['rows'][i] if q>=.42 and 16<=h<=83]
        if pts:labels[k,:min(32,len(pts))]=pts[:32]
        video[k].copy_(torch.from_numpy(f))
    print(len(indices),'frames',int((labels[:,:,3]>0).sum()),'teacher boxes',flush=True)
    return video,torch.from_numpy(labels).cuda()


def train(steps=1800):
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<6*1024**3:raise RuntimeError('GPU busy')
    torch.manual_seed(1973)
    torch.set_num_threads(2)
    torch.backends.cudnn.allow_tf32=True
    cv2.setNumThreads(1)
    start=time.monotonic()
    video,labels=dataset()
    net=PlayerNet().train().to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(net.parameters(),lr=.004)
    lr=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.004,total_steps=steps,pct_start=.08)
    size=160
    batch=24
    yy,xx=torch.meshgrid(*([torch.arange(size,device='cuda')]*2),indexing='ij')
    x0=xx[::4,::4].reshape(1,-1,1)/4
    y0=yy[::4,::4].reshape(1,-1,1)/4
    def rand(*shape):return torch.rand((batch,*shape),device='cuda')
    for step in range(steps):
        if step%100==0:guard()
        ids=torch.randint(len(video),(batch,),device='cuda')
        anchors=labels[ids]
        # Randomize crop origin. Half the crops include one chosen player.
        valid=(anchors[:,:,3]>0).sum(1)
        j=(rand()*valid).long()
        chosen=anchors[torch.arange(batch,device='cuda'),j]
        lock=(rand()<.55)&(valid>0)
        left=torch.where(lock,chosen[:,0]-rand()*size,rand()*(W-size)).long().clamp(0,W-size)
        top=torch.where(lock,chosen[:,1]-rand()*size,rand()*(H-size)).long().clamp(0,H-size)
        pixels=video[ids[:,None,None],yy+top[:,None,None],xx+left[:,None,None]].permute(0,3,1,2).float()
        flip=torch.sign(rand(1)-.5)
        scale=.83+.36*rand(1)
        gx=(xx-size/2)*scale[:,:,None]*flip[:,:,None]
        gy=(yy-size/2)*scale[:,:,None]
        pixels=F.grid_sample(pixels,(torch.stack([gx,gy],-1)+.5)/(size/2),
                             align_corners=False,padding_mode='border')
        pixels=(pixels-112)*(.75+rand(1,1,1)*.52)+(rand(3,1,1)-.5)*22
        pixels=pixels+torch.randn_like(pixels)*2.
        px,py,h,q=anchors.unbind(-1)
        x=((px-left[:,None]-size/2)/scale*flip+size/2)/4
        y=((py-top[:,None]-size/2)/scale+size/2)/4
        dx=x[:,None,:]-x0
        dy=y[:,None,:]-y0
        dist,j=(dx.square()+dy.square()).min(2)
        def take(t):return t.gather(2,j[:,:,None]).squeeze(2)
        positive=dist<=1.28
        target=torch.stack([take(dx),take(dy),((h/scale-35)/20).gather(1,j)],2)
        raw=net((pixels/64).contiguous(memory_format=torch.channels_last)).flatten(2).transpose(1,2)
        ce=F.binary_cross_entropy_with_logits(raw[:,:,0],positive.float(),reduction='none')
        obj=ce*(1-(-ce).exp()).square()*torch.where(positive,4.,(dist>2.7).float())
        geom=F.smooth_l1_loss(raw[:,:,1:],target,reduction='none').sum(2)*positive.float()
        loss=(obj+.9*geom).reshape(batch,size//4,size//4)[:,3:-3,3:-3].mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        lr.step()
        if step%300==0:print(step,loss.item(),round(time.monotonic()-start,1),flush=True)
    if not torch.isfinite(loss):raise ValueError('Invalid training')
    tmp=MODEL.with_suffix('.partial')
    torch.save(net.eval().cpu().state_dict(),tmp)
    tmp.replace(MODEL)
    summary=dict(weights=digest(MODEL),teacher=digest(LAB/'camera-players.json'),steps=steps,frames=len(video),
        boxes=int((labels[:,:,3]>0).sum()),seconds=time.monotonic()-start,
        reserved_mib=torch.cuda.max_memory_reserved()//(1024**2),device=torch.cuda.get_device_name())
    print(summary)
    save(LAB/'player-training.json',summary)

if __name__=='__main__':train()
