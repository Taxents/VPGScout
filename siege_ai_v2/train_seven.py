"""Learn faint triangles from paired first-half views. Only numeric artifacts persist."""
import time
import cv2,numpy as np,torch
from torch import nn
from torch.nn import functional as F
from .train_transparency import MODEL,VOD,LAB,digest,save,guard,crops,resolve_twitch_hls_url,TemporalRadar
from .check_full_opponent import sections,supported

OUTPUT=LAB/'seven-triangle.pt'


def model():
    net=TemporalRadar()
    net.load_state_dict(torch.load(MODEL,weights_only=True,map_location='cpu'))
    layer=nn.Conv2d(21,40,3,padding=1,bias=False)
    with torch.no_grad():
        layer.weight.zero_()
        layer.weight[:,6:15]=net.body[0].weight
    net.body[0]=layer
    return net.to('cuda',memory_format=torch.channels_last).eval()


def targets():
    labels=[]
    ids=[]
    counts=[0,0]
    for start,left,right,align in sections():
        if start+len(left)>2400 or not supported(align):continue
        for j,(a,b) in enumerate(zip(left,right)):
            own=a[a[:,2]>=211,:2].astype(int)
            red=a[a[:,3]>=200,:2].astype(int)
            other=b[b[:,3]>=200,:2].astype(int)+[0,3]
            if len(own)>11 or len(other)>11 or len(red)<6 or max(len(own),len(other))<6:continue
            y=np.zeros((128,224),np.uint8)
            y[:11]=y[117:]=255
            y[:,:13]=y[:,211:]=255
            for x,v in a[a[:,2]>=65,:2].astype(int):cv2.circle(y,(x,v),4,255,-1)
            for x,v in other:cv2.circle(y,(x,v),4,255,-1)
            for x,v in own:
                cv2.circle(y,(x,v),1,1,-1)
                counts[0]+=1
            for x,v in other:
                if not 14<=x<=209 or not 12<=v<=115:continue
                if any((u-x)**2+(w-v)**2<20 for u,w in own):continue
                if any((u-x)**2+(w-v)**2<12 for u,w in red):continue
                cv2.circle(y,(x,v),1,1,-1)
                counts[1]+=1
            if (y==1).sum()>=28:
                ids.append(start+j)
                labels.append(y)
    return ids,labels,counts


def train(url):
    ids,labels,counts=targets()
    assert len(ids)>500 and max(ids)<2397
    print(len(ids),counts,flush=True)
    raw=torch.from_numpy(np.stack(list(crops(url,1480,400,hz=6)))).cuda().permute(0,3,1,2)
    bg=torch.from_numpy(np.stack(list(crops(url,1480,100,hz=6,left=276)))).cuda().permute(0,3,1,2)
    labels=torch.from_numpy(np.stack(labels)).cuda()
    ids=torch.tensor(ids,device='cuda')
    net=model()
    steps=2400
    opt=torch.optim.AdamW(net.parameters(),lr=.00012)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00032,total_steps=steps,pct_start=.1)
    t=time.perf_counter()
    curves=[]
    n=12
    for i in range(steps):
        if i%50==0:guard()
        sel=torch.randint(len(ids),(n,),device='cuda')
        ts=torch.arange(-3,4,device='cuda')
        if i%2:ts=ts.flip(0)
        scene=raw[ids[sel,None]+ts].float()
        under=bg[torch.randint(len(bg)-6,(n,1),device='cuda')+3+ts].float()
        alpha=(.19+.45*torch.rand(n,1,1,1,1,device='cuda')) if i%3 else 1.
        u=(under+(scene-under)*alpha).flatten(1,2)
        u+=torch.randn_like(u)*1.25
        u+=torch.randn(n,3,1,1,device='cuda').repeat(1,7,1,1)*3
        y=labels[sel].long()
        if i%4==0:
            u[-2:]=under[-2:].flatten(1,2)
            y[-2:]=0
        if i%5<3:u,y=u.flip(3),y.flip(2)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            sh,_=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
            out=torch.stack([sh[:,:4].logsumexp(1),sh[:,4]],1)
            ce=F.cross_entropy(out,y,ignore_index=255,reduction='none')
            loss=(ce*(1-(-ce).exp())*torch.where(y>0,5.,1.)).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%400==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Invalid loss')
            curves.append((i,loss.item(),round(time.perf_counter()-t,2)))
            print(curves[-1],flush=True)
    torch.save(net.state_dict(),OUTPUT.with_suffix('.partial'))
    OUTPUT.with_suffix('.partial').replace(OUTPUT)
    save(LAB/'seven-training.json',dict(parent=digest(MODEL),candidate=digest(OUTPUT),
        seed=9126,iterations=steps,windows=len(ids),curves=curves,start=1480,end=1880,
        reserved_mib=torch.cuda.max_memory_reserved()//2**20))


if __name__=='__main__':
    guard()
    torch.manual_seed(9126)
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    train(url)

