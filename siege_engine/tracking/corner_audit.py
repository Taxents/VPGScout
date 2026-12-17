"""Conflicts between measured corner takers and nominally complete teams.

The original 22 player slots are evidence. If none of them can be the
additional player at a confirmed corner, do not claim all-player coverage.
All five tick indices below are inclusive. Coordinate checks use the same
sensor metre grid as the confirmed corner, independent of calibration.
"""
from __future__ import annotations

import numpy as np

from . import corner_sites, pitch
from .smoother import runs
from .timeline import CAMERA_OK, PHASE


def _context(track):
    sites = {tuple(row[:3]): row[3:] for row in corner_sites.holds(track)}
    points = pitch.raw_xy(track, track.xy[:, :22])
    full = track.identity_supported[:, :22].all(1)
    full &= ((track.flags & (CAMERA_OK | PHASE)) == CAMERA_OK) & (track.camera[:, 3] < 1.35)
    return sites, points, full


def _valid(row, sites, points, full):
    a, b, release, first, last = row
    if not a <= first <= last <= b or (a, b, release) not in sites:
        raise ValueError("Unbound corner conflict")
    span = slice(first, last+1)
    distances = np.linalg.norm(points[span]-sites[(a, b, release)], axis=2)
    # A millimetre of rounding on a stored measurement is harmless.
    return full[span] & (distances.min(1) >= 8.995)


def rows(track):
    """Reject detached, overlapping, stale or malformed completeness vetoes."""
    data = track.meta.get("corner_conflicts", [])
    if not isinstance(data, list) or len(data) > len(track.pts):
        raise ValueError("Invalid corner conflict collection")
    if not data:
        return []
    context = _context(track)
    end = -1
    result = []
    for row in data:
        if (not isinstance(row, list) or len(row) != 5
                or any(type(t) is not int for t in row)
                or row[3] <= end or not _valid(row, *context).all()):
            raise ValueError("Stale or malformed corner conflict")
        result.append(row.copy())
        end = row[4]
    return result


def mask(track):
    conflict = np.zeros(len(track.pts), bool)
    for _, _, _, first, last in rows(track):
        conflict[first:last+1] = True
    return conflict


def splice(track, previous, current, first, last):
    """A retained interval follows its own complete corner across the seam."""
    old = rows(previous)
    data = []
    if old or current:
        context = _context(track)
        for source, left, right in ((old, 0, first), (current, first, last),
                                    (old, last, len(track.pts))):
            for a, b, release, begin, end in source:
                start, stop = max(left, begin), min(right, end+1)
                if start >= stop or (a, b, release) not in context[0]:
                    continue
                clipped = [a, b, release, start, stop-1]
                for i, j in runs(_valid(clipped, *context)):
                    data.append([a, b, release, int(start+i), int(start+j-1)])
    if data:
        track.meta["corner_conflicts"] = data
    else:
        track.meta.pop("corner_conflicts", None)


def joined(pieces, segments):
    return [[t+part["tick"] for t in row]
            for (track, *_), part in zip(pieces, segments, strict=True)
            for row in rows(track)]
