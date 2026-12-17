# Lineup-first player tracking

**Latest results** — [Player evidence and alternate radar layouts](PLAYER_EVIDENCE.md) now cover ten repeated name matches on each of three lobby tests. The tables below preserve the earlier baseline.

[Open the latest review with movement filters and possible touches](validation/live-lineup.html) · [Read the full worker results](LIVE_VALIDATION.md). The earlier results below describe the initial radar pass.

12 December 2026 · [Open the ATLANTICO CF vs Siege replay](validation/lineup.html) · [Camera control checks](CAMERA_VALIDATION.md) · [Earlier GPU validation](GPU_VALIDATION.md) · [Technical plan](TECHNICAL_PLAN.md)

Select a name under **VPG match lineups** or a position in the lobby table. Green marks observations. Use **Next segment** to inspect reacquisitions and **Open source** to compare the original recording. The example is accessible through Queue → Pilot review. For new verified runs that have a report, use **Lineup tracking** in Match Room.

## What the recording supports

The [lobby](https://www.twitch.tv/videos/2954983023?t=1h21m48s) shows Siege in a 4-2-3-1 before [kickoff](https://www.twitch.tv/videos/2954983023?t=1h23m06s). Fixture 1658021 supplies the 22 VPG participants. The [saved lobby readings](validation/lobby-1658021.json) came from three timestamps.

| Evidence | Siege slots |
|---|---|
| Repeated unique lobby match | ryxn05 at LM, ttttax at RDM, cnrd15 at LCB |
| Similar or truncated text | CAM, LDM, LB, RCB, GK |
| Unique position in the VPG lineup only | ST and RB |
| Unresolved | RM. The VPG lineup groups three attacking midfielders under CAM. |

All 11 Siege slots received different provisional colours. **The RDM link is weak.** The ball obscured the marker during the clearest reveal. The later cream detections total 3,615 of 5,256 samples across 45 segments. They cannot establish 3,615 observations of ttttax. No EA nameplate during play was required. A matching public handle is separate evidence from the location of that player on the pitch.

Opposition triangles look alike. The first uninterrupted track of each triangle can receive a provisional opening position if repeated assignments agree. Four ATL positions have unique VPG role suggestions. After a collision or loss the tracker drops that role. The viewer will not attach a prior name to a new triangle.

## Checking movement and identity

Select a position and use **Movement example** and **Replay movement**. **Check footage** opens the archive three seconds before the example. Dots show observed positions from the last two seconds in this segment. Each example compares the symbol's lengthwise displacement with the median displacement of at least four other colours. Identical goals can be at opposite ends after half-time, so the display uses radar directions. A movement towards the right can be a recovery or an attacking run.

[595 examples](validation/lineup-summary.json) passed the [movement filter](../siege_ai_v2/movement.py) across ten colours. These are selected two-second windows on a six Hz recording. They require a straight enough trajectory, a minimum displacement of 20 radar pixels, at least 80% of samples at confidence 0.8 or above and no gap longer than 0.36 seconds. Candidates are selected by displacement without overlap per symbol. Adjacent windows can be parts of one longer movement. The totals depend on radar visibility. The saved ATLANTICO sample has no separate cut list. New worker runs break segments at detected cuts and half boundaries as well as excluded footage.

[Six spot checks](../siege_ai_v2/check_movement.py) used five fresh radar crops per window. They deliberately sample unusually large differences from teammates. Purple at [5,643 s](https://www.twitch.tv/videos/2954983023?t=5643s), green at [5,199 s](https://www.twitch.tv/videos/2954983023?t=5199s) and [5,835 s](https://www.twitch.tv/videos/2954983023?t=5835s), and cream at [5,220 s](https://www.twitch.tv/videos/2954983023?t=5220s) and [5,803 s](https://www.twitch.tv/videos/2954983023?t=5803s) followed the visible dots. At [5,029 s](https://www.twitch.tv/videos/2954983023?t=5029s) fading prevented confident colour verification. The cream-to-RDM link still needs independent evidence. These checks cover selected samples only.

In **Check a track**, mark the first and last sightings of the interval you verified, then choose a match participant or reject the proposed name. The viewer checks the VPG ID and side, segment boundaries, time range and concurrent assignments. Click a saved interval to inspect it. Remove a decision or undo it before replacing it. **Export checks** saves the decisions to JSON. Import that file on the same report to resume. Changes are local to the viewer and disappear on reload unless exported.

The [review code](../siege_ai_v2/track_review.js) keys each export to the fixture, source, roster, lobby, model, assignment and sampled timeline. Changed model outputs require a new check. The original automated suggestions remain visible separately. No global aliases, published actions or scouting scores are modified.

## Additional opening tests

[Three 38-second excerpts](../siege_ai_v2/check_openings.py) from a single public archive went through the 720p streaming decoder and broadcast mask at six samples per second. They test opening behaviour and lineup separation. These excerpts by themselves cannot verify an entire fixture or provide independent streamer diversity.

| VPG fixture and original opening | Observations |
|---|---|
| [1665009 · Siege vs ILL UPP](https://www.twitch.tv/videos/2954983023?t=46m8s) | [Lobby and roster](validation/opening-1665009.json) include a lineup change. VPG lists itznien instead of ttttax. RDM read as iNIEN, which remains unresolved. The radar had too few distinguishable colours to assign tracks. |
| [1658000 · Mxtion Black vs Siege](https://www.twitch.tv/videos/2954983023?t=1h3m12s) | [Seven provisional links](validation/opening-1658000.json). Already-coloured markers, a narrower defensive shape and repeated false orange and green detections. ST, LCB, RM and RDM withheld. The generic VPG scoreboard abbreviation alone cannot establish the opponent. |
| [1658021 · ATLANTICO vs Siege](https://www.twitch.tv/videos/2954983023?t=1h23m06s) | [Eleven provisional links](validation/opening-1658021.json) at 4,986.667 seconds, 129 live samples out of 228. [Earlier source alignment](validation/binding-1658021.json) covers all nine clock bins. |

## Model and accuracy

The [flat radar CNN](../siege_ai_v2/classic_radar.py) processes 224 × 128 BGR crops. It distinguishes rings, triangles, a possible ball and 11 colours. The first model trained on 86,400 synthetic examples. The adapted model used another 400 optimization steps with synthetic examples and 3,162 automatically labelled real points from the first 2,300 samples. Training excluded points within 45 samples of the three first-half check frames. The remaining three check frames are later in the same recording.

[Paired results](validation/radar-metrics.json) cover six manually sampled frames with [44 selected readable markers](validation/radar-samples.json). A match requires the correct colour within three crop pixels. This check does not measure identity switches, false detections elsewhere, event accuracy, or transfer to new broadcasts.

| Measurement | Synthetic | Adapted |
|---|---:|---:|
| Within three pixels | 24 | 37 |
| Misplaced | 5 | 0 |
| Missing | 15 | 7 |
| Median circles per sample | 7 | 9 |
| Median triangles per sample | 10 | 10 |
| Samples with one candidate ball and at least four circles | 2,070 | 1,604 |
| RTX 4070 Ti inference over 5,256 prepared crops | 2.81 s | 2.87 s |

The decrease in possible ball sightings needs independent ball labels. Do not use this detector to award regains. Timing excludes decoding, network access, OCR, tracking, reporting and the main video pipeline. The development replay uses the whole 876-second crop sequence without the production live mask. It is a sampled reconstruction and can include non-live material.

## Worker and data boundaries

1. Read the match-specific VPG lineup by user ID and side, excluding forfeits. Reject duplicate participants. Before streaming, seek up to four frames from the lead-in and OCR only screens with a plausible Pick Position layout. Keep up to three consistent samples. Require at least three distinct matches on one team. Exact links require two distinct timestamps. A partial text match or unique position can only suggest a name.
2. Batch 24 raw radar crops before JPEG compression. Stop after about 160 seconds if neither opening is detected. Local files can use the existing frame store. The main pipeline writes a report only after the broadcast passes fixture verification. Missing or unsupported imagery can still leave a roster-only report.
3. Match positions to opening dots by minimum total distance. Test the cost of competing assignments. Track rings into revealed colours or require two consistent full palettes on a single side. Exclude repeatedly duplicated colours on direct starts. The geometry assumes home starts on the left. Conflicts with the lobby side suppress tracking. Without a lobby, team orientation and role hints remain provisional.
4. Track by colour, detection confidence and motion. Split after long gaps and at masked frames. Opposing triangles use predicted positions with a one-to-one assignment and a strict ambiguity check. Unseen positions stay blank. A later colour match can still be a different person. Substitutions, side swaps, changing HUD settings and perspective minimaps need further work.
5. The standalone lineup.html sits beside match_analysis.json. The latter records the status and evidence counts. Errors in the optional report leave the main review available. The separate player telemetry and ratings path does not consume these hypotheses. There are no new published player stats or identity aliases.

## Reproduction and recovery

Run from the research workspace. The first group uses retained model outputs and the existing local replay fixtures.

~~~powershell
python -m siege_ai_v2.radar_metrics
python -m siege_ai_v2.lineup_report
python -m siege_ai_v2.check_review_ui
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout siege_ai_v2.test_acceleration siege_ai_v2.test_lineup_tracking -v
~~~

[56 tests passed](validation/test-lineups.txt). Headless Chrome checked both review pages, the 390-pixel layout, timestamps, RDM evidence, jumping between segments, dropping an opposition link, and exporting a correction. The [native release build](validation/lineup-build.log) succeeded with 14 warnings. The native button has been compiled but has not been exercised interactively in the running desktop app.

To repeat live checks while the archive is public, run python -m siege_ai_v2.check_openings. To reproduce training, work in a separate copy because these steps replace its weights and validation outputs. Use an idle GPU. Remove the transient crop file after evaluation.

~~~powershell
python -m siege_ai_v2.train_radar
try {
    python -m siege_ai_v2.radar_probe 4986 876 6
    python -m siege_ai_v2.radar_eval --baseline
    python -m siege_ai_v2.radar_adapt
    python -m siege_ai_v2.radar_eval
    python -m siege_ai_v2.radar_metrics
} finally {
    Remove-Item -LiteralPath 'siege-studio/validation/radar.tmp' -ErrorAction SilentlyContinue
}
~~~

The temporary crop file and scratch screenshots from this run were removed and their absence verified. The current [Studio executable](dist/siege-studio.exe) has SHA-256 0DF134D690EE55C10C9105CE01BA03617DFC76EB0BC67AC1AADE67C7F3E29F70. The previous binary is in [backups](backups/before-lineup-tracking.exe). Restoring that binary alone changes the desktop UI. The Python worker is loaded separately.

The next accuracy gate is to audit identity switches on independently labelled segments across multiple broadcasters, including crossings and restarts, then compare camera and radar ball observations before attributing actions. The [previous full replay test](GPU_VALIDATION.md) found no correctly matched regains among four references. The present work does not resolve that failure.
