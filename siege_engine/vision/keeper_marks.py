"""Bounded goal-end marker witnesses on the original minimap clock.

A silhouette can belong to any player. This image-side shortlist only
retains a distinct, repeated marker near each goal. It does not choose
a role, a slot, an account, or an orientation for the teams.
"""
from __future__ import annotations

import numpy as np

from .goal_aperture import VERSION, aperture, synchronised


def _separate(radar, candidates, rows, end, *, strict=False):
    """Exclude ball overlap or strong contrary markers."""
    marks = candidates[rows, end]
    delta = marks[:, None, :2].astype(np.int16)-radar[rows, :, :2]
    near = np.square(delta, dtype=np.int32).sum(2) <= (16 if strict else 11)
    side = (marks[:, 2] >= 3).astype(np.int32)
    raw = radar[rows]
    opposite = raw[np.arange(len(rows)), :, 3-side]
    if strict:
        return ~np.any(near & ((raw[:, :, 4] >= 60) | (opposite >= 64)), axis=1)
    return ~np.any(near & ((raw[:, :, 4] >= 85) | (opposite >= 112)), axis=1)


def select(radar, proposals, live, cuts, *, aperture=None, extended=False):
    """Return uint8[N,2,5] candidates indexed by pitch end, plus counts."""
    n = len(live)
    if (not n or (extended and aperture is None) or
            radar.shape != (n, 48, 5) or proposals.shape != radar.shape or
            radar.dtype != np.uint8 or proposals.dtype != np.uint8 or
            live.shape != (n,) or cuts.shape != (n,) or
            live.dtype != np.bool_ or cuts.dtype != np.bool_):
        raise ValueError("Invalid goal-end marker inputs")
    x, y, kind, q, opposite = proposals.transpose(2, 0, 1)
    valid = (live[:, None] & (kind >= 1) & (kind <= 4) &
             (q >= 190) & (opposite <= 36) & (y >= 46) & (y <= 82))
    marks = np.zeros((n, 2, 5), np.uint8)
    stats = {}
    if aperture is not None:
        if aperture.shape != proposals.shape or aperture.dtype != np.uint8:
            raise ValueError("Invalid goal-area shape measurements")
        # A graph replay cannot move a candidate, substitute another row
        # or change a quality byte. Missing clocks were already suppressed.
        observed = live[:, None] & (aperture[:, :, 3] > 0)
        if np.any(aperture[observed] != proposals[observed]):
            raise ValueError("Goal-area shape and proposal disagree")
        aligned = synchronised(radar, proposals, live, cuts)
        stats.update(aperture=VERSION, synchronised=int(aligned.sum()))
    for end, (lo, hi, goal) in enumerate(((14, 46, 14), (176, 208, 208))):
        good = valid & (x >= lo) & (x <= hi)
        # Compare the distance of each marker to this goal in field metres.
        dx = (x.astype(np.float32)-goal)*(105./194)
        dy = (y.astype(np.float32)-64.)*(68./106)
        distance = np.where(good, np.sqrt(dx*dx+dy*dy), 1.e3)
        idx = distance.argmin(1)
        first = distance[np.arange(n), idx]
        second = np.partition(distance, 1, axis=1)[:, 1]
        rows = np.flatnonzero((first < 17.5) & (second > first+2.))
        if aperture is not None:
            # Rank against the entire field first. A failed shape still
            # makes a nearby rival ambiguous.
            rows = rows[aligned[rows] & observed[rows, idx[rows]]]
            if extended:
                # The original aperture never accepted the dark triangle.
                # Preserve its shortlist before considering extra markers.
                rows = rows[kind[rows, idx[rows]] != 3]
        marks[rows, end] = proposals[rows, idx[rows]]
        accepted = _separate(radar, marks, rows, end)
        marks[rows[~accepted], end] = 0

    seen, kept = _repeat(marks, cuts)
    if extended:
        from .triangle_probe import VERSION as extended_version
        entered, added = _extended(radar, proposals, live, cuts, observed, aligned, marks)
        stats.update(aperture=extended_version, extended=added)
        seen += entered
        kept += added
    stats.update(seen=seen, kept=kept)
    return marks, stats


def _repeat(marks, cuts):
    # Require the same silhouette on a measured neighbouring frame.
    # Preserve the exact score and location from the current frame.
    ok = marks[:, :, 3] != 0
    delta = marks[1:, :, :2].astype(np.int16)-marks[:-1, :, :2]
    pair = (ok[1:] & ok[:-1] & (marks[1:, :, 2] == marks[:-1, :, 2]) &
            (np.square(delta, dtype=np.int32).sum(2) <= 13) & ~cuts[1:, None])
    repeated = np.zeros_like(ok)
    repeated[1:] |= pair
    repeated[:-1] |= pair
    marks[~repeated] = 0
    return int(ok.sum()), int(repeated.sum())


def _extended(radar, proposals, live, cuts, observed, aligned, base):
    """Add independently screened shape evidence only at a vacant end."""
    n = len(live)
    i = np.arange(n)
    x, y, kind, q, opposite = proposals.astype(np.int16).transpose(2, 0, 1)
    valid = (live[:, None] & (kind >= 1) & (kind <= 4) &
             (q >= 190) & (opposite <= 36) & (y >= 46) & (y <= 82))
    marks = np.zeros_like(base)
    for end, (lo, hi, goal) in enumerate(((14, 52, 14), (170, 208, 208))):
        good = valid & (x >= lo) & (x <= hi)
        distance = np.where(good, np.hypot((x-goal)*(105./194), (y-64.)*(68./106)), 1.e3)
        idx = distance.argmin(1)
        first = distance[i, idx]
        second = np.partition(distance, 1, axis=1)[:, 1]
        shape = kind[i, idx]
        dark = (shape == 3)
        amber = (shape == 1) & (abs(x[i, idx]-goal) > 32)
        ready = (((first < 20.8) & (second > first+2.)) & (dark | amber)
                 & aligned & observed[i, idx] & (q[i, idx] >= 225)
                 & (opposite[i, idx] < 20) & (base[:, end, 3] == 0))
        rows = np.flatnonzero(ready)
        marks[rows, end] = proposals[rows, idx[rows]]
        accepted = _separate(radar, marks, rows, end, strict=True)
        marks[rows[~accepted], end] = 0

    seen, kept = _repeat(marks, cuts)
    base[marks[:, :, 3] != 0] = marks[marks[:, :, 3] != 0]
    return seen, kept
