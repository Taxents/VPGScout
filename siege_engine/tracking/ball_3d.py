"""3D Parabolic Flight & Physics-Constrained Ball Trajectory Smoother (Phase 4).

Bridges short unobserved ball-flight gaps (<= 3.0s) during lofted passes, crosses,
corners, and shots using physically bounded trajectory interpolation (`v <= 38 m/s`,
parabolic vertical loft `z(t) = v_z0*t - 0.5*g*t^2`) while strictly respecting live-play
boundaries and marking every reconstructed tick explicitly.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


GRAVITY_MPS2 = 9.81
MAX_BALL_SPEED_MPS = 38.0


@dataclass(frozen=True)
class SmoothedBall3D:
    xy: np.ndarray              # (T, 2) float32 pitch meters
    z: np.ndarray               # (T,) float32 estimated height above turf in meters
    reconstructed: np.ndarray   # (T,) bool True where gap was physics-bridged
    gaps_bridged: int
    ticks_bridged: int


def smooth_ball_trajectory_3d(
    ball_xy: np.ndarray,
    live: np.ndarray,
    *,
    fps: float = 6.0,
    max_gap_ticks: int = 18,
) -> SmoothedBall3D:
    """Bridge short unobserved ball-flight gaps with bounded 3D parabolic physics."""
    xy = np.asarray(ball_xy, dtype=np.float32).copy()
    live_mask = np.asarray(live, dtype=bool)
    n = len(xy)
    z = np.zeros(n, dtype=np.float32)
    recon = np.zeros(n, dtype=bool)
    gaps_bridged = 0
    ticks_bridged = 0

    if n < 4:
        return SmoothedBall3D(xy, z, recon, 0, 0)

    obs = live_mask & np.isfinite(xy[:, 0]) & np.isfinite(xy[:, 1])
    obs_idx = np.flatnonzero(obs)
    if len(obs_idx) < 2:
        return SmoothedBall3D(xy, z, recon, 0, 0)

    for a, b in zip(obs_idx[:-1].tolist(), obs_idx[1:].tolist()):
        gap = b - a - 1
        if gap <= 0 or gap > max_gap_ticks:
            continue
        # Never bridge across a dead-ball / camera cut
        if not live_mask[a : b + 1].all():
            continue
        p0 = xy[a]
        p1 = xy[b]
        dt = (b - a) / fps
        dist = float(np.linalg.norm(p1 - p0))
        avg_speed = dist / max(1e-3, dt)
        # Reject physically impossible teleports
        if avg_speed > MAX_BALL_SPEED_MPS:
            continue

        # Hermite velocity-aware xy interpolation when pre/post velocities are available
        t_norm = np.linspace(0.0, 1.0, b - a + 1, dtype=np.float32)[1:-1]
        v0 = (xy[a] - xy[a - 1]) * fps if (a > 0 and obs[a - 1] and np.linalg.norm(xy[a] - xy[a - 1]) * fps <= MAX_BALL_SPEED_MPS) else (p1 - p0) / dt
        v1 = (xy[b + 1] - xy[b]) * fps if (b + 1 < n and obs[b + 1] and np.linalg.norm(xy[b + 1] - xy[b]) * fps <= MAX_BALL_SPEED_MPS) else (p1 - p0) / dt

        # Damped cubic Hermite blend (blends 40% Hermite + 60% linear to prevent overshoot)
        h00 = 2 * t_norm**3 - 3 * t_norm**2 + 1
        h10 = t_norm**3 - 2 * t_norm**2 + t_norm
        h01 = -2 * t_norm**3 + 3 * t_norm**2
        h11 = t_norm**3 - t_norm**2
        hermite = (
            h00[:, None] * p0
            + h10[:, None] * (v0 * dt)
            + h01[:, None] * p1
            + h11[:, None] * (v1 * dt)
        )
        linear = (1.0 - t_norm[:, None]) * p0 + t_norm[:, None] * p1
        interp = 0.4 * hermite + 0.6 * linear
        interp[:, 0] = np.clip(interp[:, 0], 0.0, 105.0)
        interp[:, 1] = np.clip(interp[:, 1], 0.0, 68.0)

        xy[a + 1 : b] = interp
        recon[a + 1 : b] = True

        # Estimate vertical loft z(t) = 0.5 * g * t * (dt - t) when flight is long & fast
        if dist >= 10.0 and dt >= 0.5:
            t_sec = t_norm * dt
            z[a + 1 : b] = np.clip(0.5 * GRAVITY_MPS2 * t_sec * (dt - t_sec), 0.0, 22.0)

        gaps_bridged += 1
        ticks_bridged += gap

    return SmoothedBall3D(xy, z, recon, gaps_bridged, ticks_bridged)
