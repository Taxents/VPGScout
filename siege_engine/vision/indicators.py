"""Controller geometry anchored to the detected body, in 960x540 coordinates.

A shared white pointer is not a player ID. Only the location, match score
and measured colour leave the device. Text extraction is limited to pairs
with a visible line above the controller.
"""
from functools import lru_cache

import numpy as np
import torch
from torch.nn import functional as F


@lru_cache(maxsize=3)
def vocabulary(device):
    from siege_ai_v2.overhead import TEMPLATES, COLORS, KEYS, OUTLINE
    templates = torch.as_tensor(np.stack(TEMPLATES),device=device,dtype=torch.float32)
    templates -= templates.mean((1,2),keepdim=True)
    templates /= templates.square().sum((1,2),keepdim=True).sqrt()
    core = torch.as_tensor(np.flatnonzero(OUTLINE.reshape(-1)==2),device=device)
    return (templates[:,None],core,torch.as_tensor(COLORS,device=device),
            torch.as_tensor(KEYS,device=device),torch.tensor([.299,.587,.114],device=device))


def detect(frame,players):
    """Two normalised template correlations, with a second-peak veto."""
    batch,width = players.shape[:2]
    device = players.device
    templates,core,colours,keys,weights = vocabulary(device)
    x,y,h,q = players[:,:,:4].reshape(-1,4).T
    left = x.round().long()-13
    top = (y-h).round().long()-26
    rows = torch.arange(batch,device=device).repeat_interleave(width)
    xx = (left[:,None,None]+torch.arange(27,device=device)[None,None,:]).clamp(0,959)
    yy = (top[:,None,None]+torch.arange(28,device=device)[None,:,None]).clamp(0,539)
    patch = frame[rows[:,None,None],yy,xx]
    gray = (patch.float()*weights).sum(-1).round()[:,None]
    mean = F.avg_pool2d(gray,9,stride=1)
    var = F.avg_pool2d(gray.square(),9,stride=1)-mean.square()
    scores = (F.conv2d(gray,templates)/(var.clamp_min(.01)*81).sqrt()).amax(1)
    score,ix = scores.flatten(1).max(1)
    v,u = ix//19,ix%19
    window = ((torch.arange(19,device=device)[None,None,:]-u[:,None,None]).abs()<=3)&(
              (torch.arange(20,device=device)[None,:,None]-v[:,None,None]).abs()<=3)
    runner = scores.masked_fill(window,0).amax((1,2))
    base = torch.arange(len(ix),device=device)[:,None]
    values = patch[base,v[:,None]+core//9,u[:,None]+core%9].float().flip(2)
    # The outline's central samples have even cardinality. Use the same
    # midpoint as the original robust colour reader.
    sorted_values = values.sort(1).values
    bgr = .5*(sorted_values[:,len(core)//2]+sorted_values[:,(len(core)-1)//2])
    error = (bgr[:,None]-colours).square().sum(2).sqrt()
    closest,idx = torch.topk(error,2,largest=False)
    label = keys[idx[:,0]]
    keep = ((q>.51)&(h>=14)&(h<=90)&(left>=0)&(left+27<=960)&
            (top>=0)&(top+28<=540)&(score>=.62)&(runner<=torch.clamp(score-.12,min=.56))&
            (values.var(1,correction=0).amax(1)<=48**2)&(closest[:,0]<=49)&
            (closest[:,1]-closest[:,0]>=10))
    marks = torch.cat((torch.stack((left+u+4,top+v+3,label,score),1),bgr),1)
    return marks.masked_fill(~keep[:,None],0).reshape(batch,width,7)


def captions(rgb,marks,ticks,*,phase=0):
    """Read the badge-free shirt label style and other platform badges.

    Only rows with plausible text leave the device. Check the original
    pixels and centring before sending a patch to either recognizer.
    """
    from siege_ai_v2.scouting_caption import aligned_caption
    batch,h,w,_ = rgb.shape
    device = rgb.device
    u,v,colour,q = marks[:,:,:4].unbind(2)
    x,y = (u*4/3).round().long(),(v*4/3).round().long()
    gate = torch.as_tensor(ticks%2==phase,device=device)[:,None]
    good = gate & (q>=.64)&(x>=85)&(x<1194)&(y>=28)&(y<=667)
    row = torch.arange(batch,device=device)
    def scaled(xx,yy):
        return (((2*xx+1)*w)//2560).clamp(0,w-1),(((2*yy+1)*h)//1440).clamp(0,h-1)
    xx = x[:,:,None,None]+torch.arange(-12,13,device=device)[None,None,None,:]
    yy = y[:,:,None,None]+torch.arange(-18,-5,device=device)[None,None,:,None]
    xx,yy = scaled(xx,yy)
    centre = rgb[row[:,None,None,None],yy,xx]
    white = (centre>=centre.new_tensor([132,157,132])).all(-1)
    i,j = torch.nonzero(good&(white.sum((2,3))>=14),as_tuple=True)
    if not len(i):
        return
    xx = x[i,j,None,None]+torch.arange(-85,86,device=device)[None,None,:]
    yy = y[i,j,None,None]+torch.arange(-26,1,device=device)[None,:,None]
    xx,yy = scaled(xx,yy)
    patches = rgb[i[:,None,None],yy,xx].flip(-1).cpu().numpy()
    meta = torch.stack((i,u[i,j],v[i,j],colour[i,j]),1).cpu().tolist()
    emitted = set()
    for (r,px,py,c),patch in zip(meta,patches,strict=True):
        t = int(ticks[int(r)])
        key = (t,px,py)
        if key in emitted:
            continue
        emitted.add(key)
        info = aligned_caption(patch)
        if info is not None:
            kind,crop = info
            yield (t,px,py-10,kind,int(c)),crop
