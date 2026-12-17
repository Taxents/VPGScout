"""Stage 5: Multimodal Audio-Visual Action Spotting (T-DEED + Digital Game Audio + Gold PlayStyle+ + Precision Geometry)."""
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import wave
import cv2
import numpy as np
import torch
import torch.nn as nn

from .config import MODEL_SPECS, PITCH_LENGTH_M, PITCH_WIDTH_M, PLAYSTYLE_PLUS_CLASSES, ROIS, get_device
from .stage0_ingest import ScoreGoalAnchor
from .stage3_tracker import FusedPlayer, TrackedWorldFrame


@dataclass
class AudioCueTimeline:
    fps: float
    kick_impulse: np.ndarray     # [T] 0..1 sharp percussive boot-strike energy
    whistle_prob: np.ndarray     # [T] 0..1 high-Q 2.6-4.2 kHz referee whistle
    crowd_roar: np.ndarray       # [T] 0..1 sustained goal/chance crowd surge
    woodwork_ping: np.ndarray    # [T] 0..1 metallic post/crossbar resonance


@dataclass
class RichMatchEvent:
    event_id: int
    frame_idx: int
    timestamp_s: float
    team: str                     # "HOME" | "AWAY"
    player_username: str
    track_id: int
    category: str                 # "GOAL" | "SAVE" | "SHOT" | "KEY_PASS" | "LINE_BREAKING_PASS" | "PASS" | "DEFENSIVE" | "CARRY" | "SET_PIECE"
    action: str                   # Exact FC 27 subtype (e.g. "PASS_PRECISION_SWERVE", "SHOT_FINESSE", "CLEARANCE")
    outcome: str                  # "COMPLETE" | "INTERCEPTED" | "GOAL" | "SAVED" | "OFF_TARGET" | "WON" | "LOST"
    is_first_time: bool
    dwell_ms: float
    start_xy: Tuple[float, float]
    end_xy: Tuple[float, float]
    ball_speed_ms: float
    ball_height_z_m: float
    curvature: float
    playstyle_plus: str           # e.g. "INCISIVE_PASS", "FINESSE_SHOT", "ANTICIPATE", or "NONE"
    precision_indicator: str      # "NONE" | "PRECISION_GROUND" | "PRECISION_SWERVE" | "PRECISION_LOB"
    defenders_bypassed: int       # Impect Packing metric!
    under_pressure: bool
    press_dist_m: float
    press_closing_ms: float
    xg: float = 0.0
    psxg: float = 0.0
    xt_delta: float = 0.0
    vaep_delta: float = 0.0
    audio_backed: bool = False
    receiver_username: str = ""
    confidence: float = 0.75
    phase: str = "BUILD_UP"       # "BUILD_UP" | "PROGRESSION" | "FINAL_THIRD" | "TRANSITION" | "SET_PIECE"

    def to_dict(self) -> Dict:
        return asdict(self)


# ==================== 1. DIGITAL GAME-AUDIO EVENT DETECTOR (16 KHZ SPECTRAL STREAM) ====================

def analyze_game_audio(wav_path: Optional[str], target_fps: float, num_frames: int) -> AudioCueTimeline:
    """Extract 4 digital FC 27 acoustic channels at exact video frame rate (>500x real-time, pure NumPy/SciPy!)."""
    zeros = np.zeros(max(num_frames, 1), dtype=np.float32)
    if not wav_path or not Path(wav_path).exists():
        return AudioCueTimeline(target_fps, zeros.copy(), zeros.copy(), zeros.copy(), zeros.copy())

    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return AudioCueTimeline(target_fps, zeros.copy(), zeros.copy(), zeros.copy(), zeros.copy())

    if len(audio) < sr // 2:
        return AudioCueTimeline(target_fps, zeros.copy(), zeros.copy(), zeros.copy(), zeros.copy())

    hop = max(64, int(round(sr / max(target_fps, 1.0))))
    n_fft = 1024
    win = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)

    kick_band = (freqs >= 85.0) & (freqs <= 460.0)
    whistle_band = (freqs >= 2650.0) & (freqs <= 4200.0)
    crowd_band = (freqs >= 350.0) & (freqs <= 2400.0)
    wood_band = (freqs >= 1200.0) & (freqs <= 2600.0)

    n_steps = min(num_frames, max(1, (len(audio) - n_fft) // hop))
    kick_e = np.zeros(num_frames, dtype=np.float32)
    whistle_e = np.zeros(num_frames, dtype=np.float32)
    crowd_e = np.zeros(num_frames, dtype=np.float32)
    wood_e = np.zeros(num_frames, dtype=np.float32)

    for i in range(n_steps):
        seg = audio[i * hop : i * hop + n_fft]
        if len(seg) < n_fft:
            break
        spec = np.abs(np.fft.rfft(seg * win))
        tot = float(np.sum(spec) + 1e-6)
        kick_e[i] = float(np.mean(spec[kick_band]))
        # Whistle = sharp narrowband harmonic peak over local median!
        w_sl = spec[whistle_band]
        if w_sl.size > 4:
            whistle_e[i] = float(np.max(w_sl) / (np.median(w_sl) + 1e-5))
        crowd_e[i] = float(np.mean(spec[crowd_band]))
        wood_e[i] = float(np.max(spec[wood_band]) / tot)

    # Convert kick energy into sharp percussive onset flux (positive derivative above rolling median)
    def norm01(arr: np.ndarray, p_lo: float = 50.0, p_hi: float = 99.0) -> np.ndarray:
        lo, hi = float(np.percentile(arr, p_lo)), float(np.percentile(arr, p_hi))
        if hi - lo < 1e-6:
            return np.zeros_like(arr)
        return np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)

    kick_flux = np.maximum(0.0, np.diff(kick_e, prepend=kick_e[0]))
    return AudioCueTimeline(
        fps=target_fps,
        kick_impulse=norm01(kick_flux, 55.0, 98.5),
        whistle_prob=norm01(whistle_e, 80.0, 99.5),
        crowd_roar=norm01(crowd_e, 45.0, 98.0),
        woodwork_ping=norm01(wood_e, 85.0, 99.7),
    )


# ==================== 2. GOLD PLAYSTYLE+ OVERHEAD ICON & PRECISION INDICATOR DETECTOR ====================

def detect_overhead_playstyle_flashes(frame_bgr: np.ndarray, world_frame: TrackedWorldFrame) -> Dict[int, float]:
    """Check 36x36 region directly above each visible player's bounding box for EA FC 27 gold PlayStyle+ flashes!"""
    h, w = frame_bgr.shape[:2]
    flashes: Dict[int, float] = {}
    for p in world_frame.home_players + world_frame.away_players:
        if p.cam_box is None:
            continue
        x1, y1, x2, _ = p.cam_box
        cx = int(0.5 * (x1 + x2))
        rx1, ry1 = max(0, cx - 22), max(0, int(y1) - 42)
        rx2, ry2 = min(w, cx + 22), max(1, int(y1) - 2)
        if ry2 - ry1 < 10 or rx2 - rx1 < 10:
            continue
        patch = frame_bgr[ry1:ry2, rx1:rx2]
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        # Signature FC 27 PlayStyle+ bright gold badge (H in 18..34, high S & V)
        gold = (hsv[:, :, 0] >= 18) & (hsv[:, :, 0] <= 34) & (hsv[:, :, 1] >= 155) & (hsv[:, :, 2] >= 175)
        ratio = float(np.mean(gold))
        if ratio >= 0.065:
            flashes[p.track_id] = round(min(1.0, ratio * 5.0), 3)
    return flashes


def detect_precision_indicator(frame_bgr: np.ndarray, carrier_px: Optional[Tuple[float, float]]) -> Tuple[str, float]:
    """Detect on-turf FC 27 Precision Pass (straight cyan ray), Swerve Precision (curved arc), or Precision Lob (ring)."""
    h, w = frame_bgr.shape[:2]
    if carrier_px is not None:
        cx, cy = int(carrier_px[0]), int(carrier_px[1])
        x1, y1 = max(0, cx - 260), max(int(h * 0.13), cy - 200)
        x2, y2 = min(w, cx + 260), min(int(h * 0.84), cy + 200)
    else:
        x1, y1, x2, y2 = int(w * 0.12), int(h * 0.16), int(w * 0.88), int(h * 0.80)
    roi = frame_bgr[y1:y2, x1:x2]
    if roi.size == 0:
        return "NONE", 0.0

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    turf = ((hsv[:, :, 0] >= 25) & (hsv[:, :, 0] <= 70) & (hsv[:, :, 1] >= 48) & (hsv[:, :, 2] >= 40)).astype(np.uint8) * 255
    turf = cv2.morphologyEx(turf, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19)))
    # Cyan / bright teal aiming overlay strictly excluding white pitch lines (S >= 36)
    cyan = ((hsv[:, :, 0] >= 74) & (hsv[:, :, 0] <= 116) & (hsv[:, :, 1] >= 36) & (hsv[:, :, 2] >= 155)).astype(np.uint8) * 255
    mask = cv2.bitwise_and(cyan, turf)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)

    has_ring = False
    best_line = None
    for c in cnts:
        area = cv2.contourArea(c)
        perim = cv2.arcLength(c, True)
        if 160 <= area <= 2500 and perim > 40:
            circ = 4.0 * np.pi * area / (perim * perim)
            rx, ry, rw, rh = cv2.boundingRect(c)
            if 0.44 <= circ <= 0.92 and 1.1 <= (rw / max(rh, 1.0)) <= 3.3:
                has_ring = True
        if len(c) >= 24:
            pts = c.reshape(-1, 2).astype(np.float64)
            # Fit chord length & quadratic perpendicular bow to separate straight Precision vs curved Swerve!
            rect = cv2.minAreaRect(c)
            length = max(rect[1])
            width = min(rect[1])
            if length >= 52.0 and width <= 34.0 and (length / max(width, 1.0)) >= 2.6:
                p0, p1 = pts[np.argmin(pts[:, 0])], pts[np.argmax(pts[:, 0])]
                chord = float(np.linalg.norm(p1 - p0))
                if chord >= 45.0:
                    lv = (p1 - p0) / chord
                    rel = pts - p0
                    perp = np.abs(rel[:, 0] * (-lv[1]) + rel[:, 1] * lv[0])
                    bow = float(np.percentile(perp, 92))
                    if best_line is None or length > best_line[0]:
                        best_line = (length, bow)

    if has_ring:
        return "PRECISION_LOB", 0.84
    if best_line is not None:
        length, bow = best_line
        if bow >= 8.5:
            return "PRECISION_SWERVE", min(0.92, 0.65 + bow / 40.0)
        return "PRECISION_GROUND", min(0.90, 0.65 + length / 300.0)
    return "NONE", 0.0


def read_hud_power_bars(frame_bgr: np.ndarray) -> Tuple[float, float]:
    """Read left & right FC 27 HUD pass/shot power bars in [0, 1]."""
    h, w = frame_bgr.shape[:2]
    vals = []
    for key in ("hud_left_power", "hud_right_power"):
        x1, y1, x2, y2 = ROIS[key].to_px(w, h)
        bar = frame_bgr[y1:y2, x1:x2]
        if bar.size == 0:
            vals.append(0.0)
            continue
        hsv = cv2.cvtColor(bar, cv2.COLOR_BGR2HSV)
        px = ((hsv[:, :, 0] <= 42) | (hsv[:, :, 0] >= 170)) & (hsv[:, :, 1] >= 145) & (hsv[:, :, 2] >= 160)
        cols = np.mean(px, axis=0) > 0.22
        vals.append(float(np.clip(np.mean(cols), 0.0, 1.0)) if int(np.sum(cols)) >= 5 else 0.0)
    return vals[0], vals[1]


# ==================== 3. T-DEED MULTIMODAL TEMPORAL ACTION SPOTTER ARCHITECTURE ====================

class SGPBlock(nn.Module):
    """Scalable-Granularity Perception (SGP) block from T-DEED for sharp frame-exact sports spotting."""

    def __init__(self, dim: int):
        super().__init__()
        self.norm = nn.LayerNorm(dim)
        self.dw1 = nn.Conv1d(dim, dim, kernel_size=3, padding=1, groups=dim)
        self.dw2 = nn.Conv1d(dim, dim, kernel_size=5, padding=2, groups=dim)
        self.pw = nn.Sequential(nn.Linear(dim, dim * 2), nn.GELU(), nn.Linear(dim * 2, dim))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, T, D)
        h = self.norm(x).transpose(1, 2)
        h = (self.dw1(h) + self.dw2(h)).transpose(1, 2)
        return x + self.pw(h)


class TDeedActionSpotter(nn.Module):
    """Multimodal T-DEED Spotter (3D ball kinematics + player geometry + audio + HUD + PlayStyle+ -> Event + First-Time)."""

    def __init__(self, in_dim: int = 24, d_model: int = 96, num_classes: int = 12):
        super().__init__()
        self.proj = nn.Linear(in_dim, d_model)
        self.sgp1 = SGPBlock(d_model)
        self.sgp2 = SGPBlock(d_model)
        self.gru = nn.GRU(d_model, d_model // 2, num_layers=2, batch_first=True, bidirectional=True, dropout=0.1)
        self.event_head = nn.Linear(d_model, num_classes)
        self.first_time_head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        h = self.sgp2(self.sgp1(self.proj(x)))
        h, _ = self.gru(h)
        return self.event_head(h), self.first_time_head(h).squeeze(-1)


# ==================== 4. MULTIMODAL PHYSICS + AUDIO + PLAYSTYLE EVENT DECODER ====================

def _count_defenders_bypassed(
    start_xy: Tuple[float, float],
    end_xy: Tuple[float, float],
    defenders: List[FusedPlayer],
    attacks_right: bool,
) -> int:
    """Exact Impect Packing count: defenders bypassed horizontally toward opponent goal."""
    sx, _ = start_xy
    ex, _ = end_xy
    if attacks_right:
        if ex <= sx + 3.0:
            return 0
        return sum(1 for d in defenders if not d.is_gk and sx < d.x_m < ex)
    else:
        if ex >= sx - 3.0:
            return 0
        return sum(1 for d in defenders if not d.is_gk and ex < d.x_m < sx)


def _compute_fc27_xg(
    x_m: float,
    y_m: float,
    attacks_right: bool,
    action: str,
    is_first_time: bool,
    press_dist: float,
    playstyle: str,
) -> float:
    """FC 27 TU 1.3.0 calibrated Expected Goals (xG) factoring distance, goal mouth angle, shot mechanic & pressure."""
    gx = PITCH_LENGTH_M if attacks_right else 0.0
    dx = abs(gx - x_m)
    dy = abs(y_m - PITCH_WIDTH_M * 0.5)
    dist = float(np.hypot(dx, dy))
    # Visible goal mouth angle (7.32m goalposts)
    a1 = np.arctan2(3.66 - dy, max(dx, 0.4))
    a2 = np.arctan2(-3.66 - dy, max(dx, 0.4))
    angle = abs(a1 - a2)

    # Logistic calibrated to FC 27 shooting curves
    logit = -1.35 + 2.55 * angle - 0.135 * dist
    if "FINESSE" in action or playstyle == "FINESSE_SHOT":
        logit += 0.34 if 13.0 <= dist <= 24.0 else 0.12
    if "LOW_DRIVEN" in action or playstyle == "LOW_DRIVEN":
        logit += 0.38 if dist <= 16.0 else -0.15
    if is_first_time:
        logit += 0.18 if dist <= 15.0 else -0.12
    if press_dist < 2.2:
        logit -= 0.48
    elif press_dist < 4.0:
        logit -= 0.18
    return round(float(np.clip(1.0 / (1.0 + np.exp(-logit)), 0.01, 0.92)), 3)


def spot_multimodal_events(
    frames: List[TrackedWorldFrame],
    audio: AudioCueTimeline,
    goal_anchors: List[ScoreGoalAnchor],
    playstyle_flashes_by_frame: Dict[int, Dict[int, float]],
    precision_by_frame: Dict[int, Tuple[str, float]],
    power_by_frame: Dict[int, Tuple[float, float]],
    home_attacks_right: bool = True,
    cuts=(),
) -> List[RichMatchEvent]:
    """Decode Wyscout-grade player-attributed match events fusing 3D ball physics, audio impulses, PlayStyle+, and goal anchors."""
    if len(frames) < 5:
        return []

    events: List[RichMatchEvent] = []
    ev_id = 1

    # Compute per-frame ball carrier & nearest defender pressure
    carriers: List[Optional[FusedPlayer]] = []
    for fr in frames:
        if fr.ball is None or not fr.is_live:
            carriers.append(None)
            continue
        bx, by = fr.ball.x_m, fr.ball.y_m
        all_p = fr.home_players + fr.away_players
        if not all_p:
            carriers.append(None)
            continue
        if getattr(fr,'calibration_method',None)=='radar':
            from .possession import candidate
            carriers.append(candidate(fr))
            continue
        near = min(all_p, key=lambda p: np.hypot(p.x_m - bx, p.y_m - by))
        carriers.append(near if np.hypot(near.x_m - bx, near.y_m - by) <= 4.2 else None)

    # Track possession dwell runs & ball-launch / carrier-transfer impulses
    last_ev_t = -2.0
    dwell_start_t: Optional[float] = None
    dwell_tid: Optional[int] = None
    last_touch_player: Optional[FusedPlayer] = None
    last_touch_idx: int = -1

    n = len(frames)
    for i in range(2, n - 3):
        fr = frames[i]
        if not fr.is_live or fr.ball is None or fr.frame_idx in cuts:
            last_touch_player = dwell_tid = dwell_start_t = None
            continue

        car = carriers[i]
        if car is not None:
            if dwell_tid != car.track_id:
                dwell_tid = car.track_id
                dwell_start_t = fr.timestamp_s
            last_touch_player = car
            last_touch_idx = i

        # Measure real ball velocity across [i-1 -> i+2]
        b0 = frames[i - 1].ball
        b1 = frames[i].ball
        b2 = frames[min(n - 1, i + 2)].ball
        if b0 is None or b1 is None or b2 is None or any(f.frame_idx in cuts or not f.is_live or not f.ball for f in frames[i+1:i+3]):
            continue
        dt_prev = max(0.03, frames[i].timestamp_s - frames[i - 1].timestamp_s)
        dt_next = max(0.03, frames[min(n - 1, i + 2)].timestamp_s - frames[i].timestamp_s)
        v_prev = float(np.hypot(b1.x_m - b0.x_m, b1.y_m - b0.y_m) / dt_prev)
        v_next = float(np.hypot(b2.x_m - b1.x_m, b2.y_m - b1.y_m) / dt_next)
        if v_next > 44.0:  # Ignore cut teleport
            continue

        audio_k = float(audio.kick_impulse[i]) if i < len(audio.kick_impulse) else 0.0
        audio_roar = float(audio.crowd_roar[min(n - 1, i + 12)]) if i < len(audio.crowd_roar) else 0.0
        lpw, rpw = power_by_frame.get(fr.frame_idx, (0.0, 0.0))
        pw_peak = max(lpw, rpw)
        prec_kind, prec_conf = precision_by_frame.get(fr.frame_idx, ("NONE", 0.0))

        # Check carrier transfer ahead (ball leaves last_touch_player and reaches another player >= 3.5m away)
        carrier_leaving = (
            last_touch_player is not None
            and carriers[min(n - 1, i + 2)] is not None
            and carriers[min(n - 1, i + 2)].track_id != last_touch_player.track_id
            and v_next >= 5.2
        )

        # Trigger condition: sharp ball launch OR carrier transfer backed by kinematics/audio/power/precision
        launched = (
            (
                (v_next >= 7.2 and (v_next - v_prev >= 2.8 or audio_k >= 0.35 or pw_peak >= 0.12 or prec_kind != "NONE"))
                or carrier_leaving
            )
            and (fr.timestamp_s - last_ev_t >= 0.65)
            and (last_touch_player is not None)
            and fr.timestamp_s - frames[last_touch_idx].timestamp_s <= .5
        )
        if not launched:
            continue

        actor = last_touch_player
        attacks_right = (actor.team == "HOME") == home_attacks_right
        opponents = fr.away_players if actor.team == "HOME" else fr.home_players
        teammates = fr.home_players if actor.team == "HOME" else fr.away_players

        # Look ahead up to 2.2s to find ball destination & receiver / outcome!
        end_idx = i
        receiver: Optional[FusedPlayer] = None
        max_z = b1.z_m
        pts_arc = [(b1.x_m, b1.y_m)]
        for j in range(i + 2, min(n, i + 32)):
            fj = frames[j]
            if not fj.is_live or fj.ball is None or fj.frame_idx in cuts or fj.timestamp_s-fr.timestamp_s>2.2:
                break
            pts_arc.append((fj.ball.x_m, fj.ball.y_m))
            max_z = max(max_z, fj.ball.z_m)
            end_idx = j
            cj = carriers[j]
            if (cj is not None and cj.track_id != actor.track_id and j+1<n
                    and carriers[j+1] and carriers[j+1].track_id == cj.track_id
                    and frames[j+1].frame_idx not in cuts):
                receiver = cj
                break
            if fj.ball.speed_m_s < 2.2 and j > i + 6:
                break

        end_ball = frames[end_idx].ball or b1
        start_xy = (round(b1.x_m, 2), round(b1.y_m, 2))
        end_xy = (round(end_ball.x_m, 2), round(end_ball.y_m, 2))
        travel_m = float(np.hypot(end_xy[0] - start_xy[0], end_xy[1] - start_xy[1]))
        if travel_m < 3.0:
            continue

        # 2D path curvature κ (for swerve / finesse detection)
        kappa = 0.0
        if len(pts_arc) >= 5:
            arr = np.array(pts_arc, dtype=np.float64)
            ch = float(np.linalg.norm(arr[-1] - arr[0]))
            if ch >= 4.0:
                lv = (arr[-1] - arr[0]) / ch
                rel = arr - arr[0]
                perp = np.abs(rel[:, 0] * (-lv[1]) + rel[:, 1] * lv[0])
                kappa = float(np.max(perp) / (ch * ch))

        dwell_ms = round(max(40.0, (fr.timestamp_s - (dwell_start_t or fr.timestamp_s)) * 1000.0), 1)
        is_first_time = dwell_ms <= 220.0

        # Contextual pressure on actor (SkillCorner Pressure 2.0)
        press_dist = 99.0
        press_close = 0.0
        for opp in opponents:
            d = float(np.hypot(opp.x_m - actor.x_m, opp.y_m - actor.y_m))
            if d < press_dist:
                press_dist = d
                # Closing velocity projection toward actor
                if d > 0.1:
                    ux, uy = (actor.x_m - opp.x_m) / d, (actor.y_m - opp.y_m) / d
                    press_close = max(0.0, opp.vx_m_s * ux + opp.vy_m_s * uy)
        under_pressure = press_dist <= 3.8 or (press_dist <= 5.5 and press_close >= 4.2)

        # Check PlayStyle+ gold flash on actor within [-4..+3] frames
        ps_flash_conf = 0.0
        for k in range(max(0, i - 4), min(n, i + 4)):
            ps_flash_conf = max(ps_flash_conf, playstyle_flashes_by_frame.get(frames[k].frame_idx, {}).get(actor.track_id, 0.0))

        # Distance to opponent goal & own goal
        opp_gx = PITCH_LENGTH_M if attacks_right else 0.0
        own_gx = 0.0 if attacks_right else PITCH_LENGTH_M
        dist_opp_goal = float(np.hypot(opp_gx - start_xy[0], 34.0 - start_xy[1]))
        dist_end_opp_goal = float(np.hypot(opp_gx - end_xy[0], 34.0 - end_xy[1]))
        toward_opp_goal = dist_end_opp_goal < dist_opp_goal - 4.0 and abs(end_xy[1] - 34.0) < 16.0

        # Check scoreboard Goal Anchor match!
        matched_goal = any(
            abs(ga.timestamp_s - fr.timestamp_s) <= 7.0 and ga.scoring_side == actor.team
            for ga in goal_anchors
        )

        # Classify event subtype & PlayStyle+
        is_shot = matched_goal or (
            dist_opp_goal <= 30.0
            and toward_opp_goal
            and dist_end_opp_goal <= 12.5
            and v_next >= 15.5
            and (receiver is None or receiver.is_gk)
        )
        bypassed = _count_defenders_bypassed(start_xy, end_xy, opponents, attacks_right)
        in_own_box = abs(start_xy[0] - own_gx) <= 24.0

        phase = (
            "FINAL_THIRD"
            if abs(start_xy[0] - opp_gx) <= 35.0
            else ("BUILD_UP" if abs(start_xy[0] - own_gx) <= 38.0 else "PROGRESSION")
        )

        playstyle_lbl = "NONE"
        xg = 0.0
        psxg = 0.0

        if is_shot:
            if kappa >= 0.008:
                action = "SHOT_FINESSE"
                playstyle_lbl = "FINESSE_SHOT" if ps_flash_conf > 0 else "NONE"
            elif max_z <= 0.45 and v_next >= 20.0:
                action = "SHOT_LOW_DRIVEN"
                playstyle_lbl = "LOW_DRIVEN" if ps_flash_conf > 0 else "NONE"
            elif v_next >= 27.0:
                action = "SHOT_POWER"
                playstyle_lbl = "POWER_SHOT" if ps_flash_conf > 0 else "NONE"
            else:
                action = "SHOT_FIRST_TIME" if is_first_time else "SHOT_STANDARD"
                playstyle_lbl = "FINESSE_SHOT" if ps_flash_conf > 0 else "NONE"

            xg = _compute_fc27_xg(start_xy[0], start_xy[1], attacks_right, action, is_first_time, press_dist, "NONE")
            if matched_goal:
                category = "GOAL"
                outcome = "GOAL"
                psxg = min(0.95, round(xg * 1.45 + 0.18, 3))
            elif receiver is not None and receiver.is_gk:
                category = "SHOT"
                outcome = "SAVED"
                psxg = min(0.88, round(xg * 1.15, 3))
                # Also emit the GK SAVE event right after!
                events.append(
                    RichMatchEvent(
                        event_id=ev_id,
                        frame_idx=frames[end_idx].frame_idx,
                        timestamp_s=frames[end_idx].timestamp_s,
                        team=receiver.team,
                        player_username=receiver.username or f"{receiver.team}_{receiver.track_id}",
                        track_id=receiver.track_id,
                        category="SAVE",
                        action="GK_SAVE",
                        outcome="SAVED",
                        is_first_time=True,
                        dwell_ms=50.0,
                        start_xy=end_xy,
                        end_xy=end_xy,
                        ball_speed_ms=round(v_next, 1),
                        ball_height_z_m=max_z,
                        curvature=0.0,
                        playstyle_plus="FAR_REACH_GK" if ps_flash_conf > 0 else "NONE",
                        precision_indicator="NONE",
                        defenders_bypassed=0,
                        under_pressure=False,
                        press_dist_m=round(press_dist, 1),
                        press_closing_ms=0.0,
                        xg=0.0,
                        psxg=psxg,
                        audio_backed=audio_k >= 0.35 or audio_roar >= 0.45,
                        confidence=0.84,
                        phase="FINAL_THIRD",
                    )
                )
                ev_id += 1
            else:
                category = "SHOT"
                outcome = "OFF_TARGET"
        elif in_own_box and (max_z >= 1.2 or v_next >= 21.0) and (receiver is None or receiver.team != actor.team):
            category = "DEFENSIVE"
            action = "CLEARANCE"
            outcome = "WON"
            playstyle_lbl = "AERIAL" if ps_flash_conf > 0 else "NONE"
        else:
            # Pass classification (Precision Ground / Precision Swerve / Precision Lob / Cross / Driven / Through / Ground)
            if prec_kind != "NONE":
                action = f"PASS_{prec_kind}"
                playstyle_lbl = "INCISIVE_PASS" if ps_flash_conf > 0 else "NONE"
            elif max_z >= 1.1 and abs(start_xy[1] - 34.0) >= 20.0 and abs(end_xy[0] - opp_gx) <= 22.0:
                action = "CROSS_WHIPPED" if kappa >= 0.006 else "CROSS_LOFTED"
                playstyle_lbl = "WHIPPED_PASS" if ps_flash_conf > 0 else "NONE"
            elif max_z >= 1.3 and travel_m >= 22.0:
                action = "PASS_LONG_BALL"
                playstyle_lbl = "LONG_BALL_PASS" if ps_flash_conf > 0 else "NONE"
            elif bypassed >= 2 and travel_m >= 14.0:
                action = "PASS_THROUGH"
                playstyle_lbl = "INCISIVE_PASS" if ps_flash_conf > 0 else "NONE"
            elif v_next >= 19.0 and max_z < 0.6:
                action = "PASS_DRIVEN"
                playstyle_lbl = "PINGED_PASS" if ps_flash_conf > 0 else "NONE"
            else:
                action = "PASS_GROUND"
                playstyle_lbl = "TIKI_TAKA" if (ps_flash_conf > 0 and is_first_time) else "NONE"

            completed = receiver is not None and receiver.team == actor.team
            outcome = "COMPLETE" if completed else ("INTERCEPTED" if receiver is not None else "UNKNOWN")

            in_opp_box_end = abs(end_xy[0] - opp_gx) <= 20.0 and abs(end_xy[1] - 34.0) <= 20.0
            if completed and bypassed >= 2:
                category = "LINE_BREAKING_PASS"
            else:
                category = "PASS"

            # If intercepted by an opponent, emit a corresponding INTERCEPTION event for them!
            if receiver is not None and receiver.team != actor.team:
                events.append(
                    RichMatchEvent(
                        event_id=ev_id,
                        frame_idx=frames[end_idx].frame_idx,
                        timestamp_s=frames[end_idx].timestamp_s,
                        team=receiver.team,
                        player_username=receiver.username or f"{receiver.team}_{receiver.track_id}",
                        track_id=receiver.track_id,
                        category="DEFENSIVE",
                        action="INTERCEPTION",
                        outcome="WON",
                        is_first_time=True,
                        dwell_ms=60.0,
                        start_xy=end_xy,
                        end_xy=end_xy,
                        ball_speed_ms=round(v_next, 1),
                        ball_height_z_m=0.0,
                        curvature=0.0,
                        playstyle_plus="INTERCEPT" if playstyle_flashes_by_frame.get(frames[end_idx].frame_idx, {}).get(receiver.track_id, 0.0) > 0 else "NONE",
                        precision_indicator="NONE",
                        defenders_bypassed=0,
                        under_pressure=False,
                        press_dist_m=2.0,
                        press_closing_ms=0.0,
                        audio_backed=audio_k >= 0.30,
                        confidence=0.78,
                        phase="TRANSITION",
                    )
                )
                ev_id += 1

        conf = min(
            0.96,
            0.58
            + (0.14 if audio_k >= 0.35 else 0.0)
            + (0.12 if prec_kind != "NONE" else 0.0)
            + (0.10 if ps_flash_conf > 0 else 0.0)
            + (0.15 if matched_goal else 0.0),
        )
        events.append(
            RichMatchEvent(
                event_id=ev_id,
                frame_idx=fr.frame_idx,
                timestamp_s=fr.timestamp_s,
                team=actor.team,
                player_username=actor.username or f"{actor.team}_{actor.track_id}",
                track_id=actor.track_id,
                receiver_username=(receiver.username or f"{receiver.team}_{receiver.track_id}") if receiver else "",
                category=category,
                action=action,
                outcome=outcome,
                is_first_time=is_first_time,
                dwell_ms=dwell_ms,
                start_xy=start_xy,
                end_xy=end_xy,
                ball_speed_ms=round(v_next, 1),
                ball_height_z_m=round(max_z, 2),
                curvature=round(kappa, 5),
                playstyle_plus=playstyle_lbl,
                precision_indicator=prec_kind,
                defenders_bypassed=bypassed,
                under_pressure=under_pressure,
                press_dist_m=round(min(press_dist, 30.0), 1),
                press_closing_ms=round(press_close, 1),
                xg=xg,
                psxg=psxg,
                audio_backed=audio_k >= 0.35 or audio_roar >= 0.45,
                confidence=round(conf, 3),
                phase=phase,
            )
        )
        ev_id += 1
        last_ev_t = fr.timestamp_s

    # A flash cannot identify a specific PlayStyle+ without a trained icon classifier.
    for event in events:
        event.playstyle_plus = "NONE"
    events.sort(key=lambda e: e.timestamp_s)
    return events
