# Live VPG replay and queue validation

[Updated player evidence](PLAYER_EVIDENCE.md) supersedes the earlier lobby, layout and timing figures below. The newer reports use scrolling nameplates and linked gaming handles. The baseline queue and retry tests remain documented here.

12 December 2026 · [Open the interactive fast review](validation/live-lineup.html) · [Review the full detector with movement comparisons](validation/full-lineup.html) · [Original worker report](validation/live-worker/auto_1658021_atlantico_cf_vs_siege_at_4970/lineup.html) · [Implementation status](IMPLEMENTATION.md)

**Decision** — Keep player credit and tactical ratings off for this fixture. The full worker returned REVIEW. The test used the real public match with a copy of the Studio database and a separate output directory. It left the live queue, ratings and match files untouched.

## What to inspect

1. Open the fast review and select LM or RDM. The selected role shows the observed segments and gaps. Filter examples by direction or by the team seen near the ball. Use **Check footage** to compare against the original.
2. In **Movement around a possible turnover**, select a time and replay the team or one position. At [1h26m30s](https://www.twitch.tv/videos/2954983023?t=1h26m26s), for example, five colours have usable paths. The provisional ST, LM, RM and LB markers were already moving back in the second before the proposed change. Calling the first player to arrive the cause of the turnover would go beyond these measurements.
3. Under **Possible touches by position**, open the original video at the linked timestamp. Repeated camera markers without radar support have a separate list and no player credit.

## Identity and evidence

The [match-specific lineup and lobby readings](validation/lobby-1658021.json) supplied 22 VPG participants and 11 visible Siege positions. Three usernames matched repeatedly, five have possible lobby matches and two more have only a unique fixture role. RM remains unresolved. The lobby is read before [kickoff](https://www.twitch.tv/videos/2954983023?t=1h23m06s). The match roster determines the names and stable IDs. Live EA nameplates are unnecessary for these colour tracks.

A lobby name and the marker attached to its position have different uncertainties. The RDM name matched repeatedly but the opening colour was weak. A colour can return after a gap without proving uninterrupted identity. Opposing triangles are anonymous after a break. The separate world tracker verified zero named tracks. Its per-player statistical output remains empty.

The first-pass pipeline [saved 325 overhead marker readings](validation/live-screen.json). Its original five proposed links included conflicts between the marker and the radar ball. The [revised replay](validation/marker-replay.json) rejects distant balls, changes of segment and cuts. It accepts repeated direct sightings or short occlusions supported by the same colour within 0.52 seconds. It keeps seven possible role links and 29 camera-only clips. Original footage crops were spot-checked at all seven links. These checks do not establish control or a full-match identity accuracy rate.

The movement review found 502 non-overlapping two-second examples across colours. Windows can overlap between different players. Each requires at least 80% of samples on one segment and four other markers for comparison. In 450 examples a repeatedly visible goalkeeper set the direction, including the switch of ends. Forward or back requires 8% of pitch length. The extra movement filters require six percentage points beyond the median shift. Width changes require 10% of pitch width. Contact filters require repeated, unopposed team readings within the example. They cannot establish possession. These are selection rules, not rates per match.

Twelve of the 24 fast-pass control changes have four or more continuous marker paths at the start, centre and end of a two-second window. Each path needs at least 80% coverage, no cut, no conflicting transition within one second and no gap over 0.36 seconds. Comparisons use radar pitch percentages. The original source has to establish intent and timing.

## Timing on the RTX 4070 Ti

Both queue tests used fixture 1658021, ATLANTICO CF 0–1 Siege, [Twitch archive 2954983023](https://www.twitch.tv/videos/2954983023?t=1h22m50s). They sampled 900 seconds across both halves at 6 Hz, including the lead-in. Of 5,400 samples, 4,641 were classified as live. The scoreboard showed ATL and SG, all nine time bins and a closing 0–1. Sampling does not constitute continuous manual review.

| Test | Wall time including acquisition | Result |
|---|---:|---|
| [Fast pass](validation/screen-before-handles.json) | 115.42 s | 3,288 ball sightings, 964 possible contact samples, 24 proposed team changes. A second dispatch found no duplicate work. |
| [Full worker before checkpointing](validation/worker-before-cache.json) | 483.76 s | 82,934 player detections, 1,005 possible contact samples, 29 proposed changes, eight role-linked windows and 35 camera-only clips. |
| [Full worker with checkpointing](validation/worker-before-handles.json) | 482.81 s | Same review decision and eight role-linked windows. All 5,400 samples checkpointed in 5,380,349 compressed bytes and cleared at publication. |
| [Local ACG PCS vs DP ESPORT](validation/gpu-auto-kit.json) | 84.44 s from disk | Both halves, 5,838 samples, 20 proposals. Four labelled regains matched within one second on the development fixture. |

The full worker found at least five players per side simultaneously in only 25.4% of live samples. The minimum is 40%. The control check also failed. The run indexed zero player stats and zero club motifs. The fast model and full detector differ in their player boxes, so their proposed contacts differ even with the same ball model. Neither set is ground truth. These timings do not establish daily capacity.

[Comparing the two detectors](validation/detector-comparison.json) on the same roster, radar timeline and source produced 20 one-to-one matches of a proposed change to the same team within one second. Five possible role contacts agreed on colour within half a second. The full detector yielded 20 usable movement comparisons around 29 changes. This measures agreement, not accuracy. The full replay was regenerated from stored observations after the display update.

The [kit test](validation/kit-checks.json) compared scoreboard strips with observed shirt colours on four opening excerpts. The lighter side agreed in all four. Three came from the same broadcaster. The Mxtion fixture uses the generic VPG tag and needs independent fixture evidence. A tag alone cannot identify it. The fast path can now orient kits automatically when there is a clear two-way margin. The full worker withholds publication on a polarity conflict.

## Queue behaviour and recovery

The normal desktop worker invokes process-next. Its Python code now claims a match inside a SQLite writer transaction, refreshes the 45-minute lease and checks its token, fixture, source and participants again at publication. Skipping and requeueing revoke ownership. Pending runs live under a private token. The worker installs completed reports under the writer lock and keeps the previous revision. A caught commit error restores the prior directory. A machine crash between filesystem renames and SQLite commit still needs reconciliation. Only the development store has a full forced-crash recovery test.

The optional screen-next command processes a bound, unscreened window into a separate review folder. It leaves the full job eligible. The native background loop still defaults to the full worker. Enabling both automatically would duplicate work until stage sharing and accuracy are validated.

The [scheduler test](validation/dispatch-check.json) exercised 188 distinct decisions on a copy of the real inventory and on a synthetic 1,000-match backlog. All ten leagues appeared. Older fixtures used about 15% of simulated service time. Manual requests have priority. Ordinary jobs rotate by recorded service time within a priority class. These were scheduling decisions with simulated durations, not 188 video analyses.

The worker now checkpoints raw camera detections, ball peaks and icon coordinates in 120-sample groups. A retry verifies compressed-frame hashes, live masks, source, offset, batch size, device, model files, relevant code and software versions. [An interrupted GPU test](validation/camera-resume.json) used 25 seconds from each local half, 300 samples with 18 masked out. The retry reused the first 120, then produced identical boxes, peaks and icons including all 4,820 player detections. Inference and checkpoint handling took 9.59 seconds from scratch, 5.37 on retry and 0.012 for complete reuse. These timings exclude acquisition, calibration, tracking and export. Restart still requires the source video. Reports and identities are rebuilt. Completed jobs clear their chunks in the publication transaction. Later claims remove abandoned chunks older than two days.

## Reproduction

From the research workspace, use an idle GPU. These checks write development reports and use temporary copies for queue dispatch. The live checks need access to the original public archive and matching fixture binding. The worker test preserves earlier report revisions. No Twitch video is retained by these checks.

~~~powershell
python -X utf8 -m siege_ai_v2.check_schedule
python -X utf8 -m siege_ai_v2.check_camera_resume
python -X utf8 -m siege_ai_v2.check_kits
python -X utf8 -m siege_ai_v2.camera_screen --auto-kit
python -X utf8 -m siege_ai_v2.check_live_screen
python -X utf8 -m siege_ai_v2.check_live_worker
python -X utf8 -m siege_ai_v2.replay_markers --compare
python -X utf8 -m siege_ai_v2.check_review_ui
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout siege_ai_v2.test_acceleration siege_ai_v2.test_lineup_tracking siege_ai_v2.test_camera siege_ai_v2.test_queue_safety -v
~~~

[Regression log](validation/test-live.txt) · [Full worker measurements](validation/live-worker.json) · [Release gates](TECHNICAL_PLAN.md)

Before general release, label complete independent halves for missed and false changes, inspect identity switches through occlusions and crosses, validate opposing-team continuity, test live source discovery and run a sustained workload. Hold league-wide individual ratings until these checks pass.

