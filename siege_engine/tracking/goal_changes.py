"""Recognise a near-stationary camera dissolve to a measured goal kick.

A goal-line exit may be followed by two superimposed fields and a completely
different defensive shape. The camera can stay nearly fixed while the HUD
fades. A kick location is a search region only. Nothing here supplies a
player position, ball position, possession, role or restart flag.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from .ball import ground
from .ball_flight import project
from .registration import trusted_radar
from .timeline import ORIGIN, SCALE


def _distance(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def _placements(radar, live, group):
    # The pitch layout narrows the search. Every returned location is the
    # median of the observed, uncontested HUD marker in separate exposures.
    ok = ((radar[:, :, 4] > 205) & (radar[:, :, 2] < 128) &
          (radar[:, :, 3] < 128) & live[:, None])
    t, j = np.nonzero(ok)
    xy = (radar[t, j, :2]-ORIGIN)*SCALE
    near = (abs(abs(xy-[52.5, 34.])-[47., 9.16]) < 2.1).all(1)
    if near.sum() < 8:
        return
    t, xy = t[near], xy[near]
    quadrant = (xy[:, 0] > 52.5)*2 + (xy[:, 1] > 34.)
    for code in np.unique(quadrant):
        rows = np.flatnonzero(quadrant == code)
        breaks = (np.diff(t[rows]) > 7) | (np.diff(group[t[rows]]) != 0)
        for indices in np.split(rows, np.flatnonzero(breaks)+1):
            if len(indices) < 8:
                continue
            ticks, pick, links = np.unique(t[indices], return_index=True, return_inverse=True)
            # Refuse competing strong candidates separated within one
            # exposure. Even a coherent cluster contributes at most one vote.
            coincident = _distance(xy[indices]-xy[indices[pick[links]]]) < 1.25
            marked = np.bincount(links[~coincident], minlength=len(pick)) == 0
            ticks, pick = ticks[marked], pick[marked]
            if len(ticks) < 8 or len(ticks) < .50*(ticks[-1]-ticks[0]+1):
                continue
            observed = xy[indices[pick]]
            centre = np.median(observed, axis=0)
            if (np.quantile(_distance(observed-centre), .90) <= 1.2 and
                    np.std(observed, axis=0).max() <= .74):
                yield ticks, centre


def _persistent(current, neighbour):
    # Neither a merged pair nor repeated copies of one peak provide a
    # stable formation. Give each measured foot at most one neighbour.
    current = np.unique(current, axis=0)
    neighbour = np.unique(neighbour, axis=0)
    cost = cdist(current, neighbour)
    i, j = linear_sum_assignment(np.where(cost < 2.35, cost, 1.e3))
    return current[i[cost[i, j] < 2.35]]


def _lost_feet(body, xy, valid, pose, t, p):
    """Count central bodies outside a generous sprint envelope after the cut."""
    a = p-3
    old = _persistent(xy[a, valid[a]], xy[a-1, valid[a-1]])
    new = _persistent(xy[p, valid[p]], xy[p+1, valid[p+1]])
    if len(old) < 9 or len(new) < 3 or len(old)-len(new) < 3:
        return
    for k in (p, p+1):
        central = project(old, np.zeros(len(old)), pose[k])
        interior = ((central[:, 0] > 35.) & (central[:, 0] < 925.) &
                    (central[:, 1] > 60.) & (central[:, 1] < 460.))
        old = old[interior]
    if len(old) < 8:
        return

    # A single weak observation in the search circle vetoes a loss.
    def missing(k):
        q = xy[k, body[k, :, 3] > .28]
        return (cdist(old, q) > 1.15+9.9*(t[k]-t[a])).all(1)

    gone = missing(p)
    lasting = gone & missing(p+1)
    abrupt = gone & ~missing(p-1) if pose[p-1, 3] <= 1.65 else np.zeros_like(gone)
    return len(old), int(gone.sum()), int(lasting.sum()), int(abrupt.sum())


def _exited(image, strong, p, right):
    """A repeated optical point beyond the same goal line must disappear."""
    outer = (image[:, :, 0]-52.5)*(1 if right else -1)
    ok = (strong & (outer > 53.3) & (outer < 62.5) &
          (image[:, :, 1] > 0) & (image[:, :, 1] < 68.))
    rows, cols = np.nonzero(ok[p-4:p])
    points = image[p-4:p][rows, cols]
    if len(points) < 2:
        return False
    later = image[p:p+4][ok[p:p+4]]
    gone = (cdist(points, later) > 3.).all(1)
    pair = (cdist(points, points) < 3.8) & (abs(rows[:, None]-rows) == 1)
    return bool((gone[:, None] & gone & pair).any())


def _changed_hud(radar, count, p):
    """Independent displaced markers across the fade, irrespective of team."""
    def points(k):
        r = radar[k]
        return (r[r[:, 2:4].max(1) > 156, :2]-ORIGIN)*SCALE
    prior = _persistent(points(p-3), points(p-4))
    after = _persistent(points(p), points(p+1))
    if len(prior) < 8 or len(after) < 8 or count[p-2:p].min() > .78*len(prior):
        return False
    far = (cdist(prior, after) > 6.1).all(1)
    return int(far.sum()) >= max(4, .30*len(prior))


def _dissolve(track, obs, radar, group, seen, centre):
    first = int(seen[0])
    rows = np.arange(max(0, first-10), min(len(group), first+25))
    rows = rows[group[rows] == group[first]]
    if len(rows) < 12:
        return
    body = obs.bodies[rows]
    pose = track.pose(rows)
    t = track.time[rows]
    good = pose[:, 3] <= 1.65
    pixels = obs.ball[2::5][rows]
    image = ground(pixels[:, :, :2], pose[:, None])
    strong = ((pixels[:, :, 2] > .64) & (pixels[:, :, 0] > 16.) &
              (pixels[:, :, 0] < 944.) & (pixels[:, :, 1] > 44.) &
              (pixels[:, :, 1] < 495.) & good[:, None])
    located = strong & (_distance(image-centre) < 2.)
    held = located.any(1)
    if held.sum() < 5:
        return
    hud = radar[rows]
    count = (hud[:, :, 2:4].max(2) > 156).sum(1)
    feet = (body[:, :, 3] > .56).sum(1)
    xy = ground(body[:, :, :2], pose[:, None])
    valid = ((body[:, :, 3] > .56) & (xy[:, :, 0] > -1.6) &
             (xy[:, :, 0] < 106.6) & (xy[:, :, 1] > -1.6) &
             (xy[:, :, 1] < 69.6))
    start = int(np.searchsorted(rows, first))
    accepted = []
    for p in range(max(4, start-4), min(len(rows)-6, start+11)):
        a = p-3
        dt = np.diff(t[a-1:p+4])
        if (not good[a-1:a+1].all() or not good[p:p+2].all() or
                dt.min() < .11 or dt.max() > .24 or
                _distance(pose[p, :2]-pose[a, :2]) > 4.):
            continue
        overlap = (seen >= rows[p]-1) & (seen < rows[p]+14)
        hold = held[p:p+14]
        if (overlap.sum() < 4 or hold.sum() < 5 or not hold[:4].any() or
                held[max(0, p-8):p-2].sum() > 1):
            continue
        # At least three simultaneous observations in the two layers
        # must corroborate the placement.
        joint = np.isin(rows[p:p+14][hold], seen)
        if joint.sum() < 3 or (seen < rows[p]-4).sum() > 2:
            continue
        # Require repeated HUD evidence in the first second of the new view.
        if np.isin(rows[p:p+6], seen).sum() < 3:
            continue
        observed = _lost_feet(body, xy, valid, pose, t, p)
        if observed is None:
            continue
        central, gone, lasting, abrupt = observed
        if gone < max(5, .28*central) or lasting < 2:
            continue
        exit_seen = _exited(image, strong & (pixels[:, :, 2] > .78), p, centre[0] > 52.5)
        turned = _changed_hud(hud, count, p)
        drop = int(feet[p-1]-feet[p])
        if abrupt < 4 and not (exit_seen and drop >= 4 and not good[p-1]):
            continue
        # Without the exit or a visible HUD turnover, require a sustained
        # placement and simultaneous disappearance of most central feet.
        massive = (gone >= .60*central and lasting >= 4 and abrupt >= 6 and
                   drop >= 4 and hold.sum() >= 8)
        if not (exit_seen or turned or massive):
            continue
        if not exit_seen and (gone < .48*central or lasting < 3):
            continue
        clear = int(rows[p+1] if count[p] > 27 or feet[p] > feet[p+1]+2 else rows[p])
        interval = [int(rows[p-2]), int(rows[p]), clear]
        witness = (interval, observed, exit_seen, turned, int(hold.sum()),
                   seen[overlap].tolist(), rows[p:p+14][hold].tolist(), centre.tolist())
        accepted.append(((abrupt, lasting, gone, drop), witness))
    if accepted:
        return max(accepted, key=lambda x: x[0])[1]


def detect(track, obs, *, audit=None):
    if getattr(obs, "ball", None) is None:
        return []
    radar = trusted_radar(track, obs.radar)
    live = track.live & (obs.pts[2::5] != np.iinfo(np.int64).min)
    group = np.cumsum(track.boundaries | ~live | np.r_[False, ~live[:-1]])
    found = []
    for ticks, centre in _placements(radar, live, group):
        witness = _dissolve(track, obs, radar, group, ticks, centre)
        if witness is not None:
            found.append(witness)
    result = []
    ordered = sorted(found, key=lambda w: w[0])
    for i, witness in enumerate(ordered):
        interval = witness[0]
        if ((i and interval[0] <= ordered[i-1][0][2]+2) or
                (i+1 < len(ordered) and interval[2]+2 >= ordered[i+1][0][0])):
            continue
        result.append(interval)
        if audit is not None:
            audit.append(witness)
    return result
