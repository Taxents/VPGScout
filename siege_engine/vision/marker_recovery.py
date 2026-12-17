"""Recover faint player markers from measured, aligned minimap images.

The small frozen classifier reads a single 11 by 11 patch. Local colour and
brightness normalization make weak and fully visible markers comparable.
Its four foreground channels are proposals, never team or identity labels
on their own. Calibrate them against contemporaneous original HUD votes,
require unbranched observations on both sides and keep every original
sensor row intact. Camera, kit, ball and name calibration never see them.
"""
from __future__ import annotations

import base64
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import zlib

import numpy as np


_DIGEST = "7a48205209e5bea5ed07c8ebc97cbe6a17fd0d9b7ace47acf026add397eacb31"
_SHAPES = ((24,3,11,11),(24,),(24,24),(24,),(5,24),(5,))


@lru_cache(maxsize=1)
def _weights():
    """Only numeric data. Reject a partial, malformed or replaced model."""
    path = Path(__file__).with_name("models") / "marker-v1.json"
    manifest = json.loads(path.read_bytes())
    if (manifest["schema"]!=1 or manifest["encoding"]!="base64/zlib/f32le"
            or manifest["shape"]!=[list(s) for s in _SHAPES]
            or manifest["sha256"]!=_DIGEST):
        raise ValueError("Unexpected HUD marker model")
    sizes = [int(np.prod(shape)) for shape in _SHAPES]
    size = 4*sum(sizes)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(base64.b64decode(manifest["weights"],validate=True),size+1)
    if (len(raw)!=size or not decoder.eof or decoder.unused_data or
            hashlib.sha256(raw).hexdigest()!=_DIGEST):
        raise ValueError("Invalid HUD marker weights")
    rows = np.split(np.frombuffer(raw,"<f4"), np.cumsum(sizes)[:-1])
    return tuple(row.reshape(shape).copy() for row,shape in zip(rows,_SHAPES,strict=True))


@lru_cache(maxsize=6)
def _filters(device,stream):
    """Populate constants during graph warmup on the owning stream."""
    import torch
    dtype = torch.float16 if device.type=="cuda" else torch.float32
    a,b,c,d,e,f = [torch.as_tensor(w,dtype=dtype,device=device) for w in _weights()]
    return a.contiguous(memory_format=torch.channels_last),b,c[:,:,None,None],d,e[:,:,None,None],f


def propose(bgr):
    """Measure 48 isolated image peaks on a BGR [batch,128,224,3] grid.

    Columns are x, y, silhouette index, class score and opposing-side
    score in bytes. Use the same centre presentation tick as the primary
    readers. No host transfers or data-dependent shapes inside a graph.
    """
    import torch
    import torch.nn.functional as F
    if bgr.dtype!=torch.uint8 or bgr.ndim!=4 or tuple(bgr.shape[1:])!=(128,224,3):
        raise ValueError("Expected 224 by 128 centred BGR radar tiles")
    stream = torch.cuda.current_stream(bgr.device).cuda_stream if bgr.is_cuda else None
    a,b,c,d,e,f = _filters(bgr.device,stream)
    # Zero-mean convolution weights remove each channel's background.
    # Measure variance in FP32 before using the bounded inverse scale.
    x = bgr[:,6:122,8:216].permute(0,3,1,2).float()-96.
    local = F.avg_pool2d(torch.cat((x,x.square()),1),11,stride=1)
    variance = (local[:,3:]-local[:,:3].square()).mean(1,keepdim=True)
    response = F.conv2d(x.to(a.dtype),a)
    inv = (variance+16.).clamp_min(16.).rsqrt().to(a.dtype)
    y = F.silu(response*inv+b[None,:,None,None])
    y = F.silu(F.conv2d(y,c,d))
    prob = F.conv2d(y,e,f).float().softmax(1)
    score,cls = prob[:,1:].max(1)
    maxima = F.max_pool2d(score[:,None],5,1,2).squeeze(1)
    value,index = score.masked_fill((score!=maxima)|(score<.26),0.).flatten(1).topk(48)
    shape = cls.flatten(1).gather(1,index)
    all_scores = prob.flatten(2).gather(2,index[:,None].expand(-1,5,-1))
    other = torch.where(shape>=2,all_scores[:,1]+all_scores[:,2],all_scores[:,3]+all_scores[:,4])
    x = index%score.shape[-1]+13
    y = index//score.shape[-1]+11
    row = torch.stack((x,y,1+shape,value*255,other*255),-1)
    return row.round().clamp_(0,255).byte().masked_fill_(value[:,:,None]==0,0)


def _distance(a,b):
    dx=a[:,:,None,0].astype(np.int16)-b[:,None,:,0]
    dy=a[:,:,None,1].astype(np.int16)-b[:,None,:,1]
    return np.square(dx,dtype=np.int32)+np.square(dy,dtype=np.int32)


def _votes(radar,p):
    """The tight disk supplies anchors. The larger one vetoes conflicts."""
    near=np.zeros((*p.shape[:2],3),np.uint8)
    outer=np.zeros_like(near)
    for i in range(0,len(p),128):
        s=slice(i,i+128)
        d=_distance(p[s],radar[s])
        for k in range(3):
            values=radar[s,None,:,2+k]
            near[s,:,k]=np.where(d<=4,values,0).max(2)
            outer[s,:,k]=np.where(d<=13,values,0).max(2)
    return near,outer


def _window(begin,end,x):
    sums=np.r_[0,np.cumsum(x,dtype=np.int32)]
    return sums[end]-sums[begin]


def _bounds(breaks,span):
    i=np.arange(len(breaks))
    start=np.maximum(i-span,np.maximum.accumulate(np.where(breaks,i,0)))
    stop=np.minimum(i+1+span,np.minimum.accumulate(np.where(np.r_[breaks[1:],True],i+1,len(i))[::-1])[::-1])
    return start,stop


def _supported(anchor,contrary,solid,breaks,p):
    """Require votes over separate times and distinct parts of this pitch."""
    lo,hi=_bounds(breaks,72)
    verified=_window(lo,hi,anchor.sum(1))
    other=_window(lo,hi,contrary.sum(1))
    occupied=(p[:,:,0]//36+6*(p[:,:,1]//28)).astype(np.int32)
    sites=np.zeros((len(p),30),bool)
    t,k=np.nonzero(anchor)
    sites[t,occupied[t,k]]=True
    spread=(np.cumsum(np.vstack([np.zeros((1,30),np.int32),sites]),axis=0,dtype=np.int32))
    active=_window(lo,hi,solid.sum(1))
    agreement=(verified>=3*other)|((verified>=64)&(verified>=1.6*other+10)&(verified>=.24*active))
    return ((verified>=14)&agreement&(verified>=.12*active)&(_window(lo,hi,anchor.any(1))>=6)&
            (((spread[hi]-spread[lo])>0).sum(1)>=3))


def _sync(anchor,active,breaks):
    """Require simultaneous votes within and around the actual exposure."""
    lo,hi=_bounds(breaks,3)
    level=anchor.sum(1)
    count=_window(lo,hi,level)
    valid=_window(lo,hi,active.sum(1))
    return (level>=2)&(count>=3*(hi-lo))&(count>=.17*valid)


def _paths(p,ok,anchor,solid,breaks):
    """Link one-to-one only. Even a single fork terminates the evidence."""
    prev=np.full(ok.shape,-1,np.int32)
    nex=np.full(ok.shape,-1,np.int32)
    for i in range(1,len(p),96):
        s=slice(i,i+96)
        before=slice(i-1,min(len(p)-1,i+95))
        hits=(_distance(p[s],p[before])<=13)&ok[s,:,None]&ok[before,None,:]&~breaks[s,None,None]
        hits&=p[s,:,None,2]==p[before,None,:,2]
        single=hits&(hits.sum(1,keepdims=True)==1)&(hits.sum(2,keepdims=True)==1)
        t,k,j=np.nonzero(single)
        t+=i
        prev[t,k]=(t-1)*ok.shape[1]+j
        nex[t-1,j]=t*ok.shape[1]+k

    def flank(links):
        direct=np.zeros_like(ok)
        strong=np.zeros_like(ok)
        moved=np.zeros_like(ok)
        reach=links
        xy=p[:,:,:2].astype(np.int16).reshape(-1,2)
        for step in range(5):
            good=reach>=0
            direct|=good&anchor.ravel()[reach]
            if step==1:
                moved=good&(np.abs(xy[reach]-p[:,:,:2]).sum(2)>=2)
                stable=good&solid.ravel()[reach]&solid.ravel()[links]
            if step<2:
                strong|=good&solid.ravel()[reach]
            reach=np.where(good,links.ravel()[reach],-1)
        return direct,stable,strong,moved
    return flank(prev),flank(nex),prev,nex


def _screen(radar,p,live,breaks,core):
    x,y,k,q,op=p.astype(np.int16).transpose(2,0,1)
    # Multicolour discs and triangles are side zero in the primary
    # detector vocabulary. Never transfer that convention without local
    # verification of each particular silhouette against primary readings.
    side=(k>=3).astype(int)
    valid=(x>=13)&(x<=210)&(y>=11)&(y<=116)&live[:,None]&(k>=1)&(k<=4)
    weak=valid&(q>=125)&(op<72)
    solid=weak&(q>=195)&(op<48)
    high=solid&(q>=230)&(op<18)
    near,outer=_votes(radar,p)
    same=np.where(side==0,near[:,:,0],near[:,:,1])
    other=np.where(side==0,near[:,:,1],near[:,:,0])
    same_outer=np.where(side==0,outer[:,:,0],outer[:,:,1])
    opp_outer=np.where(side==0,outer[:,:,1],outer[:,:,0])
    clean=outer[:,:,2]<85
    conflict=(opp_outer>=96)|~clean
    support=(same>=164)&~conflict
    contrary=(other>=164)&(same_outer<96)&clean
    classes=[_supported(support&solid&(k==i),contrary&solid&(k==i),solid&(k==i),breaks,p) for i in range(1,5)]
    calibrated=np.zeros_like(valid)
    for i,approved in enumerate(classes,start=1):
        calibrated|=(k==i)&approved[:,None]
    sync=_sync(support&solid,solid,breaks)
    ok=weak&~conflict&calibrated
    anchor=ok&support
    l,r,prev,nex=_paths(p,ok,anchor,solid,breaks)
    left,ls,lh,lm=l
    right,rs,rh,rm=r
    # A pitch junction must not masquerade as a stationary player. Check
    # both the silhouette of the map and measured motion through the region.
    u=np.minimum(x,224-x)
    v=abs(y-64)
    box=((abs(u-27)<=4)&(abs(v-21)<=5))|((abs(u-45)<=4)&(abs(v-7)<=5))
    spots=((abs(u-34)<=3)&(v<=3))|((abs(u-112)<=4)&(v<=4))
    centre=abs(np.hypot((x-112)*.54,(y-64)*.64)-9.15)<3.15
    markings=box|spots|centre|((u<43)&(abs(v-20)<=3))
    xy=p[:,:,:2].astype(np.int16).reshape(-1,2)
    a=xy[prev]
    b=xy[nex]
    jitter=np.square(a+b-p[:,:,:2].astype(np.int16)*2,dtype=np.int32).sum(2)
    both=left&right&(solid|(lh&rh))&(jitter<=13)
    # Team-specific colourful marks require original endpoints on both
    # sides. Uniform silhouettes may also be confirmed with one endpoint
    # and strong neighbours, or measured motion and no stationary overlap.
    fresh=((solid&lh&rh&(left|right))|(solid&ls&rs&(lm|rm))|(high&lh&rh&(lm|rm)))
    flow=(lm&rm)|(same>=85)
    measured=fresh&(side==1)&(jitter<=10)&(~markings|flow)
    both&=~markings|flow
    eligible=ok&(both|measured)&(same_outer<128)&(opp_outer<64)&sync[:,None]
    report = np.column_stack([anchor.sum(1),eligible.sum(1),(eligible&both).sum(1),sync,*classes])
    return eligible[core],report[core].sum(0)


def recover(radar,proposals,live,cuts):
    """Keep up to 16 new, separate measured [x,y,side,q] rows per live tick."""
    n=len(live)
    if not (radar.shape==proposals.shape==(n,48,5) and live.shape==cuts.shape==(n,)
            and radar.dtype==proposals.dtype==np.uint8 and live.dtype==cuts.dtype==np.bool_):
        raise ValueError("Mismatched HUD capture grid")
    result=np.zeros((n,16,4),np.uint8)
    breaks=cuts.copy()
    breaks[1:] |= ~live[:-1]|~live[1:]
    # The longest proof looks five links out, then 72 ticks into the
    # local style bank. Bound memory and keep a complete halo for each block.
    mask=np.empty((n,48),bool)
    stats=np.zeros(8,np.int64)
    for start in range(0,n,1024):
        stop=min(start+1024,n)
        lo=max(0,start-80)
        span=slice(lo,stop+80)
        core=slice(start-lo,stop-lo)
        mask[start:stop],counts=_screen(radar[span],proposals[span],live[span],breaks[span],core)
        stats+=counts
    for t in np.flatnonzero(mask.any(1)):
        p=proposals[t,mask[t]]
        delta=p[None,:,:2].astype(np.int16)-p[:,None,:2]
        degree=(np.square(delta,dtype=np.int32).sum(2)<=13).sum(1)
        p=p[degree==1]
        placed=0
        for side in (0,1):
            room=min(16-placed,11-np.count_nonzero(radar[t,:,side+2]>=128))
            if room<=0:continue
            u=p[(p[:,2]>=3)==side]
            row=u[np.argsort(-u[:,3].astype(int),kind='stable')[:room]]
            stop=placed+len(row)
            result[t,placed:stop,:2]=row[:,:2]
            result[t,placed:stop,2]=side
            result[t,placed:stop,3]=np.clip(133+(row[:,3].astype(int)-125)//4,132,165)
            placed=stop
    return result,dict(model=_DIGEST,anchors=int(stats[0]),eligible=int(stats[1]),
                       bracketed=int(stats[2]),synchronised=int(stats[3]),
                       calibrated=stats[4:].tolist(),placed=int((result[:,:,3]>0).sum()))
