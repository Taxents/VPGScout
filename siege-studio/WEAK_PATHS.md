# Recovering movement from fading radar markers

[Open the rebuilt replay](validation/weak-review.html) · [Viewer preview](validation/weak-preview.png) · [Measurements](validation/weak-review.json)

## Scope and decision

For Noir Nexo against ACG Prolific (1664581), the previous automatic run kept 6,085 time samples. This test replays those numeric inputs. The 6,084-sample primary radar capture has one fewer sample, so the final inactive frame is empty. The old algorithm reproduced the original exported player positions and keys exactly before the new comparison. The stored production run was untouched. The new rules run on future compatible single-feed shape reviews. They do not update previously saved pages or the native Rust renderer.

The [opposing-view trial](../siege_ai_v2/opponent_paths.py) looked for continuous paths in the other broadcast that were independently attached at two samples on each flank. It could add only seven passages covering 22 positions before the new single-feed recovery and six covering 16 positions after. At [36m03s on Noir](https://www.twitch.tv/videos/2953157619?t=2163s) and [1h01m08s on ACG](https://www.twitch.tv/videos/2953135352?t=3668s) both radars fade simultaneously near the penalty area. Five pairs of source crops were inspected. The left feed's estimated colour changed from pink to orange near the cluster. There is insufficient evidence to say who moved where. Extended opposing recovery stays in the test harness to avoid charging every queue job for another full decode.

## Changes in the automatic worker

- The [existing tracker](../siege_ai_v2/solo_radar.py) rejects joins with two consistent, high-confidence colour votes on each side that disagree. The initial comparison exposed 24 such conflicts in the old results and five among the new proposals. These are potential switches. Compressed colours can also change without an identity switch.
- Repeated displaced peaks on the same side of a proposed straight line can veto it. The [second pass](../siege_ai_v2/weak_paths.py) considers unclaimed gaps up to 12 samples (two seconds). It fits a cubic path from both observed velocities, requires close unique peaks for at least 65% of the gap and allows at most two consecutive missing peaks. It checks rival endpoints, direction changes, speed, cuts, occupancy and alternative paths. Every additional position has observation quality zero.
- Only measured player positions count toward the minimum radar support for a ball candidate. One old ball candidate was withheld. Interpolated points cannot support an off-ball example or a selected-player sighting.
- The [browser renderer](../siege_ai_v2/solo_radar.js) keeps the marker core solid and uses a dashed ring for estimates. The old right goal line was at pixel 840 on an 840-wide canvas, clipping markers at the edge. Trails also painted over earlier markers. The new pitch has margins and all trails are beneath the markers. Turning off smoothing removes the estimates.

## Results and limitations

Across 4,884 live samples, all 77,589 observed marker coordinates and scores were unchanged. The new pass supplied 148 joins containing 582 estimates. After other joins were rejected, the net change was 1,883 to 2,412 estimates. Samples showing at least eight markers on each side rose from 2,431 to 2,462. Samples with 22 rose from 197 to 203. The median remained 18. The primary detection problem is still substantial.

[Second-half perturbations](validation/weak-paths.json) · [First-half follow-up](validation/weak-holdout.json) · [Test code](../siege_ai_v2/check_weak_paths.py)

| Degraded strong paths | Trials | Prior recoveries | Revised recoveries | Revised wrong endpoints | Revised maximum error above 2 nominal metres |
|---|---:|---:|---:|---:|---:|
| Second half | 523 | 123 | 181 | 0 | 0 |
| First half | 502 | 129 | 182 | 0 | 1 |

The test reduced confidence, removed colour evidence, perturbed centres by up to one pixel per axis and randomly removed 14% of peaks. Each half used five seeds with repeated source windows. The second half informed a change to the straight-line veto. The first-half follow-up had one 2.005-metre error. These are repeated tests of strong detector paths on one fixture. They cannot establish accuracy through real crowded crossings or on another club's HUD. A correct endpoint does not guarantee a correct intermediate path.

Of 396 added estimates in eligible opposing-view comparisons, 188 had a unique counterpart within two pixels, versus 34 and 33 after shifting by half a second either way. The other recording is also noisy, and its model used two first-half training passages. This is a timing check, not a human-labelled accuracy score.

[Browser checks](validation/weak-browser.json) covered 677 timeline samples, 151 raw toggles with estimates and 1,103 isolated estimated-marker centre pixels with smoothing on and off. The selector checked all 57 candidate sightings. The [movement check](validation/weak-examples.json) independently recomputed 40 examples over 520 samples. The [Python suite](validation/test-weak-python.txt) passed 374 tests.

