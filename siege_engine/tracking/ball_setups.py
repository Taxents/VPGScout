"""Cross-check stationary placements after a measured formation reset.

An abrupt change in both HUD formation and on-screen bodies identifies the
transition independently of the ball. It cannot provide a position. Only
admit repeated, spatially stable measurements with a corroborated departure.
Direct observations and existing corrections remain immutable.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, ground, in_bounds
from .ball_restarts import Setup, _distance, _edge_rows, _exit
from .timeline import CUT


def _cluster(group, quality, xy, anchor, clear, corner):
    """Retain one reliable peak per exposure near a repeated field landmark."""
    radius = np.array([3.55, 1.95]) if corner else np.array([1.45, 1.45])
    ok = (abs(xy-anchor) <= radius).all(2) & (quality >= .84)
    peak = np.where(ok, quality, 0).argmax(1)
    ticks = np.flatnonzero(ok.any(1))
    if len(ticks) < 9 or ticks[0] > 4:
        return
    # Longer disappearances divide unrelated sequences. Within the window
    # only short holes bracketed by the same measured position are fillable.
    breaks = (np.diff(ticks) > 7) | (np.diff(group[ticks]) != 0)
    ticks = ticks[:np.flatnonzero(breaks)[0]+1] if breaks.any() else ticks
    if len(ticks) < max(9, .55*(ticks[-1]-ticks[0]+1)):
        return
    points = xy[ticks, peak[ticks]]
    centre = np.median(points, axis=0)
    if (np.max(np.std(points, axis=0)) > .74 or _distance(points-centre).max() > 1.55
            or np.median(quality[ticks, peak[ticks]]) < .90 or not in_bounds(centre)):
        return
    return ticks+clear, centre


def _contrary(c, ticks, centre):
    """Sustained agreement on a different ball precludes a stationary hold."""
    camera = c.xy[ticks, :N_IMAGE]
    radar = c.xy[ticks, N_IMAGE:]
    agree = (_distance(camera[:, :, None]-radar[:, None]) < 1.45)
    agree &= c.quality[ticks, :N_IMAGE, None] > .62
    agree &= ((c.quality[ticks, None, N_IMAGE:] > .71)
              & (_distance(radar-centre)[:, None] > 5.))
    return np.count_nonzero(agree.any((1, 2))) >= 3


def _outbound(c, track, b, centre, side):
    """Three measured HUD locations identify the start of an inward kick.

    A fourth confirmation is needed from another sensor. A one-tick
    projection back from the measured flight has to land by the held icon.
    """
    for first in range(b+1, min(len(c.group)-2, b+4)):
        rows = np.arange(first, first+3)
        if c.group[rows[-1]] != c.group[b]:
            break
        q = c.quality[rows, N_IMAGE:]
        eligible = (q >= .77) & (c.conflict[rows] < .43)
        index = np.where(eligible, q, 0).argmax(1)
        if not eligible.any(1).all():
            continue
        p = c.xy[rows, index+N_IMAGE]
        step = np.diff(p, axis=0)
        if (np.min(-side*step[:, 1]) < .7 or np.min(_distance(step)) < 1.2
                or np.max(_distance(step)) > 6.7 or _distance(step[1]-step[0]) > 1.7):
            continue
        duration = np.diff(track.time[rows])
        if (np.min(duration) < .09 or np.max(duration) > .25
                or (_distance(step)/duration).max() > 43.):
            continue
        velocity = (p[2]-p[0])/duration.sum()
        start = p[0]-velocity*(track.time[first]-track.time[first-1])
        if (_distance(start-centre) > 2.25 or not in_bounds(start)
                or abs(start[1]-(68 if side > 0 else 0)) > 1.55):
            continue
        h = c.height[rows, index]
        witness = ((c.error[rows, index] < 1.45) & (h >= -.5) & (h < 13.)
                   & (c.ray_q[rows] > .46) & (track.camera[rows, 3, None] < 1.8))
        if witness.any(1).sum() >= 2:
            return rows[-1], start


def _optical_departure(c, track, b, centre, side):
    """Camera first, then a later HUD arrival when the early glyph is hidden."""
    for first in range(b+1, min(b+7, len(c.group)-3)):
        rows = np.arange(first, first+3)
        if c.group[rows[-1]] != c.group[b]:
            break
        q = c.ray_q[rows]
        near = (_distance(c.ray_world[rows]-centre) < np.array([4.3, 8.5, 15.])[:, None])
        ok = (q > .63) & near & (track.camera[rows, 3, None] < 1.6)
        if not ok.any(1).all():
            continue
        index = np.where(ok, q, 0).argmax(1)
        p = c.ray_world[rows, index]
        step = np.diff(p, axis=0)
        if (np.min(-side*step[:, 1]) < 1.2 or np.max(_distance(step)) > 7.0
                or _distance(step[1]-step[0]) > 2.2 or -side*(p[-1, 1]-centre[1]) < 4.):
            continue
        for k in range(first+2, min(first+7, len(c.group)-1)):
            if c.group[k+1] != c.group[b]:
                break
            radar = c.xy[k:k+2, N_IMAGE:]-centre
            ok = ((c.quality[k:k+2, N_IMAGE:] > .78) & (c.conflict[k:k+2] < .43)
                  & (-side*radar[:, :, 1] > 5.)
                  & (_distance(radar) <= 6.7*np.arange(k-b, k-b+2)[:, None]))
            diff = radar[1, None]-radar[0, :, None]
            if ((ok[0, :, None] & ok[1, None]) & (-side*diff[:, :, 1] > 1.)
                    & (_distance(diff) < 6.7)).any():
                return k+1


def _corner(track, obs, c, ticks, centre, anchor, direct):
    players = track.xy[ticks, :22]
    box = players[:, :, 0] < 23. if anchor[0] < 52.5 else players[:, :, 0] > 82.
    sides = (box & direct[ticks]).reshape(len(ticks), 2, 11).sum(2)
    if ((sides.min(1) >= 3) & (sides.sum(1) >= 9)).sum() < .65*len(ticks):
        return
    b = int(ticks[-1])
    side = 1 if anchor[1] > 34 else -1
    departure = _outbound(c, track, b, centre, side)
    if departure is not None:
        return departure
    # At the far touchline, the ball glyph can move laterally to clear
    # another glyph while the on-screen launch stays at the corner. Use
    # the observed camera x and the measured HUD y, never a fixed corner.
    camera = c.ray_world[ticks]
    seen = ((abs(camera[:, :, 0]-anchor[0]) < 1.6)
            & (abs(camera[:, :, 1]-anchor[1]) < 4.7)
            & (c.confidence[ticks, :N_IMAGE] > .70)
            & (track.camera[ticks, 3, None] < 1.65))
    where = np.flatnonzero(seen.any(1))
    if len(where) < max(7, .65*len(ticks)) or where[-1] < len(ticks)-3:
        return
    j = np.where(seen, c.confidence[ticks, :N_IMAGE], 0).argmax(1)
    x = camera[where, j[where], 0]
    origin = np.array([np.median(x), centre[1]])
    if np.std(x) > .53 or abs(origin[0]-centre[0]) > 2.8:
        return
    # A bright corner flag can stay in view. Require a separate measured
    # body at the setup, including near the observed optical departure.
    bodies = obs.bodies[ticks]
    feet = ground(bodies[:, :, :2], track.pose(ticks)[..., None, :])
    close = ((_distance(feet-origin) < 4.65) & (bodies[:, :, 3] >= .38)
             & (bodies[:, :, 2] >= 13.) & (track.camera[ticks, 3, None] < 1.65))
    if close.any(1).sum() < max(4, .30*len(ticks)) or not close[-5:].any():
        return
    exit_at = _optical_departure(c, track, b, origin, side)
    if exit_at is not None:
        return exit_at, origin


def _placed_kick(track, c, b, centre):
    """Check a measured kick when the glyph is delayed by one observation."""
    sign = 1 if centre[0] < 52.5 else -1
    for first in range(b+1, min(b+4, len(c.group)-2)):
        if c.group[first+2] != c.group[b]:
            break
        rows = np.arange(first, first+3)
        seen = ((c.confidence[rows, :N_IMAGE] >= .83) & (c.ray_q[rows] > .48)
                & (track.camera[rows, 3, None] < 1.6))
        # One detected moving camera point on either side of an intervening
        # HUD measurement. Neither a fixed pitch mark nor a second reading of
        # the same glyph constitutes an independent departure.
        delta = c.ray_world[rows]-centre
        d = _distance(delta)
        seen &= sign*delta[:, :, 0] > .55
        near = seen[0] & (d[0] > 1.) & (d[0] < 5.5)
        far = seen[2] & (d[2] > 6.) & (d[2] < 21.)
        k = first+1
        radar = c.xy[k, N_IMAGE:]-centre
        r = _distance(radar)
        valid = ((c.quality[k, N_IMAGE:] > .82) & (c.conflict[k] < .42)
                 & (sign*radar[:, 0] > 2.5) & (r < 12.))
        for j in np.flatnonzero(valid):
            axis = radar[j]/r[j]
            if ((near & (delta[0] @ axis > .52*d[0]) & (_distance(delta[0]-radar[j]) < 6.7)).any()
                    and (far & (delta[2] @ axis > .70*d[2]) & (sign*delta[2, :, 0]
                          > sign*radar[j, 0]+.75)).any()):
                return first+2


def _placement(track, c, ticks, centre, direct):
    """Repeated spot, separated run-up, directly observed approach and kick."""
    near = ((_distance(c.ray_world[ticks]-centre) < 1.6)
            & (c.confidence[ticks, :N_IMAGE] > .6)
            & (track.camera[ticks, 3, None] < 1.65))
    if near.any(1).sum() < max(5, .20*len(ticks)):
        return
    b = int(ticks[-1])
    end = _exit(c, b, centre) or _placed_kick(track, c, b, centre)
    if end is None:
        return
    before = np.where(direct[ticks], _distance(track.xy[ticks, :22]-centre), np.inf)
    after = np.where(direct[b-2:end+1], _distance(track.xy[b-2:end+1, :22]-centre), np.inf)
    if (np.median(before.min(1)) < 2.1 or not np.any(
            ((before < 7.).sum(0) >= .55*len(ticks)) & (after.min(0) < 1.65))):
        return
    return end, centre


def resets(track, obs, c):
    boundaries = track.meta.get("formation_resets", ())
    if not boundaries:
        return
    direct = track.direct[:, :22] & ((track.disputes[:, None] &
                                      (1 << np.arange(22, dtype=np.uint32))) == 0)
    outer = _edge_rows(track, obs)
    for _, pivot, clear in boundaries:
        if not (0 <= pivot <= clear < len(c.group) and (track.flags[pivot] & CUT)
                and c.group[pivot] == c.group[clear] and not track.blocked[clear]):
            continue
        t = np.arange(clear, min(clear+97, len(c.group)))
        t = t[c.group[t] == c.group[clear]]
        if len(t) < 12:
            continue
        xy = c.xy[t, N_IMAGE:]
        q = np.where(c.conflict[t] < .42, c.quality[t, N_IMAGE:], 0)
        if outer is not None:
            xy = np.concatenate((xy, outer[0][t, None]), axis=1)
            q = np.column_stack((q, outer[1][t]))
        for x, y in ((0., 0.), (0., 68.), (105., 0.), (105., 68.),
                     (5.5, 24.84), (5.5, 43.16), (99.5, 24.84), (99.5, 43.16)):
            corner = y in (0., 68.)
            anchor = np.array([x, y])
            found = _cluster(c.group[t], q, xy, anchor, clear, corner)
            if found is None:
                continue
            ticks, centre = found
            if _contrary(c, ticks, centre):
                continue
            result = (_corner(track, obs, c, ticks, centre, anchor, direct) if corner
                      else _placement(track, c, ticks, centre, direct))
            if result is None:
                continue
            departure, position = result
            parts = np.split(ticks, np.flatnonzero(np.diff(ticks) > 3)+1) if corner else [ticks]
            for part in parts:
                if len(part) >= 4:
                    a, b = int(part[0]), int(part[-1])
                    held = np.broadcast_to(position, (b-a+1, 2)).copy()
                    yield Setup(a, b, held, "edge_setup" if corner else "placement", int(departure),
                                2.4 if corner else 1.6)
            break
