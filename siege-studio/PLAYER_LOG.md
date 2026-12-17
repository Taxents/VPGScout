# Player evidence in the lineup replay

[Open the ATLANTICO CF versus Siege replay](validation/player-log.html) and use **Player log** below the pitch. Select a matchday player, jump to the next linked interval or select an action. The strip spans the entire source window, including interruptions. The video link follows the replay clock.

![Linked intervals and actions](validation/player-log.png)

The panel appears on newly generated lineup pages from the supported radar reconstruction route. The installed desktop opens those pages through its existing lineup command. Existing saved reports retain their original content. The [example](validation/player-log.html) was regenerated separately using stored worker observations and action proposals. The original run was left intact.

## What the recording supports

For fixture 1658021 the [reconstruction check](validation/match-log-check.json) verifies the previous track identities and source revision before rebuilding the [match evidence](validation/match-log-rebuilt.json). There are 5,400 samples per player at 6 Hz, including unavailable time. Nine of 22 players have some camera-checked candidate linkage. A tenth has position-only goalkeeper evidence. Twelve players have no supported named position in this replay. Coverage describes the source window in real seconds. It gives no credit for interpolated gaps.

Three candidate off-ball runs survive the interval checks. The change ledger contains 24 investigations, including unresolved cases. The earlier saved run proposed two recoveries. Both relied on nearby position checks without a supported controller on a named track. They stay anonymous in the rebuilt action list.

| Source time | Observed gap | Decision |
|---|---|---|
| [01:26:30](https://www.twitch.tv/videos/2954983023?t=1h26m30s) | Samples 1321–1324 fall in an unlinked interval | Keep the team change available for review |
| [01:36:56](https://www.twitch.tv/videos/2954983023?t=1h36m56s) | Samples 5076–5078 fall in an unlinked interval | Withhold the player attribution |

The raw control ledger preserves the original hypotheses for audit. The player panel and named review shortcuts require a matching contact anchor and another supported sample on the same track. A recovery and the decisive intervention can involve different players. Cause and responsibility remain unset. Confirming those requires additional visual evidence.

## Movement and transition review

Select **Near a change** under **Position review** to see a player's movement before and after a team-control investigation. The player panel distinguishes VPG positions from lobby roles. For example, VPG labels ryxn05 and Marcus mansoure as CAM while the lobby reads LM and RM. These are starting roles. The timeline makes no assumption that the players kept those duties throughout the game.

The analysis checks raw positions every 1/6 second, splits at every missing point, cut, track change or implausible step, then describes one-second windows. Adjacent windows share their endpoint. Displacements are estimates in team-relative pitch coordinates. The distances shown for the ball and nearest visible opponent require observations at every sample of that window. They cannot establish whether a passing lane was safe.

The [fixture check](validation/match-log-check.json) counts 2,907 movement windows across ten players. There are 460 holds. These are windows, not distinct decisions. Of the total, 34 have continuous observed team control, 1,140 have at least one control observation and 476 are close to a change investigation. The 24 investigations include unresolved cases. Earlier and later control samples up to three seconds away are labelled separately. Neither fills an observation gap.

![Goalkeeper position review](validation/keeper-log.png)

The goalkeeper route requires a unique matchday GK, repeated matching lobby times and a clear kickoff symbol. Each accepted position requires an oriented live frame, a strong unique marker, separation from teammates and an opposing body near the other end. This retained 2,518 samples for VEPZNR1GK, or 419.7 seconds of the 900-second source. These conditions favour deep, isolated positions. Do not extrapolate the median to a whole-match line height or use this signal alone for touches, claims, saves or other player credit.

## Engineering checks

- Bind the timeline to fixture, tracking revision, control revision, source offset, cadence and sample count. Reject incomplete or overlapping intervals, conflicting roster IDs and duplicate assignments.
- Require the observed track and the marker evidence to agree during passes and throughout carries. Keep runs within one uninterrupted visible track. Preserve unresolved player intervals.
- Run `python -m siege_ai_v2.check_match_log` from the workspace. The test rebuilds from the cached fixture, checks every player's coverage, exercises all 22 options in Chrome and verifies navigation. The [regression log](validation/test-position-review.txt) covers the Python suite.
- This is a replay of saved evidence from one match. It does not validate the live decode pipeline, independently establish identities or supply scouting grades. Further validation must include unseen fixtures, lost markers, multiple broadcasts and continuous contact review.

## Following a player through short radar gaps

Select a player in **Player log**, open a camera continuation under **Position review**, then choose **Replay gap**. Switch off **Smooth playback** to see the raw evidence. A dashed marker indicates an estimate. These frames cannot create actions, credit for a regain, measured movement windows or additional observed seconds.

A continuation requires the same candidate track and radar segment before and after the gap. A checked overhead marker must be present throughout and agree with the radar segment outside the gap. Three or more other colours determine the projection at each missing sample. Reject disputed colours, crowded alternatives, implausible moves, camera cuts and overlapping proposals. Combine the two endpoint positions with the camera estimate, giving the camera more weight as the gap length increases.

On [ATLANTICO CF versus Siege](validation/player-log.html), 128 gaps qualified across nine candidate players. Of 162 camera-assisted positions, 24 had previously been blank and 138 had linear estimates. The ambiguous CAM lobby spelling stayed unresolved. The original observation counts are unchanged.

[Hidden-dot test](validation/marker-bridge-check.json) ran after the calibration interval. Values below are 95th-percentile distances in pitch metres to the withheld radar dots on accepted windows.

| Missing samples | Accepted windows | Linear | Camera | Combined |
|---|---:|---:|---:|---:|
| 1 | 4,199 of 5,212 | 0.84 | 1.18 | 0.79 |
| 2 | 2,923 of 4,934 | 0.93 | 1.17 | 0.84 |
| 3 | 2,052 of 4,686 | 1.05 | 1.15 | 0.90 |
| 4 | 1,420 of 4,448 | 1.20 | 1.14 | 0.94 |

For a single missed sample the linear median was slightly better at 0.32 m versus 0.36 m combined. The blend prioritises smaller large errors. The experiment conditions on existing marker tracks, uses overlapping windows and was used to develop the estimator. Independent footage is still needed to evaluate generalisation and identity switches. Run `python -X utf8 -m siege_ai_v2.check_marker_bridge` to reproduce the comparison.

## Movement relative to an opponent

Filter by **Gained separation**, **Closed on opponent** or **Moved together**, select a time and choose **Play movement**. The gold line follows the same pair throughout the selected second. Read the end distance to the nearest other opponent before concluding a player became free.

![Selected left back and the initially nearest opponent](validation/pair-movement.png)

The initial opponent must be within 10 m and clearly closer than the next observed rival. Require at least eight observed opponents throughout, an unbroken player marker and opponent track, and no ambiguous crossing. The player must move at least 3 m. Closing or separating requires a 3 m change with the player's own displacement contributing. Moving together requires aligned displacement and a stable gap within 6 m.

[Fixture audit](validation/pair-movement-check.json) found 166 matched movements, 147 separation windows and 12 closing windows. Only two had control evidence throughout. A larger gap can be a defender dropping toward goal. A smaller gap can reflect an attacker approaching a defender. These descriptions do not establish marking responsibility, an intended run or a successful press. No interpolated locations enter this calculation.

