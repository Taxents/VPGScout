# Player and airborne ball review · 13 December 2026

[Compare ten passages](validation/optical-final-20261213/compare.html) · [Siege replay](validation/optical-final-20261213/siege/index.html) · [Noir replay](validation/optical-final-20261213/noir/index.html) · [Previous review](FLIGHT_REVIEW.md)

The same live samples and camera boundaries were used for both revisions. A complete sample has a reading, interpolation or constrained forecast for every player and the ball. A question mark is a visual guide and gets no credit. The tests measure position coverage. They cannot establish continuous player identity, physical altitude, possession or ground truth.

| Active samples at 6 Hz | Siege | Noir |
|---|---:|---:|
| Total | 4,767 | 4,884 |
| All 22 players supported | 4,643 | 4,442 |
| Ball supported | 4,645 | 4,663 |
| All 23 before | 4,512 | 4,303 |
| All 23 now | 4,575 | 4,359 |
| All 23 without forecasts | 4,211 | 3,822 |
| All 23 directly observed | 1,186 | 641 |
| Unresolved player positions | 879 | 1,931 |
| Samples with any unknown | 192 | 525 |

## What changed

- The [camera cues](../siege_ai_v2/pitch_cues.py) use the in-game landing cross, the pass endpoints and the shape of the apparent height error. This changed 31 Siege and 43 Noir samples. The output is an estimated ground position. On flight samples with paired radar data, agreement within the audit threshold stayed at 290/297 and 405/411. There is no independent height measurement.
- At Siege 53:36 the keeper carries the ball near goal. The previous estimate was about 31 metres away. Keeper colour, movement, nearby radar and release evidence constrain the new estimate. At Noir 58:13 the clearance path uses the rising camera detections and movement of the shot. Exact contact remains uncertain.
- At Noir 43:02 a second camera remains wide during the set piece. The [secondary tracker](../siege_ai_v2/second_camera.py) checks team agreement backwards from synchronized samples. Fourteen extra radar samples qualified near the edge of clock coverage. The corner taker and ball remain forecasts. A trial that allowed isolated extra marks lost the taker. The final version requires nearby support in the synchronized setup.
- [Field motion](../siege_ai_v2/turf_motion.py) follows pitch markings through zoom and pan. It stops at cuts, conflicting anchors or weak optical flow. The resulting projections recover visible players after the radar fades. Only strong, recent goalmouth ball candidates can enter the ball solver through this route.

## Remaining errors and checks

The replay still loses off-screen players at the obscured Noir kickoff, parts of the corner setup and the Siege keeper close-up. The unchanged live mask includes some post-goal footage. See the [Siege gaps](validation/optical-final-20261213/siege-gaps.json) and [Noir gaps](validation/optical-final-20261213/noir-gaps.json) for each affected sample and its previous status.

No complete sample became incomplete. Noir sample 1026 lost one ball forecast after the goal. The same-side overlap count rose from 118 to 121 for Noir and stayed at 48 for Siege. The short reversal checks still flagged nine Siege and five Noir ball movements. Browser playback checks at 24 Hz found no missing markers or jumps above the configured limits across 38,604 live display frames. The desktop cross-client test and 672 Python tests passed.

[Masked replay tests](validation/optical-final-20261213/results.json) compare against hidden readings within 1.6 metres. With the second feed available, Noir two-second primary outages improved from 5,517 to 5,573 matched points, half-second outages fell from 1,990 to 1,987 and one-second outages were unchanged. Siege one-second partial radar loss improved from 1,226 to 1,229. Single-feed full blackout results were unchanged. These tests reuse the same fixtures.

The full timelines were analyzed programmatically. Visual inspection covered selected original broadcast sequences, the second view and replay comparisons. This was not a continuous viewing of both VODs. The review uses [saved measurements and a rebuild script](validation/optical-review-20261213/rebuild.py) with new optical observations. The installed release is unchanged.
