# Tracking through camera changes and corner kicks

[Compare the builds](validation/flag-trace-20261213/compare.html) · [Siege](validation/flag-trace-20261213/siege/index.html) · [Noir](validation/flag-trace-20261213/noir/index.html) · [Baseline](CONTINUED_PLAY.md)

## Coverage and stability

| Match | Weak player positions upgraded | Weak ball positions upgraded | All 23 supported at 6 Hz | All 23 displayed at 30 Hz |
|---|---:|---:|---:|---:|
| Siege | 124 | 0 | 4,648 / 4,788 | 23,940 |
| Noir | 758 | 37 | 4,436 / 5,187 | 25,935 |

The improvements are estimates. All 25 intervals recovered in the previous build still have at least one weak guide at every sample. These intervals retain 2,558 weak player positions and 82 weak ball positions. The simultaneous support count is unchanged. Across both replays, 891 active samples contain at least one weak guide. Display coverage is relative to the current active mask.

The [browser sweep](validation/flag-trace-20261213/browser.json) found no missing markers or within-segment jumps over the thresholds. Same-team proximity counts remain 235 and 609. One original transition was restored at Noir sample 570. The formation reset interrupts the previous taker position, so checks across that boundary exclude the taker and ball. The [audit](validation/flag-trace-20261213/continuity-audit.json) checks the other 21 player steps there. All 724 Python tests and the Rust desktop cross-client test passed. The review used automated motion checks and selected broadcast sequences. Personal full-motion review of both broadcasts remains outstanding.

## Player reconstruction

Short runs of unambiguous detections can now repair part of an otherwise unresolved path. The solver uses pitch detections first, followed by radar, additional HUD detections and a time-aligned second view when available. Matches must be isolated from competing players. The solver checks speed, curvature and proximity between samples. A missing detection inside a run can be interpolated and is excluded from the recorded sensor ticks. Smoothed in-game radar still introduces timing uncertainty.

On the first Noir corner, 50 team-classified radar detections and one interpolated sample locate the taker. A matching position after the kick supports the exit. The anonymous slot does not identify a particular player. Six initial ball guides stay at the flag and remain weak.

| Hidden-window trial | Changed samples with a direct reference | Median error before and after | 90th percentile before and after |
|---|---:|---:|---:|
| [Siege](validation/flag-trace-20261213/siege/local_trials.json) | 2,242 | 0.694 to 0.559 m | 1.341 to 1.080 m |
| [Noir](validation/flag-trace-20261213/noir/local_trials.json) | 1,230 | 1.192 to 0.601 m | 3.273 to 1.494 m |

The trials hide timeline positions while retaining sensor data. They measure agreement with the previous direct readings where the new method changed the result. Shared sensor inputs limit independence.

## Airborne ball

Three Noir deliveries use the far-left touchline and penalty area to estimate the camera geometry. The last stationary ball image and subsequent motion constrain release at samples 617, 3245 and 5180. A joint fit uses the camera rays, later radar readings and a gravity prior. It updates 40 estimates including three previously supported estimates, preserving direct readings. Maximum fitted heights in the observed windows are 3.71, 5.79 and 3.39 m respectively. Other corner orientations still need calibration.

Leaving out one camera ray at a time gave 0.278 m median and 0.861 m maximum disagreement across 26 trials. Five radar holdouts on one delivery gave 0.673 m median and 1.266 m maximum disagreement. These checks condition on release and calibration. They cannot verify actual height. See the [flight trials](validation/state-lab-20261213/corner_trials.py) and [player trials](validation/state-lab-20261213/local_trials.py).

The third delivery has an unresolved handoff. Its estimated height falls to 2.89 m at sample 5188. Sample 5189 has only a weak ground guide. A separate outgoing fit starts at 6.14 m at 5190. The horizontal jump check cannot establish vertical continuity here. The largest concentrations of weak positions are Noir 5124–5192, 565–627 and 3210–3254 and Siege 4313–4340.

These are separate validation replays. The installed app was left unchanged.
