# Following a player into a radar fade

[Automatic browser replay](validation/joint-review.html) · [Coverage table](validation/joint-coverage.png) · [Worker comparison](validation/joint-worker-audit.json) · [Timing and masking checks](validation/joint-paths.json)

## The right centre-back

At [1h31m04s in Atlântico–Siege](https://www.twitch.tv/videos/2954983023?t=5464s) the named replay previously lost the RCB for 62 samples. The video still has intermittent overhead colours and a faint radar marker. Sampled source crops around [1h31m08s](https://www.twitch.tv/videos/2954983023?t=5468s) show the overlay against moving grass. Some dots are hard to distinguish. This is a sampled visual check, not an independent continuous annotation.

The new replay follows the RCB hypothesis through samples 2968–3025. Eight camera and radar agreements support the 58 estimates. The last four missing samples before the live-mask break stay empty. A separate path begins at 3033. No interpolation crosses that break. In Tracking checks choose **Camera and radar together** and compare the estimated path with raw playback and the linked source.

## How it works

The [solver](../siege_ai_v2/joint_paths.py) reuses the camera projection fitted from the other team's constellation and the staggered 12 Hz radar crops. It runs after ordinary radar and camera recovery. A gap must have a real track anchor on at least one side. Each new path requires at least two matching observations of a marked body and the appropriate radar colour. On an open side the last joint sighting and a nearby camera sighting bound the extension. There is no constant-velocity extrapolation past them.

A search scores velocity changes, position error and signal strength over time. One second is the hard maximum between strong readings. A competing dot must be reachable from both sides of the interval. Disputed identities, clashes with other players, incompatible timing and cuts prevent recovery. The result is a replay estimate. The same broadcast feeds both sensors, so their agreement cannot independently prove identity.

## Measurements

| Named replay measure | Previous | Joint pass |
|---|---:|---:|
| Unavailable role samples | 5,434 | 4,982 |
| Live steps showing all 11 roles including estimates | 2,149 / 4,641 | 2,317 / 4,641 |
| RCB unavailable samples | 907 | 747 |
| Longest RCB absence | 10.3 s | 6.2 s |
| Internal gaps | 398 | 392 |
| All missing passages including edges | 636 | 623 |

The [isolated queue](validation/joint-worker.json) processed 900 seconds in 147.65 seconds with 1,148 MiB reserved on the RTX 4070 Ti. No additional inference was needed. All 27 new paths are display only. Camera control, lineup control, player records and match evidence matched the previous run byte for byte. The match stayed in review. The [subsequent native update](NATIVE_JOINT.md) adds a separate validation step for the desktop. Existing browser reports remain unchanged.

Shifting either camera positions or radar readings by 1.5 seconds in either direction accepted zero paths. On 1,219 second-half stretches with clear original detections, the solver recovered 664 with both endpoints, 596 with only the right endpoint and 583 with only the left. The 95th-percentile nominal error was 1.082 m for each accepted set. Seven, three and six accepted stretches respectively exceeded two metres at least once. Maximum error was 2.897 m. These tests hide positions from the path solver. The source pixels and previously computed calibration remain available. Easy original detections and shared inputs limit what the test can establish about real occlusions.

[Chrome](validation/joint-visibility.json) verified the 452 estimates, raw toggle, timeline links and every remaining missing passage. The [gap check](validation/joint-browser.json) inspected 92,566 circle draws. All 430 Python tests passed. The right-back still lacks 943 samples. No claim of full-match accuracy or independent ratings follows from this fixture.

Reproduce with Python modules under siege_ai_v2 using check_joint, check_live_worker --radar --paired, check_joint_worker, check_render_visibility joint and check_gap_browser --joint. These checks use the local numeric development archives.
