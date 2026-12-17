"""Recognize fixed stream panels when the camera moves independently."""
from __future__ import annotations

import numpy as np

VERSION = "fixed-panel-v1"


def probe(frame):
    """Count edge hits within 15-sample strips. The image is not retained."""
    import torch

    if frame.ndim != 4 or frame.shape[1:] != (540, 960, 3) or frame.dtype != torch.uint8:
        raise ValueError("Expected 960 by 540 RGB8 frames")
    n = len(frame)
    pixels = frame[:, 2::4, 2::4].to(torch.int16)
    dx = torch.diff(pixels, dim=2, prepend=pixels[:, :, :1])
    dy = torch.diff(pixels, dim=1, prepend=pixels[:, :1])
    horizontal = (dx.abs().amax(3) >= 34).reshape(n, 9, 15, 240).sum(2, dtype=torch.uint8)
    vertical = (dy.abs().amax(3) >= 34).reshape(n, 135, 16, 15).sum(3, dtype=torch.uint8)
    # Each count is in [0, 15]. Two counts fit exactly in a byte.
    data = torch.cat((horizontal.flatten(1), vertical.flatten(1)), 1)
    return data[:, 0::2] | (data[:, 1::2] << 4)


def _walls(profile, lo, hi, minimum):
    """Strong repeated boundaries at the same image coordinate, while panning."""
    levels = profile[:, :, lo:hi].sum(2, dtype=np.int16)
    stable = np.count_nonzero(levels >= minimum, axis=0) >= .78*len(profile)
    ids = np.flatnonzero(stable)
    if not len(ids):
        return []
    strength = levels.sum(0, dtype=np.int32)
    parts = np.split(ids, np.flatnonzero(np.diff(ids) > 2)+1)
    return [int(part[strength[part].argmax()]) for part in parts if len(part) <= 5]


def _edge(profile, line, a, b):
    start = np.arange(profile.shape[2])*15
    end = start+15
    inside = (end > a) & (start < b)
    weight = (np.minimum(end, b) - np.maximum(start, a)).clip(0, 15)
    values = profile[:, line, :]
    base = np.minimum(values, weight).sum(1)
    outside = values[:, ~inside].sum(1)
    # A full-height border or a pitch stripe extending outside the
    # rectangle does not identify a finite screen panel.
    return (base/(b-a), outside/(b-a))


def _rim(v, h, rect):
    l, t, r, b = rect
    scores = [_edge(v, l, t, b), _edge(v, r, t, b), _edge(h, t, l, r), _edge(h, b, l, r)]
    return np.array([s[0] for s in scores]).T, np.array([s[1] for s in scores]).T


def _interior(v, h, rect):
    """Test texture inside the box separately from the four borders.

    A field line, transparent box or a texture moving with the pitch can
    yield a long edge. Look for actual fine detail repeating at the same
    screen coordinates across a panning shot, and test every exposure.
    """
    l, t, r, b = rect
    x = v[:, l+4:r-4, (t+12)//15:(b+2)//15]
    y = h[:, t+4:b-4, (l+12)//15:(r+2)//15]
    data = np.column_stack((x.reshape(len(v), -1), y.reshape(len(v), -1)))
    if data.shape[1] < 60:
        return np.zeros(len(v), bool)
    fixed = (data >= 2).mean(0) >= .7
    if fixed.mean() < .11:
        return np.zeros(len(v), bool)
    # A title or a single narrow strip of sponsor text can be static
    # without obscuring the rest of the picture. Require repeated detail
    # over at least three quadrants of the measured interior.
    cut = x.shape[1]*x.shape[2]
    dx = fixed[:cut].reshape(x.shape[1:])
    dy = fixed[cut:].reshape(y.shape[1:]).T
    occupied = 0
    for i in range(2):
        for j in range(2):
            sectors = [m[i*m.shape[0]//2:(i+1)*m.shape[0]//2,
                         j*m.shape[1]//2:(j+1)*m.shape[1]//2] for m in (dx, dy)]
            total = sum(s.size for s in sectors)
            detail = sum(np.count_nonzero(s) for s in sectors)
            occupied += detail >= max(2, .05*total)
    if occupied < 3:
        return np.zeros(len(v), bool)
    return ((data[:, fixed] >= 2).mean(1) >= .50) & (data.mean(1) >= .6)


def _find(v, h):
    """Require one resolved four-sided region, entirely on the same side."""
    candidates = []
    for y0, y1, low in ((0, 5, False), (4, 9, True)):
        columns = _walls(v, y0, y1, 21)
        if not 2 <= len(columns) <= 8:
            continue
        for x0, x1, right in ((0, 8, False), (8, 16, True)):
            subset = [x for x in columns if (x >= 120) == right]
            if len(subset) < 2:
                continue
            rows = _walls(h, x0, x1, 31)
            rows = [y for y in rows if (y >= 67) == low]
            if not 2 <= len(rows) <= 8:
                continue
            for l in subset:
                for r in subset:
                    if not (36 <= r-l <= 100 and min(l, 240-r) <= 24):
                        continue
                    for t in rows:
                        for b in rows:
                            if not (23 <= b-t <= 58 and min(t, 135-b) <= 23
                                    and 1.2 <= (r-l)/(b-t) <= 2.25):
                                continue
                            rect = (l, t, r, b)
                            cover, spill = _rim(v, h, rect)
                            if (cover.mean(0).min() >= .68 and cover.mean() >= .80
                                    and (np.min(cover, axis=1) > .52).mean() >= .8
                                    and np.median(spill[:, :2], axis=0).max() < .47):
                                candidates.append(rect)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) != 2:
        return None
    # Some borders carry a narrow title bar. Both the outside rectangle
    # and its independently measured interior then pass the rim checks.
    # Require three identical edges and retain only the smaller rectangle.
    a, b = candidates
    changed = [abs(x-y) for x, y in zip(a, b) if x != y]
    if len(changed) != 1 or changed[0] > 8:
        return None
    def area(rect):
        left, top, right, bottom = rect
        return (right-left)*(bottom-top)
    smaller, larger = sorted(candidates, key=area)
    return smaller if area(smaller) >= .8*area(larger) else None


def _locate(rows, live, cuts, motion):
    """Find fixed borders sparsely. Confirm the border at each used exposure."""
    n = len(live)
    if (rows.shape != (n, 4320) or rows.dtype != np.uint8 or live.shape != (n,)
            or cuts.shape != (n,) or cuts.dtype != np.bool_ or live.dtype != np.bool_):
        raise ValueError("Invalid image panel measurements")
    if n < 12 or motion is None:
        return []
    if motion.shape != (n, 4):
        raise ValueError("Invalid image panel motion")
    v = rows[:, :2160].reshape(n, 9, 240).transpose(0, 2, 1)
    h = rows[:, 2160:].reshape(n, 135, 16)
    breaks = cuts.copy()
    breaks[0] = True
    breaks[1:] |= live[1:] != live[:-1]
    starts = np.flatnonzero(breaks)
    result = []
    for first, last in zip(starts, np.r_[starts[1:], n]):
        if not live[first] or last-first < 12:
            continue
        w = (last-first+179)//180
        windows = np.linspace(first, last, w+1, dtype=int)
        for a, b in zip(windows, windows[1:]):
            flow = motion[a+1:b]
            credible = (flow[:, 2] >= 3) & np.isfinite(flow).all(1)
            speed = np.linalg.norm(flow[credible, :2], axis=1)
            if np.count_nonzero(speed >= 2.) < 4 or np.minimum(32., speed).sum() < 45:
                continue
            step = min(12, (b-a)//6)
            rect = _find(v[a:b:step], h[a:b:step])
            if rect is None:
                continue
            cover, _ = _rim(v[a:b], h[a:b], rect)
            valid = ((cover.min(1) >= .5) & (cover.mean(1) >= .72)
                     & _interior(v[a:b], h[a:b], rect))
            if np.count_nonzero(valid) < .75*(b-a):
                continue
            bounds = [int(x)*4 for x in rect]
            for first_good, after in np.flatnonzero(np.diff(np.r_[False, valid, False])).reshape(-1, 2):
                start, stop = int(a+first_good), int(a+after)
                if (result and result[-1][1] == start and result[-1][2:] == bounds
                        and not cuts[start]):
                    result[-1][1] = stop
                else:
                    result.append([start, stop, *bounds])
    return result


def detect(rows, live, cuts, motion):
    """Return bounded half-open rectangles on the 960×540 image grid."""
    if rows.shape != (len(live), 2160) or rows.dtype != np.uint8:
        raise ValueError("Invalid packed image panel data")
    data = np.empty((len(rows), 4320), np.uint8)
    data[:, 0::2] = rows & 15
    data[:, 1::2] = rows >> 4
    boxes = np.zeros((len(rows), 4), np.uint16)
    for start, stop, *bounds in _locate(data, live, cuts, motion):
        boxes[start:stop] = bounds
    return boxes
