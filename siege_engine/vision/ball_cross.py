"""Identify the small amber HUD cross in each registered Clubs exposure.

No team labels or solved positions enter the detector. A four-fold response
distinguishes the cross arms from a similarly coloured round player badge.
Reject the broad, nearly pure-yellow field reticle, which travels behind the
HUD when a high kick is landing. The caller must retain the actual clock and
apply independent motion checks before any peak can be used by the tracker.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=1)
def _templates():
    y, x = np.mgrid[-4:5, -4:5]
    minor, major = np.minimum(abs(x), abs(y)), np.maximum(abs(x), abs(y))
    cross = np.exp(-.5*((minor/1.10)**2+(major/2.40)**2))
    # A circular badge responds on the diagonals too. Positive response
    # here requires more colour on the two axes than between the arms.
    azimuth = np.cos(4*np.arctan2(y, x))
    arms = azimuth*np.exp(-.5*((np.hypot(y, x)-3.2)/.7)**2)
    arms[4, 4] = 0.
    # The sampled outline of a solid 3-pixel-radius disc can alias at
    # order four. A cross also extends beyond its inner diagonal corners.
    axis = np.where((minor == 0) & (major >= 3), 1./8.,
                    np.where((minor == 2) & (major == 2), -1./4., 0.))
    bank = np.stack((cross, arms, axis)).astype(np.float32)
    bank -= bank.mean((1, 2), keepdims=True)
    bank /= np.linalg.norm(bank, axis=(1, 2), keepdims=True)
    return bank[:, None]


@lru_cache(maxsize=12)
def _filters(device, stream):
    import torch

    return torch.as_tensor(_templates(), device=device)


def _balance(channels, x, y):
    """Distinguish a four-armed foreground glyph from a filled arrow.

    Sample the centre, the four arms and the four local background corners.
    Compression and alpha blending affect the absolute colour considerably.
    Use the *change* in each opponent colour against that same background.
    """
    import torch

    # Gather only at sparse local maxima. The pooled image begins at (1,1).
    b = torch.arange(len(x), device=x.device)[:, None, None, None]
    d = torch.arange(-3, 4, 3, device=x.device)
    patches = channels.permute(0, 2, 3, 1)[b, y[:, :, None, None]-1+d[:, None],
                                           x[:, :, None, None]-1+d]
    floor = patches[:, :, ::2, ::2].mean((2, 3))
    mid = patches[:, :, 1, 1]
    colour, green, hue = (mid-floor).unbind(2)
    ratio = green/(green+hue).clamp_min(1.)
    upper, lower = patches[:, :, 0, 1, 0], patches[:, :, 2, 1, 0]
    arms = torch.minimum(torch.minimum(upper, lower),
                         torch.minimum(patches[:, :, 1, 0, 0], patches[:, :, 1, 2, 0]))
    balance = (arms-floor[:, :, 0])/colour.clamp_min(1.)
    pointer = ((ratio < .51) & (mid[:, :, 2] > 27.) & (mid[:, :, 1] > 76.)
               & ((lower-upper > 12.) | (balance < .13)))
    confidence = ((1.-((ratio-.86)*2.8).clamp_(0., .64))
                  *(1.-((.46-ratio)*1.8).clamp_(0., .42))
                  *(.72+2.6*balance).clamp_(.3, 1.))
    return confidence.masked_fill_(pointer, 0.)


def read(bgr):
    """Return uint8 [exposure,6,6] on the input device, with zero padding.

    Each row contains grid X, Y, relative strength×255, contrast/2, central amber
    intensity and signed arm response+64. All six columns describe one
    glyph on a single frame, never six independent votes.
    """
    import torch
    from torch.nn import functional as F

    if bgr.ndim != 4 or tuple(bgr.shape[1:]) != (128, 224, 3) or bgr.dtype != torch.uint8:
        raise ValueError("Expected registered uint8 BGR radar tiles at 224 by 128")
    if len(bgr) == 0:
        return bgr.new_zeros((0, 6, 6))
    stream = torch.cuda.current_stream(bgr.device).cuda_stream if bgr.is_cuda else None
    blue, green, red = bgr.float().unbind(-1)
    saturation = green-blue
    hue = red-green
    amber = torch.minimum(.65*(red-blue), saturation).clamp_min_(0.)
    kernel = _filters(bgr.device, stream)
    shape, arm, extent = F.conv2d(amber[:, None], kernel).unbind(1)
    mean, energy = F.avg_pool2d(torch.stack((amber, amber.square()), 1), 9, 1).unbind(1)
    rho = shape*(energy-mean.square()).clamp_min_(1.).rsqrt()/9.
    channels = F.avg_pool2d(torch.stack((amber, saturation, hue), 1), 3, 1)
    centre, sat, red_gain = channels[:, :, 3:-3, 3:-3].unbind(1)
    colour = ((sat > 42.) & (red_gain < 72.) & ~((sat > 173.) & (red_gain < 10.))
              & ((centre < 70.) | ((sat > 91.) & (red_gain > 3.))))
    valid = (rho > .35) & (shape > 14.) & (centre > 25.) & colour
    directional = ((arm/shape.clamp_min(1.)+.02)*3.2).clamp_(0., .75)
    spread = (1.+3.8*extent/shape.clamp_min(1.)).clamp_(.15, 1.)
    score = (rho*spread*(shape/100.).clamp_(0., 1.).pow_(.35)
             *(centre/90.).clamp_(0., 1.).sqrt_()*(.34+directional))
    score.masked_fill_(~valid, 0.)
    score[:, :, :5] = 0.
    score[:, :, -5:] = 0.
    local = F.max_pool2d(score[:, None], 5, 1, 2)[:, 0]
    value, idx = score.masked_fill(score < local, 0.).flatten(1).topk(12)
    x, y = idx % score.shape[2]+4, idx // score.shape[2]+4
    quality, keep = (value*_balance(channels, x, y)).clamp_max_(1.).topk(6)
    idx = idx.gather(1, keep)

    def peak(channel):
        return channel.flatten(1).gather(1, idx)

    weight = (quality*255.).round_()
    fields = torch.stack((x.gather(1, keep), y.gather(1, keep), weight, peak(shape)*.5,
                          peak(centre), peak(arm)+64.), dim=-1)
    return fields.round_().clamp_(0., 255.).byte().masked_fill_(weight[:, :, None] == 0, 0)


def strength(peaks):
    """Recover a relative ranking from the packed measurements on CPU."""
    if peaks.dtype != np.uint8 or peaks.ndim != 3 or peaks.shape[1:] != (6, 6):
        raise ValueError("Invalid cross measurement bank")
    return peaks[:, :, 2].astype(np.float32)/255.
