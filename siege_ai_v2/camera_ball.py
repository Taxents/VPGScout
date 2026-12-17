"""Direct ball observations in camera pixels. This model does not estimate pitch position."""
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

WEIGHTS=Path(__file__).parent/'models'/'camera-ball-v1.pt'
WIDTH,HEIGHT=960,540


class BallNet(nn.Sequential):
    """Stride two, 21 px receptive field. Keep native detail before downsampling."""
    def __init__(self):
        seq=[]
        for a,b,stride in [(3,16,1),(16,24,2),(24,24,1),(24,24,1),(24,24,1),(24,16,1)]:
            seq.extend((nn.Conv2d(a,b,3,stride=stride,padding=1,bias=False),nn.BatchNorm2d(b),nn.SiLU()))
        super().__init__(*seq,nn.Conv2d(16,1,1))


def load(device='cuda',path=WEIGHTS):
    net=BallNet()
    net.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
    net.eval().to(device,memory_format=torch.channels_last)
    return net.half() if torch.device(device).type=='cuda' else net


def rescore(net,x,locations,scores):
    """Recheck eight 32 px crops per frame. The network has a 21 px receptive field."""
    n,k=locations.shape
    cx=locations%(WIDTH//2)*2
    cy=locations//(WIDTH//2)*2
    offsets=torch.arange(-16,16,device=x.device)
    ii=(cy[:,:,None,None]+offsets[:,None]).clamp(0,HEIGHT-1)
    jj=(cx[:,:,None,None]+offsets[None,:]).clamp(0,WIDTH-1)
    batch=torch.arange(n,device=x.device)[:,None,None,None]
    crops=x.permute(0,2,3,1)[batch,ii,jj].reshape(n*k,32,32,3).permute(0,3,1,2)
    vote=net(crops)[:,0,7:10,7:10].amax((1,2)).sigmoid().reshape(n,k)
    # Never invent a new peak. Give the second reader at most half the vote.
    return torch.where(scores>=.12,torch.maximum(scores,(scores+vote)*.5),scores)


@torch.inference_mode()
def candidates(net,frames,verifier=None,hud=False,paired=False):
    if not len(frames):return []
    images=np.stack([cv2.resize(fr,(WIDTH,HEIGHT),interpolation=cv2.INTER_AREA)
                     if fr.shape[:2]!=(HEIGHT,WIDTH) else fr for fr in frames])
    p=next(net.parameters())
    x=torch.from_numpy(images).to(p.device).permute(0,3,1,2).to(p.dtype)
    x=(x-112)/64
    heat=net(x).sigmoid()
    # Padding is outside the training crop's valid receptive field.
    heat[:,:,:,:6]=0
    heat[:,:,:,-6:]=0
    heat[:,:,:16]=0
    heat[:,:,-13:]=0
    heat[:,:,:38,:83]=0
    heat[:,:,236:,:125]=0
    heat[:,:,236:,355:]=0
    # Play remains visible through the translucent minimap near the touchline.
    peak=heat==F.max_pool2d(heat,5,stride=1,padding=2)
    scores,locations=(heat*peak).flatten(1).topk(8)
    primary=scores
    if verifier is not None:scores=rescore(verifier,x,locations,scores)
    values=[primary,scores] if paired else [scores]
    out=torch.stack([locations%(WIDTH//2)*2,locations//(WIDTH//2)*2,*values],-1).cpu().tolist()
    rows=[[[int(x),int(y),*(round(v,4) for v in q)] for x,y,*q in row if q[0]>=.08] for row in out]
    if hud:
        from .ball_hud import filter_peaks
        rows=[filter_peaks(img,row) for img,row in zip(images,rows,strict=True)]
    if verifier is not None:
        for row in rows:row.sort(key=lambda p:-p[2])
    return rows
