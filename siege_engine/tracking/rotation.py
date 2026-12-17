"""Sparse per-tick rotation for optically verified panning broadcasts.

The six persisted camera fields retain their original meaning. During
projection the two optional tangent coefficients account for anisotropic
pitch calibration, including the inverse mapping used by flight checks.
"""
from __future__ import annotations

import numpy as np


RADIANS = 1_000_000
LIMIT = 240_000


def validate(yaw, camera, valid):
    if yaw is None:
        return
    if (not isinstance(yaw, np.ndarray) or yaw.shape != (len(camera),) or
            not np.issubdtype(yaw.dtype, np.floating) or not np.isfinite(yaw).all() or
            np.any(abs(yaw) > LIMIT/RADIANS)):
        raise ValueError("Invalid camera rotation")
    present = yaw != 0
    if (np.any(present & ~valid) or np.any(camera[present, 2] <= 0.) or
            np.any(camera[present, 4:6] <= 0.)):
        raise ValueError("Rotation without a live, calibrated camera")


def encode(yaw):
    """Integer microradians on the same zero-based clock as the camera."""
    units = np.rint(yaw.astype(float)*RADIANS).astype("<i4")
    t = np.flatnonzero(units)
    return np.column_stack((t, units[t])).astype("<i4")


def decode(rows, n):
    if (rows.dtype != np.dtype("<i4") or rows.ndim != 2 or rows.shape[1] != 2 or
            not 0 < len(rows) <= n):
        raise ValueError("Invalid sparse camera rotation")
    t, value = rows.T
    if (t[0] < 0 or t[-1] >= n or np.any(t[1:] <= t[:-1]) or
            np.any(value == 0) or np.any(value > LIMIT) or np.any(value < -LIMIT)):
        raise ValueError("Invalid sparse camera rotation values")
    yaw = np.zeros(n, np.float32)
    yaw[t] = value.astype(float)/RADIANS
    return yaw


def expand(track, camera, ticks=None, *, calibrated=True):
    """Add the two directional tangents to a scalar or vector of poses."""
    if track.yaw is None:
        return camera
    angles = track.yaw if ticks is None else track.yaw[ticks]
    tangent = np.tan(angles)
    values = np.empty((*camera.shape[:-1], 8), dtype=camera.dtype)
    values[..., :6] = camera
    values[..., 6:] = tangent[..., None]
    rows = track.meta.get("pitch_metric")
    if calibrated and rows:
        from .pitch import coefficients
        axes = coefficients(len(track.pts), rows)
        if ticks is not None:
            axes = axes[ticks]
        ratio = axes[..., 0]/axes[..., 1]
        values[..., 6] *= ratio
        values[..., 7] /= ratio
    return values


def rotate(delta, pose, *, inverse=False):
    """Rotate a ground-plane camera offset, optionally undoing the rotation."""
    if pose.shape[-1] == 6:
        return delta
    if pose.shape[-1] != 8:
        raise ValueError("Invalid camera columns")
    a, b = pose[..., 6], pose[..., 7]
    cosine = 1./np.sqrt(1.+a*b)
    dx, dy = delta[..., 0], delta[..., 1]
    if inverse:
        return np.stack((cosine*(dx+a*dy), cosine*(dy-b*dx)), axis=-1)
    return np.stack((cosine*(dx-a*dy), cosine*(dy+b*dx)), axis=-1)
