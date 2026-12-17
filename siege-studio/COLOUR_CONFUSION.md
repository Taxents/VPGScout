# When one marker looks like a teammate

Atlântico CF vs Siege, VPG 1658021. The isolated automatic worker processed 900 seconds from [the original broadcast](https://www.twitch.tv/videos/2954983023?t=4970s) in 148.88 seconds with 1,148 MiB reserved on the RTX 4070 Ti. The result remains in review. No player or motif records were published.

## Evidence and decision

Two errors overlap. In 212 of 1,016 high-confidence RB comparisons the temporal reader classified the cyan RB as the goalkeeper. Elsewhere the primary reader placed the RB on the LCB or the striker on the RDM while the camera supported separate positions. Sampled radar sequences at [5104 seconds](https://www.twitch.tv/videos/2954983023?t=5104s) and [5629 seconds](https://www.twitch.tv/videos/2954983023?t=5629s) show why a single colour reading is risky. These were targeted samples, without a manual identity trace of the whole game.

- Learn colour errors separately for each broadcast from strong original readings aligned with a projected overhead marker. Require 60 correct examples and at least 30 confusions across four ten-second sections, representing at least 10% of eligible examples.
- Before player logs, hold a conflicting assignment when repeated synchronized evidence places two teammates apart. Keep the rejected readings for inspection. This withheld 11 RB and four ST readings. Only those two logs changed. Control decisions were unchanged.
- For replay only, search again using the learned alternatives when the competing colour is separately accounted for. Retain the motion, proximity and cut checks. A short preceding span can connect to an exact desktop observation up to one second earlier when every intervening fill has camera support in the same segment.
- Never count a replay estimate as a touch, win or rating contribution.

## Tests and limits

With 1,285 strong RB readings hidden, 51 direct recoveries had a 95th percentile difference of 0.84 nominal metres from the withheld reading, versus 1.16 for the projected camera alone. The maximum difference was 0.91 m rounded up. This measures a selected subset using correlated inputs. It cannot establish independent pitch accuracy. Shifting either stream by 1.5 seconds in either direction produced no learned pair or withheld readings.

| Browser measurement at 6 Hz | Previous worker | New worker |
| --- | ---: | ---: |
| Missing RB samples | 943 | 838 |
| All missing Siege player samples | 4,982 | 4,855 |
| All eleven shown, including estimates, out of 4,641 live steps | 2,317 | 2,377 |
| Internal RB gaps | 53 | 50 |

The browser still has 385 internal gaps, including 46 for RCB. Counting missing time at passage edges as well gives 614 missing passages. The desktop accepted eight of the ten extra RB paths, including steps 799–855. In the new archive, 26 of 35 joint paths passed native checks and supplied 435 estimates, adding 275 locations beyond the same replay without joint paths. Existing anonymous detections can be joined while preserving their measured coordinates. The previous archive had 244 additions. The browser and desktop use different source records and denominators.

The old saved match is unchanged. Its identity history differs, so copying this cache onto it would be unsafe. New eligible worker runs use the revised export. Independent evaluation on more fixtures and HUD types remains open.

Reproduce from the local validation archives with `python -m siege_ai_v2.check_colour`, `python -m siege_ai_v2.check_colour_worker`, `python -m siege_ai_v2.check_render_visibility colour`, `python -m siege_ai_v2.check_gap_browser --colour` and `siege-studio\build_msvc.cmd test --offline native_joint_audit -- --include-ignored --nocapture`. The [review](validation/colour-review.html), [controls](validation/colour-controls.json), [worker comparison](validation/colour-worker-audit.json) and [browser checks](validation/colour-visibility.json) are local.

