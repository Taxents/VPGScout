"""Central configuration, hardware VRAM budgets, FC 27 ROIs, and model registry."""
from dataclasses import dataclass
from pathlib import Path
import os

ROOT_DIR = Path(__file__).resolve().parent.parent
PKG_DIR = Path(__file__).resolve().parent
MODELS_DIR = PKG_DIR / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)

STUDIO_DIST_DIR = ROOT_DIR / "siege-studio" / "dist"
# A missing Studio installation must never select the unrelated legacy warehouse.
DEFAULT_DB_PATH = STUDIO_DIST_DIR / "data" / "vpg_intelligence.sqlite"
DEFAULT_RUNS_DIR = STUDIO_DIST_DIR / "runs"

# Official FIFA / EA FC 27 pitch dimensions in meters
PITCH_LENGTH_M = 105.0
PITCH_WIDTH_M = 68.0

# FC 27 TU 1.3.0 physical speed ceilings (m/s)
MAX_PLAYER_SPEED_MS = 10.6
MAX_BALL_SPEED_MS = 39.0
GRAVITY_MS2 = 9.81

# Relative ROIs verified on 16:9 EA FC 27 Pro Clubs broadcast HUD (Co-Op / Tele Broadcast)
@dataclass(frozen=True)
class RelROI:
    x1: float
    y1: float
    x2: float
    y2: float

    def to_px(self, w: int, h: int) -> tuple[int, int, int, int]:
        return (
            max(0, min(w - 1, int(round(self.x1 * w)))),
            max(0, min(h - 1, int(round(self.y1 * h)))),
            max(1, min(w, int(round(self.x2 * w)))),
            max(1, min(h, int(round(self.y2 * h)))),
        )


# Pixel-calibrated ROIs verified on 1280x720 EA FC 27 Pro Clubs broadcast HUD
ROIS = {
    "scoreboard": RelROI(54 / 1280, 32 / 720, 195 / 1280, 86 / 720),
    "score_digits": RelROI(80 / 1280, 34 / 720, 185 / 1280, 68 / 720),
    "clock_digits": RelROI(96 / 1280, 68 / 720, 165 / 1280, 86 / 720),
    "radar_box": RelROI(543 / 1280, 580 / 720, 737 / 1280, 682 / 720),
    "hud_left_name": RelROI(50 / 1280, 646 / 720, 285 / 1280, 692 / 720),
    "hud_right_name": RelROI(995 / 1280, 646 / 720, 1230 / 1280, 692 / 720),
    "hud_left_power": RelROI(55 / 1280, 657 / 720, 222 / 1280, 665 / 720),
    "hud_right_power": RelROI(1058 / 1280, 657 / 720, 1225 / 1280, 665 / 720),
    "hud_left_stamina": RelROI(55 / 1280, 651 / 720, 275 / 1280, 656 / 720),
    "hud_right_stamina": RelROI(1005 / 1280, 651 / 720, 1225 / 1280, 656 / 720),
}

# Pretrained local open-weight model identifiers (zero paid cloud APIs)
MODEL_SPECS = {
    # D-FINE Large (Apache 2.0, SOTA real-time DETR transformer, 55.8 AP on Objects365->COCO)
    "detector_hf": "ustc-community/dfine-large-obj2coco-e25",
    # Fallback / fast DETR if needed
    "detector_fast_hf": "ustc-community/dfine-large-coco",
    # DINOv2-Small for high-precision Pro Clubs custom-pro Re-ID & jersey clustering (Apache 2.0)
    "reid_hf": "facebook/dinov2-small",
    # Local trained models inside siege_ai_v2/models/
    "minimap_unet": MODELS_DIR / "minimap_fade_unet.pt",
    "ball_wasb_unet": MODELS_DIR / "ball_3frame_wasb.pt",
    "playstyle_cls": MODELS_DIR / "playstyle_plus_head.pt",
    "tdeed_spotter": MODELS_DIR / "tdeed_action_spotter.pt",
    "stgcn_motif": MODELS_DIR / "stgcn_motif_embedder.pt",
    "pnlcalib_kp": MODELS_DIR / "pnlcalib_kp_hrnet.pth",
    "pnlcalib_line": MODELS_DIR / "pnlcalib_line_hrnet.pth",
}

PLAYSTYLE_PLUS_CLASSES = [
    "NONE",
    "INCISIVE_PASS",
    "PINGED_PASS",
    "LONG_BALL_PASS",
    "WHIPPED_PASS",
    "TIKI_TAKA",
    "FINESSE_SHOT",
    "LOW_DRIVEN",
    "POWER_SHOT",
    "TRIVELA",
    "CHIP_SHOT",
    "ANTICIPATE",
    "INTERCEPT",
    "SLIDE_TACKLE",
    "BRUISER",
    "JOCKEY",
    "BLOCK",
    "QUICK_STEP",
    "RAPID",
    "TECHNICAL",
    "PRESS_PROVEN",
    "AERIAL",
    "FAR_REACH_GK",
]


def get_device() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def free_vram() -> None:
    """Explicitly release CUDA cache between sequential pipeline stages."""
    try:
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def get_ffmpeg_exe() -> str:
    """Return local ffmpeg executable path (uses imageio-ffmpeg bundled binary if not on PATH)."""
    import shutil
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


# Keep Ultralytics / HuggingFace caches cleanly inside writable workspace/temp
os.environ.setdefault("ULTRALYTICS_CONFIG_DIR", str(MODELS_DIR / ".ultralytics"))
