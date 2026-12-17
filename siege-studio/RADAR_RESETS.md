# Position resets and false detours

## What the camera shows

On VPG 1658021 the short disappearance of the HUD has different meanings at different times. Around [5,291 s](https://www.twitch.tv/videos/2954983023?t=5291s) the dim radar still shows players moving. Around [5,529 s](https://www.twitch.tv/videos/2954983023?t=5529s) the HUD disappears and the positions reset. Interpolating through the second passage can create false movement. The first is still an open tracking problem.

Sampled full-pitch frames before, during and after each detected change in the [original broadcast](https://www.twitch.tv/videos/2954983023?t=4970s) show changes in setup. These are inspection points for an analyst. They do not determine the reason for the stoppage or who last touched the ball.

| VOD comparison | First missing sample at 6 Hz | HUD returns | Supporting colours |
| --- | ---: | ---: | ---: |
| [5,035 s](https://www.twitch.tv/videos/2954983023?t=5035s) | 397 | 400 | 4 |
| [5,203 s](https://www.twitch.tv/videos/2954983023?t=5203s) | 1405 | 1408 | 4 |
| [5,288 s](https://www.twitch.tv/videos/2954983023?t=5288s) | 1918 | 1921 | 3 |
| [5,317 s](https://www.twitch.tv/videos/2954983023?t=5317s) | 2091 | 2094 | 3 |
| [5,369 s](https://www.twitch.tv/videos/2954983023?t=5369s) | 2403 | 2410 | 3 |
| [5,529 s](https://www.twitch.tv/videos/2954983023?t=5529s) | 3363 | 3369 | 7 |

## Automatic boundaries

For a supported coloured-disc radar, require 2–9 consecutive samples with at most two strong opposing markers between flanks with at least seven. Confirm the same colour repeatedly on each side. Require three or more colours to change positions beyond the existing playback envelope of 12 nominal metres per second plus 1.1 metres of localization allowance. This is a conservative engineering threshold for this HUD. A fade alone or a single colour swap cannot split a passage.

The balanced radar route adds both boundaries before the camera contact and lineup passes. The world, native cache and browser inherit them. The viewer labels the missing interval and links the source. All live samples still count in coverage.

The [worker comparison](validation/reset-comparison.json) shows 14 player paths crossing the suspected resets before and zero after. No movement example, control span or turnover straddled these boundaries in either run. The event count remained 24. Internal interruptions changed from 385 to 332 largely because interruptions at a reset are now passage edges. Total missing samples rose from 4,855 to 4,877. This is a correction to what is drawn. It does not demonstrate improved recall. [Chrome](validation/reset-visibility.json) verified the labels and links for 66 affected role passages across 11 slots, with all 4,641 live steps retained.

## Isolated readings inside play

At [5,521 s](https://www.twitch.tv/videos/2954983023?t=5521s), compare the goalmouth marker with the old trace at sample 3335. The old reading put the keeper 12.2 nominal metres away between two identical positions 1.67 seconds apart. The worker now checks for an implausible departure and return within a single segment. It removes the suspect sample from the search, checks each reader's timing against ±1.5 seconds, requires a supported alternate path on both sides, and vetoes competing nearby readings or a teammate occupying that path. The original remains inspectable in Raw mode. Only the replay may interpolate the missing point.

To reproduce locally use `python -m siege_ai_v2.check_radar_resets` and `python -m siege_ai_v2.check_render_visibility reset` on the isolated validation archives. The [reset replay](validation/reset-review.html) and [coverage report](validation/reset-visibility.json) are separate from the user's saved run.


## Final worker and renderer verification

The [fresh isolated worker](validation/excursion-worker.json) processed 900 seconds in 148.24 seconds on the RTX 4070 Ti. No player or motif rows were published. The [comparison](validation/excursion-comparison.json) shows that two LM readings at 2983 and 3313 and one GK reading at 3335 were held. The alternate positions are estimates. All four separate time-shift controls yielded no exclusions. The native renderer test loaded the worker's own archive, checked all 12 cut edges and verified one opaque estimate at each of the three positions and one continuous marker through each adjacent midpoint.

After both changes, the [browser audit](validation/excursion-visibility.json) counted 4,865 missing player samples and 2,385 fully represented team samples out of 4,641. There are 328 internal interruptions, 42 for RCB. The 24 control events are still review evidence. No inference about general accuracy across leagues follows from this fixture alone.

Run `python -m siege_ai_v2.check_excursions`, `python -m siege_ai_v2.check_render_visibility excursion` and `siege-studio\build_msvc.cmd test --offline reset_and_excursion_audit -- --include-ignored` with the local archives. [Open the latest replay](validation/excursion-review.html).

