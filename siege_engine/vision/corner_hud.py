"""FC 27 Bottom-Corner Active-Player Nameplate Reader (Zero-Ambiguity HUD Anchor).

In FC 27 Clubs, the bottom-left and bottom-right HUD cards display the active ball-carrier's
nameplate + stamina bar + power bar in fixed screen coordinates. Reading this crisp,
unwarped HUD strip with HudNet-v4 (ONNX) + constrained 22-player lexicon matching provides
hundreds of tie-free identity anchors per match directly bound to the ball-carrier slot.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import numpy as np

HUD_VOCAB = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_- .:"


# Normalized (x0, y0, x1, y1) ROIs for FC 27 bottom-left & bottom-right active player nameplates
CORNER_ROIS = (
    ("left", (0.035, 0.875, 0.205, 0.925)),
    ("right", (0.795, 0.875, 0.965, 0.925)),
)

_HUD_SESSION = None


@dataclass(frozen=True)
class CornerNameRead:
    corner: str  # "left" | "right"
    raw_text: str
    matched_uid: int | None
    confidence: float


def _norm_key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def crop_corner_nameplates(frame_bgr: np.ndarray) -> dict[str, np.ndarray]:
    """Crop the bottom-left and bottom-right FC 27 active-player nameplate strips."""
    if frame_bgr is None or frame_bgr.ndim != 3:
        return {}
    h, w = frame_bgr.shape[:2]
    crops: dict[str, np.ndarray] = {}
    for side, (x0, y0, x1, y1) in CORNER_ROIS:
        patch = frame_bgr[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        if patch.size == 0:
            continue
        # Reject blank/black transition frames quickly
        if float(patch.std()) < 12.0:
            continue
        crops[side] = patch
    return crops


def _get_hud_onnx(model_path: str | Path | None = None):
    global _HUD_SESSION
    if _HUD_SESSION is not None:
        return _HUD_SESSION
    repo_root = Path(__file__).resolve().parents[2]
    candidates = [
        Path(model_path) if model_path else None,
        repo_root / "siege-studio" / "models" / "v4" / "hud_v4.onnx",
        repo_root / "siege-studio" / "dist" / "models" / "v4" / "hud_v4.onnx",
        Path.cwd() / "models" / "v4" / "hud_v4.onnx",
        Path("siege-studio/models/v4/hud_v4.onnx"),
        Path("siege-studio/dist/models/v4/hud_v4.onnx"),
    ]
    for p in candidates:
        if p and p.is_file():
            import onnxruntime as ort
            _HUD_SESSION = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
            return _HUD_SESSION
    return None


def decode_hud_crop(crop_bgr: np.ndarray, *, model_path: str | Path | None = None) -> tuple[str, float]:
    """Run trained HudNet-v4 ONNX on a single HUD nameplate crop -> (text, mean_conf)."""
    import cv2

    sess = _get_hud_onnx(model_path)
    if sess is None:
        return "", 0.0
    rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
    resized = cv2.resize(rgb, (128, 32), interpolation=cv2.INTER_CUBIC)
    x = resized.astype(np.float32).transpose(2, 0, 1)[None, ...] / 255.0
    logits = sess.run(None, {sess.get_inputs()[0].name: x})[0]  # (T, 1, C)
    probs = np.exp(logits - logits.max(axis=-1, keepdims=True))
    probs /= probs.sum(axis=-1, keepdims=True)
    idx = probs[:, 0, :].argmax(axis=-1)
    confs = probs[:, 0, :].max(axis=-1)
    chars: list[str] = []
    char_confs: list[float] = []
    prev = 0
    for c, cf in zip(idx.tolist(), confs.tolist()):
        if c != 0 and c != prev and 1 <= c <= len(HUD_VOCAB):
            chars.append(HUD_VOCAB[c - 1])
            char_confs.append(float(cf))
        prev = c
    text = "".join(chars).strip()
    conf = float(np.mean(char_confs)) if char_confs else 0.0
    return text, conf


def match_lexicon(text: str, lexicon: dict[int, list[str]]) -> tuple[int | None, float]:
    """Match a HUD nameplate reading against the closed-world 22-player lexicon.

    Supports exact match, unique 4+ char substring match, and high-margin fuzzy match.
    """
    from rapidfuzz.fuzz import ratio

    key = _norm_key(text)
    if len(key) < 3 or key.isdigit():
        return None, 0.0

    # 1. Exact normalized match
    exact_hits = [uid for uid, aliases in lexicon.items() if any(_norm_key(a) == key for a in aliases)]
    if len(exact_hits) == 1:
        return exact_hits[0], 0.99

    # 2. Unique substring match (4+ chars)
    if len(key) >= 4:
        sub_hits = [
            uid
            for uid, aliases in lexicon.items()
            if any((ak := _norm_key(a)) and (key in ak or (len(ak) >= 4 and ak in key)) for a in aliases)
        ]
        if len(sub_hits) == 1:
            return sub_hits[0], 0.93

    # 3. High-margin fuzzy match
    scored = []
    for uid, aliases in lexicon.items():
        best = max((ratio(_norm_key(a), key) for a in aliases if _norm_key(a)), default=0.0)
        scored.append((best, uid))
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 84.0 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 12.0):
        return scored[0][1], round(min(0.95, scored[0][0] / 100.0), 3)
    return None, 0.0


def read_corner_nameplates(
    frame_bgr: np.ndarray,
    lexicon: dict[int, list[str]],
    *,
    model_path: str | Path | None = None,
) -> list[CornerNameRead]:
    """Extract and match both bottom-corner FC 27 active-player nameplates."""
    out: list[CornerNameRead] = []
    for corner, crop in crop_corner_nameplates(frame_bgr).items():
        text, ocr_conf = decode_hud_crop(crop, model_path=model_path)
        if not text or ocr_conf < 0.55:
            continue
        uid, lex_conf = match_lexicon(text, lexicon)
        if uid is not None:
            out.append(CornerNameRead(corner, text, uid, round(ocr_conf * lex_conf, 3)))
    return out
