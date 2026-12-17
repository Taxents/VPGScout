"""Stage 0: Shot-Boundary Detection, Replay Filtering, Scoreboard Goal/Clock OCR & Audio Extraction."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import re
import subprocess
import tempfile
import cv2
import numpy as np

from .config import ROIS, get_ffmpeg_exe


@dataclass
class ShotSegment:
    start_frame: int
    end_frame: int
    start_s: float
    end_s: float
    kind: str  # "LIVE_PLAY" | "REPLAY" | "MENU_OR_CUTSCENE"
    turf_ratio: float
    scoreboard_ratio: float


@dataclass
class ScoreGoalAnchor:
    timestamp_s: float
    frame_idx: int
    home_score: int
    away_score: int
    scoring_side: str  # "HOME" | "AWAY"
    clock_str: str


@dataclass
class IngestResult:
    video_path: str
    width: int
    height: int
    src_fps: float
    total_frames: int
    duration_s: float
    segments: List[ShotSegment] = field(default_factory=list)
    live_frame_mask: List[bool] = field(default_factory=list)
    goal_anchors: List[ScoreGoalAnchor] = field(default_factory=list)
    audio_16k_path: Optional[str] = None
    cut_frames: List[int] = field(default_factory=list)


def extract_audio_16k(video_path: str, out_wav: Optional[str] = None) -> Optional[str]:
    """Extract 16 kHz mono PCM WAV from video using bundled imageio-ffmpeg (zero cloud/system deps)."""
    ffmpeg = get_ffmpeg_exe()
    if out_wav is None:
        tmp = Path(tempfile.gettempdir()) / f"siege_audio_{Path(video_path).stem}.wav"
        out_wav = str(tmp)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "wav",
        out_wav,
    ]
    try:
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        if r.returncode == 0 and Path(out_wav).exists() and Path(out_wav).stat().st_size > 4096:
            return out_wav
    except Exception:
        pass
    return None


def download_twitch_or_url(url: str, out_dir: Path, max_duration_s: Optional[int] = None) -> str:
    """Download Twitch VOD / clip locally using yt-dlp (100% local, zero cloud)."""
    import yt_dlp

    out_dir.mkdir(parents=True, exist_ok=True)
    tmpl = str(out_dir / "%(id)s.%(ext)s")
    opts = {
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]/best",
        "merge_output_format": "mp4",
        "outtmpl": tmpl,
        "ffmpeg_location": get_ffmpeg_exe(),
        "quiet": True,
        "no_warnings": True,
    }
    if max_duration_s:
        opts["download_ranges"] = lambda info, ydl: [{"start_time": 0, "end_time": max_duration_s}]
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
        mp4 = Path(path).with_suffix(".mp4")
        return str(mp4 if mp4.exists() else path)


def _compute_turf_ratio(frame: np.ndarray) -> float:
    small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    turf = (
        (hsv[:, :, 0] >= 25)
        & (hsv[:, :, 0] <= 72)
        & (hsv[:, :, 1] >= 48)
        & (hsv[:, :, 2] >= 40)
    )
    return float(np.mean(turf))


def _has_fc27_scoreboard(frame: np.ndarray) -> bool:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = ROIS["scoreboard"].to_px(w, h)
    sb = frame[y1:y2, x1:x2]
    if sb.size == 0:
        return False
    hsv = cv2.cvtColor(sb, cv2.COLOR_BGR2HSV)
    # Top-left FC scoreboard has high-contrast dark bar + vivid neon/accent strip + bright white text
    dark = float(np.mean(hsv[:, :, 2] < 75))
    bright = float(np.mean((hsv[:, :, 2] > 180) & (hsv[:, :, 1] < 90)))
    vivid = float(np.mean((hsv[:, :, 1] > 115) & (hsv[:, :, 2] > 110)))
    return dark > 0.22 and (bright > 0.04 or vivid > 0.08)


def _color_hist(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame, (128, 72), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [24, 8], [0, 180, 0, 256]).flatten()
    s = float(h.sum())
    return h / s if s > 0 else h


def _parse_score_and_clock(ocr_engine, frame: np.ndarray) -> Tuple[Optional[Tuple[int, int]], str]:
    """Read live scoreline & clock from FC 27 top-left scoreboard via local RapidOCR."""
    if ocr_engine is None:
        return None, ""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = ROIS["scoreboard"].to_px(w, h)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None, ""
    crop_up = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    try:
        res, _ = ocr_engine(crop_up)
    except Exception:
        return None, ""
    if not res:
        return None, ""

    texts = [str(item[1]).strip() for item in res if len(item) >= 2]
    joined = " ".join(texts)

    clock_m = re.search(r"\b([0-9]{1,2}:[0-9]{2})\b", joined)
    clock_str = clock_m.group(1) if clock_m else ""

    # Look for score pattern "2 - 1" or two isolated single digits before/above clock
    score_m = re.search(r"\b([0-9])\s*[-:]\s*([0-9])\b", re.sub(r"[0-9]{1,2}:[0-9]{2}", "", joined))
    if score_m:
        return (int(score_m.group(1)), int(score_m.group(2))), clock_str

    nums = [int(t) for t in texts if re.fullmatch(r"[0-9]", t)]
    if len(nums) == 2:
        return (nums[0], nums[1]), clock_str
    return None, clock_str


def run_stage0_ingest(
    video_path: str,
    sample_step: int = 2,
    extract_audio: bool = True,
) -> IngestResult:
    """Fast shot-cut detection, replay/cutscene filter, scoreboard goal anchoring & 16kHz audio extraction."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video: {video_path}")

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration_s = total_frames / max(src_fps, 1.0)

    try:
        from rapidocr_onnxruntime import RapidOCR
        ocr = RapidOCR()
    except Exception:
        ocr = None

    cut_frames: List[int] = [0]
    sampled_turf: Dict[int, float] = {}
    sampled_sb: Dict[int, bool] = {}
    score_timeline: List[Tuple[int, float, Tuple[int, int], str]] = []

    prev_hist: Optional[np.ndarray] = None
    prev_gray: Optional[np.ndarray] = None
    ocr_interval = max(1, int(round(src_fps * 1.0)))  # OCR scoreboard at 1 Hz

    fidx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if fidx % sample_step == 0:
            hist = _color_hist(frame)
            gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (96, 54))
            turf = _compute_turf_ratio(frame)
            has_sb = _has_fc27_scoreboard(frame)
            sampled_turf[fidx] = turf
            sampled_sb[fidx] = has_sb

            if prev_hist is not None and prev_gray is not None:
                hist_dist = float(cv2.compareHist(prev_hist.astype(np.float32), hist.astype(np.float32), cv2.HISTCMP_BHATTACHARYYA))
                mad = float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32)))) / 255.0
                # Sharp broadcast cut or FC 27 replay wipe graphic
                if (hist_dist > 0.36 and mad > 0.16) or hist_dist > 0.48:
                    if fidx - cut_frames[-1] >= int(src_fps * 0.6):
                        cut_frames.append(fidx)

            prev_hist = hist
            prev_gray = gray

            if fidx % ocr_interval < sample_step and has_sb:
                sc, clk = _parse_score_and_clock(ocr, frame)
                if sc is not None:
                    score_timeline.append((fidx, fidx / src_fps, sc, clk))
        fidx += 1

    cap.release()
    actual_frames = max(fidx, total_frames)
    if cut_frames[-1] < actual_frames - 1:
        cut_frames.append(actual_frames)

    # Classify each shot segment into LIVE_PLAY vs REPLAY vs MENU_OR_CUTSCENE
    segments: List[ShotSegment] = []
    live_mask = [False] * actual_frames
    for i in range(len(cut_frames) - 1):
        sf, ef = cut_frames[i], cut_frames[i + 1]
        seg_keys = [k for k in sampled_turf.keys() if sf <= k < ef]
        if not seg_keys:
            continue
        avg_turf = float(np.mean([sampled_turf[k] for k in seg_keys]))
        sb_ratio = float(np.mean([1.0 if sampled_sb[k] else 0.0 for k in seg_keys]))
        dur = (ef - sf) / max(src_fps, 1.0)
        if avg_turf >= 0.28 and (sb_ratio >= 0.35 or dur >= 4.0):
            kind = "LIVE_PLAY"
        elif avg_turf >= 0.20 and sb_ratio < 0.35:
            kind = "REPLAY"
        else:
            kind = "MENU_OR_CUTSCENE"
        segments.append(
            ShotSegment(
                start_frame=sf,
                end_frame=ef,
                start_s=round(sf / src_fps, 2),
                end_s=round(ef / src_fps, 2),
                kind=kind,
                turf_ratio=round(avg_turf, 3),
                scoreboard_ratio=round(sb_ratio, 3),
            )
        )
        if kind == "LIVE_PLAY":
            for k in range(sf, min(ef, actual_frames)):
                live_mask[k] = True

    # Detect monotonic scoreboard goal increments (majority-voted over 3 readings to reject OCR glitches)
    goal_anchors: List[ScoreGoalAnchor] = []
    confirmed_score: Optional[Tuple[int, int]] = None
    pending_score: Optional[Tuple[int, int]] = None
    pending_cnt = 0
    for f_i, ts_s, sc, clk in score_timeline:
        if confirmed_score is None:
            confirmed_score = sc
            continue
        if sc == confirmed_score:
            pending_score = None
            pending_cnt = 0
            continue
        # Only accept +1 increment on exactly one side
        dh = sc[0] - confirmed_score[0]
        da = sc[1] - confirmed_score[1]
        if (dh == 1 and da == 0) or (dh == 0 and da == 1):
            if pending_score == sc:
                pending_cnt += 1
            else:
                pending_score = sc
                pending_cnt = 1
            if pending_cnt >= 2:
                goal_anchors.append(
                    ScoreGoalAnchor(
                        timestamp_s=round(max(0.0, ts_s - 4.0), 2),
                        frame_idx=max(0, f_i - int(src_fps * 4.0)),
                        home_score=sc[0],
                        away_score=sc[1],
                        scoring_side="HOME" if dh == 1 else "AWAY",
                        clock_str=clk,
                    )
                )
                confirmed_score = sc
                pending_score = None
                pending_cnt = 0

    audio_wav = extract_audio_16k(video_path) if extract_audio else None

    return IngestResult(
        video_path=video_path,
        width=width,
        height=height,
        src_fps=src_fps,
        total_frames=actual_frames,
        duration_s=round(actual_frames / max(src_fps, 1.0), 2),
        segments=segments,
        live_frame_mask=live_mask,
        goal_anchors=goal_anchors,
        audio_16k_path=audio_wav,
        cut_frames=cut_frames,
    )
