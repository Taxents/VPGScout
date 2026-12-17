"""Auto-Radar Static Overlay Masking & Dark-Kit Contrast Enhancement (Phase 4).

Rescues streams where a webcam/chat overlay partially covers the FC 27 radar or where
dark/navy/green kits blend into the dark radar turf (which previously collapsed player
support from ~80% down to 0-8% on matches like 1657700 / 1664977 / 1658018).
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class RadarMaskResult:
    occluded_mask: np.ndarray  # (H, W) bool, True where static non-radar overlay sits
    occluded_ratio: float
    pitch_bg_bgr: tuple[int, int, int]


def compute_static_overlay_mask(
    radar_frames_bgr: np.ndarray,
    *,
    std_thresh: float = 2.5,
    color_dist_thresh: float = 28.0,
) -> RadarMaskResult:
    """Detect static non-pitch overlays (webcams/banners/chat) inside a radar crop stack.

    Args:
        radar_frames_bgr: `(N, H, W, 3)` uint8 array of radar crops sampled across live play.
    """
    arr = np.asarray(radar_frames_bgr, dtype=np.float32)
    if arr.ndim != 4 or arr.shape[0] < 4:
        h, w = (arr.shape[1], arr.shape[2]) if arr.ndim >= 3 else (1, 1)
        return RadarMaskResult(np.zeros((h, w), dtype=bool), 0.0, (0, 0, 0))

    # Temporal median & std per pixel
    med = np.median(arr, axis=0)  # (H, W, 3)
    std = np.std(arr, axis=0).mean(axis=2)  # (H, W)

    # Estimate dominant radar turf background from the central 60% of the radar
    h, w = med.shape[:2]
    center = med[int(0.2 * h):int(0.8 * h), int(0.2 * w):int(0.8 * w)]
    pitch_bg = np.median(center.reshape(-1, 3), axis=0)

    # Ignore white/bright radar pitch lines (high luminance, low saturation)
    lum = med.mean(axis=2)
    sat = med.max(axis=2) - med.min(axis=2)
    is_line = (lum > 175.0) & (sat < 35.0)

    color_dist = np.linalg.norm(med - pitch_bg[None, None, :], axis=2)
    static_foreign = (std < std_thresh) & (color_dist > color_dist_thresh) & (~is_line)

    # Clean isolated single-pixel noise via 3x3 morphological open (pure numpy)
    if static_foreign.shape[0] >= 5 and static_foreign.shape[1] >= 5:
        padded = np.pad(static_foreign.astype(np.uint8), 1, mode="constant")
        nb = (
            padded[:-2, :-2] + padded[:-2, 1:-1] + padded[:-2, 2:]
            + padded[1:-1, :-2] + padded[1:-1, 1:-1] + padded[1:-1, 2:]
            + padded[2:, :-2] + padded[2:, 1:-1] + padded[2:, 2:]
        )
        static_foreign = nb >= 6

    ratio = float(static_foreign.mean())
    return RadarMaskResult(
        occluded_mask=static_foreign,
        occluded_ratio=round(ratio, 4),
        pitch_bg_bgr=tuple(int(round(v)) for v in pitch_bg.tolist()),
    )


def enhance_dark_kit_contrast(radar_bgr: np.ndarray) -> np.ndarray:
    """Apply local LAB CLAHE contrast boost so dark/green kits pop off the radar turf."""
    import cv2

    if radar_bgr is None or radar_bgr.ndim != 3:
        return radar_bgr
    lab = cv2.cvtColor(radar_bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(4, 4))
    l_enh = clahe.apply(l_ch)
    return cv2.cvtColor(cv2.merge((l_enh, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
