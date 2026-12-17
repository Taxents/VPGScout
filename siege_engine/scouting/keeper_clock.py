"""Verify the HUD clock at specific exposures using independent runner positions."""
from __future__ import annotations

import numpy as np

from siege_engine.tracking.pitch import radar_xy
from siege_engine.tracking.registration import trusted_radar
from siege_engine.tracking.timeline import RADAR


def landmarks(track, obs, index, selected):
    """Require the actual HUD grid, even when a shifted keeper still looks close.

    Other players measured from radar leave independent spatial references at
    the current instant. Two of these must be absent one tick either side.
    Each result records the matched, expected and time-distinct counts.
    """
    frames = np.unique(np.asarray(selected, dtype=int))
    if not len(frames):
        return {}
    raw = trusted_radar(track, obs.radar)
    valid = (track.source[frames, :22] == RADAR) & (index[frames] >= 0)
    k, j = np.nonzero(valid)
    if not len(k):
        return {}
    t = frames[k]
    target = track.xy[t, j]
    # Transform only the requested neighbourhood. A collection generally
    # references three centres in a 6,000-tick presentation.
    samples = np.unique(np.clip(t[:, None]+[-1, 0, 1], 0, len(track.pts)-1))
    xy = radar_xy(track, raw[samples], ticks=samples)
    confirmations = []
    for offset in (-1, 0, 1):
        times = np.clip(t+offset, 0, len(track.pts)-1)
        delta = xy[np.searchsorted(samples, times)]-target[:, None]
        d = np.sqrt(np.sum(np.square(delta), axis=-1))
        d[raw[times, :, 2:4].max(2) < 155] = np.inf
        confirmations.append(d.min(1) <= .04)
    left, now, right = confirmations
    count = np.bincount(k, minlength=len(frames))
    seen = np.bincount(k[now], minlength=len(frames))
    distinct = np.bincount(k[now & ~left & ~right], minlength=len(frames))
    enough = (seen >= 3) & (seen >= .75*count) & (distinct >= 2)
    return {int(frames[i]): (int(seen[i]), int(count[i]), int(distinct[i]))
            for i in np.flatnonzero(enough)}
