# Replay continuity on ATLANTICO CF versus Siege

[Open the replay](validation/clubs-motion.html) and select **Estimate details** on a frame with dashed markers. Each entry gives the anonymous track or symbol and both bounding frame numbers. Turn off **Smooth playback** to view recorded observations. This upgrade applies when generating new lineup reports. Existing saved reports retain their original rendering.

The source is the [fixture 1658021 recording](https://www.twitch.tv/videos/2954983023?t=1h22m50s). These checks reuse 5,400 recorded radar samples at 6 Hz from a single fixture. They do not independently establish player names, true locations, game-wide accuracy or incident responsibility. No new video was reviewed for this test.

## Hiding known positions

[Masked replay results](validation/masked-motion.json) compare withheld positions with estimates in pitch metres. Each trial hides one continuous visible interval at a time per block. The test retains the original association on either side. Each duration uses different intervals. Real missing dots can be harder, particularly in crowds. The table shows accepted intervals and the 95th percentile across recovered points.

| Missing samples | Team accepted | Team error | Opposition accepted | Opposition error |
|---|---:|---:|---:|---:|
| 1 | 1,452 / 1,457 | 0.84 m | 1,293 / 1,464 | 0.87 m |
| 3 | 844 / 851 | 1.00 m | 746 / 866 | 1.04 m |
| 6 | 59 / 493 | 1.03 m | 61 / 521 | 0.98 m |
| 12 and 24 | 0 / 330 | — | 0 / 406 | — |

The live association code already breaks anonymous opponent tracks after two missing samples at 6 Hz. Longer opposition tests only measure the interpolation component with supplied anchors. In the actual replay only 13 team gaps extended beyond three samples, all four samples long. The report estimates 1,812 team positions, 1,092 opposition positions and seven ball positions. The ball trial accepted 83 of 332 single-sample gaps with a 1.02 m 95th percentile. It rejected every longer gap.

A cubic curve helped with long unfiltered gaps. On the stable paths eligible for longer fills, linear interpolation won five of six comparisons at four through six samples. The worker uses the curve to detect disagreement and draws the linear path only when the two estimates remain close. Contacts stop ball animation. Estimates never feed the action ledger.

## Removing the colour cues

[Association checks](validation/anonymous-motion.json) feed 34,872 labelled marker observations through the anonymous triangle tracker after stripping colours and sorting by location. Restoring colours for scoring reveals 72 inconsistent links, including 43 across gaps. The prior display rules showed 39 conflicting and 2,740 agreeing gap joins. Requiring motion on both sides and excluding nearby rivals reduced that to eight conflicting and 1,523 agreeing joins. This costs continuity. A reverse pass alone caught 14 of 72 conflicts. Longer anonymous joins remain experimental because three of 117 proposed links conflicted. Colour classification itself can fail.

Next validation requires independent human annotations of crossings and contact sequences from other fixtures, separate visibility and identity scores, and testing without preserved anchor IDs. No rating or named action should rely on these experiments.

## Reproduce

Run from the workspace with the recorded radar-worker fixture available.

```powershell
python -m siege_ai_v2.motion_bench
python -m siege_ai_v2.check_anonymous
python -m siege_ai_v2.check_motion
python -m unittest discover -s siege_ai_v2 -t . -p "test_*.py"
```

[Browser smoke results](validation/clubs-motion.json) include the older overlapping midpoint comparison for continuity with earlier reports. Use the masked replay results above for the estimate error. [Python regression log](validation/test-motion-v2.txt).
