"""Confirm rising and descending ball measurements beside an observed flight.

The camera's intersection with the ground can be moving in the opposite
direction to a rising ball. Test the actual selected HUD location and ray
at each centre. The interval between those centres must also contain the
motion in image space, in the right order and away from the flat projection.
"""
from __future__ import annotations

import numpy as np

from .ball import BALL_BIT, N_IMAGE, ground
from .ball_fast import _verify
from .ball_motion import _distance
from .ball_segments import _ordered
from .smoother import commit, runs
from .timeline import AIR, CAMERA_OK, ESTIMATE, RADAR


def _pairs(track, obs, c, t):
    """Select a single depth pair, retaining independent ground alternatives as vetoes."""
    confidence = c.confidence[t, None, :N_IMAGE]
    radar = c.quality[t, N_IMAGE:, None]
    error = c.error[t]
    z = c.height[t]
    measured = obs.ball[5*t+2, :, 2]
    usable = ((measured[:, None] >= .60) & (confidence > .60) & (c.ray_q[t, None] > .40)
              & (c.frozen[t, None] < 4) & (c.conflict[t, :, None] < .42)
              & (radar >= .64) & (z > .72) & (z < 14.5) & (error < 1.65))
    scores = np.where(usable, confidence*radar*np.exp(-.5*(error/1.25)**2), 0.)
    pick = scores.reshape(len(t), -1).argmax(1)
    peak, slot = pick%N_IMAGE, pick//N_IMAGE
    ix = np.arange(len(t)), slot, peak
    heights = z[ix]
    quality = scores[ix]
    xy = c.xy[t, N_IMAGE+slot]
    other = ((abs(z-heights[:, None, None]) > .95)
             | (_distance(c.xy[t, N_IMAGE:]-xy[:, None])[:, :, None] > 1.65))
    rival = np.where(other, scores, 0.).max((1, 2))
    flat = ((c.quality[t, :N_IMAGE] >= .58)
            & (_distance(c.xy[t, :N_IMAGE]-xy[:, None]) < 1.5)).any(1)
    likely = (quality > .24) & (rival < .68*quality) & ~flat
    # In a crowded reception a white boot or an overhead marker can make
    # a low false height. Only a higher independent arc can settle it.
    bodies = obs.bodies[t, :, :4]
    feet = ground(bodies[:, :, :2], track.pose(t)[:, None])
    close = ((_distance(feet-xy[:, None]) < 1.6) & (bodies[..., 3] > .45)
             & (bodies[..., 2] > 13.)).any(1)
    return likely, peak, slot+N_IMAGE, heights, xy, close


def _kinematics(time, xy, z, pixels):
    """Small HUD quantization is expected, but a reversal or jump is not."""
    dt = np.diff(time, axis=1)
    safe = np.maximum(dt, .001)
    displacement = np.diff(xy, axis=1)
    speed = _distance(displacement)/safe
    velocity = displacement/safe[..., None]
    turn = _distance(np.diff(velocity, axis=1))
    rise = np.diff(z, axis=1)/safe
    angular = _distance(np.diff(pixels, axis=1))
    forward = (displacement[:, :-1]*displacement[:, 1:]).sum(2)
    span = _distance(displacement)
    return (((dt >= .11) & (dt <= .24)).all(1) & (angular.min(1) > 3.)
            & (speed.min(1) >= 3.6) & (speed.max(1) <= 39.)
            & (forward > .55*span[:, :-1]*span[:, 1:]).all(1) & (turn.max(1) < 16.8)
            & (np.abs(rise).max(1) <= 14.) & (np.diff(rise, axis=1).max(1) <= 4.1)
            & (np.diff(rise, axis=1).min(1) >= -10.)
            & (z.max(1) >= 1.65))


def proposals(track, obs, c, flight):
    """Require two simultaneous measured anchors for every added elevation."""
    if (obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])
            or len(obs.pts) != len(track.pts)*5):
        return
    supported = track.supported[:, 22]
    known = supported & np.isfinite(track.z) & (track.z > .8) & ((track.flags & AIR) != 0)
    for slot, begin, end, _, _, method in track.repairs:
        if slot == 22 and method == 12:
            known[begin:end] = False
    if known.sum() < 2:
        return
    exposed = (~track.blocked & obs.live & ((track.flags & CAMERA_OK) != 0)
               & (track.camera[:, 3] < 1.7)
               & (track.pts == obs.pts[2::5]) & ~flight.radar_veto)
    for begin, _, clear in track.meta.get("formation_resets", ()):
        exposed[max(0, begin-1):clear+1] = False
    # At most three new points can precede or follow two known anchors.
    rows = np.flatnonzero(known)
    neighbourhood = np.unique(np.clip(rows[:, None]+np.arange(-3, 4), 0, len(known)-1))
    t = neighbourhood[exposed[neighbourhood]]
    if len(t) < 3:
        return
    clear, peak, slot, z, point, close = _pairs(track, obs, c, t)
    delta = _distance(track.xy[t, 22]-point)
    # Reconstruct the original anchor to the precision of the stored
    # coordinates. Loose height tolerance can admit shifted bearings.
    fixed = (flight.slot[t] == slot) & (flight.ray[t] == peak) & (abs(flight.z[t]-z) < .011)
    anchors = (known[t] & (delta < .003) & (abs(z-track.z[t]) < .011)
               & ((track.source[t, 22] == RADAR) | fixed))
    old = ((track.source[t, 22] == ESTIMATE) & track.ball_disputed[t] & (delta < .003)
           & ~np.isfinite(track.z[t]) & ((track.flags[t] & AIR) == 0))
    # A previous camera or height choice cannot be changed by this pass.
    new = (old | ~supported[t]) & (z >= 1.15) & (~close | (z >= 1.9))
    # Do not let a different selected bearing or footprint, even a
    # virtual one, grant new support to this branch.
    compatible = (((flight.slot[t] < 0) | fixed)
                  & (~np.isfinite(flight.xy[t, 0]) | (_distance(flight.xy[t]-point) < 1.65)))
    eligible = clear & compatible & (anchors | new)
    if not (new & eligible).any():
        return
    seconds = track.time
    # Check the earlier path outside either end as well. A crossing
    # trajectory cannot suddenly appear during a short measurement gap.
    known_rows = np.flatnonzero(supported)
    at = np.searchsorted(known_rows, t)
    for position in (at-1, at+supported[t]):
        near = known_rows[np.clip(position, 0, len(known_rows)-1)]
        adjacent = (abs(near-t) <= 3) & (c.group[t] == c.group[near])
        elapsed = abs(seconds[t]-seconds[near])
        fast = _distance(track.xy[near, 22]-point) > .6+40.*elapsed
        eligible &= ~(new & adjacent & fast)
    indices = np.flatnonzero(eligible)
    for length in (5, 4, 3):
        start = np.flatnonzero(t[indices[length-1:]]-t[indices[:1-length]] == length-1)
        if not len(start):
            continue
        ix = indices[start[:, None]+np.arange(length)]
        keep = ((c.group[t[ix[:, 0]]] == c.group[t[ix[:, -1]]])
                & (anchors[ix].sum(1) >= 2) & new[ix].any(1))
        ix = ix[keep]
        if not len(ix):
            continue
        pixels = obs.ball[5*t[ix]+2, peak[ix], :2]
        ix = ix[_kinematics(seconds[t[ix]], point[ix], z[ix], pixels)]
        if not len(ix):
            continue
        for seq in ix[_verify(track, obs, c, t[ix], peak[ix], slot[ix])]:
            if _ordered(track, obs, t[seq], peak[seq]):
                yield t[seq], new[seq], point[seq], z[seq]


def recover(track, obs, c, flight):
    """Keep earlier XY, source, uncertainty and provenance intact."""
    solved = np.isfinite(track.z).copy()
    existing = track.supported[:, 22]
    for stamps, add, xy, z in proposals(track, obs, c, flight):
        old = stamps[add & existing[stamps] & ~solved[stamps]]
        if len(old):
            take = np.searchsorted(stamps, old)
            track.z[old] = z[take]
            track.flags[old] |= AIR
            solved[old] = True
        missing = add & ~existing[stamps] & ~solved[stamps]
        for lo, hi in runs(missing):
            a, b = int(stamps[lo]), int(stamps[hi-1])+1
            if commit(track, 22, a, b, xy[lo:hi], 2.6, stamps[0], stamps[-1], 12):
                track.disputes[a:b] |= BALL_BIT
                track.z[a:b] = z[lo:hi]
                track.flags[a:b] |= AIR
                solved[a:b] = True
