"""GPU training on human-screened camera observations from one development half."""
import time,torch,cv2,numpy as np
from torch.nn import functional as F
from .ball_data import frames,read
from .baseline import LAB,digest,save
from .camera_ball import BallNet,WEIGHTS,load,candidates
from .gpu_bench import guard


def build(parent=None,contact=False):
    source=read('ball-centres.json')
    if source['sha256']!=read('pilot.json')['files'][0]['sha256'] or source['period']!=1:
        raise ValueError('Training fixture mismatch')
    by_frame={i:(x,y) for i,x,y in source['points']}
    if contact:
        extra=read('contact-centres.json')
        if extra['period']!=1 or extra['sha256']!=source['sha256']:raise ValueError('Contact source mismatch')
        for i,x,y in extra['points']:
            if i in by_frame or not (0<=x<960 and 0<=y<540):raise ValueError('Invalid contact sample')
            by_frame[i]=(x,y)
    omit=[e['corrected_s'] for e in read('pilot-labels.json')['edits'] if e['id'].startswith('M1')]
    if any(abs(i/6-t)<=10 for i in by_frame for t in omit):
        raise ValueError('Training label inside review window')
    rng=np.random.default_rng(42)
    pos,neg=[],[]
    for i,fr in frames(1,sorted(by_frame)):
        x,y=by_frame[i]
        # Include the resize and compressed frame store used by the desktop worker.
        up=cv2.resize(fr,(1280,720),interpolation=cv2.INTER_AREA)
        stored=cv2.imdecode(cv2.imencode('.jpg',up,[cv2.IMWRITE_JPEG_QUALITY,93])[1],1)
        for img in (fr,cv2.resize(stored,(960,540),interpolation=cv2.INTER_AREA)):
            padded=cv2.copyMakeBorder(img,48,48,48,48,cv2.BORDER_REPLICATE)
            pos.append(padded[y:y+96,x:x+96].copy())
            if parent is not None:
                # The real ball is already labelled. Mine other high-scoring regions,
                # especially the penalty spot, radar symbols and selection indicators.
                for u,v,score in candidates(parent,[img])[0]:
                    if max(abs(x-u),abs(y-v))>54 and score>.22:
                        neg.extend([padded[v:v+96,u:u+96].copy()]*3)
            # Sample same-frame negatives only where the labelled ball is absent.
            gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
            ys,xs=np.where((gray>172)&(np.arange(540)[:,None]>35))
            for j in rng.integers(len(xs),size=22):
                u,v=xs[j],ys[j]
                if max(abs(x-u),abs(y-v))>54:
                    neg.append(padded[v:v+96,u:u+96].copy())
    return [torch.from_numpy(np.stack(arr)).to('cuda').permute(0,3,1,2) for arr in (pos,neg)]


def train(steps=950,mine=False,contact=False):
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:raise RuntimeError('GPU busy')
    torch.manual_seed(1973)
    torch.set_num_threads(2)
    torch.backends.cudnn.allow_tf32=True
    cv2.setNumThreads(1)
    start=time.monotonic()
    parent=WEIGHTS.with_name('camera-ball-v2.pt') if contact else WEIGHTS
    pos,neg=build(load('cuda',parent) if mine or contact else None,contact)
    net=BallNet().train().to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(net.parameters(),lr=.002)
    lr=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.004,total_steps=steps,pct_start=.1)
    batch=48
    yy,xx=torch.meshgrid(*([torch.arange(64,device='cuda')]*2),indexing='ij')
    def rand(*shape):return torch.rand((batch,*shape),device='cuda')
    for step in range(steps):
        if step%100==0:guard()
        imgs=torch.cat([v[torch.randint(len(v),(batch//2,),device='cuda')] for v in (pos,neg)]).float()
        scale=.81+rand(1,1)*.52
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
    path=WEIGHTS.with_name('camera-ball-v2.pt') if mine else WEIGHTS
    if contact:path=WEIGHTS.with_name('camera-ball-v3.pt')
    tmp=path.with_suffix('.partial')
    torch.save(net.eval().cpu().state_dict(),tmp)
    tmp.replace(path)
    report=dict(weights=digest(path),labels=digest(LAB/'ball-centres.json'),positives=len(pos)//2,
        negatives=len(neg),steps=steps,loss=loss.item(),seconds=time.monotonic()-start,
        reserved_mib=torch.cuda.max_memory_reserved()//2**20)
    if contact:report.update(extra_labels=digest(LAB/'contact-centres.json'),parent=digest(parent))
    save(LAB/('ball-training-v3.json' if contact else 'ball-training-v2.json' if mine else 'ball-training.json'),report)
    print(report)

if __name__=='__main__':
    import sys
    train(steps=1600 if '--contact' in sys.argv else 950,mine='--mine' in sys.argv,contact='--contact' in sys.argv)
