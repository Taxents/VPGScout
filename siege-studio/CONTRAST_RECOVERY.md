# Recovering movement when the radar fades

[Automatic Villarreal report](validation/contrast-automatic/lineup.html) · [Mindset](validation/contrast-mindset.html) · [Noir](validation/contrast-noir.html) · [Measurements](validation/contrast-results.json) · [Browser checks](validation/contrast-browser.json)

The reader discarded both teams whenever fewer than six opponents cleared the strong red contrast threshold. On Villarreal, 987 of 5,451 live samples failed the full selection rule. Of those, 683 still had at least seven strong coloured candidates. Some are false detections. In [the recording at 51m38s](https://www.twitch.tv/videos/2954983539?t=3098s), a full-size player runs behind the faint radar. Relaxing the threshold for every detection would expose the viewer to that background motion.

## Playback rule

The [additional pass](../siege_ai_v2/contrast_paths.py) uses cached peaks on the same timeline. It requires a continuous sequence of unique mutual nearest neighbours, at least five plausible red markers throughout, two measured samples at each end and up to 18 missing samples. It rejects competing links, broken signals, colour conflicts, collisions, implausible motion, cuts and inactive play. Strong coloured landmarks must agree. Each added location comes from a peak. It is still an estimate because the original selection or tracking rule rejected it.

The [viewer](../siege_ai_v2/solo_radar.js) adds these paths to normal smoothed anonymous playback and follows the return key for interpolation and trails. Turn off smoothing to remove all estimates. The optional close encounter preview uses its own hypotheses in isolation. Original frame keys, ball samples, player attribution, coverage statistics and event inputs stay unchanged. Previously published reports and the native named-player replay are unaffected.

## Evidence

| Recording | Linked passages | Estimated marker samples | Absolute changes in displayed counts before / after |
|---|---:|---:|---:|
| Villarreal | 109 | 723 | 5,940 / 5,754 |
| Mindset | 26 | 149 | 4,772 / 4,720 |
| Noir | 15 | 38 | 4,060 / 4,030 |

Count changes sum the absolute difference in marker count per side between adjacent samples across the entire recording. This includes stoppages and can miss identity switches. It fell by 1.8% overall. In 25 previously blank Villarreal samples at least one path returned. Only four additional samples across all recordings reached 22 visible markers. This is a limited improvement. The largest remaining deficit is individual coloured triangles when red opponents remain clear.

The longest Villarreal recovery spans 17 samples from [54m22s](https://www.twitch.tv/videos/2954983539?t=3262s). Six sampled source crops show a faint red triangle moving right and then slightly upward along the recovered route. This is a location check only. The report writer reproduced all 109 links using the automatic streaming cache, with unchanged base frames and ball.

In 256 simulated fades of 7, 10 or 14 samples, only the red contrast channels were attenuated. The original detector positions and scores remained available. Of 1,380 links with matching reference endpoints available, 1,377 rejoined the same original key. Three crossed a pre-existing break and remain unresolved. All 14,824 comparable measured positions on the same-key links matched the cached centres. This tests association under a colour change and cannot establish detection accuracy on genuinely faded pixels.

The extra CPU pass took 0.58–0.67 seconds per recording from cached arrays. Chrome checked all 910 estimated positions, the midpoint at every return, raw mode and unchanged original frames. The full Python suite passed 395 tests.

~~~powershell
python -m siege_ai_v2.check_contrast
python -m siege_ai_v2.check_contrast_browser
python -m unittest siege_ai_v2.test_contrast_paths
~~~

