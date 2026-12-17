# Following players through radar colour fades

The [latest replay](validation/handoff-review.html) uses the isolated automatic worker on Atlântico CF vs Siege, fixture 1658021. In Tracking checks choose **Camera to radar handoffs** for the two RCB passages or **Motion through colour fades** for the other 22. Switching to Raw removes these estimates. The older match in the user's library remains unchanged.

## Source comparisons

- [RCB at 5,093 s](https://www.twitch.tv/videos/2954983023?t=5093s). Samples 737–775 bracket 37 missing positions. The overhead marker supplied 25 selected readings and the two sources overlapped at four times. Ten samples are interpolated, including six consecutive positions where the camera projection is unavailable. The path is an estimate throughout.
- [RCB at 5,343 s](https://www.twitch.tv/videos/2954983023?t=5343s). The projected camera marker covers the first seven missing steps. At 2245 the radar and camera agree, then the radar follows the disc to 2255. The native world omits that isolated endpoint. Six further samples in the same segment lead to the next exact desktop observation at 2261. The desktop exporter requires at least 75% matching temporal positions on this extension, including both ends, with no conflicting track or cut.
- [RB at 5,520 s](https://www.twitch.tv/videos/2954983023?t=5520s). Between samples 3300 and 3346, 32 paired disc centres and 16 camera confirmations support the 45 estimated samples. The marker changes direction, so a straight line between the endpoints would miss the wide movement.

The source review used sampled radar sequences. These checks do not constitute an independent manual identity trace of either half.

## Association rule

The two local models can agree on a circular marker's centre and disagree on its colour. Pair the centres by reciprocal proximity. Require original anchors on both flanks of the gap and check for a continuous route using velocity, turning and available teammates. A strongly conflicting colour requires the corresponding player to be accounted for elsewhere. Reject occupied locations, competing routes, camera disagreements, disputed intervals and unsynchronized streams. The two readers share a HUD and can share mistakes.

Where there is no adequate centre path, test a sequence of overhead marker readings and temporal radar sightings. Require overlap, camera and radar support, a speed bound, and position checks against nearby teammates. Gaps between readings over four steps require camera support on both sides, at least two overlapping sightings and limited displacement. No unobserved span exceeds six missing samples. Both methods run after the evidence and control passes. Estimates carry zero observation confidence.

## Fixture results

| Browser at 6 Hz | Before | After |
| --- | ---: | ---: |
| All 11 Siege roles visible out of 4,641 live steps | 2,385 | 2,594 |
| Missing player samples | 4,865 | 4,546 |
| Internal interruptions | 328 | 304 |
| Missing RCB samples | 749 | 696 |
| Internal RCB interruptions | 42 | 40 |

The [worker](validation/handoff-worker.json) took 148.65 seconds for 900 seconds of video with 1,148 MiB reserved. The [browser checks](validation/handoff-visibility.json) verified the 319 estimates and the Raw toggle. The [native renderer](validation/native-handoff-all.txt) followed 14 paths including both RCB recoveries and showed 152 additional positions. Its stricter endpoint and occupancy requirements prevent some browser estimates reaching the desktop. The underlying world frames and tracking remained unchanged. The camera, control and player logs matched byte for byte. The result remains in review, with zero player or club publication.

## Controls and limitations

[Masking the named track](validation/disc-path-controls.json) for one, two, four or six seconds yielded 0.84 nominal metres at the 95th percentile in each duration group. For six seconds 211 of 305 eligible windows were recovered. The maximum difference was 5.27 metres. Both readers still see the HUD. Shifting either stream by ±1.5 seconds yielded no accepted paths.

[Simulated sensor handoffs](validation/handoff-controls.json) hid opposite ends of each input with a short overlap. At 38 steps, 436 of 1,107 attempts succeeded. The 95th percentile difference was 1.10 nominal metres. The largest difference across all durations was 4.33 metres. These overlapping tests compare selected recoveries against strong original tracker positions. They cannot establish accuracy when the original tracker fails. Test other fixtures and independent annotations before promoting any derived player credits.

Run `python -m siege_ai_v2.check_disc_paths`, `python -m siege_ai_v2.check_sensor_handoff`, `python -m siege_ai_v2.check_disc_worker --handoff`, `python -m siege_ai_v2.check_render_visibility handoff` and `siege-studio\build_msvc.cmd test --offline disc_motion_audit -- --include-ignored --nocapture` with the local archives.

