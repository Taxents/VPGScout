"""Bind per-peak depth evidence to the exact winning appearance and clock.

The centre detector runs on both appearance branches during the opening
vote. A frame's shadow candidates must never come from the losing branch.
"""
from __future__ import annotations

import numpy as np
import torch


class Shadows:
    def __init__(self,n):
        self.rows=np.zeros((n,8,6,4),np.float32)
        self.opening=[]
        self.last=-1

    @staticmethod
    def measure(frames,balls):
        from .ball_shadows import read
        if (balls.shape[0] not in (1,2) or balls.shape[1:]!=(len(frames),5,8,3)
                or frames.shape[1:]!=(540,960,3)):
            raise ValueError("Shadow and ball clocks differ")
        return torch.stack([read(frames,model[:,2]) for model in balls])

    def add(self,indices,values,decided):
        if (not len(indices) or indices[0]<=self.last or indices[-1]>=len(self.rows)
                or np.any(np.diff(indices)<=0) or values.dtype!=np.float32
                or values.shape!=(1 if decided else 2,len(indices),8,6,4)):
            raise ValueError("Invalid shadow vote or overlapping observations")
        self.last=int(indices[-1])
        self.rows[indices]=values[0]
        if not decided:
            # Drop the full pinned packed readout, including the detector and HUD banks.
            self.opening.append((indices.copy(),values[1].copy()))

    def finish(self,out,dark):
        if dark:
            for indices,values in self.opening:
                self.rows[indices]=values
        self.opening.clear()
        if len(out.live)!=len(self.rows):
            raise ValueError("Shadow and output sizes differ")
        self.rows[~out.live|(out.pts[2::5]==np.iinfo(np.int64).min)]=0
        self.rows[out.ball[2::5,:,2]<=0]=0
        out.ball_shadows=self.rows
        out.meta["ball_shadows"]={"reader":"turf-shadow-v1"}
        out.seal_shadows()
