"""Sparse static-field motion independent of the visible player cloud.

Each measurement compares the two 6 Hz centres and also the five intervening
30 Hz steps. The camera must have coherent motion in separated patches of
the field, including the intermediate exposures. A zero count means absent.
Pixels, masks and FFT buffers are batch-local. No decoder surface is retained.
"""
from __future__ import annotations

import numpy as np


_CENTRES = np.array([(x, y) for y in (180., 372.) for x in (192., 480., 768.)])
_LENS = .001225


def _foreground(before, after):
    """Low-resolution exclusion mask for feet, shirts, indicators and labels."""
    n = len(after)
    boxes = np.concatenate((before, after), axis=1)
    t, k = np.nonzero(boxes[:, :, 3] > .30)
    x, y, h = boxes[t, k, :3].T
    y = y - 84
    width = np.maximum(20., .49 * h)
    x1 = np.floor((x-width)/6).astype(int).clip(0, 160)
    x2 = np.ceil((x+width)/6).astype(int).clip(0, 160)
    y1 = np.floor((y-h-24)/6).astype(int).clip(0, 64)
    y2 = np.ceil((y+8)/6).astype(int).clip(0, 64)
    edges = np.zeros((n, 65, 161), np.int16)
    for ys, xs, sign in ((y1, x1, 1), (y1, x2, -1), (y2, x1, -1), (y2, x2, 1)):
        np.add.at(edges, (t, ys, xs), sign)
    keep = edges.cumsum(1, dtype=np.int16).cumsum(2, dtype=np.int16)[:, :64, :160] == 0
    keep[:, :6, :35] = False           # scoreboard
    keep[:, :15, 108:] = False         # formations, replay graphics
    keep[:, 53:, 54:106] = False       # radar
    keep[:, 55:] = False               # lower panels
    return keep


def _peaks(samples, visible, taper):
    """Keep the peak triplets on device until their bounded readout."""
    import torch
    import torch.nn.functional as F

    n = len(samples)
    r, g, b = samples.float().unbind(-1)
    # High-pass before masking. Otherwise the mask edges themselves would
    # produce a perfectly stationary peak, even during a camera pan.
    turf = ((g > r*1.04) & (g > b*1.08) & (g > 31)).float()
    shape = (-1, 1, 128, 320)
    density = F.avg_pool2d(turf.reshape(shape), 7, 1, 3).reshape(g.shape)
    luma = .4*r + .5*g + .1*b
    low = F.avg_pool2d(luma.reshape(shape), 5, 1, 2).reshape(g.shape)
    ridge = (luma-low).clamp(-24, 40) * (density > .62)
    ridge.view(n, 6, 64, 2, 160, 2).mul_(visible[:, None, :, None, :, None])
    patches = ridge.unfold(2, 64, 64).unfold(3, 128, 96) * taper
    spectrum = torch.fft.rfft2(patches.reshape(n, 6, 6, 64, 128))
    # Include the direct centre-to-centre match as the sixth pair. The longer
    # baseline avoids summing five small subpixel localization biases.
    right=torch.cat((spectrum[:,1:],spectrum[:,5:]),1)
    left=torch.cat((spectrum[:,:5],spectrum[:,:1]),1)
    pair = right * left.conj()
    corr = torch.fft.irfft2(pair / pair.abs().clamp_min(100)).flatten(-2)
    peak, where = corr.max(-1)
    strength = peak / corr.square().mean(-1).clamp_min(1e-12).sqrt()
    x, y = where % 128, where // 128

    def offset(dx, dy):
        i = ((y+dy) % 64) * 128 + (x+dx) % 128
        return torch.gather(corr, -1, i.unsqueeze(-1)).squeeze(-1)

    def centre(i, size, a, b):
        fraction = .5 * (b-a) / (2*peak-a-b).clamp_min(1e-6)
        return 3 * ((i+size//2) % size - size//2 + fraction.clamp(-.5, .5))

    dx = centre(x, 128, offset(-1, 0), offset(1, 0))
    dy = centre(y, 64, offset(0, -1), offset(0, 1))
    return (torch.stack((dx, dy, strength), -1),)


def _consensus(peaks):
    """Robust translation and nuisance zoom on the rectified pitch plane."""
    tile = _CENTRES - [480., 270.]
    base = tile / (1 + _LENS*tile[:, 1:2])
    point = tile + peaks[..., :2]
    moved = point / (1 + _LENS*point[..., 1:2]) - base
    weight = np.clip((peaks[..., 2]-7.)/10, 0., 1.)
    close = np.linalg.norm(moved[..., :, None, :] - moved[..., None, :, :], axis=-1)
    # Adjacent 30 Hz shifts should agree tightly. Zoom makes the long
    # centre-to-centre shifts vary slightly between distant tiles.
    limit = np.array([3., 3., 3., 3., 3., 6.])[None, :, None]
    votes = ((close < limit[..., None]) * weight[..., None, :]).sum(-1)
    pick = np.argmax(votes + weight*.1, axis=-1)
    seed = np.take_along_axis(moved, pick[..., None, None], axis=2)
    error = np.linalg.norm(moved - seed, axis=-1)
    for _ in range(2):
        w = np.where(error < limit, weight, 0.)
        w = w / np.maximum(w.sum(-1, keepdims=True), .01)
        p = (base*w[..., None]).sum(-2)
        q = (moved*w[..., None]).sum(-2)
        delta = base - p[..., None, :]
        covariance = (w[..., None] * delta * (moved-q[..., None, :])).sum((-1, -2))
        scale = covariance / ((w[..., None]*delta**2).sum((-1, -2)) + 1e4)
        shift = q - scale[..., None]*p
        error = np.linalg.norm(moved - shift[..., None, :] - scale[..., None, None]*base, axis=-1)
        limit = np.array([2.4, 2.4, 2.4, 2.4, 2.4, 3.8])[None, :, None]
    inlier = (error < limit) & (weight > .06)
    counts = inlier.sum(-1)
    reliable = (counts >= 2) & (np.sum(inlier.reshape(len(peaks), 6, 2, 3).any(2), axis=-1) >= 2)
    discrepancy = np.linalg.norm(shift[:, 5] - shift[:, :5].sum(1), axis=-1)
    rms = np.sqrt((w * error**2).sum(-1))
    valid = (reliable.all(1) & (counts[:, 5] >= 3) & (discrepancy < 5.)
             & (np.abs(scale[:, 5]) < .045) & (np.linalg.norm(shift[:, 5], axis=1) < 112.)
             & (rms[:, 5] < 2.4))
    # Return the apparent translation at the screen centre. The caller
    # unprojects with the lens and zoom calibrated for the actual broadcast.
    result = np.zeros((len(peaks), 4), np.float32)
    uv = shift[:, 5] / (1-_LENS*shift[:, 5, 1:2])
    result[valid, :2] = uv[valid]
    result[valid, 2] = counts[valid].sum(1)
    result[valid, 3] = np.hypot(rms[valid, 5], discrepancy[valid]/2)
    return result


class Motion:
    """Keep the preceding box list, a fixed taper and optional numeric readout."""

    def __init__(self, *, deferred=None, graphs=None, batch=0):
        self.previous = None
        self.next_tick = None
        self.taper = None
        self.deferred = deferred
        self.graphs = graphs
        self.batch = batch
        self.rows = []

    def finish(self):
        if not self.rows:
            return
        import torch
        ticks = np.concatenate([ids for ids,_ in self.rows])
        values = torch.cat([peaks for _,peaks in self.rows]).cpu().numpy()
        # Every consensus still uses only the six measured pairs of one tick.
        self.deferred[ticks] = _consensus(values)
        self.rows.clear()

    def add(self, rgb, pts, tick, count, live, cuts, bodies, *, need=None):
        """Return [dx, dy, inlier count, residual px] for each original tick."""
        import torch

        h, w = rgb.shape[1:3]
        if (h, w) not in ((540, 960), (720, 1280)) or len(pts) != len(rgb):
            raise ValueError("Field motion needs a timestamped 540p or 720p batch")
        prev = self.previous if tick == self.next_tick else None
        self.previous = bodies[-1].copy() if live[-1] else None
        self.next_tick = tick+count
        ok = live & ~cuts & np.r_[prev is not None, live[:-1]]
        if need is not None:
            ok &= need
        slots = np.arange(count)[:, None]*5 + np.arange(5, 11)
        clocks = pts[slots]
        delta = np.diff(clocks, axis=1)
        ok &= ((clocks != np.iinfo(np.int64).min).all(1) & (delta.min(1) > 0)
               & (delta.max(1) <= 1.5*delta.min(1)))
        selected = np.flatnonzero(ok)
        result = np.zeros((count, 4), np.float32)
        if not len(selected):
            return result
        if self.taper is None or self.taper.device != rgb.device:
            self.taper = (torch.hann_window(64, device=rgb.device)[:, None] *
                          torch.hann_window(128, device=rgb.device)[None, :]).sqrt()
        before = bodies[selected-1].copy()
        if selected[0] == 0:
            before[0] = prev
        masks = _foreground(before, bodies[selected])
        step = h // 180
        top = 28*step + step//2
        small = rgb[:, top:top+128*step:step, step//2::step, :]
        indices = torch.from_numpy(slots[selected]).to(rgb.device,non_blocking=self.deferred is not None)
        visible = torch.from_numpy(masks).to(rgb.device,non_blocking=self.deferred is not None)
        inputs = small[indices], visible, self.taper
        if self.graphs is not None and len(selected)==self.batch:
            peaks, = self.graphs.run("field",_peaks,(),*inputs)
        else:
            peaks, = _peaks(*inputs)
        if self.deferred is None:
            result[selected] = _consensus(peaks.cpu().numpy())
        else:
            self.rows.append((tick+selected,peaks))
            if len(self.rows)>=24:
                self.finish()
            return None
        return result
