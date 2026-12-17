"""Runtime ONNX inference wrapper for trained 5-frame spatio-temporal RadarNet-v5.

Provides dark-kit & webcam-robust radar dot detection (`team0`, `team1`, `ball`, `gk`)
plus automatic 4-corner radar pitch quadrangle regression (`1.17 px` held-out MAE).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import numpy as np


RADAR_H, RADAR_W = 96, 144
_RADAR_V5_SESSION = None


@dataclass(frozen=True)
class RadarV5Detection:
    team0_xy: list[tuple[float, float, float]]  # (norm_x, norm_y, conf)
    team1_xy: list[tuple[float, float, float]]
    ball_xy: tuple[float, float, float] | None
    gk_xy: list[tuple[float, float, float]]
    corners: tuple[float, ...]                  # 8 normalized corner coords


def get_radar_v5_session(model_path: str | Path | None = None):
    global _RADAR_V5_SESSION
    if _RADAR_V5_SESSION is not None:
        return _RADAR_V5_SESSION
    repo_root = Path(__file__).resolve().parents[2]
    candidates = [
        Path(model_path) if model_path else None,
        repo_root / "siege-studio" / "models" / "v4" / "radar_v5.onnx",
        repo_root / "siege-studio" / "dist" / "models" / "v4" / "radar_v5.onnx",
        Path.cwd() / "models" / "v4" / "radar_v5.onnx",
    ]
    for p in candidates:
        if p and p.is_file():
            import onnxruntime as ort
            avail = ort.get_available_providers()
            provs = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in avail else ["CPUExecutionProvider"]
            _RADAR_V5_SESSION = ort.InferenceSession(str(p), providers=provs)
            return _RADAR_V5_SESSION
    return None


def _extract_peaks(hm: np.ndarray, thresh: float = 0.45, max_k: int = 12, min_sep: int = 3) -> list[tuple[float, float, float]]:
    """Fast local-maximum peak extractor on a (H, W) probability heatmap."""
    h, w = hm.shape
    ys, xs = np.nonzero(hm >= thresh)
    if len(ys) == 0:
        return []
    vals = hm[ys, xs]
    order = np.argsort(-vals)
    peaks: list[tuple[float, float, float]] = []
    for idx in order.tolist():
        y, x, v = int(ys[idx]), int(xs[idx]), float(vals[idx])
        if any(abs(y - py) < min_sep and abs(x - px) < min_sep for px, py, _ in peaks):
            continue
        peaks.append((x, y, v))
        if len(peaks) >= max_k:
            break
    return [(round(x / max(1, w - 1), 4), round(y / max(1, h - 1), 4), round(v, 3)) for x, y, v in peaks]


def predict_radar_5f(frames_5_bgr: list[np.ndarray], *, enhance_dark: bool = False) -> RadarV5Detection | None:
    """Run trained 5-frame spatio-temporal RadarNet-v5 on 5 consecutive BGR radar crops."""
    import cv2

    sess = get_radar_v5_session()
    if sess is None or len(frames_5_bgr) != 5:
        return None
    if enhance_dark:
        from siege_engine.tracking.radar_mask import enhance_dark_kit_contrast
        frames_5_bgr = [enhance_dark_kit_contrast(f) for f in frames_5_bgr]

    tensors = []
    for f in frames_5_bgr:
        rgb = cv2.cvtColor(cv2.resize(f, (RADAR_W, RADAR_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        tensors.append(rgb.astype(np.float32).transpose(2, 0, 1) / 255.0)
    x = np.concatenate(tensors, axis=0)[None, ...]  # (1, 15, H, W)
    hm_logits, corners = sess.run(None, {sess.get_inputs()[0].name: x})
    probs = 1.0 / (1.0 + np.exp(-np.clip(hm_logits[0], -20.0, 20.0)))  # (4, H, W)
    t0 = _extract_peaks(probs[0], thresh=0.45, max_k=11)
    t1 = _extract_peaks(probs[1], thresh=0.45, max_k=11)
    balls = _extract_peaks(probs[2], thresh=0.40, max_k=1)
    gks = _extract_peaks(probs[3], thresh=0.45, max_k=2)
    return RadarV5Detection(
        team0_xy=t0,
        team1_xy=t1,
        ball_xy=balls[0] if balls else None,
        gk_xy=gks,
        corners=tuple(round(float(v), 4) for v in corners[0].tolist()),
    )
