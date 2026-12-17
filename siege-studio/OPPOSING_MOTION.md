# Recovering off-ball movement across radar gaps

[Noir replay with both layers](validation/fragment-noir.html) · [Mindset short gaps](validation/fragment-mindset.html) · [Masked movement tests](validation/fragment-evaluation.json) · [Opposing feed tests](validation/peer-motion-results.json)

## Replay controls

In anonymous radar review, smoothing now includes short connections between fragments where the HUD shows coloured triangles against red discs. Turn smoothing off to compare the original detections. If two verified opposing views have enough evidence, use **Next opposing view** to jump to extra movement from the other broadcast. A green ring means that position came from the other feed. This optional layer and camera estimates exclude each other. Selecting a specific player passage hides the secondary overlay.

These changes apply to newly generated lineup HTML. The installed native pitch, previously saved reviews, raw observations and named player logs are unchanged. Studio still cannot account for every player throughout a fixture.

## Two different problems

For gaps of one to three samples at 6 Hz, test whether the same movement plausibly continues through a short absence. Require three measured samples on each flank, compare incoming and outgoing velocity, reject nearby competition and incompatible colours, check contradictory faint peaks and reserve space for other paths. Require a unique candidate at both ends. The line between accepted endpoints is a display estimate. The algorithm is [fragment_motion.py](../siege_ai_v2/fragment_motion.py).

For a visible run on the secondary HUD, use registered locations from that archive. The [pair worker](../siege_ai_v2/pair_worker.py) checks two lobbies, score clocks and movement before reading both supported periods. The second model processes three-frame radar crops in bounded batches. Clock gaps, unsupported periods and camera cuts interrupt paths. Reverse the broadcast marker classes, apply the measured HUD translation and track isolated movements. The [peer reader](../siege_ai_v2/peer_motion.py) checks local evidence against early and late alternatives. It requires support on both sides of a complete primary disappearance. It withholds competing markers and rejects additions that would introduce an isolated drop in team count. Each additional path gets a separate anonymous key.

On Noir Nexo versus ACG Prolific the first approach of demanding two clear matched endpoints for every extra path yielded just nine positions. The other HUD frequently lost the marker before the first HUD recovered. Looking for independent weak readings and continuous secondary movement recovered more passages. The first 572-position version increased isolated count losses from 186 to 193. Checking both edges reduced the secondary-only result to 495 positions and 182 losses. Only 19 positions survived the strongest of four time-shift controls. Seven survived reversing the two teams.

## What was measured

The tests use retained numerical observations from [Noir](https://www.twitch.tv/videos/2953157619?t=1480s), [ACG](https://www.twitch.tv/videos/2953135352?t=3015s) and [Mindset](https://www.twitch.tv/videos/2952239231?t=4967s). They measure agreement with hidden detector outputs. Several models have been developed on Noir, including a model adapted using first-half observations. The tests do not establish true player identity or precision across the league.

| Anonymous lineup replay | Isolated count deficits | Samples with all 22 | Samples with at least eight per side |
|---|---:|---:|---:|
| Noir baseline with existing smoothing | 186 | 268 | 2,841 |
| Noir with short connections | 168 | 279 | 2,854 |
| Noir with both additions | 164 | 281 | 2,887 |
| Mindset baseline | 201 | 293 | 2,842 |
| Mindset with short connections | 180 | 302 | 2,845 |

A deficit is the number of missing slots relative to the smaller adjacent count within uninterrupted live play. It can miss longer outages and identity changes. All 22 means the player count alone. The masks, interpolation and cut rules differ from the native desktop audit.

### Hidden observations

[Short gaps](../siege_ai_v2/check_fragment_motion.py) hid a strong marker, removed nearby raw peaks and changed the returning fragment key. The solver saw other teammates and had to choose whether to reconnect. Across both matches it accepted 822 of 853 one-sample windows, 779 of 829 two-sample windows and 663 of 807 three-sample windows. Every accepted window returned to its original key lineage with all positions within 1.6 nominal metres of the hidden readings. These deliberately clear trajectories underrepresent collisions and substitutions. The two matches also supplied 124 natural joins covering 263 samples. The true destinations of those natural joins are unlabelled.

[Opposing feed alone](../siege_ai_v2/check_peer_motion.py) was much more selective. With one player hidden for a second it recovered six complete passages out of 338. With all primary readings masked for a second in a repeating pattern it offered 714 positions against 34,272 hidden readings. Of the 714, 668 matched within 1.6 nominal metres. With 1.5 seconds masked it offered 495 against 51,399 and matched 472. The two mask schedules can overlap. The mask operates on detector outputs, so adjacent neural detector inputs can share image context. Recovery is sparse even when accepted positions agree.

## Integration and cost

The [temporary queue job](validation/continuity-noir-20261213T115009Z.json) read 4,509 opposing samples and completed in 522.51 seconds, against 493.64 seconds on the prior run without full secondary capture. Both reserved 1,076 MiB peak in PyTorch. These single runs include network variability. The queue job started before the final edge filter and short connection changes. Chrome checked its 569 secondary positions and the absence of personal statistics was verified. The final [combined report](validation/opposing-combined/lineup.html) was regenerated from numerical inputs using the production report writer without the extra fade detector. It had 179 short estimates and 625 secondary positions, all secondary markers checked in Chrome. The comparison table instead uses the retained primary replay with its fade detector enabled.

Run the two evaluation modules and their browser checks from the workspace. The retained observations are local validation inputs.

```powershell
python -m siege_ai_v2.check_peer_motion
python -m siege_ai_v2.check_fragment_motion
python -m siege_ai_v2.check_fragment_browser
python -m siege_ai_v2.check_peer_motion --browser
```

