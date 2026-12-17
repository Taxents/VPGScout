"""Photometric and clock tests for anonymous goal-area player markers.

An 11 by 11 classifier proposes a centre. These fixed 9 by 9 contrasts
independently check for a ring around a dark core or a coloured triangular
interior with distinct wings. Neither silhouette is exclusive to a keeper.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np


VERSION = "ring-triangle-v1"


def _basis():
    """Integer contrasts give exact small sums on CPU and CUDA matrices."""
    v, u = np.mgrid[-4:5, -4:5].reshape(2, -1)
    r = u*u + v*v
    core = r <= 2
    ring = (r >= 7) & (r <= 13)
    background = r >= 20
    grey = (1, 1, 1)
    blue_red = (1, 0, -1)

    def mask(area, colour=grey):
        channels = 3 if colour == grey else 1
        return (area[:, None]*colour).ravel(), area.sum()*channels

    def contrast(a, b, threshold):
        # Compare means by cross multiplication. Even the largest dot
        # product is exact in float32 for integer inputs in [0,255].
        x, n = a
        y, m = b
        return x*m - y*n, threshold*n*m

    zero = (np.zeros(243, dtype=np.int32), 1)
    edge = mask(ring)
    inside = mask(core)
    outside = mask(background)
    tests = [contrast(edge, inside, 18), contrast(edge, outside, 5),
             contrast(outside, inside, 8)]
    for axis, sign in ((u, 1), (u, -1), (v, 1), (v, -1)):
        tests.append(contrast(mask(ring & (axis*sign >= 2)), inside, 12))
    tests.append(contrast(zero, mask(core, (0, -1, 1)), -13))

    tests.extend([contrast(mask(core, (-1, 0, 1)), zero, 22),
                  contrast(mask(core, (0, -1, 1)), zero, -5),
                  contrast(inside, outside, 12),
                  contrast(mask((abs(u) <= 1) & (v == -2)), outside, 7),
                  contrast(mask((abs(u) <= 2) & (v >= 1) & (v <= 2)), outside, 12)])
    for sign in (-1, 1):
        wing = (sign*u >= 2) & (sign*u <= 3) & (abs(v) <= 1)
        tests.append(contrast(mask(wing, blue_red), mask(background, blue_red), 15))
    tests.append(contrast(mask((abs(u) <= 1) & (v == 1)), outside, 8))
    kernel = np.stack([a for a, _ in tests], axis=1).astype(np.float32)
    threshold = np.asarray([q for _, q in tests], np.float32)
    return kernel, threshold


@lru_cache(maxsize=6)
def _constant(device, stream):
    """Populate constants during graph warmup on the owning stream."""
    import torch

    v, u = np.mgrid[-4:5, -4:5].reshape(2, -1)
    return (torch.as_tensor(v*224+u, dtype=torch.long, device=device),
            *(torch.as_tensor(a, device=device) for a in _basis()))


def aperture(bgr, proposals, *, extended=False):
    """Retain resolved rings and triangles at exact proposal indices."""
    import torch

    if (bgr.ndim != 4 or tuple(bgr.shape[1:]) != (128, 224, 3) or
            bgr.dtype != torch.uint8):
        raise ValueError("Expected normalized BGR HUD tiles")
    if (proposals.shape != (len(bgr), 48, 5) or proposals.dtype != torch.uint8 or
            proposals.device != bgr.device):
        raise ValueError("Expected same-frame marker proposals")
    stream = torch.cuda.current_stream(bgr.device).cuda_stream if bgr.is_cuda else None
    offsets, kernel, threshold = _constant(bgr.device, stream)
    pos = proposals[:, :, :2].long()
    idx = pos[:, :, 1].clamp(4, 123)*224 + pos[:, :, 0].clamp(4, 219)
    gather = (idx[:, :, None]+offsets).flatten(1)
    patch = bgr.reshape(len(bgr), 128*224, 3).gather(1, gather[:, :, None].expand(-1, -1, 3))
    scores = patch.reshape(-1, 243).float() @ kernel
    valid = (scores > threshold).view(len(bgr), 48, 2, 8).all(-1)
    good = (((proposals[:, :, 2] == 4) & valid[:, :, 0]) |
            ((proposals[:, :, 2] == 1) & valid[:, :, 1]))
    if extended:
        from .triangle_probe import extra
        # Inside the legacy span keep its original colour check. Outside,
        # require the fitted triangle to discriminate the blue border.
        x = proposals[:, :, 0]
        good &= (x <= 46) | (x >= 176)
        good |= extra(patch, proposals)
    return proposals.masked_fill(~good[:, :, None], 0)


def synchronised(radar, proposals, live, cuts):
    """Use moving outfield evidence to test the sparse markers' time base.

    For each strong centre, score the closest matching primary peak on the
    current, previous and next images with the same truncated squared loss.
    Static hits contribute no timing evidence. Demand improvement in both
    directions within this uninterrupted shot, plus present-time matches.
    """
    n = len(live)
    breaks = cuts.copy()
    breaks[1:] |= ~live[:-1] | ~live[1:]
    interior = live & ~breaks & ~np.r_[breaks[1:], True]
    interior[0] = False
    t, k = np.nonzero(interior[:, None] & (proposals[:, :, 3] >= 195) &
                      (proposals[:, :, 4] < 32))
    x, y, kind, _, _ = proposals[t, k].astype(np.int16).T
    side = kind >= 3
    total = np.zeros((n, 6), np.int32)
    for start in range(0, len(t), 4096):
        s = slice(start, start+4096)
        tick = t[s]
        scores = []
        for shift in (-1, 0, 1):
            raw = radar[tick+shift]
            dx = np.clip(x[s, None]-raw[:, :, 0], -4, 4)
            dy = np.clip(y[s, None]-raw[:, :, 1], -4, 4)
            same = np.where(side[s, None], raw[:, :, 3], raw[:, :, 2])
            rival = np.where(side[s, None], raw[:, :, 2], raw[:, :, 3])
            valid = (same >= 140) & (rival < 64) & (raw[:, :, 4] < 65)
            nearest = np.where(valid, dx*dx+dy*dy, 10).min(1)
            scores.append(np.maximum(0, 9-nearest))
        left, middle, right = scores
        for col, value in enumerate((middle > 0, np.ones(len(tick), int),
                                     middle-left, middle-right, middle != left, middle != right)):
            total[:, col] += np.bincount(tick, weights=value, minlength=n).astype(np.int32)
    index = np.arange(n)
    low = np.maximum(index-12, np.maximum.accumulate(np.where(breaks, index, 0)))
    last = np.where(np.r_[breaks[1:], True], index+1, n)
    high = np.minimum(index+13, np.minimum.accumulate(last[::-1])[::-1])
    sums = np.vstack((np.zeros((1, 6), np.int64), np.cumsum(total, axis=0)))
    agree, count, prior, future, a, b = (sums[high]-sums[low]).T
    return ((total[:, 0] >= 2) & (agree > .18*count) & (a >= 20) & (b >= 20) &
            (prior > .75*a) & (future > .75*b))
