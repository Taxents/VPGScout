"""Calibrate the temporal detector on separated first-half examples. Never publish weights."""
from collections import Counter
import json,time,subprocess
import numpy as np
import torch
from torch.nn import functional as F
from .temporal_radar import WEIGHTS,TemporalRadar,synth,guard
from .baseline import LAB,digest,save
from .check_paired_radar import fixture
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe

ADAPTED=LAB/'radar-motion-2.pt'


def crops(url,start,duration,hz=12,wide=False,left=528,full=False,preroll=False):
    height,top=(240,470) if wide else (128,566)
    width=224
    if full:width,height,left,top=1280,720,0,0
    lead=min(4,int(start)) if preroll else 0
    filters=f'fps={hz},scale=1280:720,crop={width}:{height}:{left}:{top}'
    if lead:
        filters=filters.replace(f'fps={hz},',f'fps={hz}:start_time=0,')
        filters+=f',trim=start_frame={lead*hz},setpts=PTS-STARTPTS'
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start-lead),'-t',str(duration+lead+int(preroll)),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf',filters,
        '-frames:v',str(duration*hz),'-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            n=width*height*3
            for i in range(duration*hz):
                if i%180==0:guard()
                buf=proc.stdout.read(n)
                if len(buf)!=n:raise RuntimeError('Unexpected end of radar')
                yield np.frombuffer(buf,np.uint8).reshape((height,width,3))
            try:
                if proc.wait(timeout=15):raise RuntimeError('Radar decode failed')
            except subprocess.TimeoutExpired:
                raise RuntimeError('Radar decoder did not finish') from None
        finally:
            if proc.poll() is None:proc.kill()


def train_examples(url,data,d):
    frames=data['tracking']['frames']
    labels=json.loads((LAB/'radar-samples.json').read_text())
    protected=[int(k)+96 for k in labels['labels']]+[930]
    path={}
    for i,f in enumerate(frames):
        for k,x,y,seg,q in f['team']:path[i,k]=(x,y,seg,q)
    patches=[]
    classes=[]
    last=[]
    for t,im in enumerate(crops(url,4970,380)):
        last=(last+[im])[-3:]
        if len(last)<3:continue
        i=(t-1)//2
        if not d['live'][i] or any(abs(i-j)<=60 for j in protected):continue
        fr=frames[i]
        for k,x,y,seg,q in fr['team']:
            if q<.76 or not 15<=x<=208 or not 11<=y<=116:continue
            if any((j,k) not in path or path[j,k][2]!=seg for j in (i-1,i+1)):continue
            a,b=path[i-1,k],path[i+1,k]
            if min(a[3],b[3])<.80 or max(a[3],b[3],q)<.95:continue
            if (x-(a[0]+b[0])/2)**2+(y-(a[1]+b[1])/2)**2>3:continue
            if any((x-u)**2+(y-v)**2<72 for s,u,v,*_ in fr['team'] if s!=k):continue
            if any((x-u)**2+(y-v)**2<72 for u,v,_ in fr['other']):continue
            offset=(.25 if (t-1)%2 else -.25)
            u=round(x+offset*(b[0]-a[0])/2)
            v=round(y+offset*(b[1]-a[1])/2)
            if not (9<=u<=214 and 9<=v<=118):continue
            patches.append(np.concatenate([img[v-9:v+10,u-9:u+10] for img in last],axis=2))
            classes.append(k)
    print('Training examples',len(classes),Counter(classes),flush=True)
    return torch.from_numpy(np.stack(patches)).cuda().float().permute(0,3,1,2),torch.tensor(classes,device='cuda')


def run():
    guard()
    torch.set_num_threads(2)
    torch.manual_seed(1973)
    data,d=fixture()
    url,_=resolve_twitch_hls_url(data['vod'],prefer_height=720)
    patches,labels=train_examples(url,data,d)
    model=TemporalRadar()
    model.load_state_dict(torch.load(WEIGHTS,map_location='cpu',weights_only=True))
    model.to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(model.parameters(),lr=.00022)
    count=torch.bincount(labels,minlength=15)
    probs=count[labels].float().rsqrt()
    start=time.monotonic()
    curves=[]
    for i in range(1200):
        if i%150==0:guard()
        imgs,y=synth(36,'cuda',motion=True)
        model.train()
        shape,colour=model(imgs.contiguous(memory_format=torch.channels_last))
        ce=F.cross_entropy(shape,y.clamp_max(4),reduction='none')
        base=(ce*(1-(-ce).exp())*torch.where(y>0,9.,1.)).mean()
        base+=3*(F.cross_entropy(colour,(y-4).clamp_min(0),reduction='none')*(y>=4)).mean()
        sel=torch.multinomial(probs,128,replacement=True)
        patch=patches[sel]
        if i%2:patch=patch.flip(3)
        if i%3:patch=patch.flip(2)
        if i%5:patch=patch.reshape(-1,3,3,19,19).flip(1).reshape(-1,9,19,19)
        patch=patch+torch.randn_like(patch)*1.3+torch.randn(128,3,1,1,device='cuda').repeat(1,3,1,1)*2.5
        model.eval()
        sh,col=model(((patch-90)/64).contiguous(memory_format=torch.channels_last))
        # Calibrate class assignment at the best nearby shape centre. The
        # synthetic loss retains background and opposition discrimination.
        conf=sh.softmax(1)[:,4,8:11,8:11].flatten(1)
        p=col[:,:,8:11,8:11].flatten(2)
        choose=conf.detach().argmax(1)
        cls=F.cross_entropy(p[torch.arange(128,device='cuda'),:,choose],labels[sel]-4)
        local=-conf.amax(1).clamp_min(1e-5).log().mean()
        loss=base+.025*cls+.005*local
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        if i%200==0 or i==1199:
            if not torch.isfinite(loss):raise RuntimeError('Invalid loss')
            curves.append([i,base.item(),cls.item(),local.item(),time.monotonic()-start])
            print(curves[-1],flush=True)
    tmp=ADAPTED.with_suffix('.partial')
    torch.save(model.eval().cpu().state_dict(),tmp)
    tmp.replace(ADAPTED)
    save(LAB/'motion-adapt.json',dict(parent=digest(WEIGHTS),weights=digest(ADAPTED),counts=count.tolist(),
        fixture=1658021,end=5350,exclusion_frames=60,curves=curves))


if __name__=='__main__':run()
