"""Siege AI Engine v2 — Unified Staged GPU Pipeline & One-Shot Worker for Siege Studio.

Usage:
  python -m siege_ai_v2.pipeline --video <mp4_or_twitch_url> --run-id <id> --home Siege --away HELIOS

Stages run sequentially. Exposure and identity checks determine which results can be indexed.
  Stage 0: Shot-cut / replay filtering, scoreboard goal anchoring & 16 kHz audio extraction
  Stage 1-2: D-FINE-Large (FP16) + Synthetic-Fade Minimap U-Net + 3-Frame Fast Ball + BroadTrack 3D Homography
  Stage 3: DINOv2-Small Re-ID + Spectral Kit Clustering + 22-Player World EKF + RTS Bidirectional Smoothing
  Stage 4: 5-Signal Roster-Constrained Identity Binding (VPG Roster + HUD/Overhead OCR + DINOv2 Pro Gallery)
  Stage 5: Digital Game Audio + Gold PlayStyle+ + Precision Geometry + Multimodal Event Spotting
  Stage 6: Spearman Pitch Control + xT / VAEP / FC27 xG + Impect Packing + Off-Ball Runs + TacticAI Motifs
  Stage 7: Grounded Local Tactical Brief + SQLite Persistence + Siege Studio Match Room Export
"""
import argparse
import os
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from .config import DEFAULT_DB_PATH, DEFAULT_RUNS_DIR, MODEL_SPECS, PITCH_LENGTH_M, PITCH_WIDTH_M, free_vram, get_device
from .coverage import FrameStore, inspect_broadcast, reconstruction_coverage
from .stage0_ingest import download_twitch_or_url, run_stage0_ingest
from .stage1_calibration import BroadTrackPitchCalibrator
from .stage2_detectors import (
    DFinePlayerDetector,
    FadeProofMinimapReader,
    FastBall3FrameDetector,
    train_self_supervised_minimap_unet,
)
from .stage3_tracker import DinoV2ReIDExtractor, DualViewWorldTracker, TrackedWorldFrame
from .stage4_identity import RosterIdentitySolver
from .stage5_spotting import (
    analyze_game_audio,
    detect_overhead_playstyle_flashes,
    detect_precision_indicator,
    read_hud_power_bars,
    spot_multimodal_events,
)
from .stage6_tactics import (
    aggregate_player_vod_telemetry,
    annotate_events_xt_vaep,
    compute_pitch_control_timeline,
    compute_team_tactical_metrics,
    detect_offball_runs,
    mine_tactical_motifs,
)
from . import possession
from .batching import CameraInference
from . import camera_resume


def _json_default(obj):
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return str(obj)


def _emit_progress(stage: str, pct: int, msg: str) -> None:
    print(f"PROGRESS|{stage}|{pct}|{msg}", flush=True)


def _persist_vod_player_stats_sqlite(
    db_path: Path,
    run_id: str,
    player_telemetry: Dict[str, Dict],
    tactical_kpis: Dict,
    motifs: List[Dict],
    home_team: str,
    away_team: str,
    match_id: Optional[int] = None,
    league_slug: str = "",
    score_str: str = "",
    kickoff_utc: str = "",
    twitch_channel: str = "",
    vod_url: str = "",
    brief_text: str = "",
    has_frames: bool = True,
    queue_job=None,
    benchmarks=None,
) -> None:
    """Persist VOD-derived player heatmaps, VAEP, xT, xG, Line-Breaking Passes, club motifs & run metadata into SQLite."""
    if not db_path.exists():
        raise FileNotFoundError(db_path)
    try:
        conn = sqlite3.connect(str(db_path),timeout=20)
        if queue_job is not None:
            conn.execute('BEGIN IMMEDIATE')
            queue_job.verify(conn)
        cur = conn.cursor()
        cur.execute(
            """CREATE TABLE IF NOT EXISTS vod_player_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT,
                player_key TEXT,
                display_name TEXT,
                team TEXT,
                role_label TEXT DEFAULT '',
                minutes_played REAL DEFAULT 12.0,
                passes INTEGER DEFAULT 0,
                line_breaking_passes INTEGER DEFAULT 0,
                key_passes INTEGER DEFAULT 0,
                shots INTEGER DEFAULT 0,
                goals INTEGER DEFAULT 0,
                saves INTEGER DEFAULT 0,
                interceptions INTEGER DEFAULT 0,
                clearances INTEGER DEFAULT 0,
                xg REAL DEFAULT 0.0,
                xt REAL DEFAULT 0.0,
                vaep REAL DEFAULT 0.0,
                offball_runs INTEGER DEFAULT 0,
                press_resistance_pct REAL,
                playstyle_json TEXT DEFAULT '{}',
                heatmap_json TEXT DEFAULT '[]',
                updated_utc TEXT
            )"""
        )
        # Ensure all v2 columns exist on older SQLite schemas
        existing_cols = {r[1] for r in cur.execute("PRAGMA table_info(vod_player_stats)").fetchall()}
        for col_name, col_type in [
            ("team", "TEXT DEFAULT 'HOME'"),
            ("possessions_won","INTEGER"),
            ("possessions_lost","INTEGER"),
            ("turnovers_own_half","INTEGER"),
            ("review_json","TEXT"),
            ("role_label", "TEXT DEFAULT ''"),
            ("passes", "INTEGER DEFAULT 0"),
            ("line_breaking_passes", "INTEGER DEFAULT 0"),
            ("key_passes", "INTEGER DEFAULT 0"),
            ("shots", "INTEGER DEFAULT 0"),
            ("goals", "INTEGER DEFAULT 0"),
            ("saves", "INTEGER DEFAULT 0"),
            ("interceptions", "INTEGER DEFAULT 0"),
            ("clearances", "INTEGER DEFAULT 0"),
            ("xg", "REAL DEFAULT 0.0"),
            ("xt", "REAL DEFAULT 0.0"),
            ("vaep", "REAL DEFAULT 0.0"),
            ("offball_runs", "INTEGER DEFAULT 0"),
            ("press_resistance_pct", "REAL"),
            ("playstyle_json", "TEXT DEFAULT '{}'"),
            ("heatmap_json", "TEXT DEFAULT '[]'"),
            ("updated_utc", "TEXT DEFAULT ''"),
        ]:
            if col_name not in existing_cols:
                try:
                    cur.execute(f"ALTER TABLE vod_player_stats ADD COLUMN {col_name} {col_type}")
                except Exception:
                    pass

        cur.execute(
            """CREATE TABLE IF NOT EXISTS vod_club_motifs (
                run_id TEXT NOT NULL,
                club_name TEXT NOT NULL,
                motifs_json TEXT NOT NULL,
                kpis_json TEXT NOT NULL,
                updated_utc TEXT,
                PRIMARY KEY (run_id, club_name)
            )"""
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS vod_runs_meta (
                run_id TEXT PRIMARY KEY,
                match_id INTEGER,
                league_slug TEXT DEFAULT '',
                home_team TEXT DEFAULT '',
                away_team TEXT DEFAULT '',
                score_str TEXT DEFAULT '',
                kickoff_utc TEXT DEFAULT '',
                twitch_channel TEXT DEFAULT '',
                vod_url TEXT DEFAULT '',
                home_xg REAL DEFAULT 0.0,
                away_xg REAL DEFAULT 0.0,
                home_vaep REAL DEFAULT 0.0,
                away_vaep REAL DEFAULT 0.0,
                home_ppda REAL DEFAULT 0.0,
                away_ppda REAL DEFAULT 0.0,
                tactical_brief TEXT DEFAULT '',
                has_frames INTEGER DEFAULT 1,
                created_utc TEXT DEFAULT ''
            )"""
        )

        if not any(r[1]=="coverage_json" for r in cur.execute("PRAGMA table_info(vod_runs_meta)")):
            cur.execute("ALTER TABLE vod_runs_meta ADD COLUMN coverage_json TEXT")
        now = datetime.now(timezone.utc).isoformat()
        cur.execute("DELETE FROM vod_player_stats WHERE run_id=?", (run_id,))
        has_team_side = "team_side" in existing_cols
        for u, rec in player_telemetry.items():
            if rec.get("frames_seen", 0) < 10:
                continue
            rlbl = str(rec.get("role_label", ""))
            if has_team_side:
                cur.execute(
                    """INSERT INTO vod_player_stats (
                        run_id, player_key, display_name, team, team_side, role_label, passes, line_breaking_passes,
                        key_passes, shots, goals, saves, interceptions, clearances,
                        xg, xt, vaep, offball_runs, press_resistance_pct, playstyle_json, heatmap_json, updated_utc
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        run_id, u.lower(), u, rec["team"], rec["team"], rlbl, rec["passes"], rec["line_breaking_passes"],
                        rec["key_passes"], rec["shots"], rec["goals"], rec["saves"], rec["interceptions"],
                        rec["clearances"], rec["xg"], rec["xt"], rec["vaep"], rec["offball_runs"],
                        rec["press_resistance_pct"], json.dumps(rec["playstyle_triggers"]),
                        json.dumps(rec["heatmap_21x14"]), now,
                    ),
                )
            else:
                cur.execute(
                    """INSERT INTO vod_player_stats (
                        run_id, player_key, display_name, team, role_label, passes, line_breaking_passes,
                        key_passes, shots, goals, saves, interceptions, clearances,
                        xg, xt, vaep, offball_runs, press_resistance_pct, playstyle_json, heatmap_json, updated_utc
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        run_id, u.lower(), u, rec["team"], rlbl, rec["passes"], rec["line_breaking_passes"],
                        rec["key_passes"], rec["shots"], rec["goals"], rec["saves"], rec["interceptions"],
                        rec["clearances"], rec["xg"], rec["xt"], rec["vaep"], rec["offball_runs"],
                        rec["press_resistance_pct"], json.dumps(rec["playstyle_triggers"]),
                        json.dumps(rec["heatmap_21x14"]), now,
                    ),
                )

            cur.execute("""UPDATE vod_player_stats SET possessions_won=?,possessions_lost=?,
                turnovers_own_half=?,review_json=?,minutes_played=? WHERE run_id=? AND player_key=?""",
                (rec["possessions_won"],rec["possessions_lost"],rec["turnovers_own_half"],
                 json.dumps({k:v for k,v in rec.items() if k!="heatmap_21x14"},default=_json_default),
                 rec["observed_s"]/60,run_id,u.lower()))

        cur.execute("DELETE FROM vod_club_motifs WHERE run_id=?", (run_id,))
        for cname, side in [(home_team, "HOME"), (away_team, "AWAY")]:
            if not tactical_kpis.get("verified"):
                continue
            cmot = [m for m in motifs if m.get("team") == side]
            cur.execute(
                "INSERT OR REPLACE INTO vod_club_motifs (run_id, club_name, motifs_json, kpis_json, updated_utc) VALUES (?,?,?,?,?)",
                (run_id, cname, json.dumps(cmot), json.dumps(dict(tactical_kpis,club_side=side)), now),
            )

        cur.execute(
            """INSERT OR REPLACE INTO vod_runs_meta (
                run_id, match_id, league_slug, home_team, away_team, score_str, kickoff_utc,
                twitch_channel, vod_url, home_xg, away_xg, home_vaep, away_vaep,
                home_ppda, away_ppda, tactical_brief, has_frames, created_utc
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                run_id,
                match_id,
                league_slug,
                home_team,
                away_team,
                score_str,
                kickoff_utc,
                twitch_channel,
                vod_url,
                float(tactical_kpis.get("home_xg", 0.0)),
                float(tactical_kpis.get("away_xg", 0.0)),
                float(tactical_kpis.get("home_vaep", 0.0)),
                float(tactical_kpis.get("away_vaep", 0.0)),
                float(tactical_kpis.get("home_ppda", 0.0)),
                float(tactical_kpis.get("away_ppda", 0.0)),
                brief_text,
                1 if has_frames else 0,
                now,
            ),
        )
        cur.execute("UPDATE vod_runs_meta SET coverage_json=? WHERE run_id=?",
                    (json.dumps(tactical_kpis.get("coverage",{})),run_id))
        if queue_job is None:
            conn.commit()
        else:
            if queue_job.mid!=match_id:raise ValueError('Job fixture mismatch')
            from . import source_history
            source_history.record(conn,queue_job,tactical_kpis.get('coverage',{}),run_id)
            with queue_job.publishing(conn,run_id,tactical_kpis['verified'],benchmarks):
                conn.commit()
        conn.close()
    except Exception:
        if "conn" in locals():
            conn.close()
        raise


class InsufficientCoverage(ValueError):
    pass


def run_v2_pipeline(
    video_source: str,
    run_id: str,
    home_team: str = "Siege",
    away_team: str = "Opponent",
    target_fps: float = 10.0,
    max_seconds: Optional[float] = None,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    db_path: Path = DEFAULT_DB_PATH,
    home_attacks_right: bool = True,
    train_minimap_if_missing: bool = False,
    match_id: Optional[int] = None,
    league_slug: str = "",
    score_str: str = "",
    kickoff_utc: str = "",
    twitch_channel: str = "",
    vod_url: str = "",
    keep_frames: bool = True,
    throttle: str = "full",
    pre_streamed: Optional[Dict] = None,
    progress_cb=None,
    seek_offset_s: float = 0,
    automatic: bool = False,
    verified_tags: Optional[Tuple[str,str]] = None,
    lobby_data=None,
    benchmark_student: bool = False,
    queue_job=None,
    private: bool = False,
    compare_views=None,
) -> Dict:
    """Execute full Siege AI Engine v2 pipeline (Stages 0->7) and export directly into Siege Studio.

    Supports BOTH local MP4 / Twitch URL and zero-disk pre_streamed HLS frame buffers!
    """
    if private and (automatic or queue_job is not None or match_id is not None or
                    Path(db_path).resolve()==DEFAULT_DB_PATH.resolve() or not run_id.startswith("private_")):
        raise ValueError('Private analysis requires an isolated collection')
    if benchmark_student and (automatic or Path(db_path).resolve()==DEFAULT_DB_PATH.resolve()
                              or Path(runs_dir).resolve()==DEFAULT_RUNS_DIR.resolve()):
        raise ValueError('Student benchmark requires isolated outputs and a database copy')
    profile = {}
    stage_started = time.perf_counter()
    current_stage = "DECODE"
    def _emit_progress(stage, pct, msg):
        nonlocal stage_started,current_stage
        if stage != current_stage:
            now=time.perf_counter()
            profile[current_stage]=round(profile.get(current_stage,0)+now-stage_started,4)
            current_stage,stage_started=stage,now
        if progress_cb:
            progress_cb(stage, pct, msg)
        else:
            print(f"PROGRESS|{stage}|{pct}|{msg}", flush=True)

    if not run_id or Path(run_id).name != run_id or run_id in (".",".."):
        raise ValueError("Invalid run ID")
    t_start = time.time()
    out_dir = runs_dir / run_id
    if queue_job is not None and (queue_job.mid!=match_id or runs_dir.resolve()!=queue_job.stage):
        raise ValueError('Expected isolated queue staging folder')
    frames_dir = out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    if keep_frames:
        frames_dir.mkdir(parents=True, exist_ok=True)

    # Throttle presets: full | balanced | eco
    batch_sz = 8 if throttle == "full" else (4 if throttle == "balanced" else 2)
    inter_batch_sleep = 0.0 if throttle == "full" else (0.015 if throttle == "balanced" else 0.04)
    target_fps = min(target_fps, {"full": 10., "balanced": 6., "eco": 4.}[throttle])

    native_store=None
    if pre_streamed is not None:
        sampled_frames: List[np.ndarray] = pre_streamed["frames"]
        native_store=getattr(sampled_frames,"native",None)
        sampled_indices: List[int] = pre_streamed["indices"]
        src_fps = float(pre_streamed["eff_fps"])
        eff_fps = src_fps
        stride = 1
        fh_0, fw_0 = sampled_frames[0].shape[:2] if sampled_frames else (720, 1280)
    else:
        # Support Twitch URL or local MP4 seamlessly
        video_path = video_source
        if video_source.startswith(("http://", "https://")):
            _emit_progress("DOWNLOAD", 2, "Downloading VOD locally via yt-dlp...")
            dl_dir = runs_dir.parent / "uploads"
            video_path = download_twitch_or_url(video_source, dl_dir, max_duration_s=int(max_seconds) if max_seconds else None)

        if train_minimap_if_missing and not MODEL_SPECS["minimap_unet"].exists():
            _emit_progress("SELF_SUPERVISE", 5, "Training fade-proof Minimap U-Net (self-supervised on GPU)...")
            tr_res = train_self_supervised_minimap_unet([video_path], epochs=14)
            print(f"[MinimapUNet] {tr_res}", flush=True)
            free_vram()

        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.
        stride = max(1, round(fps / target_fps))
        eff_fps = fps / stride
        sampled_frames = FrameStore()
        try:
            while not max_seconds or len(sampled_frames) < max_seconds * eff_fps:
                ok, frame = cap.read()
                if not ok:
                    break
                if queue_job is not None and eff_fps==6 and frame.shape[:2]!=(720,1280):
                    if native_store is None:native_store=FrameStore()
                    native_store.append(frame)
                sampled_frames.append(cv2.resize(frame, (1280,720), interpolation=cv2.INTER_AREA))
                for _ in range(stride-1):
                    if not cap.grab():
                        break
        finally:
            cap.release()
        src_fps, stride = eff_fps, 1
        sampled_indices = range(len(sampled_frames))

    n_samp = len(sampled_frames)
    if n_samp == 0:
        raise RuntimeError("Decoded 0 frames")
    abbr = {}
    if db_path.exists():
        with closing(sqlite3.connect(str(db_path))) as lookup:
            if lookup.execute("SELECT 1 FROM sqlite_master WHERE name='clubs'").fetchone():
                abbr = dict(lookup.execute("SELECT team_name, team_abbr FROM clubs WHERE team_name IN (?,?)",
                                           (home_team,away_team)))
    board_log=[]
    ingest, coverage = inspect_broadcast(sampled_frames,eff_fps,video_source,home_team,away_team,
        verified_tags or (abbr.get(home_team) or "",abbr.get(away_team) or ""),_emit_progress,
        radar_pairs=((pre_streamed or {}).get('symbols') or {}).get('paired'),
        **({"board_log":board_log} if compare_views else {}))
    if score_str and coverage["last_score"] != score_str:
        coverage["verified"] = False
    if automatic and not coverage["clock_complete"]:
        raise InsufficientCoverage(f"Clock covers {coverage['clock_bins']}/9 intervals, {coverage['live_seconds']}s live, reset={coverage['clock_reset']}")
    if automatic and score_str and coverage["last_score"] and coverage["last_score"]!=score_str:
        raise InsufficientCoverage(f"Scoreboard {coverage['last_score']} disagrees with fixture {score_str}. Check match window.")
    if automatic and queue_job and compare_views and score_str and coverage['last_score']==score_str:
        try:
            coverage['opposing_view']=compare_views(board_log,sampled_frames,eff_fps,out_dir)
        except InterruptedError:raise
        except Exception as exc:
            coverage['opposing_view']=dict(status='comparison unavailable',error=type(exc).__name__)
    lineup_args=None
    anonymous_pitch=None
    anonymous_view=None
    pitch_inputs=None
    candidate=None
    if automatic and match_id and db_path.exists() and not coverage['verified']:
        from .broadcast_candidate import support
        from .baseline import read as connect_readonly
        with closing(connect_readonly(db_path)) as lookup:
            candidate=support(lookup,match_id,[home_team,away_team],vod_url,seek_offset_s,score_str,coverage)
        if not candidate and coverage.get('opposing_view',{}).get('status')=='aligned':
            candidate=dict(scope='anonymous camera review',fixture=match_id,clubs=[home_team,away_team],
                           offset=seek_offset_s,tags=coverage['scoreboard'],score=score_str,
                           vod=coverage['opposing_view']['primary'],reason='Opposing lobbies, clocks and movement',
                           publication=False)
        if candidate:
            coverage['broadcast_candidate']=candidate
            _emit_progress("LINEUP",17,"Possible broadcast match. Keeping camera review anonymous.")
    if match_id and db_path.exists() and coverage['verified']:
        try:
            from . import lobby
            from .lineup_report import write_report
            with closing(sqlite3.connect(str(db_path))) as lookup:
                participants=lobby.roster(lookup,match_id,[home_team,away_team])
            if participants:
                _emit_progress("LINEUP",17,"Matching lineup slots to kickoff radar")
                symbols=pre_streamed.get('symbols') if pre_streamed else None
                if symbols and symbols.get('paired') and queue_job is not None:
                    symbols['retain_pairs']=False
                if symbols is None:
                    from .classic_radar import Scanner
                    scanner=Scanner(eff_fps)
                    for idx in range(n_samp):
                        if not scanner.enabled:break
                        if idx%120==0:_emit_progress("LINEUP",17,f"Reading radar {idx}/{n_samp}")
                        scanner.append(sampled_frames[idx])
                    symbols=scanner.finish()
                if lobby_data is None:
                    end=min(n_samp,round(150*eff_fps))
                    lobby_data=lobby.inspect(((seek_offset_s+i/eff_fps,sampled_frames[i])
                        for i in range(end-1,-1,-max(1,round(eff_fps*5))) if not ingest.live_frame_mask[i]),participants)
                lineup_args=(out_dir,match_id,[home_team,away_team],participants,
                    lobby_data,symbols,eff_fps,seek_offset_s,vod_url,ingest.live_frame_mask)
        except InterruptedError:
            raise
        except Exception as exc:
            # Optional evidence must not invalidate an otherwise verified run.
            coverage['lineup_tracking']=dict(status='report unavailable',error=type(exc).__name__)

    if pre_streamed:
        ingest.audio_16k_path = pre_streamed.get("audio_16k_path")
    else:
        from .stage0_ingest import extract_audio_16k
        ingest.audio_16k_path = extract_audio_16k(video_path)
    try:
        audio_cues = analyze_game_audio(ingest.audio_16k_path, target_fps=eff_fps, num_frames=n_samp)
    finally:
        if not pre_streamed and ingest.audio_16k_path:
            Path(ingest.audio_16k_path).unlink(missing_ok=True)

    from . import radar_route
    radar=None
    changes=None
    if (automatic and not benchmark_student and lineup_args and get_device()=='cuda'
            and radar_route.eligible(symbols,lobby_data,coverage['verified'],throttle,keep_frames,score_str)):
        try:
            radar=radar_route.prepare(lineup_args,sampled_frames,ingest,coverage,score_str,
                verified_tags or (abbr.get(home_team) or "",abbr.get(away_team) or ""),
                (pre_streamed or {}).get('period_starts',()),queue_job,db_path,_emit_progress)
        except InterruptedError:
            raise
        except (ValueError,OSError) as exc:
            coverage['radar_trial']={'status':'fallback','reason':str(exc)[:160]}
        free_vram()

    if radar:
        reconstruction,screen,ledger,replay_data,replay_detail=radar
        world_frames=reconstruction.frames
        cut_set=reconstruction.cuts
        home_attacks_right=True
        changes=radar_route.changes(ledger,world_frames,participants,reconstruction.identities)
        camera_detections=screen['detections']
        orientation=screen['kit_assignment']
        lineup_args=None
        detector_limit,oom_retries=screen['detector_batch_limit'],screen['oom_retries']
        fusion_counts=dict(fused_cam_radar_updates=None,main_cam_updates=None,minimap_unet_updates=None)
    else:
        # ==================== STAGE 1-2: D-FINE-LARGE + MATCH-LOCKED MINIMAP + CALIBRATION + BALL ====================
        detector_name='PlayerNet' if benchmark_student else 'D-FINE-Large'
        _emit_progress("STAGE_1_2", 18, f"Running {detector_name}, minimap and camera calibration")
        if benchmark_student:
            from .fast_players import StudentDetector,ball_boxes,MODEL as student_weights
            from .baseline import digest
            detector=StudentDetector()
            coverage['experimental_player_model']=digest(student_weights)
        else:
            detector = DFinePlayerDetector()
            if throttle!='eco' and (os.cpu_count() or 2)>=8:detector.mask_workers=2
        minimap_reader = FadeProofMinimapReader()
        calibrator = BroadTrackPitchCalibrator(ingest.width, ingest.height)
        ball_det = FastBall3FrameDetector()

        # Global match-locked minimap detection (ONE locked Home/Away palette across entire match -> 0 team flip-flops!)
        all_minimap = minimap_reader.detect_sequence(sampled_frames, home_attacks_right=home_attacks_right,
            progress=lambda i: _emit_progress("RADAR",18,f"Reading radar {i}/{n_samp}"))

        inference = CameraInference(detector,batch_sz)
        camera=None
        if (coverage['verified'] or candidate) and detector.device=='cuda':
            from .camera_stream import CameraStream
            camera=CameraStream(detector.device)
        _emit_progress("STAGE_1_2",18,"Detecting camera players and ball")
        cache=None
        if queue_job is not None and camera is not None and isinstance(sampled_frames,FrameStore) and not benchmark_student:
            key,ball=camera_resume.signature(detector,batch_sz,eff_fps,seek_offset_s,
                vod_url,(pre_streamed or {}).get('period_starts',()))
            cache=camera_resume.Chunks(db_path,queue_job,sampled_frames,ingest.live_frame_mask,key,ball)
            coverage['camera_checkpoints']=cache.metrics
        if private and pre_streamed and pre_streamed.get('private_chunks') and not benchmark_student and detector.device=='cuda':
            owner=pre_streamed['private_chunks']
            key,ball=camera_resume.signature(detector,batch_sz,eff_fps,seek_offset_s,
                owner.key,pre_streamed.get('period_starts',()),include_camera=camera is not None)
            cache=camera_resume.Chunks(owner.db,owner,sampled_frames,ingest.live_frame_mask,key,ball)
            coverage['camera_checkpoints']=cache.metrics
        def camera_progress(s):
            pct = 18 + int(34.0 * s / max(n_samp, 1))
            _emit_progress("STAGE_1_2",pct,f"{detector_name} + minimap: {s}/{n_samp} frames")
        all_cam_players,all_cam_balls=camera_resume.detect(sampled_frames,ingest.live_frame_mask,
            batch_sz,inference,camera,inter_batch_sleep,camera_progress,cache)

        camera_detections = sum(map(len,all_cam_players))
        _emit_progress("CAMERA",52,f"{camera_detections} player detections")
        detector.unload()
        if benchmark_student:
            all_cam_balls=ball_boxes(camera,ingest,(pre_streamed or {}).get('period_starts',()),eff_fps)
        if camera is not None:
            camera.model=None
        free_vram()

        # Calibrate 3D homography + run 3-frame WASB-style fast ball tracker across every sampled frame
        cut_set = set(ingest.cut_frames)|set((pre_streamed or {}).get('period_starts',()))
        cut_set.update(i for i in range(1,n_samp) if ingest.live_frame_mask[i]!=ingest.live_frame_mask[i-1])
        from .stage2_detectors import Ball3DObservation, MinimapDetections
        all_calibs = []
        all_ball3d = []
        from .stage1_calibration import prepared_frames
        workers=1 if throttle=='eco' else min(3,max(1,(os.cpu_count() or 2)//4))
        for i,features in prepared_frames(sampled_frames,sampled_indices,ingest.live_frame_mask,workers):
            src_i = sampled_indices[i]
            is_cut = src_i in cut_set
            if is_cut:ball_det=FastBall3FrameDetector()
            if i % 100 == 0:
                _emit_progress("CALIBRATE",52+int(4*i/n_samp),f"Pitch and ball {i}/{n_samp}")
            if not ingest.live_frame_mask[src_i]:
                all_minimap[i] = MinimapDetections([],[],None,0.)
                all_calibs.append(all_calibs[-1] if all_calibs else calibrator.calibrate_frame(src_i,sampled_frames[i],[],[],features=features))
                all_ball3d.append(Ball3DObservation(False))
                continue
            foot_pts = [b.foot_px for b in all_cam_players[i]]
            mm = all_minimap[i]
            mm_pts = [(x, y) for x, y, _ in (mm.home_world + mm.away_world)]
            b_prior = (mm.ball_world[0], mm.ball_world[1]) if mm.ball_world is not None else None
            cal = calibrator.calibrate_frame(src_i, sampled_frames[i], foot_pts, mm_pts, b_prior, is_cut=is_cut,features=features)
            all_calibs.append(cal)

            prev_f = sampled_frames[i - 1] if i > 0 and not is_cut else None
            next_f = sampled_frames[i + 1] if i + 1 < n_samp and sampled_indices[i+1] not in cut_set else None
            b3 = ball_det.detect_frame(
                prev_f,
                sampled_frames[i],
                next_f,
                all_cam_balls[i],
                all_cam_players[i],
                cal.H_img_to_world,
                cal.H_world_to_img,
                mm.ball_world,
            )
            all_ball3d.append(b3)

        # ==================== STAGE 3: DINOv2-SMALL RE-ID + JOINT KIT LOCK + 22-PLAYER TRACKLET STITCHER ====================
        _emit_progress("STAGE_3", 56, "Extracting DINOv2-Small Re-ID & stitching 22 continuous world tracks...")
        reid = DinoV2ReIDExtractor()
        all_embs: List[np.ndarray] = []
        all_labs: List[np.ndarray] = []

        tracker = DualViewWorldTracker(fps=eff_fps, home_attacks_right=home_attacks_right)

        # Pass 3A: Extract DINOv2-S embeddings + 6D torso/shorts Lab -> fit joint outlier-rejected kit classifier
        for i in range(n_samp):
            if i % 100 == 0:
                _emit_progress("REID",56+int(9*i/n_samp),f"Local player embeddings {i}/{n_samp}")
            # Sample appearance on keyframes. Retain all kit colours, feet and ball observations.
            embed = throttle=="full" or i in cut_set or i % max(1,round(eff_fps/(2 if throttle=="balanced" else 1))) == 0
            image=sampled_frames[i] if all_cam_players[i] else None
            if (camera is not None and lineup_args and lobby_data
                    and symbols.get('layout','circles')=='circles'):
                camera.observe_bodies(image,all_cam_players[i])
            embs, labs = reid.extract(image, all_cam_players[i],embed=embed)
            all_embs.append(embs)
            all_labs.append(labs)
            for j, (b, lb) in enumerate(zip(all_cam_players[i], labs)):
                v = all_calibs[i].H_img_to_world @ np.array([b.foot_px[0], b.foot_px[1], 1.0])
                wx = float(v[0] / v[2]) if abs(v[2]) > 1e-6 else 52.5
                emb_j = embs[j] if j < len(embs) else None
                if emb_j is not None:
                    tracker.kit_clf.observe(lb, wx, emb=emb_j)
            if inter_batch_sleep > 0 and i % 4 == 0:
                time.sleep(inter_batch_sleep)
        tracker.kit_clf.fit(home_attacks_right=home_attacks_right)
        tracker.align_kit_polarity_with_minimap(all_calibs, all_cam_players, all_embs, all_labs, all_minimap)
        from .kit_evidence import assignment
        orientation=assignment(tracker.kit_clf,coverage.get('kit_swatches',{}))
        coverage['kit_assignment']=orientation
        if candidate and orientation['status']=='provisional':
            if orientation['flip']:
                tracker.kit_clf.flip_teams()
            if camera is not None:
                from .lineup_report import write_report
                anonymous=(pre_streamed or {}).get('symbols') or {}
                review_symbols={'rows':[],'anonymous_shapes':anonymous.get('anonymous_shapes'),
                                'fade_shapes':anonymous.get('fade_shapes'),
                                'shape_layout':anonymous.get('shape_layout','triangles')}
                pair=coverage.get('opposing_view',{})
                if lobby_data and review_symbols['anonymous_shapes'] and candidate.get('vod'):
                    # The local camera is usable even when no second VOD was registered.
                    review_symbols['selected_inputs']=(db_path,lobby_data,all_cam_players,candidate['vod'])
                if (lobby_data and review_symbols['anonymous_shapes'] and pair.get('status')=='aligned'
                        and pair.get('match_id')==match_id and pair.get('primary')==candidate.get('vod')):
                    if pair.get('peer_samples') and pair['peer_samples']==len(anonymous.get('peer_motion',{})):
                        review_symbols['peer_motion']=anonymous['peer_motion']
                lineup_args=(out_dir,match_id,[home_team,away_team],[],None,
                             review_symbols,
                             eff_fps,seek_offset_s,vod_url,ingest.live_frame_mask)
        if camera is not None:
            _emit_progress("CAMERA_CONTROL",64,"Checking camera ball and visible control changes")
            try:
                coverage['camera_control']=camera.finish(out_dir,match_id,ingest,all_cam_players,all_labs,
                    tracker.kit_clf,eff_fps,seek_offset_s,(pre_streamed or {}).get('period_starts',()),frames=sampled_frames)
                if orientation['status']=='provisional' and (not orientation['flip'] or candidate):
                    coverage['camera_control']['kit_basis']='scoreboard'
                    if candidate:coverage['camera_control']['broadcast_candidate']=candidate
            except InterruptedError:
                raise
            except Exception as exc:
                coverage['camera_control']=dict(status='report unavailable',error=type(exc).__name__)
            camera=None
        if (not lineup_args and automatic and match_id and not coverage['verified']
                and pre_streamed and lobby_data):
            from .lineup_report import write_report,radar_only_inputs
            isolated=radar_only_inputs(pre_streamed.get('symbols'),lobby_data,coverage,score_str,eff_fps)
            if isolated:
                lineup_args=(out_dir,match_id,[home_team,away_team],[],None,
                             isolated,eff_fps,seek_offset_s,vod_url,ingest.live_frame_mask)
        if lineup_args:
            capture={}
            try:
                boundaries=set(ingest.cut_frames)|set((pre_streamed or {}).get('period_starts',()))
                coverage['lineup_tracking']=write_report(*lineup_args,camera=coverage.get('camera_control'),cuts=boundaries,capture=capture,
                    store=sampled_frames,progress=lambda:_emit_progress('LINEUP',64,'Checking overhead marker colours'))
            except InterruptedError:
                raise
            except Exception as exc:
                coverage['lineup_tracking']=dict(status='report unavailable',error=type(exc).__name__)
            if (automatic and candidate and lobby_data and capture.get('pitch_marks')
                    and capture.get('detail') and capture.get('data',{}).get('solo')):
                pitch_inputs=(capture['data'],capture['detail'],capture['pitch_marks'],
                              lineup_args[5].get('peer_motion'),lineup_args[5].get('anonymous_shapes'))
            if (automatic and not coverage['verified'] and candidate and lobby_data and
                    capture.get('data',{}).get('solo') and coverage.get('opposing_view')):
                from .anonymous_world import reconstruct as anonymous_reconstruction
                try:
                    anonymous_pitch=anonymous_reconstruction(capture['data'],coverage,lobby_data['side'],match_id,
                        vod_url,seek_offset_s,eff_fps,ingest.live_frame_mask,cut_set)
                    if anonymous_pitch:
                        anonymous_view=capture['data']
                except (KeyError,ValueError,TypeError,IndexError) as error:
                    coverage['anonymous_pitch_error']=type(error).__name__
            capture.clear()
            lineup_args=None
        reid.unload()
        free_vram()

        # Pass 3B: Joint Team-Aware EKF Fusion + Global Tracklet Stitcher & RTS Bidirectional Smoother
        if anonymous_pitch:
            world_frames,cut_set=anonymous_pitch
            coverage['anonymous_pitch']=dict(source='paired_hud',analysis_eligible=False,
                orientation='broadcast',ball='gold candidate',primary_side=lobby_data['side'])
            _emit_progress("TRACK",69,"Using anonymous radar positions checked across both broadcasts")
        else:
            world_frames: List[TrackedWorldFrame] = []
            view_start,next_view_id=0,1
            for i in range(n_samp):
                src_i = sampled_indices[i]
                if i and src_i in cut_set:
                    next_view_id=tracker.finish_view(world_frames[view_start:i],next_view_id)
                    view_start=i
                ts_s = src_i / max(src_fps, 1.0)
                is_live = ingest.live_frame_mask[src_i] if src_i < len(ingest.live_frame_mask) else True
                if i % 200 == 0:
                    _emit_progress("TRACK",65+int(5*i/n_samp),f"Tracking {i}/{n_samp}")
                wf = tracker.step_frame(
                    frame_idx=src_i,
                    timestamp_s=ts_s,
                    calib=all_calibs[i],
                    cam_boxes=all_cam_players[i],
                    cam_embs=all_embs[i],
                    cam_labs=all_labs[i],
                    minimap=all_minimap[i],
                    ball_obs=all_ball3d[i],
                    is_live=is_live,
                    frame_wh=(ingest.width, ingest.height),
                )
                world_frames.append(wf)

            tracker.finish_view(world_frames[view_start:],next_view_id)
        # Keep counters, release dense covariance histories before OCR and JSON export.
        tracker.tracks.clear()
        tracker.ball_track = None
        del all_embs, all_labs, all_cam_players, all_cam_balls, all_minimap

        detector_limit,oom_retries=inference.limit,inference.retries
        fusion_counts=dict(fused_cam_radar_updates=tracker.fused_updates,
            main_cam_updates=tracker.cam_only_updates,minimap_unet_updates=tracker.minimap_only_updates)

    # ==================== STAGE 4: 5-SIGNAL ROSTER-CONSTRAINED IDENTITY & ROLE BINDING ====================
    from . import continuity
    camera_splits={} if radar or anonymous_pitch else continuity.split_camera(world_frames,cut_set)
    anonymous = bool(automatic and not coverage['verified'])
    _emit_progress("STAGE_4",70,"Tracking anonymously pending fixture confirmation" if anonymous else
                   "Binding player identities and relative formation roles")
    id_solver = RosterIdentitySolver(
        home_team,
        away_team,
        db_path=db_path,
        home_attacks_right=home_attacks_right,
        match_id=match_id,
    )
    ocr_step = max(1, int(round(eff_fps * 1.5)))

    playstyle_flashes: Dict[int, Dict[int, float]] = {}
    precision_by_frame: Dict[int, Tuple[str, float]] = {}
    power_by_frame: Dict[int, Tuple[float, float]] = {}

    from .preview_frames import frames_for_review
    previews=[]
    def hud_progress(i):
        _emit_progress("IDENTITY",70+int(10*i/n_samp),f"HUD and mechanics {i}/{n_samp}")
    review_frames=() if anonymous_pitch and not keep_frames else frames_for_review(
        sampled_frames,world_frames,frames_dir if keep_frames else None,hud_progress)
    for i,wf,frame,preview in review_frames:
        if preview is not None:previews.append(preview)
        if anonymous_pitch or not wf.is_live:continue
        lpw, rpw = read_hud_power_bars(frame)
        power_by_frame[wf.frame_idx] = (lpw, rpw)
        if wf.is_live:
            if not radar and not anonymous and i % ocr_step == 0:
                id_solver.observe_frame_ocr(frame, wf, read_overhead=True)
            fl = detect_overhead_playstyle_flashes(frame, wf)
            if fl:
                playstyle_flashes[wf.frame_idx] = fl
            if max(lpw, rpw) >= 0.08:
                bpx = wf.ball.px if wf.ball is not None else None
                pk, pc = detect_precision_indicator(frame, bpx)
                if pk != "NONE":
                    precision_by_frame[wf.frame_idx] = (pk, pc)

    id_map = {} if radar or anonymous else id_solver.solve_views(world_frames,cut_set)
    continuity_report,conflicts=continuity.audit(world_frames,cut_set,eff_fps)
    if radar:continuity_report['radar_splits']=reconstruction.summary.get('continuity_splits',0)
    else:continuity_report['camera_splits']=camera_splits
    coverage['track_continuity']=continuity_report
    if not radar and not anonymous:
        resolved=continuity.restrict_names(world_frames,id_map,
                    (id_solver.home_roster,id_solver.away_roster),conflicts)
        continuity_report['withheld_named_tracks']=len(id_map)-len(resolved)
        id_map=resolved
    # Propagate auto-verified attacking direction downstream to Stages 5 & 6!
    home_attacks_right = id_solver.home_attacks_right

    # ==================== STAGE 5: MULTIMODAL AUDIO-VISUAL ACTION SPOTTING ====================
    _emit_progress("STAGE_5", 80, "Spotting audio-visual actions, FC 27 mechanics & PlayStyle+ triggers...")
    if anonymous_pitch:
        # Radar sides are in broadcast coordinates. Direction and action ownership are unresolved.
        events,offball_runs,pitch_control,motifs,player_telemetry=[],[],[],[],{}
        tactical_kpis={}
    else:
        events = spot_multimodal_events(
            frames=world_frames,
            audio=audio_cues,
            goal_anchors=ingest.goal_anchors,
            playstyle_flashes_by_frame=playstyle_flashes,
            precision_by_frame=precision_by_frame,
            power_by_frame=power_by_frame,
            home_attacks_right=home_attacks_right, cuts=cut_set,
        )

        from .pass_evidence import filter_actions
        events=filter_actions(events,possession.control_spells(world_frames,cut_set),coverage,
                              out_dir,match_id,run_id,seek_offset_s,eff_fps,len(world_frames))

        # ==================== STAGE 6: PITCH CONTROL, xT/VAEP, OFF-BALL RUNS & TACTICAI MOTIFS ====================
        _emit_progress("STAGE_6", 88, "Computing Pitch Control, xT/VAEP, Off-Ball Runs & TacticAI motifs...")
        annotate_events_xt_vaep(events, home_attacks_right=home_attacks_right)
        offball_runs = detect_offball_runs(world_frames, events, home_attacks_right=home_attacks_right,cuts=cut_set)
        tactical_kpis = compute_team_tactical_metrics(world_frames, events, offball_runs, home_attacks_right=home_attacks_right)
        pitch_control = compute_pitch_control_timeline(world_frames, sample_hz=2.0)
        motifs = mine_tactical_motifs(world_frames, events, home_attacks_right=home_attacks_right)
        player_telemetry = {} if radar else aggregate_player_vod_telemetry(world_frames, events, offball_runs)
    # Attach verified relative-formation role labels (LCB/CCB/RCB/CDM/CAM/LST/etc.) to player_telemetry
    role_by_user: Dict[str, str] = {}
    for wf in world_frames:
        for p in wf.home_players + wf.away_players:
            if p.role_label:
                role_by_user[possession.player_key(p)] = p.role_label
    for u, rec in player_telemetry.items():
        rec["role_label"] = role_by_user.get(u, "")

    # ==================== STAGE 7: LOCAL ANALYST & SIEGE STUDIO EXPORT ====================
    _emit_progress("STAGE_7", 94, "Generating grounded tactical brief & exporting Match Room assets...")
    review = possession.enrich([] if anonymous_pitch else world_frames,events,offball_runs,
                               player_telemetry,home_attacks_right,cut_set,seek_offset_s,changes)
    coverage["named_tracks"] = len(set(v[0] for v in id_map.values()))
    coverage["named_track_fragments"] = len(id_map)
    coverage["lineup"] = ({"HOME": [], "AWAY": []} if anonymous else
                          {"HOME": id_solver.home_names, "AWAY": id_solver.away_names})
    coverage["unresolved"] = [u for names in coverage["lineup"].values() for u in names if u not in player_telemetry]
    reconstruction_counts = reconstruction_coverage(world_frames)
    coverage["reconstruction"] = reconstruction_counts
    live_count = max(1, reconstruction_counts["live_samples"])
    coverage["observed_ball_pct"] = round(100*reconstruction_counts["ball_samples"]/live_count,1)
    coverage["both_teams_pct"] = round(100*reconstruction_counts["both_five_samples"]/live_count,1)
    coverage["control_count"] = len(review["control_spells"])
    coverage["checks"] = {
        "clock": coverage["clock_complete"], "teams": coverage["teams_match"],
        "score": not score_str or score_str==coverage["last_score"],
        "ball": coverage["observed_ball_pct"]>=35, "players": coverage["both_teams_pct"]>=40,
        "control": len(review["control_spells"])>=20 and all(t["regains"] for t in review["teams"].values())
    }
    if anonymous:
        coverage['checks']['league_binding']=False
    if radar:
        coverage['checks']['independent_radar_validation']=False
    elif orientation.get('flip'):
        coverage["checks"]["kit_agreement"]=False
    if benchmark_student:
        coverage["checks"]["production_detector"]=False
    if private:
        coverage["checks"]["league_binding"]=False
        coverage["scope"]="private"
    coverage["verified"] = all(coverage["checks"].values())
    ids = {(side,r.username):r.vpg_user_id for side,roster in
           [("HOME",id_solver.home_roster),("AWAY",id_solver.away_roster)] for r in roster}
    for u,rec in player_telemetry.items():
        rec["observed_s"] = round(rec["frames_seen"]/eff_fps,1)
        rec["identity_supported"] = bool(rec["frames_seen"] and any(u==v[0] for v in id_map.values()))
        rec["vpg_user_id"] = None if anonymous else (ids.get((rec["team"],u)) or None)
    prefix = "Estimated" if coverage["verified"] else "Provisional · check fixture and tracking"
    brief_text = (f"{prefix} · {coverage['live_seconds']}s live · {coverage['named_tracks']} distinct names · "
                  f"{coverage['observed_ball_pct']}% ball coverage\n" + possession.describe(review,home_team,away_team))
    if anonymous:
        brief_text="Anonymous review · Fixture unconfirmed. Personal actions and ratings withheld."
    if anonymous_pitch:
        brief_text=("Anonymous radar review · Broadcast orientation. Gold marks a possible ball location. "
                    "Fixture, player identities and control are unconfirmed. See lineup review for movement.")
    if radar:
        info=reconstruction.summary
        brief_text=(f"Lineup review · {info['candidates']} candidate players · "
                    f"{info['both_eight']}/{info['live']} live samples with 8+ players on both sides.\n"
                    f"{home_team} · {review['teams']['HOME']['regains']} possible wins. "
                    f"{away_team} · {review['teams']['AWAY']['regains']} possible wins. "
                    "Open lineup review for the evidence and gaps.")
    brief_text += (f"\nAll 22 positions and the ball appeared together in "
                   f"{reconstruction_counts['seconds_with_all_22_and_ball']}/"
                   f"{reconstruction_counts['live_seconds_sampled']} live seconds "
                   f"({reconstruction_counts['all_22_and_ball_samples']}/{reconstruction_counts['live_samples']} samples). "
                   "Positions alone do not establish player identity.")
    brief_text += "\n" + continuity.describe(continuity_report)
    if not reconstruction_counts["shape_coverage_pass"]:
        brief_text += "\nToo few visible players for a whole-match team shape assessment."
    if not coverage["verified"]:
        brief_text += "\nInsufficient evidence for " + ", ".join(k for k,v in coverage["checks"].items() if not v)
    if coverage["unresolved"]:
        brief_text += "\nLineup without a reliable track · " + ", ".join(coverage["unresolved"])
    event_rows = [dict(e.to_dict(),vod_s=round(e.timestamp_s+seek_offset_s,2)) for e in events]
    for run in offball_runs:
        event_rows.append(dict(run.to_dict(),category="RUN",action=run.run_type,
                               vod_s=round(seek_offset_s+run.timestamp_s,2),
                               summary=f"{run.distance_m}m off the ball over {run.duration_s}s."))
    for goal in coverage["score_changes"]:
        event_rows.append(dict(goal,category="GOAL",action="SCOREBOARD "+goal["score"],
                               vod_s=round(seek_offset_s+goal["timestamp_s"],2),
                               summary="First sustained scoreboard change. Scorer not inferred."))
    for turnover in review["turnovers"]:
        if turnover.get("progressed_in_5s"):
            turnover["phase"] = "TRANSITION · 10m+ IN 5s"
    event_rows.extend(review["turnovers"])
    for t in review["turnovers"]:
        loss=dict(t,player_username=t["previous_player"],team=t["previous_team"],
                  action="POSSESSION_LOST",category="TURNOVER")
        if radar:
            loss['candidate_vpg_user_id']=t['previous_candidate_vpg_user_id']
            loss['summary']='Possible last touch before a team loss. Responsibility unassigned.'
            loss.pop('zone',None)
        event_rows.append(loss)
    for s in review["control_spells"]:
        if "carry_m" in s:
            event_rows.append(dict(s,action="CARRY",category="CARRY",player_username=s["player"],
                                   summary=f"Carried {s['carry_m']}m from the {s['zone']}."))
    event_rows.sort(key=lambda row:row["timestamp_s"])
    for i,row in enumerate(event_rows):
        row["event_id"] = i+1

    if radar:
        from .radar_profiles import profiles
        player_telemetry=profiles(reconstruction,ledger,participants,event_rows)

    # Export 640x360 dual-viewer VOD JPEG frames (optional via keep_frames) + live D-FINE/Identity overlay boxes!
    vod_overlay_rows = []
    last_hud = ("", "")
    for i,(fname,fw,fh) in enumerate(previews):
        wf = world_frames[i]
        if wf.frame_idx in id_solver.hud_samples:
            last_hud = id_solver.hud_samples[wf.frame_idx]

        boxes_norm = []
        for p in wf.home_players + wf.away_players:
            if p.cam_box is None:
                continue
            x1, y1, x2, y2 = p.cam_box
            lbl_name = p.username or f"#{p.track_id}"
            if p.role_label and p.role_label not in lbl_name:
                lbl_name = f"{lbl_name} · {p.role_label}"
            boxes_norm.append(
                [
                    round(float(x1) / fw, 4),
                    round(float(y1) / fh, 4),
                    round(float(x2) / fw, 4),
                    round(float(y2) / fh, 4),
                    "H" if p.team == "HOME" else "A",
                    lbl_name,
                ]
            )
        if wf.ball is not None and wf.ball.px is not None:
            bx, by = wf.ball.px
            boxes_norm.append(
                [
                    round(max(0.0, (float(bx) - 8.0) / fw), 4),
                    round(max(0.0, (float(by) - 8.0) / fh), 4),
                    round(min(1.0, (float(bx) + 8.0) / fw), 4),
                    round(min(1.0, (float(by) + 8.0) / fh), 4),
                    "B",
                    "BALL",
                ]
            )
        vod_overlay_rows.append(
            {
                "t": round(wf.timestamp_s, 3),
                "f": fname,
                "ln": last_hud[0],
                "rn": last_hud[1],
                "b": boxes_norm,
            }
        )

    # Serialize 100% Siege Studio compatible match_analysis.json + v2 tactical extensions!
    frames_json = []
    candidate_names={(i,tid):actor['name']+' ?' for tid,actor in reconstruction.identities.items()
                     for i in actor['samples']} if radar else {}
    def display_name(p):
        return candidate_names.get((wf.frame_idx,p.track_id),p.username)
    for wf in world_frames:
        out_h = [p for p in wf.home_players if not p.is_gk]
        bx = wf.ball.x_m if wf.ball is not None else 52.5
        rest = sum(1 for p in out_h if (p.x_m < bx - 3.0 if home_attacks_right else p.x_m > bx + 3.0))
        if len(out_h) >= 3:
            b3 = sorted(out_h, key=lambda p: p.x_m, reverse=not home_attacks_right)[:3]
            stag = round(float(max(p.x_m for p in b3) - min(p.x_m for p in b3)), 2)
        else:
            stag = 0.0
        frames_json.append(
            {
                "t": round(wf.timestamp_s, 3),
                "vis": wf.is_live,
                "cut": wf.frame_idx in cut_set,
                "c": round(wf.radar_opacity, 2),
                "m": wf.calibration_method,
                "rest": None if anonymous_pitch else rest,
                "stag": None if anonymous_pitch else stag,
                "h": [[p.track_id, p.x_m, p.y_m, 1 if p.is_gk else 0, display_name(p), p.role_label] for p in wf.home_players],
                "a": [[p.track_id, p.x_m, p.y_m, 1 if p.is_gk else 0, display_name(p), p.role_label] for p in wf.away_players],
                "b": [wf.ball.x_m, wf.ball.y_m, wf.ball.z_m] if wf.ball is not None else None,
            }
        )

    ball_obs_rate = coverage['observed_ball_pct'] if radar or anonymous_pitch else round(
        100.0 * sum(1 for b in all_ball3d if b.detected) / max(n_samp, 1),1)
    fits = [] if radar else [c.reproj_err_m for c in all_calibs if c.method == "cross_ransac"]
    med_calib_err = round(float(np.median(fits)),3) if fits else None
    gk_lock_pct = round(
        100.0 * sum(1 for wf in world_frames if any(p.is_gk for p in wf.home_players)) / max(n_samp, 1),
        1,
    )
    avg_home_cnt = round(float(np.mean([len(wf.home_players) for wf in world_frames])), 2)
    avg_away_cnt = round(float(np.mean([len(wf.away_players) for wf in world_frames])), 2)
    elapsed_s = round(time.time() - t_start, 2)

    _emit_progress("EXPORT",97,"Writing review and coverage")
    match_payload = {
        "engine_version": "siege_ai_v2.2",
        "scope": "private" if private else "fixture" if match_id else "unbound",
        "coverage": coverage,
        "source": {"url": vod_url, "offset_s":seek_offset_s, "match_id":match_id},
        "run_id": run_id,
        "title": f"{home_team} vs {away_team} ({run_id})",
        "home_team": home_team,
        "away_team": away_team,
        "duration_s": round(world_frames[-1].timestamp_s, 2),
        "fps": round(eff_fps, 2),
        "gk_lock_pct": gk_lock_pct,
        "avg_rest_floor": tactical_kpis.get("avg_rest_floor"),
        "avg_back3_stagger_m": tactical_kpis.get("avg_back3_stagger_m"),
        "v2_benchmarks": {
            "stage_seconds_before_export":dict(profile),
            "elapsed_s": elapsed_s,
            "processing_fps": round(n_samp / max(elapsed_s, 0.1), 1),
            "median_calibration_err_m": med_calib_err,
            "cross_calibrated_frames": len(fits),
            "ball_detection_rate_pct": ball_obs_rate,
            "avg_home_tracked": avg_home_cnt,
            "avg_away_tracked": avg_away_cnt,
            **fusion_counts,
            "camera_detections":camera_detections,
            "detector_batch_limit":detector_limit,
            "detector_oom_retries":oom_retries,
            "identified_tracks": len(id_map),
            "live_segments": sum(1 for s in ingest.segments if s.kind == "LIVE_PLAY"),
            "replays_filtered": sum(1 for s in ingest.segments if s.kind == "REPLAY"),
            "goal_anchors": len(coverage["score_changes"]),
            "events_total": len(event_rows),
            "offball_runs_total": len(offball_runs),
            "motifs_discovered": len(motifs),
            "device": get_device(),
        },
        "tactical_kpis": tactical_kpis,
        "tactical_brief": brief_text,
        "motifs": motifs,
        "offball_runs": [r.to_dict() for r in offball_runs],
        "player_telemetry": player_telemetry,
        "possession": review,
        "events": event_rows,
        "frames": frames_json,
    }


    if radar:
        from .match_evidence import build as match_evidence
        from .lineup_report import save_evidence
        log=match_evidence(reconstruction,ledger,participants,player_telemetry,event_rows)
        from .review_index import attach
        from .lineup_report import write_view
        from .position_review import build as add_positions
        from .runner_review import build as runner_review
        from .exchange_review import attach_pressure
        attach_pressure(replay_data['exchange_review'],reconstruction,ledger,replay_data['players'],detail=replay_detail)
        log['exchange_review']=replay_data['exchange_review']
        if symbols.get('paired'):
            from .desktop_motion import paired_playback
            try:
                paired_playback(replay_data,ingest.live_frame_mask,symbols['paired'],replay_detail,symbols.get('witness'),symbols.get('interleaved'),symbols.get('colour_peaks'))
            except (ValueError,KeyError,IndexError,TypeError) as error:
                print('Extra radar playback unavailable:',type(error).__name__,flush=True)
        # Resolve camera continuation conflicts against the final playback layer.
        log['runner_review']=runner_review(reconstruction,ledger,log,replay_data)
        add_positions(replay_data,reconstruction,log)
        attach(replay_data,log)
        from .hud_context import annotate as annotate_hud
        annotate_hud(replay_data,coverage)
        write_view(replay_data,out_dir/'lineup.html')
        save_evidence(out_dir/'match-evidence.json',log)
        match_payload['evidence_file']='match-evidence.json'
        match_payload['tactical_kpis']['observed_control_shape']=log['shape']
        match_payload['offball_runs']=[e for e in event_rows if e['category']=='RUN']
        match_payload['candidate_tracks']=reconstruction.identities
        match_payload['rotated_frames']=[i for i,v in enumerate(reconstruction.orientation) if v]
        for wf,row in zip(world_frames,frames_json,strict=True):
            row['ball_source']=wf.ball.source if wf.ball else None
            row['camera_tracks']=[p.track_id for p in wf.home_players+wf.away_players if p.source=='camera_foot']

    (out_dir / "vod_overlay.json").write_text(json.dumps(vod_overlay_rows, default=_json_default), encoding="utf-8")
    (out_dir / "pitch_control.json").write_text(json.dumps(pitch_control, default=_json_default), encoding="utf-8")
    (out_dir / "tactical_motifs.json").write_text(json.dumps({"motifs": motifs, "brief": brief_text, "kpis": tactical_kpis}, indent=2, default=_json_default), encoding="utf-8")

    # Readers must never see a partially serialized run.
    output = out_dir / "match_analysis.json"
    pending = output.with_suffix(".json.tmp")
    pending.write_text(json.dumps(match_payload, default=_json_default,allow_nan=False,separators=(",",":")),encoding="utf-8")
    pending.replace(output)
    if radar and replay_detail.get('feet'):
        pitch_inputs=(replay_data,replay_detail,None)
    if pitch_inputs and queue_job is not None:
        # A separate, non-publishable replay. Never mutate the evidence ledger.
        try:
            from .pitch_package import stage
            stage(output,*pitch_inputs,store=native_store if native_store is not None else sampled_frames,
                  dense=pre_streamed is not None and eff_fps==6,
                  secondary=((pre_streamed or {}).get('symbols') or {}).get('second_camera'),
                  progress=lambda:_emit_progress("EXPORT",98,"Reconstructing native camera and radar tracks"))
        except InterruptedError:
            raise
        except (ValueError,TypeError,KeyError,IndexError,OSError,ArithmeticError,RuntimeError,cv2.error) as error:
            print('Pitch-first replay unavailable:',type(error).__name__,str(error)[:160],flush=True)
    if native_store is not None and pre_streamed is None:
        native_store.close()
    if anonymous_view and queue_job is not None:
        from .anonymous_preview import stage as stage_anonymous
        try:
            stage_anonymous(output,anonymous_view)
        except (ValueError,KeyError,IndexError,TypeError,OSError) as error:
            print('Anonymous preview unavailable:',type(error).__name__)
    if radar and queue_job is not None:
        from .desktop_motion import stage_preview
        try:
            stage_preview(output,replay_data)
        except (ValueError,KeyError,IndexError,TypeError,OSError) as error:
            print('Desktop preview unavailable:',type(error).__name__,flush=True)

    _persist_vod_player_stats_sqlite(
        db_path=db_path,
        run_id=run_id,
        player_telemetry={k:v for k,v in player_telemetry.items()
                          if v["identity_supported"] and v["vpg_user_id"] and coverage["verified"]},
        tactical_kpis=dict(tactical_kpis,verified=coverage["verified"],coverage={k:v for k,v in coverage.items() if k!="clock_timeline"}),
        motifs=motifs,
        home_team=home_team,
        away_team=away_team,
        match_id=match_id,
        league_slug=league_slug,
        score_str=score_str,
        kickoff_utc=kickoff_utc,
        twitch_channel=twitch_channel,
        vod_url=vod_url,
        brief_text=brief_text,
        has_frames=keep_frames,
        queue_job=queue_job,
        benchmarks=match_payload['v2_benchmarks'],
    )
    if queue_job is None:
        _emit_progress("DONE", 100, f"Completed {run_id} in {elapsed_s:.1f}s ({len(event_rows)} events, {len(motifs)} motifs)")
    if isinstance(sampled_frames,FrameStore):
        sampled_frames.close()
    return match_payload


def main() -> None:
    ap = argparse.ArgumentParser(description="Siege AI Engine v2 — Local SOTA VPG Tracking & Tactical Suite")
    ap.add_argument("--video", required=True, help="Local MP4 path or Twitch VOD URL")
    ap.add_argument("--run-id", required=True, help="Output run folder name under runs/")
    ap.add_argument("--home", default="Siege", help="Home club name (for VPG roster prior)")
    ap.add_argument("--away", default="Opponent", help="Away club name (for VPG roster prior)")
    ap.add_argument("--fps", type=float, default=10.0, help="Sampling FPS (default 10.0)")
    ap.add_argument("--max-seconds", type=float, default=None, help="Optional cap in seconds")
    ap.add_argument("--runs-dir", type=str, default=str(DEFAULT_RUNS_DIR))
    ap.add_argument("--db-path", type=str, default=str(DEFAULT_DB_PATH))
    ap.add_argument("--attacks-left", action="store_true", help="Set if Home team attacks left")
    ap.add_argument("--match-id", type=int, default=None, help="Optional VPG match_id for exact 22-player lineup prior")
    ap.add_argument("--no-frames", action="store_true", help="Skip saving 640x360 Match Room JPEGs (Radar + Telemetry Only)")
    ap.add_argument("--throttle", choices=["full", "balanced", "eco"], default="full")
    args = ap.parse_args()

    res = run_v2_pipeline(
        video_source=args.video,
        run_id=args.run_id,
        home_team=args.home,
        away_team=args.away,
        target_fps=args.fps,
        max_seconds=args.max_seconds,
        runs_dir=Path(args.runs_dir),
        db_path=Path(args.db_path),
        home_attacks_right=not args.attacks_left,
        match_id=args.match_id,
        keep_frames=not args.no_frames,
        throttle=args.throttle,
    )
    print(json.dumps(res["v2_benchmarks"], indent=2))
    print("\n" + res["tactical_brief"])


if __name__ == "__main__":
    main()
