"""Learn weak HUD geometry on moving background from outside the radar. No footage writes."""
from collections import deque
import time,torch,numpy as np
from torch.nn import functional as F
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .baseline import LAB,digest,save
from .train_radar import synth

PARENT=LAB/'radar-motion-triangles.pt'
OUTPUT=LAB/'radar-fade.pt'


def real_grass(url):
    recent=deque(maxlen=3)
    patches=[]
    for i,im in enumerate(crops(url,280,140,hz=6,left=288)):
        recent.append(im)
        if len(recent)<3 or i%2:continue
        region=np.stack(recent).reshape(3,4,32,7,32,3).transpose(1,3,0,5,2,4).reshape(-1,3,3,32,32)
        mean=region.mean(axis=(1,3,4))
        ok=(mean[:,1]>mean[:,2]+8)&(mean[:,1]>mean[:,0]+25)
        patches.append(region[ok])
    return torch.from_numpy(np.concatenate(patches)).to('cuda')


def run(opposing_triangles=False):
    output=LAB/'radar-colour-discs.pt' if opposing_triangles else OUTPUT
    parent=OUTPUT if opposing_triangles else PARENT
    guard()
    torch.manual_seed(1973)
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url('2955082351',prefer_height=720)
    bank=real_grass(url)
    print('Local moving backgrounds',len(bank),flush=True)
    net=TemporalRadar()
    net.load_state_dict(torch.load(parent,map_location='cpu',weights_only=True))
    net.to('cuda',memory_format=torch.channels_last)
    steps=3600 if opposing_triangles else 2400
    opt=torch.optim.AdamW(net.parameters(),lr=.00024)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.00045,total_steps=steps,pct_start=.1)
    start=time.monotonic()
    curves=[]
    for i in range(steps):
        if i%150==0:guard()
        imgs,y=synth(64,'cuda',motion=True,triangles=True,variant=True,mixed_discs=True,
                     opposing_triangles=opposing_triangles,backgrounds=bank if i%3 else None)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            sh,col=net(imgs.contiguous(memory_format=torch.channels_last))
            ce=F.cross_entropy(sh,y.clamp_max(4),reduction='none')
            geom=(ce*(1-(-ce).exp())*torch.where(y>0,9.,1.)).mean()
            cls=(F.cross_entropy(col,(y-4).clamp_min(0),reduction='none')*(y>=4)).mean()
            loss=geom+2*cls
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%300==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Invalid training')
            curves.append([i,geom.item(),cls.item(),time.monotonic()-start])
            print(curves[-1],flush=True)
    tmp=output.with_suffix('.partial')
    torch.save(net.eval().cpu().state_dict(),tmp)
    tmp.replace(output)
    save(LAB/('discs-training.json' if opposing_triangles else 'fade-training.json'),dict(steps=steps,triplets=64*steps,curves=curves,
        parent=digest(parent),weights=digest(output),bank=len(bank),source='2955082351',
        crop=[288,566,224,128],start=280,duration=140))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--opposing-triangles',action='store_true')
    run(**vars(parser.parse_args()))
