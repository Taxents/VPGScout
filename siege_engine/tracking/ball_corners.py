"""Cross-check a measured corner hold against the actual outward flight.

Some displays suppress the ordinary ball channel for an entire set piece.
The secondary yellow cross can still be resolved over individual exposures.
An apparent line-of-sight trajectory establishes departure only. It never
supplies a horizontal location, height, kick label or actor.
"""
from __future__ import annotations

import numpy as np

from ..vision.ball_cross import strength
from .ball import N_IMAGE, ground, in_bounds, lift
from .ball_chroma import _competing_flight, _exposure_times
from .ball_motion import _distance
from .ball_placements import Placement, _clock
from .ball_segments import _ordered
from .ball_setups import _contrary, _outbound
from .timeline import AIR, CAMERA_OK, ORIGIN, SCALE


def _stationary(track, obs, c, cr):
    """Require a compact, stable site with clear and unoccluded sightings."""
    x, y = cr.xy.T
    valid = (cr.visible & (cr.motion > .22) & in_bounds(cr.xy)
             & (abs(x-52.5) > 50.) & (abs(y-34.) > 32.))
    t = np.flatnonzero(valid)
    if len(t) < 9:
        return
    split = ((np.diff(t) > 7) | (np.diff(c.group[t]) != 0)
             | (_distance(np.diff(cr.xy[t], axis=0)) > 1.65))
    for hold in np.split(t, np.flatnonzero(split)+1):
        if len(hold) < 9 or hold[-1]-hold[0] > 94:
            continue
        centre = np.median(cr.xy[hold], axis=0)
        if (_distance(cr.xy[hold]-centre).max() > 1.45
                or np.std(cr.xy[hold], axis=0).max() > .58
                or (cr.separated[hold] & ~cr.marker[hold]).sum() < 5
                or np.median(cr.motion[hold]) < .28):
            continue
        rows = np.arange(hold[0], hold[-1]+1)
        if (not cr.visible[hold].all() or track.blocked[rows].any()
                or (cr.visible[rows].sum() < .90*len(rows))):
            continue
        # The strongest yellow object elsewhere on the field might be a
        # team pointer. Only accept this actual site when it remains visible
        # at the central presentation and on both sides of that exposure.
        bank = obs.cross_ball[5*rows[:, None]+np.arange(5)]
        q = strength(bank.reshape(-1, 6, 6)).reshape(len(rows), 5, 6)
        pts = obs.pts[5*rows[:, None]+np.arange(5)]
        _, timed = _exposure_times(pts.reshape(-1), obs.meta["timebase"])
        q *= timed[:, :, None]
        xy = (bank[..., :2]-ORIGIN)*SCALE
        distance = _distance(xy-centre)
        scores = np.where(distance < 1.1, q, 0.)
        winner = scores.argmax(2)
        pick = np.arange(len(rows)), 2, winner[:, 2]
        here = xy[pick]
        close = (_distance(xy-here[:, None, None]) < 1.05) & (scores > .16)
        hits = close.any(2)
        measured = cr.visible[rows] & (scores[pick] > .20) & (hits.sum(1) >= 4) & in_bounds(here)
        seen = rows[measured]
        if (len(seen) < max(10, .72*len(rows)) or np.diff(seen).max() > 5
                or seen[-1] != rows[-1]):
            continue
        yield seen, centre, here[measured]


def _crowded(track, obs, rows, centre):
    """Verify players from both sides in the box and a nearby measured boot."""
    pose = track.pose(rows)
    valid = ((track.flags[rows] & CAMERA_OK) != 0) & (pose[:, 3] < 1.65)
    if valid.sum() < .90*len(rows) or np.ptp(pose[valid, :2], axis=0).max() > 3.:
        return
    xy = track.xy[rows, :22]
    inside = xy[:, :, 0] < 21. if centre[0] < 52.5 else xy[:, :, 0] > 84.
    inside &= (xy[:, :, 1] > 11.) & (xy[:, :, 1] < 57.)
    occupied = (inside & track.direct[rows, :22]).reshape(len(rows), 2, 11).sum(2)
    if ((occupied.min(1) >= 3) & (occupied.sum(1) >= 9)).sum() < .65*len(rows):
        return
    body = obs.bodies[rows]
    feet = ground(body[:, :, :2], pose[:, None])
    close = ((_distance(feet-centre) < 3.55) & valid[:, None] & (body[:, :, 3] > .29)
             & (body[:, :, 2] >= 13.) & (abs(feet[:, :, 1]-centre[1]) < 2.4))
    sightings = close.any(1)
    if (sightings.sum() >= max(5, .40*len(rows)) and sightings[-5:].any()
            and ((body[:, :, 3] >= .39) & close).any(1).sum() >= 3):
        return int(sightings.sum())


def _rollout(track, obs, c, last, centre, side):
    """Require continuous bearings, inward progress and separate 30 Hz checks."""
    clock = track.time
    for first in (last+1, last+2):
        rows = np.arange(first, first+8)
        if rows[-1] >= len(clock) or c.group[rows[-1]] != c.group[last]:
            break
        if (not (track.flags[rows] & CAMERA_OK).all()
                or (track.camera[rows, 3] >= 1.65).any()
                or not _clock(track, obs, np.arange(last, rows[-1]+1))):
            continue
        p = c.ray_world[rows]
        strength = c.confidence[rows, :N_IMAGE]
        valid = ((strength >= .46) & (c.ray_q[rows] >= .28) & (c.frozen[rows] < 4)
                 & in_bounds(p))
        if not valid.any(1).all():
            continue
        dt = np.diff(clock[first-1:rows[-1]+1])
        offset = p[0]-centre
        eligible = (valid[0] & (abs(offset[:, 0]) < 4.65)
                    & (-side*offset[:, 1] > 2.25) & (_distance(offset) < 10.5))
        paths = [[j] for j in np.flatnonzero(eligible)]
        for r in range(1, len(rows)):
            extensions = []
            for path in paths:
                u = p[r-1, path[-1]]
                v = (p[r]-u)/dt[r]
                speed = _distance(v)
                ok = valid[r] & (speed > 5.) & (speed < 64.) & (-side*v[:, 1] > 3.)
                if r == 1:
                    ok &= _distance(u-v*dt[0]-centre) < 2.55
                else:
                    previous = (u-p[r-2, path[-2]])/dt[r-1]
                    ok &= (_distance(v-previous) < 15.) & (v@previous > .76*speed*_distance(previous))
                extensions.extend([*path, j] for j in np.flatnonzero(ok))
            if not extensions or len(extensions) > 8:
                paths = []
                break
            paths = extensions
        good = []
        direct = track.direct[rows, 22] & ~track.ball_disputed[rows]
        for path in paths:
            ray = np.asarray(path)
            if np.mean(strength[np.arange(len(rows)), ray]) < .72:
                continue
            # Rapid rising motion can exceed the ball reader's range on
            # early phases. Require two complete measured intervals later.
            if not any(_ordered(track, obs, rows[k:k+3], ray[k:k+3]) for k in range(6)):
                continue
            floor = p[np.arange(len(rows)), ray]
            if direct.any():
                stamps = rows[direct]
                h, error = lift(floor[direct], track.pose(stamps), track.xy[stamps, 22])
                if ((h < -1.) | (h > 14.) | (error > 1.8)).any():
                    continue
            good.append(floor)
        if good:
            if len(good) > 1 and _distance(np.stack(good[1:])-good[0]).max() > 2.:
                return
            return int(rows[-1]), "optical"


def find(track, obs, c, cr, flight):
    if (cr is None or obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])):
        return
    for seen, centre, points in _stationary(track, obs, c, cr):
        first, last = int(seen[0]), int(seen[-1])
        rows = np.arange(first, last+1)
        if (last+4 >= len(track.pts) or not track.live[rows].all()
                or track.blocked[rows].any() or (track.flags[rows] & AIR).any()
                or (flight.slot[rows] >= 0).any() or flight.depth_gap[rows].any()
                or flight.radar_veto[rows].any() or _contrary(c, rows, centre)
                or _competing_flight(c, rows, centre) or not _clock(track, obs, rows)):
            continue
        supported = rows[track.supported[rows, 22]]
        if (len(supported) == len(rows)
                or (_distance(track.xy[supported, 22]-centre) > 2.15).any()):
            continue
        witness = _crowded(track, obs, rows, centre)
        if witness is None:
            continue
        side = 1 if centre[1] > 34. else -1
        paired = _outbound(c, track, last, centre, side)
        departure = ((int(paired[0]), "paired") if paired is not None
                     else _rollout(track, obs, c, last, centre, side))
        if departure is None:
            continue
        end, method = departure
        area = np.arange(first, end+1)
        if (not track.live[area].all() or not obs.live[area].all() or track.blocked[area].any()
                or not _clock(track, obs, area)
                or any(a <= end and b > first for a, b in track.meta.get("misregistered_hud", ()))
                or any(a <= end and b > first for a, _, b in track.meta.get("formation_resets", ()))):
            continue
        after = np.arange(last+2, end+1)
        site = cr.visible[after] & (cr.motion[after] > .22) & (_distance(cr.xy[after]-centre) < 1.2)
        if site.any():
            continue
        yield Placement(first, last, end, centre, seen, points, "corner", method, witness)
