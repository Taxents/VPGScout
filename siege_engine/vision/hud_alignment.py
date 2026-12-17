"""Find the raised Clubs radar while a lower-third lineup is scrolling.

The UI shrinks around its horizontal centre and the rule underneath it
moves up by 60 pixels at 720p. Pitch and camera coordinates do not move.
Measure the two banner edges independently of the markers. In the short
animation on each flank, require the radar's own thin baseline as well.
"""
from collections import deque
from functools import lru_cache

import numpy as np
import torch
from torch.nn import functional as F


def banner_rows(rgb):
    """Keep the original pixels from the four horizontal probes."""
    h,w = rgb.shape[1:3]
    stride = max(1,round(w/120))
    y = [round(h*k/720) for k in (635,644,675,684)]
    # Read a few pixels per column. A shirt, touchline, or turf stripe
    # cannot vote merely because one of the pigment tests succeeds.
    return rgb[:,y,round(.16*w):round(.84*w):stride]


def banner(rgb):
    return banner_strength(banner_rows(rgb).cpu().numpy())


def banner_strength(rows):
    """Fraction of columns with matching solid paint and both hard edges."""
    crop=rows.astype(np.int16)
    a,b,c,d = crop.transpose(1,0,2,3)
    r,g,blue = b.transpose(2,0,1)
    paint = ((b.min(2) >= 210) | (b.max(2) <= 35) |
             ((g >= 190) & (r <= 65) & (blue <= 165)))
    agree = np.abs(b-c).max(2) <= 28
    edges = (np.abs(a-b).max(2) >= 47) & (np.abs(c-d).max(2) >= 47)
    return (paint & agree & edges).mean(1)


def raised_ranges(scores):
    """Half-open runs with a short allowance for the change of team strip."""
    strong = np.flatnonzero(np.asarray(scores) >= .23)
    if len(strong)<3:
        return []
    runs = []
    for group in np.split(strong,np.flatnonzero(np.diff(strong)>7)+1):
        if len(group) < 3 or group[-1]-group[0] > 2*len(group)+5:
            continue
        runs.append((int(group[0]),int(group[-1])+1))
    return runs


def baseline(rgb):
    """Score thin horizontal highlights within the HUD and discount pitch lines."""
    h,w = rgb.shape[1:3]
    patch = rgb[:,round(h*622/720):round(h*696/720),round(w*480/1280):round(w*800/1280)]
    if (h,w) != (720,1280):
        patch = F.interpolate(patch.permute(0,3,1,2).float(),size=(74,320),
                              mode="bilinear",align_corners=False).permute(0,2,3,1)
    mono = patch.cpu().numpy().mean(3,dtype=np.float32)
    residual = mono[:,6:67] - .5*(mono[:,4:65]+mono[:,8:69])
    # Median contrast inside and outside the two corners distinguishes
    # the faint HUD rule from a line on the broadcast pitch.
    middle = np.median(residual[:,:,57:263],axis=2)
    side = np.median(np.concatenate((residual[:,:,:30],residual[:,:,-30:]),axis=2),axis=2)
    return (middle - np.maximum(0,side))[:,::-1]  # 0..60 pixels above y=688


def offsets(rgb, first, runs):
    """Return a measured lift and validity flag for every temporal input."""
    ticks = first+np.arange(len(rgb))
    lift = np.zeros(len(ticks),np.int16)
    valid = np.ones(len(ticks),bool)
    for start,stop in runs:
        if stop+11 <= first or start-10 >= first+len(rgb):
            continue
        plateau = (ticks >= start) & (ticks < stop)
        lift[plateau] = 60
        # A strip is fully drawn after the HUD starts moving. Its removal
        # precedes the reverse animation. Find the actual line, or abstain.
        approach = (start-ticks >= 1) & (start-ticks <= 10)
        departure = (ticks >= stop) & (ticks < stop+11)
        flank = np.flatnonzero(approach | departure)
        if not len(flank):
            continue
        measured = baseline(rgb[flank])
        for i,scores in zip(flank,measured,strict=True):
            delta = start-ticks[i] if approach[i] else ticks[i]-stop
            expected = np.clip(60 - (delta-1)*8.55,0,60)
            distance = np.abs(np.arange(61)-expected)
            best = int(np.argmax(np.where(distance<=17,scores-.062*distance,-np.inf)))
            if scores[best] >= 1.65:
                lift[i] = best
            elif expected > 0:
                valid[i] = False
    return lift,valid


@lru_cache(maxsize=6)
def _grid(height,width,device,stream):
    top,left = round(height*540/720),round(width*464/1280)
    y,x = torch.meshgrid(torch.arange(top,height,device=device,dtype=torch.float32),
                         torch.arange(left,width-left,device=device,dtype=torch.float32),indexing="ij")
    xy = torch.stack(((x+.5)*(2/width)-1, (y+.5)*(2/height)-1),2)
    # The line under the radar moves from 688 to 628, and both pitch
    # dimensions shrink by one tenth in the raised state.
    step = (xy.new_tensor([0.,2*688/720-1])-xy)/600 - xy.new_tensor([0.,2/720])
    return top,left,xy,step


def align(rgb,lift,valid):
    """Return isolated radar context. The original source also feeds OCR and ball."""
    selected = np.flatnonzero((lift>0) | ~valid)
    if not len(selected):
        return rgb
    h,w = rgb.shape[1:3]
    stream = torch.cuda.current_stream(rgb.device).cuda_stream if rgb.is_cuda else None
    top,left,xy,step = _grid(h,w,rgb.device,stream)
    indices = torch.as_tensor(selected,device=rgb.device)
    depth = torch.as_tensor(lift[selected],device=rgb.device,dtype=torch.float32)
    grid = xy + depth[:,None,None,None]*step
    warped = F.grid_sample(rgb[indices].permute(0,3,1,2).float(),grid,
                           padding_mode="border",align_corners=False)
    result = rgb.clone()
    result[indices,top:,left:w-left] = warped.round().byte().permute(0,2,3,1)
    if not valid.all():
        result[torch.as_tensor(np.flatnonzero(~valid),device=rgb.device)] = 0
    return result


class Alignment:
    """Bounded look-ahead. Store numeric evidence only after each batch leaves."""
    def __init__(self,n):
        self.strength = np.zeros(n,np.float32)
        self.lift = np.zeros(n,np.int16)
        self.valid = np.ones(n,bool)

    def delayed(self,frames):
        queue = deque()
        for batch in frames:
            first,count,rgb,*_ = batch
            self.strength[first:first+count] = banner(rgb[10:10+count*5:5])
            queue.append(batch)
            while queue and queue[0][0]+queue[0][1]+16 <= first+count:
                yield queue.popleft()
        while queue:
            yield queue.popleft()

    def apply(self,rgb,first):
        runs = raised_ranges(self.strength)
        if not runs:
            return rgb
        lift,valid = offsets(rgb, first-2, runs)
        self.lift[first:first+len(rgb)-4] = lift[2:-2]
        self.valid[first:first+len(rgb)-4] = valid[2:-2]
        return align(rgb,lift,valid)

    def report(self):
        return dict(banners=raised_ranges(self.strength),
                    shifted=int((self.lift>0).sum()), withheld=int((~self.valid).sum()))
