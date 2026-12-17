# Marker visibility and missing time

[Automatic role replay](validation/visibility-review.html) · [Coverage table](validation/visibility-coverage.png) · [Before](validation/outlier-visibility.json) · [After](validation/visibility-visibility.json)

## A visible dot can disappear between two good readings

A presence-only browser check had counted a fully transparent marker as visible. On Atlântico–Siege the named browser renderer had 29 such transitions, including three for RCB. The movement limit deliberately refused to interpolate them. The animation then faded the old location to zero before showing the new one. It also dimmed valid neighbouring observations. The new renderer keeps the dot visible while switching to the next position halfway through a broken transition. Only actual arrivals and departures fade. A discontinuity can still appear as a jump. No path is inferred across it.

The solver also examines a single observed outlier surrounded by two adjacent measurements. It requires a physically implausible step, close flanks and the existing multi-sample confirmation and collision gates. Raw playback keeps the observation. Neither the renderer nor this correction gives player credit.

## Measuring the time that is missing

The role table uses live samples and the actual smoothed team display, including estimates, corrections and camera bridges. It separates observed, estimated and unavailable time. Every missing stretch starts anew at a cut or break in live play. Select a role, then a passage to seek to its midpoint and open the broadcast with one second of context.

The [previous audit](INTERLEAVED_RADAR.md) covered 398 gaps bounded by two positions. A further 238 passages at edges or with no bounding observations account for 2,240 additional missing samples. Across 4,641 live steps at 6 Hz, 5,434 of 51,051 role samples are missing. All 11 tracked roles are visible at 2,149 steps, including estimates. No team marker is visible at 120 steps. Opponent and ball availability are separate. A visible role is not proof of identity.

The longest missing RCB passage starts at [1h31m04s](https://www.twitch.tv/videos/2954983023?t=5464s). Sampled source crops show the HUD losing contrast while play continues. The passage ends at a live-mask break. The current two-ended solver has no safe returning anchor. Training and evaluating one-sided recovery requires checking identity drift along the whole run.

## Rejected model experiment

The [seven-frame disc reader](../siege_ai_v2/train_disc_window.py) was calibrated on 1,257 windows in the first 380 seconds. [Training](validation/window-training.json) took 28.5 seconds of optimization on the RTX 4070 Ti and reserved 1,026 MiB. Both readers then saw the same 6 Hz inputs. The parent here is the three-frame colour reader alone. The comparison does not represent the entire pipeline.

| Test | Parent | Candidate |
|---|---:|---:|
| Matching second-half high-confidence Siege anchors | 16,773 | 16,890 |
| Conflicting colours or multiple matches | 296 | 100 |
| Missed anchors | 563 | 642 |
| Strong colour peaks on 360 radar-free crops | 2,515 | 83 |
| Matched hand-marked Villarreal discs out of 40 | 30 | 13 |
| Total predicted discs on those four frames | 83 | 15 |

[Detector measurements](validation/window-scores.json) use a two-pixel radius. Siege anchors are a consistency proxy. The [Villarreal labels](../siege_ai_v2/check_disc_centres.py) exclude inseparable markers. The [extra path experiment](validation/window-paths.json) recovered four windows and twelve samples on Siege. No paths passed either shifted control. Poor transfer and the small gain do not justify adding this network to the worker. Only numeric detections and weights were saved.

## Checks

Run the siege_ai_v2 modules check_live_worker --radar --paired, check_visibility_worker, check_render_visibility visibility and check_gap_browser --visibility. Browser tests inspect seven intermediate times between adjacent observations, distinguish full transparency from array membership, and check every missing sample, seek and source timestamp. The tests use the local numeric development archives. The native desktop renderer and installed caches are separate.

The [fresh queue run](validation/visibility-worker.json) completed in 149.4 seconds. Three additional display corrections passed at samples 431, 636 and 2,952. Camera control, lineup control, player logs and match evidence remained byte-identical. Of 86,921 consecutive marker pairs across both teams, 3,073 previously dimmed and 29 became invisible. Neither occurred in the new browser check. All 419 Python tests passed. [The separate internal-gap test](validation/visibility-browser.json) still counts 398 gaps. The fixture remains in review.
