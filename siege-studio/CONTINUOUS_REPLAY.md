# Continuous replay audit · 13 December 2026

Open [Siege](validation/pitch-first-20261213T133244728822Z/siege/index.html) or [Noir](validation/pitch-first-20261213T133244728822Z/noir/index.html). Each directory includes Review.cmd for the new desktop development build. Compatible new worker runs expose Pitch replay in Match Room. No existing match reports or profiles were rewritten.

## Availability across active gameplay

The [independent replay audit](validation/pitch-first-20261213T133244728822Z/continuity-audit.json) checks the original live mask, every six-Hz sample, all interpolation endpoints, shot boundaries and forecast horizons. The [full results](validation/pitch-first-20261213T133244728822Z/results.json) include detector alignment, masked challenges and source counts. The two fixtures use archived detections. No new video was ingested. A position can be anonymous. None of these counts establishes correct identity through a crossing.

| Simultaneous positions | Siege | Noir |
|---|---:|---:|
| Original active samples | 4,767 | 4,884 |
| All 23 from sensors, allowing camera calibration from nearby frames | 1,290 | 830 |
| Previous pitch-first run with bounded interpolation | 2,584 | 1,299 |
| Current sensor fusion with the original short interpolation | 2,589 | 1,500 |
| Including extended interpolation | 3,486 | 2,750 |
| Including short forecasts | 4,107 | 4,004 |
| At least one unknown position | 660 | 880 |
| All 22 players available, regardless of ball | 4,534 | 4,132 |
| Ball available, regardless of player count | 4,145 | 4,388 |

The longest uninterrupted sequences with all 23 observations or estimates were 329 and 383 samples. The display has 23 markers throughout both live timelines. **Question marks are unknown positions** shown at a nearby reference location. A reference can come from another shot. The furthest reference offsets were 7.2 and 14.7 seconds respectively. Use Hide unknowns to remove them or Source only to remove every estimate as well. In 74 Siege and 243 Noir samples all 23 markers were references. The anonymous passage picker excludes every sample with a question mark.

## How reconstruction works

* Give supported camera detections priority, then use radar and corroborated opposing-feed observations. Recover short HUD fragments with independent support in a neighboring frame. Check team-consistent geometry and propagate camera pan using common foot movement from both teams. One-sided camera propagation ends after three samples.
* Assign all eleven players together within each side. Track forward and backward from the densest frame in the shot. Preserve every original observation. The anonymous replay paths cannot assign names, touches, possession, distance or ratings.
* Link ball candidates across missing detections and penalize disconnected jumps. Short interpolations retain the existing checks. The extra replay layer permits two-sided interpolation across up to six seconds of missing player positions or three seconds for a ball in the same live shot. The ball also resets at marked stops.
* Forecast with damped velocity up to one second for players and half a second for the ball. A player can follow coherent local movement from at least four teammates for up to three seconds. More distant evidence is reference only. Neither viewer interpolates to or from a question mark.
* The published timeline retains support sample indices for the new states. The raw tracker and the profile pipeline never receive overlay positions. Source-only playback snaps to the last actual sample to prevent mixed-source interpolation.

## Reliability and limits

In one-second synthetic blackouts the reconstructed player positions matched 4,463 of 4,908 Siege targets and 3,530 of 4,562 Noir targets within 1.6 pitch metres. These are one-to-one spatial matches to withheld HUD positions. Ball matches were only 38 of 119 and 51 of 116. When the camera remained available and a subset of radar positions was hidden, the ball results were 79 of 119 and 47 of 116. Reference markers receive no credit. The HUD is itself fallible and the mask tests cannot establish true match accuracy.

Across the original active samples, 1,020 Siege and 706 Noir samples lacked both a camera ball reading and a primary radar ball reading. Some shots had no reading anywhere. A camera-centering experiment with 15 nearby transforms from at least five seconds away gave median errors of 7.5 and 6.0 metres on the development timelines and was excluded. Further validation requires independent ball observations through those outages and labeled crossings. Forcing a marker to follow the nearest player would turn a missing ball into a fictitious possession.

## Reproduction

Run these commands from the workspace with the archived fixtures available. Substitute the newly generated directory for FOLDER.

```powershell
python -m siege_ai_v2.build_pitch_first
python -m siege_ai_v2.check_continuous_replay FOLDER
python -m siege_ai_v2.check_revision FOLDER
python -m siege_ai_v2.check_pitch_package
python -m unittest discover -s siege_ai_v2 -t .
$env:SIEGE_REVIEW_DIR=(Resolve-Path FOLDER).Path
siege-studio\build_msvc.cmd test --offline -- --include-ignored
```

634 Python tests and 46 Rust tests passed. Browser and native playback hashes agree at every tick and quarter tick. Both desktop windows launched, responded and closed cleanly. The isolated package tests accepted the matching sources and rejected a different video without replacing the active revision. The installed release is unchanged.
