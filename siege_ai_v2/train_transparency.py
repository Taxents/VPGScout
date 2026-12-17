"""Learn the primary triangle shape at low opacity. Preserve the deployed reader."""
from pathlib import Path
import cv2,numpy as np,torch,time
from torch.nn import functional as F
from .baseline import LAB,digest,save
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .pair_shapes import infer

MODEL=Path(__file__).with_name('models')/'pair-triangles-v1.pt'
OUTPUT=LAB/'transparent-triangles.pt'
VOD='2953157619'


def targets(row):
    y=np.zeros((128,224),np.uint8)
    y[:11]=y[117:]=255
    y[:,:13]=y[:,211:]=255
    centres=[]
    for p in row.astype(int):
        x,v=p[:2]
        cv2.circle(y,(x,v),4,255,-1)
        if max(p[2:5])>=212:centres.append((x,v,[4,1,2][np.argmax(p[2:5])]))
    if any(not 8<=sum(k==label for x,v,k in centres)<=11 for label in (1,4)):return
    for x,v,k in centres:
        if sum((x-a)**2+(v-b)**2<20 for a,b,_ in centres)==1:
            cv2.circle(y,(x,v),1,k,-1)
    return y


def train(url):
    p=np.load(LAB/'solo-stream.npz')
    rows=np.split(p['points'],p['offsets'][1:-1])
    assert p['vod']==VOD and p['start']==1480 and p['hz']==6
    x=list(crops(url,1480,440,hz=6))
    grass=list(crops(url,1480,120,hz=6,left=276))
    ids=[]
    labels=[]
    for i in range(1,len(x)-1):
        y=targets(rows[i])
        if y is not None:
            labels.append(y)
            ids.append(i)
    print('training',len(ids),flush=True)
    assert len(ids)>200
    labels=torch.from_numpy(np.stack(labels)).cuda()
    ids=torch.tensor(ids,device='cuda')
    def images(seq):return torch.from_numpy(np.stack(seq)).cuda().permute(0,3,1,2)
    raw=images(x)
    bg=images(grass)
    net=TemporalRadar()
    net.load_state_dict(torch.load(MODEL,weights_only=True,map_location='cpu'))
    net.to('cuda',memory_format=torch.channels_last).eval()
    steps=1250
    opt=torch.optim.AdamW(net.parameters(),lr=.00012)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00024,total_steps=steps,pct_start=.1)
    t=time.perf_counter()
    curves=[]
    n=10
    for i in range(steps):
        if i%50==0:guard()
        sel=torch.randint(len(ids),(n,),device='cuda')
        ts=torch.tensor([-1,0,1],device='cuda')
        if i%2:ts=ts.flip(0)
        scene=raw[ids[sel,None]+ts].float()
        under=bg[torch.randint(len(bg)-2,(n,1),device='cuda')+1+ts].float()
        alpha=(.13+.31*torch.rand(n,1,1,1,1,device='cuda')) if i%5 else 1.
        u=(under+(scene-under)*alpha).flatten(1,2)
        u+=torch.randn_like(u)*1.6
        u+=torch.randn(n,3,1,1,device='cuda').repeat(1,3,1,1)*3
        y=labels[sel].long()
        if i%3:u,y=u.flip(3),y.flip(2)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            sh,_=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
            ce=F.cross_entropy(sh,y,ignore_index=255,reduction='none')
            loss=(ce*(1-(-ce).exp())*torch.where(y>0,7.,1.)).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%200==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Invalid loss')
            curves.append((i,loss.item(),round(time.perf_counter()-t,2)))
            print(curves[-1],flush=True)
    torch.save(net.state_dict(),OUTPUT.with_suffix('.partial'))
    OUTPUT.with_suffix('.partial').replace(OUTPUT)
    save(LAB/'transparent-training.json',dict(parent=digest(MODEL),candidate=digest(OUTPUT),
        seed=9126,iterations=steps,triplets=len(ids),curves=curves,start=1480,end=1920,
        reserved_mib=torch.cuda.max_memory_reserved()//2**20))


def measure(url,model,start,duration,left,output):
    net=TemporalRadar()
    net.load_state_dict(torch.load(model,weights_only=True,map_location='cpu'))
    net.to('cuda',memory_format=torch.channels_last).eval()
    batch=[]
    rows=[]
    for im in crops(url,start,duration,hz=6,left=left):
        if not batch:batch.append(im)
        batch.append(im)
        if len(batch)==98:
            rows.extend(infer(net,batch,guard)[1:-1])
            del batch[:-2]
    if len(batch)>1:rows.extend(infer(net,batch+[batch[-1]],guard)[1:-1])
    assert len(rows)==duration*6
    np.savez_compressed(LAB/output,points=np.concatenate(rows),offsets=np.cumsum([0]+[len(r) for r in rows]),
                        model=digest(model),start=start,hz=6,left=left,vod=VOD)
    print(output,len(rows),flush=True)


if __name__=='__main__':
    guard()
    torch.manual_seed(9126)
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    train(url)
    measure(url,OUTPUT,1480,1014,528,'transparent-full.npz')
    for name,m in [('old',MODEL),('new',OUTPUT)]:
        measure(url,m,2016,90,276,f'transparent-empty-{name}.npz')
