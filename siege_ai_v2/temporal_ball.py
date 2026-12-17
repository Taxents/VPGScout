"""Native-size ball heatmap from three consecutive 6 Hz frames."""
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from .camera_ball import BallNet

WEIGHTS=Path(__file__).with_name("models")/"ball-motion-v1.pt"


def model():
    net=BallNet()
    net[0]=nn.Conv2d(5,16,3,padding=1,bias=False)
    return net


def load(device="cpu",path=WEIGHTS):
    net=model()
    net.load_state_dict(torch.load(path,weights_only=True,map_location="cpu"))
    net.eval().to(device,memory_format=torch.channels_last)
    return net.half() if torch.device(device).type=="cuda" else net


def features(a,b,c):
    gray=[cv2.cvtColor(x,cv2.COLOR_BGR2GRAY) for x in (a,b,c)]
    return np.dstack((b,cv2.absdiff(gray[0],gray[1]),cv2.absdiff(gray[2],gray[1])))


def normalize(x):
    return (x-x.new_tensor([112,112,112,16,16])[None,:,None,None])/64


@torch.inference_mode()
def peaks(net,batch):
    """Output in the existing 960 x 540 camera coordinate convention."""
    param=next(net.parameters())
    # Upload packed bytes first. Converting before the copy expands every
    # frame on the CPU. All 256 byte values are represented exactly in FP16.
    x=torch.from_numpy(np.stack(batch)).to(param.device).permute(0,3,1,2).to(param.dtype)
    heat=net(normalize(x)).sigmoid()
    h,w=heat.shape[-2:]
    heat[:,:,:int(.06*h)]=0
    heat[:,:,int(.95*h):]=0
    heat[:,:,:int(.15*h),:int(.18*w)]=0
    heat[:,:,int(.86*h):,:int(.27*w)]=0
    heat[:,:,int(.86*h):,int(.73*w):]=0
    heat[:,:,:,:6]=0
    heat[:,:,:,-6:]=0
    values,idx=(heat*(F.max_pool2d(heat,5,1,2)==heat)).flatten(1).topk(8)
    found=torch.stack([(idx%w).float()*1920/x.shape[3],(idx//w).float()*1080/x.shape[2],values],-1)
    return [[[round(u,2),round(v,2),round(q,4)] for u,v,q in row if q>=.25]
            for row in found.cpu().tolist()]
