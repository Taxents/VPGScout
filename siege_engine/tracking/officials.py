"""Recognise a recurring unmarked official without moving another player's foot.

An official may move like an outfielder and match the nearest kit prototype.
The independent test needs earlier colours rarely seen on a HUD-backed body,
a continuous unmarked trajectory and repeated full-team radar evidence.
It can withdraw an exact selected camera point. It cannot add a player, infer
a position or re-route the capacity-constrained assignment.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from .timeline import ABSENT, CAMERA, ORIGIN, SCALE


def witnesses(track, obs, xy, good, hud):
    """Separate confirmed shirts from isolated bodies absent on a dense HUD."""
    scores = hud[:, :, 2:4].astype(np.int16)
    peak = scores.max(2)
    high = (peak > 175) & (np.ptp(scores, axis=2) > 45)
    side = scores.argmax(2)
    strong = np.stack([(high & (side == a)).sum(1) for a in (0, 1)], axis=1)
    dense = strong.min(1) >= 9
    visible = (good & (obs.bodies[:, :, 3] > .64) & (track.camera[:, 3:4] < 1.1) &
               (xy[:, :, 0] > 12.) & (xy[:, :, 0] < 93.) &
               (xy[:, :, 1] > 3.) & (xy[:, :, 1] < 65.) & track.live[:, None])
    marked = obs.markers[:, :, 3] >= .67
    confirmed = np.zeros_like(visible)
    absent = np.zeros_like(visible)
    candidates = np.zeros_like(visible)
    dots = ((hud[:, :, :2]-ORIGIN)*SCALE).astype(np.float32)
    faint = peak > 92
    measured = peak > 127
    times, ids = np.nonzero(visible)
    for begin in range(0, len(times), 4096):
        sl = slice(begin, begin+4096)
        t, k = times[sl], ids[sl]
        x, y = xy[t, k].T
        dup = (x[:, None]-xy[t, :, 0])**2 + (y[:, None]-xy[t, :, 1])**2
        isolated = ((dup < 1.7**2) & good[t]).sum(1) == 1
        dist = (x[:, None]-dots[t, :, 0])**2 + (y[:, None]-dots[t, :, 1])**2
        precise = high[t]
        paired = ((dist < 1.6**2) & precise).any(1)
        unique = ((dist < 2.1**2) & precise).sum(1) == 1
        confirmed[t, k] = isolated & paired & unique
        far = ~(((dist <= 2.65**2) & precise) | ((dist <= 1.75**2) & faint[t])).any(1)
        absent[t, k] = isolated & far & ~marked[t, k]
        candidates[t, k] = absent[t, k] & ~((dist <= 2.2**2) & measured[t]).any(1)
    return confirmed, absent & dense[:, None], candidates, strong


def likelihood(colour, confirmed, absent, target):
    """Only previous local colours vote. No current body trains its decision."""
    counts = np.zeros((*confirmed.shape, 2), np.int32)
    for a in range(120, len(colour), 120):
        test = slice(a, a+120)
        train = slice(max(0, a-720), a)
        mask = target[test]
        values = colour[test][mask]
        if not len(values):
            continue
        yes = colour[train][confirmed[train]]
        no = colour[train][absent[train]]
        # An absent player atlas is not evidence that a shirt is an official.
        if len(yes) < 8 or len(no) < 8:
            continue
        outside = cKDTree(no).query_ball_point(values, 7., return_length=True)
        use = outside >= 4
        if not use.any():
            continue
        inside = np.zeros_like(outside)
        inside[use] = cKDTree(yes).query_ball_point(values[use], 7., return_length=True)
        counts[test, :, 0][mask] = inside
        counts[test, :, 1][mask] = outside
    return counts.transpose(2, 0, 1)


def link(mask, foot, colour, cuts):
    """Mutually unique adjacent feet. Ambiguous intersections break the run."""
    n, m = mask.shape
    links = np.full((n, m), -1, int)
    t, k = np.nonzero(mask[:-1] & (~cuts[1:, None]))
    if not len(t):
        return links
    step = foot[t, k, None]-foot[t+1]
    near = (np.sum(step**2, axis=2) < 1.9**2) & mask[t+1]
    diff = colour[t, k, None]-colour[t+1]
    near &= np.sum(diff**2, axis=2) < 28.**2
    single = near.sum(1) == 1
    index = near.argmax(1)
    target = (t+1)*m+index
    count = np.bincount(target[single], minlength=n*m)
    ok = single & (count[target] == 1)
    links[t[ok], k[ok]] = target[ok]
    return links


def series(mask, confident, foot, colour, cuts, full):
    """Require a continuous track and repeated evidence from both teams."""
    links = link(mask, foot, colour, cuts).ravel()
    result = np.zeros_like(links, bool)
    has_prev = np.zeros_like(links, bool)
    has_prev[links[links >= 0]] = True
    positive = confident.ravel()
    complete = full.ravel()
    for start in np.flatnonzero(~has_prev & (links >= 0)):
        chain = []
        while start >= 0:
            chain.append(start)
            start = links[start]
        if len(chain) < 7:
            continue
        chain = np.array(chain)
        density = np.r_[0, np.cumsum(positive[chain])]
        support = np.r_[0, np.cumsum(complete[chain])]
        k = min(len(chain), 10)
        keep = ((density[k:]-density[:-k] >= max(6, .66*k)) &
                (support[k:]-support[:-k] >= 2))
        if keep.any():
            use = np.flatnonzero(keep)[:, None]+np.arange(k)
            result[chain[use]] = True
    return result.reshape(mask.shape)


def distinct_counts(hud, strong, proposed):
    """Two nearby peaks of the same symbol cannot vote for two people."""
    inspect = np.flatnonzero(proposed.any(1) & (strong.max(1) >= 11))
    for start in range(0, len(inspect), 256):
        t = inspect[start:start+256]
        h = hud[t]
        p = ((h[:, :, :2]-ORIGIN)*SCALE).astype(np.float32)
        score = h[:, :, 2:4].astype(np.int16)
        high = (score.max(2) > 175) & (np.ptp(score, axis=2) > 45)
        side = score.argmax(2)
        d = (p[:, :, None, 0]-p[:, None, :, 0])**2 + (p[:, :, None, 1]-p[:, None, :, 1])**2
        for a in (0, 1):
            votes = high & (side == a)
            unique = ((d < .95**2) & votes[:, None]).sum(2) == 1
            strong[t, a] = (votes & unique).sum(1)


def measured(track, obs, xy, good, hud, shirt, kit, lab):
    """Remember the exact contradictory source feet for post-assignment checks."""
    if obs.markers is None or len(good) < 127:
        return None
    paired, neg, check, strong = witnesses(track, obs, xy, good, hud)
    if not check.any() or not (strong.max(1) >= 11).any():
        return None
    # Damp luminance changes under stadium shadows. Preserve the kit model.
    colour = lab.copy()
    colour[:, :, 0] *= .50
    yes, no = likelihood(colour, paired, neg, check)
    distinct = (no >= 8) & (no >= .90*(no+yes))
    candidate = check & (no >= 4) & (no > .30*(no+yes))
    if not distinct.any():
        return None
    distinct_counts(hud, strong, candidate)
    own_count = strong[np.arange(len(strong))[:, None], np.maximum(0, shirt)]
    full = (own_count >= 11) & (strong.min(1) >= 8)[:, None] & (shirt >= 0)
    eligible = (shirt >= 0) & (kit < 2) & (xy[:, :, 0] > 16.5) & (xy[:, :, 0] < 88.5)
    flagged = eligible & series(candidate, distinct, xy, colour, track.boundaries, full)
    t, k = np.nonzero(flagged)
    return t, xy[t, k], shirt[t, k]


def protect_reentry(track, dropped):
    """Withdrawing a point cannot by itself resolve a close teammate crossing."""
    direct = track.direct[:, :22]
    shot = np.cumsum(track.boundaries)
    for slot in np.flatnonzero(dropped.any(0)):
        keep = np.flatnonzero(direct[:, slot])
        missing = np.flatnonzero(dropped[:, slot])
        if not len(keep):
            continue
        indices = np.searchsorted(keep, missing)
        for direction in (-1, 1):
            idx = indices-(direction < 0)
            valid = (idx >= 0) & (idx < len(keep))
            anchor = keep[np.clip(idx, 0, len(keep)-1)]
            near = (shot[anchor] == shot[missing]) & (abs(anchor-missing) <= 24)
            t = np.unique(anchor[valid & near])
            if not len(t):
                continue
            before = t-direction
            slots = slot//11*11+np.arange(11)
            slots = slots[slots != slot]
            delta = track.xy[t, slot, None]-track.xy[before[:, None], slots]
            same = direct[before[:, None], slots]
            i, k = np.nonzero(same & (np.sum(delta**2, axis=2) < 2.1**2))
            np.bitwise_or.at(track.disputes, before[i], (1 << slots[k]).astype(np.uint32))
            track.disputes[t[i]] |= np.uint32(1 << int(slot))


def quarantine(track, evidence):
    """Withdraw only exact selected camera feet and bar smoothing through them."""
    if evidence is None or not len(evidence[0]):
        return None
    t, feet, sides = evidence
    delta = track.xy[t, :22]-feet[:, None, :]
    close = (np.sum(delta**2, axis=2) < .02**2) & (track.source[t, :22] == CAMERA)
    close &= sides[:, None] == (np.arange(22)//11)[None, :]
    rows = np.flatnonzero(close.sum(1) == 1)
    if not len(rows):
        return None
    i, j = t[rows], close[rows].argmax(1)
    dropped = np.zeros((len(track.pts), 22), bool)
    dropped[i, j] = True
    track.xy[i, j] = np.nan
    track.sigma[i, j] = 0
    track.source[i, j] = ABSENT
    np.bitwise_or.at(track.disputes, i, (1 << j).astype(np.uint32))
    protect_reentry(track, dropped)
    return dropped
