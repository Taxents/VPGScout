"""Local broadcast calibration from converging lines and dispersed foot pairs.

Zoom changes the perspective coefficient. The ratio of that coefficient to
the camera's scale is much more stable over a shot. Neither quantity supplies a
pitch origin, which must be established separately for every live shot.
"""
from __future__ import annotations

import numpy as np

from .timeline import ORIGIN, SCALE


def convergence(lines):
    """Lens coefficient from the two ends of each long, off-centre vertical."""
    p = lines.astype(float).reshape(-1, 24, 2, 2) - [480., 270.]
    a, b = p[:, :, 0], p[:, :, 1]
    dx, dy = (b-a).transpose(2, 0, 1)
    det = a[:, :, 0]*b[:, :, 1] - b[:, :, 0]*a[:, :, 1]
    value = np.divide(dx, det, out=np.zeros_like(dx), where=abs(det) > 1)
    valid = ((abs(dy) > 120) & (abs(dx) < .65*abs(dy)) &
             (abs(a[:, :, 0]+b[:, :, 0]) > 225) &
             (value > .00065) & (value < .0022))
    result = np.full(len(lines), np.nan)
    present = valid.any(1)
    if present.any():
        # A thick line may have many Hough segments. It still votes once.
        result[present] = np.nanmedian(
            np.where(valid[present], value[present], np.nan), axis=1)
    return result


def calibrate(obs, live):
    """Return bounded lens/scale, foreshortening and nominal zoom priors."""
    from .geometry import fit, rays, LENS, RATIO, SCALE_PRIOR

    n = len(live)
    priors = np.tile([LENS/SCALE_PRIOR, RATIO, SCALE_PRIOR], (n, 1))
    lens = convergence(obs.lines)
    angles = np.flatnonzero(live & np.isfinite(lens))
    if len(angles) < 5:
        return priors
    wide = angles[np.r_[True, np.diff(angles // 10) > 0]]
    samples = np.union1d(wide, np.flatnonzero(live)[::20])
    fits = []
    for t in samples:
        hud = obs.radar[t]
        targets = (hud[hud[:, 2:4].max(1) > 165, :2]-ORIGIN)*SCALE
        feet = obs.bodies[t]
        uv = feet[feet[:, 3] > .56, :2]
        if min(len(targets), len(uv)) < 7 or len(uv) > 28:
            continue
        result = fit(uv, targets)
        if result is None:
            continue
        camera, a, b = result
        if len(a) < 7 or camera[3] > 1.05 or np.ptp(targets[b], axis=0).min() < 13:
            continue
        fits.append((t, camera[2], lens[t]/camera[2], uv[a], targets[b]))
    if len(fits) < 8:
        return priors

    # Keep a bounded, local pool of independent samples. A late kit or
    # camera change must not alter parameters at the start of the recording.
    for start in range(0, n, 360):
        end = min(start+360, n)
        group = [v for v in fits if start-180 <= v[0] < end+180]
        values = np.array([v[2] for v in group if np.isfinite(v[2])])
        if len(group) < 8 or len(values) < 5:
            continue
        k = np.median(values)
        if not .010 < k < .022 or np.median(abs(values-k)) > .0014:
            continue
        scales, ratios = [], []
        for _, seed, _, screen, pitch in group:
            p = rays(screen, 1., seed*k)
            p -= p.mean(0)
            q = pitch - pitch.mean(0)
            sx, sy = (p*q).sum(0) / np.maximum((p*p).sum(0), 1.)
            if .061 < sx < .147 and .29*sy < sx < .60*sy:
                scales.append(sx)
                ratios.append(sx/sy)
        if len(scales) < 8:
            continue
        ratio = np.median(ratios)
        if np.median(abs(np.asarray(ratios)-ratio)) > .035:
            continue
        priors[start:end] = k, ratio, np.median(scales)
    return priors


def _halfway(lines, priors):
    """Require a long halfway line and compatible chords on *both* arc halves.

    The parallel goal-area lines are also 18.32 m apart. They are a dangerous
    impostor for the circle. Reject an adjacent long goal line and require
    visible curvature rather than accepting two horizontal bars.
    """
    count = len(lines)
    result = np.full((count, 6), np.nan)
    p = lines.astype(float).reshape(-1, 24, 2, 2) - [480., 270.]
    dx, dy = (p[:, :, 1]-p[:, :, 0]).transpose(2, 0, 1)
    vertical = (abs(dy) > 146) & (abs(dx) < .65*abs(dy))
    available = np.flatnonzero(vertical.any(1))
    scales = np.arange(.062, .134, .002)
    for first in range(0, len(available), 96):
        idx = available[first:first+96]
        k, ratio, nominal = priors[idx].T
        i = np.arange(len(idx))
        s = scales[None, :, None]
        lens = k[:, None, None]*s
        image = p[idx, None]
        denom = 1+lens[:, :, :, None]*image[:, :, :, :, 1]
        rx = image[:, :, :, :, 0]*s[:, :, :, None]*SCALE[0]/denom
        ry = image[:, :, :, :, 1]*s[:, :, :, None]*SCALE[1]/ratio[:, None, None, None]/denom
        axis = (vertical[idx]*abs(dy[idx])).argmax(1)
        vx = rx[i, :, axis]
        x0 = vx.mean(2)
        x = rx-x0[:, :, None, None]
        vertical_error = abs(vx[:, :, 0]-vx[:, :, 1])
        length = abs(x[:, :, :, 0]-x[:, :, :, 1])
        rise = abs(ry[:, :, :, 0]-ry[:, :, :, 1])
        zoom = (s > .72*nominal[:, None, None]) & (s < 1.26*nominal[:, None, None])
        chord = (zoom & (length >= 2.2) & (length < 8) & (rise < .85*length) &
                 (abs(x).max(3) < 8.7) & (vertical_error < .95)[:, :, None])
        offsets = np.sqrt(np.maximum(0., 9.15**2-x*x))
        error, ordinate = [], []
        for sign in (-1, 1):
            # The two ends must imply the same camera ordinate for a
            # circle of radius 9.15 m. Long chords give a better constraint.
            implied = 34+sign*offsets-ry
            spread = abs(implied[:, :, :, 0]-implied[:, :, :, 1])
            quality = np.where(chord & (spread < 1.1), spread+1.25/np.maximum(length, 1), 100.)
            best = np.argsort(quality, axis=2, kind="stable")[:, :, :3]
            error.append(np.take_along_axis(quality, best, axis=2))
            ordinate.append(np.take_along_axis(implied.mean(3), best, axis=2))
        diff = abs(ordinate[0][:, :, :, None]-ordinate[1][:, :, None, :])
        y = (ordinate[0][:, :, :, None]+ordinate[1][:, :, None, :])*.5
        spread = error[0][:, :, :, None]+error[1][:, :, None, :]
        quality = (.65*spread+diff+.45*vertical_error[:, :, None, None]
                   + 1.75*abs(s/nominal[:, None, None]-1)[:, :, :, None])
        choose = (y >= 5) & (y <= 63) & (diff < 1.2) & (spread < 2.1) & (quality < 2.1)
        quality = np.where(choose, quality, 1000.)
        minimum = quality.reshape(len(idx), -1).argmin(1)
        j, v, u = np.unravel_index(minimum, quality.shape[1:])
        q = quality[i, j, v, u]
        yy = y[i, j, v, u]
        projected = x[i, j]
        heights = ry[i, j]
        separation = abs(projected.mean(-1))
        distinct = ((separation > 2.5) & (separation < 26.) &
                    (abs(heights[:, :, 1]-heights[:, :, 0]) >= 9.) &
                    (abs(projected[:, :, 1]-projected[:, :, 0]) < 1.6))
        radius = np.hypot(projected, heights+yy[:, None, None]-34)
        arc = abs(radius-9.15).max(-1) < .88
        curved = arc & (abs(dy[idx]) >= 4) & (abs(dx[idx]) > 43)
        valid = (q < 2.1) & ~distinct.any(1) & curved.any(1)
        valid &= ~((abs(y-yy[:, None, None, None]) > 1.8) &
                   (quality < q[:, None, None, None]+.42)).any((1, 2, 3))
        poses = np.stack((52.5-x0[i, j], yy, scales[j], .82+.24*q, scales[j]*k, ratio), axis=1)
        result[idx[valid]] = poses[valid]
    return result


def _penalty(lines, priors):
    """Fit the penalty rectangle, distinguishing the near and far goals.

    Two distinct verticals constrain zoom. A pose also needs two independent
    horizontal measurements and either a six-yard line or the portion of the
    goal line outside the penalty area. A near-tied reversed view is rejected.
    """
    result = np.full((len(lines), 6), np.nan)
    p = lines.astype(float).reshape(-1, 24, 2, 2)-[480, 270]
    a, b = p[:, :, 0], p[:, :, 1]
    dx, dy = (b-a).transpose(2, 0, 1)
    slope = np.divide(dx, dy, out=np.zeros_like(dx), where=abs(dy) > 1)
    centre = a[:, :, 0]-slope*a[:, :, 1]
    vertical = (abs(dy) > 90) & (abs(slope) < .85)
    selected = np.flatnonzero(vertical.sum(1) >= 2)
    axes = np.array([13.84, 24.84, 43.16, 54.16])
    for lo in range(0, len(selected), 96):
        part = selected[lo:lo+96]
        c = centre[part]
        rank = np.where(vertical[part], abs(dy[part]), 0)-np.arange(24)*.001
        repeated = ((abs(c[:, :, None]-c[:, None]) < 12) &
                    (rank[:, :, None] < rank[:, None])).any(2)
        unique = vertical[part] & ~repeated
        i, left, right = np.nonzero(unique[:, :, None] & unique[:, None] &
                                    ((c[:, None]-c[:, :, None]) > 195))
        if not len(i):
            continue
        t = part[i]
        k, ratio, nominal = priors[t].T
        scale = 16.5/(SCALE[0]*(c[i, right]-c[i, left]))
        good = ((scale > .061) & (scale < .135) &
                (scale > .67*nominal) & (scale < 1.20*nominal))
        if not good.any():
            continue
        t, left, right, scale, k, ratio = (arr[good] for arr in (t, left, right, scale, k, ratio))
        lens = k*scale
        ray = (p[t]*scale[:, None, None, None]*SCALE /
               (1+lens[:, None, None, None]*p[t, :, :, 1:2]))
        rx = ray[:, :, :, 0]
        ry = ray[:, :, :, 1]/ratio[:, None, None]
        ix = np.arange(len(t))
        first, last = rx[ix, left], rx[ix, right]
        xmid = .5*(first.mean(1)+last.mean(1))
        ex = abs(first[:, 0]-first[:, 1])+abs(last[:, 0]-last[:, 1])
        idx = np.flatnonzero(ex < 1.6)
        if not len(idx):
            continue
        j = np.repeat(idx, 2)
        side = np.tile([1, -1], len(idx))
        # Use distance from the candidate goal line for both orientations.
        goal_x = 8.25-side*xmid[j]
        x = goal_x[:, None, None]+side[:, None, None]*rx[j]
        y = ry[j]
        mid, xmin, xmax = x.mean(2), x.min(2), x.max(2)
        ym = y.mean(2)
        height = abs(y[:, :, 1]-y[:, :, 0])
        small = (abs(mid-5.5) < .95) & (xmax-xmin < 1.) & (height >= 6.)
        big = (abs(mid-16.5) < .95) & (xmax-xmin < 1.) & (height >= 9.)
        net = (abs(mid) < .95) & (xmax-xmin < 1.) & (height >= 9.)
        horiz = (height < .41) & (xmin > -1.2) & (xmax-xmin > 2.65)
        box = horiz & (xmax > 7) & (xmax < 17.45)
        six = horiz & (xmax <= 6.45) & (xmax >= 3.3)
        valid = np.stack((box, six, six, box), axis=2)
        rows, col, target = np.nonzero(valid)
        if not len(rows):
            continue
        center = axes[target]-ym[rows, col]
        err = np.where(valid[rows], abs(center[:, None, None]+ym[rows, :, None]-axes), 100)
        closest, error = err.argmin(1), err.min(1)
        use = error < 1.55
        count = use.sum(1)
        refined = ((axes-ym[rows[:, None], closest])*use).sum(1)/count
        low = y[rows].min(2)+refined[:, None]
        high = y[rows].max(2)+refined[:, None]
        inner = (small[rows] & (low > 22) & (high < 46)).any(1)
        outer = (big[rows] & (low > 10.9) & (high < 57)).any(1)
        goal = (net[rows] & ((low < 10.5) | (high > 57.5))).any(1)
        opposite = use[:, :2].any(1) & use[:, 2:].any(1)
        score = count+.85*inner+.45*goal-.15*ex[j[rows]]-.35*(error*use).sum(1)
        keep = ((count >= 2) & outer & (inner | goal) & (opposite | inner) &
                (refined >= 3) & (refined <= 65))
        for frame in np.unique(t[j[rows[keep]]]):
            choices = np.flatnonzero(keep & (t[j[rows]] == frame))
            order = choices[np.argsort(-score[choices], kind="stable")]
            q = order[0]
            cand = rows[q]
            selected_pair = j[cand]
            xx = goal_x[cand] if side[cand] > 0 else 105-goal_x[cand]
            if not 0 <= xx <= 105:
                continue
            tied = order[score[order] >= score[q]-.7]
            ii = rows[tied]
            xx2 = np.where(side[ii] > 0, goal_x[ii], 105-goal_x[ii])
            if np.any(np.hypot(xx2-xx, refined[tied]-refined[q]) > 2.25):
                continue
            result[frame] = (xx, refined[q], scale[selected_pair], max(.62, 1.35-.13*score[q]),
                             lens[selected_pair], ratio[selected_pair])
    return result


def landmarks(lines, priors):
    """Competing centre and penalty hypotheses never corroborate one another."""
    halfway = _halfway(lines, priors)
    goal = _penalty(lines, priors)
    found = np.isfinite(goal[:, 0])
    conflict = found & np.isfinite(halfway[:, 0])
    halfway[found] = goal[found]
    halfway[conflict] = np.nan
    return halfway
