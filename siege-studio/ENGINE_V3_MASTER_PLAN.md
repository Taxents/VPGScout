Ran verify RTX 4070 Ti PCIe link width under load

# Siege Studio: Deep Architecture Audit & Master Implementation Plan

**Audit Baseline:** 14 December 2026 (`c:/Users/taxen/Documents/FC 27 RESEARCH`, read-only — zero workspace files modified).
**Target Hardware (Verified Live):** Windows 11, 8c/16t AMD CPU, 31.2 GiB RAM, NVIDIA GeForce RTX 4070 Ti (12 GiB VRAM, Compute Capability 8.9, Ada Lovelace), Python 3.14.2, PyTorch 2.11.0+cu128, OpenCV 5.1.0, bundled FFmpeg 9.0.2 (`cuda`/`cuvid`/`nvdec`/`nvenc` compiled in).

> **IMMEDIATE HARDWARE ALERT (VERIFIED UNDER FULL P0/P2 GPU LOAD):**
> `nvidia-smi --query-gpu=pcie.link.gen.current,pcie.link.width.current,pcie.link.width.max` reports **PCIe 4.0 x1 (max x16)** under full CUDA load (`2685 MHz core / 10251 MHz mem`), capping host-to-device bandwidth at **~1.54 GB/s** instead of ~24–28 GB/s. Reseat the GPU / check motherboard PCIe slot or riser immediately. **Regardless**, the target architecture below moves decoded frames strictly inside VRAM via NVDEC (`~0.22 GB` H.264 bitstream vs `168 GB` raw pixels — a **760× PCIe reduction**), making the pipeline immune to PCIe bandwidth even at x1.

---

# Phase 1: Deep Audit & Requirement Reconciliation

## 1.1 Canonical Latest Vision (Strict Recency Bias)
Reconciled from the latest user directive, [ENGINEERING_REVIEW_HANDOFF.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/ENGINEERING_REVIEW_HANDOFF.md), [AUTOMATED_SCOUTING_PLAN.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/AUTOMATED_SCOUTING_PLAN.md), and [PLAYER_SCOUTING_RESULTS.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/PLAYER_SCOUTING_RESULTS.md):

1. **Product Center of Gravity:** A **fully offline-capable, local-PC FC 27 Clubs 11v11 scouting database** that automates VOD processing into per-player intelligence (role-specific 1–20 attributes, playstyle profiles, recurring tactical patterns, strengths/weaknesses, xG/xA/Net-xT, and traceable evidence). Replay is an audit tool, not the core product.
2. **Search & Role Contract:** Primary-only and any-position search (secondary CDM evaluated strictly on CDM sample), per-league and all-leagues filtering, multi-threshold all/any conditions, saved searches, comparisons, strong current-season weight (≥75% via $0.5^{\text{age}}$ decay), Clubs-specific subroles (`WCB`/`CCB`/`CB4`, single/double pivot, lane screening), and **strict blanking of unsupported fields** (never conflating unreported API zeroes with measured zeroes).
3. **Epistemic Integrity:** Enforce the strict ladder: `tracked location -> inferred possession -> named actor -> tactical interpretation -> grade`. Missing video must never degrade VPG data. Automatic video grades stay **excluded from `vpg_index`** until blind human-adjudicated benchmarks pass precision/recall and baseline-lift gates.
4. **Media & Storage Restraint:** Compact native dark UI (Model Lab removed), persistent user squad plans, **no routine video library on player cards**, and **at most 3 exceptional clips per player across all roles/leagues** with low local storage.
5. **Local-First Operations:** Runs locally with zero cloud budget, zero data upload, automatic background processing that pauses cleanly when FC 27 is running, safe crash/restart resumption, and full preservation of user-owned records.

## 1.2 Explicit Contradiction Matrix & Resolutions

| # | Contradiction (Older Docs / Codebase vs. Latest Intent) | Exact Evidence | Architectural Resolution (Zero Hedging) |
|---|---|---|---|
| **C1** | **"Offline, local-PC application" vs. mandatory live Twitch HLS & VPG APIs** | [scouting_intake.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege_ai_v2/scouting_intake.py#L19-L20) rejects non-numeric VOD IDs (`not vod.isdigit()`); [scouting_highlight.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege_ai_v2/scouting_highlight.py#L101-L135) enforces `https://` live Twitch HLS; local file import ([private_import.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege_ai_v2/private_import.py#L31-L62)) runs legacy `pipeline.py` into an isolated DB with zero scouting linkage. | **Make local video files (`.mp4`/`.mkv`/`.ts`/`.webm`) first-class inputs** to the primary `siege_engine` pipeline. Decouple online VPG/Twitch sync as an optional ingestion adapter that prefetches compressed segments once. Transcode qualifying highlights (max 3/player) locally via NVENC (~400 KB `.mp4`) so playback works 100% offline forever. |
| **C2** | **Single native UI vs. Browser HTML split-brain & legacy Match Room** | [app.slint](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/ui/app.slint#L1199-L1206) has 8 tabs (`Match Room` wired to dead `runs.rs`/`playback.rs`/`process-next`); [scouting_videos.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/scouting_videos.rs#L527-L579) shells out to Chrome for divergent `scouting-dossiers/index.html` and `scouting-evidence/<mid>/index.html`; native reads bespoke 64-byte SHA-prefixed `observations.json` ([scouting_observations.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/scouting_observations.rs#L67-L72), 64 MiB cap) using a `json_extract` SQL hack ([scouting_search.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/scouting_search.rs#L148-L152)). | **SQLite + Native Slint is the sole source of truth.** Delete Match Room (`runs.rs`, `playback.rs`), `review.rs`, `observations.json`, and automatic HTML generation. Store all video observations, events, and clips in normalized SQLite tables. Replace Match Room with a lightweight native 2D audit canvas reading the 0.8 MiB binary `.npz` timeline with on-the-fly 60fps Hermite interpolation in Rust. Keep HTML export strictly opt-in. |
| **C3** | **100× throughput goal vs. per-match subprocess spawning, 7 SQLite DBs & 8s write locks** | [main.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/main.rs#L3245) spawns a fresh Python process per match (`.stderr(Stdio::null())`), ignores `scouting_matchday.py:106` `more=True` ([main.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/main.rs#L3168-L3195)); [db.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/db.rs#L153-L157) sets **0 ms `busy_timeout`**; [rating.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/rating.rs#L72-L606) holds `BEGIN IMMEDIATE` for ~8.2s per refresh (5× = 41.1s); [vpg_api.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/vpg_api.rs#L745-L763) runs up to 22 consecutive forced 8s rebuilds. | Consolidate 7 SQLite DBs into **one WAL-mode SQLite DB** (`busy_timeout=10000`), replace per-match Python spawns with a **persistent local worker daemon**, move all reads/model fits **outside** `rating.rs`'s write lock + make refreshes incremental (<0.8s), and drain `more=True` batches before one single refresh. |
| **C4** | **5 drifting VPG API clients & mismatched position/tier taxonomies** | Rust [vpg_api.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/vpg_api.rs), Python `scouting_feed.py`, legacy `fc27_cv_analytics/vpg_sync.py`, `backfill.py`, `tools/vpg_fetch.py` all hit VPG independently (only `scouting_feed.py` honors `vpg_cooldown`). [lineups.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege_ai_v2/lineups.py#L7) imports `norm_pos_group` from legacy [warehouse.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/fc27_cv_analytics/warehouse.py#L40-L43) (`LB/RB/LM/RM -> WB`, `LW/RW -> ST`), contradicting [db.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/db.rs#L65-L75) and diverging on `tier_weight`. | **One canonical VPG ingestion service** (`siege_engine/vpg/` based on `scouting_feed.py` + `fixtures.py` + `lineups.py`). Rip out `vpg_api.rs` VPG mutations (keep pure CDN avatar/flag fetching only), retire `fc27_cv_analytics/*` and `tools/vpg_fetch.py`. Unify `norm_pos_group` and `tier_weight` in a single `config/taxonomy.json` loaded by both Rust and Python. |
| **C5** | **Released binary drift & stuck live queue** | Active [dist/siege-studio-history.exe](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/dist/siege-studio-history.exe) (11:29 UTC) still invokes legacy `--action process-next` against live mutated working-tree Python scripts ([main.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/main.rs#L64-L73)), creating expired stuck lease `1664584` (`stream_mode=''`), while `target/release/siege-studio.exe` (16:20 UTC) was never promoted. | Delete legacy `dist/siege-studio*.exe` and `dist/onnxruntime.dll`. Ship **one version-stamped binary** coupled to a pinned Python venv + schema/engine version hash check; auto-recover expired leases (`expires_utc < now`) on startup regardless of `stream_mode`. |
| **C6** | **Advertised tactical metrics & ratings vs. zero/null/biased reality** | [rating.rs](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege-studio/src/rating.rs#L524) hardcodes `vod_tactical: Null`; VPG `interceptions`/`possession_won` are 100% zero across all 81,136 rows; `xG`/`xA` are `available: False` (25 shots / 17 games); `duels=0`, GK focus = `2/34`, unclear controls = `65.5%`, pass completion = `95.9%` (biased), runner tracking = `100%` (biased); `app.slint:764-767` still shows legacy heuristic `VAEP`/`PPDA`/`packing`. | Remove legacy heuristic VAEP/PPDA/packing UI fields; permanently mark VPG `interceptions`/`possession_won` as provider-absent; fix the 5 attribution/event defects directly (Section 2.3 & 3.4) to unblock GK, 1v1s, unbiased pass/runner rates, and real xG/xA/Net-xT; keep `vod_tactical` separated from `vpg_index` until adjudicated validation passes. |
| **C7** | **Multi-stream / dual-POV theory vs. single-stream reality** | Older docs (`TWO_VIEW_TRACKING.md`, `PRODUCT_PLAN.md`) rely on opposing-POV fusion; in reality **17 of 18** processed fixtures have `0` peer frames and `scouting_dispatch.py` stops at the first accepted stream. | Optimize for **single-view mastery first**. Strip all multi-view solver baggage from the hot path (`state_view_bridge`, `state_dual`, `recovery_pair`). Treat optional second-POV calibration strictly as an offline research plug-in, never a runtime dependency. |
| **C8** | **App-open + FC 27 game guard vs. evening matchday bursts** | Heavy work stops when FC 27 runs (exact evening matchday peak) and halts completely if the user closes the Slint window. | Keep strict FC 27 GPU pause (checked on a 2s watchdog thread, zero hot-loop polling), remove the artificial 5% `time.sleep` in `Progress(balanced)`, and add **Windows system-tray background mode** so the daemon automatically clears matchday bursts once FC 27 closes without keeping the UI open. |
| **C9** | **724 Python files / 175 MiB/match storage bloat vs. 179 GiB free disk** | 391/724 `.py` files are 100% unreachable; 333 reachable files import `check_*`, `gpu_bench`, `train_radar`, 50 `state_*.py`, 38 `recovery_*.py`. Six uncompressed JSON/HTML timeline copies + `*_prior`/`*_proof` + `motion30` consume **76.8 MiB fresh / 175 MiB live per match** (244+ GiB/season vs 179 GiB free). | Quarantine all legacy/research scripts into `archive/legacy_v1/`; build a lean **~28-module `siege_engine/`**; store compressed binary `.npz` timelines (~0.8 MiB) + SQLite rows + 3 NVENC clips/player -> **~2.5–3.5 MiB/match** (**~9–12 GiB for an entire 3,575-match season**). |

---

# Phase 2: Ruthless Bottleneck & Signal-to-Noise Audit

## 2.1 End-to-End Pipeline Trace & Exact Measured Cost (581.2s Experimental / 1,024.2s Baseline)

| Stage | Current Mechanism | Measured Wall Time (`1664573` / `1664610` shared) | Exact Root Cause of Waste |
|---|---|---:|---|
| **0. Startup & Discovery** | Cold Python spawn per fixture + 8–30 cold FFmpeg spawns (`scouting_sources.py:302-321`) with 6s preroll (`source_alignment.py:10`) + lobby probe (`lobby_scroll.py:53`) | **27.7s – 38.5s** | Spawns Python + initializes CUDA/PyTorch from scratch every match; decodes 6s × 15–30 probes = 90–180s of video just to grab 15 scoreboard frames. |
| **1. Whole-Match 6 Hz Preview** | `scouting_preview.py:109` software-decodes entire 1,026s VOD -> **16.92 GB** raw BGR24 pipe -> **fake JPEG-93 `imencode`+`imdecode` roundtrip on all 6,120 frames** (16.6 CPU-s) -> runs FP32 `TemporalRadar` + `SevenRadar` + `white_discs` | **73.3s – 78.7s** (33.1–75.3s isolated) | Full 17-minute redundant decode + artificial JPEG corruption to mimic a deleted JPEG cache + 881 MB `RadarFrame` RAM retention + FP32 radar. |
| **2. Dense 30 Hz Capture + Overlapped CPU Recognition** | `scouting_capture.py:116` re-downloads & CPU-decodes the **entire 1,026s VOD AGAIN** -> **84.60 GB** BGR24 over 8 KiB Windows `subprocess.PIPE` -> 15–17 threads contending on 8 cores + GIL -> `BallNet` (30 Hz, 5ch) + `PlayerNet` (15 Hz) + `TemporalRadar` (30 Hz FP32) + 1-thread `scout` (`scouting_block_reader.py`) running **6,625-class Chinese CPU RapidOCR × 3 horizontal stretches** + `plates()` 720p `connectedComponents` + `pitch_cues` + `turf_motion` (all 6,120 fr) | **321.1s – 337.5s** | **Dual pacemaker deadlock:** (1) 1-thread CPU `scout` takes **54.5 ms/6Hz-frame = 19.6 s/min × 17 = 333s**, stalling GPU via 2-block backpressure (`scouting_overlap.py:175`). (2) Even without `scout`, dense GPU loop takes **~262s**: **112s** pure PCIe 4.0 x1 H2D (`168 GB` raw bytes), **57s** `BallNet` (only **0.73 ms/fr** is Conv2d; 19% is unfused BN+SiLU GDDR6X traffic; 51% is PCIe x1 H2D!), **43s** FP32 `TemporalRadar` @ 30 Hz, **16s** artificial `Progress(balanced)` `time.sleep(0.05*dt)`, **6.7s** `psutil` `guard()` every 12 fr, **5.2s** hidden `source_alignment.head()` re-decode + 3-model reload (`full-fast-1.log:23-24`). **Zero `live`-mask gating** (~20.5% non-live frames processed!). |
| **3. Primary Reconstruction** | `scouting_intake.py:324` runs `solo_radar` -> useless `compile_scene #1` (radar-only) -> `fixture_camera` -> `compile_scene #2` -> `game_state.solve` (40+ passes, 120+120 Ridge fits, 260 CV smoothers, 240k `cdist` + 5-fold L-BFGS-B, 30 Hz `state_motion.refine`) -> writes 18.5 MiB JSON+HTML | **41.3s – 59.5s** | Entire primary trajectory is **thrown away** by `recovery_solver.py:54-55`! `compile_scene #1` runs full tracking + 120 Ridge fits solely to extract raw `scene.radar` dots! |
| **4. Field Geometry Tail** | `scouting_overlap.py:75-101` runs `fit_mask` (`HoughLinesP` a **3rd time** + 13×59 grid search) on 2,251–2,697 frames | **24.3s – 28.1s** | Same 6 Hz frame underwent **5–6 `960×540` resizes**, **2× `markings()`**, **3× `HoughLinesP`**, and **131 CPU-s** of eager `turf_motion` on all 6,120 frames. |
| **5. Joint Reconstruction** | `recovery_solver.py:12` discards primary trajectories and **re-runs the ENTIRE solver from scratch** + 11 `recovery_*.py` passes (`recovery_team` = 3.15s) + 2× `json.loads(encode(d))` + writes 22.85 MiB JSON+HTML | **46.4s – 57.2s** | 86% duplicate redo of Primary; `recovery_team` + 10 patch modules produce <1% `status=6` ticks that scouting ignores while adding 3.45 MiB proof bloat and causing the `1664573` slot-permutation butterfly effect. |
| **6. Evidence, Dossiers & Native Index** | `scouting_pipeline.py` builds `insights.json`, embeds 7.6 MiB inline `__DATA__` HTML × 2 (`history/`), rebuilds monolithic `scouting-dossiers/index.html` + `observations.json` + blind/control review packages; Rust runs 8.2s `IMMEDIATE` full DB rebuild | **9.9s – 13.9s** (+ **8.2s** Rust index per batch) | Writes **6 uncompressed copies** of the timeline per match (56.8 MiB); re-reads/parses `measurements/*.json.gz` 5–6×; full-table Rust rebuild instead of incremental upsert. |
| **TOTAL (Shared / Prior)** | | **548.2s – 614.2s** *(prior: 943.8–1,139.8s)* | **~95%+ of compute, memory traffic, and disk I/O produces ZERO incremental scouting signal.** |

### Empirical Microbenchmark Proofs (Measured Directly on This Machine)
- **GPU `BallNet` 720p (`B=12`):** `5.58 ms/fr` = `3.05 ms` PCIe x1 H2D (5ch) + `0.63 ms` CPU `np.stack` + `0.73 ms` actual `Conv2d` + `1.13 ms` unfused BN+SiLU + `0.06 ms` sync. **At `160×160` ROI fused NHWC:** **`0.0383 ms/fr`** (**145× faster!**).
- **GPU `TemporalRadar` (`128×224`):** FP32 unfused = `1.09–1.27 ms/fr` -> FP16 ConvBN-fused = **`0.425 ms/fr`** (**3.0× faster**; TensorRT FP16 = `~0.12 ms/fr`).
- **FFmpeg Decode Trap (`twitch_2952248929_1800_90s.mp4`, 720p30, extrap to 1,020s):**
  - Pure in-VRAM NVDEC (`h264_cuvid -> null`, zero `hwdownload`): **`18.0 s`** (~1,700 FPS).
  - `CPU 8-thread -> 6 Hz NV12 pipe`: **`12.0 s`** (`672 MiB/s`).
  - `NVDEC h264_cuvid -> 6 Hz NV12 pipe` (**TRAP!**): **`52.4 s`** (4.4× SLOWER than CPU pipe because FFmpeg `hwdownload` pulls all 30fps over PCIe x1 before `fps=6` drops 4/5 frames!).
  - `CPU 3-thread -> 30 Hz BGR24 pipe` (current): **`56.2 s`** (80.7 GiB pipe traffic).
  - **Architectural Mandate:** **NEVER pipe `ffmpeg -hwaccel cuda` through `stdout`.** Use **in-process NVDEC (`PyNvVideoCodec` -> DLPack CUDA tensor directly in VRAM)** for 0-copy GPU streams, and `CPU 8t -> 6 Hz NV12` ONLY as the secondary feeder or fallback.

## 2.2 Ruthless Signal-vs-Cost Cut List

| Cut Target | Current Cost | Actual Scouting Signal | Disposition |
|---|---|---|---|
| **Separate 6 Hz Preview decode + JPEG-93 roundtrip** | 33–75s wall, 16.9 GB pipe, 16.6 CPU-s | Zero incremental signal over inline live-gating in single pass | **CUT 100%** |
| **30 Hz Full-Frame `BallNet` (all 30,600 frames)** | ~171s GPU+H2D (5.58 ms/fr) | 20% non-live; remaining 24,000 subframes only need ball around predicted/radar/motion ROI | **CUT TO 6 Hz full + 30 Hz 160×160 ROI (~2.5s total)** |
| **30 Hz `TemporalRadar` FP32 + duplicate 5-fr `RecoveryRadar` FP32** | ~43s GPU + ~12s `scout` GPU | Radar is HUD-smoothed; 30 Hz adds zero new dots over 6 Hz; running 2 radar CNNs is redundant | **CUT TO 1× 6 Hz 5-frame FP16 TensorRT Radar (~0.6s)** |
| **15 Hz Full-Frame `PlayerNet` (15,300 frames)** | ~16s GPU + 61 CPU-s `INTER_AREA` resize | Tracking & tactics operate at 6 Hz; 15 Hz only used in `scouting_contacts` when ball is within 3.5m | **CUT TO 6 Hz live (~1.4s) + conditional 15 Hz 384×384 ball-ROI** |
| **6,625-class Chinese CPU RapidOCR × 3 stretches + 720p `plates()` scan** | **~170 CPU-s** (`text`+`extra`+`panelOCR`, single-thread pipeline pacemaker!) | Discards 99.4% of classes (`6625 -> 37` ASCII); nameplates persist ≥0.5s and sit directly above detected heads | **RIP & REPLACE with 3 Hz head-ROI GPU ASCII-37 CRNN (~0.6s)** |
| **Eager `turf_motion` + 2× `markings()` + 3× `HoughLinesP` on all 6,120 fr** | **~230 CPU-s** + 130 MiB RAM | Only needed on ~15–25% of live frames where radar players < 8 or pose residual > 1.5m | **CUT TO sparse GPU markings + conditional Hough (~1.5s)** |
| **Primary-then-Joint Double-Solve + useless `compile_scene #1`** | **~60s CPU** | Primary trajectories literally discarded at `recovery_solver.py:54-55`; `compile_scene #1` only reads `scene.radar` | **CUT TO single-pass unified solve (~8s)** |
| **Global stride-subsampled Ridge/CV (`trajectory_learning` 480 fits, `state_graph` 240 fits, `state_smoother` 260 fits, `state_ball` 480k `cdist` + L-BFGS-B)** | **~22s CPU** + causes `1664573` non-local backward perturbation to `t=114`! | Overfits local match noise; breaks determinism across edits | **RIP & REPLACE with local constant-accel RTS Kalman + sparse LSQR + calibrated linear ball scorer (~1.5s)** |
| **30 Hz `state_motion.refine` + `motion30` storage** | **6.61s CPU** + 2.50 MiB/match JSON | **ZERO** — no scouting module reads `motion30`! | **CUT 100%** (interpolate 60fps on-the-fly in Rust viewer) |
| **17 `recovery_*.py` patch modules (`recovery_team`, `estimate`, `clearance`, `rebound`, `air`, `restart`..`penalty`, `routes`) + 25 tail `state_*.py` patches** | **~8s CPU**, ~4,000+ LOC, **3.45 MiB** proof bloat, shatters identity via `track_dispute` | **0.003%–2.3% `status=6` ticks**, 100% ignored by `scouting_actions.boundary(f)` (`DIRECT` only) | **CUT 100%** (keep only `recovery_radar`/`screen`/`gameplay`/`phases`/`finishes`) |
| **6× Uncompressed JSON/HTML Timeline Copies + `observations.json`** | **56.8–175 MiB/match**, 64 MiB hard cap | Pure storage & serialization waste | **CUT TO 1× 0.8 MiB `.npz` + SQLite (~3 MiB/match)** |

## 2.3 Minimum Viable Telemetry (MVT) Required for Maximum Scouting Accuracy
To **increase** scouting accuracy while cutting compute by >40–80×, every processed match MUST produce ONLY this exact telemetry set:

1. **Match Timebase & Live State (2 Hz -> interpolated to 6 Hz):** Exact container PTS, `live_mask` (bool `(N,)`), `cut_indices`, `phase_code` (`open`, `post_goal`, `set_piece`, `halftime`, `dead`), verified scoreboard `(home_tag, away_tag, score_h, score_a, match_clock_s)`.
2. **All-22 Player Pitch Coordinates (6 Hz live ticks, `~5,000` frames):** `(N, 22, 2)` `float16` metres + `(N, 22)` `uint8` `source_code` (`1=radar, 2=rts_interp, 4=camera_fused, 7=unobserved`) + `(N, 22)` `int16` `tracklet_id` + 3-class appearance assignment (`home`, `away`, `gk_home`/`gk_away`).
3. **Ball Pitch + High-Rate Contact Trajectory:**
   - **6 Hz continuous** `(N, 3)` `float16` (`x, y, z_est`) + `source_code` + `height_state` (`ground`, `air_inferred`, `unknown`).
   - **30 Hz sparse contact windows** (only ticks within `±6` ticks of any player `< 3.0m`, shot launch, or velocity kink — ~15% of ticks): `(M, 4)` `float16` (`subframe_idx, u, v, score`) from `160×160` ROI `BallNet` + ball-ROI foot positions for exact touch/deflection/shot release timing.
4. **Identity Evidence Graph (3 Hz live + event-triggered):**
   - Head-ROI GPU ASCII-37 CTC top-3 roster log-likelihoods per `(t, body_idx)` + screen bbox.
   - Controller marker color/star per `(t, body_idx)` (including streaming GK!).
   - Broadcast graphic panels (goal scorer, substitution, yellow/red card, corner/free-kick taker, pre-match lobby roster).
5. **Camera Pose (6 Hz live):** `(N, 6)` `float32` `(cx, cy, scale, lens, ratio, residual_m)` fused from radar-to-camera pairs + sparse pitch lines (only where radar < 8).
6. **Up to 3 Local Highlight Clips per Account (Post-Attribution):** 9-second NVENC-encoded `800×450 @ 24fps` H.264 `.mp4` (~400 KB each) transcoded directly during/after the match pass before discarding source cache.

---

# Phase 3: Optimal Offline Architecture (Single Unambiguous Design)

## 3.1 Core Architectural Thesis (No Hedging)
We build **Siege Engine v3**: a **persistent, dual-feeder, GPU-resident TensorRT inference + single-pass deterministic tracking/attribution daemon** paired with a **single WAL-mode SQLite database** and **native Slint UI**.

### Why Every Choice Is the Single Optimal Approach:
1. **In-Process NVDEC Zero-Copy (`PyNvVideoCodec` -> CUDA DLPack) + Secondary CPU-NV12 Feeder:**
   - *Why:* Empirical testing proved piping `ffmpeg -hwaccel cuda` over Windows `stdout` is 4.4× slower (`52.4s`) due to `hwdownload` stalls over PCIe x1, while pure in-VRAM NVDEC decodes a 1,020s 720p30 match in **18.0s** with **0 bytes PCIe H2D** and **~0% CPU**. Pairing 1 NVDEC stream (`18s`) with 1 CPU 8-thread 6 Hz NV12 stream (`12.0s` measured, feeding `320 MB` pinned NV12 -> `0.21s` on x16 or `~2s` on x1) saturates the idle 67% Tensor Core headroom on the RTX 4070 Ti (which needs only `5.9s` GPU compute/match), cutting amortized local-PC throughput to **~10–14 seconds/match**.
   - *How:* Use `PyNvVideoCodec` (`SimpleDecoder` / `ThreadedDecoder` outputting CUDA NV12 surfaces wrapped via `torch.from_dlpack` -> GPU NV12-to-RGB/Y-plane kernel in 0.03 ms). For Twitch HLS streams, download compressed `.ts` segments once to a bounded local ring cache on NVMe via async `httpx` (`8` concurrent connections, explicitly requesting `720p30` rendition when available, falling back to `720p60`/`1080p`) and feed the local demuxer directly — eliminating all 2–5× re-downloads and FFmpeg reconnect stalls.
2. **I-Frame-Only Coarse Source Discovery & Halftime Pruning (`AVDISCARD_NONKEY`):**
   - *Why:* Twitch VODs have 2-second GOPs (1 keyframe every 60 frames). Decoding ONLY keyframes skips 98.3% of H.264 decoding — scanning an entire 3-hour multi-match VOD to index **every** fixture kickoff, club tag, final score, and halftime boundary takes **~2–4 seconds total** instead of 30 cold FFmpeg spawns with 6s prerolls.
   - *How:* Index each VOD once into `vod_match_segments` in SQLite (reusing boundaries across all fixtures on that broadcast — resolves Issue **B3**), skip decoding the 60–120s halftime menu block completely, and run a 15-second early camera-geometry/HUD pre-screen at kickoff (`lens`/`ratio`/aspect check) to abort uncalibrated end-on keeper cameras in **<2 seconds** instead of 418–980 seconds (resolves Issue **B4**).
3. **TensorRT FP16 Fused Engines + CUDA Graphs (Replacing Eager PyTorch & CPU RapidOCR):**
   - *Why:* We proved `torch.compile` fails on Windows Python 3.14 (`TritonMissing`), and PyTorch eager `fuse_conv_bn_eval` still emits unfused bias+SiLU kernels (`1.13 ms/fr` GDDR6X traffic on `BallNet`). Exporting our 4 tiny CNNs (`BallNet`, `PlayerNet`, `RecoveryRadar`, `Ascii37CRNN` — total <300K params!) to **ONNX -> TensorRT 10 FP16 `.engine` plans** (compiled once on first launch for Ada SM 8.9 and cached in `dist/engines/sm89/`) fuses Conv+BN+SiLU into single Tensor Core kernels and eliminates Python dispatch overhead.
   - *How:* Install `tensorrt` + `pynvcodec` (or `PyNvVideoCodec`) in the pinned local venv. Run all 4 TensorRT engines on dedicated non-default CUDA streams (`stream_decode`, `stream_infer`, `stream_d2h`) with a **7-frame GPU YUV ring buffer** so temporal `absdiff(t-3, t)`, `960×540` bilinear downscale, `224×128` radar warp, `160×160` 30 Hz ball ROI crops, torso kit-color median gather, and head-ROI nameplate crops execute **100% in VRAM with zero CPU copies**, synchronizing D2H only once per 30-frame chunk (~50 KB of compact detection arrays!).
4. **Custom GPU 37-Class ASCII CRNN (Replacing 6,625-Class Chinese CPU RapidOCR × 3):**
   - *Why:* RapidOCR CPU (`170 CPU-s/match`) is the #1 wall-clock pacemaker in the entire codebase and throws away 99.4% of its outputs.
   - *How:* Distill/fine-tune a 6-layer ResNet-BiLSTM-CTC (or SVTR-Tiny) head directly on the 37 ASCII characters (`A-Z0-9_` + blank) using the existing corpus of 19,115 nameplate crops + synthetic horizontal stretch augmentation (`0.85×–1.65×`), so **1 single batched FP16 GPU pass (`B=64`) replaces 3 stretched CPU passes**. Score the `[B, T, 37]` log-probs against the 22-player match roster using a vectorized PyTorch/CUDA CTC prefix log-likelihood kernel (`<0.05 ms/batch`). Total OCR time drops from **170s -> 0.6s** (**280× faster**).
5. **Single-Pass Deterministic Local Solver (Replacing Double-Solve + 17 `recovery_*.py` + 25 `state_*.py`):**
   - *Why:* Eliminating primary-then-joint double-solving, radar-only `compile_scene #1`, 980 global Ridge/CV fits, 30 Hz `state_motion.refine`, and 42 dead patch modules cuts solver time from **106s -> ~7s** (and **~2.5s** with a small Rust/PyO3 extension for Hungarian + Viterbi + RTS Kalman), shrinks disk footprint by **20×**, and **mathematically eliminates the `1664573` non-local butterfly-effect regression** because every continuous shot is solved locally with canonical `(x, y)` slot seeding!
   - *How:* Fuse `RecoveryRadar` + `recovery_screen` banner masks + `recovery_gameplay` fade masks + sparse pitch homography + `PlayerNet` (with 3-class `home`/`away`/`gk` appearance!) **once** -> 2.1m pitch-first association -> fixed-physics constant-acceleration **Rauch-Tung-Striebel (RTS) Kalman smoother** + sparse LSQR occupancy refinement -> calibrated 1-pass linear ball tracker using 6 Hz full + 30 Hz `160×160` ROI peaks + simple kinematic parabolic arc check (`z_est`) -> single binary `.npz` write (`0.8 MiB`).
6. **3-Class GK-Aware Probabilistic Tracklet Attribution & Symmetric Pre-Outcome Event Engine:**
   - *Why:* Fixes the second independent bottleneck (232->107 player collapse, 2/34 GKs, 0 defensive 1v1s, 65.5% unclear controls, 95.9% biased passing, 100% biased runner tracking, dead xG/xA).
   - *How:*
     - **3-Class Kit + Box-Anchored GK:** Explicitly learn a 3rd appearance cluster (or dual GK clusters) anchored to each goal's deepest slot; remove the `kit != side` veto for GK slots across all identity channels.
     - **Tracklet Factor-Graph Attribution:** Break tracklets ONLY at cuts, >3.5m/tick jumps, or `<0.9m` velocity-crossing swaps (NOT on a single RTS tick or 1.8m proximity!). Accumulate log-likelihoods across the entire tracklet from GPU OCR, controller markers (`c != 1`), streaming-player star, and broadcast panels; solve per-shot global bipartite assignment (`scipy.optimize.linear_sum_assignment`) with explicit margin thresholding into 3 epistemic tiers:
       - `tier_1_direct` (verified OCR/panel/star cue within ±6 ticks on unbroken tracklet)
       - `tier_2_tracklet` (propagated cleanly across unbroken non-crossing tracklet with posterior margin $\ge 0.85$ — unlocks white-triangle opponents!)
       - `tier_3_anonymous` (team-level tactical signal only; NEVER credited to an individual player!)
     - **Symmetric Pre-Outcome Event Engine:** Define every opportunity trigger **strictly before inspecting its outcome** (removing asymmetric `not same` `direct.all()` / `through_lane` filters in `scouting_focus.py:208-210` and `False`-only filters in `scouting_matchups.py:146-155`). Emit full mutually exclusive outcomes (`completed_pass`, `intercepted_pass`, `inaccurate_pass_out`, `carry_retained`, `tackle_won`, `tackle_lost`, `clearance`, `shot`, `aerial_won`, `aerial_lost`, `unobserved_cut`). Trigger 1v1/wide-1v1 duels at `<= 4.5m` primary goal-side engagement (not impossible `5.5m` 2nd-defender isolation). Relax shot detection to use 30 Hz ROI ball vectors + GK dive + scoreboard score delta -> unlocks 250–350 shots/17 games -> activates calibrated **xG**, **xA**, and **Net xT** ($xT_{\text{net}} = V(\text{end}) - V(\text{start})$, reporting both `xT_created` and `xT_conceded`).
7. **Unified WAL SQLite + Incremental Indexing + Persistent Daemon:**
   - *Why:* Eliminates 7 fragmented DBs, 0 ms `busy_timeout` crashes, 8.2s `IMMEDIATE` write-lock stalls, 5 drifting VPG clients, and per-match Python cold starts.
   - *How:* Single `vpg_intelligence.sqlite` (`WAL`, `busy_timeout=10000`, `mmap_size=256MB`), single Rust writer actor + read-only connection pool, incremental dirty-player/dirty-league rating refresh (<0.8s, reads/fits outside transaction), persistent `siege_worker` JSON-RPC daemon over stdio/named-pipe with rolling stderr logs and optional Windows system-tray mode.

---

# Phase 4: Master Implementation Plan (For the Implementation Agent)

## 1. Executive Verdict

### What Is Fundamentally Broken Today
1. **Hardware/I/O Self-Sabotage:** The RTX 4070 Ti is running at **PCIe 4.0 x1 (1.54 GB/s)** while the pipeline shoves **168 GB of uncompressed raw frames** (including CPU-computed diffs) over synchronous pageable H2D and **101.5 GB** through 8 KiB Windows pipes across 2–5 separate CPU-decoded passes of the same VOD.
2. **CPU Pacemaker Deadlock:** A single Python thread running **6,625-class Chinese CPU RapidOCR × 3 stretches** (~170 CPU-s) plus **230 CPU-s** of duplicate `markings`/`Hough`/`turf_motion` pins the entire pipeline to ~333s/match, starving a 40 TFLOPS GPU.
3. **Architectural Double-Solve & Patch Sprawl:** 333 interconnected Python modules solve every match **twice** (throwing away the entire primary trajectory), run 980 global stride-subsampled Ridge/CV fits that cause non-local slot-permutation regressions (`1664573`), compute 30 Hz `motion30` that no scouting module reads, and write **6 uncompressed copies** of the timeline (77–175 MiB/match).
4. **Catastrophic Attribution & Bias Defects:** Outfield-only 2-class kit gating wipes out 32/34 goalkeepers; aggressive fragment shattering + `offset == 0` wipes out 54% of players; asymmetric failure-only gates bias passing to 95.9% and runner tracking to 100%; impossible isolation rules yield **0 defensive 1v1s**; over-strict shot rules yield 25 shots/17 games, killing xG/xA completely.
5. **Desktop/DB Contention & Split-Brain:** 7 SQLite DBs, 0 ms `busy_timeout`, 8.2s `IMMEDIATE` full-DB rating rebuilds, 5 duplicate VPG clients, stale release binaries invoking legacy `process-next`, and browser HTML dossiers forked from native Slint.

### Target Architecture Performance & Honest 100× Assessment

| Stage | Baseline 6-Job Mean | Shared-Frame Expt (`1664573`/`1664610`) | **Siege Engine v3 (Single Match Cold, Local 720p30)** | **Siege Engine v3 (Amortized Matchday Throughput, Dual-Feeder)** | Reduction vs. Baseline |
|---|---:|---:|---:|---:|---:|
| Startup + Discovery + Lobby | 35.0s | 31.0s | **1.5s** *(persistent daemon + I-frame VOD index)* | **0.8s** *(VOD indexed once across matches)* | **44×** |
| Preview / Live-Mask Gating | 88.0s | 76.0s | **0.0s** *(folded inline @ 2 Hz into decode pass)* | **0.0s** | **∞** |
| Video Decode + GPU CV + OCR + Sparse Field | 592.0s | 356.0s | **18.0s** *(NVDEC ceiling; 5.9s TensorRT GPU overlapped 100%)* | **10.5s** *(NVDEC + CPU 8t dual-feeder; halftone/halftime skipped)* | **56×** |
| Tracking Solver (Primary + Joint) | 109.0s | 106.0s | **5.5s** *(single-pass RTS/LSQR; 2.2s w/ PyO3)* | **0.0s wall** *(overlapped on CPU with next match decode)* | **100% hidden** |
| Attribution, Events, xG/xA/Net-xT, NVENC Clips, SQLite Commit | 14.5s | 12.0s | **2.5s** *(direct SQLite + 0.8 MiB `.npz` + NVENC clips)* | **0.5s** *(overlapped; incremental SQLite index <0.5s)* | **29×** |
| Artificial `Progress` sleep / `psutil` / overhead | 185.7s *(misc non-overlap tails)* | 0.2s | **0.0s** | **0.0s** | **∞** |
| **TOTAL WALL TIME / MATCH** | **1,024.2s** | **581.2s** | **~24–27s** *(local 720p30)* / **~35–48s** *(1080p60)* | **~11.0–13.5s** *(720p30)* / **~22–28s** *(1080p60)* | **~76×–93× (720p30)** / **~37×–47× (1080p60)** |

### Capacity Model & Four Delivery SLAs (175 Played Matchday Burst — Local PC Only, \$0 Cloud)
- **SLA 1 — Fixture Discovery:** `<= 60s` after VPG publishes result (matchday poll drains `more=True` continuously).
- **SLA 2 — Verified VPG Facts & Searchable Player Cards:** **~115–135s** for all 175 fixtures (bounded strictly by VPG's 250ms HTTP pacing: `429 × 0.25s = 107s` + `1.3s` parsing + `<0.8s` single incremental SQLite rating refresh; **>100×** faster than full video and **50×** faster indexing than today's 41.1s!).
- **SLA 3 — First Qualified Video Evidence Searchable:** `<= 45s` after recording appears (includes single HLS download/prefetch + ~25s cold pass).
- **SLA 4 — Complete Matchday Video Backlog Drained (Local Single RTX 4070 Ti PC):**
  - Let $N = 175$ played fixtures, $p =$ usable recording fraction, $f_{\text{fail}} = 15\%$ bad/end-on sources aborted in `<2.5s` by early pre-screen (costing only `~65s` total failed work vs today's 10–16 min/failure!).
  - **Realistic public VOD coverage ($p = 0.40 \Rightarrow 70$ videos @ 720p30):** $70 \times 12.5\text{s} + 65\text{s} \approx$ **15.7 minutes** (pessimistic 1080p60 network-bound: **~34 minutes**).
  - **Worst-case 100% coverage ($p = 1.00 \Rightarrow 175$ videos @ 720p30):** $175 \times 12.5\text{s} + 150\text{s} \approx$ **39 minutes** (pessimistic 1080p60: **~82 minutes**).
  - **Honest Verdict on 100× (`10.24 s/match`):** Achievable on a single local RTX 4070 Ti **only on 720p30 with halftime skip + dual NVDEC/CPU feeder (~10.5–13.5s amortized, ~76×–97×)**; physically blocked on 100% 1080p60 streams by H.264 silicon decode & network bandwidth (~22–28s amortized, ~37×–47×). **Do NOT promise 10.24s on 1080p60 single-GPU.**
- **Local Storage Budget:** `~0.8 MiB` binary `.npz` timeline + `~0.4 MiB` SQLite rows + `~1.2 MiB` max 3 NVENC clips/player (amortized `~1.5 MiB/match`) = **~2.7 MiB/match**. An entire **3,575-match season = ~9.6 GiB** (down from 244–625 GiB — fits effortlessly inside the 179 GiB free disk!).

---

## 2. Module-by-Module Disposition

### 2.1 Rust Desktop & Slint UI (`siege-studio/`)

| File / Subsystem | Disposition | Exact Why |
|---|---|---|
| `src/onnx_runtime.rs`, `dist/onnxruntime.dll`, `dist/models/*` | **RIP & REPLACE (DELETE)** | Uncompiled orphan referencing nonexistent `ort`/`ndarray` crates; dead 22.7 MB DLL. Clean `build.rs:3-4` stale watchers. |
| `src/playback.rs` (2,721 L), `src/runs.rs` (714 L), `src/review.rs` (734 L), `app.slint` Tab 0 Match Room | **RIP & REPLACE** | Legacy `process-next` / `pipeline.py` display interpolation stack (4,169 LOC) unused by scouting. Replace with a ~350-line native 2D audit canvas reading `.npz` timelines with on-the-fly 60fps Hermite interpolation. |
| `src/scouting_observations.rs` (151 L) | **RIP & REPLACE** | Exists solely to parse bespoke 64-byte SHA-prefixed `observations.json` (64 MiB cap). Replace with indexed SQLite queries against `player_video_observations`. |
| `src/vpg_api.rs` (763 L) | **RIP & REPLACE** | Unthrottled duplicate VPG client ignoring `vpg_cooldown` and firing 22× forced 8s rebuilds in `hydrate_club_roster` (`L745-763`). Replace VPG data fetches with IPC calls to the single Python `siege_engine.vpg` service; retain ONLY a tiny ~120-line `src/media_cache.rs` for Cloudflare avatar/logo/flag CDN downloads. |
| `src/main.rs` (3,366 L) | **REFACTOR** | Split into `app_state.rs`, `worker_ipc.rs`, `matchday_loop.rs`, `ui_bindings.rs`. Remove blocking startup `refresh_ratings` (`L1459`), honor `more=True` (`L3168-3195`), replace per-match `spawn_hidden_python` + `Stdio::null()` (`L75-84`) with persistent `siege_worker` JSON-RPC client + rolling log file, add system-tray background mode, pin venv + version hash check. |
| `src/db.rs` (1,703 L) | **REFACTOR** | Add `PRAGMA busy_timeout=10000; PRAGMA temp_store=MEMORY; PRAGMA mmap_size=268435456;` once per pooled connection (never re-run `PRAGMA journal_mode=WAL` per query!). Move queries off UI thread; load `norm_pos_group`/`tier_weight` from shared `config/taxonomy.json`; fix `has_ready_job` (`L1458-1470`) to check `vod_job_leases.expires_utc < datetime('now')` regardless of `stream_mode`. |
| `src/rating.rs` (608 L), `src/scouting_cache.rs` (126 L), `src/scouting_scope.rs` (93 L), `src/scouting_roles.sql` (91 L) | **REFACTOR** | **Critical bottleneck fix:** Move ALL reads, `Ledger::load`, `Book::load`, and `Model::fit` **outside** `TransactionBehavior::Immediate`; run `scouting_sample.sql` ONCE (share rows with `scouting_season.rs`); replace 9-table SHA-256 scans & `julianday('now')` cache-buster (`scouting_cache.rs:13`) with monotonic `data_revision`; create views once at migration; upsert dirty players/leagues incrementally (<0.8s write lock); populate real `vod_apps` from SQLite while keeping `vod_tactical: NULL` in `vpg_index` until validation passes. |
| `src/scouting_search.rs`, `src/scouting_card.rs`, `src/scouting_videos.rs`, `src/scouting_evidence.rs`, `src/scouting_playback.rs` | **REFACTOR** | Rip out `json_extract(?N, ...)` search bind hack (`scouting_search.rs:148-152`), `observations.json` fs cross-checks, and `webbrowser::open` HTML shell-outs. Query SQLite `player_video_observations` + `player_highlights` directly; play local NVENC `.mp4` highlight clips natively offline (zero Python/Twitch dependency!). |
| `src/scouting_queue.rs`, `src/fixture_library.rs`, `src/private.rs` | **REFACTOR** | Consolidate `scouting-requests.sqlite` and `studio-navigation.sqlite` into main `vpg_intelligence.sqlite`. Route local `.mp4`/`.mkv` imports in `private.rs` directly into the unified `vod_processing_queue` (`source_type='local_file'`). |
| `src/pitch.rs` (882 L) | **REFACTOR** | Keep active scouting renderers (spider/dual-spider, heatmap, vertical pitch, stars, trophy, avatar decode); strip legacy Match Room `runs`/`playback` functions. |
| `ui/app.slint` (4,385 L) | **REFACTOR** | Modularize into `ui/tabs/{scouting,squad,today,rankings,competitions,clubs,fixtures,audit}.slint`; remove legacy `metric-xg/vaep/ppda/packing` (`L764-767`) and Tab 0 Match Room; wire native video observations + offline 3-clip player + 2D audit canvas. |
| `src/squad.rs`, `src/identity.rs`, `src/scouting_attributes.rs`, `src/scouting_history.rs`, `src/scouting_compare.rs`, `src/scouting_rankings.rs`, `src/scouting_stats.rs`, `src/scouting_season.rs`, `src/today.rs`, `src/ui_audit.rs`, `src/scouting_sources.sql`, `src/published.sql` | **KEEP** *(minor refactor on `scouting_stats`/`scouting_season` to share one `scouting_sample.sql` load)* | Clean, well-tested domain logic and user-data protectors (`squad_plans`, `studio_aliases`, FM-style attributes/compare/rankings, UI audit tests). |

### 2.2 Python Engine, Ingestion & Legacy Repositories (`siege_ai_v2/`, `fc27_cv_analytics/`, `tools/`)

| File / Subsystem | Disposition | Exact Why |
|---|---|---|
| **391 unreachable `.py` files** + `check_*.py`, `train_radar.py`, `gpu_bench.py`, `pilot_compare.py`, `stage0..6`, `pipeline.py`, `private_import.py`, `backfill.py`, `lineup_audit.py`, `fc27_cv_analytics/*`, `tools/vpg_fetch.py` | **RIP & REPLACE (ARCHIVE -> `archive/legacy_v1/`)** | Unreachable bloat, duplicate unthrottled VPG clients, divergent `warehouse.py` taxonomy, and obsolete prototype pipelines polluting imports and disk. |
| **17 `recovery_*.py` patch modules** (`recovery_team`, `estimate`, `clearance`, `rebound`, `air`, `restart`, `launch`, `throw`, `spot`, `placed`, `short_throw`, `penalty`, `challenge`, `routes`, `pair`, `appearance`, `benchmark`) + **25 tail `state_*.py` micro-patches** + `state_motion.refine` | **RIP & REPLACE (DELETE)** | 4,000+ LOC producing 0.003%–2.3% display-only `status=6` ticks ignored by scouting (`boundary()`), 3.45 MiB proof bloat, 6.61s unused `motion30`, `track_dispute` fragment shattering, and `1664573` non-determinism. |
| `trajectory_learning.py`, `state_graph.py`, `state_smoother.py`, `state_ball.py:rank`, `state_hud.py`, `recovery_engine.py`, `recovery_solver.py` | **RIP & REPLACE** | 980 global stride-subsampled Ridge/CV fits + 480k `cdist` + L-BFGS-B + full primary-vs-joint double-solve (106s CPU, causes non-local `1664573` regression). Replaced by **1-pass `siege_engine/tracking/`** (deterministic RTS Kalman + sparse LSQR + calibrated linear ball scorer, ~5.5s). |
| `scouting_preview.py`, `scouting_capture.py`, `scouting_overlap.py`, `scouting_block_reader.py`, `source_alignment.py`, `hls_streamer.py`, `turf_motion.py`, `field_registration.py`, `scouting_nameplates.py`, `recovery_ctc.py`, `scouting_ball_scan.py`, `scouting_small_text.py`, `scouting_radar_retry.py` | **RIP & REPLACE** | 2–5× CPU FFmpeg `bgr24` pipes, fake JPEG-93 roundtrip, 15–17 thread GIL contention, CPU `absdiff` 5ch PCIe x1 H2D, 170 CPU-s Chinese RapidOCR × 3, 230 CPU-s duplicate `markings`/`Hough`/`turf_motion`. Replaced by **`siege_engine/vision/`** (PyNvVideoCodec NVDEC zero-copy + CPU-NV12 dual feeder + TensorRT FP16 fused engines + GPU ASCII-37 CRNN + sparse GPU field calibration). |
| `kit_neighbours.py`, `scouting_links.py`, `scouting_identity.py`, `scouting_palette.py`, `scouting_continuity.py`, `scouting_marker_identity.py`, `scouting_broadcast.py`, `scouting_control.py`, `scouting_details.py`, `scouting_matchups.py`, `scouting_focus.py`, `scouting_shots.py`, `scouting_value.py` | **RIP & REPLACE (Clean Re-Architecture into `siege_engine/scouting/`)** | Direct root causes of 2/34 GK annihilation, 232->107 collapse, 0 defensive 1v1s, 65.5% unclear controls, 95.9% biased passes, 100% biased runner tracking, and dead xG/xA. Replaced by 3-class GK-aware tracklet factor graph + symmetric pre-outcome event engine + calibrated xG/xA/Net-xT. |
| `scouting_observations.py`, `scouting_dossiers.py`, `revision.py`, `scouting_refresh.py`, `scouting_report_cache.py`, `scouting_highlight.py` | **REFACTOR / REPLACE** | Replace 6× HTML/JSON copies, `observations.json`, `history.sqlite`, and live Twitch highlight streaming with **direct SQLite atomic writes**, single `0.8 MiB` `.npz` timeline, local NVENC 3-clip writer, and opt-in HTML export only. |
| `scouting_feed.py`, `fixtures.py`, `lineups.py`, `scouting_matchday.py`, `scouting_boards.py`, `scouting_standings.py`, `scouting_discovery.py`, `scouting_sources.py`, `scheduling.py`, `queue_lease.py`, `scouting_withdrawals.py`, `preservation.py`, `source_history.py`, `scouting_sample.sql`, `scouting_integrity.py`, `scouting_benchmark.py`, `scouting_gate.py` | **KEEP & REFACTOR INTO `siege_engine/vpg/` & `siege_engine/ops/`** | Proven, battle-tested VPG ingestion, cooldown, lineup validation, preservation harness, fairness scheduling, withdrawal audit trail, and benchmark harness. Sever `lineups.py:7` import from `fc27_cv_analytics.warehouse`; fold `identity-holds.sqlite`, `scouting-jobs.sqlite`, and `.worker.sqlite` into main WAL SQLite; upgrade `scouting_sources.py` to I-frame VOD indexing. |
| `auto_queue.py`, `scouting_dispatch.py`, `scouting_intake.py`, `scouting_pipeline.py` | **REFACTOR INTO `siege_engine/daemon.py`** | Retire `process-next`, eliminate per-fixture cold startup, remove 5% `Progress` sleep and hot-loop `psutil` calls, accept both `local_file` and `twitch_vod` seamlessly inside one persistent JSON-RPC worker daemon. |

---

## 3. End-to-End Pipeline Specification (`Siege Engine v3`)

### 3.1 Exact Data Flow Diagram
```text
[INPUTS: Local Video (.mp4/.mkv/.ts) OR Optional Online VPG/Twitch Adapter]
    │
    ├─► (Online VPG Sync: scouting_feed -> fixtures/lineups/boards/standings)
    │       └─► SQLite WAL (drain all `more=True` batches) ─► 1× Incremental Rust Rating Refresh (<0.8s)
    │           [SLA 2: VPG Profiles Immediately Searchable]
    │
    └─► [PERSISTENT WORKER DAEMON: siege_engine/daemon.py (JSON-RPC over stdio/pipe)]
          │  (Watchdog Thread: checks FC 27 process every 2s -> pauses GPU cleanly; zero hot-loop polling)
          │
          ├─► STAGE 0: Source Prefetch & I-Frame VOD Indexer (1× per VOD, 2–4s)
          │     - Local file: direct demux. Twitch VOD: async 8-conn 720p30 `.ts` prefetch to NVMe ring cache.
          │     - `AVDISCARD_NONKEY` scan -> maps all kickoff/halftime/fulltime PTS windows into `vod_match_segments`.
          │     - 15s Kickoff Pre-Screen (HUD visibility + camera lens/aspect check) -> rejects bad end-on views in <2s.
          │
          ├─► STAGE 1: Dual-Feeder Zero-Copy Video & GPU TensorRT Pass (~10.5–18s wall, 5.9s GPU)
          │     - Feeder A (Primary): `PyNvVideoCodec` NVDEC -> CUDA NV12 surface -> DLPack `torch.Tensor` (0 ms H2D)
          │     - Feeder B (Batch Saturation): CPU 8-thread `PyAV`/`ffmpeg` 6 Hz NV12 -> pinned RAM -> async H2D stream
          │     - [In-VRAM 7-Frame Ring Buffer — ZERO CPU pixel copies!]
          │       1. 2 Hz Scoreboard/Turf/Cut Gate -> drops ~20.5% non-live frames immediately in VRAM.
          │       2. 6 Hz Live: `RecoveryRadar` 5-fr TensorRT FP16 (`224×128`, 0.6s) + `banner`/`fade` GPU mask.
          │       3. 6 Hz Live: `PlayerNet` TensorRT FP16 (`960×540`, 1.4s) + GPU torso LAB/RGB kit gather (0.05s).
          │       4. 6 Hz Live: `BallNet` TensorRT FP16 (`960×540` or `720p`, 5ch diff computed IN VRAM, 2.2s)
          │          + auto-inline dark-ball switch if <15% radar agreement in first 60s.
          │       5. 30 Hz Sparse Ball ROI: `BallNet` TensorRT FP16 `160×160` crop around predicted/radar ball (0.3s)
          │          + conditional 15 Hz `384×384` `PlayerNet` ROI near `<3.5m` player-ball contacts (0.2s).
          │       6. 3 Hz Live: Head-ROI (`PlayerNet` boxes + active triangle) -> `Ascii37CRNN` TensorRT FP16 (`B=64`, 0.6s)
          │          + GPU vectorized CTC roster scoring (22 handles).
          │       7. Sparse GPU Field Calibration: GPU top-hat markings + `HoughLinesP` ONLY where radar < 8 (~1.5s).
          │     - Single batched D2H copy per 30 ticks (~50 KB structured arrays) -> Queue to CPU Solver Pool.
          │
          ├─► STAGE 2: Single-Pass Deterministic Tracking & Attribution (CPU Pool, Overlapped, ~5.5s)
          │     1. Online 3-Class Kit Fit (`home`, `away`, `gk_home`/`gk_away` box-anchored).
          │     2. Single Camera Pose Fit (`state_geometry` + sparse pitch lines) -> 2.1m Pitch-First Fusion.
          │     3. Canonical `(x, y)` Slot Seeding + Local Constant-Accel RTS Kalman Smoother + Sparse LSQR.
          │     4. Single-Pass Ball Tracker (6 Hz + 30 Hz ROI contacts + kinematic flight `z_est`).
          │     5. Tracklet Factor Graph (breaks only on cut / >3.5m jump / <0.9m crossing) -> Global Bipartite ID
          │        Assignment (`tier_1_direct` / `tier_2_tracklet` / `tier_3_anonymous`).
          │
          ├─► STAGE 3: Symmetric Scouting Analytics & Artifact Commit (CPU, ~2.5s)
          │     1. Typed 26-State Control Viterbi + Mutually Exclusive Outcomes (eliminates 65.5% `unclear`).
          │     2. Symmetric Pre-Outcome Event Extraction (Passes, Pressure, Runs, Tracking, 1v1s, Aerials, GK, Shots).
          │     3. Role-Scoped Metrics + Calibrated xG, xA, Net-xT (`xT_created`, `xT_conceded`), Playstyle Archetypes.
          │     4. Write 1× Binary Timeline (`dist/data/timelines/<match_id>.npz`, ~0.8 MiB).
          │     5. NVENC Local Highlight Cutter (max 3 exceptional clips/player, 9s `800×450@24fps` ~400 KB `.mp4`).
          │     6. Single Atomic SQLite Transaction (`match_video_runs`, `player_video_observations`, `video_events`,
          │        `player_highlights`) -> Notify Rust UI over IPC -> Incremental UI Refresh (<0.2s).
```

### 3.2 Exact Libraries, Models, Precision & Runtime Stack
- **Pinned Local Environment:** Python 3.14.2 venv bundled/verified by SHA-256 manifest in `siege-studio/runtime.json`.
- **Decode & Media:** `PyNvVideoCodec` (NVDEC CUDA DLPack zero-copy) + bundled `ffmpeg 9.0.2` (`nvenc` for 9s clip encoding & `PyAV`/FFmpeg CPU 8-thread NV12 secondary feeder).
- **GPU Inference Runtime:** **TensorRT 10.x FP16** (`tensorrt` Python API + ONNX exporter from existing `.pt` weights; fallback to PyTorch FP16 ConvBN-fused + CUDA Graphs ONLY if TensorRT wheel unavailable for Python 3.14, in which case build a tiny C++/Rust TensorRT-C wrapper DLL linked against official NVIDIA TensorRT 10.x Windows C++ SDK — **zero Python version dependency!**).
- **Models (All FP16, Built Once to `dist/engines/sm89/*.engine`):**
  1. `recovery-{discs,triangles,white}-v1.pt` (88K params) -> TensorRT FP16 `B=16`, `224×128` -> `~0.12 ms/fr`.
  2. `camera-players-v1.pt` (110K params) -> TensorRT FP16 `B=16`, `960×540` (+ `384×384` dynamic profile) -> `~0.28 ms/fr`.
  3. `ball-motion-v1.pt` & `ball-dark-v1.pt` (23K params) -> TensorRT FP16 with **2 optimization profiles**: Profile 0 `B=16, 5×540×960` (6 Hz full, `~0.38 ms/fr`) and Profile 1 `B=64, 5×160×160` (30 Hz ROI, `~0.015 ms/fr`).
  4. **`ascii37-crnn-v1`** (NEW, ~180K params, 6-layer ResNet + 2-layer BiGRU + Linear `-> 37` classes, input `B×3×32×192`, trained via knowledge distillation from existing RapidOCR predictions on the 19,115 crop corpus + synthetic aspect-ratio stretch `0.85×–1.65×` + blur/alpha noise) -> TensorRT FP16 `B=64` -> **`~0.08 ms/crop`**.
- **CUDA & Threading Topology (8 Physical Cores / 16 Threads, 12 GiB VRAM):**
  - **VRAM Budget (~1.6 GiB peak / 12 GiB available — leaves >10 GiB headroom):** TensorRT engines `~120 MiB`, 7-frame 720p NV12/RGB ring buffer `~40 MiB`, dynamic activations `~650 MiB`, NVDEC surfaces `~300 MiB`, headroom `~500 MiB`.
  - **CUDA Streams:** `stream_nvdec` (hardware decode + YUV->RGB/Y/diff prep), `stream_trt` (all 4 TensorRT engines), `stream_d2h` (async small-tensor readout). Synchronize via CUDA Events (`event.record()` / `stream.wait_event()`), NEVER blocking `.cpu().tolist()` inside 12-frame batches!
  - **CPU Affinity:** Feeder B (if batch queue ≥ 2): 6 threads; CPU Solver Pool (`ProcessPoolExecutor(max_workers=2)` — bypasses Python GIL completely!): 2 worker processes × 4 threads (`OMP_NUM_THREADS=4`, `OPENBLAS_NUM_THREADS=4`); Watchdog + IPC + SQLite writer: 2 threads. **Zero GIL contention between GPU feeder and CPU solver!**

### 3.3 Core Data Schemas

#### A. Binary Match Timeline (`dist/data/timelines/<match_id>.npz`, ~0.8 MiB)
```python
{
  "schema_version": np.int32(3),
  "match_id": np.int64,
  "source_sha256": np.bytes_(64),        # immutable binding to source file/VOD + PTS range + roster hash
  "pts_sec": np.float32[(N,)],           # monotonic container source seconds (exact verified timebase)
  "clock_sec": np.int16[(N,)],           # verified in-game seconds (-1 if unobserved)
  "live_mask": np.bool_[(N,)],
  "phase_code": np.uint8[(N,)],          # 0=dead, 1=open, 2=post_goal, 3=set_piece, 4=halftime
  "cut_indices": np.int32[(K,)],
  "pose": np.float32[(N, 6)],            # cx, cy, scale, lens, ratio, residual_m
  "players_xy": np.float16[(N, 22, 2)],  # model metres [0..105, 0..68]
  "players_src": np.uint8[(N, 22)],      # 1=radar, 2=rts_interp, 4=camera, 7=unobserved
  "players_tid": np.int16[(N, 22)],      # tracklet ID (-1 if broken)
  "ball_xyz": np.float16[(N, 3)],        # x, y, z_est (NaN if unobservable height)
  "ball_src": np.uint8[(N,)],            # 1=radar, 2=rts_interp, 4=camera, 5=roi30, 7=unobserved
  "tracklet_uid": np.int64[(T,)],        # resolved vpg_user_id (0 if anonymous)
  "tracklet_tier": np.uint8[(T,)],       # 1=direct, 2=tracklet_prop, 3=anonymous
  "tracklet_conf": np.float16[(T,)],     # calibrated posterior margin [0..1]
}
```
*(Zero `*_prior`, zero `*_proof`, zero `motion30`, zero HTML duplication!)*

#### B. Unified WAL SQLite Additions (`vpg_intelligence.sqlite`)
Consolidate `scouting-requests.sqlite`, `scouting-jobs.sqlite`, `identity-holds.sqlite`, `studio-navigation.sqlite`, and `observations.json` into these new normalized tables inside `vpg_intelligence.sqlite` (preserving 100% of existing user tables untouched):
```sql
-- 1. Multi-match VOD segment index (resolves B3: index each broadcast ONCE)
CREATE TABLE IF NOT EXISTS vod_match_segments (
    source_key TEXT NOT NULL,           -- 'twitch:<vod_id>' OR 'file:<sha256>'
    match_id INTEGER NOT NULL,
    start_pts_sec REAL NOT NULL,
    halftime_start_pts REAL,
    halftime_end_pts REAL,
    end_pts_sec REAL NOT NULL,
    hud_layout TEXT NOT NULL,           -- discs | triangles | blue | tilted_white
    camera_ok INTEGER NOT NULL,         -- 0 = rejected early (end-on/uncalibratable)
    verified_score TEXT,
    indexed_utc TEXT NOT NULL,
    PRIMARY KEY (source_key, match_id)
);

-- 2. Single authoritative match video run registry (replaces active.txt + scouting-jobs.sqlite)
CREATE TABLE IF NOT EXISTS match_video_runs (
    match_id INTEGER PRIMARY KEY,
    source_key TEXT NOT NULL,
    source_type TEXT NOT NULL,          -- 'local_file' | 'twitch_vod'
    revision_sha TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    live_ticks INTEGER NOT NULL,
    all23_supported_pct REAL NOT NULL,
    all23_direct_pct REAL NOT NULL,
    max_gap_sec REAL NOT NULL,
    timeline_path TEXT NOT NULL,
    processing_sec REAL NOT NULL,
    status TEXT NOT NULL,               -- 'PUBLISHED' | 'REJECTED_CAMERA' | 'REJECTED_GATE' | 'FAILED'
    published_utc TEXT NOT NULL
);

-- 3. Typed traceable per-player video events (single source of truth for auditing & withdrawals)
CREATE TABLE IF NOT EXISTS video_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    revision_sha TEXT NOT NULL,
    vpg_user_id INTEGER NOT NULL,       -- 0 for team-only anonymous events
    role_code TEXT NOT NULL,            -- GK, WCB, CCB, CB4, FB, WB, CDM, CM, CAM, WM, W, FW, ST
    league_slug TEXT NOT NULL,
    season_num INTEGER NOT NULL,
    tick_start INTEGER NOT NULL,
    tick_end INTEGER NOT NULL,
    pts_sec REAL NOT NULL,
    clock_sec INTEGER,
    event_type TEXT NOT NULL,           -- pass, progressive_pass, carry, duel_1v1, wide_1v1, run_behind,
                                        -- runner_track, interception, cover_stop, aerial, shot, gk_save, gk_claim, gk_sweep
    outcome TEXT NOT NULL,              -- success | fail | unresolved | goal | saved | off_target
    evidence_tier INTEGER NOT NULL,     -- 1=direct, 2=tracklet_prop, 3=anonymous
    identity_conf REAL NOT NULL,
    x_start REAL, y_start REAL, x_end REAL, y_end REAL,
    xg REAL, xa REAL, xt_created REAL, xt_conceded REAL,
    under_pressure INTEGER NOT NULL DEFAULT 0,
    withheld INTEGER NOT NULL DEFAULT 0 -- flipped atomically by identity_holds
);
CREATE INDEX IF NOT EXISTS idx_video_events_player ON video_events(vpg_user_id, role_code, league_slug, withheld);
CREATE INDEX IF NOT EXISTS idx_video_events_match ON video_events(match_id, revision_sha);

-- 4. Materialized per-player/role/league video scouting intelligence (replaces 64 MiB observations.json!)
CREATE TABLE IF NOT EXISTS player_video_observations (
    vpg_user_id INTEGER NOT NULL,
    league_slug TEXT NOT NULL,          -- '__ALL__' for all-leagues aggregate
    role_code TEXT NOT NULL,            -- '__ALL__' for all-roles aggregate
    matches_observed INTEGER NOT NULL,
    tier1_events INTEGER NOT NULL,
    tier2_events INTEGER NOT NULL,
    -- Core symmetric opportunity counts (S = success, F = fail, U = unresolved -> UI shows [S/N, (S+U)/N] bounds!)
    pass_s INTEGER DEFAULT 0, pass_f INTEGER DEFAULT 0, pass_u INTEGER DEFAULT 0,
    press_pass_s INTEGER DEFAULT 0, press_pass_f INTEGER DEFAULT 0,
    prog_passes INTEGER DEFAULT 0, line_breaks INTEGER DEFAULT 0, prog_carries INTEGER DEFAULT 0,
    poss_won INTEGER DEFAULT 0, poss_lost INTEGER DEFAULT 0,
    duel_1v1_s INTEGER DEFAULT 0, duel_1v1_f INTEGER DEFAULT 0,
    wide_1v1_s INTEGER DEFAULT 0, wide_1v1_f INTEGER DEFAULT 0,
    run_track_s INTEGER DEFAULT 0, run_track_f INTEGER DEFAULT 0, run_track_u INTEGER DEFAULT 0,
    runs_behind INTEGER DEFAULT 0, interceptions INTEGER DEFAULT 0, cover_stops INTEGER DEFAULT 0,
    aerial_s INTEGER DEFAULT 0, aerial_f INTEGER DEFAULT 0,
    gk_stops_s INTEGER DEFAULT 0, gk_stops_f INTEGER DEFAULT 0, gk_claims INTEGER DEFAULT 0, gk_sweeps INTEGER DEFAULT 0,
    shots INTEGER DEFAULT 0, key_passes INTEGER DEFAULT 0, box_touches INTEGER DEFAULT 0,
    xg_sum REAL, xa_sum REAL, xt_created_sum REAL, xt_conceded_sum REAL,
    playstyle_tags_json TEXT,           -- e.g. ["ball_playing_cb", "aggressive_channel_defender"]
    patterns_json TEXT,                 -- recurring tactical patterns with sample_n & match_n
    updated_revision INTEGER NOT NULL,
    PRIMARY KEY (vpg_user_id, league_slug, role_code)
);

-- 5. Offline local highlight clips (strictly <= 3 per vpg_user_id across all roles & leagues!)
CREATE TABLE IF NOT EXISTS player_highlights (
    clip_id INTEGER PRIMARY KEY AUTOINCREMENT,
    vpg_user_id INTEGER NOT NULL,
    match_id INTEGER NOT NULL,
    event_id INTEGER NOT NULL,
    category TEXT NOT NULL,             -- outside_box_goal | tight_angle_goal | last_man_tackle | one_v_one_save | line_break_assist
    rank_score REAL NOT NULL,
    local_mp4_path TEXT NOT NULL,       -- dist/data/clips/<uid>/<match_id>_<tick>.mp4 (~400 KB)
    duration_sec REAL NOT NULL DEFAULT 9.0,
    withheld INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_highlights_uid ON player_highlights(vpg_user_id, withheld, rank_score DESC);

-- 6. Consolidated ops tables (absorbed from sidecar DBs)
CREATE TABLE IF NOT EXISTS identity_holds (
    hold_id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL, vpg_user_id INTEGER NOT NULL,
    withheld INTEGER NOT NULL, author TEXT NOT NULL, reason TEXT, created_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS studio_data_version (
    key TEXT PRIMARY KEY,               -- 'vpg_rev', 'video_rev', 'rating_built_rev'
    val INTEGER NOT NULL, updated_utc TEXT NOT NULL
);
```

### 3.4 Epistemic, Uncertainty & Abstention Rules
1. **Strict Blank Rule:** If `S + F < min_sample` (default `5` opportunities across `>= 2` fixtures for video traits; `4` reports for VPG attributes) OR if unresolved share `U / (S + F + U) > 0.35`, **abstain and leave the displayed rate/strength/weakness blank**.
2. **Uncertainty Bounds:** Store `(S, F, U)` for every rate metric; display `[S/N, (S+U)/N]` in audit tooltips whenever `U > 0` (eliminating Issue **A7** silent survivorship inflation).
3. **Withdrawal Propagation:** Writing a row to `identity_holds` atomically flips `video_events.withheld = 1`, `player_highlights.withheld = 1`, recomputes affected `player_video_observations` rows, and bumps `studio_data_version.video_rev` inside ONE SQLite transaction — keeping anonymous team events intact while instantaneously purging the withdrawn player from search, comparisons, xG/xA/xT, and clips.

---

## 4. Phased Execution Roadmap

### Phase 0: Safety Freeze, Migration & Foundation Cleanup (Days 1–2)
**Tasks:**
1. **Hardware check:** Verify/reseat RTX 4070 Ti PCIe slot (confirm `pcie.link.width.current == 16` via `nvidia-smi`).
2. **Backup & Protect User Data:** Extend [preservation.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/siege_ai_v2/preservation.py#L12) `PROTECTED` set to cover `squad_plans`, `studio_squad_session`, `shortlists`, `studio_saved_searches`, `studio_aliases`, `studio_references`, `studio_club_ids`, `club_contracts`, `leagues.sync_mode`, `league_tracking_settings`, `scouting_exclusions`, `twitch_channels`, `player_meta`, `lineup_revisions`, and `identity_holds`. Take a verified snapshot backup of `siege-studio/dist/data/vpg_intelligence.sqlite` (NEVER touch or merge from stale `fc27_cv_analytics/db/vpg_intelligence.sqlite`!).
3. **Clear Stuck State & Consolidate DBs:** Run DDL migration adding the 6 new tables to `vpg_intelligence.sqlite`; clear expired lease `1664584` (`status='QUEUED'`, delete expired `vod_job_leases`/`vod_worker_owners` rows); absorb `identity_holds` if present; quarantine the 391 unreachable + legacy `fc27_cv_analytics/`/`tools/vpg_fetch.py` into `archive/legacy_v1/`.
4. **Create `config/taxonomy.json`:** Single source of truth for `norm_pos_group`, `tier_weight`, and league configs; sever `lineups.py:7` import from `fc27_cv_analytics.warehouse`.
5. **Fix Rust SQLite & Rating Bottleneck:** Set `busy_timeout=10000` in `db.rs`; move all reads/fits in `rating.rs` outside `TransactionBehavior::Immediate`; run `scouting_sample.sql` once; replace SHA-256 table hashing with `studio_data_version`; make `main.rs` drain `scouting_matchday.py`'s `more=True` loop before 1 incremental refresh; delete `onnx_runtime.rs`, `dist/onnxruntime.dll`, and stale `dist/siege-studio-*.exe`; rip VPG data mutations out of `vpg_api.rs`.

**Acceptance Criteria & Benchmarks (Phase 0):**
- `preservation.py --verify` confirms 100% row-for-row integrity of `squad_plans` (`youdont`/`Magma 0505`), `shortlists` (`i-jackoo-i`, `InsideFrezeR`), and all 3,480 `studio_aliases`.
- Offline 175-fixture matchday replay (`dayreplay2` equivalent): total rating refresh time drops from **41.11s -> `< 1.5s`**; SQLite write-lock duration `< 300 ms`; **zero `SQLITE_BUSY`** under 10 concurrent simulated UI writes.
- `cargo test` (including `ui_audit.rs`) passes 100% with 1 clean `siege-studio.exe` release binary.

---

### Phase 1: Zero-Copy Decode, TensorRT FP16 Engines & GPU ASCII-37 OCR (Days 3–6)
**Tasks:**
1. **Build `siege_engine/vision/trt_runtime.py`:** Export `ball-motion-v1.pt`, `ball-dark-v1.pt`, `camera-players-v1.pt`, and `recovery-{discs,triangles,white}-v1.pt` to ONNX -> TensorRT 10 FP16 `.engine` files (with dynamic batch/ROI profiles for `BallNet` 540p/720p + `160×160` ROI and `PlayerNet` 540p + `384×384` ROI). Build deterministic parity test confirming peak coordinates match PyTorch FP16 within `<= 1.5 px` and score delta `<= 0.02`.
2. **Train & Export `ascii37-crnn-v1` (`siege_engine/vision/ocr_gpu.py`):** Extract labeled training pairs from the existing 19,115 nameplate crops + RapidOCR teacher transcripts + synthetic FC 27 font renders with `[0.85×..1.65×]` stretch & alpha augmentation. Train 37-class CRNN -> export TensorRT FP16 -> implement vectorized GPU CTC roster scorer.
3. **Build `siege_engine/vision/decoder.py`:** Implement `PyNvVideoCodec` NVDEC CUDA DLPack zero-copy feeder (Feeder A) + CPU 8-thread 6 Hz NV12 feeder (Feeder B) + `AVDISCARD_NONKEY` I-frame VOD indexer (`vod_match_segments`) + 15-second kickoff camera/HUD early-rejection pre-screen (`1656115` must reject in `< 2.5s`!).
4. **Build Unified Single-Pass GPU Extractor (`siege_engine/vision/extractor.py`):** Implement 7-frame VRAM ring buffer, 2 Hz live-mask gating, in-VRAM `absdiff(t-3, t)`, 6 Hz full / 30 Hz `160×160` ROI `BallNet` (with 60s auto-inline `ball-dark-v1` fallback), 6 Hz `PlayerNet` + GPU torso LAB/RGB kit gather, 6 Hz `RecoveryRadar`, 3 Hz head-ROI GPU OCR, and sparse GPU pitch markings (only when radar < 8). Eliminate `scouting_preview.py` JPEG-93 roundtrip completely.

**Acceptance Criteria & Benchmarks (Phase 1):**
- **Cold single-match Stage 1 (720p30, 1,020s match):** Wall time **`<= 20.0 s`** (down from `321–337s + 75s preview = ~400s` -> **20× faster**); GPU busy time **`<= 6.5 s`**; peak VRAM **`<= 2.2 GiB`**; peak RAM **`<= 2.5 GiB`**.
- **GPU OCR Parity:** Character Error Rate (CER) `<=` RapidOCR CPU on held-out nameplate set; roster top-1 match recall **`>= 98%`** of RapidOCR 3-stretch baseline in **`<= 0.8 s/match`** (down from 170 CPU-s).
- **Early Failure Gate:** End-on keeper fixture `1656115` rejected in **`<= 2.5 s`** (down from `418.6 s`).
- **Timebase Integrity:** Zero frame drift (`0.000 s` PTS residual) on `1664573` around ticks 2440–2518 (eliminating Issue **A4**).

---

### Phase 2: Single-Pass Deterministic Solver & 3-Class GK-Aware Attribution (Days 7–10)
**Tasks:**
1. **Build `siege_engine/tracking/solver.py`:** Fuse `RecoveryRadar` + banner/fade masks + `PlayerNet` + sparse pitch lines **once**; implement 3-class appearance model (`home`, `away`, `gk_home`/`gk_away` box-anchored); run single `state_geometry` camera fit -> 2.1m pitch-first association -> **canonical `(x, y)` shot-start slot ordering** -> local constant-accel **RTS Kalman smoother** + sparse LSQR -> single-pass calibrated ball tracker + kinematic flight flag -> write `0.8 MiB` `.npz` timeline. Delete all double-solving, `compile_scene #1`, global Ridge/CV models, `motion30`, and 42 dead `recovery_*`/`state_*` modules.
2. **Build `siege_engine/scouting/attribution.py`:** Implement tracklet builder (break only on cut / >3.5m step / <0.9m crossing swap), remove GK `kit != side` veto across all identity channels, fuse GPU OCR + controller color/star + broadcast panels via per-shot global bipartite assignment into explicit `tier_1_direct` / `tier_2_tracklet` / `tier_3_anonymous`.
3. **Build `siege_engine/scouting/events.py` & `value.py`:**
   - Replace `scouting_control.py` + `scouting_focus.py` with the symmetric pre-outcome typed state machine (eliminating `unclear` dumping and `not same`/`False`-only gates).
   - Implement Clubs-realistic 1v1 & wide-1v1 engagement detector (`<= 4.5m` goal-side primary defender) and relaxed 30 Hz ROI + GK-dive + score-delta shot detector.
   - Implement calibrated **xG**, **xA**, and **Net xT** (`xT_created`, `xT_conceded`), writing atomically to `video_events` and `player_video_observations`.
4. **Build `siege_engine/media/clips.py`:** NVENC 9-second `800×450 @ 24fps` local `.mp4` cutter enforcing strict `<= 3` clips/account across all roles/leagues in `player_highlights`.

**Acceptance Criteria & Benchmarks (Phase 2):**
- **Solver + Attribution Wall Time:** **`<= 8.0 s/match`** in Python (target `<= 3.5 s` if hot Hungarian/RTS loops ported to Rust/PyO3) — down from **106–118 s**.
- **Determinism Regression (`1664573`):** Perturbing 50 field frames at `t=2440..2518` produces **EXACTLY ZERO diffs** on any frame `t < 2440` (kills butterfly-effect leak to `t=114`) and **zero slot permutations** (`path-cover` synthetic occlusion `wrong_exit == 0`).
- **Tracking Parity (18-match cohort + `1654215` stress test):** All-23 supported `>= 90%` on the **frozen reference live mask** (equal or better than current `89.41%`), `0` player/ball motion jumps, artifact size **`<= 3.5 MiB/match`** (down from 77–175 MiB).
- **Attribution & Scouting Yield Breakthrough (on 17-match design cohort):**
  - Qualifying attributed participants: `107/232 (46%)` -> **`>= 180/232 (>= 78%)`**.
  - Goalkeepers with qualifying events: `2/34 (6%)` -> **`>= 26/34 (>= 76%)`** (with real saves/claims/sweeps/outlets).
  - Unclear control rate: `65.5%` -> **`<= 20%`**.
  - Named defensive 1v1 / wide 1v1 events: `0` -> **`>= 60+`** across 17 matches with realistic win rates (`40–65%`).
  - Pass completion & runner tracking: realistic unbiased distributions (passing ~72–84%, not 95.9%; runner tracking ~55–80%, not 100%).
  - Shot recall: `25/17 games` -> **`>= 200/17 games`**, activating calibrated **xG** and **xA** (`available == True`, Brier beats prevalence by `> 2%`).

---

### Phase 3: Persistent Daemon, Native Slint Unification & Endurance Validation (Days 11–14)
**Tasks:**
1. **Build Persistent Worker Daemon (`siege_engine/daemon.py`) & Rust IPC (`src/worker_ipc.rs`):** Long-lived local process executing dual-feeder Stage 1 + 2-process CPU Stage 2/3 pool, JSON-RPC progress/status stream, rolling `logs/worker.log`, 2-second FC 27 watchdog pause/resume, zero `time.sleep` throttling when FC 27 is closed, and Windows system-tray mode.
2. **Unify Native Slint UI (`ui/tabs/*.slint`):**
   - Wire `Scouting`, `Search`, `Compare`, `Player Card`, and `Club` views directly to SQLite `player_video_observations` + `video_events` + local offline `player_highlights` playback (removing `webbrowser::open` HTML shell-outs and `observations.json`).
   - Replace legacy Tab 0 Match Room with a compact **Fixture Audit** canvas streaming `timelines/<match_id>.npz` with native Rust 60fps Hermite interpolation + synchronized event/tracklet inspection + 1-click identity withdrawal button.
   - Wire **Local VOD Drop/Import** directly into the main queue (`source_type='local_file'`).
   - Keep an explicit `"Export Standalone HTML"` menu action for sharing.
3. **End-to-End Reliability, Withdrawal & Matchday Endurance Test:**
   - **Crash/Recovery Matrix:** Kill daemon mid-decode, mid-solver, mid-SQLite commit; verify clean recovery on restart with zero orphaned leases or double-counted matches.
   - **Withdrawal Round-Trip:** Withdraw an identity on `1658000`; verify instantaneous removal from search, card, compare, xT/xG, and clips while preserving team events; verify Undo restores exact state.
   - **Blind Human Adjudication Gate (Before Ever Enabling `vod_tactical` in `vpg_index`):** Score 200 continuous event windows from **held-out post-Dec-14 fixtures** (new channels/teams) with blinded human labels. Publish `vod_tactical` into `vpg_index` ONLY if team-event precision `>= 95%` / recall `>= 80%`, named-actor precision `>= 98%`, and held-out rating beats VPG-only & position-mean baselines. Otherwise keep `vod_tactical: NULL` in `vpg_index` and display Video Intelligence cleanly alongside VPG ratings.
   - **Full Local Matchday Stress Trial:** Replay a 175-fixture VPG matchday burst + 25–70 real VODs (mixed local + Twitch 720p30 + unavailable/restricted + 1 end-on keeper + simulated FC 27 launch/exit interruption).

**Final Release Acceptance Criteria (Phase 3):**
- Sustained local-PC amortized video throughput **`<= 14.0 s/match` on 720p30** (`>= 257 matches/hr`, **>= 73× speedup** over 1,024.2s baseline) with **0 crashes**, **0 `SQLITE_BUSY`**, **100% offline playback of local files and cached 3-clip highlights**, **`<= 3.5 MiB/match`** total disk growth, and **100% preservation of all user-owned squad/shortlist/alias/withdrawal data**.

### Rollback Plan
Keep `dist/data/vpg_intelligence.sqlite.pre_v3.bak` and `archive/legacy_v1/` untouched until Phase 3 endurance tests pass for 7 consecutive days. Because all new video tables (`vod_match_segments`, `match_video_runs`, `video_events`, `player_video_observations`, `player_highlights`, `studio_data_version`) are strictly additive alongside existing user tables, rolling back requires only restoring the pre-v3 SQLite backup and reverting to the pinned binary — zero user squad plans, shortlists, or aliases are ever destructively mutated.