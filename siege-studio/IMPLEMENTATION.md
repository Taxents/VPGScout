# Siege Studio implementation report

[Two-view tracking](TWO_VIEW_TRACKING.md) covers the native-resolution readers, independent camera trackers, current replays and controlled outages.

[Continuous replay and tracking audit](CONTINUOUS_REPLAY.md) covers the latest worker, desktop and browser results. [Pitch-first tracking](PITCH_FIRST.md) records the earlier baseline.

[Longer gaps and competing returns](EXTENDED_MOTION.md) covers the anonymous desktop layer, two-player masking trials and cross-broadcast limitations.

[Recovering off-ball movement](OPPOSING_MOTION.md) covers short fragment connections, continuous opposing radar, hidden readings and remaining flicker.

[Cross-broadcast pitch audit](PAIRED_PITCH.md) compares camera and radar locations against the other team’s feed and separates estimated motion from observations.

[Track continuity before attribution](TRACK_CONTINUITY.md) covers automatic checks for gaps, identity conflicts and abrupt movements on both worker routes.

[Following markers after a reset](RADAR_EDGE.md) covers the RCB and LB returns, conflicting readings and saved desktop replay.

[Following a player back into view](PARTIAL_JOINT.md) covers the partial RCB and CAM returns, teammate substitution tests and updated desktop replay.

[Selected player movement](SELECTED_MOTION.md) follows short measured paths between independent camera sightings and tests them against the opposite broadcast.

[Anonymous 11v11 runs](ANONYMOUS_RUNS.md) covers two HUD layouts, three more fixtures and the separation between runner and opponent movement.

[Goalward runs and cover](RUNNER_REVIEW.md) covers off-ball movement, changes in the nearest opponent and individual contributions to closing distance.

[Following runs through colour changes](CENTRE_CURVE.md) covers the 9.5-second right-back gap, the masked checks and the installed cache.

[Ball icon overlap](ICON_OCCLUSION.md) covers hidden RCB and LDM markers, the desktop camera fragment and the installed replay.

[Following changes of control](COLLECTION_TRACE.md) separates closing players, observed collection and possible earlier movement with the ball.

[Camera paths and disputed radar endpoints](CAMERA_CURVE.md) covers the RCB repair, cross-game challenges and the installed replay.

[Camera tracking through missing radar](HUD_BLACKOUT.md) covers complete radar loss, visible player bodies and continuity checks.

[Ball flight and apparent touches](FLIGHT_RADAR.md) covers the camera projection check, radar disputes and the red layout exclusion.

[Short losses and the opening colour reveal](SHORT_MOTION.md) covers crossing tests, short paths, kickoff rings and ball checks.

[Following a faint RCB marker](SPARSE_MOTION.md) covers the eight-second recovery, camera checks, withheld positions and desktop continuity.

[Opponent markers and scoreboard fades](RED_LAYOUT.md) covers the red-triangle broadcast, interrupted tracking during continuous play and the eight-goal score check.

[Following players through radar colour fades](DISC_PATHS.md) covers two RCB recoveries, camera handoffs, the automatic worker and renderer tests.

[Position resets and false detours](RADAR_RESETS.md) covers six team relocations, player movement checks and source comparisons.

[Marker colour conflicts](COLOUR_CONFUSION.md) covers automatic identity checks, desktop handoffs and the remaining coverage gaps.

[Desktop camera and radar recovery](NATIVE_JOINT.md) covers the installed build, saved replay update and comparison with the automatic worker.

[Following a player into a radar fade](JOINT_RECOVERY.md) covers joint camera and HUD recovery at passage boundaries, masking tests and the automatic replay.

[Native replay visibility](NATIVE_VISIBILITY.md) covers the desktop opacity fix, alternating track IDs and rendered pitch checks.

[Marker visibility and missing time](RENDER_VISIBILITY.md) covers the opacity fix, complete role coverage and a rejected seven-frame disc reader.

[Interleaved radar and identity checks](INTERLEAVED_RADAR.md) covers staggered sampling, the role gap audit and the keeper identity failure.

[RCB and other role handoffs](MARKER_WITNESS.md) covers the second classifier, timing controls, native cache update and full queue comparison on Atlântico–Siege.

[Seven-frame radar reader](SEVEN_FRAME_READER.md) covers the RTX 4070 Ti training run, held-out tests, camera exclusions and automatic anonymous replay.

[Low-contrast radar recovery](CONTRAST_RECOVERY.md) covers automatic playback through faded HUD passages, source checks and remaining coverage gaps.

[Close encounters](PAIRED_CROSSINGS.md) covers joint path comparison, reversed-colour trials and the optional anonymous preview.

[Automatic radar layouts](RADAR_LAYOUTS.md) covers the independent Villarreal and Mindset tests, radar-only reviews and close encounters.

[Additional radar reader](FADE_READER.md) covers the GPU experiment, anonymous track extensions, comparison controls and interactive recovery replay.

[Fading radar markers](WEAK_PATHS.md) covers the second motion pass, conflicting colours, marker clipping and full-frame browser checks.

[Selected player evidence](STAR_IDENTITY.md) covers exact lobby and HUD agreement, camera projection, radar uncertainty and opposing-view checks across both halves.

[Single-feed recovery](SINGLE_FEED.md) covers the raw GPU radar reader, anonymous movement review, source timing and off-ball candidate checks.

[Cross-broadcast shape training](SHAPE_TRANSFER.md) covers the two temporal HUD models, the automatic comparison layer and short-clip timing checks.

[Desktop radar continuity](DESKTOP_CONTINUITY.md) covers adjacent track changes, source samples and before-and-after pixel tests.

[Automatic opposing broadcast review](AUTOMATIC_VIEWS.md) covers the queue integration, desktop comparison, GPU measurements and cross-view interpolation tests.

[Opposing broadcasts](PAIRED_BROADCASTS.md) covers the Noir Nexo and ACG Prolific lobby fix, clock registration and synchronized source comparison.

[Ball motion](BALL_MOTION.md) covers overlapping radar symbols, withheld ball positions, real queue verification and desktop playback.

[Camera-assisted replay](CAMERA_PATHS.md) covers the RCB turn, anonymous fragments, withheld positions and desktop verification.

[Match Room motion update](PLAYBACK_REPAIR.md) covers desktop installation, the automatic queue test, RCB corrections and remaining interruptions.

[Camera recovery](CAMERA_RECOVERY.md) covers anonymous two-sensor calibration, simulated radar loss and the same-frame pipeline test.

[Alternate HUD and motion review](HUD_ALIGNMENT.md) compares both detectors, short gaps, crowded positions and camera cuts on fixture 1656073.

[Tracking research and local comparisons](TRACKING_RESEARCH.md) covers original VOD checks, both radar layouts and the experimental replay.

[Anonymous camera review](ANONYMOUS_REVIEW.md) documents fixture conflicts, replay diagnostics and the WOLFREAL–PIRATE test.

[Viewer continuity](PLAYBACK.md) covers the desktop radar, standalone replay, interpolation limits and real fixture checks.

[Passing options and coverage](LANE_REVIEW.md) documents visible screens, alternative routes, the two-half baseline and private GPU recovery.

[Contact corrections](CONTACT_REVISION.md) covers the review history, separate challenger and collector, and rebuilding affected player and team summaries.

[Today and saved passages](TODAY.md) covers the desktop opening screen, opponent history, Activity and resuming a player at a verified timestamp.

[Possession investigations](EXCHANGE_REVIEW.md) covers pressure, separate collectors, missed changes and replay repairs.

[Control and ball travel](BALL_TIMELINE.md) covers the camera-only replay, motion candidates and native-frame timing checks.

[Player evidence in the lineup replay](PLAYER_LOG.md) covers the 22-player timeline, contact checks and withheld attributions.

[Replay continuity checks](MOTION_VALIDATION.md) cover hidden positions, anonymous association, interpolation and the remaining identity risks.

[Fixture library and private reviews](FIXTURE_LIBRARY.md) covers replay navigation, participant history, manual import and the limits of the current desktop tests.

[Latest lineup and replay checks](SOURCE_VALIDATION.md) cover the next 100 public fixtures, channel discovery, reviewed replay reuse and the live gaming pause.

[Installed desktop and database verification](R0_VALIDATION.md) covers backups, saved player identities, roster integrity, lineup repair and outstanding coverage gaps.

[Siege Studio product plan](PRODUCT_PLAN.html) · [Markdown](PRODUCT_PLAN.md) · Start here for the full app design, release order and acceptance criteria.

[Possession changes and player movement](SEQUENCE_VALIDATION.md) covers the [fast Siege report](validation/sequence-lineup.html), [full Siege report](validation/sequence-full-lineup.html) and [ACG test](validation/sequence-acg.html). The worker uses the VPG match lineup and pregame lobby to identify players, separates camera estimates from observed positions and lets reviewers trace each possession decision back to the lineup. The full run remains in review.

[Following the Siege lineup from kickoff](IDENTITY_VALIDATION.md) adds camera checks for covered markers and a separate review path for ambiguous final letters. In the [earlier Siege viewer](validation/identity-lineup.html) all 11 positions have review clips. Ten players have repeated exact lobby matches. The CAM remains tentative. Orange sections of the timeline show positions withheld because the camera and radar disagree.

[Player tracking by possession phase](CONTACT_VALIDATION.md) covers the updated local ball model, contact checks, contested gaps and the [interactive Siege viewer](validation/guarded-lineup.html). These are review outputs. Observed team control can filter a player's visible positions, but the worker still misses too many changes to publish automatic possession wins.

[Camera tracking and possession review](CONTROL_VALIDATION.md) covers the latest two worker runs and the separate ACG PCS test. The worker now follows overhead colours across visible play, checks their positions against the radar and pairs possible possession wins with losses. The [full match viewer](validation/full-lineup.html) includes a local correction workflow. Named events and tactical aggregates remain in review.

[Player evidence and alternate HUD results](PLAYER_EVIDENCE.md) supersede earlier lobby counts. The current worker uses linked VPG gaming handles and reconstructs scrolling nameplates before kickoff.

12 December 2026 · Local Windows build · [Technical plan](TECHNICAL_PLAN.md)

**Latest results** — [Live worker and lineup validation](LIVE_VALIDATION.md) covers the corrected Twitch match, role and transition replays, automatic kit checks, production queue leases, scheduling and GPU retry tests. The worker ran on a database copy. The live match is still queued.

**Follow-up** — [GPU validation](GPU_VALIDATION.md), [lineup tracking and corrections](LINEUP_TRACKING.md) and [camera ball and control checks](CAMERA_VALIDATION.md) supersede the pending GPU status below. Both halves completed. The automatic control check failed, and the pilot remains isolated.

The installed build includes lineup checks, queue and source fixes, and a link to the [pilot review](validation/review.html) under Queue. Event review runs separately. Pilot decisions stay out of public player statistics and ratings. The build was compiled and its hash checked. The native window has yet to be smoke-tested.

## What changed in delivery order

| Phase | Implemented and checked | Still required before rollout |
|---|---|---|
| 0 · Baseline | Captured code, executable, model files, versions and a SQLite snapshot. Checked archive hashes and integrity on a restored database copy. Replayed both halves of fixture 1653934. | Expand the reference set across camera, kit and HUD variants. |
| 1 · Discovery | Audited 100 public VPG fixtures. Added staged lineup validation, protection against partial overwrites, sync retries, coverage display, verified replay windows and score checks. Repaired local data after testing on a copy. | Reconcile remaining lineup gaps and automate source discovery across all leagues. |
| 2 · Recovery and review | Built a SQLite evidence store with chunk leases, expiry, restart, revision history and correction export. Forced a worker crash and tested recovery and duplicate protection. | Connect the pilot to the production daemon, benchmark annotation time and freeze independent test matches. |
| 3 · Reconstruction | Tested CPU sampling, radar, camera and overhead markers on one white/blue kit configuration. Tightened identity continuity at cuts. | Compare ball, calibration, tracking and identity models across independent 11v11 matches. Keep uncertain identities unassigned. |
| 4 · Actions | Reviewed seven control-change candidates and separated regains, second balls, stoppages and uncertain footage. | Label every transition in held-out halves to measure misses. Implement and validate passes, carries, runs and additional actions. |
| 5 · Scouting | Linked team and player review counts to individual replay moments and match-specific roster IDs. | Build role and opponent profiles, tactical sequences, causal responsibility and mechanical assessments once underlying events are reliable. |
| 6 · Capacity | Tested SQLite scheduling, CPU inference, browser controls and the active-game guard. | Benchmark the idle GPU, test a real peak-night workload, run the 24-hour soak and validate rollout and rollback in the native app. |

## Production data

The [100-fixture audit](validation/sample-audit.json) covered ten fixtures per league. Only 54 had two complete sides. Of the rest, 30 had one side, eight were short and eight were empty. The old sync flag treated all 46 as complete.

Across 3,554 eligible matches, strict two-sided lineups rose from 279 to 313. The remaining 333 partial and 2,908 missing records cannot support reliable automatic attribution to all 22 players. The final database quick check passed with zero stale sync flags. At verification 3,554 jobs were queued and 772 administrative results were skipped.

Fixture 1658021, ATLANTICO CF vs Siege, previously pointed into a different 7–1 match. The [correct Twitch segment](https://www.twitch.tv/videos/2954983023?t=1h23m10s) spans 1:23:10–1:37:42, with game clock 00:24–91:38. ATL–SG finished 0–1. All nine clock bins were represented and the score change was sustained from 1:34:54. The [saved binding](validation/binding-1658021.json) now dispatches at 1:22:50 with a 20-second lead-in. The job was requeued. Dispatch was tested against a database copy with streaming mocked. The replacement analysis remains pending.

## Evidence from ACG PCS 2–1 DP ESPORT

Fixture 1653934 used both original local halves. The coarse pass read 216 clock samples across all nine bins. The second pass processed 5,838 samples at 6 fps in 33 chunks, producing 4,663 potential gameplay samples and 2,093 radar reads. Radar reads alone do not establish player identity.

Four initial geometry candidates failed visual inspection. A revised marker pass produced these seven candidates. Times below are relative to the start of each local half.

| Half | Seconds | Review decision |
|---|---:|---|
| 1 | 17.95 | White closes the blue carrier near the touchline and moves inside with control. Manual player attribution from visible tags and VPG lineup. |
| 1 | 235.50 | White collects a blue delivery. |
| 1 | 385.67 | Unclear. Withheld. |
| 2 | 58.33 | Throw-in. Excluded. |
| 2 | 137.83 | Two blue players converge on a white dribbler and blue takes control. |
| 2 | 287.67 | Second ball. Counted separately. |
| 2 | 365.12 | White intercepts a blue pass at the edge of the box. |

These four confirmed changes of control are a development sample. The number of missed events is unknown. The same match informed detector tuning, so it cannot serve as independent validation.

## Review and retest

Open [review.html](validation/review.html) in place so its relative video paths resolve. Select a moment, check both sides of the action, adjust timing and decision, and assign players only when visible evidence supports the match-specific identity. Export corrections, then import the downloaded file from the FC 27 RESEARCH directory. Substitute its actual path.

```powershell
python -m siege_ai_v2.review_report "path\to\siege-corrections.json"
```

The store preserves previous published revisions. Regenerate the current report without importing edits and run the checks with the following commands. The browser check uses local Chrome and the Playwright package in siege-studio/target/ui-test-deps. Keep the validation samples, evidence database, frozen roster and original clips together.

```powershell
python -m siege_ai_v2.review_report
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout -v
python -m siege_ai_v2.check_review_ui
```

[All 30 tests passed](validation/test-results.txt) in 30.877 seconds. The browser check covered seven seeks, switching halves, goal navigation, correction export and a 390-pixel viewport. The scheduling test processed 188 simulated jobs and 6,204 chunks in 28.41 seconds using SQLite alone. It excludes video transfer, decoding and model inference.

## Hardware and recovery

Ryzen 7 7800X3D, 32 GB RAM, RTX 4070 Ti with 12 GB VRAM. With FC 27 active, the low-priority two-thread CPU pilot processed 973 seconds in [83.79 seconds](validation/observation-6.json) and wrote 740,660 bytes of observations. A separate [CPU pipeline check](validation/pilot_cpu_smoke/match_analysis.json) took about 39 seconds for 19 frames over five seconds and withheld names. Neither timing predicts full GPU throughput.

The GPU was initially at 97% utilization with FC 27 active. The game guard was verified. No full GPU benchmark or model retraining was performed. Next, run the same fixed input on an idle GPU, compare batch sizes and precision against a fixed accuracy baseline, record peak VRAM and per-stage latency, then test sustained queue drain with game pause and resume. Keep league-wide publication disabled for pilot outputs until the plan's quality gates pass.

The [pre-change snapshot](backups/baseline-20261212-011027/snapshot.json) accompanies runtime.zip and studio.sqlite in the same folder. For recovery, stop Studio and its workers, preserve the current database and sidecars, and restore into a separate directory first. Verify archive hashes and database integrity before switching over. Replacing the live database would discard newer syncs and the corrected source binding.

Deployed executable SHA-256 `AFA7CC350F012B392C345A5DF37C68D7767D390EDAA7E120D597717B3618F584`.

