"""Veto unsafe ground interpretations when a measured flight is incomplete.

A genuine HUD footprint can cross a pitch marking, or briefly share a
location with a player's shoe, with the ball still overhead. No interpolated
height, invented position or possession state may leave this module.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE
from .ball_flight import _checks, _clock_and_pose, _seeds
from .ball_motion import _distance
from .timeline import AIR, CAMERA_OK, RADAR


def _painted(obs, c, rows, rays, valid):
    """Repeated pitch-locked pixels are not proof the ball landed there."""
    point = c.ray_world[rows, rays]
    near = ((_distance(point - [11., 34.]) < 3.) | (_distance(point - [94., 34.]) < 3.))
    offsets = np.array([-4, -3, -2, -1, 1, 2, 3, 4])
    t = rows[:, None] + offsets
    inside = (t >= 0) & (t < len(c.group))
    t = t.clip(0, len(c.group) - 1)
    possible = inside & valid[t] & (c.group[t] == c.group[rows, None])
    fixed = ((_distance(c.ray_world[t] - point[:, None, None]) < .66)
             & (c.confidence[t, :N_IMAGE] > .55) & possible[:, :, None])
    hits = fixed.any(2)
    pixels = obs.ball[5*t+2, :, :2]
    shift = _distance(pixels - obs.ball[5*rows+2, rays, :2][:, None, None])
    return (near & (hits.sum(1) >= 3) & hits[:, :4].any(1) & hits[:, 4:].any(1)
            & (fixed & (shift > 16.)).any((1, 2)))


def _line(xyz, at, a, b, clock):
    duration = clock[b] - clock[a]
    elapsed = at - clock[a]
    blended = xyz[a] + (xyz[b] - xyz[a]) * (elapsed / duration)[..., None]
    # Half the observed vertical acceleration for this camera clock.
    # This predicts a bearing for the veto only, never a stored height.
    blended[..., 2] += .5 * 7.65 * elapsed * (duration - elapsed)
    return blended


def _bracket(obs, c, seed, held, clock, valid, a, b):
    """Check a short run of HUD footprints between independent high flanks."""
    _, slot, xyz, weight, _ = seed
    t = np.arange(a, b + 1)
    dt = np.diff(clock[t])
    if (not valid[t].all() or c.group[a] != c.group[b]
            or (abs(dt - 1/6) > .055).any()):
        return
    travel = xyz[b, :2] - xyz[a, :2]
    length = _distance(travel)
    if not .85 * (b-a) < length < 35. * (clock[b] - clock[a]):
        return
    expected = _line(xyz, clock[t], a, b, clock)
    # The trajectory through the interruption must be supplied by the
    # dominant HUD channel itself, not chosen for its fit to a camera ray.
    hud = c.xy[t, N_IMAGE]
    primary = ((c.quality[t, N_IMAGE] > .63) & (c.conflict[t, 0] < .45)
               & (c.quality[t, N_IMAGE] > c.quality[t, N_IMAGE+1] + .05)
               & (_distance(hud - expected[:, :2]) < 1.45))
    steps = np.diff(hud, axis=0)
    if (not primary.all() or (_distance(steps) > 40. * dt).any()
            or (steps @ (travel / length) < .20).any()):
        return
    # Require at least one adjacent high witness outside the gap with a
    # consistent flight slope and lateral speed. No rebound or large turn.
    extra = np.array([a-1, b+1])
    extra = extra[(extra >= 0) & (extra < len(valid))]
    flank = ((weight[extra] > .44) & (slot[extra] == N_IMAGE)
             & (c.group[extra] == c.group[a]) & valid[extra])
    times = np.minimum(abs(clock[extra]-clock[a]), abs(clock[extra]-clock[b]))
    extra = extra[flank & (abs(times-1/6) <= .055)]
    if not len(extra):
        return
    predicted = _line(xyz, clock[extra], a, b, clock)
    agree = ((_distance(xyz[extra, :2] - predicted[:, :2]) < 1.6)
             & (abs(xyz[extra, 2] - predicted[:, 2]) < .82))
    # A second valid flank pointing into a bounce disqualifies the
    # whole bracket, even when the opposite arc fits the missing ray.
    if not agree.all():
        return

    # A true, separately observed ground bearing defeats the veto. A
    # stationary penalty spot crossing cannot vote on the ball's height.
    close = ((_distance(c.ray_world[t] - hud[:, None]) < 1.6)
             & (c.ray_q[t] > .42) & (c.confidence[t, :N_IMAGE] > .47))
    where, rays = np.nonzero(close)
    if len(where) and not _painted(obs, c, t[where], rays, valid).all():
        return
    # Validate the time law on the actual intermediate exposures. A longer
    # gap also needs a measured high interior bearing, despite any decoy.
    at, cameras, visible, pixels = held
    clip = np.sort(np.r_[t, extra[agree]])
    side = (clip[:, None] + [-1, 1]).clip(0, len(clock) - 1)
    interval = abs(at[clip] - clock[clip, None])
    within = valid[side] & (interval > .015) & (interval < .062)
    path = _line(xyz, at[clip], a, b, clock)
    matches, _ = _checks(path, cameras[clip], pixels[clip], within & visible[clip])
    interior = t[1:-1]
    measured = ((c.confidence[interior, :N_IMAGE] > .40) & (c.ray_q[interior] > .35)
                & (c.error[interior, 0] < 1.10)
                & (abs(c.height[interior, 0] - expected[1:-1, 2:3]) < .80))
    if not matches[clip <= a].any() or not matches[clip >= b].any():
        return
    if (len(where) or b-a > 2) and not measured.any():
        return
    return t


def _brackets(track, obs, c, valid):
    """Question contact only where the chosen footprint stays measured."""
    seed = _seeds(c, track)
    _, slot, xyz, weight, _ = seed
    anchors = np.flatnonzero(valid & (slot == N_IMAGE) & (weight > .48)
                             & (xyz[:, 2] > 1.55) & (xyz[:, 2] < 13.))
    a, b = anchors[:-1], anchors[1:]
    pairs = ((b-a >= 2) & (b-a <= 4) & (c.group[a] == c.group[b]))
    if not pairs.any():
        return
    held = _clock_and_pose(track, obs, c.group)
    clock = track.time
    for i, j in zip(a[pairs], b[pairs], strict=True):
        t = _bracket(obs, c, seed, held, clock, valid, i, j)
        if t is not None:
            yield t


def apply(track, obs, c, locked):
    """Preserve measured horizontal footprints. Never invent heights."""
    if (obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])
            or len(obs.pts) != 5 * len(track.pts)):
        return
    pose = track.pose()
    valid = (track.live & ~track.blocked & obs.live
             & ((track.flags & CAMERA_OK) != 0) & (pose[:, 3] < 1.7)
             & np.isfinite(pose).all(1) & (pose[:, 2] > 0)
             & (pose[:, 4] > 0) & (pose[:, 5] > 0)
             & (track.pts == obs.pts[2::5]))
    for first, _, clear in track.meta.get("formation_resets", ()):
        valid[max(0, first-1):clear+1] = False
    valid &= (track.pts != np.iinfo(np.int64).min) & ~obs.cut
    for rows in _brackets(track, obs, c, valid):
        direct = (~locked[rows] & (track.source[rows, 22] == RADAR) & ~np.isfinite(track.z[rows])
                  & (_distance(track.xy[rows, 22] - c.xy[rows, N_IMAGE]) < .20))
        # This is a genuine footprint, so its horizontal position can
        # connect a pass. The measured high flanks disprove ground
        # control here without resolving a per-exposure height.
        track.flags[rows[direct]] |= AIR
