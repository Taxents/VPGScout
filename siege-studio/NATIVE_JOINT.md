# Camera and radar recovery on the desktop

The installed desktop now draws the supported part of the [RCB passage](https://www.twitch.tv/videos/2954983023?t=5464s) in Smooth mode in the saved Atlântico CF vs Siege replay starting at 4970 seconds. Look around 08:14 into that replay. Raw playback keeps the original gaps. The extra path ends at the last confirmed sample before the cut.

The [worker exporter](../siege_ai_v2/desktop_motion.py) adds optional joint paths to the checksum-bound playback cache. The [desktop](src/playback.rs) validates the source, explicit track endpoints, agreement times, continuity, keeper status, conflicting names, available slots, speed and competing occupancy. It can reuse a short anonymous camera fragment only if the entire fragment falls inside the path and consistently agrees. Measured positions retain their coordinates. New positions and associations stay in the display layer.

## Stored replay and automatic job

Of 27 browser paths, two lacked exact desktop endpoint matches. The renderer accepted 18 of 25 candidates for each tested revision. The accepted paths cover 321 estimates including positions already represented in playback. The net increase is 244 positions per revision. The two revisions share one broadcast.

At sample 2967 the old pitch had a full-strength red marker near the expected midpoint in 7 of the following 58 intervals. The new renderer has one at all 58. These pixel checks use a 452 × 304 pitch before operating-system scaling. The test also checks unique IDs, motion at three intermediate times, preservation of existing observed positions, and no more than eleven markers on either checked team row. It does not prove controller identities.

The [fresh isolated GPU job](validation/native-joint-worker.json) took 153.88 seconds for 900 seconds of footage and kept the match in review. The cache content matched the recomputed candidate except for the source checksum. Each checksum matched its own analysis file. Only coverage and benchmark fields differed between those analysis files. The camera, control, player and match evidence files matched byte for byte.

[All 430 Python tests](validation/test-native-joint-python.txt) and [27 Rust tests](validation/native-joint-installed.txt) passed. The installed saved replay matched the expected display tracks at all 5,400 samples. The native opacity audit found zero dimmed, invisible or duplicated markers among 88,134 matched pairs. There are still 25 discontinuities and 1,844 endings without a linked destination. This measure includes genuine disappearances. The UI was tested through the renderer and run loader, without launching a live background queue.

## Installed artifacts

The app was closed for installation. The original match report and live database were left untouched. [Previous executable](backups/joint-20261213T074512845Z/siege-studio.exe) and [previous cache](backups/joint-20261213T074512845Z/playback.json) were backed up. Both backups and both replacements were checksum-verified.

| Artifact | SHA-256 |
|---|---|
| [Executable](dist/siege-studio.exe) | 7918F25A30F27EF5C9D056F43A5F78F27764DCFCCC5E5F15BAD0EB14B54DF705 |
| [Saved cache](dist/playback-cache/auto_1658021_atlantico_cf_vs_siege_at_4970.json) | 04C98A5044024755C24EF489A494EF8EB9C249E714143ABBC387E48250CEA727 |

For the archived comparisons use python -m siege_ai_v2.check_native_joint and siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture. The offline check recomputes the original revision from its own source-bound numeric evidence. The automatic job uses the worker's own observations.
