# Following runs on different 11v11 HUD layouts

The [anonymous run reader](../siege_ai_v2/anonymous_runs.py) now runs automatically when the single-feed report has tracked marker shapes without a verified lineup. It estimates attacking direction locally using the two isolated deepest players near opposite goals. It requires at least four agreeing observations within three seconds on either side, with no contrary observation. Empty intervals and cuts break the vote. Each window requires at least eight direct radar detections per side throughout. Weak neighbours can disqualify a comparison. Neither replay interpolation nor a selected-player sighting supplies identity.

Open **Goalward runs and cover** on any of the three reports. The white ring follows the runner, gold marks the initial nearest visible opponent, and teal marks a different opponent at the end. The labels describe the shapes visible on the broadcast. The fixture names below identify the source records only.

| Replay | Windows with sufficient coverage | Clips | Runner opened gap | Opponent opened gap | Both moved apart |
|---|---:|---:|---:|---:|---:|
| [Noir Nexo](validation/runs-noir.html) | 518 | 84 | 3 | 2 | 2 |
| [Mindset](validation/runs-mindset.html) | 487 | 76 | 2 | 0 | 0 |
| [Villarreal](validation/runs-villarreal.html) | 684 | 113 | 3 | 7 | 1 |

A growing gap alone cannot establish that the runner eluded a marker. The [shared calculation](../siege_ai_v2/runner_review.py) splits the change in distance between both observed paths. When one player's contribution to opening the gap exceeds the other's by more than 1.5 nominal metres, the report identifies the larger contribution. Otherwise both moved apart. This margin is provisional. Neither role receives a rating or action credit. The [original match](validation/runner-review.html) now has five runner-led and one shared example among its six widening gaps.

## Source comparisons

I compared three radar samples from each of three one-second windows at the start, midpoint and end. These spot checks do not independently validate all clips.

* In [Noir at 2,007 s](https://www.twitch.tv/videos/2953157619?t=2007s), the upper triangle moves left toward a nearly stationary red disc. The distance to the second opponent falls from 10.9 to 2.3 m. The second player contributes approximately zero to closing that gap.
* In [Mindset at 5,211 s](https://www.twitch.tv/videos/2952239231?t=5211s), a red disc moves left while the nearest triangle stays near the same spot. Their distance grows from 5.2 to 8.7 m.
* In [Villarreal at 3,677 s](https://www.twitch.tv/videos/2954983539?t=3677s), the purple disc near midfield moves right. Its movement closes 4.9 m toward the triangle, whose own movement opens 8.1 m. This example prompted the attribution change.

## Verification

The [cross-layout regression](../siege_ai_v2/check_anonymous_runs.py) regenerated the reports on CPU from saved numerical observations. The automatic Villarreal path rebuilt all 113 clips from the original detector output. Both layouts reversed direction across halves. Each archive took about 0.1 seconds for run detection alone. [Results and sample coordinates](validation/anonymous-runs.json) retain the source offsets. Chrome checked the ring against the underlying marker at all 1,911 clip samples, plus 595 sample seeks on the lineup-linked match. The [Python suite](validation/test-anonymous-all.txt) passed 561 tests.

Sequences overlap in time. Two opposing players can both move toward their respective goals of attack. Counts therefore represent review clips, not independent chances, completed actions or success rates. Names, club attribution, ball ownership and marking responsibility remain unresolved on these anonymous streams.

