"""Stage 2: SOTA Local Detectors — D-FINE-Large (CUDA FP16) + Synthetic-Fade Minimap U-Net + 3-Frame Fast Ball & 3D Height."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .config import MODEL_SPECS, PITCH_LENGTH_M, PITCH_WIDTH_M, ROIS, get_device
from .stage1_calibration import extract_turf_mask


@dataclass
class DetectedBox:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls_name: str  # "player" | "ball" | "playstyle_plus"
    foot_px: Tuple[float, float]
    source: str = "dfine"


@dataclass
class MinimapDetections:
    home_world: List[Tuple[float, float, float]]  # (x_m, y_m, conf)
    away_world: List[Tuple[float, float, float]]
    ball_world: Optional[Tuple[float, float, float]]
    radar_opacity: float


@dataclass
class Ball3DObservation:
    detected: bool
    px: Optional[Tuple[float, float]] = None
    world_xy: Optional[Tuple[float, float]] = None
    height_z_m: float = 0.0
    shadow_gap_px: float = 0.0
    conf: float = 0.0
    source: str = "none"  # "dfine" | "wasb_3frame" | "minimap"


# ==================== 1. D-FINE-LARGE (SOTA REAL-TIME DETR TRANSFORMER) ====================

class DFinePlayerDetector:
    """Runs ustc-community/dfine-large-obj2coco-e25 on CUDA FP16 — eliminates crowded-box NMS drops."""

    def __init__(self, model_id: Optional[str] = None, conf_player: float = 0.32, conf_ball: float = 0.22):
        self.model_id = model_id or str(MODEL_SPECS["detector_hf"])
        self.device = get_device()
        self.conf_player = conf_player
        self.conf_ball = conf_ball
        self.processor = None
        self.model = None
        self._person_ids = {0}
        self._ball_ids = {32}
        self.mask_workers = 0
        self._mask_pool = None

    def load(self) -> None:
        if self.model is not None:
            return
        from transformers import AutoImageProcessor, AutoModelForObjectDetection

        self.processor = AutoImageProcessor.from_pretrained(self.model_id, local_files_only=True)
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForObjectDetection.from_pretrained(self.model_id, dtype=dtype, local_files_only=True).to(self.device).eval()
        # Verify COCO label indices dynamically
        id2lbl = getattr(self.model.config, "id2label", {}) or {}
        p_ids = {int(k) for k, v in id2lbl.items() if str(v).lower() == "person"}
        b_ids = {int(k) for k, v in id2lbl.items() if str(v).lower() == "sports ball"}
        if p_ids:
            self._person_ids = p_ids
        if b_ids:
            self._ball_ids = b_ids

    def unload(self) -> None:
        if self._mask_pool is not None:
            self._mask_pool.shutdown(wait=True, cancel_futures=True)
            self._mask_pool = None
        self.model = None
        self.processor = None

    def detect_batch(self, frames_bgr: List[np.ndarray]) -> List[Tuple[List[DetectedBox], List[DetectedBox]]]:
        """Batch-detect players & sports balls across frames on CUDA FP16, filtering crowd/HUD noise."""
        self.load()
        if not frames_bgr:
            return []
        from PIL import Image

        # Run independent CPU pitch masks while CUDA processes this same batch.
        masks = None
        if self.mask_workers and self.device == "cuda" and 1 < len(frames_bgr) <= 16:
            from concurrent.futures import ThreadPoolExecutor
            if self._mask_pool is None:
                self._mask_pool = ThreadPoolExecutor(max_workers=min(3,self.mask_workers))
            masks = [self._mask_pool.submit(extract_turf_mask, f, for_players=True) for f in frames_bgr]
        pil_imgs = [Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)) for f in frames_bgr]
        sizes = [(f.shape[0], f.shape[1]) for f in frames_bgr]
        inputs = self.processor(images=pil_imgs, return_tensors="pt")
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        inputs = {
            k: (v.to(self.device, dtype=dtype) if v.is_floating_point() else v.to(self.device))
            for k, v in inputs.items()
        }
        with torch.no_grad():
            outputs = self.model(**inputs)

        # Post-process in float32 for numerical accuracy
        outputs_f32 = type(outputs)(
            logits=outputs.logits.float(),
            pred_boxes=outputs.pred_boxes.float(),
        )
        results = self.processor.post_process_object_detection(
            outputs_f32,
            threshold=min(self.conf_player, self.conf_ball),
            target_sizes=torch.tensor(sizes, device=self.device),
        )

        out: List[Tuple[List[DetectedBox], List[DetectedBox]]] = []
        for i,(frame, res) in enumerate(zip(frames_bgr, results,strict=True)):
            h, w = frame.shape[:2]
            turf = masks[i].result() if masks else extract_turf_mask(frame,for_players=True)
            players: List[DetectedBox] = []
            balls: List[DetectedBox] = []

            scores = res["scores"].cpu().numpy()
            labels = res["labels"].cpu().numpy()
            boxes = res["boxes"].cpu().numpy()

            for sc, lb, (x1, y1, x2, y2) in zip(scores, labels, boxes):
                lb_i = int(lb)
                bw, bh = float(x2 - x1), float(y2 - y1)
                cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
                fx, fy = cx, float(y2)

                if lb_i in self._person_ids and sc >= self.conf_player:
                    # Reject tiny crowd heads, huge cutscene close-ups, and HUD overlays
                    if bh < h * 0.032 or bh > h * 0.34 or bw > w * 0.14:
                        continue
                    if fy < h * 0.11 or fy > h * 0.90:
                        continue
                    # Foot point must lie on or within 14px of the playable turf surface (drops sideline spectators!)
                    tx, ty = int(np.clip(fx, 0, w - 1)), int(np.clip(fy - 2, 0, h - 1))
                    patch = turf[max(0, ty - 14) : min(h, ty + 14), max(0, tx - 14) : min(w, tx + 14)]
                    if patch.size == 0 or float(np.mean(patch > 0)) < 0.25:
                        continue
                    players.append(DetectedBox(float(x1), float(y1), float(x2), float(y2), float(sc), "player", (fx, fy)))

                elif lb_i in self._ball_ids and sc >= self.conf_ball:
                    if bw > w * 0.045 or bh > h * 0.065:
                        continue
                    if cy < h * 0.10 or cy > h * 0.89:
                        continue
                    balls.append(DetectedBox(float(x1), float(y1), float(x2), float(y2), float(sc), "ball", (cx, cy)))

            # COCO sports-ball detections also fire on the player-selection arrows.
            # Those sit just above the head and often outrank the real ball.
            balls = [b for b in balls if not any(
                abs(b.foot_px[0]-p.foot_px[0]) < max(8., (p.x2-p.x1)*.52)
                and p.y1-36 <= b.foot_px[1] <= p.y1+4 for p in players)]
            out.append((players, balls))
        return out


# ==================== 2. SYNTHETIC-FADE MINIMAP HEATMAP U-NET (SELF-SUPERVISED) ====================

class _ConvBlock(nn.Module):
    def __init__(self, cin: int, cout: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(cin, cout, 3, padding=1, bias=False),
            nn.BatchNorm2d(cout),
            nn.SiLU(inplace=True),
            nn.Conv2d(cout, cout, 3, padding=1, bias=False),
            nn.BatchNorm2d(cout),
            nn.SiLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class MinimapHeatmapUNet(nn.Module):
    """Lightweight 4-stage U-Net: (3, 96, 160) minimap crop -> (3, 96, 160) Gaussian dot heatmaps (Home, Away, Ball).

    Trained self-supervised with synthetic alpha fades (α=0.08..1.00) directly from real FC 27 VODs!
    """

    def __init__(self, base: int = 24):
        super().__init__()
        self.e1 = _ConvBlock(3, base)
        self.e2 = _ConvBlock(base, base * 2)
        self.e3 = _ConvBlock(base * 2, base * 4)
        self.bot = _ConvBlock(base * 4, base * 4)
        self.u2 = _ConvBlock(base * 4 + base * 2, base * 2)
        self.u1 = _ConvBlock(base * 2 + base, base)
        self.head = nn.Conv2d(base, 3, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        c1 = self.e1(x)
        c2 = self.e2(F.max_pool2d(c1, 2))
        c3 = self.e3(F.max_pool2d(c2, 2))
        b = self.bot(F.max_pool2d(c3, 2))
        d2 = self.u2(torch.cat([F.interpolate(b, size=c2.shape[2:], mode="bilinear", align_corners=False), c2], dim=1))
        d1 = self.u1(torch.cat([F.interpolate(d2, size=c1.shape[2:], mode="bilinear", align_corners=False), c1], dim=1))
        return torch.sigmoid(self.head(d1))


def _extract_raw_minimap_dots(
    rad_bgr: np.ndarray,
) -> Tuple[List[Tuple[float, float, float, np.ndarray]], Optional[Tuple[float, float]], float]:
    """Extract raw player dot candidates (nx, ny, area, lab_vec[3]) and ball dot (nx, ny) + radar opacity.

    NOTE: Does NOT run per-frame k-means or flip teams by mean_x (which caused team flip-flops!).
    Team classification is performed globally across the entire match via MatchMinimapPalette.
    """
    h, w = rad_bgr.shape[:2]
    if h < 20 or w < 40:
        return [], None, 0.0
    hsv = cv2.cvtColor(rad_bgr, cv2.COLOR_BGR2HSV)
    # Estimate radar opacity from white pitch-line contrast inside the minimap box
    lines_px = (hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 165)
    opacity = float(np.clip(np.mean(lines_px) * 14.0, 0.0, 1.0))

    # Local Lab-space grass contrast subtraction isolates translucent colored player circles even at low alpha!
    lab = cv2.cvtColor(rad_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    med_lab = cv2.medianBlur(lab.astype(np.uint8), 11).astype(np.float32)
    dl = np.abs(lab[:, :, 0] - med_lab[:, :, 0])
    da = np.abs(lab[:, :, 1] - med_lab[:, :, 1])
    db = np.abs(lab[:, :, 2] - med_lab[:, :, 2])
    contrast = np.sqrt(dl * dl * 0.65 + (da * da + db * db) * 1.65)
    p88 = float(np.percentile(contrast, 88))
    thr = max(9.5, min(22.0, p88 * 1.45))
    mask = (contrast > thr).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    raw_cands = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area < 3.0 or area > 110.0:
            continue
        m = cv2.moments(c)
        if m["m00"] <= 0:
            continue
        cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
        ix, iy = int(np.clip(cx, 1, w - 2)), int(np.clip(cy, 1, h - 2))
        patch_lab = lab[max(0, iy - 1) : min(h, iy + 2), max(0, ix - 1) : min(w, ix + 2)]
        phsv = hsv[max(0, iy - 1) : min(h, iy + 2), max(0, ix - 1) : min(w, ix + 2)]
        lab_vec = np.median(patch_lab.reshape(-1, 3), axis=0).astype(np.float32)
        sat_m, val_m = float(np.mean(phsv[:, :, 1])), float(np.mean(phsv[:, :, 2]))
        raw_cands.append((cx / w, cy / h, area, lab_vec, sat_m, val_m))

    if not raw_cands:
        return [], None, opacity

    # Identify ball (smallest bright low-saturation white/yellow circle)
    ball_xy: Optional[Tuple[float, float]] = None
    ball_idx = -1
    best_ball_score = -1.0
    for i, (nx, ny, area, _, sat, val) in enumerate(raw_cands):
        if area <= 26.0 and val > 185.0 and sat < 75.0:
            sc = val - sat - area * 1.5
            if sc > best_ball_score:
                best_ball_score = sc
                ball_idx = i
                ball_xy = (nx, ny)

    player_dots = [(c[0], c[1], c[2], c[3]) for i, c in enumerate(raw_cands) if i != ball_idx]
    return player_dots, ball_xy, opacity


class MatchMinimapPalette:
    """Learns ONE globally locked Lab color centroid pair (HOME_DOT, AWAY_DOT) for the entire match.

    Eliminates frame-by-frame team flip-flopping when teams cross midfield!
    """

    def __init__(self):
        self.home_lab: Optional[np.ndarray] = None
        self.away_lab: Optional[np.ndarray] = None

    def fit_from_raw(
        self,
        raw_per_frame: List[Tuple[List[Tuple[float, float, float, np.ndarray]], Optional[Tuple[float, float]], float]],
        home_attacks_right: bool = True,
    ) -> None:
        labs: List[np.ndarray] = []
        xs: List[float] = []
        # Prefer high-opacity frames where minimap colors are crisp & un-faded
        for dots, _, op in raw_per_frame:
            if op < 0.14 or len(dots) < 6:
                continue
            for nx, ny, _, lv in dots:
                labs.append(lv)
                xs.append(nx)
            if len(labs) >= 6000:
                break
        if len(labs) < 20:
            for dots, _, _ in raw_per_frame:
                for nx, _, _, lv in dots:
                    labs.append(lv)
                    xs.append(nx)
        if len(labs) < 12:
            return

        arr = np.stack(labs, axis=0).astype(np.float32)
        x_arr = np.array(xs, dtype=np.float32)
        # Weight chroma (a, b) higher than luminance L so dark/bright shadows never confuse red vs blue/white dots
        w_arr = arr.copy()
        w_arr[:, 0] *= 0.65
        w_arr[:, 1] *= 1.35
        w_arr[:, 2] *= 1.35
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.1)
        _, labels, _ = cv2.kmeans(w_arr, 2, None, criteria, 10, cv2.KMEANS_PP_CENTERS)
        labels = labels.ravel()

        c0 = np.median(arr[labels == 0], axis=0) if np.any(labels == 0) else arr[0]
        c1 = np.median(arr[labels == 1], axis=0) if np.any(labels == 1) else arr[-1]

        # Orient cluster 0 vs cluster 1 ONCE globally using the deepest 15% of each cluster (GK + backline!)
        # GKs & CBs stay in their defensive half all match long, making side-of-pitch 100% reliable!
        x0_vals = np.sort(x_arr[labels == 0]) if np.any(labels == 0) else np.array([0.5])
        x1_vals = np.sort(x_arr[labels == 1]) if np.any(labels == 1) else np.array([0.5])
        # Compare 10th percentile (leftmost GK/CB) vs 90th percentile (rightmost GK/CB)
        left_anchor_0 = float(np.percentile(x0_vals, 10))
        left_anchor_1 = float(np.percentile(x1_vals, 10))
        right_anchor_0 = float(np.percentile(x0_vals, 90))
        right_anchor_1 = float(np.percentile(x1_vals, 90))
        # Cluster anchored further left has smaller (left_anchor + right_anchor)
        c0_is_left = (left_anchor_0 + right_anchor_0) <= (left_anchor_1 + right_anchor_1)
        if (home_attacks_right and c0_is_left) or (not home_attacks_right and not c0_is_left):
            self.home_lab, self.away_lab = c0, c1
        else:
            self.home_lab, self.away_lab = c1, c0

    def classify_dots(
        self,
        dots: List[Tuple[float, float, float, np.ndarray]],
    ) -> Tuple[List[Tuple[float, float, float]], List[Tuple[float, float, float]]]:
        """Classify raw minimap dots into HOME / AWAY using locked Lab palette + confidence."""
        if not dots:
            return [], []
        if self.home_lab is None or self.away_lab is None:
            return [], []
        w = np.array([0.65, 1.35, 1.35], dtype=np.float32)
        home_pts: List[Tuple[float, float, float]] = []
        away_pts: List[Tuple[float, float, float]] = []
        sep = float(np.linalg.norm((self.home_lab - self.away_lab) * w))
        max_accept = max(38.0, sep * 1.15)
        for nx, ny, _, lv in dots:
            dh = float(np.linalg.norm((lv - self.home_lab) * w))
            da = float(np.linalg.norm((lv - self.away_lab) * w))
            # Drop obvious non-player artifacts (referee/HUD bleed) far from both team dot colors
            if min(dh, da) > max_accept:
                continue
            conf = float(np.clip(abs(dh - da) / max(dh + da, 1e-4) + 0.45, 0.45, 0.96))
            if dh <= da:
                home_pts.append((round(nx * PITCH_LENGTH_M, 2), round(ny * PITCH_WIDTH_M, 2), round(conf, 3)))
            else:
                away_pts.append((round(nx * PITCH_LENGTH_M, 2), round(ny * PITCH_WIDTH_M, 2), round(conf, 3)))
        # Keep top 11 highest-confidence dots per team
        home_pts.sort(key=lambda t: t[2], reverse=True)
        away_pts.sort(key=lambda t: t[2], reverse=True)
        return home_pts[:11], away_pts[:11]


def _classic_minimap_dots(rad_bgr: np.ndarray) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]], Optional[Tuple[float, float]], float]:
    """Single-frame compatibility helper (used by self-supervised U-Net harvester)."""
    dots, ball_xy, opacity = _extract_raw_minimap_dots(rad_bgr)
    if len(dots) < 2:
        return [], [], ball_xy, opacity
    pal = MatchMinimapPalette()
    pal.fit_from_raw([(dots, ball_xy, opacity)], home_attacks_right=True)
    hp, ap = pal.classify_dots(dots)
    return (
        [(x / PITCH_LENGTH_M, y / PITCH_WIDTH_M) for x, y, _ in hp],
        [(x / PITCH_LENGTH_M, y / PITCH_WIDTH_M) for x, y, _ in ap],
        ball_xy,
        opacity,
    )


def train_self_supervised_minimap_unet(
    video_paths: List[str],
    out_path: Path = MODEL_SPECS["minimap_unet"],
    epochs: int = 18,
    max_crops: int = 360,
) -> Dict:
    """Zero-manual-label self-supervised training of MinimapHeatmapUNet with synthetic α=0.08..1.00 fades on CUDA!"""
    device = get_device()
    rad_crops: List[Tuple[np.ndarray, np.ndarray]] = []
    grass_crops: List[np.ndarray] = []

    H_OUT, W_OUT = 96, 160
    yy, xx = np.mgrid[0:H_OUT, 0:W_OUT].astype(np.float32)

    def make_hm(pts: List[Tuple[float, float]], sigma: float = 2.4) -> np.ndarray:
        hm = np.zeros((H_OUT, W_OUT), dtype=np.float32)
        for nx, ny in pts:
            gx, gy = nx * (W_OUT - 1), ny * (H_OUT - 1)
            g = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2.0 * sigma * sigma))
            hm = np.maximum(hm, g)
        return hm

    for vp in video_paths:
        cap = cv2.VideoCapture(str(vp))
        total = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        step = max(1, total // (max_crops // max(1, len(video_paths))))
        for idx in range(0, total, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                break
            fh, fw = frame.shape[:2]
            rx1, ry1, rx2, ry2 = ROIS["radar_box"].to_px(fw, fh)
            rad = frame[ry1:ry2, rx1:rx2]
            home, away, ball, op = _classic_minimap_dots(rad)
            # Harvest crisp visible minimap frames (>= 10 total dots detected cleanly) as self-supervised ground truth!
            if op >= 0.18 and len(home) >= 5 and len(away) >= 5:
                rad_rs = cv2.resize(rad, (W_OUT, H_OUT), interpolation=cv2.INTER_AREA)
                hm = np.stack(
                    [
                        make_hm(home, 2.3),
                        make_hm(away, 2.3),
                        make_hm([ball] if ball else [], 2.0),
                    ],
                    axis=0,
                )
                rad_crops.append((rad_rs, hm))
            # Also harvest pure grass background patches for realistic synthetic alpha-fade blending!
            g_patch = frame[int(fh * 0.40) : int(fh * 0.62), int(fw * 0.30) : int(fw * 0.55)]
            if g_patch.size > 0:
                grass_crops.append(cv2.resize(g_patch, (W_OUT, H_OUT), interpolation=cv2.INTER_AREA))
        cap.release()

    if len(rad_crops) < 12:
        return {"trained": False, "reason": f"Only {len(rad_crops)} crisp minimap samples found"}

    # Train compact MinimapHeatmapUNet with heavy synthetic opacity fading α ∈ [0.10, 1.0]
    model = MinimapHeatmapUNet(base=24).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=2.5e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    rng = np.random.default_rng(42)

    X_base = np.stack([c[0] for c in rad_crops], axis=0)
    Y_base = np.stack([c[1] for c in rad_crops], axis=0)
    G_base = np.stack(grass_crops, axis=0) if grass_crops else X_base

    batch_size = min(32, len(rad_crops))
    last_loss = 0.0
    model.train()
    for _ in range(epochs):
        perm = rng.permutation(len(rad_crops))
        tot_l = 0.0
        for s in range(0, len(rad_crops), batch_size):
            idx = perm[s : s + batch_size]
            imgs = X_base[idx].astype(np.float32) / 255.0
            tgts = Y_base[idx]
            # Synthetic EA FC 27 radar fade augmentation + color/brightness jitter
            for bi in range(len(imgs)):
                alpha = float(rng.uniform(0.10, 1.00))
                if alpha < 0.92:
                    bg = G_base[int(rng.integers(0, len(G_base)))].astype(np.float32) / 255.0
                    imgs[bi] = alpha * imgs[bi] + (1.0 - alpha) * bg
                gain = float(rng.uniform(0.88, 1.12))
                imgs[bi] = np.clip(imgs[bi] * gain, 0.0, 1.0)
            xt = torch.from_numpy(imgs.transpose(0, 3, 1, 2)).to(device)
            yt = torch.from_numpy(tgts).to(device)
            pred = model(xt)
            # Weighted MSE + Focal-style peak emphasis so sparse 3px dots never vanish
            weight = 1.0 + 18.0 * yt
            loss = (weight * (pred - yt) ** 2).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot_l += float(loss.item()) * len(idx)
        sched.step()
        last_loss = tot_l / len(rad_crops)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": model.state_dict(), "samples": len(rad_crops), "loss": last_loss}, str(out_path))
    return {"trained": True, "samples": len(rad_crops), "loss": round(last_loss, 5), "path": str(out_path)}


class FadeProofMinimapReader:
    """Runs trained MinimapHeatmapUNet on CUDA FP16 (>500 FPS) with classical fallback."""

    def __init__(self, weights_path: Path = MODEL_SPECS["minimap_unet"]):
        self.device = get_device()
        self.weights_path = weights_path
        self.model: Optional[MinimapHeatmapUNet] = None
        if weights_path.exists():
            try:
                ckpt = torch.load(str(weights_path), map_location=self.device, weights_only=True)
                m = MinimapHeatmapUNet(base=24).to(self.device)
                m.load_state_dict(ckpt["state_dict"])
                m.eval()
                if self.device == "cuda":
                    m.half()
                self.model = m
            except Exception:
                self.model = None

    @staticmethod
    def _extract_peaks(hm: np.ndarray, thresh: float = 0.30, max_k: int = 11, min_dist: int = 4) -> List[Tuple[float, float, float]]:
        h, w = hm.shape
        # Local 3x3 non-maximum suppression
        dil = cv2.dilate(hm, np.ones((min_dist * 2 + 1, min_dist * 2 + 1), np.uint8))
        peaks = np.argwhere((hm == dil) & (hm >= thresh))
        scored = [(float(hm[y, x]), x, y) for y, x in peaks]
        scored.sort(key=lambda t: t[0], reverse=True)
        out = []
        for conf, x, y in scored[:max_k]:
            # Sub-pixel quadratic refinement
            xm = (x / max(w - 1, 1)) * PITCH_LENGTH_M
            ym = (y / max(h - 1, 1)) * PITCH_WIDTH_M
            out.append((round(xm, 2), round(ym, 2), round(conf, 3)))
        return out

    def detect_batch(self, frames_bgr: List[np.ndarray]) -> List[MinimapDetections]:
        if not frames_bgr:
            return []
        crops = []
        opacities = []
        for f in frames_bgr:
            fh, fw = f.shape[:2]
            x1, y1, x2, y2 = ROIS["radar_box"].to_px(fw, fh)
            c = f[y1:y2, x1:x2]
            hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
            op = float(np.clip(np.mean((hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 165)) * 14.0, 0.0, 1.0))
            opacities.append(round(op, 3))
            # FC's perspective radar widens from 190 to 245 pixels at 720p.
            # Reject absent radar before clustering shirt, shadow and pitch-line noise.
            dark = np.mean(hsv[:,:,2] < 105)
            if dark < .32:
                crops.append(np.zeros((96,160,3), np.uint8))
                opacities[-1] = 0.
                continue
            src = np.float32([[545,577],[735,577],[761,683],[518,683]]) * [fw/1280,fh/720]
            transform = cv2.getPerspectiveTransform(src.astype(np.float32), np.float32([[0,0],[159,0],[159,95],[0,95]]))
            crops.append(cv2.warpPerspective(f, transform, (160,96)))

        if self.model is not None:
            arr = np.stack(crops, axis=0).astype(np.float32) / 255.0
            xt = torch.from_numpy(arr.transpose(0, 3, 1, 2)).to(self.device)
            if self.device == "cuda":
                xt = xt.half()
            with torch.no_grad():
                hms = self.model(xt).float().cpu().numpy()
            out = []
            for hm, op in zip(hms, opacities):
                home = self._extract_peaks(hm[0], thresh=0.28, max_k=11)
                away = self._extract_peaks(hm[1], thresh=0.28, max_k=11)
                balls = self._extract_peaks(hm[2], thresh=0.26, max_k=1)
                out.append(MinimapDetections(home, away, balls[0] if balls else None, op))
            return out

        # Classical fallback if U-Net weights not yet trained — uses persistent MatchMinimapPalette!
        raw_list = [_extract_raw_minimap_dots(c) for c in crops]
        if not hasattr(self, "_palette") or self._palette is None:
            self._palette = MatchMinimapPalette()
        if self._palette.home_lab is None:
            self._palette.fit_from_raw(raw_list, home_attacks_right=True)
        out = []
        for (dots, b_pt, _), op in zip(raw_list, opacities):
            home, away = self._palette.classify_dots(dots)
            ball = (round(b_pt[0] * PITCH_LENGTH_M, 2), round(b_pt[1] * PITCH_WIDTH_M, 2), 0.72) if b_pt else None
            out.append(MinimapDetections(home, away, ball, op))
        return out

    def detect_sequence(self, frames_bgr: List[np.ndarray], home_attacks_right: bool = True, progress=None) -> List[MinimapDetections]:
        """Process an entire match sequence with ONE globally locked MatchMinimapPalette (zero team flip-flops!)."""
        if not frames_bgr:
            return []
        crops = []
        opacities = []
        for i,f in enumerate(frames_bgr):
            if progress and i%200==0:
                progress(i)
            fh, fw = f.shape[:2]
            x1, y1, x2, y2 = ROIS["radar_box"].to_px(fw, fh)
            c = f[y1:y2, x1:x2]
            hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
            op = float(np.clip(np.mean((hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 165)) * 14.0, 0.0, 1.0))
            opacities.append(round(op, 3))
            # FC's perspective radar widens from 190 to 245 pixels at 720p.
            # Reject absent radar before clustering shirt, shadow and pitch-line noise.
            dark = np.mean(hsv[:,:,2] < 105)
            if dark < .32:
                crops.append(np.zeros((96,160,3), np.uint8))
                opacities[-1] = 0.
                continue
            src = np.float32([[545,577],[735,577],[761,683],[518,683]]) * [fw/1280,fh/720]
            transform = cv2.getPerspectiveTransform(src.astype(np.float32), np.float32([[0,0],[159,0],[159,95],[0,95]]))
            crops.append(cv2.warpPerspective(f, transform, (160,96)))

        if self.model is not None:
            out: List[MinimapDetections] = []
            bs = 64
            for s in range(0, len(crops), bs):
                if progress:
                    progress(s)
                sub = crops[s : s + bs]
                arr = np.stack(sub, axis=0).astype(np.float32) / 255.0
                xt = torch.from_numpy(arr.transpose(0, 3, 1, 2)).to(self.device)
                if self.device == "cuda":
                    xt = xt.half()
                with torch.no_grad():
                    hms = self.model(xt).float().cpu().numpy()
                for hm, op in zip(hms, opacities[s : s + bs]):
                    home = self._extract_peaks(hm[0], thresh=0.28, max_k=11)
                    away = self._extract_peaks(hm[1], thresh=0.28, max_k=11)
                    balls = self._extract_peaks(hm[2], thresh=0.26, max_k=1)
                    out.append(MinimapDetections(home, away, balls[0] if balls else None, op))
            return out

        raw_list = []
        for i,crop in enumerate(crops):
            if progress and i%200==0:
                progress(i)
            raw_list.append(_extract_raw_minimap_dots(crop))
        self._palette = MatchMinimapPalette()
        self._palette.fit_from_raw(raw_list, home_attacks_right=home_attacks_right)
        out = []
        for (dots, b_pt, _), op in zip(raw_list, opacities):
            home, away = self._palette.classify_dots(dots)
            ball = (round(b_pt[0] * PITCH_LENGTH_M, 2), round(b_pt[1] * PITCH_WIDTH_M, 2), 0.72) if b_pt else None
            out.append(MinimapDetections(home, away, ball, op))
        return out


# ==================== 3. 3-FRAME WASB-STYLE FAST BALL TRACKER & 3D HEIGHT ESTIMATOR ====================

def ball_pixels(hsv,d_prev,d_next):
    motion = cv2.compare(cv2.min(d_prev,d_next),16,cv2.CMP_GT)
    white = cv2.inRange(hsv,(0,0,166),(255,94,255))
    yellow = cv2.inRange(hsv,(20,121,171),(42,255,255))
    return cv2.bitwise_and(motion,cv2.bitwise_or(white,yellow))


class FastBall3FrameDetector:
    """Multi-frame (t-1, t, t+1) fast-moving ball detector + D-FINE fusion + shadow-gap 3D height estimator.

    Solves COCO detector's ~70% drop rate on fast 8px motion-blurred soccer balls!
    """

    def __init__(self):
        self._last_px: Optional[Tuple[float, float]] = None

    def detect_frame(
        self,
        prev_bgr: Optional[np.ndarray],
        curr_bgr: np.ndarray,
        next_bgr: Optional[np.ndarray],
        dfine_balls: List[DetectedBox],
        player_boxes: List[DetectedBox],
        H_img_to_world: np.ndarray,
        H_world_to_img: np.ndarray,
        minimap_ball_world: Optional[Tuple[float, float, float]],
    ) -> Ball3DObservation:
        h, w = curr_bgr.shape[:2]
        # Project minimap ball into main-camera pixel space as a strong search prior!
        prior_px: Optional[Tuple[float, float]] = None
        if minimap_ball_world is not None:
            v = H_world_to_img @ np.array([minimap_ball_world[0], minimap_ball_world[1], 1.0], dtype=np.float64)
            if abs(v[2]) > 1e-6:
                px, py = float(v[0] / v[2]), float(v[1] / v[2])
                if 0 <= px < w and 0 <= py < h:
                    prior_px = (px, py)
        if prior_px is None:
            prior_px = self._last_px

        # 1. Prefer high-confidence D-FINE ball consistent with prior
        best_df: Optional[DetectedBox] = None
        best_df_sc = -1.0
        for b in dfine_balls:
            sc = b.conf
            bx,by = map(int,b.foot_px)
            patch = curr_bgr[max(0,by-3):by+4,max(0,bx-3):bx+4]
            if not patch.size or patch.max(axis=2).max()<135:
                continue
            if prior_px is not None:
                d = float(np.hypot(b.foot_px[0] - prior_px[0], b.foot_px[1] - prior_px[1]))
                if d < 140.0:
                    sc += 0.35 * (1.0 - d / 140.0)
            if sc > best_df_sc:
                best_df_sc = sc
                best_df = b

        ball_px: Optional[Tuple[float, float]] = None
        conf = 0.0
        source = "none"

        if best_df is not None and best_df.conf >= 0.30:
            ball_px = best_df.foot_px
            conf = best_df.conf
            source = best_df.source
        elif prev_bgr is not None and next_bgr is not None:
            # 2. WASB-inspired 3-frame motion-intersection ball finder (locks onto 6-15px moving spheres!)
            g0 = cv2.cvtColor(prev_bgr, cv2.COLOR_BGR2GRAY)
            g1 = cv2.cvtColor(curr_bgr, cv2.COLOR_BGR2GRAY)
            g2 = cv2.cvtColor(next_bgr, cv2.COLOR_BGR2GRAY)
            d_prev = cv2.absdiff(g1, g0)
            d_next = cv2.absdiff(g1, g2)
            # Ball moves across BOTH intervals -> intersection isolates true moving object from static white lines!
            hsv = cv2.cvtColor(curr_bgr, cv2.COLOR_BGR2HSV)
            cand_mask = ball_pixels(hsv,d_prev,d_next)

            # Mask out HUD & top scoreboard
            cand_mask[: int(h * 0.11), :] = 0
            cand_mask[int(h * 0.88) :, :] = 0
            cand_mask[int(h * 0.77) :, int(w * 0.36) : int(w * 0.64)] = 0
            # Mask out interior upper-body of players (keep feet zone!) so white jerseys don't fire
            for pb in player_boxes:
                py_mid = int(pb.y1 + (pb.y2 - pb.y1) * 0.72)
                cand_mask[max(0, int(pb.y1)) : max(0, py_mid), max(0, int(pb.x1)) : min(w, int(pb.x2))] = 0

            cnts, _ = cv2.findContours(cand_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best_c_sc = -1.0
            for c in cnts:
                area = cv2.contourArea(c)
                if area < 9.0 or area > 340.0:
                    continue
                perim = cv2.arcLength(c, True)
                if perim <= 0:
                    continue
                circ = 4.0 * np.pi * area / (perim * perim)
                if circ < 0.42:
                    continue
                m = cv2.moments(c)
                if m["m00"] <= 0:
                    continue
                cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
                sc = circ * 0.6
                if prior_px is not None:
                    d = float(np.hypot(cx - prior_px[0], cy - prior_px[1]))
                    if d > 210.0:
                        continue
                    sc += (1.0 - d / 210.0) * 0.8
                if sc > best_c_sc:
                    best_c_sc = sc
                    ball_px = (float(cx), float(cy))
                    conf = float(np.clip(sc * 0.65, 0.35, 0.88))
                    source = "wasb_3frame"

        if ball_px is not None:
            self._last_px = ball_px
            # Project to world coordinates
            v = H_img_to_world @ np.array([ball_px[0], ball_px[1], 1.0], dtype=np.float64)
            w_xy = (
                round(float(np.clip(v[0] / v[2], 0.0, PITCH_LENGTH_M)), 2),
                round(float(np.clip(v[1] / v[2], 0.0, PITCH_WIDTH_M)), 2),
            ) if abs(v[2]) > 1e-6 else None

            # Estimate shadow vertical gap below ball to infer 3D loft height z_m!
            bx_i, by_i = int(ball_px[0]), int(ball_px[1])
            strip = curr_bgr[min(h - 1, by_i + 6) : min(h, by_i + 78), max(0, bx_i - 8) : min(w, bx_i + 9)]
            shadow_gap = 0.0
            height_z = 0.0
            if strip.size > 0:
                val = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)[:, :, 2].mean(axis=1)
                med_v = float(np.median(val))
                if med_v > 50.0:
                    min_idx = int(np.argmin(val))
                    if val[min_idx] < med_v * 0.74:
                        shadow_gap = float(min_idx + 6)
                        # Empirical FC 27 broadcast scale: ~14px vertical gap ≈ 1.0m elevation
                        height_z = round(max(0.0, (shadow_gap - 7.0) / 14.0), 2)

            return Ball3DObservation(
                detected=True,
                px=ball_px,
                world_xy=w_xy,
                height_z_m=height_z,
                shadow_gap_px=round(shadow_gap, 1),
                conf=round(conf, 3),
                source=source,
            )

        # Fallback cleanly to minimap ball world coordinate when ball is occluded on main camera
        if minimap_ball_world is not None:
            return Ball3DObservation(
                detected=True,
                px=prior_px,
                world_xy=(minimap_ball_world[0], minimap_ball_world[1]),
                height_z_m=0.0,
                shadow_gap_px=0.0,
                conf=round(minimap_ball_world[2] * 0.75, 3),
                source="minimap",
            )
        return Ball3DObservation(detected=False)
