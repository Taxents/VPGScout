# Player positions during team control and opponent control

12 December 2026 · [Siege match viewer](validation/guarded-lineup.html) · [ACG PCS match viewer](validation/contact-lineup.html) · [Evidence audit](validation/contact-audit.json)

## Follow a player

Choose a position in the Siege lobby table, then expand **Where the marker appeared**. Select **Team control** or **Opponent control** and click an occupied zone to seek to an actual observation. Repeated clicks cycle through the samples. In **Possible control**, the evidence line counts samples with an opponent nearby. Proximity is measured on the broadcast image relative to player height. Overlaps, perspective and missed detections limit this measure. It cannot establish pressure or intent.

The [fixture and lobby checks](PLAYER_EVIDENCE.md) anchor each name before kickoff. The worker follows a unique marker on the radar and checks overhead colours against it when the two views overlap. This works with in-game nameplates disabled. A player can disappear, an avatar can change or an opponent can lack a distinct marker. The viewer keeps the track segments separate and labels possible actions for review. It does not award stats from a shirt colour or a position.

The new phase split intersects the observed team-control samples with the player's clear, oriented radar observations. Direction needs goalkeeper evidence. Samples without sufficient evidence for either side are left out of the split. Percentages describe the visible subset. Camera and radar evidence can be missing systematically, especially under pressure.

## What changed in the local worker

- The [second ball model](../siege_ai_v2/models/camera-ball-v3.pt) trained on 169 manually located balls and 9,654 negative examples, including 74 new close-contact labels. [Training](validation/ball-training-v3.json) took 18.0 seconds with 418 MiB reserved on the RTX 4070 Ti.
- Running that model alone lost one of four known changes. Letting it re-score the whole track sometimes substituted boots or radar dots for a real ball on a different broadcast. The updated Python worker keeps the primary detector and checks eight small patches on the same GPU batch. A proposed extra sighting must lie between two strong primary sightings within 350 ms on either side. The path prediction can reject a peak but never supplies a ball position. A joint image template checks the triangle and adjacent plus sign at one consistent offset.
- Supplemental observations are marked explicitly. They cannot provide the two primary observations required per side or the third required on at least one side. This held back [an ambiguous midfield challenge](https://www.twitch.tv/videos/2954983023?t=5137s) where a dark player emerged but prior white control was unclear.
- **Contested gaps** isolates exchanges with nearby opposing bodies, repeated contacts on either side of a short gap and a change of team indicator. These remain uncredited. The report records exactly where the ball was unseen. No missing seconds enter the observed totals.
- The worker fingerprints the models and tracking code for cache invalidation. If the second model or HUD template is absent, it falls back to the primary detector.

## Development checks

[ATLANTICO CF vs Siege](https://www.twitch.tv/videos/2954983023?t=4970s) ran through the background screening queue on a disposable database copy. [The final screen](validation/guarded-screen.json) processed 5,400 samples over 900 seconds, including 4,641 classified as live, in 125.7 seconds including streaming. CPU and network load vary. The job remained queued for the full worker and a second screen request was idle. No official statistics changed.

Ten of 11 Siege lobby names matched repeatedly. Nine had enough evidence to review movement. The left midfielder had 2,389 oriented observations, including 165 with observed team control and 237 with opponent control. The rest were left unclassified by phase. [Per-player clips](validation/guarded-lineup-players.json) include 13 potential control spells across six players. Marker checks test the visible colour and cannot independently establish account identity.

The updated detector added nine ball sightings and removed two indicator mistakes. Of 24 proposed team changes, the stricter movement rule retained nine. All nine matched the sampled review of the proposed windows. Ten other observed switches remained outside that group. The sample was selected by the detectors and used during development. It cannot measure whole-match recall or league-wide accuracy.

[ACG PCS vs DP ESPORT](validation/gpu-contact.json) used both halves, 5,838 samples at 6 Hz. This local run took 86.4 seconds with 876 MiB reserved by PyTorch. The [paired benchmark](validation/contact-trial/comparison.json) compared the same footage and body detections. In 41 close-action checks the primary path found 35 balls within four pixels and the guarded path found 36. Of 35 additional second-half checks, both found 28. The old path misplaced one and the new path abstained there. That frame was used to fit the HUD template. Excluding it leaves **64 correct out of 75** compared with 63 before. All checks are from the development match. The ball passes alone took 11.60 and 12.40 seconds respectively.

The new path proposed 19 changes, including all four reference regains within one second. Four proposals passed the movement rule, **none of the four reference regains**. Four others appeared in contested gaps, including one reference regain. Both groups were checked against selected footage samples. A useful review list still misses too many events for automatic player totals.

The [test suite](validation/test-contact.txt) includes cut boundaries, missing observations, transfer of name evidence, phase exclusions and short challenges. [Interruption testing](validation/camera-resume.json) reproduced all detections on 300 frames with 120 restored after a stop. A fully warm retry restored all 300. [Chrome checks](validation/contact-browser.txt) cover phase filters, seeks, contested gaps, correction import and a 390 px viewport. Temporary comparison images were removed. The original source files are unchanged.

## Reproduce

Run from the research workspace. The commands require the local fixtures, saved labels and trained models. The queue check needs the original Twitch archive and uses a database copy.

~~~powershell
python -m siege_ai_v2.contact_bench --crops
python -m siege_ai_v2.camera_screen --contact
python -m siege_ai_v2.check_live_screen --trial
python -m siege_ai_v2.check_contact
python -m siege_ai_v2.check_camera_resume
python -m siege_ai_v2.check_review_ui
python -m unittest discover -s siege_ai_v2 -t .
~~~

The next accuracy test needs independent, densely labelled possessions and identity switches across different broadcasters. The current model cannot guarantee a named track for every participant through a match, identify the cause of every turnover, or establish league-wide throughput from these timings.

