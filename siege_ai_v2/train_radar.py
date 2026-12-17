"""Learn radar icon shape and colour with randomized transparency, noise and clipping.
Only synthetic examples are used. No player names, positions or event annotations.
"""
import torch
import torch.nn.functional as F
import time
from .classic_radar import WEIGHTS,Symbols,LABELS
from .baseline import LAB,save
from .gpu_bench import guard
WEIGHTS=WEIGHTS.with_name('flat-radar-v1.pt')

# Approximate pre-compression BGR icon palette. A colour never specifies a role.
PALETTE=[[0,0,0],[255]*3,[0,185,255],[5]*3,[214,237,0],[0,236,255],
         [0,98,148],[169,182,175],[0,146,255],[120,0,255],[158,255,0],
         [245,0,211],[193,92,94],[255,199,95],[172,217,225]]


def synth(n,device,hw=32,*,triangles=False,variant=False,motion=False,mixed_discs=False,backgrounds=None,opposing_triangles=False):
    if opposing_triangles and not (triangles and mixed_discs):
        raise ValueError('Opponent triangles need a two-colour opponent palette')
    def rng(*shape):
        return torch.rand(n,*shape,device=device)
    def rand():
        return rng(1,1,1)
    def color(b,g,r):
        return torch.tensor([b,g,r],device=device).view(1,3,1,1)
    axis=torch.arange(hw,device=device).float()
    x=axis.view(1,1,1,hw)
    y=axis.view(1,1,hw,1)
    base=color(6,125,75)+color(26,60,54)*(rng(3,1,1)-.5)
    if variant:
        base=color(6,134,106)+color(19,38,27)*(rng(3,1,1)-.5)
    base=base+(rand()-.5)*36+F.interpolate(rng(1,5,5)*14-7,size=hw,mode='bilinear')
    # Field stripe or moving HUD edge below the radar.
    line=(x-rand()*hw+(y-hw/2)*(rand()-.5)*1.5).abs()
    if variant:
        horizontal=(y-rand()*hw+(x-hw/2)*(rand()-.5)*.11).abs()
        line=torch.where(rand()<.5,horizontal,line)
        edge=torch.where(rand()<.5,x,y)<rand()*hw
        base+=edge*(rand()<.22)*rand()*50
    base=base+(line<rand()*1.7)*(rand()<.34)*rand()*165
    base+=torch.randn_like(base)*(rand()*4+1)
    alpha=torch.where(rand()<.68,.125+.19*rand(),.35+.65*rand())
    base=base*(1-alpha*.44)
    if motion:
        # Keep icon motion independent of the scrolling pitch underneath.
        time_axis=torch.tensor([-1.,0.,1.],device=device).view(1,3,1,1,1)
        def triple(t):return t[:,None].expand(-1,3,-1,-1,-1).flatten(0,1)
        def drift(t,velocity):
            return (t[:,None]+velocity[:,None]*time_axis).flatten(0,1)
        shift=(rng(2,1,1)-.5)*16
        grid=torch.stack([drift(x.expand(n,1,hw,hw),shift[:,0:1]),
                          drift(y.expand(n,1,hw,hw),shift[:,1:2])],-1).squeeze(1)
        base=F.grid_sample(triple(base),grid*(2/(hw-1))-1,padding_mode='reflection',align_corners=True)
        alpha=drift(alpha,(rand()-.5)*.045).clamp(.07,1.)
    if backgrounds is not None:
        if not motion or backgrounds.shape[1:]!=(3,3,hw,hw):
            raise ValueError('Expected three adjacent background patches')
        selected=backgrounds[torch.randint(len(backgrounds),(n,),device=device)].float()
        real=selected.flatten(0,1)
        alpha=triple(.105+.17*rand())
        base=(real+triple((rng(3,1,1)-.5)*12))*(1-alpha*.44)
    target=torch.zeros(n*(3 if motion else 1),1,hw,hw,device=device,dtype=torch.long)
    palette=torch.tensor(PALETTE,device=device,dtype=torch.float)
    if triangles:
        # A separate HUD variant uses coloured triangles and a blue/white opponent disc.
        palette[1]=color(247,14,9).flatten()
        if variant:
            base=base.clamp(0,255)
            palette[6]=color(0,94,137).flatten()
            palette[8]=color(0,151,250).flatten()
            palette[13]=color(255,195,95).flatten()
        else:
            offset=color(2,7,33)-rand()*6
            base=base+(triple(offset) if motion else offset)
    if mixed_discs:
        if not triangles:raise ValueError('Disc palette requires triangle layout')
        red=rand()<.5
        disc=torch.where(red,color(50,13,215),color(247,14,9))+(rng(3,1,1)-.5)*34
        edge=torch.where(red,color(12,12,175),color(112,25,10))
        edge=torch.where(rand()<.4,color(10,10,10),edge)
        if motion:disc,edge=triple(disc),triple(edge)
    for i in range(5):
        k=torch.randint(1,len(LABELS),(n,1,1,1),device=device)
        k=torch.where(rand()<(.36 if triangles else .18),1,k)
        if triangles:k=torch.where(k==3,1,k)
        if motion:k=triple(k)
        k=torch.where((k==3)&(alpha<.5),1,k)
        u=(x-rand()*hw)/(rand()*.16+.92)
        v=(y-rand()*hw)/(rand()*.16+.92)
        if motion:
            speed=rand()**1.5*2.7
            angle=rand()*6.283185
            u=drift(u,speed*angle.cos())
            v=drift(v,speed*angle.sin())
        d=(u*u+v*v).sqrt()
        tri=torch.maximum((u.abs()-(v+2.55)*.56)*.89,v-1.85)
        plus=torch.maximum(torch.minimum(u.abs(),v.abs())-1.03,torch.maximum(u.abs(),v.abs())-3.4)
        sd=torch.where(k==1,tri,torch.where(k==2,plus,d-torch.where(k==3,1.98,2.44)))
        if triangles and not opposing_triangles:sd=torch.where(k==1,d-2.37,torch.where(k==2,plus,tri))
        fg=(.5-sd).clamp(0,1)
        outline=(.5+torch.where(k==3,1.54,1.06)-sd).clamp(0,1)
        jitter=(rng(3,1,1)-.5)*15
        col=palette[k.flatten()].view(-1,3,1,1)+(triple(jitter) if motion else jitter)
        if mixed_discs:col=torch.where(k==1,disc,col)
        icon=fg*col+(outline-fg)*torch.where(k==3,213.,10.)
        if triangles:icon=fg*col+(outline-fg)*torch.where(k==1,245.,10.)
        if mixed_discs:icon=fg*col+(outline-fg)*torch.where(k==1,245.,edge)
        if backgrounds is not None:
            # Leave some true background-only patches and vary opacity by shape.
            keep=triple(rand()>.16)
            icon=icon*keep
            outline=outline*keep
            sd=torch.where(keep,sd,100.)
            d=torch.where(keep,d,100.)
        base=base*(1-alpha*outline)+alpha*icon
        target=torch.where(sd<1.1,0,target)
        target=torch.where(d<1.35,k,target)
    # Model 4:2:0 chroma loss, subpixel resampling and quantization.
    luma=(base*color(.114,.587,.299)).sum(1,keepdim=True)
    chroma=base-luma
    chroma=F.interpolate(F.avg_pool2d(chroma,2),size=hw,mode='bilinear')
    filtered=chroma+luma
    if motion:
        n*=3
    base=filtered+(base-filtered)*rand()*(.17 if variant else .35)
    base=base+(F.avg_pool2d(base,3,1,1)-base)*rand()*.52
    base+=torch.randn_like(base)*(1+rand()*3)
    if motion:
        base=base.reshape(-1,9,hw,hw)
        target=target[1::3]
    return (base.clamp(0,255)-90)/64,target.squeeze(1)


def main(triangles=False,variant=False):
    if variant:triangles=True
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<9*1024**3:
        raise RuntimeError('Needs idle GPU')
    torch.manual_seed(1973)
    torch.set_num_threads(2)
    model=Symbols().to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(model.parameters(),lr=.003)
    steps=2800 if variant else 1800
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.004,total_steps=steps,pct_start=.1)
    start=time.monotonic()
    for i in range(steps):
        if i%50==0:guard()
        imgs,y=synth(48,'cuda',triangles=triangles,variant=variant)
        scores=model(imgs.contiguous(memory_format=torch.channels_last))
        ce=F.cross_entropy(scores,y,reduction='none')
        loss=(ce*(1-(-ce).exp())*torch.where(y>0,8.,1.)).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%200==0:print(i,round(loss.item(),5),round(time.monotonic()-start,1),flush=True)
    if not torch.isfinite(loss):raise RuntimeError('invalid training')
    WEIGHTS.parent.mkdir(exist_ok=True)
    destination=WEIGHTS.with_name('triangle-radar-v1.pt') if triangles else WEIGHTS
    if variant:destination=WEIGHTS.with_name('triangle-radar-v2.pt')
    tmp=destination.with_suffix('.partial')
    torch.save(model.eval().cpu().state_dict(),tmp)
    tmp.replace(destination)
    report='triangle-training.json' if triangles else 'radar-training.json'
    if variant:report='triangle-training-v2.json'
    save(LAB/report,dict(steps=steps,examples=steps*48,seed=1973,seconds=time.monotonic()-start,
        reserved_mib=torch.cuda.max_memory_reserved()//2**20,loss=loss.item(),labels=LABELS))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--triangles',action='store_true')
    parser.add_argument('--triangle-variant',action='store_true')
    args=parser.parse_args()
    main(args.triangles,args.triangle_variant)
