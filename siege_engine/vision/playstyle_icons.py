"""Observed-only overhead PlayStyle+ flash detector for FC 27 11v11 broadcasts.

Strictly logs visually observed gold/silver PlayStyle+ icon flashes directly above a
tracked player's head. Never guesses or infers unactivated or equipped PlayStyles.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class PlayStyleFlash:
    tick: int
    slot: int
    tier: str         # 'plus_gold' | 'silver'
    confidence: float
    icon_class: str   # 'observed_plus' or specific class once template/CNN trained


def detect_overhead_flash(head_patch_rgb: np.ndarray) -> tuple[str, float] | None:
    """Detect the characteristic FC 27 gold PlayStyle+ diamond flash in a head ROI.

    FC 27 PlayStyle+ flashes render a crisp metallic gold hexagon/diamond (`R>205, G>165, B<95`)
    directly above the overhead indicator for ~0.4-0.8 seconds upon activation.
    """
    if head_patch_rgb is None or head_patch_rgb.size == 0 or head_patch_rgb.ndim != 3:
        return None
    r = head_patch_rgb[:, :, 0].astype(np.int16)
    g = head_patch_rgb[:, :, 1].astype(np.int16)
    b = head_patch_rgb[:, :, 2].astype(np.int16)
    gold = (r >= 200) & (g >= 155) & (g <= 235) & (b <= 95) & ((r - b) >= 115) & ((g - b) >= 75)
    area = int(gold.sum())
    total = max(1, head_patch_rgb.shape[0] * head_patch_rgb.shape[1])
    frac = area / total
    if area >= 28 and 0.008 <= frac <= 0.22:
        # Check spatial compactness (icon is localized, not a yellow kit or banner)
        ys, xs = np.nonzero(gold)
        span_y = int(ys.max() - ys.min()) + 1
        span_x = int(xs.max() - xs.min()) + 1
        if 6 <= span_y <= 34 and 6 <= span_x <= 34 and area / max(1, span_y * span_x) >= 0.25:
            conf = float(min(0.98, 0.60 + 0.38 * min(1.0, area / 90.0)))
            return "plus_gold", round(conf, 3)
    return None
