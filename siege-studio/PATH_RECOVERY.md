# Recovering paths during camera changes

[Compare 17 passages](validation/path-recovery-20261213/compare.html) · [Siege](validation/path-recovery-20261213/siege/index.html) · [Noir](validation/path-recovery-20261213/noir/index.html)

The first four comparisons use the [previous offline reconstruction](RETROSPECTIVE_REVIEW.md). The remaining examples retain the older optical baseline. All counts below compare against the previous offline reconstruction.

| Match | Player positions recovered | Ball positions recovered | Complete samples before | Complete samples now | Remaining weak samples |
|---|---:|---:|---:|---:|---:|
| Siege | 20 | 0 | 4,648 | 4,648 | 119 |
| Noir | 187 | 17 | 4,412 | 4,414 | 470 |

A sample is complete only if all 22 slots and the ball have evidence or a supported estimate. An improvement to several markers can leave the same sample incomplete. In Siege, 48 samples still have weak player positions only, 26 have a weak ball only and 45 have both. The corresponding Noir counts are 297, 56 and 117. The motion check includes every active browser frame. It found no missing markers or jumps beyond the limits within continuous segments. Same-team proximity counts were unchanged. No identity or touch is assigned by these changes.

## Source and replay checks

- [Siege corner](https://www.twitch.tv/videos/2954983023?t=5201s) and [throw-in](https://www.twitch.tv/videos/2954983023?t=5315s) show dissolves between layouts. Camera transfer checks the two calibrated views, intermediate optical flow and pitch lines. It accepts a player path only when successive kit and foot detections agree with an observed endpoint. The original cuts stay in place.
- [Noir radar return](https://www.twitch.tv/videos/2953157619?t=1874s) has several ticks without usable pitch registration. Matching unique dots along an uninterrupted pattern allows backward reconstruction from subsequent observations. Team labels come from anchored slots when radar colours are ambiguous. This fallback helped in masked Siege trials but found no additional supported positions in the actual Siege gaps.
- [Noir behind the goal](https://www.twitch.tv/videos/2953157619?t=2361s) showed the moving ball outside the goal and a stationary penalty mark. The corrected passage uses 28 moving detections. Nine previously weak positions and two false camera readings became estimates. The full projected path is saved separately while the display caps horizontal position at the map edge. The camera behind the player overlay can hide the ball, so interpolation spans the obscured interval.

The source review was selective. Automated checks ran across both timelines. Full personal motion review, reliable identity through every cut and independent ball height verification remain open.

## Masked validation

The test hides four consecutive observations per selected player and simulates a camera boundary on each side. It uses the future endpoint as a frozen reference. The table reports median distances to the original withheld positions on accepted recoveries. Direct observations can themselves be noisy and use the same video inputs. The results describe reconstruction consistency, with no independent ground truth.

| Match and source | Recovered | Frozen reference | New estimate | Differences over 3 m |
|---|---:|---:|---:|---:|
| Siege pitch | 1,346 | 1.38 m | 0.70 m | 6 |
| Siege radar | 4,859 | 1.35 m | 0.64 m | 11 |
| Noir pitch | 991 | 1.47 m | 0.89 m | 4 |
| Noir radar | 5,372 | 1.63 m | 0.76 m | 16 |

There were 10,632 hidden Siege positions and 8,452 hidden Noir positions. Paths without clear associations remain uncertain. The Python suite passed 696 tests. Desktop and browser sample checks agreed.

[Browser audit](validation/path-recovery-20261213/browser.json) · [Siege changes](validation/path-recovery-20261213/siege/path_audit.json) · [Noir changes](validation/path-recovery-20261213/noir/path_audit.json) · [Masked trial script](validation/state-lab-20261213/path_trials.py) · [Paired audit script](validation/state-lab-20261213/path_audit.py)
