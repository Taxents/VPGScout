"""Device-side features and peak extraction, using the trained detector grids."""
from __future__ import annotations

from functools import lru_cache

import torch
from torch.nn import functional as F


def rgb_at(batch, h, w):
    if batch.shape[1:3] == (h, w):
        return batch
    x = batch.permute(0,3,1,2).float()
    # OpenCV area and bilinear have different rounding at non-integer ratios.
    return F.interpolate(x,size=(h,w),mode="bilinear",align_corners=False).round().byte().permute(0,2,3,1)


def ball_input(rgb, dtype, motion=True):
    """[B,3,H,W,3] RGB at t-3,t,t+3, in 30 Hz presentation time."""
    centre = rgb[:,1].flip(-1).to(dtype)
    colour = (centre-112)/64
    if not motion:
        return colour.permute(0,3,1,2)
    # Match the trained OpenCV byte grey difference, avoiding unsigned wrap.
    # Matrix multiplication with FP16 rounds at half-integer greys, so round once in FP32.
    r,g,b = rgb.unbind(-1)
    gray = (r.float()*.299 + g.float()*.587 + b.float()*.114).round().to(dtype)
    diff = torch.stack(((gray[:,0]-gray[:,1]).abs(), (gray[:,2]-gray[:,1]).abs()),-1)
    return torch.cat((colour,(diff-16)/64),-1).permute(0,3,1,2)


def ball_peaks(logits, h, w, *, roi=None, source=None):
    """Image locations use the historical 960x540 system, including for crops."""
    heat = logits.sigmoid()
    hh, ww = heat.shape[-2:]
    if roi is None:
        heat[:,:,:int(.06*hh)] = 0
        heat[:,:,int(.95*hh):] = 0
        heat[:,:,:int(.15*hh),:int(.18*ww)] = 0
        heat[:,:,int(.86*hh):,:int(.27*ww)] = 0
        heat[:,:,int(.86*hh):,int(.73*ww):] = 0
    else:
        heat[:,:,:6] = heat[:,:,-6:] = 0
    heat[:,:,:,:6] = heat[:,:,:,-6:] = 0
    values, idx = (heat*(F.max_pool2d(heat,5,1,2)==heat)).flatten(1).topk(8)
    y, x = idx // ww * 2, idx % ww * 2
    if roi is not None:
        y, x = y+roi[:,1:2], x+roi[:,:1]
        h,w = source
    result = torch.stack((x.float()*(960/w), y.float()*(540/h), values.float()),-1)
    return result.masked_fill((values < .25)[:,:,None],0)


def crop_origins(rgb, centres, side=160):
    h,w = rgb.shape[1:3]
    x = (centres[:,0]*(w/960)-side/2).round().long().clamp(0,w-side)
    y = (centres[:,1]*(h/540)-side/2).round().long().clamp(0,h-side)
    # Even origins preserve the stride-two heatmap phase.
    x -= x % 2
    y -= y % 2
    return torch.stack((x,y),1)


def crop_windows(rgb, centres, indices, side=160):
    """Gather the same bounded image region on both sides of each temporal centre."""
    origin = crop_origins(rgb,centres,side)
    x,y = origin.unbind(1)
    u = torch.arange(side,device=rgb.device)
    xs = x[:,None,None,None] + u[None,None,None,:]
    ys = y[:,None,None,None] + u[None,None,:,None]
    return rgb[indices[:,:,None,None],ys,xs], origin


def bodies(detector, rgb, *, return_frame=False):
    frame = rgb_at(rgb,540,960)
    x = (frame.flip(-1).permute(0,3,1,2).to(detector.dtype)-112)/64
    out = detector(x).float()
    heat = out[:,0:1].sigmoid()
    heat[:,:,:3,:] = heat[:,:,-3:,:] = 0
    heat[:,:,:,:3] = heat[:,:,:,-3:] = 0
    score, index = ((heat==F.max_pool2d(heat,3,1,1))*heat).flatten(1).topk(48)
    dx,dy,z = out[:,1:].flatten(2).gather(2,index[:,None].expand(-1,3,-1)).unbind(1)
    h = z*20+35
    u = 4*(index % 240 + dx)
    y = 4*(index // 240 + dy) + h/2
    valid = (score>=.28)&(u>5)&(u<955)&(y>55)&(y<502)&(h>15)&(h<90)
    overlap = ((u[:,:,None]-u[:,None,:]).abs() < .2*h[:,:,None]) & (
               (y[:,:,None]-y[:,None,:]).abs() < .3*h[:,:,None])
    valid &= ~(overlap & valid[:,None,:]).tril(-1).any(-1)
    q, keep = (score*valid).topk(32)
    u,y,h = (a.gather(1,keep) for a in (u,y,h))
    f = torch.linspace(-.125,.125,7,device=x.device)
    row = torch.arange(len(x),device=x.device)[:,None,None,None]
    xs = (u[:,:,None,None]+f[None,None,None,:]*h[:,:,None,None]).round().long().clamp(0,959)
    ys = (y[:,:,None,None]+(f[None,None,:,None]-.635)*h[:,:,None,None]).round().long().clamp(0,539)
    samples = frame[row,ys,xs].flatten(2,3)
    bgr = samples.float().median(2).values.flip(-1)
    players = torch.cat((torch.stack((u,y,h,q),2),bgr),2).masked_fill((q==0)[:,:,None],0)
    return (players,frame) if return_frame else players


def slope_edges(images):
    """Contrast across the two oblique outer edges of a perspective HUD."""
    h,w = images.shape[1:3]
    y = torch.arange(31,128,device=images.device)
    x = (56.5-(y-26)*.28).round().long()
    v = ((2*y+1101)*h)//1440
    def green(u):
        return images[:,v,((2*u+981)*w)//2560,1].to(torch.int16)
    left = (green(x-5)-green(x+5)).median(1).values
    right = (green(304-x)-green(294-x)).median(1).values
    return torch.minimum(left,right)


def perspective_edges(images):
    """Distinguish a faint trapezoid from vertical field stripes and a flat HUD.

    An outer edge must be darker on its pitch side at each end. Compare
    each of four independent vertical bands against the parallel flanks and
    the flat layout. A match needs at least three bands on *both* sides.
    """
    h,w=images.shape[1:3]
    device=images.device
    y=torch.arange(31,127,device=device)
    slope=(56.5-(y-26)*.28).round().long()
    flat=torch.full_like(slope,52)
    positions=torch.stack((slope,flat,slope-10,slope+10))
    both=torch.stack((positions,299-positions),1)
    direction=torch.arange(1,-2,-2,device=device)[None,:,None]
    v=((2*y+1101)*h)//1440
    def green(u):
        return images[:,v,((2*u+981)*w)//2560,1].to(torch.int16)
    contrast=green(both-3*direction)-green(both+3*direction)
    parts=contrast.reshape(len(images),4,2,4,24).median(-1).values
    slope,flat,before,after=parts.unbind(1)
    def support(x):
        return x.sort(-1).values[:,:,1].amin(1)
    delta=support(slope)
    isolated=support(2*slope-before-after)
    strong=(delta>=4)&(isolated>=6)&(delta>support(flat)+2)
    return torch.stack((slope_edges(images),strong.to(torch.int16)),1)


@lru_cache(maxsize=6)
def _tilted_grid(h,w,device,stream):
    """Keep the original sampling phase without converting the full picture."""
    from siege_ai_v2.perspective_radar import INVERSE
    import numpy as np
    # Inverse grid is derived from the genuine tilted pitch quadrilateral.
    mat = torch.as_tensor(np.linalg.inv(INVERSE),device=device,dtype=torch.float32)
    y,x = torch.meshgrid(torch.arange(128,device=device),
                         torch.arange(224,device=device),indexing="ij")
    uv = torch.stack((x,y,torch.ones_like(x)),2).float() @ mat.T
    xy = uv[:,:,:2]/uv[:,:,2:] + uv.new_tensor([512.5,550.5])
    grid = xy / xy.new_tensor([640,360])-1
    if (h,w) not in ((540,960),(720,1280)):
        return 0,0,w,grid
    # Undo the original align_corners=False conversion in FP32 before
    # mapping to a power-of-two crop. This preserves even half-byte ties.
    left,top = w//2-256,h-256
    size = grid.new_tensor([w,h])
    # CUDA grid_sampler contracts the multiply and subtract into one FMA.
    # A separate multiply changes the phase at the 512-pixel boundary.
    pixels = (torch.addcmul(grid.new_tensor(-1.),grid+1,size) if grid.is_cuda
              else (grid+1)*size-1)*.5
    local = (pixels-pixels.new_tensor([left,top])+.5)/pixels.new_tensor([256,128])-1
    return top,left,512,local


def hud(images, tilted=False):
    """Resample the source onto the exact trained, flat 224x128 HUD grid."""
    h,w = images.shape[1:3]
    if not tilted:
        crop = images[:,round(h*566/720):round(h*694/720),round(w*528/1280):round(w*752/1280)]
        return rgb_at(crop,128,224).flip(-1)
    stream = torch.cuda.current_stream(images.device).cuda_stream if images.is_cuda else None
    top,left,width,grid = _tilted_grid(h,w,images.device,stream)
    roi = images[:,top:,left:left+width]
    warped = F.grid_sample(roi.permute(0,3,1,2).float(), grid.expand(len(images),-1,-1,-1), padding_mode="border",
                           align_corners=False)
    return warped.round().byte().permute(0,2,3,1).flip(-1)


def _radar_output(row,valid,edge):
    packed = row.round().byte()
    normal = packed.masked_fill(~valid[:,:,None],0)
    if not edge:
        return normal
    # Keep margins in separate slots. These peaks cannot displace a player,
    # score a HUD layout, or count as an in-play observation of the ball.
    x,y,_,_,p = packed.unbind(-1)
    rim = ((x<13)|(x>210)|(y<11)|(y>116))&(p>=51)&(x>=9)&(x<=214)&(y>=4)&(y<=123)
    value,idx = p.masked_fill(~rim,0).topk(3)
    extra = packed.gather(1,idx[:,:,None].expand(-1,-1,5)).masked_fill(value[:,:,None]==0,0)
    return torch.cat((normal,extra),1)


def classic(detector, frames, *, edge=False):
    """Raw colour evidence from one centred HUD image, with colour uncertainty."""
    x=frames.permute(0,3,1,2).to(detector.dtype)
    prob=detector((x-90)/64).float().softmax(1)
    circles=prob[:,4:].sum(1,keepdim=True)
    strength=torch.maximum(circles,prob[:,1:4].amax(1,keepdim=True))
    score,idx=((strength==F.max_pool2d(strength,5,1,2))*strength).flatten(1).topk(48)
    x,y=idx%224,idx//224
    valid=(x>=13)&(x<=210)&(y>=11)&(y<=116)&(score>=.20)
    q=torch.cat((circles,prob[:,1:3]),1).flatten(2).gather(2,idx[:,None].expand(-1,3,-1))
    row=torch.cat((x[:,:,None],y[:,:,None],q.transpose(1,2)*255),2)
    return _radar_output(row,valid,edge)


def radar(detector, windows, *, edge=False):
    """Five chronological HUD frames centred on each requested 6 Hz tick."""
    x = windows.permute(0,1,4,2,3).flatten(1,2).to(detector.dtype)
    prob = detector((x-90)/64).float().softmax(1)
    strength = prob[:,1:].amax(1,keepdim=True)
    score, idx = ((strength==F.max_pool2d(strength,5,1,2))*strength).flatten(1).topk(48)
    x,y = idx % 224, idx // 224
    valid = (x>=13)&(x<=210)&(y>=11)&(y<=116)&(score>=.20)
    q = prob.flatten(2).gather(2,idx[:,None].expand(-1,5,-1))
    row = torch.stack((x,y,q[:,4]*255,q[:,1]*255,q[:,2]*255),2)
    return _radar_output(row,valid,edge)


def grass(rgb):
    small = rgb[:,::12,::12]
    r,g,b = small.float().unbind(-1)
    turf = (g>r*1.025)&(g>b*1.12)&(g>33)
    return turf.float().mean((1,2)), small.float()


def marking_mask(frames):
    x = rgb_at(frames,540,960).float()
    gray = .299*x[:,:,:,0]+.587*x[:,:,:,1]+.114*x[:,:,:,2]
    plane = gray[:,None]
    opened = F.max_pool2d(-F.max_pool2d(-plane,9,1,4),9,1,4)
    mask = ((gray-opened[:,0])>=24)&(gray>108)&(x[:,:,:,0]>78)
    mask[:,:43] = False
    mask[:,421:,384:576] = False
    mask[:,470:] = False
    mask[:,:97,:192] = False
    return mask.byte()*255
