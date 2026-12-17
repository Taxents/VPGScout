"""Unified FP16-native TensorRT-10-ready neural architectures for Siege Engine v4.

Replaces 12+ fragmented legacy `siege_ai_v2` FP32 models (7 of which were blacklisted
from TensorRT due to parity regressions) with 4 clean, QAT/FP16-native networks:
  1. RadarNetV4  (~280K params): All radar layouts + tilt/banner corner regression + 4ch heatmap.
  2. PitchNetV4  (~2.8M params): 5-class players/GKs/ref + 64-d Pro-Clubs Re-ID + 5 pose/action cues.
  3. BallNetV4   (~1.2M params): TrackNetV3 background-median-subtracted unified light+dark ball.
  4. HudNetV4    (~320K params): Unified 41-class ASCII/numeric CTC reader (overhead, corner, board, HT/FT).
"""
from __future__ import annotations

from pathlib import Path
import string
import torch
from torch import nn
from torch.nn import functional as F


HUD_ALPHABET = string.ascii_uppercase + string.digits + "_:-."
HUD_NUM_CLASSES = len(HUD_ALPHABET) + 1  # index 0 = CTC blank


def _conv_bn_act(cin: int, cout: int, k: int = 3, s: int = 1, p: int | None = None, groups: int = 1):
    if p is None:
        p = k // 2
    return nn.Sequential(
        nn.Conv2d(cin, cout, k, stride=s, padding=p, groups=groups, bias=False),
        nn.BatchNorm2d(cout),
        nn.SiLU(inplace=True),
    )


class _ResBlock(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(ch, ch, 3, 1, 1, bias=False),
            nn.BatchNorm2d(ch),
            nn.SiLU(inplace=True),
            nn.Conv2d(ch, ch, 3, 1, 1, bias=False),
            nn.BatchNorm2d(ch),
        )

    def forward(self, x):
        return F.silu(x + self.net(x), inplace=True)


class RadarNetV4(nn.Module):
    """Unified 5-frame multi-layout radar detector + automatic tilt/banner corner regressor.

    Input:  `[B, 15, 144, 256]` (5 chronological RGB radar frames)
    Output: `(heatmaps [B, 4, 144, 256], corners [B, 8])`
            heatmaps: `[team_A, team_B, ball, gk_or_arrow]`
            corners:  normalized `(x0,y0, x1,y1, x2,y2, x3,y3)` of radar pitch quadrangle
    """
    input_shape = (15, 144, 256)

    def __init__(self):
        super().__init__()
        self.e1 = nn.Sequential(_conv_bn_act(15, 32, 3, 1), _ResBlock(32))
        self.e2 = nn.Sequential(_conv_bn_act(32, 48, 3, 2), _ResBlock(48))
        self.e3 = nn.Sequential(_conv_bn_act(48, 64, 3, 2), _ResBlock(64))
        self.up2 = _conv_bn_act(64 + 48, 48, 3, 1)
        self.up1 = _conv_bn_act(48 + 32, 32, 3, 1)
        self.heat_head = nn.Conv2d(32, 4, 1)
        self.corner_head = nn.Sequential(
            nn.AdaptiveAvgPool2d((1, 1)),
            nn.Flatten(),
            nn.Linear(64, 32),
            nn.SiLU(inplace=True),
            nn.Linear(32, 8),
            nn.Sigmoid(),
        )

    def forward(self, x):
        f1 = self.e1(x)
        f2 = self.e2(f1)
        f3 = self.e3(f2)
        u2 = self.up2(torch.cat([F.interpolate(f3, size=f2.shape[-2:], mode="bilinear", align_corners=False), f2], dim=1))
        u1 = self.up1(torch.cat([F.interpolate(u2, size=f1.shape[-2:], mode="bilinear", align_corners=False), f1], dim=1))
        return self.heat_head(u1), self.corner_head(f3)


class PitchNetV4(nn.Module):
    """5-class player/GK/referee detector + 64-d Pro Clubs Re-ID embedding + 5 action cues.

    Input:  `[B, 3, 540, 960]` (or `[B, 3, 384, 384]` ball-ROI)
    Output: dict of stride-8 dense maps:
      - `cls_logits`: `[B, 5, H/8, W/8]` (`team_A`, `team_B`, `gk_A`, `gk_B`, `referee`)
      - `geom`:       `[B, 4, H/8, W/8]` (`dx_foot, dy_foot, height_px, width_px`)
      - `reid`:       `[B, 64, H/8, W/8]` L2-normalized Pro Clubs appearance vector
      - `action`:     `[B, 5, H/8, W/8]` (`kicking, diving_gk, sliding_tackle, aerial_jump, ball_in_hands`)
    """
    input_shape = (3, 540, 960)

    def __init__(self):
        super().__init__()
        self.stem = _conv_bn_act(3, 32, 3, 2)
        self.s2 = nn.Sequential(_conv_bn_act(32, 64, 3, 2), _ResBlock(64))
        self.s3 = nn.Sequential(_conv_bn_act(64, 128, 3, 2), _ResBlock(128), _ResBlock(128))
        self.s4 = nn.Sequential(_conv_bn_act(128, 192, 3, 2), _ResBlock(192))
        self.fuse = _conv_bn_act(192 + 128, 128, 3, 1)
        self.cls_head = nn.Conv2d(128, 5, 1)
        self.geom_head = nn.Conv2d(128, 4, 1)
        self.reid_head = nn.Conv2d(128, 64, 1)
        self.action_head = nn.Conv2d(128, 5, 1)

    def forward(self, x):
        f1 = self.stem(x)
        f2 = self.s2(f1)
        f3 = self.s3(f2)
        f4 = self.s4(f3)
        p = self.fuse(torch.cat([F.interpolate(f4, size=f3.shape[-2:], mode="bilinear", align_corners=False), f3], dim=1))
        reid = F.normalize(self.reid_head(p), p=2, dim=1, eps=1e-6)
        return self.cls_head(p), self.geom_head(p), reid, self.action_head(p)


class BallNetV4(nn.Module):
    """TrackNetV3-style unified light+dark ball tracker with background-median subtraction.

    Input:  `[B, 18, H, W]` = 5 chronological RGB frames (15ch) + running background median RGB (3ch)
            Supports both `540x960` (6 Hz full) and `160x160` (30 Hz ROI).
    Output: `[B, 3, H/2, W/2]` = `[ball_center_logit, occluded_logit, airborne_shadow_logit]`
    """
    input_shape = (18, 540, 960)

    def __init__(self):
        super().__init__()
        self.e1 = nn.Sequential(_conv_bn_act(18, 32, 3, 2), _ResBlock(32))
        self.e2 = nn.Sequential(_conv_bn_act(32, 64, 3, 2), _ResBlock(64))
        self.e3 = nn.Sequential(_conv_bn_act(64, 96, 3, 2), _ResBlock(96))
        self.e4 = nn.Sequential(_conv_bn_act(96, 128, 3, 2), _ResBlock(128))
        self.u3 = _conv_bn_act(128 + 96, 96, 3, 1)
        self.u2 = _conv_bn_act(96 + 64, 64, 3, 1)
        self.u1 = _conv_bn_act(64 + 32, 32, 3, 1)
        self.head = nn.Conv2d(32, 3, 1)

    def forward(self, x):
        f1 = self.e1(x)
        f2 = self.e2(f1)
        f3 = self.e3(f2)
        f4 = self.e4(f3)
        d3 = self.u3(torch.cat([F.interpolate(f4, size=f3.shape[-2:], mode="bilinear", align_corners=False), f3], dim=1))
        d2 = self.u2(torch.cat([F.interpolate(d3, size=f2.shape[-2:], mode="bilinear", align_corners=False), f2], dim=1))
        d1 = self.u1(torch.cat([F.interpolate(d2, size=f1.shape[-2:], mode="bilinear", align_corners=False), f1], dim=1))
        return self.head(d1)


class HudNetV4(nn.Module):
    """Unified FP16-native 41-class CTC text reader for all FC 27 HUD surfaces.

    Handles overhead nameplates, bottom-corner active bars, scoreboard clock/score,
    goal banners, and HT/FT Match Facts screens without CPU RapidOCR.
    Input:  `[B, 3, 32, 192]`
    Output: `[B, 48, 41]` CTC logits
    """
    input_shape = (3, 32, 192)
    steps = 48

    def __init__(self):
        super().__init__()
        self.visual = nn.Sequential(
            _conv_bn_act(3, 32, 3, 2),
            _ResBlock(32),
            nn.MaxPool2d((2, 1)),
            _conv_bn_act(32, 64, 3, 2),
            _ResBlock(64),
            nn.MaxPool2d((2, 1)),
            _conv_bn_act(64, 96, 3, 1),
        )
        self.seq = nn.GRU(192, 64, num_layers=2, batch_first=True, bidirectional=True)
        self.head = nn.Linear(128, HUD_NUM_CLASSES)

    def forward(self, x):
        cols = self.visual(x).flatten(1, 2).transpose(1, 2)  # [B, 48, 192]
        out, _ = self.seq(cols)
        return self.head(out)


MODELS_V4 = {
    "radar_v4": RadarNetV4,
    "pitch_v4": PitchNetV4,
    "ball_v4": BallNetV4,
    "hud_v4": HudNetV4,
}


def gpu_arch_key() -> str:
    """Return dynamic local CUDA SM architecture key (e.g. 'sm89') instead of hardcoding GPU name."""
    if not torch.cuda.is_available():
        return "cpu"
    major, minor = torch.cuda.get_device_capability(0)
    return f"sm{major}{minor}"


def export_onnx_v4(model_name: str, out_path: str | Path, *, opset: int = 17) -> Path:
    """Export any v4 model to dynamic-batch ONNX ready for TensorRT 10 FP16 compilation."""
    if model_name not in MODELS_V4:
        raise KeyError(f"Unknown v4 model: {model_name}")
    model = MODELS_V4[model_name]().eval()
    dummy = torch.randn(1, *model.input_shape)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        model,
        dummy,
        str(out),
        opset_version=opset,
        input_names=["input"],
        dynamic_axes={"input": {0: "batch"}},
        do_constant_folding=True,
        dynamo=False,
    )
    return out
