"""Continuous bottom-corner FC 27 HUD bar reader (active name, 30 Hz power bar, stamina).

Operates on fixed 720p corner regions (`y=640:695`, left `x=50:260` and right `x=1020:1230`).
Explicitly tracks `available` per side so streams with hidden HUDs degrade cleanly.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


# Canonical 720p corner ROIs (matching FC 27 11v11 broadcast HUD geometry)
LEFT_NAME_BOX = (647, 674, 64, 241)     # y0, y1, x0, x1
RIGHT_NAME_BOX = (647, 674, 1040, 1217)
LEFT_POWER_BOX = (674, 682, 64, 224)    # power charge strip directly under name bar
RIGHT_POWER_BOX = (674, 682, 1056, 1216)
LEFT_STAM_BOX = (683, 690, 64, 224)     # stamina strip directly below power bar
RIGHT_STAM_BOX = (683, 690, 1056, 1216)


@dataclass(frozen=True)
class PowerRelease:
    frame_idx: int
    tick_6hz: int
    side: int            # 0 = bottom-left, 1 = bottom-right
    peak_fill: float     # [0..1] fraction of 4-bar meter
    charge_frames: int   # duration of charge ramp at 30 Hz
    timed_color: str     # 'none' | 'green' | 'yellow' | 'red'


@dataclass(frozen=True)
class CornerHudTelemetry:
    power_fill: np.ndarray     # float16 [M, 2] at 30 Hz
    stamina_fill: np.ndarray   # float16 [N, 2] at 6 Hz
    hud_visible: np.ndarray    # bool [N, 2] at 6 Hz
    releases: tuple[PowerRelease, ...]


def _measure_power_strip(strip_rgb: np.ndarray) -> tuple[float, str]:
    """Measure active fill fraction [0..1] and timed-finish color cue on a single power strip."""
    if strip_rgb.size == 0:
        return 0.0, "none"
    # strip_rgb: [H, W, 3] uint8 RGB
    r = strip_rgb[:, :, 0].astype(np.float32)
    g = strip_rgb[:, :, 1].astype(np.float32)
    b = strip_rgb[:, :, 2].astype(np.float32)
    vmax = np.maximum(np.maximum(r, g), b)
    vmin = np.minimum(np.minimum(r, g), b)
    sat = (vmax - vmin) / np.maximum(vmax, 1.0)
    # FC 27 power fill is high-saturation bright green/yellow/orange/red/cyan bar pixels.
    active = (vmax >= 140.0) & (sat >= 0.42)
    col_fill = active.mean(axis=0) >= 0.35
    if not col_fill.any():
        return 0.0, "none"
    fill = float(col_fill.mean())
    ar, ag, ab = r[active].mean(), g[active].mean(), b[active].mean()
    if ag > ar * 1.25 and ag > ab * 1.25:
        color = "green"
    elif ar > 180 and ag > 150 and ab < 90:
        color = "yellow"
    elif ar > ag * 1.45 and ar > 170:
        color = "red"
    else:
        color = "none"
    return fill, color


def measure_power_bar_fill(strip_rgb: np.ndarray) -> float:
    """Public wrapper returning power bar fill fraction [0..1] on an RGB strip."""
    return float(_measure_power_strip(strip_rgb)[0])


def _measure_stamina_strip(strip_rgb: np.ndarray) -> tuple[float, bool]:
    """Measure stamina bar fill [0..1] and whether the HUD strip is present."""
    if strip_rgb.size == 0:
        return np.nan, False
    r = strip_rgb[:, :, 0].astype(np.float32)
    g = strip_rgb[:, :, 1].astype(np.float32)
    b = strip_rgb[:, :, 2].astype(np.float32)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    # Dark bar background + bright white/green/amber stamina foreground.
    dark_bg = (lum < 75.0).mean()
    bright_fg = (lum > 155.0).mean(axis=0) >= 0.30
    visible = (dark_bg >= 0.12) or (bright_fg.mean() >= 0.08)
    if not visible:
        return np.nan, False
    return float(bright_fg.mean()), True


def detect_power_releases(
    power_fill: np.ndarray,
    timed_colors: list[list[str]] | None = None,
    *,
    min_peak: float = 0.14,
    drop_ratio: float = 0.45,
) -> list[PowerRelease]:
    """Detect exact 30 Hz kick/pass/shot release frames from power-bar ramp -> drop edges."""
    m = len(power_fill)
    releases: list[PowerRelease] = []
    if m < 4:
        return releases
    for side in (0, 1):
        p = power_fill[:, side].astype(np.float32)
        in_charge = False
        start_idx = 0
        peak = 0.0
        peak_idx = 0
        for i in range(1, m):
            v = float(p[i])
            if not in_charge:
                if v >= 0.06 and v > float(p[i - 1]) + 0.015:
                    in_charge = True
                    start_idx = i - 1
                    peak = v
                    peak_idx = i
            else:
                if v > peak:
                    peak = v
                    peak_idx = i
                # Release detected when bar drops sharply below drop_ratio * peak
                if v <= peak * drop_ratio or v < 0.04:
                    if peak >= min_peak and (i - start_idx) >= 2:
                        color = "none"
                        if timed_colors is not None and 0 <= peak_idx < len(timed_colors):
                            color = timed_colors[peak_idx][side]
                        releases.append(
                            PowerRelease(
                                frame_idx=i,
                                tick_6hz=i // 5,
                                side=side,
                                peak_fill=round(peak, 3),
                                charge_frames=i - start_idx,
                                timed_color=color,
                            )
                        )
                    in_charge = False
                    peak = 0.0
    releases.sort(key=lambda r: (r.frame_idx, r.side))
    return releases


def extract_corner_hud(frames_rgb_30hz: np.ndarray) -> CornerHudTelemetry:
    """Extract 30 Hz power-bar waveform, 6 Hz stamina, and release edges from 720p RGB frames.

    Works on either numpy `[M, 720, 1280, 3]` or resized frames (automatically scales ROIs).
    """
    m, h, w, _ = frames_rgb_30hz.shape
    sy, sx = h / 720.0, w / 1280.0

    def crop(frame, box):
        y0, y1, x0, x1 = box
        return frame[int(round(y0 * sy)):int(round(y1 * sy)), int(round(x0 * sx)):int(round(x1 * sx))]

    n_6hz = (m + 4) // 5
    power = np.zeros((m, 2), dtype=np.float16)
    stamina = np.full((n_6hz, 2), np.nan, dtype=np.float16)
    visible = np.zeros((n_6hz, 2), dtype=bool)
    colors: list[list[str]] = [["none", "none"] for _ in range(m)]

    for i in range(m):
        fr = frames_rgb_30hz[i]
        for side, pbox, sbox in ((0, LEFT_POWER_BOX, LEFT_STAM_BOX), (1, RIGHT_POWER_BOX, RIGHT_STAM_BOX)):
            fill, col = _measure_power_strip(crop(fr, pbox))
            power[i, side] = fill
            colors[i][side] = col
            if i % 5 == 2 or (i == m - 1 and (i // 5) < n_6hz):
                t = i // 5
                sf, vis = _measure_stamina_strip(crop(fr, sbox))
                stamina[t, side] = sf
                visible[t, side] = vis

    releases = tuple(detect_power_releases(power, colors))
    return CornerHudTelemetry(
        power_fill=power,
        stamina_fill=stamina,
        hud_visible=visible,
        releases=releases,
    )
