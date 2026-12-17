"""Auxiliary centre predictions over one second of radar motion."""
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F
from .temporal_radar import TemporalRadar


WEIGHTS=Path(__file__).with_name('models')/'seven-triangles-v1.pt'


def load_model():
    if torch.cuda.mem_get_info()[0]<768*1024**2:raise RuntimeError('Low GPU memory')
    net=TemporalRadar()
    net.body[0]=torch.nn.Conv2d(21,40,3,padding=1,bias=False)
    net.load_state_dict(torch.load(WEIGHTS,weights_only=True,map_location='cpu'))
    return net.to('cuda',memory_format=torch.channels_last).eval()


@torch.inference_mode()
def infer(net,batch):
    raw=torch.from_numpy(np.stack(batch)).cuda().float().permute(0,3,1,2)
    result=[]
    for i in range(0,len(batch)-6,24):
        x=raw[i:i+30].unfold(0,7,1).permute(0,4,1,2,3).flatten(1,2)
        sh,_=net(((x-90)/64).contiguous(memory_format=torch.channels_last))
        prob=sh.softmax(1)[:,4]
        maxima=F.max_pool2d(prob,5,1,2)
        scores,idx=torch.where(prob==maxima,prob,0.).flatten(1).topk(32,1)
        data=torch.stack([idx%224,idx//224,(scores*255).round()],2).byte().cpu().numpy()
        for row in data:
            x,y,q=row.T
            result.append(row[(x>=13)&(x<=210)&(y>=11)&(y<=116)&(q>=55)])
    return result


class Window:
    """Hold only three past samples and up to three pending future centres."""
    def __init__(self):
        self.tail=[]
        self.net=None
        self.visible=[]

    def push(self,images,visible,final):
        if len(images)!=len(visible):raise ValueError('Different auxiliary timeline')
        if not images:return []
        if not self.tail:self.tail=[images[0]]*3
        self.tail.extend(images)
        self.visible.extend(visible)
        if final:self.tail.extend([images[-1]]*3)
        count=len(self.tail)-6
        if count<=0:return []
        if any(self.visible[:count]):
            if self.net is None:self.net=load_model()
            points=infer(self.net,self.tail)
            if len(points)!=count:raise ValueError('Different auxiliary output')
            rows=[r[r[:,2]>=155] for r in points]
        else:
            rows=[np.empty((0,3),np.uint8) for _ in range(count)]
        del self.tail[:count]
        del self.visible[:count]
        if final:self.tail.clear()
        return rows

