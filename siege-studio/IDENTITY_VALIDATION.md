# Following the Siege lineup from kickoff

[Interactive Siege match](validation/identity-lineup.html) · [Same match with archived full detector observations](validation/identity-full-lineup.html) · [Player evidence audit](validation/identity-audit.json)

## What the worker can link

For [ATLANTICO CF vs Siege](https://www.twitch.tv/videos/2954983023?t=4897s), the screen produced review clips for all 11 Siege positions. Ten players had repeated exact lobby matches to their VPG name or a linked platform handle. The CAM is a separate tentative match. The opposing lineup is visible, but identical opposition markers cannot carry a reliable named track through the whole match.

Select **RDM** and **Replay kickoff check**. Three lobby windows match ttttax, VPG participant 859189. At [the opening](https://www.twitch.tv/videos/2954983023?t=4986s), the ball hides the cream radar dot immediately after the colours appear. The old rule withheld the entire player's timeline. The updated rule keeps the original low count and records separate camera evidence.

- There must be a clear dot near its original position, independent evidence of contact beneath the same overhead colour and a radar ball covering that area. Another visible dot in that spot invalidates the check.
- The worker projects the camera location using at least five other players. The tested colour cannot help fit that projection. The first run used five other markers and landed 1.41 radar pixels from the radar ball. The archived full detector used seven and landed 0.12 pixels away.
- The colour must reappear in three high-confidence readings on one radar segment. Cuts, inactive frames, a weak role assignment, incompatible markers or a ball supplied by the second reader alone prevent recovery. No skipped position is counted as seen.
- A separate 30 Hz test sampled six seconds at each of three openings. The extra samples supported cream at RDM in this fixture. The production worker uses its existing frames. It does not fetch another copy for this check.

The [fixture-bound evidence](validation/identity-lineup-players.json) for RDM contains 2,818 clear radar samples and 305 additional camera samples. There are breaks between segments. I checked the cream marker in three proposed control passages on the original archive. [In midfield](https://www.twitch.tv/videos/2954983023?t=5187s) the player comes away with the ball while pink closes. [Later](https://www.twitch.tv/videos/2954983023?t=5814s) cyan plays inside to cream. [Near the end](https://www.twitch.tv/videos/2954983023?t=5839s) cream stands over the ball and releases under an approaching challenge. These were sampled video checks. The first recovery remains outside the strict team totals because the earlier control was too brief to establish automatically.

## Ambiguity stays visible

The CAM card repeatedly reads Bc991 in OCR. The last character in the image is a straight vertical stroke, unlike the visible numeral on another card in the same lobby. The worker checks for that difference in at least three disjoint windows, requires ten other exact matches and checks the handle against both lineups and linked aliases. This evidence supports **Bc99l ?** as a candidate. The original reading stays visible. The final letter is ambiguous and the candidate cannot receive automatic control credit. A fuzzy text match alone never opens these clips.

[Three real lobbies](validation/stroke-lobby-checks.json) produced ten exact matches each. The same candidate appeared on each CAM card. In the ILL UPP opening the RDM matched a different VPG ID, 855527. The other two openings are short tests on the same broadcaster. The alternate triangle layout still withholds named clips. This is not an estimate of performance across leagues.

## Tracking disagreements

A position check is a comparison between two noisy detectors. If the camera and radar disagree by at least 24 radar pixels, the worker withholds the affected interval from player samples, zones, movement, turnover and control clips. The interval ends at the segment boundary or an independent position agreement. The raw timeline stays visible. Select **ST** or **LDM** and **Check disagreement** to jump to the disputed reading.

[The 44-window radar audit](validation/identity-colours.json) sampled a crowded and a returning marker per colour in each half. On a second inspection with clearer centre ticks and increased contrast, 26 window judgements agreed with the predicted colour, 7 disagreed and 11 remained unreadable. The first inspection included several off-centre readings. Contrast adjustment can distort faint colours, and some predictions were already known before the second inspection. These counts cannot establish a player identity switch rate. Resolving the ambiguous windows requires a separate source of labels.

## Validation scope

The [fresh queue screen](validation/identity-screen.json) processed 900 seconds of source footage at 6 Hz in 124.7 seconds on a disposable database copy. All [141 automated tests](validation/test-identity.txt) passed. The [browser checks](validation/identity-browser.txt) exercised all 11 positions, kickoff replay, withheld locations and the tentative flag on both viewers at a 390 px viewport. The second viewer reuses archived full detector output after checking the exact fixture, VOD, roster, radar frames, layout and timebase. No additional full-depth inference time is claimed. The live database and player totals stayed unchanged. Temporary footage was processed in memory.

Run the checks from the workspace with the original archive and local fixtures available.

~~~powershell
python -m siege_ai_v2.check_lobbies --stroke
python -m siege_ai_v2.check_burst
python -m siege_ai_v2.check_live_screen --identity
python -m siege_ai_v2.check_identity
python -m siege_ai_v2.identity_audit --compare
python -m unittest discover -s siege_ai_v2 -t .
python -m siege_ai_v2.check_review_ui
~~~

