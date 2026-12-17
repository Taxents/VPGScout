# Two-view tracking · 13 December 2026

[Scouting reports, reset continuity and long flights](SCOUTING_EVIDENCE.md) · [Latest replay comparison](validation/stationary-peer-20261213/compare.html)

[Corner geometry and goalmouth deflections](GOAL_CONTACT.md) · [Earlier replay comparison](validation/goal-contact-20261213/compare.html)

[Player reconstruction and corner flights](FIELD_GEOMETRY.md) · [Earlier replay comparison](validation/flag-trace-20261213/compare.html)

[Continued play through scoreboard fades](CONTINUED_PLAY.md) · [Earlier replay comparison](validation/extended-play-20261213/compare.html)

[Flight reconstruction and second-camera results](MULTI_VIEW_DEPTH.md) · [Previous replay comparison](validation/goal-motion-20261213/compare.html)

[Camera changes and radar recovery](PATH_RECOVERY.md)

[Offline reconstruction and radar tests](RETROSPECTIVE_REVIEW.md) · [Compare 13 passages](validation/reconstruction-20261213/compare.html) · [Previous review](OPTICAL_REVIEW.md)

[Flight and player tracking review](FLIGHT_REVIEW.md) · [Compare 11 passages](validation/flight-verified-20261213/compare.html) · [Previous motion review](MOTION_REVIEW.md)

## Trajectory review

[Compare ten passages](validation/stable-replay-20261213/compare.html) · [Siege](validation/stable-replay-20261213/siege/index.html) · [Noir](validation/stable-replay-20261213/noir/index.html) · [Continuity audit](validation/stable-replay-20261213/continuity-audit.json) · [Movement checks](validation/stable-replay-20261213/movement.json) · [Masked tests](validation/stable-replay-20261213/results.json)

The original Noir example below overstates the benefit of the second feed. At 39:57 on the game clock both broadcasts show play near the upper touchline. The previous tracker followed the penalty spot. The revised path estimates the ball near the touchline using the observations on either side. The [broadcast](https://www.twitch.tv/videos/2953157619?t=1854s) shows the play. A similar check on the [Siege throw-in](https://www.twitch.tv/videos/2954983023?t=5578s) confirmed the upper touchline location.

| Same live samples at 6 Hz | Siege | Noir |
|---|---:|---:|
| Live samples with 23 display markers | 4,767 | 4,884 |
| All 22 player positions observed or estimated | 4,526 | 4,218 |
| Ball position observed or estimated | 4,341 | 4,412 |
| All 23 observed or estimated, previous | 4,242 | 4,207 |
| All 23 observed or estimated, revised | 4,181 | 4,010 |
| All 23 directly measured, revised | 1,182 | 608 |
| Isolated player markers, previous → revised | 56 → 0 | 91 → 0 |
| Ball jumps over 7.4 m, previous → revised | 7 → 0 | 38 → 0 |

An isolated player reading is over three metres from every same-side marker in both adjacent samples. Jump checks exclude cuts, inactivity and unknown positions. The revised solver enforces travel limits, so passing these checks measures consistency. Accuracy needs separate evidence. Siege still has 27 large ball transitions involving unknown markers under the same three-sample test. Noir has 165 discontinuities in anonymous upstream detector keys. Those keys are local to the detector. The rendered path uses the persistent slot index within each shot. Siege withheld 193 disputed role labels. No identity or possession credit follows from these estimates.

Each camera tracks separately. The second feed must maintain an advantage for three matched samples to replace a primary reading. Unmatched peer readings need nearby support. The solver assigns each side jointly, rejects impossible motion and reconsiders unused radar dots in the remaining gaps. Ball candidates compete along a separate path with speed, turning and source-change penalties. Alternate heatmap peaks require support on both sides. Bounded restart estimates record the cues used. A question mark remains a visual guide and earns zero tracking credit.

With two seconds of Noir primary observations withheld, the second feed raised the number of matched player positions within 1.6 m from 4,513 to 5,007 of 9,023. Ball matches rose from 49 to 69 of 249. With one second withheld, player matches fell from 3,584 to 3,505 of 4,629. HUD targets are imperfect and anonymous matching cannot validate identities. The updated tests measure the final displayed path and recompute each challenge from cached sensor data.

The browser and Rust playback hashes matched at quarter-sample intervals. The review covered every stored live sample computationally and selected broadcast moments visually. The [Noir corner camera](https://www.twitch.tv/videos/2953157619?t=1899s) and [Siege goalkeeper close-up](https://www.twitch.tv/videos/2954983023?t=5689s) lack a reliable full-pitch view. The original live mask is unchanged. The review builds remain separate from match statistics and the installed release.

## Earlier two-view experiment

[Noir replay](validation/native-pitch-20261213T140238215097Z/noir/index.html) · [Two-camera example at 30:57](validation/native-pitch-20261213T140238215097Z/noir-dual-2262.png) · [Siege replay](validation/native-pitch-20261213T140238215097Z/siege/index.html) · [Source comparisons](validation/native-pitch-20261213T140238215097Z/sensor-delta.json) · [Masked tests](validation/native-pitch-20261213T140238215097Z/results.json)

At sample 2262 the opposing camera supplied 12 player locations and the ball. Its radar supplied one additional player. The purple border identifies the other feed and the fill identifies the team. Source markers only hides all interpolation, forecasts and unknowns. Hide unknown positions removes the question marks while retaining estimates.

## What changed

The earlier two-view path supplemented the first camera with observations from a second radar. The new path processes two separate camera and radar tracks, each with its own player detections, ball sequence, camera calibration and team association. The second feed learns the two kit colours from its own radar matches. It rejects recurring overlay pixels before comparing ball trajectories. Every decision is local to the time and object. The secondary view has no authority to name a player.

The worker checks the fixture, score, lobbies, scoreboard times and spatial agreement. It estimates the time offset for each half and checks motion against a delayed view and swapped teams. The Noir offsets were 1,505.58 and 1,505.60 seconds. Of 4,509 secondary samples registered to the primary timeline, 3,728 passed the final time and position gate. The tracker estimates residual translation from matched bodies. The ball cannot influence this calibration.

Player assignment is one-to-one within a side. Camera quality, nearby radar confirmation and continuity before and after the sample contribute to the comparison. A better-supported second reading can win a direct comparison. Isolated extras must pass separation and movement checks. A short coherent primary interpolation also constrains replacements. The ball has a separate sequence optimizer with costs for jumps, missing data and restarting a track. The scores express relative support, not probabilities. Per-frame other_view records the source type and both player scores when a comparison wins.

## Matched evaluation

The live mask was fixed to the [previous baseline](CONTINUOUS_REPLAY.md). Measurements are sample availability at six Hz. They cannot establish identity accuracy, possession or player grades.

| Samples with all 23 positions | Siege, 4,767 live | Noir, 4,884 live |
|---|---:|---:|
| Previous, including estimates | 4,107 | 4,004 |
| New pixel readers with previous feed policy | 4,242 | 4,135 |
| Final replay including estimates | 4,242 | 4,207 |
| Final without any position estimates | 1,309 | 1,223 |
| Remaining samples with an unknown | 525 | 677 |

Only Noir had a verified opposing feed. On the [native replay with radar supplementation](validation/native-pitch-20261213T134857985841Z/results.json), Noir had 922 samples with all positions directly measured. Adding the full second tracker yielded 301 more such samples and 72 more complete samples when including estimates. Across 2,077 samples the other feed contributed 6,461 individual player readings, including 1,607 additions and 4,854 comparisons won. Its camera supplied 63 ball positions.

The [continuity audit](validation/native-pitch-20261213T140238215097Z/continuity-audit.json) checks live samples, interpolation endpoints, forecast limits and inactive periods. All 23 markers are displayed on every live sample. A question mark shows a nearby reference when a position is unknown and receives no coverage credit. Reference times can be up to 7.2 seconds away on Siege and 14.7 seconds on Noir. Playback remains review-only.

## Tests that can expose regressions

Primary sensor blackouts at rotating intervals were compared with the same gaps while keeping the opposing tracker. Targets are withheld HUD readings matched one-to-one within 1.6 pitch metres. These are development tests, and the radar is an imperfect reference.

| Primary outage | Players without second view | Players with second view | Ball without | Ball with |
|---|---:|---:|---:|---:|
| 0.5 seconds | 1,965 / 2,066 | 1,960 / 2,066 | 45 / 57 | 46 / 57 |
| 1 second | 3,623 / 4,629 | 3,595 / 4,629 | 54 / 120 | 54 / 120 |
| 2 seconds | 4,573 / 9,023 | 5,082 / 9,023 | 50 / 249 | 68 / 249 |

The second camera helped most in the longer gaps. Short player gaps regressed slightly. Ball error remains material, especially during flight. The two-second test had a 15.48 metre 95th percentile error among returned ball tracks before the display overlay. The original sensor readings are not rewritten.

## Other engineering changes

* The new five-channel heatmap model uses the central colour image and changes in brightness on either side. Training used 169 screened first-half centres and 3,621 negatives. It ranked the ball first on 76 of 78 [screened second-half examples](validation/temporal-ball-training.json). These came from an existing detector's accepted observations. This selection cannot measure recall on previously missed balls.
* The replay pass read 1,920 × 1,080 Siege and 1,280 × 720 Noir frames. Supported 1080p queue jobs keep a temporary native stream alongside the existing 720p analysis stream. Existing player detectors retain their own input sizes. No primary or secondary source video was kept from these runs.
* The independent field reader uses the halfway line and centre circle, or penalty-area markings and arc, under the broadcast lens prior. It supplied 259 Siege and 427 Noir transforms where the regular fit was absent. It does not handle arbitrary camera angles.
* A contrast-restored temporal HUD reader checks the layout, team agreement and neighboring frames before accepting an extra peak. It added 1,010 Noir player candidates and 49 ball candidates. Siege passed the restored HUD agreement check only four times and received no extra candidates through this method. [Local video reader checks](validation/pixel-evidence-results.json) cover flat and tilted HUDs.
* Short forecasts learn from measured trajectories in other 30-second blocks of the same fixture. A held-out block must show improvement over the damped-velocity model before a learned forecast is used. Longer unsupported gaps remain unknown.

## Reproduction

Run from the workspace root with the archived numeric evidence. The following replay build requires no fresh media.

```powershell
python -m siege_ai_v2.check_native_replay siege-studio/validation/native-pitch-20261213T134857985841Z siege-studio/validation/noir-secondary-camera.json
python -m siege_ai_v2.check_sensor_delta FOLDER
python -m siege_ai_v2.check_continuous_replay FOLDER
python -m siege_ai_v2.check_revision FOLDER
python -m siege_ai_v2.check_pitch_package
python -m unittest discover -s siege_ai_v2 -t .
$env:SIEGE_REVIEW_DIR=(Resolve-Path FOLDER).Path
siege-studio\build_msvc.cmd test --offline -- --include-ignored
```

Replace FOLDER with the new output directory. Running check_native_replay without an input cache reads the two primary public windows. check_second_camera collects opposing numerical observations from the registered periods. These captures use the game-running guard. The desktop development build and isolated worker packaging were tested separately. The installed release and live profiles remain unchanged.
