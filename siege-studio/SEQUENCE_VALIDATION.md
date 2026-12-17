# Possession changes and player movement

[Open Siege review](validation/sequence-lineup.html) · [Open ACG PCS review](validation/sequence-acg.html) · [Review audit](validation/sequence-audit.json) · [Projection audit](validation/projection-audit.json)

## Follow one player

Open ATLANTICO CF vs Siege and choose **RDM**. Three lobby readings link ttttax to VPG participant 859189. Select **possible recovery** and compare the replay with [the midfield challenge](https://www.twitch.tv/videos/2954983023?t=5186s). The colour appears under the ball at kickoff, so this player also has an independent camera check. The model associates the first observed recovery contact with that colour. The nearby opponent count describes proximity in the broadcast image. It cannot establish a tackle or who caused the loss.

Under **Possession wins under review**, choose **Additional likely changes**. Expand the roles at 01:26:30. For the next second the visible ST, LM, RM and LB markers move toward their own goal by about 5%, 5%, 7% and 9% of pitch length. The earlier movement panel shows the same four were already dropping. These samples alone cannot show whether a particular player reacted late. The fast review includes 42 paths around 10 exchanges, each following a single colour on one segment for one or two seconds. A new proposal, observed reversal or interruption ends the available window.

At [01:36:56](https://www.twitch.tv/videos/2954983023?t=5812s), the RCB is the proposed first controller. The next observed control is by the same team 1.5 seconds after the first spell ends. Two intervening contacts and three missing ball samples prevent credit for a direct pass. The RDM and RCB are the only two named win suggestions in this fast run. Other team wins stay anonymous. The CAM spelling is tentative and excluded from player credit.

The VPG lineup at the bottom links player suggestions to the relevant row. **Apply review** replaces the suggestion for that row with the reviewed decision. A last touch before a loss is separate from responsibility for the loss. Corrections can record the team outcome with either name unknown. Export contains the decisions and the contributing event IDs for each confirmed player and team. On import, totals are rebuilt from the decisions and checked against the exact fixture, participants, source and control evidence. A review file is local to that run. Automatic worker results remain separate from confirmed reviews and official VPG totals.

## What was measured

| Screen | Video time | End to end | Proposals | Movement evidence | Additional likely changes |
|---|---:|---:|---:|---:|---:|
| [Public Siege archive](validation/cues-screen.json) | 900 s | 127.8 s | 24 | 9 | 3 |
| [Local ACG PCS vs DP ESPORT](validation/gpu-sequence.json) | 973 s | 86.4 s | 19 | 4 | 7 |

Both screens used 6 Hz, the local RTX 4070 Ti and batches up to eight, with no out-of-memory retry. The local ACG run reserved up to 876 MiB in PyTorch. Its wall time excludes network transfer. The Siege run included the public source, pregame lobby and a disposable copy of the Studio queue. These figures cover the first pass only. The table uses the recorded input runs with the latest rules replayed from their saved evidence.

The extra reader checks for a caption above a single visible body. It does not read a name. On Siege it checked 512 of 5,400 frames in 3.09 seconds, retained 273 cues and made no extra video request. The ACG broadcast already provided controller icons, so it skipped all extra frame reads. A change of indicator alone cannot establish control. The worker checks prior and subsequent contact, path continuity, competing touches and breaks. The additional estimates leave the original observed time and paired movement totals unchanged.

The 24 Siege proposals have 19 sampled changes, four unclear cases and one shot without a change. The 12 supported proposals agree with the sampled side. Seven sampled changes remain outside those totals. Development checks used the same footage to adjust the rules. They do not measure independent precision or match recall.

For ACG, the original four manually identified regains are a separate small check. Two match within one second with the additional estimates, up from zero with the stricter movement rule. The other two stay uncounted. At sample 1414 the camera loses the ball. At 5072 the selection changes and a later ball travels away, but the touch is hidden. The **Possible outlets after hidden touches** filter shows the second example. The additional checks at 396 and 3451 show blue taking a white forward ball and blue emerging from a shielding challenge respectively. The ACG recording lacks the supported opening needed to follow named players.

## Camera estimates

The camera scale changes across the pitch. The worker fits a perspective correction on 12 to 40 spaced views with at least six corresponding colours per view. A poor fit disables the extra layer. Each missing position requires a current camera foot, at least four other colours in both views, a checked segment, plausible movement to nearby sightings and no competing dot in that spot. The tested colour cannot help fit that frame's position.

Select **camera estimate** in a player timeline to see the dashed circle. The fast run includes 124 estimates across nine positions, including 23 for RDM. They are separate from observed radar sightings, zone distributions, team responses, naming decisions and possession totals. No position is filled from time alone.

For validation the target dot was hidden from the transform on later frames where its location was available for comparison. On 1,728 common readings the median error fell from 2.54 to 0.97 radar pixels and the 95th percentile from 6.33 to 2.06, on a pitch of 194 by 106 radar pixels. The corrected projection returned 2,226 later comparisons in total. The split uses later samples from the same match. Faded or misclassified dots, shared marker errors and HUD variation remain limitations. The measured errors cannot be assigned to frames without a reference dot.

## Full queue run

[Full detector review](validation/sequence-full-lineup.html) · [Worker timings](validation/sequence-worker.json) · [Recomputed event audit](validation/sequence-full-audit.json)

The background worker ran on a disposable copy using the original public archive, with the gaming guard enabled. It completed 5,400 samples and released its lease. It took 508.0 seconds for 900 seconds of footage including replay access. The detector and minimap stage took 187.8 seconds, calibration 81.8 and player embeddings 88.9. The 582 MiB figure is peak PyTorch reservation, which excludes memory used outside that allocator. The worker returned REVIEW. The scoreboard, source, teams and ball checks passed. The world player and control checks failed. The copied queue recorded zero player statistics and zero tactical motifs. The live queue was not changed.

I replayed the saved observations after checking [the bounce before an aerial contest](https://www.twitch.tv/videos/2954983023?t=5228s). At 01:27:13 the white team collects. The ball had bounced up near a dark player's feet before two players jumped for it. A brief apparent contact during this reversal no longer qualifies as settled possession. The original timing file retains the pre-correction counts. The linked report uses the updated rules without another inference run.

The full detector generated 29 proposals, including 22 sampled team changes. Of these, 12 met the movement test and two more had additional sequence support. It produced 60 visible player paths around 13 changes and 129 separate camera location estimates. It linked possible wins to RDM and RCB, and possible last touches before losses to LM and LDM. The two detector reports cover the same game and must never be added together. The full detector sees the RDM's initial contact one sample earlier. That sample touches the ball on the same checked camera track as the next settled touch.

For 2,424 later comparisons, the median camera projection disagreed with the observed radar dot by 0.97 radar pixels. Even the nearest legacy same-team world point was 13.16 pixels away at the median after scaling its 105 by 68 coordinates to the pitch display. This diagnostic can include missing and incorrectly classified players, mixed coordinate systems and camera errors. It cannot measure a named player's actual distance error. The two paths remain separate. The legacy world positions require further investigation before using them to publish movement, passing or pressing metrics.

A peak day of 188 playable games at these single-run timings would require about 6.7 running hours for the public screen alone or 26.5 for full processing alone. Running both serially would require about 33.2 hours. The projected times exclude retries, contention, other broadcasts and gameplay pauses. This is a capacity warning. The app is not ready to promise full-depth processing of every league overnight.

[All 157 tests passed](validation/test-sequence.txt). The [browser checks](validation/sequence-browser.txt) exercised both 11-role timelines, projection visibility, event playback, a change from won to retained, reimport with a deliberately incorrect summary, and the 390-pixel layout. The scheduler check simulated 188 jobs and 6,204 chunks in SQLite. It measured no video throughput.

## Repeat the checks

Use the original local fixtures and a public archive that still resolves. Keep the older identity and contact screens for comparison. The production paths read the VPG match lineup and existing pregame lobby. The replay checks retain structured evidence without downloading a second copy of the video.

~~~powershell
python -X utf8 -m siege_ai_v2.check_live_screen --cues
python -X utf8 -m siege_ai_v2.camera_screen --sequence
python -X utf8 -m siege_ai_v2.check_cues
python -X utf8 -m siege_ai_v2.check_sequence
python -X utf8 -m siege_ai_v2.check_live_worker --sequence
python -X utf8 -m siege_ai_v2.check_projection --full
python -X utf8 -m unittest discover -s siege_ai_v2 -t .
python -X utf8 -m siege_ai_v2.check_review_ui
~~~

