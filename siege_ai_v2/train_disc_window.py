"""Calibrate a seven-frame coloured disc reader on the first 380 seconds only."""
import cv2,time
from pathlib import Path
from .adapt_temporal import LAB,guard,np,torch,F,fixture,crops,resolve_twitch_hls_url,TemporalRadar,digest,save,json

PARENT=Path(__file__).with_name('models')/'disc-witness-v1.pt'
OUTPUT=LAB/'window-disc.pt'


def prepare():
    data,d=fixture()
    f=data['tracking']['frames']
    protected=[int(k)+96 for k in json.loads((LAB/'radar-samples.json').read_text())['labels']]+[930]
    ids,labels=[],[]
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    for t in range(4,2276):
        if not all(d['live'][t-3:t+4]) or any(abs(t-i)<64 for i in protected):continue
        row=f[t]['team']
        if len(row)<7:continue
        y=np.zeros((128,224),np.uint8)
        y[:11]=y[117:]=255
        y[:,:13]=y[:,211:]=255
        for k,x,v,seg,q in row:cv2.circle(y,(x,v),4,255,-1)
        for k,x,v,seg,q in row:
            if q<.76 or (t,k) in blocked:continue
            if any(not any(r[0]==k and r[3]==seg and r[4]>=.68 for r in f[s]['team']) for s in (t-1,t+1)):continue
            if any((x-u)**2+(v-w)**2<25 for j,u,w,*_ in row if k!=j):continue
            cv2.circle(y,(x,v),1,k,-1)
        if ((y>0)&(y<255)).sum()>=20:
            ids.append(t)
            labels.append(y)
    assert len(ids)>350
    return data['vod'],ids,np.stack(labels)


def train():
    guard()
    torch.manual_seed(9311)
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    vod,ids,y=prepare()
    print(len(ids),np.bincount(y[y<255])[4:],flush=True)
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    def bank(left,seconds):
        return torch.from_numpy(np.stack(list(crops(url,4970,seconds,hz=6,left=left)))).cuda().permute(0,3,1,2)
    raw=bank(528,380)
    bg=bank(280,120)
    ids=torch.tensor(ids,device='cuda')
    y=torch.from_numpy(y).cuda()
    net=TemporalRadar()
    net.load_state_dict(torch.load(PARENT,weights_only=True,map_location='cpu'))
    layer=torch.nn.Conv2d(21,40,3,padding=1,bias=False)
    with torch.no_grad():
        layer.weight.zero_()
        layer.weight[:,6:15]=net.body[0].weight
    net.body[0]=layer
    net=net.to('cuda',memory_format=torch.channels_last).eval()
    steps=2200
    opt=torch.optim.AdamW(net.parameters(),lr=.0001)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00025,total_steps=steps,pct_start=.1)
    curves=[]
    start=time.monotonic()
    n=12
    for i in range(steps):
        if i%60==0:guard()
        sel=torch.randint(len(ids),(n,),device='cuda')
        ts=torch.arange(-3,4,device='cuda')
        if i%2:ts=ts.flip(0)
        scene=raw[ids[sel,None]+ts].float()
        under=bg[torch.randint(len(bg)-6,(n,1),device='cuda')+3+ts].float()
        a=.37+.6*torch.rand(n,1,1,1,1,device='cuda') if i%3 else 1.
        u=(under+(scene-under)*a).flatten(1,2)
        u+=torch.randn_like(u)*1.1
        u+=torch.randn(n,3,1,1,device='cuda').repeat(1,7,1,1)*3
        target=y[sel].long()
        if i%3==0:
            u[-2:]=under[-2:].flatten(1,2)
            target[-2:]=0
        if i%5<3:u,target=u.flip(3),target.flip(2)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            sh,col=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
            out=torch.stack([sh[:,:4].logsumexp(1),sh[:,4]],1)
            mask=(target>=4)&(target<255)
            ce=F.cross_entropy(out,torch.where(target==255,255,mask.long()),ignore_index=255,reduction='none')
            geom=(ce*(1-(-ce).exp())*torch.where(mask,9.,1.)).mean()
            cls=(F.cross_entropy(col,(target-4).clamp(0,10),reduction='none')*mask).mean()
            loss=geom+2*cls
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%300==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Invalid training')
            curves.append((i,geom.item(),cls.item(),time.monotonic()-start))
            print(curves[-1],flush=True)
    tmp=OUTPUT.with_suffix('.partial')
    torch.save(net.cpu().state_dict(),tmp)
    tmp.replace(OUTPUT)
    save(LAB/'window-training.json',dict(parent=digest(PARENT),weights=digest(OUTPUT),windows=len(ids),
        seed=9311,vod=vod,start=4970,end=5350,curves=curves,reserved_mib=torch.cuda.max_memory_reserved()//2**20))


if __name__=='__main__':train()
