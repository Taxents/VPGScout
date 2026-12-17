"""Observe player feet on original video exposures between full-field reads.

The ball reader only schedules crops. PlayerNet supplies coordinates, height
and confidence. No extrapolation from the nearest ordinary 6 Hz body, no
patching the ordinary player bank, and no repeated pixels for absent PTS.
"""
from __future__ import annotations

import numpy as np
import torch
from torch.nn import functional as F


def requests(indices, peaks, bodies):
    """Pick at most one 384-square region per additional 15 Hz exposure."""
    phase = (5*indices[:,None]+np.arange(5)).ravel()
    mask = (phase%2==0)&(phase%5!=2)
    foot = phase[mask]//5
    peak = peaks[mask]
    distance = np.abs(bodies[foot,:,:2]-peak[:,None,:2])
    height = bodies[foot,:,2]
    near = ((bodies[foot,:,3]>=.32) & (distance[:,:,0]<=height*1.35+12)
            & (distance[:,:,1]<=height*1.5+12)).any(axis=1)
    # A confident ball may be approaching a player who had not yet entered
    # the wide shot. Do not require a control to be present in the solver.
    use = (peak[:,2]>=.52)&(near|(peak[:,2]>=.82))
    return phase[mask][use], peak[use,:2]


def crops(rgb, frames, centres, *, kernel=None):
    """Gather a stride-aligned square in the original player coordinate grid."""
    h,w=rgb.shape[1:3]
    if (h,w) not in ((540,960),(720,1280)):
        raise ValueError("Contact reader requires the calibrated 540p or 720p grid")
    # 12 pixels at 540p = 16 pixels at 720p. Preserve both that sampling
    # phase and the four-pixel heatmap stride at every crop boundary.
    origin = ((centres-192)/12).round().long().clamp_min(0)*12
    origin[:,0].clamp_max_(576)
    origin[:,1].clamp_max_(156)
    if kernel is not None:
        from .player_grid import sample
        return sample(rgb,kernel,frames,origin),origin
    source = origin if h==540 else origin*4//3
    r = torch.arange(384 if h==540 else 512,device=rgb.device)
    x,y=source.unbind(1)
    patch = rgb[frames[:,None,None],y[:,None,None]+r[None,:,None],
                x[:,None,None]+r[None,None,:]]
    if h==720:
        patch = F.interpolate(patch.permute(0,3,1,2).float(),size=(384,384),
                              mode="bilinear",align_corners=False).round().byte().permute(0,2,3,1)
    return patch,origin


def decode(logits, origin, centres):
    """Undo crop translation before any bounds, distance or overlap checks."""
    out=logits.float()
    heat=out[:,:1].sigmoid()
    heat[:,:,:3,:]=heat[:,:,-3:,:]=0
    heat[:,:,:,:3]=heat[:,:,:,-3:]=0
    q,k=((heat==F.max_pool2d(heat,3,1,1))*heat).flatten(1).topk(32)
    dx,dy,z=out[:,1:].flatten(2).gather(2,k[:,None].expand(-1,3,-1)).unbind(1)
    h=z*20+35
    x=4*(k%96+dx)+origin[:,:1]
    y=4*(k//96+dy)+origin[:,1:2]+h/2
    valid=(q>=.28)&(x>5)&(x<955)&(y>55)&(y<502)&(h>15)&(h<90)
    overlap=(((x[:,:,None]-x[:,None,:]).abs()<.2*h[:,:,None])
            &((y[:,:,None]-y[:,None,:]).abs()<.3*h[:,:,None]))
    valid &= ~(overlap&valid[:,None]).tril(-1).any(-1)
    radius=((x-centres[:,:1])**2+(y-centres[:,1:2])**2).sqrt()
    valid &= radius<=h*1.7+12
    merit=(q/(1.+radius/h.clamp_min(1))).masked_fill(~valid,0)
    value,index=merit.topk(8)
    rows=torch.stack([a.gather(1,index) for a in (x,y,h,q)],-1)
    return rows.masked_fill((value==0)[:,:,None],0)


def observe(detector, rgb, frames, centres, *, kernel=None):
    patch,origin=crops(rgb,frames,centres,kernel=kernel)
    normal=(patch.flip(-1).permute(0,3,1,2).to(detector.dtype)-112)/64
    return decode(detector(normal),origin,centres)


class Contacts:
    def __init__(self,n,*,deferred=False,kernel=None):
        self.feet=np.zeros((5*n,8,4),np.float32)
        self.alternate=np.zeros_like(self.feet)
        self.count=[0,0]
        self.through=0
        self.pending=[] if deferred else None
        self.kernel=kernel

    def flush(self):
        """Only compact peaks survive the batch, never the frame or ROI."""
        if not self.pending:
            return
        rows=torch.cat([v for _,_,v in self.pending]).cpu().numpy()
        start=0
        for bank,phase,_ in self.pending:
            bank[phase]=rows[start:start+len(phase)]
            start+=len(phase)
        self.pending.clear()

    def add(self,rgb,tick,indices,out,detector,alternate=None):
        # The opening appearance vote is retrospective. Keep both sets of
        # real observations until it decides, just like the adjacent ball.
        slots=(5*indices[:,None]+np.arange(5)).ravel()
        banks=[(self.feet,out.ball[slots,0])]
        if alternate is not None:
            if not np.array_equal(slots,alternate[0]):
                raise ValueError("Contact and appearance clocks disagree")
            banks.append((self.alternate,alternate[1][:,0]))
            self.through=int(slots[-1])+1
        for dark,(bank,peaks) in enumerate(banks):
            phase,xy=requests(indices,peaks,out.bodies)
            if len(phase)==0:
                continue
            offsets=phase-5*tick+8
            if offsets.min()<0 or offsets.max()>=len(rgb):
                raise ValueError("Contact exposure outside its decode batch")
            delay=self.pending is not None
            frames=torch.from_numpy(offsets).to(rgb.device,non_blocking=delay)
            centres=torch.from_numpy(xy).to(rgb.device,non_blocking=delay)
            result=observe(detector,rgb,frames,centres,kernel=self.kernel)
            if delay:
                self.pending.append((bank,phase,result))
                if len(self.pending)>=24:
                    self.flush()
            else:
                bank[phase]=result.cpu().numpy()
            self.count[dark]+=len(phase)

    def finish(self,out,dark):
        self.flush()
        if dark and self.through:
            self.feet[:self.through]=self.alternate[:self.through]
        self.feet[~out.live.repeat(5)|(out.pts==np.iinfo(np.int64).min)]=0
        out.contact_feet=self.feet
        out._check_feet()
        out.meta["contact_feet"]=dict(measured=int((self.feet[...,3]>0).any(1).sum()),
                                     requests=sum(self.count),additional_opening=self.count[1])
