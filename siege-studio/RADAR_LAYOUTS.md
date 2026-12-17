# Selecting the radar layout on independent fixtures

[GMK Villarreal CF vs Noir Nexo](validation/villarreal-review.html) · [Noir Nexo vs Mindset](validation/mindset-review.html) · [Villarreal screenshot](validation/villarreal-preview.png) · [Mindset screenshot](validation/mindset-preview.png)

## Finding

The same broadcaster used two different layouts during the week. The [December 10 archive](https://www.twitch.tv/videos/2954983539?t=3057s) shows coloured discs and red triangles. [December 7](https://www.twitch.tv/videos/2952239231?t=5483s) and [December 8](https://www.twitch.tv/videos/2953157619?t=1532s) show coloured triangles and red discs. Using channel identity to choose a model would misread one of these fixtures. The pregame slot also changed. The December 10 lobby matched SB9 to RST on three readings, while the December 8 lobby had RCM. The December 7 lobby probe was inconclusive.

The clock and score matched the 0–2 and 3–2 fixtures respectively. The scoreboard abbreviations did not independently verify every club. Both reviews are anonymous. No profiles, queue records, or previously published runs were changed.

## Worker and viewer

The [reader](../siege_ai_v2/solo_radar.py) compares the original model and the previously trained synthetic disc model on the same three-frame windows when the classic scanner has no supported opening. It counts frames with eight to eleven high-confidence red opponents and six to twelve strong coloured detections. The original model wins at 32 votes. Switching requires at least 192 samples, 55 alternative votes and at least five times the original votes. The probe stops after 960 samples. A switch replaces all provisional rows, releases the unused models and disables the triangle-specific fade reader. A failure of the optional model leaves the original available. This chooses a single layout per job and assumes it remains stable.

[Streaming checks](validation/layout-stream.json) selected the disc layout for the 6,360 December 10 samples with 117 votes against zero, and kept triangles for the first 990 samples on each of the other recordings. The December 10 stream took 35.52 seconds, including source delivery. PyTorch reserved 1,018 MiB. The [December 7 full pass](validation/holdout-1654168.json) exercised the previous dual-reader path before the automatic selector was added. These numbers exclude full camera analysis.

[Anonymous playback](../siege_ai_v2/lineup_report.py) can now display the supported radar alone when a full clock, matching score and strong pregame lobby exist but fixture verification has failed and no other lineup report is available. The [pipeline](../siege_ai_v2/pipeline.py) leaves the fixture verdict unchanged. The Villarreal page exercised this gate and report writer using actual stream detections, source coverage and lobby evidence. The Mindset page was built explicitly for validation because its lobby did not pass. This was not a full queue publication test. The browser uses the selected shapes consistently for playback, marker lists and off-ball examples.

## Results

[Measurements](validation/layout-reports.json) · [December 10 labels](../siege_ai_v2/check_disc_centres.py) · [December 7 labels](../siege_ai_v2/check_layout_reports.py)

| Fixture and method | Median displayed | At least eight per side | All 22 | Marked centres matched |
|---|---:|---:|---:|---:|
| Villarreal, original reader | 12 | 888 / 5,451 | 3 | 47 / 82 |
| Villarreal, selected reader | 18 | 3,263 / 5,451 | 250 | 73 / 82 |
| Mindset, no extensions | 17 | 2,421 / 5,376 | 239 | 52 / 53 |
| Mindset, with extensions | 18 | 2,543 / 5,376 | 244 | 52 / 53 |

Centres were marked from enlarged radar crops before reading the predicted coordinates. Matches are one-to-one within two pixels and the same marker class. Four Villarreal samples and three Mindset samples are a small visibility check. Unmarked points can include ambiguous overlaps. These counts do not measure false-positive rate or player identity. At [1h01m40s](https://www.twitch.tv/videos/2954983539?t=3700s) all 22 centres matched. Only 9 of 17 distinguishable centres matched 1.5 seconds later as the HUD faded. Five models were compared on the December 10 footage before choosing the layout rule. This is development evidence, not an untouched benchmark.

## Close encounters

The [audit](validation/crowded-paths.json) considered two observed same-side markers within five radar pixels when both earlier paths had distinct colour votes. It spaced repeats of the same pair by eight samples. The four-sample windows on either side need two readings above the colour threshold. Of 80 encounters, 64 lacked later evidence on one or both original track keys, 14 retained both colours and two changed at least one colour. No direct reciprocal swap was measured. Broken paths and colour uncertainty prevent a reliable identity-switch estimate. This audit used the original anonymous paths without the optional one-sided extensions.

A [trial association rule](../siege_ai_v2/crowded_paths.py) requiring persistent unique colour votes on both sides, compatible motion and no occupied return point proposed just six joins across the three recordings. It remains disabled in normal processing. This leaves crowded reacquisition an open problem.

[Chrome tests](validation/layout-browser.json) checked the expected marker shapes, counts, seeking and source links at 909 samples per fixture, plus playback on both reports. The [Python suite](validation/test-layout-python.txt) passed 384 tests.
