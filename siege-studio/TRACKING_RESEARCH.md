# How Siege should reconstruct a Clubs match

## Decision for the tracking engine

Use the broadcast radar as a fixed-coordinate sensor where the HUD supports it. Use the main camera to confirm visible bodies, resolve overlaps and determine touches. Treat both as imperfect observations. Maintain anonymous spatial tracks even when names are uncertain. The existing radar classifier stays in place. A second model supplies competing hypotheses to an offline path solver. The trials below explain why.

The unit of validation is a continuous passage of a competitive 11v11 game, including spells far from the ball. Professional football studies supply methods and failure modes. They cannot establish FC movement limits, performance thresholds or tactical expectations.

## What other software actually does

| System or research | Evidence | Consequence for Siege |
|---|---|---|
| [ProClubs ONE](https://www.proclubsone.com/) and [TransferPlay](https://transferplay.app/en/about) | Both describe synchronized match histories and individual statistics. Their public descriptions do not establish continuous, verified positions for all players from video. | Use synchronized records for the fixture and actual participants. A match statistic cannot validate who forced a turnover or made an unserved run. |
| [EA FC and FIFA tactical analysis project](https://github.com/anoophundal/ai-tactical-analysis) | The repository describes camera player detection, ByteTrack, kit clustering and homography to render a tactical pitch. The documentation recommends tuning on the target footage. I found no independent VPG 11v11 tracking benchmark there. | Keep camera projection as an independent check. Starting solely from visible camera bodies would discard the off-screen information already available on the Clubs radar. |
| [ETRI minimap tracking study](https://ksp.etri.re.kr/ksp/article/read?id=71152) | The authors use synthetic examples, detections from the game HUD, temporal relationships and explicit occlusion testing on replay data. | This is the closest published analogue to the radar problem. Apply the evaluation design with tiny translucent symbols, two HUD layouts and ambiguous opposing markers. Champion icon accuracies cannot transfer. |
| [Spectral Sight](https://github.com/ryancole/spectral-sight) | This project's own implementation notes describe constant-velocity tracking, accumulating identity over time and restricting assignments to the observed roster. Its self-character assumptions are game specific. | Use a globally constrained roster and evidence accumulated through a segment. Never automatically put the streamer at the centre of a football pitch or equate an indicator with possession. |
| [SoccerNet GSR](https://arxiv.org/abs/2404.11335) and [the 2024 winning approach](https://arxiv.org/abs/2504.06357) | SoccerNet separately annotates calibration and player position, role, team and number. The winning system combines a detector, camera geometry, tracking, orientation, re-identification and jersey recognition. | Store sensor geometry, localization, side and personal identity separately. In Clubs, use repeated lobby and marker evidence in place of assuming readable shirt numbers. Score positions and identity jointly as well as separately. |
| [SkillCorner's tracking data](https://github.com/SkillCorner/opendata) and [product description](https://skillcorner.com/us/sports/soccer) | The data specification distinguishes on-screen detection and extrapolation. The vendor describes deriving movement intelligence from tracking and events. Public information does not specify enough to reproduce its proprietary model. | Preserve explicit provenance on every position, including interpolated and unknown time. Give movement profiles an observation denominator. Never present an extrapolated player as a witnessed ball winner. |
| [TRACAB validation](https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0230179) | The study describes operator corrections and separate tracking quality conditions. Its position error analysis excludes tracking failures. | Report excluded time and identity swaps alongside coordinate error. A low error on successful detections can coexist with severe flickering. A correction UI should remain optional for routine VPG coverage. |

## Algorithms worth adapting

**Detection and identity.** [ByteTrack](https://arxiv.org/abs/2110.06864) uses weak detections to recover established objects. [OC-SORT](https://arxiv.org/abs/2203.14360) uses observations on reacquisition to correct drift accumulated through missing measurements. For our offline setting, look in both directions. Keep a weak peak only if it can belong to a route between credible sightings. Avoid changing the lineup binding just because one colour becomes dominant for a few frames. Use a single occupancy constraint for observations competing across different players.

**Temporal evidence.** [TAPIR](https://arxiv.org/abs/2306.08637) separates point matching from temporal refinement. [CoTracker3](https://arxiv.org/abs/2410.11831) uses pseudo-labels from real footage to address synthetic-to-real transfer. Both are useful designs for a targeted second pass. Dense generic point tracking could follow the scrolling pitch underneath a translucent marker. Test it on ambiguous passages with forward/backward disagreement and a known return point before considering whole-match inference.

**The ball.** [TrackNetV3](https://github.com/qaz812345/TrackNetV3) separates prediction from trajectory repair and leverages background information. Compare a camera-motion-compensated background with the current ball detector. Segment play at touches, cuts and direction changes. A ball can accelerate or deflect far more abruptly than a player. Never reuse the player motion prior for a loose ball. In [broadcast event detection research](https://link.springer.com/article/10.1007/s12283-026-00549-4), player visibility, ball errors and event definitions affect results. Siege must distinguish last secure control, challenge, deflection, recovery and subsequent retention. A causality claim needs evidence beyond proximity.

**Missing data.** [Broadcast visibility research](https://pubmed.ncbi.nlm.nih.gov/40671171/) finds that incomplete visibility affects physical and tactical outputs differently. [Continuous tracking from discrete broadcast data](https://arxiv.org/abs/2311.14642) explores reconstructing team positions from intermittent observations. A plausible team structure can still contain swapped players. Use geometric estimates for shape only after shape validation, never as independent confirmation of a name or decision.

**Evaluation.** [HOTA](https://arxiv.org/abs/2009.07736) separates detection and association performance. Add GS-HOTA-style pitch distance and roster constraints, player-specific outages, missed recoveries, false positive bodies, high-velocity jitter, wrong-side assignments and per-event actor confusion. For replays measure disappearance at display time, including estimated opacity and returning tracks. Count unknowns. Review the worst role even when the average improves.

## What changed after testing these ideas locally

The [original match](https://www.twitch.tv/videos/2954983023?t=4970s) is ATLANTICO CF versus Siege. All numbers below concern this recording. No other club, layout or patch has been certified.

1. **Keep the camera pass separate.** A single decode emitted 5,400 regular camera frames plus 10,800 time-ordered radar crops, reusing the normal crop in each pair. The [capture log](validation/paired-log.txt) reports 40.95 s wall time and 3,474,210 bytes of compact radar evidence. The 38,962 accepted colour coordinates were reproduced exactly. This is a capture experiment, excluding tactical analysis. The early and normal samples are resampled time bins. They do not prove distinct source frames.
2. **More samples alone did not solve colour confusion.** The [three-frame detector](validation/temporal-training.json) trained on 409,600 synthetic triplets with independent marker motion and scrolling grass. The [rate comparison](validation/motion-benchmark.json) found 25, 27 and 23 correct of 44 selected visible marker examples at 6, 12 and 15 Hz respectively. The 12 Hz rate handled the most examples here. The underlying [existing detector](validation/radar-metrics.json) scored 37 with no misplacements. Keep it.
3. **Real footage changed the result.** Adapting to [10,278 separated first-half examples](validation/motion-adapt.json), excluding neighbourhoods of the marked examples, brought the new detector to [36 correct, seven missing and one misplaced](validation/motion-paired-check.json). Position disagreements with existing tracks fell from 2,672 to 721 on the full recording. Of the latter, 422 involved the goalkeeper. Agreement with a teacher is not ground truth. These models share the same source, and the 44 labels are a development check.
4. **Use competing paths.** Retain colour alternatives and marker-type evidence. Combine the two staggered streams in a time-ordered graph. Keep different incoming velocities until later observations constrain the next turn. Reject ambiguous alternatives that remain physically reachable, reject conflicting players jointly, stop at cuts and hold out identity. The paired streams have correlated errors. The nominal graph clock is 24 ticks per second, with no claim of 24 independent observations per second.
5. **Current trial.** The [research replay](validation/trajectory-review.html) reduced bounded half-second-or-shorter interruptions across the eleven Siege colours from 1,590 in saved motion to 198. RCB went from 192 to 22, RB from 272 to 37 and CAM from 279 to 18. This counts gaps in the marker timelines. The [browser checks](validation/trajectory-trial.json) also probed 25,165 intermediate positions across accepted windows, including 144 joins between local fragments. Neither statistic proves the name stayed correct.

### Second-half withheld-position test

The [stress test](validation/trajectory-accuracy.json) hid the normal six-Hz sensor readings between anchors in selected second-half windows. The auxiliary streams could still see the passage. This tests redundancy when a detector fails. It does not simulate a completely missing HUD. Different gap lengths can cover overlapping footage.

| Hidden samples | Attempts | Paths accepted | 95th percentile discrepancy vs withheld markers | Straight line on same windows |
|---|---:|---:|---:|---:|
| 1 | 7993 | 7992 | 0.84 m | 0.84 m |
| 3 | 4251 | 4245 | 0.97 m | 1.08 m |
| 6 | 2447 | 2444 | 0.97 m | 1.79 m |
| 12 | 1348 | 1345 | 0.96 m | 3.73 m |
| 24 | 701 | 695 | 0.96 m | 7.72 m |
| 42 | 378 | 370 | 0.96 m | 13.54 m |

These are nominal pitch metres, conditional on the original high-score references and the accepted windows. A straight midpoint was more accurate at one missing sample, so the trial uses it for that case. The largest disagreement was 7.15 m around [VOD 1:32:02](https://www.twitch.tv/videos/2954983023?t=5522s). The original purple marker briefly shifted to a competing position. The new comparison flags 40 frames with contradictory motion and withholds new bridges from those anchors. The raw point remains inspectable.

## Passage review and failure criteria

I inspected sampled original radar crops and corresponding rendered views around [the first-half RCB run](https://www.twitch.tv/videos/2954983023?t=5120s) and [the second-half RB movement](https://www.twitch.tv/videos/2954983023?t=5726s). In the first example, the marker moves away from its starting side, turns and returns. A straight line between endpoints would erase the excursion. In the second, a bright pitch marking scrolls below the faint marker. The candidate stays visible through this passage. A [further RCB passage](https://www.twitch.tv/videos/2954983023?t=5562s) contains several nearly invisible readings. It needs independent evidence before player-level use. Source inspection was sampled. Both example replays ran at normal speed in automated browser tests. No manual full-match credit is implied.

## Different broadcaster and HUD

The WOLFREAL broadcast uses red discs with white outlines and coloured triangles. In the alternate synthetic generator, the identical disc colour was fixed to blue. I randomized disc colour and outline, then [trained a separate temporal model](validation/triangle-temporal-training.json). It is isolated from deployed weights.

I marked 77 disc centres on seven source frames at [249–252 seconds](https://www.twitch.tv/videos/2955082351?t=249s) and [750–752 seconds](https://www.twitch.tv/videos/2955082351?t=750s) before evaluating the new weights. A one-to-one assignment with a three-pixel radius found [77 matches and no extra discs](validation/disc-results.json) after tracking. The existing alternate detector found zero at the same operating threshold. The frames are temporally correlated and were chosen after seeing the HUD. They establish that colour support matters. They cannot establish general accuracy, identity or continuity.

On the other [Siege triangle excerpt](https://www.twitch.tv/videos/2954983023?t=2752s), both detectors recovered 25 of 36 selected coloured markers in the paired run. The new one misplaced two, while the old one misplaced none. Adopt the disc improvement as a candidate for the relevant layout. Keep triangle identity separate and gate by layout and live support.

### Full recording falsification

The [complete 6,320-sample run](validation/disc-match.json) exposed the issue the 77-disc test missed. On 4,572 live samples, only ten contained at least eight retained positions on each team when unique colour was required for the triangles. The model repeatedly classified more than one triangle as the same colour. The [anonymous geometry trial](validation/geometry-trial.json) instead associated both teams by marker type and motion, rejected overfull rows and imposed the same 11-player limit per team. It retained 10,948 triangle and 41,812 disc positions. Both teams reached eight markers together in 888 live samples. Only 23 samples reached eleven on both sides. These are counts, not identity or localization accuracy. The source remains anonymous and unconfirmed.

This is strong evidence for resolving location separately from colour identity. It is also a failure of whole-match coverage. The next alternate-HUD detector must learn faint triangles against moving grass, distinguish a missing overlay from an obscured player, and be tested on deliberately sampled hard negatives, with camera footage and another broadcaster.

## Reproducing the experiments

Run the following modules with the project Python environment. The streaming checks need the original public VODs, the local fixture evidence and the GPU guard. The training modules write isolated weights under validation. The trajectory check uses those exact weights and observation archives.

| Stage | Module after `python -X utf8 -m` |
|---|---|
| Paired camera and HUD acquisition | `siege_ai_v2.check_paired_radar` |
| Three-frame training and rate trial | `siege_ai_v2.temporal_radar`, then `siege_ai_v2.check_temporal` |
| Colour adaptation and equal-time evaluation | `siege_ai_v2.adapt_temporal`, then `siege_ai_v2.check_adapted_motion` |
| Replay, browser checks and withheld positions | `siege_ai_v2.check_trajectory`, then `siege_ai_v2.check_trajectory_accuracy` |
| Alternate model and paired examples | `siege_ai_v2.temporal_radar --triangles`, then `siege_ai_v2.check_disc` |
| Independent recording and anonymous test | `siege_ai_v2.check_disc_match`, then `siege_ai_v2.anonymous_geometry` |

## Next decision gates

- Validate the new model on a second broadcaster and an alternate 11v11 layout before any promotion. Include fully labelled visible and missing intervals, goalkeeper, corners, crowded transitions and both teams. Preserve training and test boundaries by fixture.
- For brief gaps prefer the simplest accurate method. For turns require temporally supported observations. Evaluate the errors of recovered paths separately from the gaps left unresolved. Replay estimates must be visibly distinguishable.
- Expand from the current shared collision check to joint competing assignments for both teams. Add a dedicated anonymous opponent association test. Two overlapping players can share an image region without being the same person.
- Keep production in comparison mode until role-level localization and identity pass. Run inline inference on the original decode before considering rollout. The research comparison used separate passes to keep the original camera timing unchanged. Verify source time alignment on duplicate frames, stream discontinuities and variable frame rates.
- Validate tactical conclusions independently. A recovered run can suggest a lane becoming available. It cannot alone establish that a passer saw it, that a defender caused a turnover, or that a teammate was at fault.
