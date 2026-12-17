"""Lightweight broadcast-player student. Outputs foot positions and visible heights."""
from pathlib import Path
import cv2,numpy as np,torch
from torch import nn
from torch.nn import functional as F

MODEL=Path(__file__).parent/'models'/'camera-players-v1.pt'
W,H=960,540


class PlayerNet(nn.Sequential):
    """Stride four. The first map scores body centres, the other three refine geometry."""
    def __init__(self):
        blocks=[]
        for a,b,stride in [(3,24,2),(24,24,1),(24,32,2),(32,48,1),(48,48,1),
                           (48,48,1),(48,48,1),(48,32,1),(32,24,1)]:
            blocks.extend([nn.Conv2d(a,b,3,stride=stride,padding=1,bias=False),nn.BatchNorm2d(b),nn.SiLU()])
        super().__init__(*blocks,nn.Conv2d(24,4,1))


def load(device='cuda',path=MODEL):
    net=PlayerNet()
    net.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
    net.eval().to(device,memory_format=torch.channels_last)
    return net.half() if torch.device(device).type=='cuda' else net


@torch.inference_mode()
def detect(net,images,threshold=.35):
    if not images:return []
    data=np.stack([cv2.resize(fr,(W,H),interpolation=cv2.INTER_AREA)
                   if fr.shape[:2]!=(H,W) else fr for fr in images])
    p=next(net.parameters())
    x=torch.from_numpy(data).to(p.device).permute(0,3,1,2).to(p.dtype)
    out=net((x-112)/64).float()
    heat=out[:,0:1].sigmoid()
    # Training excludes the outer three cells. Suppress padding responses
    # before peak selection so they cannot crowd out people on the pitch.
    heat[:,:,:3,:]=heat[:,:,-3:,:]=0
    heat[:,:,:,:3]=heat[:,:,:,-3:]=0
    maximum=heat==F.max_pool2d(heat,3,1,1)
    scores,index=(maximum*heat).flatten(1).topk(48)
    dx,dy,height=out[:,1:].flatten(2).gather(2,index[:,None].expand(-1,3,-1)).unbind(1)
    u=4*(index%(W//4)+dx)
    y=4*(index//(W//4)+dy)
    h=height*20+35
    peaks=torch.stack([u,y+h/2,h,scores],-1).cpu().tolist()
    results=[]
    for row in peaks:
        people=[]
        for x,y,h,q in row:
            if q<threshold:break
            if not (5<x<W-5 and 55<y<H-38 and 15<h<90):continue
            if any(abs(x-u)<.2*h and abs(y-v)<.3*h for u,v,_,_ in people):continue
            people.append([round(x),round(y),round(h),round(q,3)])
        results.append(people)
    return results


class StudentDetector:
    """Experimental worker adapter. Ball observations come from CameraStream."""
    device='cuda'

    def __init__(self):
        self.model=load()

    def detect_batch(self,frames):
        from .stage2_detectors import DetectedBox
        results=[]
        for frame,row in zip(frames,detect(self.model,frames),strict=True):
            height,width=frame.shape[:2]
            sx,sy=width/W,height/H
            boxes=[]
            for x,y,h,q in row:
                boxes.append(DetectedBox(max(0,(x-h*.26)*sx),max(0,(y-h)*sy),
                    min(width,(x+h*.26)*sx),y*sy,q,'player',(x*sx,y*sy),'playernet'))
            results.append((boxes,[]))
        return results

    def unload(self):
        self.model=None


def ball_boxes(camera,ingest,period_starts,fps):
    from .stage2_detectors import DetectedBox
    from .ball_path import select
    if camera is None or camera.error:
        raise RuntimeError('Student detector requires the camera ball stream')
    path=select(camera.rows,fps,ingest.live_frame_mask,set(ingest.cut_frames)|set(period_starts))
    sx,sy=ingest.width/W,ingest.height/H
    return [[DetectedBox((p[0]-3)*sx,(p[1]-3)*sy,(p[0]+3)*sx,(p[1]+3)*sy,
                         p[2],'ball',(p[0]*sx,p[1]*sy),'camera_ball')] if p else [] for p in path]
