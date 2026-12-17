"""Identify a rotating sideline view from independent pitch markings.

Goal line, goal-area edge and penalty-area edge are separated by 5.5 and
11 metres. Their intercepts and shared vanishing point identify orientation,
horizontal scale and perspective. The horizontal strokes then constrain
foreshortening and vertical position. No body, HUD or ball enters this fit.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

from .timeline import SCALE


class Survey(NamedTuple):
    active: np.ndarray
    intrinsics: np.ndarray
    boxes: np.ndarray
    measured: np.ndarray
    pair: np.ndarray
    vertical: np.ndarray
    slope: np.ndarray
    intercept: np.ndarray
    length: np.ndarray


def _triples(lines):
    """Enumerate both goal orientations with one vote per distinct vertical."""
    p = lines.reshape(-1, 2, 2).astype(float)-[480, 270]
    dx, dy = (p[:, 1]-p[:, 0]).T
    slope = np.divide(dx, dy, out=np.zeros_like(dx), where=abs(dy) > 4.)
    intercept = p[:, 0, 0]-p[:, 0, 1]*slope
    possible = np.flatnonzero((abs(dy) >= 94.) & (abs(slope) < .97))
    if len(possible) < 3:
        return
    order = possible[np.argsort(-abs(dy[possible]), kind='stable')]
    unique = []
    for i in order:
        if unique and (abs(intercept[unique]-intercept[i]) < 10.).any():
            continue
        unique.append(i)
    if len(unique) < 3:
        return
    indices = np.sort(unique)
    for i in indices:
        for j in indices:
            width = intercept[j]-intercept[i]
            if not 240. < width < 512.:
                continue
            lens = (slope[j]-slope[i])/width
            shear = slope[i]-lens*intercept[i]
            if not (.00076 < lens < .00215 and abs(shear) < .32):
                continue
            for sign in (1, -1):
                goal, box = (i, j) if sign > 0 else (j, i)
                if max(abs(dy[box]), abs(dy[goal])) < 180:
                    continue
                inside = intercept[goal]+sign*width/3.
                near = ((abs(intercept[indices]-inside) < .046*width) &
                        (abs(slope[indices]-lens*intercept[indices]-shear) < .045))
                for small in indices[near]:
                    yield p, dx, dy, box, small, sign, width, lens, shear, intercept[goal]


def fit(lines):
    """Recover a centre, scale, perspective, aspect and signed angle in radians."""
    candidates = []
    for p, dx, dy, box, six, sign, width, lens, shear, axis in _triples(lines):
        unit = 16.5/width
        x0 = (0. if sign > 0 else 105.)-unit*axis
        if not -1. < x0 < 106.:
            continue
        coords = p/(1.+lens*p[:, :, 1:2])
        rx, ry = coords[:, :, 0], coords[:, :, 1]
        x = x0+unit*(rx-shear*ry)
        if sign < 0:
            x = 105.-x
        if abs(x[six].mean()-5.5) > .74:
            continue
        left, right = x.min(1), x.max(1)
        horiz = ((abs(dy) < .11*abs(dx)) & (abs(dx) > 54.) & (left > -.85) &
                 (right <= 17.45) & (right-left > 2.25) & (p[:, :, 1].mean(1) > -201))
        large = horiz & (right >= 7.0)
        inner = horiz & (right < 6.45) & (right >= 3.)
        valid = np.stack((large, inner, inner, large), axis=1)
        row, target = np.nonzero(valid)
        if not len(row):
            continue
        labels = np.array([13.84, 24.84, 43.16, 54.16])
        ratios = np.arange(.365, .595, .005)
        q = (ratios*SCALE[0]/SCALE[1])[:, None, None]
        y = unit*(ry[None]/q+shear*q*rx[None])
        mean = y.mean(2)
        rise = abs(y[:, :, 1]-y[:, :, 0])
        vertical = y[:, [box, six]]
        interval = np.ptp(vertical, axis=2)
        sizes = np.array([40.32, 18.32])
        valid_y = ((interval < 1.09*sizes) & (interval > .37*sizes)).all(1)
        if not valid_y.any():
            continue
        full = (interval > .855*sizes).all(1)
        # One horizontal alone is ambiguous unless both vertical extents
        # are nearly complete. Multiple strokes on a stripe still vote once.
        low = np.array([13.84, 24.84])
        high = 68.-low
        yi = labels[target][None]-mean[:, row]
        i, j = np.nonzero((yi > 2.) & (yi < 66.) & valid_y[:, None] & (rise[:, row] < .65))
        if not len(i):
            continue
        centre = yi[i, j]
        errs = abs(centre[:, None, None]+mean[i, :, None]-labels)
        errs = np.where(valid[None] & (rise[i, :, None] < .7), errs, 100.)
        match = errs.min(1) < 1.1
        closest = errs.argmin(1)
        count = match.sum(1)
        offset = labels-mean[i[:, None], closest]
        final = (offset*match).sum(1)/count
        residual = np.sum(match*abs(offset-final[:, None]), axis=1)/count
        first = vertical[i].min(2)+final[:, None]-low
        last = high-vertical[i].max(2)-final[:, None]
        outside = ((first < [-1.85, -1.3]) | (last < [-1.85, -1.3])).any(1)
        edge = np.minimum(abs(first), abs(last))
        height = abs(interval[i]-sizes)/sizes
        keep = (~outside & (residual < .62) & ((count >= 2) | full[i]) &
                ((edge < 1.85).sum(1) >= 1))
        if not keep.any():
            continue
        quality = (count-.72*residual-.21*np.minimum(edge, 3.).sum(1)
                   -.36*rise[i, row[j]]-.23*height.sum(1)
                   -5.0*abs(ratios[i]-.49)+.28*full[i]
                   -.25*np.maximum(0, -first).sum(1)-.25*np.maximum(0, -last).sum(1))
        order = np.argsort(np.where(keep, -quality, 1.e6))
        best = quality[order[0]]
        if best < -.15:
            continue
        for u in order[keep[order] & (quality[order] > best-.55)]:
            ratio = ratios[i[u]]
            angle = np.arctan(shear*ratio*SCALE[0]/SCALE[1])
            scale = unit/SCALE[0]/np.cos(angle)
            if .060 < scale < .136:
                pose = np.array([x0, final[u], scale, 1.51, lens, ratio, angle])
                candidates.append((quality[u], pose))
    if not candidates:
        return
    candidates.sort(key=lambda t: -t[0])
    score, best = candidates[0]
    for q, pose in candidates[1:]:
        if q < score-.45:
            break
        if np.linalg.norm(best[:2]-pose[:2]) > 2.3:
            return
    return best


def _directions(lines):
    """The affine relation slope = lens * intercept + shear rejects parallel strokes."""
    p = lines.astype(np.float32).reshape(-1, 24, 2, 2)-np.array([480., 270.], np.float32)
    dx, dy = (p[:, :, 1]-p[:, :, 0]).transpose(2, 0, 1)
    length = abs(dy)
    slope = np.divide(dx, dy, out=np.zeros_like(dx), where=length > 4.)
    centre = p[:, :, 0, 0]-p[:, :, 0, 1]*slope
    vertical = (length >= 94.) & (abs(slope) < .97)
    at = np.flatnonzero(vertical.sum(1) >= 2)
    t, a, b = np.nonzero(vertical[at, :, None] & vertical[at, None, :] &
                         ((centre[at, None, :]-centre[at, :, None]) > 155.))
    t = at[t]
    w = centre[t, b]-centre[t, a]
    lens = (slope[t, b]-slope[t, a])/w
    shear = slope[t, a]-lens*centre[t, a]
    valid = ((lens > .00073) & (lens < .0022) & (abs(shear) < .32) &
             (np.maximum(length[t, a], length[t, b]) >= 155.) & (w <= 535.))
    t, a, b, lens, shear, w = (v[valid] for v in (t, a, b, lens, shear, w))
    score = w*np.sqrt(length[t, a]*length[t, b])
    best = np.zeros(len(lines))
    np.maximum.at(best, t, score)
    choose = score >= best[t]
    angle = np.full((len(lines), 2), np.nan)
    angle[t[choose], 0] = lens[choose]
    angle[t[choose], 1] = shear[choose]
    return angle, vertical, slope, centre, length


def identify(lines, live):
    """Apply a local model only after repeated, correctly signed goal surveys."""
    pair, vertical, slope, intercept, height = _directions(lines)
    seen = np.isfinite(pair[:, 0]) & live
    acute = seen & (abs(pair[:, 1]) > .065)
    n = len(live)
    blocks = np.arange(0, n, 180)

    def votes(where):
        counts = np.r_[0, np.cumsum(where)]
        return counts[np.minimum(n, blocks+315)]-counts[np.maximum(0, blocks-135)]

    count = votes(acute)
    likely = np.repeat((count >= 6) & (count > .36*votes(seen)), 180)[:n]
    if not likely.any():
        return
    possible = likely & live & (vertical.sum(1) >= 3)
    boxes = np.full((n, 7), np.nan)
    for t in np.flatnonzero(possible):
        result = fit(lines[t])
        if result is not None:
            boxes[t] = result
    shape = boxes[:, 4]/boxes[:, 2]
    off = boxes[:, 0]-52.5
    support = ((abs(boxes[:, 6]) > .024) & (abs(boxes[:, 6]) < .145) &
               (off*boxes[:, 6] > 0.) & (shape > .016) & (shape < .027) &
               (boxes[:, 5] > .45) & (boxes[:, 5] < .61) & live)
    active = np.zeros(n, bool)
    model = np.full((n, 3), np.nan)
    for a in blocks:
        if not likely[a]:
            continue
        b = min(n, a+180)
        lower, upper = max(a-210, 0), min(b+210, n)
        i = np.flatnonzero(support[lower:upper])+lower
        if len(i) < 4:
            continue
        samples = np.c_[shape[i], boxes[i, 5], boxes[i, 2]]
        k, r, s = np.median(samples, axis=0)
        if (np.median(abs(samples[:, 0]-k)) > .00125 or
                np.median(abs(samples[:, 1]-r)) > .026 or
                np.median(abs(samples[:, 2]-s)) > .0048):
            continue
        active[a:b] = True
        model[a:b] = k, r, s
    if active.any():
        return Survey(active, model, boxes, support, pair, vertical, slope, intercept, height)
