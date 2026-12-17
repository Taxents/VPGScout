"""Filter pairs of screen-edge direction indicators on otherwise bare grass.

A player's legs can cross the arrows on the same scanline. A position near a
border, a dim response, or even an accurately detected single arrow is never
enough. Only the original RGB patches are used, before camera registration.
"""
from functools import lru_cache

import numpy as np
import torch
from torch.nn import functional as F


@lru_cache(maxsize=3)
def _templates(device):
    # The point faces the outer edge. Allow for the angle to an offscreen
    # runner. The ambiguity margins exclude the edges of the drawn strokes.
    yy, xx = np.mgrid[-5:6, -5:6]
    kernels = []
    sizes = []
    for angle in np.deg2rad([-29., -16., 0., 16., 29.]):
        u = np.cos(angle)*xx+np.sin(angle)*yy
        v = -np.sin(angle)*xx+np.cos(angle)*yy
        inside = (abs(v) <= (u+5)*.57+.2) & (u <= 4.2)
        outside = ((abs(v) > (u+5)*.57+1.95) | (u > 5.3)) & (abs(yy) < 4)
        # Exact integer weights for the first matrix product, including TF32.
        kernels.append(4*inside*outside.sum()-3*outside*inside.sum())
        sizes.append(4*inside.sum()*outside.sum())
    values = np.stack(kernels, axis=-1).reshape(-1, len(kernels))
    return (torch.as_tensor(values, dtype=torch.float32, device=device),
            torch.as_tensor(sizes, dtype=torch.float32, device=device))


def _stack(strong, sparse, active, band, edge, count):
    """Cover the foreground with two or more separated, tapered symbols."""
    kernel, sizes = _templates(strong.device)
    cores = torch.stack((strong[:, :, 11:22], strong[:, :, 15:26]), 1)
    # A window goes from [row, column] to [column, row], hence the transpose.
    patch = cores.float().unfold(2, 11, 1).transpose(-1, -2).flatten(-2)
    raw = patch@kernel
    strength = (raw/sizes).amax(-1)
    valid = band[:, None, 5:-5]
    hit = (strength > .61) & valid
    # Two local shifts of the same symbol do not constitute a stack.
    index = torch.arange(hit.shape[-1], device=hit.device)
    first = torch.where(hit, index, 100).amin(-1)
    last = torch.where(hit, index, -1).amax(-1)
    separate = last-first >= 7
    certain = ((strength > .72) & valid).any(-1)
    covered = F.max_pool1d(F.pad(hit.float(), (10, 10)), 11, stride=1) > 0
    residual = ((~covered)*active.sum(2)[:, None]).sum(-1)
    fine = sparse & band[:, :, None]
    # Grass at both flanks of the icon. Coloured arms and bare legs outside
    # the proposed glyph must remain available, even on a partial detection.
    borders = torch.stack((fine[:, :, :10].sum((1, 2))+fine[:, :, 23:].sum((1, 2)),
                           fine[:, :, :14].sum((1, 2))+fine[:, :, 27:].sum((1, 2))), 1)
    centres = torch.stack(((edge-16.).abs(), (edge-20.).abs()), 1)
    explain = (residual <= 9) | (100*residual <= 8*count[:, None])
    return (separate & certain & explain & (borders <= 8) & (centres < 3.2)).any(1)


def mask(frame, players, markers):
    """Return a boolean exclusion mask, preserving the original row order.

    Input is the 960-by-540 RGB tensor returned by ops.bodies. Fixed-size
    gathers avoid synchronization and work in a captured execution graph.
    If more than six candidates compete, additional bodies are left alone.
    """
    if frame.ndim != 4 or frame.shape[1:] != (540, 960, 3) or frame.dtype != torch.uint8:
        raise ValueError("Expected 960 by 540 RGB8 frames")
    if (players.ndim != 3 or players.shape[-1] < 4 or len(players) != len(frame)
            or markers.ndim != 3 or markers.shape[:2] != players.shape[:2] or markers.shape[-1] < 4):
        raise ValueError("Unaligned player and marker proposals")
    batch, width = players.shape[:2]
    selected = min(6, width)
    device = players.device
    blocked = torch.zeros((batch, width), device=device, dtype=torch.bool)
    if batch == 0 or selected == 0:
        return blocked
    x, y, h, q = players[:, :, :4].unbind(2)
    e = 480.-(480.-x).abs()
    eligible = ((e >= 12.) & (e <= 23.) & (y > 75.) & (y < 467.) &
                (h >= 15.) & (h <= 40.) & (q > .34) & (q < .82) &
                (markers[:, :, 3] < .50))
    # Preserve the detector's deterministic priority, including exact ties.
    weights = torch.arange(width, 0, -1, device=device)
    score, order = (eligible*weights).topk(selected)
    batch_id = torch.arange(batch, device=device).repeat_interleave(selected)
    u, v, height = players[batch_id, order.flatten(), :3].unbind(1)
    edge = e.gather(1, order).flatten()
    rows = torch.arange(-45, 6, device=device)
    col = torch.arange(36, device=device)
    yi = (v.round().long()[:, None, None]+rows[None, :, None]).clamp(0, 539)
    xi = torch.where(u[:, None, None] < 480, col, 959-col)
    rgb = frame[batch_id[:, None, None], yi, xi].float()
    # Use integer sums before thresholding, including at the GPU/CPU boundary.
    left = rgb[:, :, :7].sum(2)
    right = rgb[:, :, 29:].sum(2)
    turf = left+right
    diff = (14*rgb-turf[:, :, None]).abs()
    error = diff.square().sum(-1)
    strong, sparse = error > (14*38)**2, error > (14*24)**2
    band = (rows >= -height[:, None]-2.) & (rows <= 2)
    green = (turf[:, :, 1] > turf[:, :, 0]+14*6) & (turf[:, :, 1] > turf[:, :, 2]+14*13)
    plain = ((left-right).abs().amax(2) <= 7*33) & (diff[:, :, :7].amax((2, 3)) <= 14*33)
    plain &= diff[:, :, 29:].amax((2, 3)) <= 14*33
    bare = ((~plain | ~green) & band).sum(1) <= 1
    active = strong & band[:, :, None]
    count = active.sum((1, 2))
    wide = active.sum(2).amax(1) > 11
    legs = (active & ((col-edge[:, None, None]).abs() > 7.)).any((1, 2))
    veto = (score.flatten() > 0) & bare & ~wide & ~legs & (count >= 31)
    veto &= _stack(strong, sparse, active, band, edge, count)
    return blocked.scatter_(1, order, veto.reshape(batch, selected))
