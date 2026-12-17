# Recovering anonymous positions from the broadcast camera

[Interactive comparison](validation/alternate-radar.html) · [Display counts](validation/alternate-radar.json) · [Source at 08:20](https://www.twitch.tv/videos/2955082351?t=500s)

## What changes in the viewer

At 08:20 the radar was faint and the player detector could still see the shirts in the box. Toggle **Diamonds** in the comparison to isolate camera estimates. The camera fit used nine disc-side anchors. Of seven proposed opposite-side positions, six passed the adjacent-frame motion check. Two corresponded to clearly visible triangle detections. No view of a player's name was needed.

Cyan diamonds have no player ID. The viewer can move smoothly between two unambiguous nearby observations from different sources. Fading a mark when support ends is a drawing decision. The replay never carries the mark through a camera cut. At crowded crossings it can show separate observations while leaving identity open. No actions, club profiles or ratings use this experimental layer.

## Calibration without player names

1. Verify the source, offset and sampling frequency. On fixture 1656073 all 6,320 paired samples had equal four-value radar landmark signatures. These are consistency checks and may repeat. The integrated comparison uses the exact same frame for both sensors.
2. Run the existing 960 × 540 player detector and group shirt and shorts colours into two anonymous clusters. Use a minimum body confidence of 0.60 and kit confidence of 0.62. Screen out outlier kits. Team order in the fixture does not determine cluster order.
3. Rectify the foot locations using the previous camera prior. For each candidate zoom, vote on the horizontal and vertical displacement from all feet to all red discs. Use one-to-one assignment and refine zoom after removing distant points. Reject narrow, inconsistent or competing solutions. Use samples from the first 500 seconds to select the cluster and estimate shared perspective. The winning kit had 172 fits with at least seven anchors. The other had none.
4. Require six or more matching discs in each accepted frame, mean alignment error at most 1.45 radar pixels and a nearby anchor. Project the opposite cluster into the radar. Its triangles are withheld from the fit. Require mutually distinct motion neighbours before and after the sample, reject sharp changes of direction inconsistent with the short window and split at boundaries.
5. Give existing radar observations priority. Reject additions close to another player or exceeding eleven. This cannot recover every player when the camera is zoomed in or both sensors fail. Crowd occlusion, kit confusion, goalkeeper colours, tight marking and perspective changes remain risks.

## Evaluation on WOLFREAL SPORTEC against PIRATE ESPORT

This is a development fixture with incomplete VPG lineups. The time split tests camera geometry on later samples from the same recording. The detector was developed with this recording, so this is not an independent fixture benchmark. All references below are detector positions. They cannot establish personal identity or replace manually labelled tracking data.

| Later samples with clear radar | Within three pixels | Median error among matches |
|---|---:|---:|
| At least eight triangle detections | 3,220 / 3,812 | 1.14 px |
| At least ten | 1,096 / 1,174 | 1.11 px |
| All eleven | 229 / 233 | 1.17 px |

To simulate local radar failure, hide five markers at one edge of the detected formation, varying the side and axis. Compare the same 117 samples against a two-second timing error within unbroken play. Of 585 hidden detections, the aligned camera replaced 388 within tolerance out of 448 additions. With the wrong timing only 14 of 320 additions matched. The remaining 60 aligned guesses did not match a hidden position within tolerance. The sample requires a functioning detector and cannot establish the same performance under actual fade.

Across 4,572 live samples, the camera contributed 12,069 additional estimates in 2,516 samples. At least eight markers appeared on each side in 2,178 samples compared with 1,066 using the radar display alone. All 22 appeared in 210 samples compared with 35. These are **display counts**. Only 27 samples had all 22 underlying short radar tracks. No estimate appeared in the 18-sample replay check. Chrome checked the sum of marker opacity at the midpoint of 12,638 team transitions. That test catches missing or duplicate drawing weight, not whether a marker followed the correct person.

## Reproduction

Run `siege_ai_v2.check_camera_pairs` after the [registered radar comparison](HUD_ALIGNMENT.md), followed by `siege_ai_v2.check_anonymous_projection` and `siege_ai_v2.hud_review`. The latter two run from numerical observations. `siege_ai_v2.check_partial_fixture --compare` runs the separate production-style compression test. The additional comparison object in `camera_screen.screen` is optional and receives no roster. Its output is isolated from the evidence that drives the automatic queue.


## Same-frame pipeline check

[Pipeline evidence](validation/compressed-1656073/comparison.json) uses the normal compressed frame store, live mask, camera model and kit classification with the optional comparison attached. On the RTX 4070 Ti the run took 100.81 seconds including 42.38 seconds to stream and check the recording. It is a single timing sample with no claim about the full analysis queue. The comparison produced 18,704 camera estimates in 2,738 samples. At least ten triangle detections were available on 184 later samples with 1,191 of 1,261 projected positions matching. In the corresponding dropout test, 419 of 474 additions matched 655 hidden targets. The shifted control matched 15 of 335. Compression changes the evaluation cohort, so the two sets of percentages are not a head-to-head accuracy test.

The saved camera control, ball, contacts and lineup control JSON all matched the preceding anonymous run exactly after parsing. The comparison produced zero positions in the replay check. The reader releases its temporary frame store at exit.


## Second broadcaster and perspective correction

[ACG PCS against DP ESPORT replay](validation/perspective-review.html) · [Raw comparison](validation/perspective-transfer.json) · [Compressed run](validation/slanted-1653934/summary.json)

The two local source halves are from VPG fixture 1653934. The time display concatenates the two files, with the second starting at 08:00. In the first half at 06:10 the far edge of the radar is about 185 pixels wide and the near edge about 243 at 720p. In the second half at 03:30 and 03:37 the goal area is crowded with overlapping discs and triangular markers. Checks used these source crops and frame-by-frame computation across 5,838 samples. These are selected visual checks.

The screening comparison probes up to 64 live frames for the paired sloping edges. Repeated contrast along both edges selects the perspective reader. Otherwise it checks the standard and compact goal layouts. For perspective, a 256-pixel-wide region preserves the near corners. The model reads undistorted icons before the inverse perspective transform maps their centres to the flat reference. The reader learns the dominant disc colour from strong detections during calibration. Lower-scoring candidates must have the same local colour contrast, consistent motion on both sides and no ambiguous neighbour. They enter only the anonymous association mask. Original numeric scores remain available.

| Raw paired trial | Camera positions | Samples with supported camera positions | Manually visible disc centres matched |
|---|---:|---:|---:|
| Assume flat radar | 3,405 | 419 | 26 / 30 |
| Correct perspective | 5,287 | 665 | 26 / 30 |
| Add colour and motion support | 13,441 | 1,746 | 30 / 30 |

The HUD geometry was developed on this fixture. The camera fit used the first half. Later samples with eight or more strong triangles showed 1,136 of 1,564 camera projections within three pixels of a triangle. Only 12 samples met the stricter dropout comparison criteria. Of 60 hidden detections, 36 matched 53 camera additions. A two-second shift matched one of 34. This is too little evidence for reliable personal attribution. The raw comparison applies a known layout to the live mask, while the pipeline also checks edge contrast over time.

On the replay, 832 of 5,526 live samples showed eight or more markers per side before camera estimates and 1,885 afterwards. All 22 appeared in 155 samples after adding the camera. The **Camera recovery** bookmark selects the two seconds with the most additions. It is intentionally an example of maximum coverage. Toggle diamonds to inspect the difference.

The automatic comparison selected the perspective reader for ACG–DP and the standard/compact reader for WOLFREAL–PIRATE. Running the two jobs with overlap took 112.82 and 112.58 seconds respectively. The compressed ACG–DP path produced 14,540 estimated positions in 1,929 samples. The first integrated run used the midpoint of the sample count, which included 39 samples of the second video. The worker now stops calibration at the first period boundary if it occurs earlier. The [strict rerun](validation/slanted-1653934/summary.json) stopped at sample 2,880, took 98.87 seconds and produced the same counts. In 235 second-half samples with at least eight detected triangles, 1,253 of 1,680 projected positions matched within three pixels. WOLFREAL–PIRATE produced the same counts as the earlier 100.81 second standalone test and all four control records still matched. These are diagnostics, outside the default queue.

Run `siege_ai_v2.check_perspective` for direct paired detection, `siege_ai_v2.check_perspective_transfer` for the numeric comparison and browser review, and `siege_ai_v2.check_slanted_pipeline` for the compressed screening pass. Both readers use the same local model. A different overlay scale, moving HUD or unseen layout remains unverified.

