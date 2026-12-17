"""Flat 2D Clubs radar. Separate the broadcast symbol from the player identity."""
from pathlib import Path
import cv2
import numpy as np
import torch
from torch import nn

WEIGHTS=Path(__file__).parent/'models'/'flat-radar-v2.pt'
LABELS=['none','triangle','ball','ring','cyan','yellow','brown','grey','orange','pink','green','purple','indigo','sky','cream']


class Symbols(nn.Sequential):
    def __init__(self):
        blocks=[]
        for a,b in [(3,24),(24,32),(32,32),(32,32),(32,24)]:
            blocks.extend([nn.Conv2d(a,b,3,padding=1,bias=False),nn.BatchNorm2d(b),nn.SiLU()])
        super().__init__(*blocks,nn.Conv2d(24,len(LABELS),1))


def crop(frame):
    h,w=frame.shape[:2]
    region=frame[round(h*566/720):round(h*694/720),round(w*528/1280):round(w*752/1280)]
    return cv2.resize(region,(224,128),interpolation=cv2.INTER_AREA)


def load(device,path=WEIGHTS):
    weights=torch.load(path,map_location='cpu',weights_only=True)
    model=Symbols()
    model.load_state_dict(weights)
    return model.eval().to(device,memory_format=torch.channels_last)


@torch.inference_mode()
def detect(model,images,*,observations=None,colour_batches=None):
    if not len(images):return []
    x=torch.from_numpy(np.stack(images)).to(next(model.parameters()).device).float().permute(0,3,1,2)
    scores=model((x-90)/64).softmax(1)
    if colour_batches is not None:
        from .colour_peaks import extract as extract_colours
        # A missing batch invalidates this optional timeline in hls_streamer.
        # Keep collecting the original radar and the paired observations.
        try:colour_batches.append(extract_colours(scores[1::2]))
        except (RuntimeError,ValueError):colour_batches.clear()
    values,labels=scores[:,1:].max(1)
    high=torch.nn.functional.max_pool2d(values,5,1,2)
    if observations is not None:
        # Keep sparse colour alternatives and shape evidence, independently of
        # the winning class. Scores are quantized only in this research stream.
        from .radar_observations import extract
        observations.extend(extract(scores,images))
    n,y,x=torch.where((values==high)&(values>.42))
    rows=[[] for _ in images]
    data=torch.stack((n,x,y,labels[n,y,x]+1,values[n,y,x]),1).cpu().tolist()
    for i,u,v,k,s in data:
        if 9<=u<=213 and 8<=v<=120:
            rows[int(i)].append([int(u),int(v),int(k),round(s,3)])
    return rows


class Scanner:
    """Bounded raw symbol batches. Stop early on other HUD layouts."""
    def __init__(self,fps,device=None):
        self.fps=fps
        self.device=device or ('cuda' if torch.cuda.is_available() else 'cpu')
        self.rows=[]
        self.batch=[]
        self.model=None
        self.enabled=WEIGHTS.is_file()
        self.opening=False
        self.error=None
        self.tri_model=None
        self.tri_rows=[]
        self.triangles=False
        self.try_triangles=True

    def append(self,frame):
        if not self.enabled:return
        self.batch.append(crop(frame))
        if len(self.batch)>=24:self.flush()

    def flush(self):
        if not self.batch:return
        try:
            from . import triangle_radar as alt
            if self.triangles:
                self.rows.extend(alt.clean(row) for row in detect(self.tri_model,self.batch))
                return
            if self.model is None:self.model=load(self.device)
            rows=detect(self.model,self.batch)
            if not self.opening:
                from .lineup_tracking import kickoff,colored_opening
                self.opening=bool(kickoff(rows) or colored_opening(self.rows[-1:]+rows))
            self.rows.extend(rows)
            if not self.opening and self.try_triangles and alt.MODEL.is_file():
                try:
                    if self.tri_model is None:self.tri_model=load(self.device,alt.MODEL)
                    self.tri_rows.extend(alt.clean(row) for row in detect(self.tri_model,self.batch))
                    if alt.opening(self.tri_rows[-len(rows)-max(3,round(self.fps)):],self.fps):
                        self.triangles=self.opening=True
                        self.rows,self.tri_rows=self.tri_rows,[]
                        self.model=None
                except (OSError,ValueError,RuntimeError):
                    self.try_triangles=False
                    self.tri_model=None
                    self.tri_rows.clear()
            if self.opening and not self.triangles:
                self.tri_model=None
                self.tri_rows.clear()
            if not self.opening and len(self.rows)>self.fps*160:
                self.enabled=False
                self.rows.clear()
                self.model=None
                self.tri_model=None
                self.tri_rows.clear()
        except (OSError,ValueError,RuntimeError) as err:
            self.error=type(err).__name__
            self.enabled=False
            self.model=None
            self.rows.clear()
        finally:
            self.batch.clear()

    def finish(self):
        self.flush()
        self.model=None
        self.tri_model=None
        self.tri_rows.clear()
        if self.triangles and self.opening and not self.error:
            return dict(rows=self.rows,error=None,layout='triangles')
        return dict(rows=self.rows if self.opening else [],error=self.error)

