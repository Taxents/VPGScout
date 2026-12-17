"""Local shape evidence for low-opacity, flat triangle and ring radars.

The class channel is calibrated against the real markers, never player roles
or an expected formation. An isolated match, even a perfect one, is not a
measurement. All additions need independent, stronger neighbours in the
original HUD stream. They cannot train kits or register a camera.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=1)
def templates():
    y,x = np.mgrid[-5:6,-5:6]
    d = np.hypot(x,y)
    triangle = np.clip(.59*(y+3.9)-abs(x),0,1)*np.clip(2.1-y,0,1)
    ring = np.clip(4.05-d,0,1)*np.clip(d-1.6,0,1)-.48*np.clip(2.45-d,0,1)
    masks = np.array([triangle,ring],np.float32)
    masks -= masks.mean((1,2),keepdims=True)
    masks /= np.linalg.norm(masks,axis=(1,2),keepdims=True)
    # Remove the local green background before testing blue cores.
    core = ((abs(x)<=1)&(abs(y)<=1)).astype(np.float32)
    rim = (d>=4.5).astype(np.float32)
    return masks,core/core.sum()-rim/rim.sum()


@lru_cache(maxsize=6)
def _filters(device,stream):
    import torch
    masks,colour = templates()
    weights = np.zeros((5,3,11,11),np.float32)
    weights[:2,0] = masks
    weights[2,0] = 1
    weights[3,1] = 1
    weights[4,2] = colour
    return torch.as_tensor(weights,device=device)


def propose(bgr):
    """Return up to 24 non-maximum-suppressed peaks per physical glyph.

    The source is the same centre presentation sample as the other readers.
    Store just x, y, local correlation, contrast and blue residual, in bytes.
    """
    import torch
    import torch.nn.functional as F
    if bgr.ndim!=4 or tuple(bgr.shape[1:])!=(128,224,3):
        raise ValueError("Expected centred flat 224 by 128 radar tiles")
    stream=torch.cuda.current_stream(bgr.device).cuda_stream if bgr.is_cuda else None
    b,g,r=bgr.float().unbind(-1)
    y=(.25*b+.50*g+.25*r)-96.
    blue=b-.5*(g+r)
    out=F.conv2d(torch.stack((y,y*y,blue),1),_filters(bgr.device,stream))
    corr=out[:,:2]*(out[:,3:4]-out[:,2:3].square()/121).clamp_min(1).rsqrt()
    valid=(corr==F.max_pool2d(corr,5,1,2))&(corr>.43)&(out[:,:2]>=16)
    strength=corr.masked_fill(~valid,0)
    value,idx=strength.flatten(2).topk(24)
    shape=out[:,:2].flatten(2).gather(2,idx)
    chroma=out[:,4:5].flatten(2).expand(-1,2,-1).gather(2,idx)
    # Correlation is at the centre of an 11-pixel patch. The detector
    # labels are rounded at the right edge of a font pixel on the x axis.
    x=idx%out.shape[3]+6
    y=idx//out.shape[3]+5
    row=torch.stack((x,y,value*255,shape,128+chroma),-1)
    return row.round().clamp_(0,255).byte().masked_fill_(value[:,:,:,None]==0,0).flatten(1,2)


def _close(a,b,r):
    dx=a[:,:,None,0].astype(np.float32)-b[:,None,:,0]
    dy=a[:,:,None,1].astype(np.float32)-b[:,None,:,1]
    return dx*dx+dy*dy<=r*r


def _evidence(radar,proposals,side,live):
    x,y,rho,amp,sat=proposals.astype(np.int16).transpose(2,0,1)
    inside=(x>=13)&(x<=210)&(y>=11)&(y<=116)&live[:,None]
    box=(abs(abs(x-112)-84.5)<3)&(abs(abs(y-64)-20.5)<3)
    if side==0:
        shape=(rho>=139)&(amp>=25)&((sat<=136)|(rho>=201))
    else:
        shape=(rho>=142)&(amp>=26)&(sat>=133)
    shape &= inside&~box
    anchor=np.zeros_like(shape)
    conflict=np.zeros_like(shape)
    overlap=np.zeros_like(shape)
    # Bound temporary pair matrices independently of recording duration.
    for i in range(0,len(radar),128):
        s=slice(i,i+128)
        p,r=proposals[s],radar[s]
        same=r[:,:,2+side]
        other=r[:,:,3-side]
        near=_close(p,r,3.55)
        conflict[s]=(near&((other>=96)|(r[:,:,4]>=85))[:,None]).any(2)
        overlap[s]=(near&(same[:,None]>=128)).any(2)
        anchor[s]=(_close(p,r,2.1)&(same[:,None]>=166)).any(2)
    safe=shape&~conflict
    return safe,anchor&safe,overlap


def _flank(p,safe,anchor,breaks):
    """Reach a measured endpoint along consecutive physical glyphs.

    Rerun backwards with reversed break edges for the second endpoint.
    Disallow forks in either direction at every step. This intentionally
    leaves unresolved crossings to the normal player solver.
    """
    linked=np.zeros_like(safe)
    if len(p)<2:
        return linked
    predecessor=np.full((len(p),p.shape[1]),-1,np.int32)
    for i in range(1,len(p),128):
        s=slice(i,i+128)
        before=slice(i-1,min(len(p)-1,i+127))
        pair=(_close(p[s],p[before],3.7)&safe[s,:,None]&safe[before,None,:]
              &~breaks[s,None,None])
        single=pair&(pair.sum(1,keepdims=True)==1)&(pair.sum(2,keepdims=True)==1)
        k=single.argmax(2).astype(np.int32)
        rows=np.arange(i-1,i-1+len(k),dtype=np.int32)[:,None]
        predecessor[s]=np.where(single.any(2),k+rows*p.shape[1],-1)
    # Each step must have a distinct image. An inferred row is never
    # recycled as a new independent endpoint.
    valid=predecessor>=0
    previous=anchor
    for _ in range(7):
        linked |= valid&previous.ravel()[predecessor]
        previous=linked
    return linked


def recover(radar,proposals,live,cut):
    """Return a separate augmented grid and an auditable per-class count."""
    n=len(radar)
    if (radar.shape!=(n,48,5) or proposals.shape!=radar.shape or
            live.shape!=(n,) or cut.shape!=(n,)):
        raise ValueError("Glyphs and HUD need the same presentation grid")
    result=radar.copy()
    report=[]
    breaks=cut.copy()
    breaks[1:] |= ~live[:-1]|~live[1:]
    reverse=np.r_[True,breaks[:0:-1]]
    for side in range(2):
        p=proposals[:,24*side:24*(side+1)]
        safe,anchor,overlap=_evidence(radar,p,side,live)
        left=_flank(p,safe,anchor,breaks)
        right=_flank(p[::-1],safe[::-1],anchor[::-1],reverse)[::-1]
        keep=safe&left&right&~overlap
        eligible=0
        placed=0
        for i,k in zip(*np.nonzero(keep),strict=True):
            eligible+=1
            row=result[i]
            if np.count_nonzero(row[:,2+side]>=128)>=11:
                continue
            x,y,rho,_,_=map(int,p[i,k])
            d=((row[:,:2].astype(int)-[x,y])**2).sum(1)
            if ((d<=3.55**2)&(row[:,2:].max(1)>=85)).any():
                # Upgrade a compatible, weak location in place only when
                # there is no competing class or ball reading there.
                near=np.flatnonzero((d<=3.55**2)&(row[:,2:].max(1)>=85))
                if len(near)!=1:
                    continue
                j=near[0]
                if d[j]>2.1**2 or not (85<=row[j,2+side]<128) or row[j,3-side]>=85 or row[j,4]>=85:
                    continue
            else:
                vacant=np.flatnonzero(row[:,2:].max(1)==0)
                if not len(vacant):
                    continue
                j=vacant[0]
                row[j,:2]=x,y
            row[j,2+side]=min(160,129+max(0,rho-139)//2)
            placed+=1
        report.append(dict(anchors=int(anchor.sum()),eligible=eligible,placed=placed))
    return result,report
