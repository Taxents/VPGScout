"""Test dark and amber triangles on a normalized goal-area HUD patch.

A flash or blob at the expected goal position cannot supply a player.
Fit the actual upright triangular boundary at subpixel offsets and
compare with a circular rim under the same linear background model.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np


VERSION = "ring-triangle-v2"


@lru_cache(maxsize=1)
def _stencils():
    """Fit an upright triangle or a circular rim under subpixel sampling."""
    v, u = np.mgrid[-4:5, -4:5].reshape(2, -1)
    basis = np.column_stack((np.ones(81), u, v))
    # Symmetry about zero makes the three columns orthogonal.
    energy = np.sum(basis*basis, axis=0)
    plane = np.eye(81) - (basis/energy) @ basis.T
    sub = (np.arange(12) + .5)/12 - .5
    x = u[:, None, None] + sub[None, :, None]
    y = v[:, None, None] + sub[None, None, :]

    def render(kind, x, y):
        if kind == "round":
            edge = 3.45 - np.hypot(x, y)
            return (edge > 0) - 2.*(edge > .96)
        edge = np.minimum(2.40-y, (y+3.72)*.500 - abs(x)*.866)
        if kind == "amber":
            return (edge > 0) - 1.95*(edge > .98)
        return 2.*(edge > 0) - 3.*(edge > .62)

    def filter_bank(kind):
        off = np.arange(-2, 3)*.5
        raw = np.stack([render(kind, x-dx, y-dy).mean((1, 2)) for dy in off for dx in off])
        centred = raw @ plane
        centred /= np.linalg.norm(centred, axis=1, keepdims=True)
        return np.rint(centred.T*1024.)

    # All coefficients are integer, including the low-order moments.
    # Consume both luminance shapes in a single matrix multiply.
    grey = np.column_stack((basis, filter_bank("triangle"), filter_bank("round")))
    hue = np.column_stack((basis, filter_bank("amber")))
    return grey.astype(np.float32), hue.astype(np.float32), (1./energy).astype(np.float32)


@lru_cache(maxsize=6)
def _constants(device, stream):
    import torch

    return tuple(torch.as_tensor(a, device=device) for a in _stencils())


def extra(patch, proposals):
    """Compute shape agreement at the original 48 proposal centres only."""
    import torch

    stream = torch.cuda.current_stream(patch.device).cuda_stream if patch.is_cuda else None
    grey, hue, inverse_energy = _constants(patch.device, stream)
    b, g, r = patch.reshape(-1, 81, 3).float().unbind(2)

    def responses(values, basis, scale):
        raw = values @ basis
        residual = values.square().sum(1) - (raw[:, :3].square()*inverse_energy).sum(1)
        norm = (residual.clamp_min(0.) + 81*9*scale*scale).sqrt()
        return raw[:, 3:]/1024., norm

    brightness, energy = responses((b+2*g+r)-384., grey, 4)
    triangle = brightness[:, :25].amax(1)
    rim = brightness[:, 25:].amax(1)
    dark = ((triangle > .58*energy) & (triangle > 144.)
            & (triangle > rim + .045*energy))
    tint, chroma = responses(b-r, hue, 1)
    ink = tint.amax(1)
    amber = (ink > .59*chroma) & (ink > 67.5)
    x, _, kind, _, _ = proposals.unbind(2)
    # Amber symbols inside the original aperture keep the original test.
    extended = (x > 46) & (x < 176)
    return (((kind == 3) & dark.view_as(kind)) |
            ((kind == 1) & extended & amber.view_as(kind)))
