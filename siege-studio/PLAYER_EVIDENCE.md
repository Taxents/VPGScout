# From the pre-match lobby to player review

12 December 2026 · [Full review](validation/full-lineup.html) · [Fast review](validation/live-lineup.html) · [Technical plan](TECHNICAL_PLAN.md)

Open a position in the Siege lobby table. The links under the table jump to the readings in the source archive. For a position with a sufficiently clear kickoff colour, choose a clip by time or category. Expand **Where the marker appeared** and select any occupied zone to seek to an observation. Select the same zone again to cycle through sightings. The regular desktop worker produces this page under **Lineup tracking** when the match has usable evidence.

## What changed

The previous reader sampled three stills. Some player handles scroll through a card only 60 pixels wide. The new reader aligns the overlapping portions of the nameplate and averages their luminance before local OCR. It checks the formation badge at each end of the window and the card positions throughout. It takes one vote per four-second interval. An incomplete lobby triggers another check closer to kickoff, using two-second intervals to capture late arrivals. An incompatible formation replaces the older samples. Contradictory matches cannot fall back to a role hint.

The candidate pool is the actual fixture lineup. The worker looks up the public VPG profiles and checks each response against the participant ID and username. It caches the public gaming fields PSN, Xbox and Origin for seven days, keyed by stable VPG ID. The cache excludes unrelated profile fields. Lookup stops after two unavailable responses or the request budget. A repeated lookup of the same three rosters made no additional network requests in the test. Network work happens outside database transactions.

The same unique handle must match at least twice with two seconds between observations. Exact comparisons retain punctuation. Similar OCR results can suggest a participant, never confirm one. Current profile handles may have changed since a historical match. They are tested against what actually appears on the card. A broadcast without visible in-game EA names can still use this path.

## Three openings from one public archive

| Match and replay | Repeated lobby matches | Provisional colour links | Eligible for clip review |
|---|---:|---:|---:|
| [ATLANTICO CF vs Siege](validation/layout-1658021/lineup.html) | 10/11 | 11 | 9 |
| [Mxtion Black ES vs Siege](validation/layout-1658000/lineup.html) | 10/11 | 7 | 6 |
| [Siege vs ILL UPP eSports](validation/layout-1665009/lineup.html) | 10/11 | 4 | 0 |

The [lobby checks](validation/lobby-checks.json) and [fresh opening scans](validation/layout-checks.json) used Twitch archive 2954983023. The second and third fixtures are opening tests. Their full match windows were not validated here. The generic VPG tag in the second game does not establish the opponent.

- In the [ATL lobby](https://www.twitch.tv/videos/2954983023?t=4897s), four exact names came from VPG usernames and six from linked platform handles. For example, the visible right-back handle ryan2vx matched the Origin entry for neegy's VPG user ID 957057. The [source evidence](validation/handles-1658021.json) retains the times and handle type for each match.
- [The later Mxtion samples](https://www.twitch.tv/videos/2954983023?t=3734s) recovered the left midfielder and holding midfielder after three empty cards appeared in the earlier probe. The CAM card read Bc991 against the VPG name Bc99l. It remains a suggestion in all three openings.
- The [ILL UPP lobby](https://www.twitch.tv/videos/2954983023?t=2679s) matched iNIEN to itznien at RDM. The other fixtures show ttttax. No identity was copied between matches.

These are repeated matches to a lineup, not a held-out estimate of player identification accuracy. All three openings have the same broadcaster and many of the same participants.

## What the evidence can support

The [full queue run](validation/live-worker.json) took 503.35 seconds including acquisition. It used a disposable database copy and returned REVIEW. Clock, team, score and ball checks passed. Simultaneous player visibility and control checks failed. Zero player-stat rows and zero club motifs were indexed. The review file has 546 items across nine players, comprising 435 movement examples, 109 views of possible turnovers and two possible touches. The [comparison](validation/detector-comparison.json) confirms that the two passes used identical roster, lobby, colour assignment and radar timelines. Their proposed changes agreed on the team and time within one second in 20 cases. They agreed on five role-linked windows within half a second. Neither detector supplies the reference labels for the other.

The [fast scan](validation/live-screen.json) ran for 122.12 seconds, including acquisition, on the RTX 4070 Ti. The [player file](validation/live-lineup-players.json) indexes 497 review items across nine players. An item is a selected segment of movement, a view of one position around a possible turnover, or a possible touch with a directly visible matching marker. One team event can contribute clips for several roles. The total is neither a count of possessions nor a count of unique plays.

The RDM name matched three times but the opening colour was weak. The CAM name did not match exactly. Both can still be inspected by role. Neither received a named clip list. The [full detector results](validation/live-worker.json) are separate from the [player review file](validation/full-lineup-players.json). The world tracker and statistical publication checks remain independent. Ambiguous names, player changes, invisible opponents and crossings are unresolved sources of error.

Zones divide the observed pitch into thirds and five channels. Both axes rotate when the keeper changes ends. A sample needs a clear marker on a supported segment, at least five distinct high-confidence team observations and a visible goalkeeper consistent with the direction in that one-second interval. The ball comparison uses only simultaneous radar observations with a ten-pixel level band. Zone percentages describe the subset of visible observations. They are sensitive to fading, occlusion and camera bias. They do not measure distance, work rate or possession won.

## Alternate HUD

The new detector uses [134,400 synthetic samples](validation/triangle-training-v2.json) with coloured triangles, blue opposition discs, fading and pitch lines. It ran alongside the circle reader until an opening was identified. The [paired test](validation/triangle-checks.json) on the first 180 seconds of Siege vs ILL UPP found 20 of 26 manually selected clear markers within three pixels, up from 18. On ten faded markers it found four, missed five and misplaced one. The development sample was used to diagnose this HUD. It cannot certify performance on other broadcasts. This layout is restricted to provisional position tracks with no named clip export or camera touch links.

Temporary radar crops and screenshots were removed after inspection. Stored detection coordinates and the [regression log](validation/test-handles.txt) remain available.

## Reproduce

From the research workspace, replay retained observations first. These commands refresh development files.

~~~powershell
python -m siege_ai_v2.check_layouts --stored
python -m siege_ai_v2.check_triangles
python -m siege_ai_v2.replay_markers --compare
python -m siege_ai_v2.check_review_ui
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout siege_ai_v2.test_acceleration siege_ai_v2.test_lineup_tracking siege_ai_v2.test_camera siege_ai_v2.test_queue_safety siege_ai_v2.test_lobby_handles -v
~~~

For fresh public footage, use an idle GPU. These checks use a temporary handle cache or queue copy, and require the public archive and matching fixture rosters.

~~~powershell
python -m siege_ai_v2.check_lobbies
python -m siege_ai_v2.check_layouts
python -m siege_ai_v2.check_live_screen
python -m siege_ai_v2.check_live_worker
python -m siege_ai_v2.replay_markers --compare
~~~

