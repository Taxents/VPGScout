"""Read the yellow landing reticle projected onto the pitch in Clubs.

Each proposal describes an aim marker at one exposure. It cannot establish
a ball position, a landing or a player contact on its own.
"""
from __future__ import annotations


def _seeds(frame):
    import torch
    from torch.nn import functional as F

    # Exclude graphics near the outside edges. All following patch reads
    # are safely inside the full frame. Integer colour differences are exact
    # in half precision and only the sparse patches need full precision.
    crop = frame[:, 40:500, 15:945]
    red, green, blue = crop.to(torch.float16).unbind(3)
    yellow = torch.minimum(red, green) - blue
    hot = torch.minimum(torch.minimum(green - 196., red - 168.), yellow - 112.).clamp_min_(0)
    # A thin arm may be just one pixel high. Pool before ranking so that
    # one bright kit cannot occupy an unbounded number of candidates.
    strength, index = F.max_pool2d(hot, 10, 10, return_indices=True)
    seed, tile = strength.flatten(1).topk(48)
    cell = index.flatten(1).gather(1, tile)
    return cell % 930 + 15, cell // 930 + 40, seed


def _scores(frame):
    import torch

    x, y, seed = _seeds(frame)
    u = torch.arange(-8, 9, device=frame.device)
    v = torch.arange(-5, 6, device=frame.device)
    batch = torch.arange(len(frame), device=frame.device)[:, None, None, None]
    samples = frame[batch, y[:, :, None, None] + v[:, None], x[:, :, None, None] + u]
    red, green, blue = samples.float().unbind(4)
    chroma = torch.minimum(red, green) - blue
    signal = torch.minimum(torch.minimum(red - 150., green - 184.), chroma - 80.)
    mass = (signal / 58.).clamp_(0, 1)
    mx, my = mass.sum(2), mass.sum(3)
    total = mx.sum(2).clamp_min_(1.)
    cx, cy = (mx * u).sum(2) / total, (my * v).sum(2) / total
    dx, dy = u - cx[:, :, None], v - cy[:, :, None]
    sx = ((mx * dx.square()).sum(2) / total).sqrt()
    sy = ((my * dy.square()).sum(2) / total).sqrt()

    # Foreshortening and zoom vary across the pitch. Fit the arms in
    # pixel space, preserving partial edge pixels of the rendered +.
    w = (sx * 4.4).clamp_(8., 15.)[:, :, None]
    h = (sy * 4.4).clamp_(3., 7.)[:, :, None]
    horizontal = ((w * .5 + .5 - dx.abs()).clamp_(0, 1)[:, :, None, :]
                  * (h * .17 + .5 - dy.abs()).clamp_(0, 1)[:, :, :, None])
    vertical = ((w * .135 + .5 - dx.abs()).clamp_(0, 1)[:, :, None, :]
                * (h * .5 + .5 - dy.abs()).clamp_(0, 1)[:, :, :, None])
    kernel = torch.maximum(horizontal, vertical)
    energy = mass.square().sum((2, 3))
    fit = (kernel * mass).sum((2, 3)) / (kernel.square().sum((2, 3)) * energy).clamp_min_(1.).sqrt()
    beam = mx * (dx.abs() >= w * .27)
    stem = my * (dy.abs() >= h * .28)
    arms = torch.minimum((beam * (dx < 0)).sum(2), (beam * (dx > 0)).sum(2)) / total
    ends = torch.minimum((stem * (dy < 0)).sum(2), (stem * (dy > 0)).sum(2)) / total

    # Reject full badges and line strips even if stretched by projection.
    r2 = ((dx / sx.clamp_min(.65)[:, :, None]).square()[:, :, None, :]
          + (dy / sy.clamp_min(.35)[:, :, None]).square()[:, :, :, None])
    oval = (2.2 - .45 * r2).clamp_(0, 1)
    badge = (oval * mass).sum((2, 3)) / (oval.square().sum((2, 3)) * energy).clamp_min_(1.).sqrt()
    valid = ((seed > 7) & (total >= 10) & (total <= 64)
             & (sx > 1.55) & (sx < 3.65) & (sy > .50) & (sy < 1.78)
             & (fit > badge + .008) & (total < 10.4 * sx * sy) & (sx > 1.65 * sy)
             & (arms > .052) & (ends > .022) & (fit > .86))
    return x + cx, y + cy, fit.clamp_max_(1.).masked_fill_(~valid, 0.)


def read(frame):
    """Return up to three [x, y, strength] rows per 960 by 540 uint8 RGB exposure.

    The output is float32 on the input device. Unused rows are all zeros.
    """
    import torch

    if frame.ndim != 4 or tuple(frame.shape[1:]) != (540, 960, 3) or frame.dtype != torch.uint8:
        raise ValueError("Expected 960 by 540 uint8 RGB centres")
    if len(frame) == 0:
        return frame.new_zeros((0, 3, 3), dtype=torch.float32)
    x, y, value = _scores(frame)
    # A glyph on a pooling boundary may seed several matches. Resolve
    # ties by candidate index and never return duplicate observations.
    nearby = ((x[:, :, None] - x[:, None, :]).abs() < 8) & ((y[:, :, None] - y[:, None, :]).abs() < 5)
    stronger = value[:, None, :] > value[:, :, None]
    tied = (value[:, None, :] == value[:, :, None]).tril(-1)
    score = value.masked_fill((nearby & (stronger | tied)).any(2), 0)
    strength, index = score.topk(3)
    result = torch.stack((x.gather(1, index), y.gather(1, index), strength), 2)
    return result.masked_fill(strength[:, :, None] <= 0, 0.)
