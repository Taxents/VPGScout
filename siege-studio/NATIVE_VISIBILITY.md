# Native replay visibility

The smooth desktop pitch had the same zero-opacity transition as the browser. At the midpoint of a step rejected by the movement limit it drew one fully transparent dot. It also dimmed valid neighbouring observations. The [renderer](src/playback.rs) now shows the nearer endpoint for a broken step. It keeps both samples solid and leaves the discontinuity visible. A player actually arriving or leaving still fades over one sample. The app defaults to Smooth. Raw keeps the original observations.

## Actual renderer tests

The test samples each continuous pair at 10%, 25%, 49%, 50%, 51%, 75% and 90% of the interval. Dim means that at least one of those samples was below 99% opacity. Invisible means below 1%. A pair requires a marker at both ends and a matching ID or accepted playback link. Unresolved absences are outside this metric.

| Archive | Pairs before | Dim before | Invisible before | Pairs after | Dim or invisible after |
|---|---:|---:|---:|---:|---:|
| Saved Atlântico–Siege | 87,720 | 3,699 | 25 | 87,873 | 0 |
| New automatic Siege run | 87,744 | 3,682 | 23 | 87,897 | 0 |
| Noir–ACG | 55,530 | 4,409 | 194 | 55,530 | 0 |

[Original measurements](validation/native-opacity-before.txt) · [Opacity change alone](validation/native-opacity-after.txt) · [Final tests](validation/native-alternating.txt)

## Two IDs alternating at one location

Of 200 occasions where an ID disappeared for a single sample and returned in saved Siege, 13 failed the speed check, 73 had eleven markers already and another 114 had a marker within 1.6 m of the expected position. Adding a twelfth player would compound the error.

The new display rule checks three consecutive observations. Both outer points must belong to one ID and an isolated middle observation to another. Both must be anonymous for the whole run, with consistent keeper status, no simultaneous appearance, no competing neighbour, no cut and no previous link taking either endpoint. Both steps must be plausible and the middle within 1.25 nominal metres of the time-weighted centre. Competing mappings are rejected. Only the next playback ID changes. No point, name, event or player credit is added.

This linked 153 extra steps in saved Siege and 153 in the new automatic run. The two runs share footage. One-sample disappearances fell from 200 to 93 in each. Noir–ACG gained no such links. At 452 × 304, all 328 saved Siege handoffs including 175 earlier ones showed the intended solid fill colour within four pixels of the midpoint. The comparison with both handoff rules disabled had zero. The test operates on the native pitch image before display scaling.

Twelve 6 Hz radar crops each were inspected at [1h23m25s](https://www.twitch.tv/videos/2954983023?t=5005s) and [1h24m33s](https://www.twitch.tv/videos/2954983023?t=5073s). In the first passage the IDs 1726 and 36 alternate near midfield as the radar becomes faint. In the second, a white-shirted runner and moving pitch markings pass behind the overlay. These samples do not verify controller names or all handoffs. The 25, 23 and 194 physically incompatible steps still exist and can still jump.

Reproduce with siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture from the workspace with the local archives present. All 25 tests passed.

[Optimized build](validation/native-release.txt) installed while the app was closed. [Installed executable](dist/siege-studio.exe) SHA-256 893454AB50770791FF2D1999C2A35214FA259DAF22E7E2CFA53203EA60C4A31A. [Backup](backups/visibility-20261213T072839276Z/siege-studio.exe) SHA-256 185670FA84D9D117F3717A45D044EFDB57D374D070A09EA38AAEBF0ECFD121A1. Both hashes were checked after replacement.
