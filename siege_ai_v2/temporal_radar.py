"""Three-frame radar centre, marker type and colour. Isolated candidate weights."""
import time
import torch
from torch import nn
from torch.nn import functional as F
from .baseline import LAB,digest,save
from .train_radar import synth
from .gpu_bench import guard

WEIGHTS=LAB/'radar-motion-1.pt'


class TemporalRadar(nn.Module):
    def __init__(self):
        super().__init__()
        layers=[]
        for a,b in [(9,40),(40,48),(48,48),(48,48),(48,32),(32,32)]:
            layers.extend((nn.Conv2d(a,b,3,padding=1,bias=False),nn.BatchNorm2d(b),nn.SiLU()))
        self.body=nn.Sequential(*layers)
        self.shape=nn.Conv2d(32,5,1)
        self.colour=nn.Conv2d(32,11,1)

    def forward(self,x):
        z=self.body(x)
        return self.shape(z),self.colour(z)


def train(steps=6400,triangles=False):
    destination=LAB/'radar-motion-triangles.pt' if triangles else WEIGHTS
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<7*1024**3:
        raise RuntimeError('GPU busy')
    torch.manual_seed(1973)
    torch.set_num_threads(2)
    torch.backends.cudnn.allow_tf32=True
    model=TemporalRadar().to('cuda',memory_format=torch.channels_last)
    opt=torch.optim.AdamW(model.parameters(),lr=.002)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.003,total_steps=steps,pct_start=.08)
    start=time.monotonic()
    curves=[]
    for i in range(steps):
        if i%200==0:guard()
        imgs,y=synth(64,'cuda',motion=True,triangles=triangles,variant=triangles,mixed_discs=triangles)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            shape,colour=model(imgs.contiguous(memory_format=torch.channels_last))
            ce=F.cross_entropy(shape,y.clamp_max(4),reduction='none')
            centres=(ce*(1-(-ce).exp())*torch.where(y>0,9.,1.)).mean()
            colours=(F.cross_entropy(colour,(y-4).clamp_min(0),reduction='none')*(y>=4)).mean()
            loss=centres+3*colours
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if i%400==0 or i==steps-1:
            if not torch.isfinite(loss):raise RuntimeError('Non-finite training loss')
            curves.append([i,centres.item(),colours.item(),time.monotonic()-start])
            print(curves[-1],flush=True)
    tmp=destination.with_suffix('.partial')
    torch.save(model.eval().cpu().state_dict(),tmp)
    tmp.replace(destination)
    save(LAB/('triangle-temporal-training.json' if triangles else 'temporal-training.json'),dict(steps=steps,examples=steps*64,seed=1973,
        weights=digest(destination),curves=curves,reserved_mib=torch.cuda.max_memory_reserved()//2**20))


if __name__=='__main__':
    import sys
    train(triangles='--triangles' in sys.argv)
