"""Read compact dark turf spots along the vertical below camera ball peaks.

A patch is only an image observation. A real ball shadow must also move
through the pitch in a physically consistent way across several exposures.
"""
from __future__ import annotations

VERSION = "turf-shadow-v1"


def _candidates(frame, peaks):
    import torch
    from torch.nn import functional as F

    # In a side camera the vertical through a point converges weakly
    # towards the image centre below the frame. Follow a narrow strip
    # around that line. Camera pose is not yet available at extraction.
    device = frame.device
    x, y, confidence = peaks.float().unbind(2)
    row = torch.arange(540, device=device)
    offset = torch.arange(-12, 13, device=device)
    vertical = row - y[..., None]
    axis = x[..., None] + (480. - x[..., None]) * vertical / (5400. - y[..., None])
    col = axis.round().long()[..., None] + offset
    batch = torch.arange(len(frame), device=device)[:, None, None, None]
    samples = frame[batch, row[:, None], col.clamp_(0, 959)]
    r, g, b = samples.to(torch.float32).unbind(-1)
    value = .24*r + .64*g + .12*b
    surrounding = F.avg_pool2d(value, (5, 9), 1, (2, 4))
    core = F.avg_pool2d(value, (1, 3), 1, (0, 1))
    contrast = 1. - core / surrounding.clamp_min(16.)
    good = ((confidence[..., None] > .18) & (vertical > 5.) & (row >= 38) & (row < 506)
            & (axis > 12.) & (axis < 948.))
    turf = (g > torch.maximum(r, b) + 7.) & (g > 28.)
    signal = (good[..., None] & turf & (offset.abs() <= 6)
              & (contrast > .09) & (contrast < .56))
    score = contrast.masked_fill(~signal, 0)
    local = F.max_pool2d(score, (5, 5), stride=1, padding=(2, 2))
    seed, index = score.masked_fill(score < local, 0).flatten(2).topk(20)
    cx = col.flatten(2).gather(2, index)
    cy = index // len(offset)
    return cx.clamp_(6, 953), cy.clamp_(4, 535), seed, axis.gather(2, cy)


def _texture(frame, x, y, seed, axis):
    import torch

    # A small attenuated patch of turf with an uninterrupted green
    # perimeter. Centre and outer pixels contribute different evidence.
    u = torch.arange(-6, 7, device=frame.device)
    v = torch.arange(-4, 5, device=frame.device)
    batch = torch.arange(len(frame), device=frame.device)[:, None, None, None, None]
    samples = frame[batch, y[..., None, None]+v[:, None], x[..., None, None]+u]
    r, g, b = samples.float().unbind(-1)
    value = .24*r + .64*g + .12*b
    turf = (g > torch.maximum(r, b)+5.) & (g > 25.) & (g < 230.)
    ring = (u.abs() >= 5) | (v[:, None].abs() >= 3)
    field = turf & ring
    count = field.sum((-1, -2))
    background = (value*field).sum((-1, -2)) / count.clamp_min(1)
    relative = value / background[..., None, None].clamp_min(16.)
    deficit = (.935 - relative).clamp_(0., .60) * turf
    inner = (u.abs() <= 3) & (v[:, None].abs() <= 2)
    mass = deficit*inner
    total = mass.sum((-1, -2)).clamp_min(.01)
    dx = (mass*u).sum((-1, -2)) / total
    dy = (mass*v[:, None]).sum((-1, -2)) / total
    a = u - dx[..., None]
    b0 = v - dy[..., None]
    scale = (-.5*((a/1.6).square()[..., None, :] + (b0/.82).square()[..., :, None])).exp()
    dot = (scale*deficit).sum((-1, -2))
    energy = scale.square().sum((-1, -2)) * deficit.square().sum((-1, -2))
    fit = dot / energy.clamp_min(.001).sqrt()
    horizontal = (mass.sum(-2)*a.square()).sum(-1) / total
    vertical = (mass.sum(-1)*b0.square()).sum(-1) / total
    centre = turf[..., 4, 5:8].sum(-1)
    proximity = (x + dx - axis).abs()
    quality = (.81*fit + .19*(seed/.20).clamp_max(1.))
    quality *= (1.-.025*proximity.square()).clamp_min(.25)
    valid = ((seed > .09) & (count >= 64) & (total > .32) & (fit > .62)
             & (horizontal > .38) & (horizontal < 3.8) & (vertical < 1.65)
             & (horizontal > .65*vertical) & (centre == 3)
             & (dx.abs() < 1.5) & (dy.abs() < 1.) & (proximity < 5.2))
    return x+dx, y+dy, seed, quality.clamp_max(1.).masked_fill(~valid, 0.)


def read(frame, peaks):
    """Return [B, 8, 6, 4] float32 records on the source device.

    Coordinates of each candidate and its parent camera peak are expressed
    on the 960 by 540 detector grid. The last two columns contain local
    contrast and fit quality. Absent observations are all zero.
    """
    import torch
    from . import ops

    if (frame.ndim != 4 or tuple(frame.shape[1:]) not in ((540, 960, 3), (720, 1280, 3))
            or frame.dtype != torch.uint8 or peaks.shape != (len(frame), 8, 3)
            or not torch.is_floating_point(peaks) or peaks.device != frame.device):
        raise ValueError("Expected registered RGB exposures and their eight camera peaks")
    if len(frame) == 0:
        return frame.new_zeros((0, 8, 6, 4), dtype=torch.float32)
    image = ops.rgb_at(frame, 540, 960)
    x, y, contrast, quality = _texture(image, *_candidates(image, peaks))
    score, order = quality.topk(6)
    out = torch.stack((x.gather(2, order), y.gather(2, order),
                       contrast.gather(2, order), score), -1)
    return out.masked_fill(score[..., None] <= 0, 0.)
