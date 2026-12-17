"""Preserve the actual clock and projection of the 30 Hz HUD ball evidence."""
from __future__ import annotations

import numpy as np


class CrossBank:
    """Retain a second numeric view only for the brief layout decision."""

    def __init__(self, ticks):
        self.rows = np.zeros((5*ticks,6,6),np.uint8)
        self.pending = []

    @staticmethod
    def measure(rgb, probe, graphs=None):
        import torch
        from .ball_cross import read
        from .ops import hud

        # rgb includes the detector halo. All five exposures have distinct
        # presentation times. A 6 Hz tile must never be broadcast to them.
        rows = rgb[8:-8]
        planes = (probe.tilted(probe.chosen),) if probe.locked else (False, True)
        if graphs is not None and probe.locked:
            # Keep only a cropped tile in graph-owned storage. A capture
            # must never retain a decoder pointer or a previous HUD pose.
            tile = hud(rows, planes[0])
            # Preserve the full convolution batch. A different batch shape
            # can change cuDNN's accumulation and the retained peak set.
            result, = graphs.run("cross_reader", lambda x:(read(x),), (), tile)
            return result[None]
        return torch.stack([read(hud(rows, plane)) for plane in planes])

    def add(self, tick, groups):
        start = 5*tick
        end = start+len(groups[0])
        if len(groups) == 2:
            self.pending.append((start,end,groups.copy()))
        else:
            self.rows[start:end] = groups[0]

    def finish(self, out, tilted, alignment):
        for start,end,groups in self.pending:
            self.rows[start:end] = groups[int(tilted)]
        self.pending.clear()
        # The badge offset was measured at 6 Hz. Withhold all five samples
        # while it is moving, including the two adjacent half-exposures.
        moving = ~alignment.valid | (alignment.lift != 0)
        stable = ~moving
        stable[1:] &= ~moving[:-1]
        stable[:-1] &= ~moving[1:]
        valid = np.repeat(out.live & stable,5) & (out.pts != np.iinfo(np.int64).min)
        self.rows[~valid] = 0
        out.cross_ball = self.rows
        out.meta["cross_candidate_frames"] = int((self.rows[:,:,2] > 0).any(1).sum())
        out.meta["cross_usable_frames"] = int(valid.sum())
