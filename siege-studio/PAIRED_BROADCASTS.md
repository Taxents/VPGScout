# Comparing two opposing VPG broadcasts

[Open the synchronized comparison](validation/pair-review.html) · [Noir Nexo lobby](https://www.twitch.tv/videos/2953157619?t=1390s) · [ACG Prolific lobby](https://www.twitch.tv/videos/2953135352?t=2928s)

## Fixture 1664581

Noir Nexo 0–2 ACG Prolific, scheduled 8 December 2026 at 20:25 UTC. The [Noir recording](https://www.twitch.tv/videos/2953157619?t=1588s) and [ACG recording](https://www.twitch.tv/videos/2953135352?t=3093s) show the same movement with different backgrounds and marker palettes. At that passage the gold cross moves through a group just outside the penalty area.

The scheduled time alone was inconclusive. The two broadcasts both showed NXO and TBE. The database abbreviations were NN and ACG. The standard single-source check still records a team mismatch. This experiment used the following additional evidence for a provisional pairing.

- The fixture has 22 distinct VPG participants. Each recording shows 11 lobby roles. Six Noir and five ACG cards matched the same handle repeatedly in separate readings. The other roles remain unresolved at this threshold. Club names and roster IDs have not been overwritten.
- The opening lobby reader missed the entire Noir lineup because the bench bar partly covered the keeper badge. The reader now uses the visible Goalkeeper caption to check the clipped badge, and recognizes LS and RS alongside LST and RST. It still requires a valid role layout.
- Both scoreboards covered all nine clock bins. The first 0–1 readings were at 1656 and 3160 seconds, then 0–2 at 2100 and 3604 seconds. The scoreboard scan sampled once every four seconds. These are score changes, not exact goal touches.
- The clock alignment uses only advancing readings. Seventy first-half anchors and 62 second-half anchors gave an offset of +1505.5484 seconds in each period. The resolver abstains outside the supported intervals or more than eight seconds from an anchor. The decimal places describe the fit, not frame accuracy.

## Motion control

The comparison uses four 32-second passages at six samples per second. It fits the relative HUD translation on the first passage and holds it fixed for the next three. It checks the timing peak over ±9 samples and rejects a weak or displaced peak. Only mutually unambiguous nearby chromatic peaks are counted. The inner 174 samples of each passage have equal temporal support for the comparison.

| Noir VOD start | Matched peaks | ACG delayed 1.5 s | Sustained gold candidates in samples |
|---:|---:|---:|---:|
| 1580 | 386 | 42 | 33 |
| 1696 | 409 | 62 | 37 |
| 2040 | 216 | 42 | 10 |
| 2212 | 326 | 56 | 13 |
| Total | 1,337 | 202 | 93 |

All four alignment peaks occurred at zero additional frame lag after clock correction. The gold candidate check requires three successive readings, agreement in both views and plausible motion. It found 15 sequences in the aligned clips and none in the delayed comparison. The delayed ball check has nine fewer available samples per clip. The two broadcasts share the same underlying game and HUD conventions. Agreement cannot establish the exact ball centre, controller or a named player's movement. These 128 seconds are a sampled comparison across two halves. Full-match independent validation remains open.

## Integration and limits

The lobby fix applies to the automatic Python reader. This initial pairing experiment used local validation tools. The subsequent [queue integration](AUTOMATIC_VIEWS.md) adds an optional comparison to eligible automatic runs. They do not enqueue a duplicate match or publish player data. The real queue and primary recordings were left untouched. A second archive could not be found for the Siege fixture after checking both lineups. This limits how often two-view verification is available.

The discovery and lobby checks use private database copies. The clock probes store readings and source times. The motion probes retain numerical peaks. The synchronized page contains no source video, signed playback credentials or nameplate images.

[Source discovery](validation/view-pairs.json) · [Clock, lobby counts and matches](validation/pair-review.json) · [Browser check](validation/pair-browser.json) · [Python tests](validation/test-view-pair.txt)

To regenerate the offline comparison from local evidence, run python -m siege_ai_v2.check_pair_review and python -m siege_ai_v2.check_pair_browser. Source capture uses check_view_pairs, windows, check_pair_lobbies and check_pair_motion while public archives remain available.

