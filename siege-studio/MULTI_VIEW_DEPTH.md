# Two-camera reconstruction and ball height

[Compare 24 passages](validation/goal-motion-20261213/compare.html) · [Siege](validation/goal-motion-20261213/siege/index.html) · [Noir](validation/goal-motion-20261213/noir/index.html)

The first seven comparisons use the [previous path recovery build](PATH_RECOVERY.md). Four earlier camera-transition examples retain the retrospective reconstruction as their baseline. The remaining examples use the original optical review.

## Current results

| Match | All 23 supported | Previous | Any weak guide | Ball supported | All 22 players supported |
|---|---:|---:|---:|---:|---:|
| Siege | 4,648 / 4,767 | 4,648 | 119 | 4,696 | 4,674 |
| Noir | 4,430 / 4,884 | 4,414 | 454 | 4,727 | 4,470 |

The supported counts include estimates. All 23 display markers were present on every active browser frame. The threshold check found no excessive movement within continuous segments, and proximity counts stayed unchanged. The live mask and cuts were preserved. Name continuity, true 3D height and positions hidden from all views are still unverified. The source recordings were processed automatically throughout. Personal visual checks covered selected sequences from both matches.

## What changed

- Processed 30,420 samples from the [opponent broadcast](https://www.twitch.tv/videos/2953135352?t=3015s) at 30 Hz, with body detections at 15 Hz. Both periods had a 1,505.5484 second clock offset relative to [Noir](https://www.twitch.tv/videos/2953157619?t=1510s). Local matches to the primary player constellation registered 1,031 of 1,193 samples around unresolved passages. The additional view recovered five player positions. Siege has no verified alternate feed.
- The [crowded penalty area](https://www.twitch.tv/videos/2953157619?t=1858s) now uses a 23-sample ground path. It replaces 16 weak references and seven previously selected positions. The path uses ten pairs of camera observations and interpolation through the intervening gaps. The two views do not provide reliable independent height for this sequence.
- A sustained score change and the incoming trajectory reject a false return to the penalty mark during [Noir's second goal](https://www.twitch.tv/videos/2953157619?t=2091s). During celebrations, 74 positions across both matches remain explicitly uncertain goal-area guides. The score does not establish an exact resting point.
- Seven flight fits revised 44 horizontal ball positions. The solver fits horizontal velocity and quadratic height jointly against camera rays and radar points. Separate flights can meet at a contact. The solver leaves radar readings in place, interpolates between surrounding radar samples and uses ray geometry outside them. It rejects proposed runs that increase peak acceleration or fail to improve aggregate smoothness in the fitted window. Watch the [Siege flight](https://www.twitch.tv/videos/2954983023?t=5338s) and [Noir high ball](https://www.twitch.tv/videos/2953157619?t=2436s).
- The browser and desktop show estimated height and distinguish goal-area guides. A white outline keeps the ball visible in a crowd. The replay stays separate from player statistics and event credit.

## Player estimates near goal

Of 507 active samples with at least one weak player, 365 lack a usable history for at least one such player. The test seeks the nearest direct track in either direction within four seconds, requires four consecutive readings within one segment and rejects steps over 1.95 m. This leaves 142 samples where all weak players have a usable history. None of those histories starts within a second for every weak player.

The interaction model tends to pull slow players near goal toward moving teammates. On masked four-second trials in that group, retaining a fifth of the predicted displacement reduced 90th-percentile error from 14.52 to 7.08 m for Siege and from 15.42 to 6.84 m for Noir. Holding still scored 8.75 and 8.12 m. These are overlapping tests on direct tracklets with the prediction block excluded from training. The damping factor was explored on these matches. The test measures raw displacement predictions before smoothing and checks at each join. It cannot certify hidden positions.

The replay applies this adjustment only to uncertain estimates without a matching observation. It compares both paths after rounding and rejects increases in peak or total change of velocity. Compared with the [preceding build](validation/multi-view-depth-20261213/compare.html), six weak Siege positions and ten weak Noir positions changed. All ball and supported player positions stayed identical. The full Python suite passed 709 tests.

[Siege motion trials](validation/goal-motion-20261213/siege/one_side_trials.json) · [Noir motion trials](validation/goal-motion-20261213/noir/one_side_trials.json) · [Evaluation script](validation/state-lab-20261213/one_side_trials.py)

## Validation

Across 87 selected Noir samples with paired peaks, direct ground projection disagreed with the observed radar by a median 4.57 m. Moving the radar time one second earlier or later gave 10.22 m or 6.73 m. Even synchronized cameras can agree on the wrong footprint when the ball is high.

For flight tests, remove three adjacent radar readings before fitting, then evaluate the centre position against its hidden reading. The table shows median horizontal disagreement in metres on accepted fits. The camera calibration can depend on player radar. These are overlapping tests against noisy measurements. They test the fitted model before boundary smoothing and do not measure true height.

| Radar context | Match | Tests | Ground projection | Flight fit | Radar interpolation |
|---|---|---:|---:|---:|---:|
| One side | Siege | 57 | 9.93 | 0.86 | unavailable |
| One side | Noir | 68 | 11.26 | 1.20 | unavailable |
| Both sides | Siege | 55 | 12.29 | 0.42 | 0.35 |
| Both sides | Noir | 67 | 18.22 | 0.64 | 0.42 |

[Siege trials](validation/goal-motion-20261213/siege/arc_trials.json) · [Noir trials](validation/goal-motion-20261213/noir/arc_trials.json) · [Timing checks](validation/goal-motion-20261213/noir/dual_trials.json) · [Browser check](validation/goal-motion-20261213/browser.json) · [Continuity audit](validation/goal-motion-20261213/continuity-audit.json)

Run the [reconstruction commands](RETROSPECTIVE_REVIEW.md) with a fresh destination and the same cache, including the opponent-30 directory. Run the scripts dual_trials.py and arc_trials.py from the validation/state-lab-20261213 directory with the destination path as their argument. The full primary and opposing videos are not retained.
