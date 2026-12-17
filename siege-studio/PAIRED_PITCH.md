# Which positions can the desktop pitch trust?

The [tracking research](TRACKING_RESEARCH.md) led to a direct test of the camera tracker. The question was whether its points land near the players shown in the opponent's broadcast at the same instant. A stationary or badly registered reconstruction can look smooth and still fail this test.

## VPG fixture 1664581

[Noir feed](https://www.twitch.tv/videos/2953157619?t=1480s) · [ACG feed](https://www.twitch.tv/videos/2953135352?t=3015s) · [Paired method](SHAPE_TRANSFER.md)

The local worker processed the public match at 6 Hz, including both halves. Two tests used a temporary copy of the job database. The live league database, previous run files and installed weights stayed untouched. Each test included locating the kickoff, reading the two lobbies, matching the score clocks, checking motion and producing the review. The in-game tags NXO and TBE still prevent automatic acceptance as a verified VPG fixture.

## Reconstruction decision

The original camera positions and the version with improved track continuity both failed the timing check. In the first case 67 of 4,033 estimated player positions agreed within 1.6 nominal pitch metres, compared with 82 when the other feed was 1.5 seconds early. The second version scored 79 of 6,368, compared with 110 early. Increasing the number of tracked bodies made the pitch look busier without fixing the geometry.

For this layout the primary feed already contains a much stronger location signal. Use anonymous triangles and discs from its radar. Require opposing lobby evidence, the same primary source, plausible periods, two time-aligned passages and separate shape controls for both sides in both halves. The away broadcaster can be primary. Preserve the observed broadcast coordinates and map team membership through the lobby side. Avoid inferring who is defending which goal.

Each desktop observation must be a measured marker in a continuous fragment of at least three observations. Split at non-live play, cuts, long gaps and implausible steps. Reject repeated keys, positions outside the HUD and groups above eleven. Use the existing native player interpolation at display time. A gold marker must have a plausible adjacent sample before it can appear as a possible ball. Withhold control, personal actions, tactical coordinates relative to the attack, named grades and team conclusions. Scoreboard changes stay visible.

## Where the camera helps

The optional **Camera estimates with smoothing** control in the anonymous lineup replay projects coloured overhead markers using opposing feet aligned to strong radar discs. The model learns perspective from early frames. A new frame needs at least six supporting opponents, and projected positions need stable neighbouring frames. The remaining footage must pass timing and reversed-team checks on visible triangles. A path can extend an existing fragment by up to three seconds after two clear anchors. Any conflict with another marker, a competing path, or a full team stops recovery. A one-ended extension carries no personal identity. Disable the option to inspect the original motion.

At [37m15s on Noir](https://www.twitch.tv/videos/2953157619?t=2235s), a white-shirted runner and a red-shirted opponent move together near the lower touchline as play advances. The radar blends into the pitch. The [other feed](https://www.twitch.tv/videos/2953135352?t=3741s) also has a very faint radar. The proposed three-second continuation starting at sample 4533 has only two matches in seven comparisons with five or more opposing-feed markers. This is a poor basis for a named defensive assignment. A shorter passage [near 28m43s](https://www.twitch.tv/videos/2953157619?t=1723s) has seven matches in seven comparable samples in the retained trial. The visual check used short sampled sequences. Neither example establishes who made contact.

## Interpreting the measurements

The narrow test requires supported sections, five to eleven markers per side in the other feed, and available comparisons 1.5 seconds early and late. It uses one-to-one assignment and also tries the opposite team. The broader test accepts timed sections without checking how well their shapes agree. It only requires five to eleven detections on the side under evaluation. It records emitted positions, testable positions, opposing detections and agreement when the opposing feed has eleven detections. Missed detections in either view affect the comparison.

These are two encodings of the same game HUD. Both share systematic errors. The opposing reader also used first-half paired examples for training. Treat even second-half agreement as a development diagnostic on one match. Reserve separate fixtures and human identity annotations before crediting actions. Keep a count of unresolved time alongside every agreement percentage.

## Results from the automated queue

[Open the new replay](validation/continuity-noir-20261213T113644Z/auto_1664581_noir_nexo_vs_acg_prolific/lineup.html) · [Queue benchmark](validation/continuity-noir-20261213T113644Z.json) · [Narrow comparison](validation/continuity-noir-20261213T113644Z/cross-check.json) · [Broader comparison](validation/continuity-noir-20261213T113644Z/broad-comparison.json) · [Camera checks](validation/continuity-noir-20261213T113644Z/camera-positions.json)

| Test | Camera baseline with continuity checks | Anonymous radar |
|---|---:|---:|
| Positions agreeing within 1.6 m on 379 shared samples | 79 / 6,368 | 4,877 / 6,483 |
| Broader timed comparison | 689 / 45,607 | 31,652 / 47,898 |
| Of those, other feed has eleven markers on that side | 133 / 6,971 | 6,739 / 7,733 |
| Broader first half | 355 / 23,438 | 16,570 / 24,203 |
| Broader second half | 334 / 22,169 | 15,082 / 23,695 |
| End-to-end wall time | 530.66 s | 493.64 s |
| Peak PyTorch reserved memory | 1,076 MiB | 1,076 MiB |

Of 66,966 positions emitted during the clock-aligned periods, 19,068 were outside the broader comparison because the opposite feed lacked a usable count. The second half's lower agreement merits more work. For a subset with data in both time directions the new method had 16,946 matches, versus 1,772 early and 1,843 late. The GPU measurements cover one job on this machine each. Timing includes network variability. Camera detection still took roughly 157 seconds and appearance extraction another 71 seconds.

The full worker found 57 isolated candidate sightings. The experimental camera extension passed its clear-marker test on 1,639 of 1,991 projections. The live worker checks overhead colours only when five or more primary triangles are available. It proposed 117 estimates in 20 paths. On the broad test only 30 of 58 comparable estimates had support. The earlier saved-input experiment with 363 estimates had 100 of 176. The current worker did not propose the weak sample 4533 passage described above. Chrome checked the rendered ring position of every estimate in both versions, navigation, default visibility and return to unmodified measurements. No profile rows were published.


## What still flickers

The [native replay test](validation/paired-pitch-final.txt) loads the exported job through Studio's Rust reader. It checks every measurement, uniqueness and the team count, and samples the player layer between source frames. It found 1,441 home and 666 away interpolated positions. All short gaps bounded by the same track were filled. The raw pitch had no flagged jumps within those fragments. Splitting a track can conceal a jump in this metric.

The separate count test sums the deficit against the smaller count on the two immediately adjacent samples in uninterrupted play. It found 133 home and 63 away missing marker slots at isolated dips. The renderer still encountered 1,315 home and 740 away endings without an immediate continuation. These include real loss of visibility. They are not counts of unique people or confirmed swaps. Only 148 of 4,884 live samples showed all 22 players after interpolation. Before interpolation, 72 samples spread over 42 of 828 live seconds contained both all players and a ball candidate.

The next useful experiment is to test lost fragments against a second continuous feed with the first feed deliberately masked. Measure how often both endpoints and the intervening movement match, separate teammates crossing from same-player returns, and test the entire decision on a different fixture. Increasing the interpolation timeout cannot resolve which teammate emerged from a collision.

### Reproduce on retained numeric observations

Run from the workspace with the validation archives present.

```powershell
python -X utf8 -m siege_ai_v2.check_noir_world continuity-noir-20261213T113644Z
python -X utf8 -m siege_ai_v2.check_noir_holdout continuity-noir-20261213T113644Z
python -X utf8 -m siege_ai_v2.check_triangle_camera continuity-noir-20261213T113644Z --browser
siege-studio\build_msvc.cmd test --offline paired_hud_audit -- --include-ignored --nocapture
```

