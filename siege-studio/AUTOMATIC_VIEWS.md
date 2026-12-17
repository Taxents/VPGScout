# Automatic opposing broadcast review

The [tracking research](TRACKING_RESEARCH.md) led to separate checks for fixture identity, position and player identity. A useful way to test this in competitive Clubs is to find two recordings of the same play, compare the radar readings at the same instant, then deliberately shift one recording in time to measure coincidental matches. The [first comparison](PAIRED_BROADCASTS.md) used hand-selected passages. The queue now chooses its own passages.

## What runs automatically

1. The ordinary queue resolves the primary Twitch archive. A fallback can use the pre-match lobby when the clock is visible but the club abbreviations are unfamiliar. It requires the complete fixture roster and at least four distinct exact repeated handles on one side of an eleven-slot lobby. This opens a candidate for inspection. It does not teach the software a new abbreviation.
2. With complete clock coverage, a matching final score, a strong lobby and at least 6 samples per second, the worker looks for another recording via the opposing lineup. This is skipped on lightweight screening runs. The extra check considers one alternative archive. An unavailable broadcast, failed OCR or inconclusive alignment leaves the primary path available. Game launch and user cancellation interrupt both.
3. Archive timestamps centre a coarse scan. The second scoreboard is sampled every four seconds. The match, opposite lobby, score changes, tags and clocks in each half must agree. Each half gets its own time offset. The worker selects one continuous 32-second passage per half, preferring play leading up to a score change.
4. The primary frames are reused. The second stream supplies small radar crops. Red peaks vote on the spatial offset at 19 time shifts. Alignment must peak at the predicted time and beat the displaced controls. Both halves must share the same spatial alignment within tolerance. Ambiguous neighbouring peaks are excluded. Gold markers must agree across three consecutive samples for a ball candidate.
5. The comparison page is published with the run. The desktop checks the fixture and archive references, then checks the page size and CRC before opening it. CRC detects accidental mismatches. It provides no protection against deliberate replacement of both files. The page links to both source times and to repeated lobby readings. Unresolved slots stay visible. A name in a lobby supplies no continuous player assignment.

## Interpolation experiment

[Numeric results](validation/pair-gaps.json) from python -m siege_ai_v2.check_pair_gaps cover four 32-second passages of Noir Nexo against ACG Prolific. Only isolated red markers with a unique continuation in both views were used to form reference fragments. The estimator sees three primary samples on each side of the hole. Its predictions are compared to the second recording at the withheld times. Distances use the current 105 by 68 pitch mapping.

| Missing samples at 6 Hz | Accepted windows / possible | Hold last, p95 m | Linear, p95 m | Cubic Hermite, p95 m |
|---:|---:|---:|---:|---:|
| 1 | 224 / 224 | 1.39 | 1.00 | 1.01 |
| 2 | 185 / 185 | 2.07 | 0.98 | 1.02 |
| 3 | 155 / 155 | 2.78 | 1.04 | 1.06 |
| 4 | 85 / 132 | 3.32 | 1.05 | 1.03 |
| 5 | 58 / 111 | 3.78 | 1.10 | 1.07 |
| 6 | 43 / 95 | 4.58 | 1.05 | 1.08 |

Keep linear interpolation and the existing motion checks. The more complex curve gave inconsistent gains. The two observed feeds themselves differed by 0.84 m at the 95th percentile. At five missing samples there were two linear predictions more than two metres from the other view. The windows overlap and the reference selection favours easy motion. Both recordings share the same game HUD. These numbers measure cross-view agreement on selected fragments. They cannot establish real pitch error, identity retention in a crowd, performance at cuts, or possession. The extra checks in the replay for cuts, proximity and competing tracks still apply.

## Local performance

On the RTX 4070 Ti system, [96 real samples](validation/overlap.json) yielded identical D-FINE output across four timed passes with alternating settings. Overlapping CPU turf masks with inference took 1.7418 s versus 2.3686 s per pass. The [pitch benchmark](validation/pitch-workers.json) returned 91 identical transforms from 96 samples. Three workers took 0.4985 s versus 1.3948 s serially. Only stateless features run ahead. The decoder, camera state and tracking stay ordered. Eco mode retains serial preparation. These are isolated stage timings.

## Rival markers and false connections

The two-view fragments had no qualifying close pairs sustained through the full test interval. The [crossing stress test](validation/pair-crossings.json) therefore uses [Atlântico against Siege](https://www.twitch.tv/videos/2954983023?t=4970s), a separate fixture with distinguishable marker colours. The script hides one to six consecutive observations, then deliberately offers the return of a different nearby player as a continuation. Each end has three observed samples. Both tracks need uninterrupted colour confidence of at least 0.9 and must come within six mapped metres while retaining at least three metres of separation at the endpoints. Reference identity is the colour segment. The test does not require the VPG name to be correct.

Across 13,484 overlapping, directional trials the previous anonymous motion checks accepted 4,475 injected switches and 8,990 same-colour connections. Requiring a proposed connection to beat alternatives at both ends by 0.75 mapped metres reduced those counts to 33 and 8,608. This margin is provisional. The two available competitors make this an easier task than losing both markers together. These counts isolate motion plausibility before other replay exclusions. They are neither observed match error rates nor independent ground truth.

The replay now checks rival anonymous tracks using forward and backward displacement error. The comparison can veto an interpolation. It cannot change a player's identity or choose another name. Replaying the original stored observations with the guard off and on yielded the same totals of 2,253 team, 1,092 anonymous and 338 ball fills. One ambiguous gap also failed a later check. This fixture provides no measured reduction in visible dropouts from the new veto. Next validation needs cameras with sustained crowded markers and independently reviewed identity at either end.


## Integrated run on 13 December 2026

[Open comparison](validation/opposing-integrated/auto_1664581_noir_nexo_vs_acg_prolific/pair-review.html) · [Worker summary](validation/opposing-integrated.json) · [Browser check](validation/opposing-browser.json) · [Python tests](validation/test-opposing-view-python.txt) · [Desktop tests](validation/test-opposing-view.txt)

The queue operated against a temporary database copy with only fixture 1664581 ready. There was no saved match window for the fixture. The worker picked the Noir archive at 1,480 seconds and resolved the ACG recording independently. It processed 6,085 primary samples in a 477.02-second job including discovery and the extra view. The earlier rehearsal took 531.48 seconds. The extra camera work and variable network time make these runs unsuitable as a controlled speed comparison.

| Noir Nexo | ACG Prolific | Aligned marker pairs | Delayed pairs | Ball candidates |
|---|---|---:|---:|---:|
| [26m52s](https://www.twitch.tv/videos/2953157619?t=1612s) | [51m57s](https://www.twitch.tv/videos/2953135352?t=3117s) | 390 | 61 | 3 |
| [34m19s](https://www.twitch.tv/videos/2953157619?t=2059s) | [59m24s](https://www.twitch.tv/videos/2953135352?t=3564s) | 453 | 41 | 3 |

The page legend distinguishes recording sources. A circle and a dot show observations of the same candidate. The two lobbies supplied seven and six repeated exact names. The primary opening was unsupported for continuous named radar tracking and the team tags remained unverified. The anonymous camera report recorded 3,641 observations and 25 candidate changes of control. No player received credit or blame. The job ended in REVIEW with one run, no outstanding lease, zero player-stat or club-pattern writes, and no retained frame directory.

Chrome checked all 384 sample links, the 22 lineup slots and six sequence jumps. The desktop loader read the real report and matched the page checksum. The installed release hash is 229E17C6696F6A03741D9067288E6C56EA8573CC728FEBC9B970CB88E6D843E3. [Previous executable](backups/opposing-20261213T044837059Z/siege-studio.exe) was backed up. Existing saved runs and the desktop playback cache were left untouched.

