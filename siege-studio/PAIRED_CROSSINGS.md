# Close encounters on the Clubs radar

When two teammates overlap, choosing the nearest dot independently can swap both players. Siege now compares both possible exits jointly. This is an optional preview in new anonymous radar reports. Open **Close encounters**, choose a passage and replay at half speed. Gold and pink follow the proposed paths. Dashed rings mark estimated samples. Disable smoothing to see only detections.

[Villarreal review](validation/crossing-villarreal.html) · [Mindset review](validation/crossing-mindset.html) · [Noir review](validation/crossing-noir.html)

## What the recording showed

In the [December 10 source around 50m56s](https://www.twitch.tv/videos/2954983539?t=0h50m56s) purple and sky discs converge near the right penalty area. The first preview offers two continuations and three missing positions. At [51m04s](https://www.twitch.tv/videos/2954983539?t=0h51m04s) the sky and pale discs reverse horizontal order. The stricter version abstains from the second encounter. These were sampled radar sequences. The source does not establish a named player at either crossing.

I also compared six successive 6 Hz samples from each feed around each of the two Noir previews with missing positions. At [28m35s on Noir](https://www.twitch.tv/videos/2953157619?t=1715s) a cluster of red markers obscures the path near the penalty area and the [ACG radar](https://www.twitch.tv/videos/2953135352?t=3220s) is too faint to validate the three proposed positions. At [33m44s on Noir](https://www.twitch.tv/videos/2953157619?t=2024s) the pink and mint triangles meet near the centre circle, then pink moves right while mint moves down and left. The preview follows that order. [ACG](https://www.twitch.tv/videos/2953135352?t=3529s) shows two blue triangles merging and then fading, so it cannot independently confirm the exit identities. These are brief sampled comparisons, not full-motion match reviews.

## Decision and failure mode

The colour reader can change its answer at contact. Look for two distinct majority colours on measured flanks and require the endpoint vote to agree when available. Compare the sum of forward and backward prediction errors for both permutations. Reject close scores, missing adjacent measurements, conflicting destinations, cuts, non-live gaps, marker collisions and impossible team counts. Limit extra motion to six missing samples at 6 Hz, with a speed cap of 2.05 nominal metres per tick and a check against linear interpolation. The thresholds are experimental. Only the side with individually coloured markers is eligible.

The original trial followed the wrong exits twice when colours were reversed at Noir sample 3461. Both players turned away. Extrapolating their initial velocities made crossing look reasonable. An incoming colour disagreed with its earlier votes. Tightening endpoint agreement and speed limits removed this failure but also lost genuine opportunities. This sequence is now development evidence. Use fresh games to assess generalisation.

## Measured results

The stress test split 92 continuous pairs within eight radar pixels into new keys, removed one, two or three samples of both players and removed their detector centres. It repeated each test with the two future colour labels reversed. The reference is the original uninterrupted tracker. These trials test consistency only. The same 92 passages recur across gap lengths.

| Recording | Clean accepted / attempted | Wrong exits accepted with reversed colours | Production preview events | Missing samples previewed |
|---|---:|---:|---:|---:|
| Villarreal | 22 / 150 | 0 / 150 | 24 | 51 |
| Mindset | 9 / 78 | 0 / 78 | 13 | 22 |
| Noir | 5 / 48 | 0 / 48 | 4 | 4 |

All 36 accepted clean trials matched their prior keys. Across 138 reconstructed marker positions the mean distance to the withheld detection was 0.89 radar pixels and the maximum was 2.25. Most trials were declined. Before the extra fade estimates, 11 of the 64 previously unresolved close pairs had a candidate with matching incoming keys and colours within three ticks. That comparison and the preview use different inclusion rules. The isolated pairing pass took about 0.06–0.10 seconds per recording from cached measurements.

Browser tests checked 216 timestamps covering all 41 candidate previews, both highlighted paths, dashed rings, source links, unmodified underlying frames, raw comparison and half-speed playback. The motion table, off-ball examples, names, event ledger and ratings do not consume these links. Existing saved reviews were left intact.

## Reproduction

Run from the research workspace with the numeric recording caches and original reports in place.

~~~powershell
python -m siege_ai_v2.check_pair_crossing
python -m siege_ai_v2.check_crossing_reports
python -m siege_ai_v2.check_crossing_browser
python -m unittest siege_ai_v2.test_pair_crossing
~~~

[Numeric audit](validation/pair-crossing-audit.json) · [Browser checks](validation/crossing-browser.json) · [Tracking research](TRACKING_RESEARCH.md)

The next independent check should compare both players against a second synchronized feed or hand-labelled source tracks through turns, overlaps and changes of direction. Score rejected passages alongside accepted ones. Do not use smoother playback as evidence that identity survived.

