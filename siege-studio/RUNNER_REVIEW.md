# Goalward runs and cover

Open [the reconstructed match](validation/runner-review.html) and choose **Goalward runs and cover**. Use **Nearest player changed** to review five examples where the player closest at the end differed from the one closest at the start. White marks the runner, gold the initial opponent and teal the second opponent. A player's match log also links to windows with continuous candidate identity evidence. Candidate names carry a question mark.

## A midfield example

At [5,576 seconds in Atlântico CF versus Siege](https://www.twitch.tv/videos/2954983023?t=5576s), samples 3640–3646 show an Atlântico runner advancing seven nominal metres toward goal. The runner's distance from the candidate Siege RDM grew from 2.5 to 6.4 m. The distance to the candidate LDM shrank from 8.9 to 2.6 m. Of the 6.3 m change, the LDM's movement accounted for 3.6 m and the runner's for 2.7 m. The ball stayed at least 7.4 m away at all seven radar readings. The control ledger did not resolve control during this second.

Three sampled broadcast frames show play near the far touchline, with a white player moving inside and dark shirts nearby. Three more samples from [5,770 seconds](https://www.twitch.tv/videos/2954983023?t=5770s) show the other side advancing near midfield. These visual spot checks cannot establish exact names, instructions or marking responsibility. The midfield example is a useful prompt to inspect whether the first player went toward the ball and whether the second protected the inside route. It awards no credit or blame.

## Calculation

The [reader](../siege_ai_v2/runner_review.py) scans one-second windows every third of a second at 6 Hz, requiring continuous play, stable orientation, at least eight observed radar players per side, and uninterrupted individual tracks. It tests runs advancing at least four nominal metres and ending in the opposition half. The closest opponent must start within seven metres. Ambiguous starts and ends, excessive steps, tight same-team crossings, nearby unassigned camera bodies and radar corrections can veto a clip. Estimates never create evidence.

For each step let r be the runner position minus the opponent position. The projection of the opponent's movement onto (r0 + r1) / (|r0| + |r1|) measures its contribution to closing distance. Project the negative of runner movement onto the same vector for the runner's contribution. Their sum equals the reduction in separation, including when a player turns. Report each component with its sign. This is a geometric decomposition and cannot determine intent.

## Coverage and checks

[Observed results](validation/runner-check.json) include 904 overlapping windows with enough team coverage and 85 retained clips. A runner cannot have overlapping clips on the same track. A single attacking move may still generate several clips.

* In 74 clips the original nearest opponent stayed close and advanced with the runner. In six the runner gained space.
* In three a second opponent contributed at least 1.8 m of closing movement. In two the runner approached a second opponent whose own movement contributed at most 0.6 m.
* In 39 the ball was seen throughout and always at least five metres away. In 13 it was missing throughout. An unseen ball never qualifies for the away-from-ball filter.

The CPU reconstruction used the saved numeric camera and radar observations. Rechecking camera continuations after paired playback removed one conflicting right-back estimate at samples 1526–1528. The rest of the prior player logs and actions were unchanged. The [browser checks](../siege_ai_v2/check_runner_review.py) exercised 595 sample seeks across 85 clips and nine player links. The [visibility check](validation/runner-visibility.json) still shows 2,940 complete team samples of 4,767 live samples. The [Python suite](validation/test-runner-all.txt) passed 555 tests.

The automatic worker now builds this report when a match has a bound radar reconstruction. These counts describe one fixture and remain unsuitable for player ratings. No fresh GPU run or independent second-fixture validation was performed for this change.

