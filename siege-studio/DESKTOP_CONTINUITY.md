# Desktop radar continuity

## A visible dropout with no missing timestamp

An anonymous body could change tracker ID between two consecutive observations. Smooth playback dimmed the outgoing point and the incoming point independently. The middle of the step then contained two translucent markers instead of one solid marker. This can happen when the camera recovers a fading radar marker. It is separate from the problem of a long stretch with no observations.

For example, the saved [Atlântico–Siege footage at 1h23m08s](https://www.twitch.tv/videos/2954983023?t=4988s) switches from ID 14 to 1714 at sample 113. Positions change from (75.23, 21.81) to (75.72, 21.47). At [1h23m30s](https://www.twitch.tv/videos/2954983023?t=5010s) ID 1733 changes to 42 at sample 242. The two positions are (55.14, 10.32) and (54.12, 8.98). Eight radar samples were inspected across these two examples. The radar dims substantially and some markers are hard to distinguish. This limited check cannot establish roster identities or full-match accuracy.

## Renderer change

During preparation the [desktop renderer](src/playback.rs) can link adjacent anonymous endpoints on the same side. It requires observed neighbours on both flanks, consistent keeper status, no nearby rival, no cut, no conflicting occupancy and compatible forward and backward predictions. It excludes any ID with a recorded name. A link changes only the display destination of an interval. The raw sample IDs, positions, ball path, scouting records and events are unchanged.

## Before and after

The [native regression test](validation/test-handoffs.txt) prepares the same loaded frames and cache twice with the additional rule disabled and enabled. A track ending counts a visible dot with no compatible continuation on the next continuous step. Endings can be legitimate. They are a diagnostic of visual interruptions and do not measure identity accuracy.

| Recording | Endings before | Endings after | Joined |
|---|---:|---:|---:|
| Saved Atlântico–Siege | 2,220 | 2,045 | 175 |
| Separate worker processing of the same match | 2,347 | 2,157 | 190 |
| Noir Nexo–ACG Prolific | 2,613 | 2,610 | 3 |

The test checked nine times inside every joined step for a single solid point following the original endpoints. For all 175 saved Siege joins it also rendered both versions of the actual pitch at 452 by 304 pixels with overlays off. The intended full-strength marker colour appeared within four pixels of the midpoint at 175 of 175 joins, previously zero. This exercises the pitch drawing code before operating-system scaling. The camera cache alone retained its 62 links. The 22 desktop tests include negative cases for named players, cuts, crowds, abrupt reversals and keeper conflicts.

Reproduce from the workspace with the local archives present using siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture. The recorded worker runs and saved playback cache were left in place. The small gain on Noir shows that this rule does little for a broadcast without consecutive compatible observations. Longer interruptions and off-ball identity in congestion remain open.

The [installed release](dist/siege-studio.exe) SHA-256 is 185670FA84D9D117F3717A45D044EFDB57D374D070A09EA38AAEBF0ECFD121A1. The [previous executable](backups/handoffs-20261213T045452501Z/siege-studio.exe) was backed up and both file hashes were checked.
