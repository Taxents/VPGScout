# Testing identity from the lobby, HUD, camera and radar

[Open the detector comparison](validation/star-review.html) · [Position controls](validation/star-controls.json) · [Second broadcast](validation/opponent-comparison.json) · [Timing controls](validation/opponent-lag.json)

## Scope

Fixture 1664581, Noir Nexo against ACG Prolific. This is a candidate review for one streamer on one supported layout. It cannot populate the scouting ledger. All thresholds below are provisional. The source checks include selected images and successive radar crops, plus automatic processing of both halves. This is not a manual full-motion review.

At [23m56s](https://www.twitch.tv/videos/2953157619?t=1436s) the selected lobby slot displays oSB9 at RCM. The linked handle resolves to fixture player SB9, VPG 377647. At [25m04s](https://www.twitch.tv/videos/2953157619?t=1504s) and [26m32s](https://www.twitch.tv/videos/2953157619?t=1592s) a gold star is above a purple indicator. At [35m57s](https://www.twitch.tv/videos/2953157619?t=2157s) the bottom right has SB9 and number 6 and the bottom left shows an opponent. The top right remains consistent. A bottom-left-only reader would change identity mid-match.

## What runs automatically

1. The [pipeline](../siege_ai_v2/pipeline.py) restricts this check to a paired, provisional review with a matching primary VOD, full fixture roster and single-feed radar reconstruction. Pair verification requires separate clubs, repeated exact lobby matches, compatible clocks, final score and movement. Verification of the pairing does not override the existing fixture publication rules.
2. The [identity check](../siege_ai_v2/star_identity.py) reads the top-right HUD every ten seconds. Require six exact normalized number and username matches spanning at least thirty seconds, one possible player among all 22, no competing recognized player and repeated exact pregame slot evidence on the same side. Drop conflicting shirt numbers and repeated alternative number/name tags. Never infer an EA ID from the VPG name.
3. Reuse the camera boxes and local frame store. Match a triangle above a visible body. Count gold pixels in the expected area above that triangle. Require a single gold candidate, at least 30 consistent readings, 97% colour agreement and a neighbouring reading of the same colour. This is a colour and geometry heuristic. It does not recognize the internal shape of a star.
4. Predict the player's radar location from at least four other uniquely coloured teammates. Exclude the selected player when fitting. Require a recent HUD match within six seconds, unique matching radar colour, a detected position within 2.5 radar pixels and no competing same-side path within 3.5 pixels of the prediction. Require three qualifying samples spanning ten seconds. The role comes from the lobby, never from where the player stands.
5. The [viewer](../siege_ai_v2/solo_radar.js) shows one candidate sample at a time. A gold ring marks the observation. Moving one sample clears the association. An anonymous path can continue across that point. No player receives a touch, win, loss, off-ball action or rating from the candidate.

## Perturbation tests

The [fast detector probe](../siege_ai_v2/check_star_capture.py) processed 6,084 primary samples in 45.93 seconds using the smaller body model and uncompressed input. The HUD read 6SB9 88 times including extra samples around kickoff. The regular ten-second schedule and geometry checks produced 54 candidate positions, 23 before halftime and 31 after. Median residual among accepted samples was 1.02 radar pixels. This is conditional on the distance filter and cannot estimate absolute positional accuracy.

The [control harness](../siege_ai_v2/check_star_identity.py) swapped the purple class with each of the ten alternatives, retaining coordinates and confidence. None passed. Shifting radar by one second yielded eight matches in each direction. At two, five and ten seconds in either direction there were zero. Slow or stationary players can pass a mistimed comparison.

## Second broadcast

The [cross-view test](../siege_ai_v2/check_full_opponent.py) processed 2,448 and 2,484 radar samples from the ACG recording using the clocks and fixed three-pixel offset from the automatic comparison. The two passes took 44.9 seconds combined. Two first-half passages had previously supplied approximate training labels. The second half was excluded from that training. These recordings and models do not provide independent human ground truth.

Of 37 sections with clock support, 32 passed shape and timing checks. Of the 54 primary sightings, 14 were outside the checked sections, two were in rejected sections, and 12 lacked three shared peers on each side after excluding the tested marker. Fourteen were corroborated within two pixels. The other 12 remain unresolved. No opposing position is substituted for the primary observation.

- At [35m57s on Noir](https://www.twitch.tv/videos/2953157619?t=2157s) and [1h01m02s on ACG](https://www.twitch.tv/videos/2953135352?t=3662s), the second radar almost disappears. Its nearest detected triangle was 30 pixels away. Treat this as insufficient evidence.
- At [34m15s on Noir](https://www.twitch.tv/videos/2953157619?t=2055s) and [59m20s on ACG](https://www.twitch.tv/videos/2953135352?t=3560s), a purple triangle, red disc and ball converge. The other model returns an opposing class at the projected location. Two camera bodies are just 22 pixels apart at 960 × 540. The sequence illustrates why a correct position would still leave responsibility for a challenge uncertain.

The [timing test](../siege_ai_v2/check_opponent_lag.py) looked for a stronger offset using the other team and retained zero correction across all 37 sections. Across the second-half section interiors, 13,440 of 25,268 detected positions had an opposing-view counterpart versus 3,303 and 2,983 after half-second shifts. For estimated positions the counts were 226 of 559 versus 72 and 67. These controls describe geometric agreement and include weak sections. They cannot establish that the same human controlled a marker throughout a path.


## Automatic queue rehearsal

[Open the automatic review](validation/star-integrated/auto_1664581_noir_nexo_vs_acg_prolific/lineup.html) · [Queue measurements](validation/star-integrated.json) · [Second-view checks for this run](validation/opponent-worker.json) · [Python tests](validation/test-star-python.txt)

A private SQLite copy ran the normal queue from broadcast discovery through review. The 6,085-sample run took 516.41 seconds on the RTX 4070 Ti. PyTorch reported a peak reservation of 1,074 MiB in that process. This includes network and OCR time and overlapped other tests. It cannot establish multi-league throughput. Only two HTML and nine JSON files were retained in the output folder. The job finished in REVIEW with zero player statistics or club motif writes. The prior anonymous positions and camera control ledger matched exactly.

Using D-FINE and the frame store, the automatic path found 85 HUD matches and 57 candidate sightings, 23 in the first half and 34 in the second. The fast probe and queue agreed on 35 exact samples and marker keys, or 41 queue samples within two ticks of a probe observation on the same path. The sensitivity to small input and body-box differences is a reason to keep these candidate-only. The [browser test](../siege_ai_v2/check_star_browser.py) exercised every sighting in both reports and checked that a single ring and the candidate text disappear at the next sample.

On the automatic output, the opposing-view diagnostic corroborated 14 positions, left 12 unresolved, excluded 11 for insufficient shared peers and one for weak section alignment. Another 19 lay outside the checked sections. This extended comparison is a separate validation command. Ordinary jobs still use two short opposing passages to limit download and processing cost.

