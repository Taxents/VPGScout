"""Recognise perspectives the side-view camera cannot explain.

A keeper camera can show the same minimap as a broadcast camera. Fitting an
unrelated four-player subset occasionally produces a small residual. A tiny
number of such fits among many good opportunities is suspect, especially
when the fitted perspective contradicts the observed silhouette heights.
"""
from __future__ import annotations

import numpy as np

from .ball import ground
from .timeline import CAMERA_OK, ORIGIN, SCALE


def local_count(mask, radius=240):
    """Count evidence within 40 seconds on either side, with clipped edges."""
    counts = np.r_[0, np.cumsum(mask)]
    t = np.arange(len(mask))
    return counts[np.minimum(len(mask), t+1+radius)]-counts[np.maximum(0, t-radius)]


def physical_pairs(obs, camera, times):
    """Count isolated paired feet with plausible projected physical heights."""
    result = np.zeros(len(camera), np.int16)
    for begin in range(0, len(times), 128):
        t = times[begin:begin+128]
        bodies = obs.bodies[t]
        radar = obs.radar[t]
        dots = (radar[:, :, :2]-ORIGIN)*SCALE
        pose = camera[t, None]
        foot = ground(bodies[:, :, :2], pose)
        # Approximate upright height at this foot's depth. Bending players
        # and partial detections may be shorter, hence the broad interval.
        height = bodies[:, :, 2]*pose[:, :, 2]*SCALE[0]/(
            1.+pose[:, :, 4]*(bodies[:, :, 1]-270.))
        ok = ((bodies[:, :, 3] > .40) & (bodies[:, :, 1] > 55) &
              (height > 1.10) & (height < 2.30))
        visible = radar[:, :, 2:4].max(2) > 165
        d = ((dots[:, None, :, 0]-foot[:, :, None, 0])**2 +
             (dots[:, None, :, 1]-foot[:, :, None, 1])**2)
        close = (d < 1.6**2) & visible[:, None] & ok[:, :, None]
        # Two overlapping bodies cannot both claim the same symbol.
        clean = close & (close.sum(1) == 1)[:, None] & (close.sum(2) == 1)[:, :, None]
        result[t] = clean.sum((1, 2))
    return result


def _still_islands(track, obs, registered, enough, geometric):
    """Reject short accidental fits in a longer measured static viewpoint.

    Set-piece views can face the goal or look down the touchline. When both
    sensors continue to see many players but the view barely moves, a brief
    fit in an otherwise unregistrable shot needs independent support. Never
    look across a cut or reject a measured landmark or a strong foot match.
    """
    from .smoother import runs

    reject = np.zeros_like(registered)
    motion = getattr(obs, "motion", None)
    if motion is None:
        return reject
    short = [(a, b) for a, b in runs(registered) if b-a <= 4]
    if not short:
        return reject
    shot = np.cumsum(track.boundaries)
    still = (np.isfinite(motion).all(1) & (motion[:, 2] >= 3) & (motion[:, 3] <= 3.)
             & (np.linalg.norm(motion[:, :2], axis=1) < 2.5))
    candidates = []
    for a, b in short:
        if shot[a] != shot[b-1]:
            continue
        t = np.arange(max(0, a-18), min(len(shot), b+18))
        t = t[shot[t] == shot[a]]
        if registered[t].sum() != b-a or (geometric is not None and geometric[t].any()):
            continue
        measured = t[still[t] & enough[t]]
        if (len(measured) >= 16 and still[t].mean() >= .80
                and np.count_nonzero(measured < a) >= 3
                and np.count_nonzero(measured >= b) >= 3):
            candidates.append((a, b))
    if candidates:
        samples = np.concatenate([np.arange(a, b) for a, b in candidates])
        pairs = physical_pairs(obs, track.pose(), samples)
        for a, b in candidates:
            if np.max(pairs[a:b]) < 5:
                reject[a:b] = True
    return reject


def unsuitable(track, obs, geometric=None):
    """Abstain only after many opportunities and no strong optical support.

    Context can veto a fit but can never supply an origin or transfer a
    position through a cut. Independent field registration and even a single
    physically convincing seven-pair exposure protect a short valid shot.
    """
    live = track.live
    pose = track.camera
    registered = np.isfinite(pose).all(1) & live
    if not registered.any() or live.sum() < 90:
        return np.zeros_like(registered)
    enough = live & ((obs.radar[:, :, 2:4].max(2) > 165).sum(1) >= 7)
    enough &= (((obs.bodies[:, :, 3] > .40) & (obs.bodies[:, :, 1] > 55)).sum(1) >= 7)
    for a, b in track.meta.get("misregistered_hud", ()):
        enough[a:b] = False
    isolated = _still_islands(track, obs, registered, enough, geometric)
    high = enough & registered & (pose[:, 3] < 1.)
    total = local_count(enough)
    meagre = (total >= 90) & (local_count(high) < .28*total)
    if geometric is not None:
        meagre &= local_count(geometric) == 0
    suspect = meagre & registered
    if not suspect.any():
        return isolated
    at = np.flatnonzero(high & (local_count(suspect) > 0))
    pairs = physical_pairs(obs, track.pose(), at)
    return isolated | (suspect & (local_count(pairs >= 7) == 0))


def quarantine(track, obs, geometric=None):
    rejected = unsuitable(track, obs, geometric)
    track.flags[rejected] &= np.uint8(255-CAMERA_OK)
    track.camera[rejected] = np.nan
    if track.yaw is not None:
        track.yaw[rejected] = 0.
        if not track.yaw.any():
            track.yaw = None
    return rejected
