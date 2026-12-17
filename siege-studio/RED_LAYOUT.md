# Opponent markers and scoreboard fades

## What the archive showed

A single VOD uses two different opponent colours. On the [earlier game](https://www.twitch.tv/videos/2954983023?t=3900s) a classic opening was enough to recognise the coloured teammate discs. It also switched off the second reader too early. The original replay contained **zero opponent positions** across 4,431 live samples. Red triangles and parts of advertising lines were counted as duplicate orange or green players. The [later game](https://www.twitch.tv/videos/2954983023?t=4970s) uses the regular white opponent markers.

A separate error removed whole teams while the scoreboard faded over play. [At 4,091 seconds](https://www.twitch.tv/videos/2954983023?t=4091s) the pitch and radar stay visible. Conversely, [at 3,973 seconds](https://www.twitch.tv/videos/2954983023?t=3973s) and [4,568 seconds](https://www.twitch.tv/videos/2954983023?t=4568s) the game hides the radar around goals. At [4,292 seconds](https://www.twitch.tv/videos/2954983023?t=4292s) the new half begins. Linking the two sides of those gaps as continuous runs would distort movement and responsibility.

## Changes in the automatic reader

* Keep checking the opponent shape when the opening has little support for white triangles. Require at least 55 clear red formations and five times as many red votes as white. Reject a change of opening frame or inconsistent sample counts. The extra reader uses existing local weights.
* Require agreement between disc shape and colour. Resolve opponent conflicts before trajectory matching and camera registration. Insert red centres on the aligned six samples per second only. Copying these centres into the intervening radar samples would invent evidence.
* Keep the visible scoreboard duration for fixture verification. For tracking only, restore gaps of up to four seconds bounded by one second of live play on both sides. Check grass and scene changes, four reciprocal matches on each side per step, actual motion on each team and large displacements. Leave subsequent restart checks in place.
* Accept single Unicode decimal digits at the existing confidence threshold. The production JPEG reader returned fullwidth ４ frequently and accepted just two readings of 4–0. The sequence check requires three nearby readings. It then rejected 5–0 and every later result. The [source at 83:08](https://www.twitch.tv/videos/2954983023?t=4637s) shows 7–1. No expected result is fed to digit recognition.

## Earlier game, 3,776 to 4,676 seconds

| Replay measure | Original | Red reader | With fade recovery |
|---|---:|---:|---:|
| Tracking samples | 4,431 | 4,431 | 4,611 |
| Teammate positions | 32,664 | 40,644 | 42,957 |
| Opponent positions | 0 | 36,886 | 38,713 |
| At least eight visible per side | 0 | 3,437 | 3,673 |
| All 22 visible | 0 | 164 | 193 |
| Teammate centres matched out of 164 | 105 | 129 | 147 |
| Also correct colour | 101 | 125 | 139 |
| Opponent centres matched out of 171 | 0 | 149 | 159 |

These are display counts including estimates. Sixteen selected radar frames in four passages were labelled by hand. The comparison uses one-to-one assignment within 2.5 radar pixels. Some uncertain markers were omitted. The samples include a known scoreboard failure and come from one archive. They measure local position recovery, with no independent player identity or full-match accuracy claim. The first eight helped develop the change. The next eight were labelled before checking their predictions.

Nine roles had provisional colour links. RM and RDM remained ambiguous. Four separate team resets were detected. The generic VPG tag leaves opponent identity uncertain. The [anonymous replay](validation/red-review.html) omits names, account IDs and scouting credit. The [render audit](validation/red-visibility.json) checks for dimming or duplicate markers between matching endpoints. Coverage for nine linked roles cannot establish eleven-player completeness.


The [final GPU reader pass](validation/transfer-discs/decimal/audit.json) took 67.8 seconds for 900 seconds of video and reserved 1,020 MiB in PyTorch. It covered ingest, scoreboard, detection and replay generation. It excludes the full camera and tactical worker. The [board log](validation/transfer-discs/decimal/board.json) contains 22 successful 4–0 readings and all eight increments. The [independent scoreboard check](validation/transfer-discs/score-readings.json) sampled every three seconds. A confirmed change timestamps the scoreboard observation. Goal attribution requires other evidence.


## Atlântico–Siege, 4,970 to 5,870 seconds

The [complete worker](validation/hud-worker.json) processed 900 seconds in 150 seconds on the RTX 4070 Ti, including download and camera analysis. PyTorch reserved 1,148 MiB. This is one run at approximately six times real time. Throughput over an entire league is unmeasured. Twenty scoreboard interruptions accounted for 126 restored tracking samples, or 21 seconds. The score remained 0–1. Independent radar validation remains false. The private queue copy finished in review with zero player statistics and zero club motifs written.

| Browser measure | Prior | Revised |
|---|---:|---:|
| Tracking samples | 4,641 | 4,767 |
| All eleven Siege roles present | 2,594 | 2,771 |
| Missing role samples | 4,546 | 4,208 |
| Missing passages including edges | 642 | 532 |
| RCB missing passages | 89 | 66 |
| RCB absent samples | 696 | 645 |
| No Siege markers | 132 | 132 |

[Common timestamps](validation/hud-compare.json) gained 459 positions and lost 56 as path boundaries changed. RCB gained 83 and lost 11. New tracking time supplied a further 1,321 positions, including 105 RCB. The [browser replay](validation/hud-review.html) still has 645 missing RCB samples. Its 1,707 estimated RCB positions must remain separate from the 2,415 raw positions. The [browser test](validation/hud-visibility.json) found no dimming or duplicates between matching endpoints. That test cannot verify the occupant of a position.

The [native desktop test](validation/hud-rust-all.txt) counted 1,304 home and 1,254 away locations in the previously blank intervals and checked 2,917 linked midpoints including their boundaries. Thirty Rust and [469 Python tests](validation/test-hud-all.txt) passed. This work applies to newly analysed footage. Existing saved analyses were left in place.

## Reproduction

Run the following modules from the project root using Python with the local models. The stream tests require a working public archive and GPU. Preserve earlier validation folders before repeating the worker.

* `siege_ai_v2.check_board_sequence` for the separate score sample.
* `siege_ai_v2.check_red_layout --probe` for the original timing, all eight scoreboard changes and anonymous replay.
* `siege_ai_v2.check_live_worker --radar --paired` followed by `siege_ai_v2.check_hud_replay` for the isolated complete worker and common sample comparison.
* `siege_ai_v2.check_render_visibility hud` and `siege_ai_v2.check_render_visibility red` for local browser tests.
* `siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture` for the native tests with the fixture archives.

