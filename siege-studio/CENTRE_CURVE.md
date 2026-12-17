# Following runs when radar colours change

The [updated match replay](validation/centre-review.html) includes three new entries under **Camera paths checked by radar**. The longest starts at [5,489 seconds in the archive](https://www.twitch.tv/videos/2954983023?t=5489s). Six enlarged radar samples show severe transparency over the touchline. The blue disc near the lower edge becomes difficult to distinguish from the background. At multiple samples the alternate reader classifies the moving disc as the goalkeeper. It cannot certify the runner's identity.

| Role | Missing samples | Projected camera markers | Paired disc checks |
|---|---:|---:|---:|
| RB | 2326–2347 | 15 | 9 |
| CAM | 2349–2356 | 4 | 5 |
| RB | 3116–3172 | 38 | 24 |

The [solver](../siege_ai_v2/centre_curve.py) fits a smooth path using the overhead marker and observed endpoints. It independently checks the geometry against reciprocal disc matches in two nearby radar samples. Radar centres cannot steer this fit. A conflicting colour can contribute a centre only if its owner has a separate observation away from that location. A competing high-confidence reading reachable from both ends can veto the path. So can a teammate crossing between adjacent samples. No gap without either sensor exceeds three intervening samples.

The path is for display only. In the longest run, the native starting track has no name. It stays anonymous until the returning measured endpoint. The [desktop audit](validation/centre-installed.txt) verified all 87 interior samples across these paths, including 54 new player locations. Six previous estimates moved by 0.08–1.16 nominal metres. Every previously measured coordinate remained. The installed cache matched the tested replay at all 5,400 samples. The previous cache is in `backups/centre-20261213T103450790Z`.

## Limits of the evidence

The [masked test](validation/centre-mask.json) removes all same-team observations from camera calibration, retains the separate radar centre checks, and compares estimates against withheld high-confidence radar coordinates. It accepted 730 of 1,866 candidate windows in the first half and 1,312 of 2,725 in the second. Median disagreement was 0.49 and 0.51 nominal metres, with 95th percentiles of 1.10 and 1.09. None of 1,744 nearby teammate endpoint substitutions passed. The windows overlap. Both readers see the same game HUD. These numbers measure consistency on one match and do not establish identity accuracy.

Of 45,696 comparisons, 68 differed by more than two metres. The largest disagreement was 12.29 m at sample 1790, where a single radar observation sits between camera readings far away. [Sampled source frames](https://www.twitch.tv/videos/2954983023?t=5268s) show a faint HUD across an advertising board and touchline. The isolated reading is unresolved. This method cannot replace an existing observation.

The [browser audit](validation/centre-visibility.json) verified the 87 new estimates, their raw counterparts and 2,940 complete team samples out of 4,767 live samples. There are still 89 long gaps totalling 1,501 teammate samples. These results came from CPU replay of stored numerical observations, with no new GPU inference. Run `python -m siege_ai_v2.check_centre_worker`, `python -m siege_ai_v2.check_centre_curve` and `python -m siege_ai_v2.check_render_visibility centre` to repeat the checks.

