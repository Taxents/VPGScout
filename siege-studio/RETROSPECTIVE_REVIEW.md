# Offline match reconstruction · 13 December 2026

[Compare 13 passages](validation/reconstruction-20261213/compare.html) · [Siege replay](validation/reconstruction-20261213/siege/index.html) · [Noir replay](validation/reconstruction-20261213/noir/index.html)

## What the numbers mean

The browser displayed 23 finite markers on all 48,255 active 30 Hz frames. The table counts 6 Hz samples where every required marker had a reading or a supported reconstruction. A question mark still has a display position but lacks sufficient support. Display estimates are excluded from analysis and do not establish player identity or touches.

| Match | Active samples | Previous all 23 | Current all 23 | All players | Ball | Any weak guide |
|---|---:|---:|---:|---:|---:|---:|
| Siege | 4,767 | 4,575 | 4,648 | 4,674 | 4,696 | 119 |
| Noir | 4,884 | 4,359 | 4,412 | 4,469 | 4,694 | 472 |

No previously supported samples lost support. Camera registration was unavailable for 563 of 829 weak player positions in Siege and 1,020 of 1,821 in Noir. The 30 Hz motion audit detected zero steps over 0.6002 m for players or 1.4803 m for the ball within continuous play. It excludes cuts and treats ball stops separately. Counts of same-team pairs within 0.5 m stayed at 235 and 609 across the rendered subframes. These tests cannot exclude swaps or small errors.

## Reconstruction

1. The primary feed supplied 57,420 time samples at 30 Hz, with body detections at 15 Hz. The saved timeline retains 6 Hz anchors and optional intermediate motion. Both matches were processed automatically throughout. Visual inspection covered selected sequences.
2. A constrained pinhole model estimates camera pose. It assumes fixed azimuth and zero roll. Camera errors also affect foot and height estimates.
3. Player tracklets compete for observations. Only compatible constellations can reconnect across cuts. Time-block cross-validation estimates how much incoming and outgoing velocity should bend a straight interpolation. The solver checks speed, keeper holds and closest approach between samples.
4. Ball reconstruction combines candidate ranking, estimated flight height, goalkeeper evidence and landing cues. During a clearance, future landing evidence can constrain the earlier ascent. The height is inferred.
5. Calibrated pitch detections take priority over nearby radar duplicates. In Noir, 4,305 primary samples had aligned secondary data. Siege had one view. Radar supplies horizontal evidence. Across offsets of ±4 video frames, zero offset gave the smallest median disagreement for both runs and turns on both feeds. For turns the medians were 0.762 m and 0.903 m. Calibration and sample selection depend partly on radar, so this cannot establish the true HUD delay or rule out smoothing.
6. A learned model uses neighboring players and observed motion to estimate missing positions. One-sided estimates can remain uncertain. The implementation uses measured cues, statistical models and constrained fits. Dedicated neural pitch segmentation, a new trained radar detector and a graph transformer remain unimplemented.

## Masked tests

Hide six consecutive 6 Hz observations in intact trajectories. Compare predicted positions with the withheld readings. Values are median horizontal differences in metres. Windows overlap and the readings themselves contain error.

| Match | Players linear | Players reconstructed | Ball linear | Ball reconstructed |
|---|---:|---:|---:|---:|
| Siege | 0.617 | 0.515 | 1.426 | 0.983 |
| Noir | 0.626 | 0.532 | 1.195 | 0.965 |

A separate airborne test withheld a radar point from a height fit. Across accepted trials, interpolation between surrounding radar points agreed more closely with the withheld point than the height fit did. Median differences were 0.42 m versus 0.67 m in Siege and 0.63 m versus 1.00 m in Noir. Projecting an airborne pixel directly to the grass gave 10.90 m and 15.81 m. This supports retaining radar for the footprint. No independent height ground truth was available.

## Reproduce from the workspace root

Use a fresh destination for each rebuild. The local observation cache and optical baseline are required.

```powershell
$validation = "siege-studio/validation"
$lab = "$validation/state-lab-20261213"
$out = "$validation/reconstruction-repeat"
python -m siege_ai_v2.game_state "$validation/optical-final-20261213" $lab $out siege noir
python -m siege_ai_v2.check_continuous_replay $out
python "$lab/lag.py" $out
python "$lab/benchmark.py" $out siege
python "$lab/benchmark.py" $out noir
python "$lab/compare.py" $out
python "$lab/browser.py" $out
python -m siege_ai_v2.check_revision $out
```

[Browser results](validation/reconstruction-20261213/browser.json) · [Siege evaluation](validation/reconstruction-20261213/siege/evaluation.json) · [Noir evaluation](validation/reconstruction-20261213/noir/evaluation.json)
