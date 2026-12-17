# Following short losses and the opening colour reveal

## Short gaps

The short-path solver estimates velocity on both sides of a loss between one and six samples long. It limits curvature and checks teammate separation continuously between samples. A competing colour must have a separate, strong location elsewhere. Unresolved collisions reject both proposals. Both endpoints need confirmation, and at least one observation inside the gap must corroborate the path. Only the replay can use these estimates.

[Withheld position test](validation/short-mask.json) masks one player on observed second-half stretches of Atlântico–Siege. The wrong-exit test swaps the far end and its following observations with a nearby teammate, keeps the original segment label and hides the competitor from the motion check. This tests a specific association error on real 11v11 movements. It cannot certify player names or recoveries in genuinely invisible periods.

| Test | Correct continuations accepted | Wrong exits accepted | 95th percentile error on accepted positions |
|---|---:|---:|---:|
| Motion only | 2,291 / 4,761 | 4 / 719 | 0.98 m |
| Staggered radar checks | 2,020 / 4,761 | 0 / 719 | 0.99 m |
| Camera and radar checks | 2,666 / 4,761 | 0 / 719 | 1.01 m |
| First half, both readers | 1,923 / 3,627 | 0 / 432 | 0.97 m |
| Earlier red-triangle game, first half, radar only | 1,685 / 4,224 | 0 / 348 | 0.94 m |
| Earlier red-triangle game, second half, radar only | 1,805 / 4,055 | 0 / 522 | 0.94 m |

The [additional checks](validation/short-holdout.json) followed development on the later game's second half. Windows can overlap. Both games are from the same archive. The reference locations come from the original radar. Seven accepted sample errors exceeded two metres across the two Atlântico halves. Independent identity labels remain necessary.

The [worker](validation/short-worker.json) added nine short passages, 26 estimated samples in the [browser replay](validation/short-review.html) and six net additional locations in [desktop playback](validation/short-native-all.txt). The RCB trials at [5,299 seconds](https://www.twitch.tv/videos/2954983023?t=5299s) and [5,712 seconds](https://www.twitch.tv/videos/2954983023?t=5712s) each added three positions. The brown marker moves near or behind a triangle. Source crops were checked across each passage. The desktop verified 24 intermediate points across these two paths. The player log, control file and ball evidence were byte-identical to the previous worker output.

## Opening rings

The [opening](https://www.twitch.tv/videos/2954983023?t=4986s) starts with eleven black rings. Studio already used those positions to connect the lobby to the reveal, then displayed an empty team until colours appeared. The new pass follows actual ring centres through the reveal and checks each against the first repeated observations of its assigned colour. Formation positions alone cannot supply replay coordinates. Proximity to the detected ball allows a brief occlusion of the ring. A missing, conflicting or weak reveal leaves the role unresolved. Ball positions require both phases of the reader to agree on a single continuous path into a known ball observation.


[Final worker pass](validation/opening-worker.json) processed 900 seconds of footage in 151.9 seconds. Ten roles were recoverable in the [browser replay](validation/opening-review.html). The RDM reveal had just one clear reading. The CAM ring was briefly under the ball. The browser added 91 role samples, including five CAM estimates between sightings, and eight new ball positions. Nine kickoff ball positions are now present. [Desktop playback](validation/opening-native-all.txt) accepted 81 role samples across frames 100–108. The desktop skips goalkeeper extensions under its existing keeper rule. The [browser checks](validation/opening-visibility.json) verified the raw toggle and evidence on all ten paths. No player, ball or control evidence file changed. All results remain review-only.

After both changes, missed role samples across the browser replay fell from 4,160 to 4,043 and missing passages fell from 531 to 522. Of those, RCB still has 582 missing samples across 63 interruptions. The completed checks cover [497 Python tests](validation/test-opening-all.txt) and 33 native tests. Existing saved runs and production data were left unchanged.

To reproduce the numeric comparisons run `python -m siege_ai_v2.check_short_motion`. The real worker test is `python -m siege_ai_v2.check_live_worker --radar --paired`. The browser audit uses `python -m siege_ai_v2.check_render_visibility opening` with the worker's lineup HTML copied to `validation/opening-review.html`. The two validation games share a public archive. Broader independent camera, colour and player-name validation is still required.

