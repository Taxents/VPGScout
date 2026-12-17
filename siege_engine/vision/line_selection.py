"""Retain separate pitch markings under the 24-segment Hough budget."""
from __future__ import annotations

import numpy as np


def shortlist(lines, capacity=24):
    """Keep distinct late directions before duplicate strokes and panel borders.

    The first 24 segments stay in their original order unless the tail has
    genuinely different, useful geometry. Hough may trace the same painted
    stripe in either direction or return several adjacent parallel strokes.
    """
    raw = lines.reshape(-1, 4)
    if len(raw) <= capacity:
        return raw
    p = raw.astype(float).reshape(-1, 2, 2)-[480, 270]
    d = p[:, 1]-p[:, 0]
    dx, dy = np.abs(d).T
    useful = (((dy >= 105) & (dx <= .95*dy)) |
              ((dx >= 78) & (dy < .075*dx) & (p[:, :, 1].mean(1) > -190)))
    tail = np.flatnonzero(useful[capacity:])+capacity
    if not len(tail):
        return raw[:capacity]
    size = np.hypot(dx, dy)
    direction = d/np.maximum(size[:, None], 1.)
    normal = direction[:, ::-1]*[1., -1.]
    rho = (p[:, 0]*normal).sum(1)
    # Equal angle does not make parallel stripes duplicates. Compare both
    # their signed intercepts and normals, regardless of tracing order.
    scale = normal@normal[:capacity].T
    near = (abs(scale) > .99966) & (abs(rho[:, None]-np.sign(scale)*rho[None, :capacity]) < 6.)
    duplicate = np.tril(near[:capacity], -1).any(1)
    panel = (p[:capacity, :, 1].max(1) < -191) & (p[:capacity, :, 0].min(1) > 219.)
    drop = np.flatnonzero(duplicate | panel)
    if not len(drop):
        return raw[:capacity]
    held = []
    for i in tail[np.argsort(-size[tail], kind='stable')]:
        if near[i].any():
            continue
        if held:
            cosine = normal[held]@normal[i]
            same = (abs(cosine) > .99966) & (abs(rho[held]-np.sign(cosine)*rho[i]) < 6.)
            if same.any():
                continue
        held.append(i)
        if len(held) >= len(drop):
            break
    if not held:
        return raw[:capacity]
    keep = np.ones(capacity, bool)
    keep[drop[-len(held):]] = False
    return np.concatenate((raw[:capacity][keep], raw[np.sort(held)]))
