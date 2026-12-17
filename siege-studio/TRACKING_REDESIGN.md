# Continuous 11v11 tracking

[Comparative research, GPU experiments and replay](TRACKING_RESEARCH.md) records the first implementation and where it failed.

## Decision

Maintain a persistent match timeline for 22 player slots and a separate ball. Resolve a player's trajectory from multiple seconds of evidence in both directions. Keep slot existence, estimated position, identity and evidence for an action separate. A missing measurement should change uncertainty immediately. The visible player should disappear only when there is no longer a defensible estimate of location.

## What fails today

[Continuity audit](validation/continuity-audit.json) on [ATLANTICO CF vs Siege](https://www.twitch.tv/videos/2954983023?t=4970s), fixture 1658021. The repeated 720p crop scan matched every one of the 38,962 accepted Siege marker coordinates at the same sample and colour. At 6 Hz, 4,641 samples were flagged live. The raw timeline contained 76.3% of the possible Siege marker positions. This is coverage relative to 11 slots, with no identity check. Both sides had no radar tracks together in 138 live samples. The opposing team fragmented into 1,070 local track IDs. Some breaks are legitimate, for example between periods.

A short interruption here is one to three consecutive missing samples bounded by sightings of the same symbol in continuous live play. It measures the input to the standalone renderer, excluding extra camera overlays, fades and selection behaviour. This is distinct from the native viewer's same-ID test. Full detection exports offer different populations and the percentages cannot be interchanged.

| Role | Observed samples | Short gaps before fills | Saved motion | Revised motion | Experimental best case |
|---|---:|---:|---:|---:|---:|
| GK | 3994 | 238 | 123 | 83 | 65 |
| LB | 3992 | 193 | 54 | 41 | 17 |
| LCB | 3880 | 256 | 167 | 108 | 73 |
| RCB | 2365 | 281 | 192 | 163 | 126 |
| RB | 2546 | 376 | 272 | 248 | 195 |
| LDM | 3848 | 273 | 115 | 94 | 60 |
| RDM | 3505 | 342 | 235 | 171 | 119 |
| LM | 4050 | 215 | 46 | 37 | 27 |
| CAM | 2557 | 347 | 279 | 247 | 194 |
| RM | 4214 | 138 | 38 | 19 | 11 |
| ST | 4011 | 229 | 69 | 46 | 22 |
| Total | 38962 | 2888 | 1590 | 1257 | 909 |

For the RCB, 1,322 missing samples had no usable brown peak over the detector's output floor. Another 445 had only weak candidates and 509 had a candidate rejected by later filters. A candidate may be the wrong player or background. In a [faded passage](https://www.twitch.tv/videos/2954983023?t=5120s), contrast enhancement recovered some peaks and produced others in unrelated locations. Blindly accepting them risks false movement. The experimental column counts all proposed recoveries before conflict resolution and is deliberately optimistic. It still leaves 270 of 274 gaps longer than one second.

The [masked replay check](validation/colour-motion.json) excluded known radar observations before estimation. Accepted weak-flank estimates had 95th percentile error of 0.87, 0.93 and 1.00 nominal pitch metres over one, two and three missing samples respectively. The reference is the same radar. Naturally hidden players are harder and manual identity validation is still required.

## Delivery sequence

### 1. Capture the information the tracker currently discards

Instrument classic_radar.Scanner and hls_streamer. Preserve the 720p source radar before preview resizing, presentation time, HUD bounds, visibility, camera cut and live segment. Use one decoder. Start with a 12 Hz radar branch and keep the expensive main camera pass at its current rate. Benchmark 6, 12 and 15 Hz. Process a 224 by 128 region in small GPU batches. Save sparse observations with several class probabilities per spatial maximum, a separate shape probability, registration residual and source timestamp. Discard raw crops after processing. Do not retain full-resolution probability maps per match.

Learn a match-specific palette from separated high-quality markers, covering faded and opaque HUD states. Estimate background from the local pitch and temporal neighbours. Train the small local detector to predict a marker centre independently of its colour. A brown marker mistaken for orange should still be a player candidate. Keep circle and triangle layouts separate. Include adverse examples from both halves, menus, pitch lines, indicator overlap and camera changes. For loss of the whole HUD, reacquire the radar rectangle and time alignment before associating players. A missing HUD is a common outage.

### 2. Solve positions jointly

Introduce a timestamped observation store and a shared trajectory builder between lineup_tracking and radar_world. Normalize positions to a fixed pitch coordinate system. Preserve the source transform, period and direction. Initialize an active slot per participating player with a stable opaque ID. Use the actual VPG appearance record, lobby and opening shape as priors. Keep names unresolved where evidence does not distinguish candidates. Track dismissals, disconnects, changes in human control and formation switches separately. Do not assume eleven visible bodies or that the RCB must remain right of the LCB.

Use high-quality observations first. For the remaining players, use weaker peaks only inside a motion gate. This adapts the association principle in [ByteTrack](https://arxiv.org/abs/2110.06864). Minimize a calibrated cost over displacement, velocity, marker shape, colour likelihood, camera agreement and missing observations. Enforce one observation per slot and one slot per observation for each sensor. Include an explicit missed-observation option. For overlapping markers, preserve both trajectories and treat the composite as ambiguous. Do not assign a single shared centre to both players.

Use a fast linear assignment for isolated candidates. For connected groups of competing candidates, keep several alternative paths over a rolling eight-second window with overlap. Compare forward and backward solutions and resolve crossings using later separation. Revisit uncertain boundaries after the whole half is available. If two assignments remain plausible, expose anonymous positions and withhold the names. The identical opponent symbols make continuity and separation evidence especially important. A player's normal role must never force an assignment through a rotation.

### 3. Recover genuinely missing evidence

For disputed windows, project visible main-camera feet and overhead markers through the time-matched pitch transform. Use landmark and cross-view errors to estimate uncertainty. Reject poor calibration, cuts, replays and duplicates. When the main view is panning, compensate camera motion before testing physical reachability. If the detector misses a marker in a predicted region, revisit the original small crop at higher temporal resolution, compare optical flow and template evidence in both directions and require agreement with the next reliable observation. Use alternate linked POVs where available, synchronized by clock and shared motion. Cache the cheap pass and run expensive refinement only on unresolved intervals.

Fit a forward/backward smoother with changing velocity and uncertainty inside each continuous segment. Compare straight, turning and stopping predictions on held-out gaps. Permit interpolation only within validated uncertainty limits for the gap length and local crowding. Never bridge a known cut with a smooth run. Avoid a sudden jump when the first returning detection is a poor match. Re-solve that interval with later evidence. For an unresolved long outage, retain the slot, last seen time and an explicit unknown interval. No frozen ghosts.

### 4. Use one trajectory in both viewers and all analysis

Persist a versioned trajectory artifact keyed by match, VOD, sample times, source revision and model hashes. Each slot contains timestamp, position or unknown, velocity, position uncertainty, evidence flags, identity hypothesis and ambiguity. Record source references for every promoted observation. Export a state per second plus compact knots for smooth playback. Preserve original observations and all decisions linked to their original evidence. Never silently remap an existing review to a different person.

Replace independent gap logic in playback.rs and lineup.html with a shared precomputed timeline, sampled at the display refresh rate. Use continuous opacity for reliable and bounded estimated positions, with subtle estimate styling and an uncertainty toggle. Preserve selection when a player becomes unresolved. Show the source evidence, gap cause and time since last seen in the inspector. Use a single status for lost HUD. Maintain a raw comparison. Live work can show provisional positions with a small delay. Final results use later evidence.

Provide the action engine with actual supporting observations separately. A trajectory may support a movement estimate with uncertainty. A possession win, pass, missed interception or tactical blame needs independently supported actor, ball and context evidence. No automated attribution from a smooth line.

### 5. Test against the failure users see

- Freeze the three most affected roles and all other slots as regression fixtures. Sample both halves and both teams, including movement far from the ball, full-speed changes of direction, similar colours and long overlaps. Split evaluation by broadcaster and fixture. Do not tune against the final test matches.
- Label continuous short passages manually with marker centres, correct identity where knowable, camera cuts and genuine invisibility. Use separate counts for known and anonymous players. Test missing intervals by removing the observations from all input stages before solving. Report errors against human labels and withheld detector readings separately.
- Measure position error by gap duration, worst-role coverage, false visible positions, identity switches, fragmentation, [HOTA detection and association components](https://arxiv.org/abs/2009.07736), unresolved time and false player credit. Log the actual rendered positions and opacity at 30 and 60 Hz in both viewers. Count interrupted tracks during visible play and any position jumps on reacquisition. Inspect video side by side at normal speed and half speed.
- Proposed initial release gates on annotated, observable play are a 95% reduction in short interruptions versus saved motion, no repeated flicker in the reviewed passages, no increase in identity switches, no wrong named credit in the acceptance clips, zero invented touches, and no movement through cuts. Require per-role results and confidence intervals. These targets are proposals, not measured outcomes.
- Benchmark wall time, queue throughput, GPU memory, CPU time and retained bytes on the local RTX 4070 Ti. Respect game pause and resume, current memory limits and worker leases. Compare against identical source windows. Keep the new path in parallel evaluation until both speed and quality pass. Backfill saved reviews through a versioned sidecar, leaving original evidence, names and corrections recoverable.

## Reproduction

Run `python -X utf8 -m siege_ai_v2.check_radar_recovery` while the archive is available, then `python -X utf8 -m siege_ai_v2.check_continuity`. The first step streams the public recording and saves numeric radar peaks only. The second runs offline against the installed fixture. The separate `check_colour_motion` module tests held-out samples. The experimental path in `radar_recovery.py` is diagnostic only and is excluded from production scoring.
