# Siege Studio session handoff · 13 December 2026

The user cleared the previous implementation goal. This file records the state for a future session. Wait for the user's direction to resume. The last validation process (91724) finished with exit code 0. No outstanding command session. The last experiment **failed the identity check** despite the successful process exit. It is not deployed.

## Product and priorities

Build a free, local Windows scouting system for competitive EA FC 27 Clubs **11v11**. Automatically sync every tracked VPG league, resolve Twitch archives from participants, follow background jobs live, support manual review and produce timestamped, auditable player and club profiles. The user wants an automated eye test. Preserve the lead-up to each turnover, who caused the loss, who created pressure, who collected the ball, emergency cover, off-ball options, runs, defensive shape, role changes, patterns and independent ratings. Calibrate tactics on actual competitive Clubs footage. Avoid assigning intent or blame from proximity.

The highest immediate quality problem is players repeatedly disappearing, particularly RCB. Aim for continuous positions for 22 players and the ball, with bounded interpolation and separate states for measured, estimated and unknown. Never infer identity from a shirt position alone. Start from the actual fixture lineup and pre-match lobby, join by VPG user ID, allow missing EA IDs, conflicts and anonymous tracks. A plausible replay estimate must never silently become a touch, distance statistic or grade.

The user values visible product progress, independent technical judgment and proactive review. Show outcomes on actual fixtures. Avoid long loops of one-off fixes. Compare the same live frames across versions, check both desktop and browser, and explain what remains unknown. Review continuous source passages when possible. Sampled images, synthetic masks and decoding alone do not constitute a full-match human review.

## Where to start

Workspace root is `C:\Users\taxen\Documents\FC 27 RESEARCH`. Run commands there. Desktop code is in `siege-studio/src` (Rust and Slint). Python worker is its sibling `siege_ai_v2`. Relative links below are from this file.

1. [Product plan and release gates](PRODUCT_PLAN.md) lines 408–416 define R0 through R8. [Technical plan](TECHNICAL_PLAN.md), [engine plan](ANALYSIS_ENGINE_PLAN.md) and [implementation record](IMPLEMENTATION.md) provide context. Do not treat the plans as completed features. R2 replay is still open, R3 possession and R4 tactical features are partial. Earlier gates also need verification. R5–R8 scouting, squad decisions, ratings and unattended rollout have no demonstrated end-to-end sign-off.
2. [Research](TRACKING_RESEARCH.md), [tracking redesign](TRACKING_REDESIGN.md), [continuity](TRACK_CONTINUITY.md), [paired pitch](PAIRED_PITCH.md), [extended motion](EXTENDED_MOTION.md). Distinguish camera coverage, radar coverage, correct identity and rendered visibility.
3. [Latest Siege viewer](validation/peak-review.html), [paired view](validation/pair-review.html), [Noir replay](validation/extended-noir.html), [Mindset replay](validation/extended-mindset.html). These local validation pages are distinct from the installed native app. The extended pages predate the experimental assignment solver.
4. [Runner and cover review](RUNNER_REVIEW.md), [anonymous runs](ANONYMOUS_RUNS.md), [possession example](COLLECTION_TRACE.md), [ball tracking](FLIGHT_RADAR.md), [selected player](STAR_IDENTITY.md). These are review features and investigations. Reliable automatic attribution across matches remains open.

## Current installed state

- RTX 4070 Ti, 12,282 MiB reported. Previous unrestricted eight-hour GPU window has expired. Respect gaming and worker guards. Avoid overlapping heavy jobs. Existing local numeric fixtures suffice for the next diagnosis.
- Installed `dist/siege-studio.exe` SHA256 `A927E6D5147DEBE63C06C41BE8F6F98C96454F45865B2C331562652315C09A13`.
- `dist/playback-cache/auto_1658021_atlantico_cf_vs_siege_at_4970.json` SHA256 `F6D8558A4BE3D98D68FBA5521EE111939FC9AF588A8EF75527CF5AF5D22A9A5E`. Previous cache in `backups/peak-20261213T122016988Z/`. The latest migration added only the validated RCB path from 709 to 732, with 22 interior samples. Rust test colour_peak_audit checked original positions, capacity and opacity at five fractions of each interval. No executable change for that migration.
- Protect `dist/data/vpg_intelligence.sqlite`, original `dist/runs`, user notes, weights and previous evidence. Use a copy for experiments. New validation runs need distinct output folders. Several older check scripts reuse paths. Check the target before rerunning. Preserve provenance and use local in-memory source decoding where possible.

## Two separate tracking pipelines

**Roster-linked classic radar.** [Pipeline](../siege_ai_v2/pipeline.py), [paired replay](../siege_ai_v2/desktop_motion.py), [report](../siege_ai_v2/lineup_report.py), [browser](../siege_ai_v2/lineup.html), [native playback](src/playback.rs). The latest work retained six candidate peaks per colour before cross-class suppression. A nearby opponent triangle had suppressed a brown RCB disc. [Peak extraction](../siege_ai_v2/colour_peaks.py) and [path validation](../siege_ai_v2/colour_paths.py) check bounded motion, competing teammates, camera conflicts and staggered temporal readings. These readings share source footage. Keep analysis_eligible false.

- [Atlântico vs Siege source](https://www.twitch.tv/videos/2954983023?t=4970s), fixture 1658021. [Worker result](validation/colour-peak-worker-20261213T121549Z.json) processed 900 seconds at 6 Hz in 152.96 seconds, 1,148 MiB Torch reserved. REVIEW, no player stats or club motifs published. This one timing does not establish league-wide throughput.
- [Before](validation/edge-visibility.json) and [after](validation/peak-visibility.json) on the same 4,767 live samples. All 11 teammates visible rose from 2,965 to 3,004 (63.0%, includes estimates). Missing role samples fell from 3,799 to 3,756. RCB went from 522 missing across 60 gaps to 500 across 59. Browser additions were RCB 22, LM 15, LDM 3, RDM 3. No claim of 22-player or ball completeness. [Mask trial](validation/colour-peak-mask.json) includes a 9.222 m discrepancy near sample 4112. Inspect the original around 5655 seconds for a possible incorrect anchor before changing it.

**Anonymous triangle and disc radar.** [Single-feed reader](../siege_ai_v2/solo_radar.py), [current production links](../siege_ai_v2/fragment_motion.py), [peer evidence](../siege_ai_v2/peer_motion.py), [desktop export](../siege_ai_v2/anonymous_preview.py). The report still imports fragment_motion.join. Opposing broadcasts can validate spatial presence but do not establish a name. See [paired broadcasts](PAIRED_BROADCASTS.md) and [automatic views](AUTOMATIC_VIEWS.md).

- Noir Nexo vs ACG Prolific 1664581, [primary](https://www.twitch.tv/videos/2953157619?t=1480s), [opposing](https://www.twitch.tv/videos/2953135352?t=2928s). HUD tags and VPG tags differ. Keep identity gates. Additional fixtures include [Mindset 1654168](https://www.twitch.tv/videos/2952239231?t=4967s) and [Villarreal 1654206](https://www.twitch.tv/videos/2954983539?t=3043s) with reversed marker shapes.

## Last experiment and next decision

[Experimental path cover](../siege_ai_v2/path_cover.py) uses SciPy assignment across competing time-ordered track fragments with an unmatched option. Re-solving without each selected edge measures the cost of the best alternative. The first standalone version made four wrong exits on Noir masks. The current version reserves conservative links first, then proposes additional links up to three missing samples, with a 2.4 minimum margin. This is a partial association experiment for anonymous fragments. It is not a full joint reconstruction of all players and the ball.

[Evaluation](../siege_ai_v2/check_path_cover.py) uses the solver argument added to [mask harness](../siege_ai_v2/check_fragment_motion.py). [Final numeric results](validation/path-cover-test.json) are compared to [baseline](validation/extended-evaluation.json). Noir added 59 positions in 44 links. Of 44 positions with sufficient opposing detections, only 28 had a marker within 1.6 nominal metres. Mindset added 58 positions in 44 links without peer verification. Processing took about 0.24 and 0.27 seconds respectively for association alone.

**Do not promote this solver yet.** Mindset phase 12 single-player masking produced two wrong exits at the same source passage. Hide five or six samples at index 4746 on side 0, original key 1852. The solver joined end 4745 to a different return at 4747 with margins 2.802 and 2.674. The expected return was 4751 or 4752. The first hidden position was [73,82] and the estimate [70.938,79.188]. Inspect [the source around 5758 s](https://www.twitch.tv/videos/2952239231?t=5758s). This is a synthetic occlusion on real tracks, not proof the original player disappeared in the video. The test scripts currently print errors and still exit successfully.

If the user resumes implementation, first preserve this as a failing regression and make the evaluation fail on wrong exits. Inspect all alternative returns including those outside the proposed short gap. Test competing endpoint velocities, shared colour evidence and assignment stability when neighbouring observations disappear. Avoid hardcoding time, key or a higher margin to pass one example. Check unseen passages and an independent broadcast before integration. Keep an explicit unknown option. Compare identity switches, positions retained, visible gaps, error tails and runtime with the previous solver. Then check browser and native handoffs and carry uncertainty into possession and tactical evidence. The broader open problem is joint, persistent reconstruction rather than a growing chain of special cases.

## Reproduction from workspace root in PowerShell

```powershell
Set-Location 'C:\Users\taxen\Documents\FC 27 RESEARCH'
python -X utf8 -m unittest siege_ai_v2.test_colour_paths siege_ai_v2.test_fragment_motion
python -X utf8 -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture
```

[608 Python tests](validation/test-colour-peak-python.txt) and [45 Rust tests](validation/peak-installed.txt) passed before the experimental path-cover changes. The 188-job queue test simulated SQLite work only. Run the suites again after changes. Local archive tests require the preserved validation inputs.

```powershell
# Replays numeric fixtures. Writes validation/path-cover-test.json.
python -X utf8 -m siege_ai_v2.check_path_cover
# Inspect wrong_exit in trials for each fixture even after exit code 0.
python -c "import json; d=json.load(open('siege-studio/validation/path-cover-test.json')); print([(k,p,v['after'].get('wrong_exit',0)) for k,r in d.items() for p,v in r['trials'].items()])"
# Headless Chrome. Writes the peak visibility report and coverage screenshot.
python -X utf8 -m siege_ai_v2.check_render_visibility peak
```

[Worker check](../siege_ai_v2/check_live_worker.py) uses an isolated SQLite copy. [Saved cache validation](../siege_ai_v2/check_colour_peak_worker.py) reads the old reference and writes staging files under validation. Neither the new session nor the checks should assume that a previous Twitch archive is still available. Keep existing numeric evidence and record any source limitations.

