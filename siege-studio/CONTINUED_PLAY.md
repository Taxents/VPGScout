# Recovering gameplay during scoreboard fades

[Compare 31 passages](validation/extended-play-20261213/compare.html) · [Siege replay](validation/extended-play-20261213/siege/index.html) · [Noir replay](validation/extended-play-20261213/noir/index.html) · [Previous build](MULTI_VIEW_DEPTH.md)

The original tracking mask missed parts of active play. A scoreboard disappears during [this Noir pass](https://www.twitch.tv/videos/2953157619?t=2288s) while both the field and the HUD continue moving. The previous replay held the ball, blanked the map for 2.5 seconds, then resumed after the pass. The new replay follows the pass through that interval. Six preceding ball estimates use ascending camera rays and three later radar observations. Estimated height reaches 8.77 m before the ball leaves the available rays. This is a fitted height with uncertain release timing.

## Coverage

| Match | Previous active samples | Added at 6 Hz | New active samples | All 23 supported | All 23 displayed at 30 Hz |
|---|---:|---:|---:|---:|---:|
| Siege | 4,767 | 21 | 4,788 | 4,648 (97.1%) | 23,940 |
| Noir | 4,884 | 303 | 5,187 | 4,436 (85.5%) | 25,935 |

The denominator now includes 54 seconds of play previously omitted. All 25 recovered intervals contain at least one weak guide at every 6 Hz sample. Across the new intervals there are 832 pitch readings, 2,737 team-classified radar player readings, 119 estimated player positions and 3,440 weak player guides. The ball has 205 radar readings and 119 weak guides. Previously included play gained 13 supported player positions and six supported ball positions, with no supported positions lost. The full set of supported positions includes estimates.

The [browser test](validation/extended-play-20261213/browser.json) inspected 49,875 active frames and found no missing markers or within-segment jumps above threshold. Same-team proximity counts at 30 Hz stayed at 235 and 609. The Rust desktop comparison and 717 Python tests passed. The [continuity audit](validation/extended-play-20261213/continuity-audit.json) checks the stored matching evidence, including the two ends of each added interval. Player identity at an existing cut remains unverified. Marker coverage within the expanded mask does not establish that it includes all gameplay.

## Method

The additional intervals apply only to the non-publishable display timeline. Scoreboard validation, source observations and event credit remain unchanged. The standard recovery requires optical flow across the whole interval and matches at least ten persistent radar dots at every step including both boundaries. A separate transition check allows one radar edge to drop out when the ball, moving markers and returning camera support the restart. Two Noir corners use the repeated corner location to estimate where the taker stands. The original reset at their entry is preserved. The Siege opening uses a stable centre ball, consecutive body detections and agreement between the two sides of the gap. Registered camera detections take precedence where player feet and kit colours are reliable. The solver checks forward and backward paths, permits unmatched slots and compares assignments for same-team collisions. It preserves the original reset after each interval. Unreachable matches stay weak. A weak guide at the edge of a shot can move to meet a verified path without becoming a new measurement.

## Hidden-window tests

The [test](validation/state-lab-20261213/fade_trials.py) removes 69 windows per match from the preceding replay, preserving the sensor inputs. The algorithm accepted 40 in [Siege](validation/extended-play-20261213/siege/fade_trials.json) and 53 in [Noir](validation/extended-play-20261213/noir/fade_trials.json). Errors compare with the original direct readings, which can share a detector with the reconstruction. They measure agreement and slot stability. They cannot establish true position or identity.

| Group | Siege median / 90th percentile (m) | Noir median / 90th percentile (m) |
|---|---:|---:|
| Reacquired player | 0.30 / 0.57 | 0.67 / 1.26 |
| Short player interpolation | 0.43 / 0.79 | 0.68 / 1.19 |
| Weak player guide | 0.84 / 3.06 | 2.27 / 8.71 |
| Weak ball guide | 3.58 / 11.21 | 3.82 / 13.07 |

In Noir, interpolating directly between known corresponding player slots scored 2.06 / 6.29 m for the weak group. That comparison has the benefit of the original slot order. Longer gaps and team ambiguity remain important sources of error. The numerical recordings cover both matches, and visual inspection covers selected sequences. Full personal motion review is outstanding.

For reproduction use the [reconstruction commands](RETROSPECTIVE_REVIEW.md) with a fresh destination, including the opponent-30 cache and the bound solo-stream.npz. Run the fade_trials.py script with that destination as its argument.
