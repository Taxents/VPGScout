"""Stage 3: Joint Team-Aware BoT-SORT + DINOv2-Small Re-ID + Torso/Shorts/DINOv2 Kit Classifier + Anti-Teleport 22-Player EKF/RTS Sensor Fusion & Global Tracklet Stitcher."""
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
import torch

from .config import MAX_BALL_SPEED_MS, MAX_PLAYER_SPEED_MS, MODEL_SPECS, PITCH_LENGTH_M, PITCH_WIDTH_M, get_device
from .stage1_calibration import FrameCalibration, project_point
from .stage2_detectors import Ball3DObservation, DetectedBox, MinimapDetections


def join_distance(a,b,positions,fps):
    if b["start_f"]<a["start_f"]:
        a,b=b,a
    if a["end_f"]>=b["start_f"]:return None
    dt=(positions[b["start_f"]]-positions[a["end_f"]])/fps
    if not 0<dt<=1:return None
    left,right=a["obs"][a["end_f"]],b["obs"][b["start_f"]]
    dist=float(np.hypot(left[0]-right[0],left[1]-right[1]))
    return dist if dist<=1.25+13*dt else None


@dataclass
class FusedPlayer:
    track_id: int
    team: str               # "HOME" | "AWAY"
    is_gk: bool
    x_m: float
    y_m: float
    vx_m_s: float
    vy_m_s: float
    speed_m_s: float
    source: str             # "fused_cam_radar" | "main_cam" | "minimap_unet" | "rts_imputed"
    cam_box: Optional[Tuple[float, float, float, float]] = None
    reid_emb: Optional[np.ndarray] = None
    username: str = ""
    role_label: str = ""
    id_conf: float = 0.0


@dataclass
class FusedBall:
    x_m: float
    y_m: float
    z_m: float
    vx_m_s: float
    vy_m_s: float
    speed_m_s: float
    px: Optional[Tuple[float, float]]
    source: str


@dataclass
class TrackedWorldFrame:
    frame_idx: int
    timestamp_s: float
    is_live: bool
    calibration_err_m: float
    calibration_method: str
    radar_opacity: float
    home_players: List[FusedPlayer] = field(default_factory=list)
    away_players: List[FusedPlayer] = field(default_factory=list)
    ball: Optional[FusedBall] = None
    # A flat radar ball often covers the controller's marker.
    control_track: Optional[int] = None


# ==================== 1. DINOv2-SMALL APPEARANCE RE-ID & JOINT KIT CLASSIFIER ====================

class DinoV2ReIDExtractor:
    """Extracts 384-d L2-normalized DINOv2-ViT-S/14 visual embeddings + 6D jersey+shorts Lab vectors on CUDA FP16."""

    def __init__(self, model_id: Optional[str] = None):
        self.model_id = model_id or str(MODEL_SPECS["reid_hf"])
        self.device = get_device()
        self.processor = None
        self.model = None

    def load(self) -> None:
        if self.model is not None:
            return
        from transformers import AutoImageProcessor, AutoModel

        self.processor = AutoImageProcessor.from_pretrained(self.model_id, local_files_only=True)
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModel.from_pretrained(self.model_id, dtype=dtype, local_files_only=True).to(self.device).eval()

    def unload(self) -> None:
        self.model = None
        self.processor = None

    @staticmethod
    def _region_lab(region_bgr: np.ndarray) -> np.ndarray:
        if region_bgr.size == 0:
            return np.zeros(3, dtype=np.float32)
        hsv = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2HSV)
        non_grass = ~((hsv[:, :, 0] >= 26) & (hsv[:, :, 0] <= 72) & (hsv[:, :, 1] >= 45))
        lab = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        pts = lab[non_grass]
        if len(pts) < 8:
            pts = lab.reshape(-1, 3)
        return np.median(pts, axis=0).astype(np.float32)

    @classmethod
    def _kit_lab6(cls, crop_bgr: np.ndarray) -> np.ndarray:
        """Extract 6D [torso_Lab(3), shorts_Lab(3)] — much stronger team separation than torso alone!"""
        h, w = crop_bgr.shape[:2]
        if h < 12 or w < 8:
            return np.zeros(6, dtype=np.float32)
        torso = crop_bgr[int(h * 0.17) : int(h * 0.52), int(w * 0.24) : int(w * 0.76)]
        shorts = crop_bgr[int(h * 0.52) : int(h * 0.74), int(w * 0.24) : int(w * 0.76)]
        t_lab = cls._region_lab(torso)
        s_lab = cls._region_lab(shorts) if shorts.size > 0 else t_lab
        return np.concatenate([t_lab, s_lab], axis=0).astype(np.float32)

    def extract(self, frame_bgr: np.ndarray, boxes: List[DetectedBox], embed=True) -> Tuple[np.ndarray, np.ndarray]:
        """Return (reid_embs [N, 384], kit_lab6 [N, 6])."""
        if not boxes:
            return np.zeros((0, 384), dtype=np.float32), np.zeros((0, 6), dtype=np.float32)
        from PIL import Image

        h, w = frame_bgr.shape[:2]
        pil_crops = []
        labs = []
        for b in boxes:
            x1, y1 = max(0, int(b.x1)), max(0, int(b.y1))
            x2, y2 = min(w, int(b.x2)), min(h, int(b.y2))
            crop = frame_bgr[y1:y2, x1:x2]
            if crop.size == 0:
                crop = np.zeros((32, 16, 3), dtype=np.uint8)
            labs.append(self._kit_lab6(crop))
            if embed:
                pil_crops.append(Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)))
        if not embed:
            return np.empty((0,384),np.float32),np.stack(labs)
        self.load()

        inputs = self.processor(images=pil_crops, return_tensors="pt")
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        inputs = {k: (v.to(self.device, dtype=dtype) if v.is_floating_point() else v.to(self.device)) for k, v in inputs.items()}
        with torch.no_grad():
            out = self.model(**inputs)
            cls_emb = out.last_hidden_state[:, 0, :].float()
            cls_emb = torch.nn.functional.normalize(cls_emb, p=2, dim=-1)
        return cls_emb.cpu().numpy(), np.stack(labs, axis=0)


class UnsupervisedKitClassifier:
    """Joint DINOv2-Small + Torso/Shorts Lab Unsupervised Kit Classifier with Referee/GK Outlier Rejection.

    Combines:
      - Torso Lab (weighted chroma a,b > luminance L to resist stadium shadows)
      - Shorts Lab (breaks ties when two clubs share similar shirt tones)
      - DINOv2-Small 384-d visual kit prototypes (captures stripes, collars, socks & kit texture!)
    """

    LAB_WEIGHTS = np.array([0.65, 1.45, 1.45, 0.35, 0.70, 0.70], dtype=np.float32)

    def __init__(self):
        self.home_lab: Optional[np.ndarray] = None
        self.away_lab: Optional[np.ndarray] = None
        self.home_emb: Optional[np.ndarray] = None
        self.away_emb: Optional[np.ndarray] = None
        self.outlier_thresh: float = 55.0
        self._samples_lab: List[np.ndarray] = []
        self._samples_emb: List[np.ndarray] = []
        self._samples_x: List[float] = []

    def observe(self, lab6: np.ndarray, world_x_m: float, emb: Optional[np.ndarray] = None) -> None:
        if len(self._samples_lab) < 3000:
            # Support legacy 3-d Lab seamlessly
            v = lab6 if lab6.shape[0] == 6 else np.concatenate([lab6, lab6], axis=0)
            self._samples_lab.append(v.astype(np.float32))
            self._samples_x.append(float(world_x_m))
            if emb is not None:
                self._samples_emb.append(emb.astype(np.float32))

    def fit(self, home_attacks_right: bool = True) -> None:
        if len(self._samples_lab) < 20:
            return
        arr = np.stack(self._samples_lab, axis=0).astype(np.float32)
        xs = np.array(self._samples_x, dtype=np.float32)
        w_arr = arr * self.LAB_WEIGHTS[None, :]

        # Joint clustering feature: weighted Lab6 (scaled) + top-12 SVD components of DINOv2-S embeddings!
        has_emb = len(self._samples_emb) == len(self._samples_lab)
        if has_emb:
            embs = np.stack(self._samples_emb, axis=0).astype(np.float32)
            # Center & take top-12 principal kit axes via fast SVD
            embs_c = embs - embs.mean(axis=0, keepdims=True)
            try:
                _, _, vt = np.linalg.svd(embs_c[: min(len(embs_c), 1200)], full_matrices=False)
                emb_proj = (embs_c @ vt[:12].T) * 28.0
                feat = np.concatenate([w_arr, emb_proj], axis=1).astype(np.float32)
            except Exception:
                feat = w_arr
        else:
            embs = None
            feat = w_arr

        # Pass 1: K-Means (k=2) on outfield samples
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.1)
        _, labels, _ = cv2.kmeans(feat, 2, None, criteria, 10, cv2.KMEANS_PP_CENTERS)
        labels = labels.ravel()

        # Pass 2: Reject referee & GK outliers (furthest 8% from their cluster center) and recompute pure prototypes!
        c0_raw = np.median(w_arr[labels == 0], axis=0) if np.any(labels == 0) else w_arr[0]
        c1_raw = np.median(w_arr[labels == 1], axis=0) if np.any(labels == 1) else w_arr[-1]
        d0 = np.linalg.norm(w_arr - c0_raw[None, :], axis=1)
        d1 = np.linalg.norm(w_arr - c1_raw[None, :], axis=1)
        dmin = np.minimum(d0, d1)
        med_d = float(np.median(dmin))
        mad_d = float(np.median(np.abs(dmin - med_d))) + 1.0
        self.outlier_thresh = max(42.0, min(88.0, med_d + 3.6 * mad_d))
        inliers = dmin <= self.outlier_thresh

        m0 = inliers & (labels == 0)
        m1 = inliers & (labels == 1)
        if int(np.sum(m0)) < 5 or int(np.sum(m1)) < 5:
            m0 = labels == 0
            m1 = labels == 1

        lab0 = np.median(arr[m0], axis=0)
        lab1 = np.median(arr[m1], axis=0)

        emb0, emb1 = None, None
        if has_emb and embs is not None:
            e0 = np.mean(embs[m0], axis=0)
            e1 = np.mean(embs[m1], axis=0)
            n0, n1 = float(np.linalg.norm(e0)), float(np.linalg.norm(e1))
            emb0 = (e0 / n0) if n0 > 1e-6 else None
            emb1 = (e1 / n1) if n1 > 1e-6 else None

        # Orient cluster 0 vs 1 using robust 15th+85th percentile spatial anchor (deepest line / defenders)
        x0 = xs[m0] if np.any(m0) else np.array([52.5])
        x1 = xs[m1] if np.any(m1) else np.array([52.5])
        anchor0 = float(np.percentile(x0, 15) + np.percentile(x0, 85))
        anchor1 = float(np.percentile(x1, 15) + np.percentile(x1, 85))
        c0_is_left = anchor0 <= anchor1

        if (home_attacks_right and c0_is_left) or (not home_attacks_right and not c0_is_left):
            self.home_lab, self.away_lab = lab0, lab1
            self.home_emb, self.away_emb = emb0, emb1
        else:
            self.home_lab, self.away_lab = lab1, lab0
            self.home_emb, self.away_emb = emb1, emb0

    def flip_teams(self) -> None:
        self.home_lab, self.away_lab = self.away_lab, self.home_lab
        self.home_emb, self.away_emb = self.away_emb, self.home_emb

    def predict(self, lab6: np.ndarray, emb: Optional[np.ndarray] = None) -> Tuple[str, float]:
        if self.home_lab is None or self.away_lab is None:
            return "HOME", 0.5
        v = lab6 if lab6.shape[0] == 6 else np.concatenate([lab6, lab6], axis=0)
        dh = float(np.linalg.norm((v - self.home_lab) * self.LAB_WEIGHTS))
        da = float(np.linalg.norm((v - self.away_lab) * self.LAB_WEIGHTS))

        # Combine weighted Lab distance with DINOv2-S cosine similarity margin!
        emb_bonus_h = 0.0
        emb_bonus_a = 0.0
        if emb is not None and self.home_emb is not None and self.away_emb is not None:
            sh = float(np.dot(emb, self.home_emb))
            sa = float(np.dot(emb, self.away_emb))
            # Convert cosine distance into equivalent Lab units (~55 Lab units per 1.0 cosine diff)
            emb_bonus_h = (1.0 - sh) * 55.0
            emb_bonus_a = (1.0 - sa) * 55.0

        # Referee / GK outlier check on Lab color + DINOv2-S similarity
        if min(dh, da) > self.outlier_thresh:
            if emb is None or (self.home_emb is None) or max(float(np.dot(emb, self.home_emb)), float(np.dot(emb, self.away_emb))) < 0.72:
                return "REF_OR_GK", 0.35

        score_h = dh + 0.65 * emb_bonus_h
        score_a = da + 0.65 * emb_bonus_a
        if score_h <= score_a:
            conf = float(np.clip(score_a / max(score_h + score_a, 1e-4), 0.50, 0.99))
            return "HOME", conf
        conf = float(np.clip(score_h / max(score_h + score_a, 1e-4), 0.50, 0.99))
        return "AWAY", conf


# ==================== 2. 22-PLAYER EKF + RTS BIDIRECTIONAL SENSOR FUSION ====================

class _WorldEKFTrack:
    """4-state [x, y, vx, vy] world-coordinate Kalman track with DINOv2 Re-ID gallery, temporal team votes & RTS history."""

    def __init__(self, tid: int, team: str, x: float, y: float, is_ball: bool = False):
        self.id = tid
        self.team = team
        self.is_ball = is_ball
        self.is_gk = False
        self.x = np.array([x, y, 0.0, 0.0], dtype=np.float64)
        self.P = np.diag([1.6, 1.6, 6.0, 6.0])
        self.missed = 0
        self.hits = 1
        self.cam_hits = 0
        self.emb: Optional[np.ndarray] = None
        self.lab_ema: Optional[np.ndarray] = None
        self.home_team_score = 1.5 if team == "HOME" else 0.0
        self.away_team_score = 1.5 if team == "AWAY" else 0.0
        self.last_source = "minimap_unet"
        self.last_box: Optional[Tuple[float, float, float, float]] = None
        self.box_wh_ema: Optional[Tuple[float, float]] = None
        self.box_missed = 99
        # Full-track frame map for lossless post-stitching & RTS smoothing:
        # (frame_idx, x_filt, P_filt, x_pred, P_pred, F, observed, cam_box, source)
        self.rts_hist: List[Tuple[int, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool, Optional[Tuple[float, float, float, float]], str]] = []

    def vote_team(self, team_pred: str, weight: float) -> None:
        if self.is_ball or team_pred not in ("HOME", "AWAY"):
            return
        if team_pred == "HOME":
            self.home_team_score += weight
        else:
            self.away_team_score += weight
        # Allow early team correction during warm-up (hits < 8), then lock team to prevent mid-match flicker!
        if self.hits < 8:
            self.team = "HOME" if self.home_team_score >= self.away_team_score else "AWAY"

    def locked_team(self) -> str:
        if self.is_ball:
            return "BALL"
        return "HOME" if self.home_team_score >= self.away_team_score else "AWAY"

    def predict(self, dt: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        damp = 0.93 if self.is_ball else 0.88
        F = np.array([[1, 0, dt, 0], [0, 1, 0, dt], [0, 0, damp, 0], [0, 0, 0, damp]], dtype=np.float64)
        q_pos = 0.50 if self.is_ball else 0.16
        q_vel = 7.0 if self.is_ball else 2.2
        Q = np.diag([q_pos, q_pos, q_vel, q_vel]) * max(dt, 0.02)
        x_p = F @ self.x
        x_p[0] = float(np.clip(x_p[0], 0.0, PITCH_LENGTH_M))
        x_p[1] = float(np.clip(x_p[1], 0.0, PITCH_WIDTH_M))
        max_v = MAX_BALL_SPEED_MS if self.is_ball else MAX_PLAYER_SPEED_MS
        spd = float(np.hypot(x_p[2], x_p[3]))
        if spd > max_v:
            s = max_v / spd
            x_p[2] *= s
            x_p[3] *= s
        P_p = F @ self.P @ F.T + Q
        self.x = x_p
        self.P = P_p
        self.missed += 1
        self.box_missed += 1
        self.last_box = None
        return x_p.copy(), P_p.copy(), F

    def update(
        self,
        mx: float,
        my: float,
        r_var: float,
        source: str,
        emb: Optional[np.ndarray] = None,
        lab6: Optional[np.ndarray] = None,
        box: Optional[Tuple[float, float, float, float]] = None,
    ) -> None:
        H = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], dtype=np.float64)
        R = np.diag([r_var, r_var])
        z = np.array([mx, my], dtype=np.float64)
        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.x[0] = float(np.clip(self.x[0], 0.0, PITCH_LENGTH_M))
        self.x[1] = float(np.clip(self.x[1], 0.0, PITCH_WIDTH_M))
        self.P = (np.eye(4) - K @ H) @ self.P
        self.missed = 0
        self.hits += 1
        self.last_source = source
        if box is not None:
            self.last_box = box
            self.box_missed = 0
            self.cam_hits += 1
            bw, bh = float(box[2] - box[0]), float(box[3] - box[1])
            if self.box_wh_ema is None:
                self.box_wh_ema = (bw, bh)
            else:
                self.box_wh_ema = (0.8 * self.box_wh_ema[0] + 0.2 * bw, 0.8 * self.box_wh_ema[1] + 0.2 * bh)
        if emb is not None:
            if self.emb is None:
                self.emb = emb.copy()
            else:
                self.emb = 0.86 * self.emb + 0.14 * emb
                n = float(np.linalg.norm(self.emb))
                if n > 1e-6:
                    self.emb /= n
        if lab6 is not None:
            if self.lab_ema is None:
                self.lab_ema = lab6.copy()
            else:
                self.lab_ema = 0.85 * self.lab_ema + 0.15 * lab6

    def rts_smooth(self) -> Dict[int, Tuple[float, float, float, float]]:
        """Rauch-Tung-Striebel optimal backward smoother — eliminates forward Kalman lag & smoothly bridges fades!"""
        n = len(self.rts_hist)
        if n == 0:
            return {}
        xs = [self.rts_hist[i][1].copy() for i in range(n)]
        Ps = [self.rts_hist[i][2].copy() for i in range(n)]
        for k in range(n - 2, -1, -1):
            _, _, _, x_p_next, P_p_next, F_next, _, _, _ = self.rts_hist[k + 1]
            try:
                C = Ps[k] @ F_next.T @ np.linalg.inv(P_p_next + np.eye(4) * 1e-6)
                xs[k] = xs[k] + C @ (xs[k + 1] - x_p_next)
                xs[k][0] = float(np.clip(xs[k][0], 0.0, PITCH_LENGTH_M))
                xs[k][1] = float(np.clip(xs[k][1], 0.0, PITCH_WIDTH_M))
                Ps[k] = Ps[k] + C @ (Ps[k + 1] - P_p_next) @ C.T
            except np.linalg.LinAlgError:
                pass
        return {
            self.rts_hist[i][0]: (float(xs[i][0]), float(xs[i][1]), float(xs[i][2]), float(xs[i][3]))
            for i in range(n)
        }


class DualViewWorldTracker:
    """Fuses Main-Camera (D-FINE + BroadTrack + DINOv2-S Re-ID) and Match-Locked Minimap into 22 continuous world tracks."""

    def __init__(self, fps: float = 10.0, home_attacks_right: bool = True):
        self.fps = max(fps, 1.0)
        self.home_attacks_right = home_attacks_right
        self.kit_clf = UnsupervisedKitClassifier()
        self.tracks: Dict[int, _WorldEKFTrack] = {}
        self.ball_track: Optional[_WorldEKFTrack] = None
        self._pending_ball_relock: Optional[Tuple[float, float]] = None
        self._next_id = 1
        self._last_ts: Optional[float] = None
        self._cam_rad_bias = np.zeros(2, dtype=np.float64)  # Running smooth residual (cam - radar)
        self.id_switches = 0
        self.fused_updates = 0
        self.cam_only_updates = 0
        self.minimap_only_updates = 0

    def align_kit_polarity_with_minimap(
        self,
        calibs: List[FrameCalibration],
        cam_players: List[List[DetectedBox]],
        cam_embs: List[np.ndarray],
        cam_labs: List[np.ndarray],
        minimaps: List[MinimapDetections],
    ) -> None:
        """Cross-validate Main-Cam kit cluster polarity against Match-Locked Minimap dots!

        Prevents Main-Cam and Minimap from EVER disagreeing on which team is HOME vs AWAY!
        """
        same_votes = 0
        flip_votes = 0
        step = max(1, len(calibs) // 120)
        for i in range(0, len(calibs), step):
            mm = minimaps[i]
            if mm.radar_opacity < 0.14 or not cam_players[i]:
                continue
            rad_all = [(x, y, "HOME") for x, y, _ in mm.home_world] + [(x, y, "AWAY") for x, y, _ in mm.away_world]
            if len(rad_all) < 6:
                continue
            for j, b in enumerate(cam_players[i]):
                wx, wy = project_point(calibs[i].H_img_to_world, b.foot_px[0], b.foot_px[1])
                if not (0.0 <= wx <= PITCH_LENGTH_M and 0.0 <= wy <= PITCH_WIDTH_M):
                    continue
                pred_t, conf = self.kit_clf.predict(cam_labs[i][j], cam_embs[i][j] if j < len(cam_embs[i]) else None)
                if pred_t not in ("HOME", "AWAY") or conf < 0.62:
                    continue
                nearest = min(rad_all, key=lambda r: np.hypot(r[0] - wx, r[1] - wy))
                if np.hypot(nearest[0] - wx, nearest[1] - wy) <= 5.0:
                    if nearest[2] == pred_t:
                        same_votes += 1
                    else:
                        flip_votes += 1
        if flip_votes > same_votes * 1.25 and (same_votes + flip_votes) >= 20:
            self.kit_clf.flip_teams()

    def _spawn_safe(
        self,
        team: str,
        x: float,
        y: float,
        emb: Optional[np.ndarray] = None,
        lab6: Optional[np.ndarray] = None,
        box=None,
        src: str = "minimap_unet",
    ) -> Optional[_WorldEKFTrack]:
        """Anti-teleport track spawner: NEVER teleports an active track across the pitch!"""
        # 1. Check if a missed same-team track is genuinely nearby (<= 11m) — re-attach cleanly
        team_tracks = [t for t in self.tracks.values() if t.team == team]
        near_missed = [t for t in team_tracks if t.missed > 0 and np.hypot(t.x[0] - x, t.x[1] - y) <= 11.0]
        if near_missed:
            best = min(near_missed, key=lambda t: np.hypot(t.x[0] - x, t.x[1] - y))
            best.update(x, y, 1.2, src, emb=emb, lab6=lab6, box=box)
            return best

        # 2. Allow up to 24 candidate tracklets per team during online pass (Global Stitcher merges them to 11!)
        if len(team_tracks) < 24:
            t = _WorldEKFTrack(self._next_id, team, x, y)
            self._next_id += 1
            t.last_source = src
            if box is not None:
                t.last_box = box
                t.box_missed = 0
                t.cam_hits = 1
                t.box_wh_ema = (float(box[2] - box[0]), float(box[3] - box[1]))
            if emb is not None:
                t.emb = emb.copy()
            if lab6 is not None:
                t.lab_ema = lab6.copy()
            self.tracks[t.id] = t
            return t

        # 3. Only if pool is full (24), recycle a long-dead track (missed >= 4s) and RESET velocity so it never drags!
        dead = [t for t in team_tracks if t.missed >= int(self.fps * 4.0) and t.hits < 8]
        if dead:
            victim = max(dead, key=lambda t: (t.missed, -t.hits))
            victim.x = np.array([x, y, 0.0, 0.0], dtype=np.float64)
            victim.P = np.diag([1.8, 1.8, 6.0, 6.0])
            victim.missed = 0
            victim.last_source = src
            if box is not None:
                victim.last_box = box
                victim.box_missed = 0
            return victim
        return None

    def step_frame(
        self,
        frame_idx: int,
        timestamp_s: float,
        calib: FrameCalibration,
        cam_boxes: List[DetectedBox],
        cam_embs: np.ndarray,
        cam_labs: np.ndarray,
        minimap: MinimapDetections,
        ball_obs: Ball3DObservation,
        is_live: bool,
        frame_wh: Tuple[int, int] = (1280, 720),
    ) -> TrackedWorldFrame:
        dt = 1.0 / self.fps if self._last_ts is None else max(0.015, min(0.5, timestamp_s - self._last_ts))
        self._last_ts = timestamp_s

        # A long cut must not permanently retire every track in the bounded pool.
        if is_live:
            for tr in self.tracks.values():
                if tr.missed >= int(self.fps*8):
                    tr.x[2:] = 0
                    tr.missed = int(self.fps*7)
        # 1. Predict all active tracks
        preds: Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for tid, tr in self.tracks.items():
            preds[tid] = tr.predict(dt)

        # 2. Project ALL main-camera players to world meters + soft kit classification (NO hard team partition!)
        cam_obs: List[Tuple[str, float, float, float, Optional[np.ndarray], np.ndarray, Tuple[float, float, float, float]]] = []
        for i, b in enumerate(cam_boxes):
            wx, wy = project_point(calib.H_img_to_world, b.foot_px[0], b.foot_px[1])
            if not (-2.0 <= wx <= PITCH_LENGTH_M + 2.0 and -2.0 <= wy <= PITCH_WIDTH_M + 2.0):
                continue
            wx = float(np.clip(wx - self._cam_rad_bias[0], 0.0, PITCH_LENGTH_M))
            wy = float(np.clip(wy - self._cam_rad_bias[1], 0.0, PITCH_WIDTH_M))
            emb = cam_embs[i] if i < len(cam_embs) else None
            lab6 = cam_labs[i] if i < len(cam_labs) else np.zeros(6, dtype=np.float32)
            team, tconf = self.kit_clf.predict(lab6, emb)
            if team == "REF_OR_GK":
                # Keep GK near goal lines (x < 16m or x > 89m); drop midfield referee!
                if wx < 16.0:
                    team = "HOME" if self.home_attacks_right else "AWAY"
                    tconf = 0.80
                elif wx > PITCH_LENGTH_M - 16.0:
                    team = "AWAY" if self.home_attacks_right else "HOME"
                    tconf = 0.80
                else:
                    continue
            cam_obs.append((team, tconf, wx, wy, emb, lab6, (b.x1, b.y1, b.x2, b.y2)))

        updated_cam: set[int] = set()
        updated_rad: set[int] = set()

        # 3A. JOINT Team-Aware Main-Camera Hungarian Assignment (prevents 1-frame glare from breaking tracks or swapping teams!)
        active_tr = [t for t in self.tracks.values() if t.missed <= int(self.fps * 8.0)]
        if active_tr and cam_obs:
            cost = np.full((len(active_tr), len(cam_obs)), 999.0, dtype=np.float64)
            for r, tr in enumerate(active_tr):
                for c, (pred_team, tconf, wx, wy, emb, _, _) in enumerate(cam_obs):
                    d_m = float(np.hypot(tr.x[0] - wx, tr.x[1] - wy))
                    gate = 4.2 + min(tr.missed * 0.55, 5.5)
                    if d_m > gate:
                        continue
                    reid_d = (1.0 - float(np.dot(tr.emb, emb))) if tr.emb is not None and emb is not None else 0.30
                    # Soft team-mismatch penalty: prevents cross-team steals while tolerating single-frame shadow glare!
                    team_pen = 0.0 if pred_team == tr.team else (4.8 * tconf + (1.8 if tr.hits >= 6 else 0.0))
                    cost[r, c] = d_m + 3.0 * reid_d + team_pen

            ri, ci = linear_sum_assignment(cost)
            matched_c = set()
            for r, c in zip(ri, ci):
                if cost[r, c] < 10.5:
                    pred_team, tconf, wx, wy, emb, lab6, box = cam_obs[c]
                    tr = active_tr[r]
                    r_var = max(0.22, min(1.3, calib.reproj_err_m ** 2))
                    tr.update(wx, wy, r_var, "main_cam", emb=emb, lab6=lab6, box=box)
                    tr.vote_team(pred_team, weight=1.5 * tconf)
                    updated_cam.add(tr.id)
                    matched_c.add(c)
                    self.cam_only_updates += 1
            for c, (pred_team, tconf, wx, wy, emb, lab6, box) in enumerate(cam_obs):
                if c not in matched_c and tconf >= 0.56:
                    nt = self._spawn_safe(pred_team, wx, wy, emb=emb, lab6=lab6, box=box, src="main_cam")
                    if nt is not None:
                        nt.vote_team(pred_team, weight=1.5 * tconf)
                        updated_cam.add(nt.id)
        else:
            for pred_team, tconf, wx, wy, emb, lab6, box in cam_obs:
                if tconf >= 0.56:
                    nt = self._spawn_safe(pred_team, wx, wy, emb=emb, lab6=lab6, box=box, src="main_cam")
                    if nt is not None:
                        nt.vote_team(pred_team, weight=1.5 * tconf)
                        updated_cam.add(nt.id)

        # 3B. Minimap Fusion (per-team with match-locked palette) + Smooth Cam-to-Radar Residual Alignment
        residuals = []
        for team_name, rad_list in [("HOME", minimap.home_world), ("AWAY", minimap.away_world)]:
            team_tr = [t for t in self.tracks.values() if t.team == team_name and t.missed <= int(self.fps * 10.0)]
            if team_tr and rad_list:
                cost = np.full((len(team_tr), len(rad_list)), 999.0, dtype=np.float64)
                for r, tr in enumerate(team_tr):
                    for c, (rx, ry, _) in enumerate(rad_list):
                        d_m = float(np.hypot(tr.x[0] - rx, tr.x[1] - ry))
                        gate = 4.8 + min(tr.missed * 0.65, 6.5)
                        if d_m <= gate:
                            cost[r, c] = d_m
                ri, ci = linear_sum_assignment(cost)
                matched_r = set()
                for r, c in zip(ri, ci):
                    if cost[r, c] < 11.5:
                        rx, ry, rconf = rad_list[c]
                        tr = team_tr[r]
                        if tr.id in updated_cam:
                            residuals.append((tr.x[0] - rx, tr.x[1] - ry))
                            tr.update(rx, ry, 2.4, "fused_cam_radar", box=tr.last_box)
                            tr.vote_team(team_name, weight=0.9 * rconf)
                            self.fused_updates += 1
                        else:
                            tr.update(rx, ry, max(1.0, 2.1 - rconf), "minimap_unet")
                            tr.vote_team(team_name, weight=0.7 * rconf)
                            self.minimap_only_updates += 1
                        updated_rad.add(tr.id)
                        matched_r.add(c)
                for c, (rx, ry, rconf) in enumerate(rad_list):
                    if c not in matched_r and rconf >= 0.58:
                        nt = self._spawn_safe(team_name, rx, ry, src="minimap_unet")
                        if nt is not None:
                            nt.vote_team(team_name, weight=0.7 * rconf)
                            updated_rad.add(nt.id)
            else:
                for rx, ry, rconf in rad_list:
                    if rconf >= 0.58:
                        nt = self._spawn_safe(team_name, rx, ry, src="minimap_unet")
                        if nt is not None:
                            nt.vote_team(team_name, weight=0.7 * rconf)
                            updated_rad.add(nt.id)

        # Gently align main-cam projection residual to minimap frame so players never jump at screen edge!
        if len(residuals) >= 4:
            med_res = np.median(np.array(residuals, dtype=np.float64), axis=0)
            med_res = np.clip(med_res, -4.5, 4.5)
            self._cam_rad_bias = 0.90 * self._cam_rad_bias + 0.10 * med_res

        # 3C. Smooth short-gap cam_box coasting (up to 4 frames) so VOD overlay boxes NEVER blink for 1 frame!
        fw, fh = frame_wh
        for tid, tr in self.tracks.items():
            if tr.last_box is None and tr.box_missed <= 4 and tr.box_wh_ema is not None:
                v = calib.H_world_to_img @ np.array([tr.x[0] + self._cam_rad_bias[0], tr.x[1] + self._cam_rad_bias[1], 1.0])
                if abs(v[2]) > 1e-6:
                    fx, fy = float(v[0] / v[2]), float(v[1] / v[2])
                    bw, bh = tr.box_wh_ema
                    if 0.0 <= fx <= fw and fh * 0.11 <= fy <= fh * 0.91:
                        tr.last_box = (
                            max(0.0, fx - 0.5 * bw),
                            max(0.0, fy - bh),
                            min(float(fw), fx + 0.5 * bw),
                            min(float(fh), fy),
                        )

        # Record RTS history for every track
        for tid, tr in self.tracks.items():
            x_p, P_p, F = preds.get(tid, (tr.x.copy(), tr.P.copy(), np.eye(4)))
            obs_flag = (tid in updated_cam) or (tid in updated_rad)
            tr.rts_hist.append(
                (frame_idx, tr.x.copy(), tr.P.copy(), x_p, P_p, F, obs_flag, tr.last_box, tr.last_source if obs_flag else "rts_imputed")
            )

        # 4. Ball EKF update with 2-frame consensus re-lock
        ball_out: Optional[FusedBall] = None
        if ball_obs.detected and ball_obs.world_xy is not None:
            bx, by = ball_obs.world_xy
            if self.ball_track is None:
                self.ball_track = _WorldEKFTrack(0, "BALL", bx, by, is_ball=True)
                bp = (self.ball_track.x.copy(), self.ball_track.P.copy(), np.eye(4))
                self._pending_ball_relock = None
            else:
                bp = self.ball_track.predict(dt)
                d_b = float(np.hypot(self.ball_track.x[0] - bx, self.ball_track.x[1] - by))
                gate_m = max(12.0, MAX_BALL_SPEED_MS * dt * 1.6 + self.ball_track.missed * 4.5)
                if d_b <= gate_m or self.ball_track.missed >= 3:
                    r_v = 0.25 if ball_obs.source in ("dfine", "camera_ball", "wasb_3frame") else 1.1
                    self.ball_track.update(bx, by, r_v, ball_obs.source)
                    self._pending_ball_relock = None
                elif self._pending_ball_relock is not None and np.hypot(
                    self._pending_ball_relock[0] - bx, self._pending_ball_relock[1] - by
                ) <= 8.0:
                    self.ball_track.x = np.array([bx, by, 0.0, 0.0], dtype=np.float64)
                    self.ball_track.missed = 0
                    self.ball_track.last_source = ball_obs.source
                    self._pending_ball_relock = None
                else:
                    self._pending_ball_relock = (bx, by)
            accepted = self._pending_ball_relock is None
            self.ball_track.rts_hist.append(
                (frame_idx, self.ball_track.x.copy(), self.ball_track.P.copy(), bp[0], bp[1], bp[2], accepted, None, ball_obs.source)
            )
            vx, vy = float(self.ball_track.x[2]), float(self.ball_track.x[3])
            ball_out = FusedBall(
                x_m=round(float(self.ball_track.x[0]), 2),
                y_m=round(float(self.ball_track.x[1]), 2),
                z_m=ball_obs.height_z_m,
                vx_m_s=round(vx, 2),
                vy_m_s=round(vy, 2),
                speed_m_s=round(float(np.hypot(vx, vy)), 2),
                px=ball_obs.px,
                source=ball_obs.source if accepted else "rts_imputed",
            )
        elif self.ball_track is not None:
            bp = self.ball_track.predict(dt)
            self.ball_track.rts_hist.append(
                (frame_idx, self.ball_track.x.copy(), self.ball_track.P.copy(), bp[0], bp[1], bp[2], False, None, "rts_imputed")
            )
            vx, vy = float(self.ball_track.x[2]), float(self.ball_track.x[3])
            ball_out = FusedBall(
                x_m=round(float(self.ball_track.x[0]), 2),
                y_m=round(float(self.ball_track.x[1]), 2),
                z_m=0.0,
                vx_m_s=round(vx, 2),
                vy_m_s=round(vy, 2),
                speed_m_s=round(float(np.hypot(vx, vy)), 2),
                px=None,
                source="rts_imputed",
            )

        return TrackedWorldFrame(
            frame_idx=frame_idx,
            timestamp_s=round(timestamp_s, 3),
            is_live=is_live,
            calibration_err_m=calib.reproj_err_m,
            calibration_method=calib.method,
            radar_opacity=minimap.radar_opacity,
            home_players=[],
            away_players=[],
            ball=ball_out,
        )

    def finish_view(self, frames, first_id):
        """Close a camera view without leaking motion or reusing its track numbers."""
        self.apply_rts_bidirectional_smoothing(frames)
        remap={}
        for f in frames:
            for p in f.home_players+f.away_players:
                p.track_id=remap.setdefault(p.track_id,first_id+len(remap))
        self.tracks.clear()
        self.ball_track=None
        self._pending_ball_relock=None
        self._last_ts=None
        self._cam_rad_bias.fill(0.)
        return first_id+len(remap)

    def apply_rts_bidirectional_smoothing(self, frames: List[TrackedWorldFrame]) -> None:
        """Smooth observed tracklets within one view and cap simultaneous players per side."""
        if not frames:
            return
        frame_indices = [fr.frame_idx for fr in frames]
        idx_to_pos = {fi: pos for pos, fi in enumerate(frame_indices)}

        # 1. Finalize each candidate track's full-match team lock (DINOv2-S + Lab6 prototype + accumulated votes)
        cand_tracks: List[_WorldEKFTrack] = []
        for tr in self.tracks.values():
            obs_frames = [h for h in tr.rts_hist if h[6]]
            if len(obs_frames) < 3:
                continue
            # Add global prototype vote from track's mean appearance (breaks any early-frame mistake!)
            if tr.lab_ema is not None:
                pt, pc = self.kit_clf.predict(tr.lab_ema, tr.emb)
                if pt in ("HOME", "AWAY"):
                    bonus = 8.0 * pc
                    if pt == "HOME":
                        tr.home_team_score += bonus
                    else:
                        tr.away_team_score += bonus
            tr.team = tr.locked_team()
            cand_tracks.append(tr)

        # 2. Extract smoothed observation trajectories per candidate tracklet
        def build_tracklet_dict(tr: _WorldEKFTrack) -> Dict:
            sm = tr.rts_smooth()
            obs_map: Dict[int, Tuple[float, float, float, float, Optional[Tuple[float, float, float, float]], str]] = {}
            for rec in tr.rts_hist:
                fi = rec[0]
                if not rec[6] and fi not in sm:
                    continue
                if rec[6]:
                    sx, sy, svx, svy = sm.get(fi, (float(rec[1][0]), float(rec[1][1]), float(rec[1][2]), float(rec[1][3])))
                    obs_map[fi] = (sx, sy, svx, svy, rec[7], rec[8])
            if not obs_map:
                return {}
            keys = sorted(obs_map.keys())
            return {
                "id": tr.id,
                "team": tr.team,
                "start_f": keys[0],
                "end_f": keys[-1],
                "obs": obs_map,
                "emb": tr.emb.copy() if tr.emb is not None else None,
                "mean_x": float(np.mean([obs_map[k][0] for k in keys])),
                "mean_y": float(np.mean([obs_map[k][1] for k in keys])),
            }

        tracklets_by_team: Dict[str, List[Dict]] = {"HOME": [], "AWAY": []}
        for tr in cand_tracks:
            d = build_tracklet_dict(tr)
            if d:
                tracklets_by_team[tr.team].append(d)

        # 3. Match fragments within this view.
        final_22: List[Dict] = []
        new_tid = 1
        for team_name in ("HOME", "AWAY"):
            tlist = sorted(tracklets_by_team[team_name], key=lambda d: len(d["obs"]), reverse=True)
            merged: List[Dict] = []
            for tl in tlist:
                best_m = None
                best_cost = 999.0
                for m in merged:
                    # A second simultaneous observation cannot be silently discarded.
                    # Compare the actual endpoints, never means of interleaved runs.
                    link = join_distance(m, tl, idx_to_pos, self.fps)
                    if link is None:
                        continue
                    dist_m = link
                    reid_d = 0.25
                    if tl["emb"] is not None and m["emb"] is not None:
                        reid_d = 1.0 - float(np.dot(tl["emb"], m["emb"]))
                        if reid_d > 0.42:
                            continue
                    c = dist_m + 14.0 * reid_d
                    if c < best_cost:
                        best_cost = c
                        best_m = m

                if best_m is not None and best_cost < 18.0:
                    # Merge tl into best_m cleanly
                    for fi, val in tl["obs"].items():
                        if fi not in best_m["obs"]:
                            best_m["obs"][fi] = val
                    keys = sorted(best_m["obs"].keys())
                    best_m["start_f"] = keys[0]
                    best_m["end_f"] = keys[-1]
                    best_m["mean_x"] = float(np.mean([best_m["obs"][k][0] for k in keys]))
                    best_m["mean_y"] = float(np.mean([best_m["obs"][k][1] for k in keys]))
                    if tl["emb"] is not None:
                        if best_m["emb"] is None:
                            best_m["emb"] = tl["emb"].copy()
                        else:
                            e = 0.7 * best_m["emb"] + 0.3 * tl["emb"]
                            n = float(np.linalg.norm(e))
                            best_m["emb"] = (e / n) if n > 1e-6 else best_m["emb"]
                else:
                    merged.append(tl)

            # Longer fragments take priority when more than eleven are present at once.
            merged.sort(key=lambda d: len(d["obs"]), reverse=True)
            for m in merged:
                m["final_id"] = new_tid
                new_tid += 1
                final_22.append(m)

        # 4. Identify the ONE sticky Goalkeeper per team across the whole match (closest mean_x to own goal line!)
        for team_name, goal_x in [
            ("HOME", 0.0 if self.home_attacks_right else PITCH_LENGTH_M),
            ("AWAY", PITCH_LENGTH_M if self.home_attacks_right else 0.0),
        ]:
            t_team = [m for m in final_22 if m["team"] == team_name]
            for m in t_team:
                m["is_gk"] = False
            if t_team:
                gk = min(t_team, key=lambda m: abs(m["mean_x"] - goal_x) + 0.18 * abs(m["mean_y"] - PITCH_WIDTH_M * 0.5))
                if abs(gk["mean_x"] - goal_x) < 26.0:
                    gk["is_gk"] = True

        # 5. Smooth only where the fragment has supporting observations.
        per_frame_home: Dict[int, List[FusedPlayer]] = defaultdict(list)
        per_frame_away: Dict[int, List[FusedPlayer]] = defaultdict(list)

        for m in final_22:
            obs = m["obs"]
            obs_pos = sorted(idx_to_pos[fi] for fi in obs.keys() if fi in idx_to_pos)
            if not obs_pos:
                continue
            obs_x = np.array([obs[frame_indices[p]][0] for p in obs_pos], dtype=np.float64)
            obs_y = np.array([obs[frame_indices[p]][1] for p in obs_pos], dtype=np.float64)

            all_pos = np.arange(obs_pos[0],obs_pos[-1]+1)
            # Interpolation here is internal to the smoother. Emit observed samples only.
            interp_x = np.interp(all_pos, obs_pos, obs_x)
            interp_y = np.interp(all_pos, obs_pos, obs_y)

            # Light Savitzky/moving-average smoothing (window=3) eliminates residual 1-frame jitter while preserving sprints
            if len(interp_x) >= 5:
                kernel = np.array([0.2, 0.6, 0.2], dtype=np.float64)
                interp_x = np.convolve(np.pad(interp_x, (1, 1), mode="edge"), kernel, mode="valid")
                interp_y = np.convolve(np.pad(interp_y, (1, 1), mode="edge"), kernel, mode="valid")

            dt_nom = 1.0 / self.fps
            for absolute in obs_pos:
                pos=absolute-obs_pos[0]
                fi=frame_indices[absolute]
                dest=per_frame_home if m["team"]=="HOME" else per_frame_away
                if len(dest[fi])>=11:continue
                x_m = float(np.clip(interp_x[pos], 0.0, PITCH_LENGTH_M))
                y_m = float(np.clip(interp_y[pos], 0.0, PITCH_WIDTH_M))
                if pos > 0:
                    vx = (interp_x[pos] - interp_x[pos - 1]) / dt_nom
                    vy = (interp_y[pos] - interp_y[pos - 1]) / dt_nom
                else:
                    vx, vy = 0.0, 0.0
                spd = float(np.hypot(vx, vy))
                if spd > MAX_PLAYER_SPEED_MS:
                    s = MAX_PLAYER_SPEED_MS / spd
                    vx *= s
                    vy *= s
                    spd = MAX_PLAYER_SPEED_MS

                rec = obs.get(fi)
                # Never turn interpolation before/after a sighting into measured player activity.
                if rec is None or not frames[absolute].is_live:
                    continue
                cam_box = rec[4]
                src = rec[5] if rec is not None else "rts_imputed"

                fp = FusedPlayer(
                    track_id=m["final_id"],
                    team=m["team"],
                    is_gk=m["is_gk"],
                    x_m=round(x_m, 2),
                    y_m=round(y_m, 2),
                    vx_m_s=round(vx, 2),
                    vy_m_s=round(vy, 2),
                    speed_m_s=round(spd, 2),
                    source=src,
                    cam_box=cam_box,
                    reid_emb=m["emb"],
                )
                if m["team"] == "HOME":
                    per_frame_home[fi].append(fp)
                else:
                    per_frame_away[fi].append(fp)

        # 6. Smooth ball track with RTS and write final continuous frames
        smoothed_ball = self.ball_track.rts_smooth() if self.ball_track is not None else {}
        for fr in frames:
            fr.home_players = per_frame_home.get(fr.frame_idx, [])
            fr.away_players = per_frame_away.get(fr.frame_idx, [])
            if not fr.is_live or (fr.ball and fr.ball.source == "rts_imputed"):
                fr.ball = None
            if fr.ball is not None:
                sb = smoothed_ball.get(fr.frame_idx)
                if sb is not None:
                    fr.ball.x_m = round(sb[0], 2)
                    fr.ball.y_m = round(sb[1], 2)
                    fr.ball.vx_m_s = round(sb[2], 2)
                    fr.ball.vy_m_s = round(sb[3], 2)
                    fr.ball.speed_m_s = round(float(np.hypot(sb[2], sb[3])), 2)
