"""Persist validated raw corner sites through calibration and local edits.

All three times are inclusive decision ticks. Only the stationary interval
[first, last] is marked as a restart. The later release confirms the hold
and belongs to the same shot. Site coordinates are in the original sensor
metres, so joining clock domains and pitch calibration cannot move them.
"""
from __future__ import annotations

import numpy as np

from .timeline import AIR, ESTIMATE, RESTART, STOP


def _anchors(track):
    result = {}
    for slot, a, end, left, right, method in track.repairs:
        if slot == 22 and method in (8, 14):
            result.setdefault((left, right), []).append((a, end, method))
    return result


def _verified(track, row, evidence, raw):
    a, b, release, x, y = row
    if not (0 <= a < b < release < len(track.pts)):
        return False
    if (not (-2.5 <= x <= 107.5 and -2.5 <= y <= 70.5)
            or min(abs(x), abs(x-105.)) > 3.65 or min(abs(y), abs(y-68.)) > 2.5):
        return False
    flags = track.flags[a:b+1]
    if (not track.live[a:release+1].all() or track.boundaries[a+1:release+1].any()
            or (flags & AIR).any() or ((flags & (STOP|RESTART)) != (STOP|RESTART)).any()):
        return False
    spans = evidence.get((a, release), ())
    if not spans:
        return False
    marked = np.zeros(b-a+1, bool)
    for start, end, method in spans:
        if (not a <= start < end <= b+1
                or (track.source[start:end, 22] != ESTIMATE).any()
                or (method == 14 and not track.ball_disputed[start:end].all())):
            return False
        marked[start-a:end-a] = True
    supported = track.supported[a:b+1, 22]
    if (not supported[0] or not supported[-1]
            or not (supported | track.ball_disputed[a:b+1]).all()):
        return False
    xy = raw[a:b+1]
    site = np.array([x, y])
    # Permit the timeline's millimetre storage rounding, including when
    # undoing a metric pitch map. A stale coordinate cannot pass this check.
    return (np.linalg.norm(np.median(xy[marked], axis=0)-site) < .006
            and np.all(np.linalg.norm(xy[supported]-site, axis=1) < 2.4))


def _context(track):
    from .pitch import raw_xy
    return _anchors(track), raw_xy(track, track.xy[:, 22])


def holds(track):
    """Return fresh copies. Malformed or stale saved sites are an error."""
    data = track.meta.get("corner_setups", [])
    if not isinstance(data, list) or len(data) > len(track.pts):
        raise ValueError("Invalid corner setup collection")
    if not data:
        return []
    evidence, raw = _context(track)
    result = []
    end = -1
    for row in data:
        if (not isinstance(row, list) or len(row) != 5
                or any(type(t) is not int for t in row[:3])
                or any(type(x) not in (int, float) for x in row[3:])
                or row[0] <= end or not _verified(track, row, evidence, raw)):
            raise ValueError("Unbound or stale corner setup")
        result.append(row.copy())
        end = row[1]
    return result


def _set(track, candidates):
    # The later, verified revision owns an overlap. Never shorten a
    # measured hold or move its release just to fit a revision seam.
    result = []
    if candidates:
        evidence, raw = _context(track)
        for row in candidates:
            if _verified(track, row, evidence, raw):
                a, b = row[:2]
                result = [r for r in result if r[1] < a or r[0] > b]
                result.append(row.copy())
    if result:
        track.meta["corner_setups"] = sorted(result)
    else:
        track.meta.pop("corner_setups", None)


def record(track, setups, secondary):
    """Bind the uncalibrated site to actual committed ball measurements."""
    keys = [(h.first, h.last, h.departure) for h in setups if h.kind in ("corner", "edge_setup")]
    keys.extend((h.start, h.end, h.release) for h in secondary)
    rows = holds(track)
    if not keys:
        return
    anchors = _anchors(track)
    for a, b, release in keys:
        spans = anchors.get((a, release))
        if spans:
            points = np.concatenate([track.xy[start:end, 22] for start, end, _ in spans])
            x, y = np.median(points, axis=0)
            rows.append([int(a), int(b), int(release), float(x), float(y)])
    _set(track, rows)


def splice(track, previous, current, first, last):
    """Keep earlier provenance only when its full witness is untouched."""
    old = [r for r in holds(previous) if r[2] < first or r[0] >= last]
    new = [r for r in current if r[0] < last and r[2] >= first]
    _set(track, old+new)


def joined(pieces, segments):
    """Offset only times. Team flips do not rotate the physical camera."""
    return [[a+part["tick"], b+part["tick"], release+part["tick"], x, y]
            for (track, *_), part in zip(pieces, segments, strict=True)
            for a, b, release, x, y in holds(track)]
