"""Independently read neighbouring exposures at likely overhead locations.

An even-tick crop schedules a second look at actual odd-tick pixels. It never
supplies coordinates, a transcript or a player number to that recognition.
"""
from __future__ import annotations

from collections import defaultdict

import torch


def _adjacent(rows):
    by_tick = defaultdict(list)
    for t, x, y, *_ in rows:
        by_tick[t - 1].append((float(x), float(y)))
        by_tick[t + 1].append((float(x), float(y)))
    return by_tick


def _close(loc, positions):
    t, x, y = loc[:3]
    return any(abs(x - u) <= 23 and abs(y - v) <= 22 for u, v in positions.get(t, ()))


def candidates(rgb, players, ticks, markers, native, samples):
    """Use only actually decoded neighbours in this batch, without crossing gaps."""
    from .name_reader import heads, native_shirts, merge_shirts
    from .indicators import captions

    positions = _adjacent(loc for loc, _ in samples)
    rows = [i for i, t in enumerate(ticks) if t % 2 and int(t) in positions]
    if not rows:
        return []
    # Keep a generous, motion-tolerant search window. Each next-frame reader
    # still requires its own measured head and a complete visible text line.
    height = max(len(positions[int(ticks[i])]) for i in rows)
    padding = [(-1000., -1000.)] * height
    points = torch.as_tensor([(positions[int(ticks[i])] + padding)[:height] for i in rows],
                             dtype=players.dtype, device=players.device)
    bodies = players[rows].clone()
    x, y = points.unbind(-1)
    dx = bodies[:, :, None, 0] - x[:, None]
    dy = (bodies[:, :, None, 1] - bodies[:, :, None, 2]) - y[:, None]
    keep = ((dx.abs() < 38) & (dy > -17) & (dy < 68)).any(-1)
    bodies[:, :, 3].masked_fill_(~keep, 0.)
    stamps = ticks[rows]
    frames = rgb[rows]
    crops = [((*loc, "badge", 0), crop) for loc, crop in heads(frames, bodies, stamps, phase=1)]
    if markers is not None:
        arrows = markers[rows].clone()
        arrows[:, :, 3].masked_fill_(~keep, 0.)
        crops.extend(captions(frames, arrows, stamps, phase=1))
    if native:
        crops = merge_shirts(crops, native_shirts(native, bodies, stamps, phase=1))
    return [(loc, image) for loc, image in crops if _close(loc, positions)]


def select(readings, samples):
    """Suppress all extra OCR for already repeated, unambiguous nearby names."""
    names = defaultdict(set)
    for row in readings:
        if not row.get("conflict") and row["votes"] >= 2 and row["kind"] in ("handle", "shirt"):
            names[row["uid"], row["kind"]].add(row["tick"])
    wanted = []
    for row in readings:
        if row.get("conflict") or row["votes"] < 2 or row["kind"] not in ("handle", "shirt"):
            continue
        t = row["tick"]
        seen = names[row["uid"], row["kind"]]
        need = 2 if row["kind"] == "handle" else 3
        if sum(abs(t - s) <= 4 for s in seen) < need:
            wanted.append((t, row["x"], row["y"]))
    locations = _adjacent(wanted)
    return [i for i, (loc, _) in enumerate(samples) if _close(loc, locations)]
