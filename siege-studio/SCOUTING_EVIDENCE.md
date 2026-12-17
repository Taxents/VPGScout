# Scouting and match evidence · 13 December 2026

The [14 December test build and instructions](SCOUTING_IMPLEMENTATION.md) supersede the launch instructions below. The earlier baseline remains here for comparison.

Open [the scouting build](dist/siege-studio-scouting.exe) alongside the existing installation. Search Scouting for a player or load a club. Match evidence opens the latest exported fixture for that participant or club in the default browser. Player lookup requires one unambiguous VPG ID. Club lookup opens the relevant lineup. Native lookup passed for 66 lineup entries across the three active fixtures. The same player can appear in more than one fixture.

- [Noir Nexo vs ACG Prolific](dist/data/scouting-evidence/1664581/home.html)
- [Noir Nexo vs Mindset](dist/data/scouting-evidence/1654168/away.html)
- [GMK Villarreal CF vs Noir Nexo](dist/data/scouting-evidence/1654206/home.html)

## Completed three-match camera trial

Both camera jobs finished. See the [final results and engineering plan](SCOUTING_ENGINEERING_PLAN.md) for all three revisions, comparison masks and publication limits. The browser checks covered 81,570 active playback ticks. All three revisions remain experimental.

## Earlier development trials

The [current marker recovery replay](validation/active-marker-sprint-20261213/noir/index.html) adds 13 estimated positions for a sprint at [38m10s](https://www.twitch.tv/videos/2953157619?t=0h38m10s). Two remaining positions stay weak. Other simultaneous gaps leave the all-player and all-23 counts unchanged. The solver follows isolated same-side radar readings in either direction from a measured endpoint. It rejects ambiguous, conflicting and discontinuous runs. The other two radar trials produced no additional qualifying runs.

At ticks 4860–4872, median distance to the nearest same-side radar peak at 48 intervening camera ticks fell from 3.84 m to 0.71 m. All 48 now fall within 1.5 m. This checks temporal consistency on the same stream. A separate [camera view](https://www.twitch.tv/videos/2953135352?t=1h3m15s) could be calibrated on seven ticks with this runner omitted. The closest body was within 0.52 m on all seven. Selected source frames show a white-shirted runner ahead of a red-shirted opponent. Nearest kit colour alone picked the wrong side on five of the seven ticks in shadow. No named identity was inferred.

### Rejecting the referee

The earlier proposed transfer at ticks 2225–2232 was wrong. [Selected source frames](https://www.twitch.tv/videos/2953157619?t=0h30m50s) show that the extra track follows the purple-shirted referee. The active report retains the gap. A second camera solve of the same pixels cannot qualify a transferred run without radar support.

In the [new single-camera trial](validation/single-camera-unmarked-20261213/noir/index.html), four consecutive incompatible shirt readings prevent a camera-only detection from adding an extra player. A matched radar player stays eligible when the official runs alongside them. The number of sustained same-slot pitch runs within 0.9 m of disputed shirt detections fell from 51 to one. This is a diagnostic proxy. The remaining four ticks occur during a visible overlap with a real runner. Complete samples fell from 4,232 to 4,191 of 5,175 and overlap ticks changed from 306 to 313. This trial was kept separate from the published two-view solution.

The [ACG replay with aerial contests](validation/active-aerial-touch-20261213/noir/index.html) includes a long pass, estimated touch and second flight at [27m48s in the primary broadcast](https://www.twitch.tv/videos/2953157619?t=0h27m48s). Selected frames from the [other view](https://www.twitch.tv/videos/2953135352?t=0h52m54s) also show the challenge and change of direction. Choose **Aerial contest and second flight** in Match patterns. The model fits two arcs sharing the same contact position, using the primary camera, nine raw radar readings and nearby player positions. Estimated peaks are 5.25 m and 3.04 m with a 2.05 m touch. The largest disagreement with a radar reading is 2.68 m. No individual receives credit.

At ticks 1132–1152 the model replaced 19 ground-plane positions with marked estimates. The median distance from the projected ball to the nearest detector peak on 80 intervening frames changed from 7.38 to 1.60 pixels. Both paths were within 30 pixels on 75 frames. These detections were held out of the final fit, although upstream tracking uses temporal context. This is a screen alignment check on one development sequence. It cannot verify absolute height. Withdrawing either camera pixels or radar input rejected the fit. Changing one stored height failed the replay audit. The coverage and movement counts stayed unchanged.

The 97.5% Siege trial is archived outside the three active reports. Mindset and Villarreal include five and two scoreboard readings respectively. Selecting one opens the source timestamp and replay starts ten seconds earlier. The readings match the registered fixture, clock, score sequence and final result. Both OCR archives have an unverified flag. These cues cannot establish the exact time of a crossing or the scorer and do not change the tracking mask.

| Published report | Complete | Player gap only | Ball gap only | Both gaps | Longest player / ball gap within a shot |
|---|---:|---:|---:|---:|---:|
| Noir vs ACG | 4,493 | 515 | 34 | 145 | 9.0 / 5.5 s |
| Noir vs Mindset | 1,900 | 1,105 | 522 | 1,849 | 24.7 / 22.0 s |
| Villarreal vs Noir | 2,603 | 625 | 895 | 1,328 | 26.2 / 24.7 s |

Each count is a 6 Hz sample. A player gap means at least one of the 22 positions remains weak. Longest gaps stop at cuts, stoppages and non-live intervals. Browser tests exercised the three reports at 30 Hz over 80,070 live ticks and selected all seven scoreboard cues. This checks playback and navigation. Full-motion source review remains open.

Run both camera trials with `python -u -m siege_ai_v2.fixture_queue siege-studio/validation/active-three-20261213/baseline siege-studio/validation/state-lab-20261213 siege-studio/validation/single-camera-raw-20261213 mindset villarreal`. The queue waits while FC 27 is running, resumes from saved measurement blocks and writes separate trial revisions. It does not publish them.


The two additions had full-window radar caches with different marker layouts before camera capture. Both have 6,360 samples at 6 Hz, including non-play periods. The ACG report retains two-camera reconstruction. The table below records the original radar controls. Counts include supported estimates and exclude weak guides. Camera resets interrupt paths even when both adjoining samples are supported.

| Radar replay | Live | All players | Ball | All 23 | Coverage |
|---|---:|---:|---:|---:|---:|
| [Noir vs ACG](validation/active-three-20261213/baseline/noir/index.html) | 4,884 | 2,786 | 2,872 | 2,096 | 42.9% |
| [Noir vs Mindset](validation/active-three-20261213/baseline/mindset/index.html) | 5,376 | 2,422 | 2,890 | 1,855 | 34.5% |
| [Villarreal vs Noir](validation/active-three-20261213/baseline/villarreal/index.html) | 5,451 | 3,498 | 3,114 | 2,538 | 46.6% |

Across the three radar controls, the initial 30 Hz audit found 295 excessive player steps within continuous shots. Withdrawing 15 conflicting forecasts removed all 295 while preserving every direct position and every ball sample. Same-side overlaps below 0.5 m changed from 242 to 242, 191 to 194 and 267 to 265 respectively. A second build produced identical timeline hashes.

The [single-camera ACG trial](validation/active-three-20261213/camera/noir/index.html) used only the primary stream and the radar control. It gained 2,137 complete samples and lost seven on the original mask, reaching 4,226 of 4,884. It also recovered 189 possible live samples, all with at least one weak guide. At ticks 1742–1781 a slot changed from an outfielder to a probable goalkeeper. The solver withdrew the conflicting forecasts, leaving 40 weak guides. The 70.57 m single-step jump disappeared. Identity across this gap is unresolved.

Rebuild with `python -m siege_ai_v2.fixture_trials NEW_FOLDER/baseline`. Run `python -m siege_ai_v2.fixture_camera mindset NEW_FOLDER/baseline siege-studio/validation/state-lab-20261213 NEW_FOLDER/camera` and repeat for `villarreal` and `noir`. Missing camera caches require game-guard clearance, a GPU and an accessible broadcast. Review coverage, resets and movement before replacing a report.

### Retrospective radar recovery

The current reports use two cameras for Noir vs ACG and the improved radar reconstruction for the other two matches. The three radar-only runs below isolate the effect of reconstructing moving fragments from previously unused peaks. The solver rejects conflicting paths and keeps unobserved tails weak. All additions carry estimate status.

| Radar replay | Ball supported | All 23 supported | Coverage | Added player positions |
|---|---:|---:|---:|---:|
| [Noir vs ACG](validation/retrospective-radar-20261213/noir/index.html) | 2,932 | 2,117 / 4,884 | 43.3% | 305 |
| [Noir vs Mindset](validation/retrospective-radar-20261213/mindset/index.html) | 3,005 | 1,900 / 5,376 | 35.3% | 0 |
| [Villarreal vs Noir](validation/retrospective-radar-20261213/villarreal/index.html) | 3,228 | 2,603 / 5,451 | 47.8% | 153 |

Across the three radar trials, 136 isolated ball detections and 153 interpolations added 289 supported samples. A competing path disqualified one preliminary estimate. All three kept the previous overlap counts and had zero excessive within-shot steps. Additional player estimates came from 14 runs, with 426 matched readings. Other simultaneous gaps kept those samples from becoming fully supported.

In the masked test, each run sees every third detector frame and no accepted ball anchors. Across three offsets, 216 of 7,437 predictions exceeded 3 m error relative to withheld radar positions. Some samples were predicted in multiple offsets. Median errors ranged from 0.67 to 0.74 m. The test only scores points with an accepted radar reading. It cannot establish the true trajectory in blind intervals.

In Noir vs ACG, 56 newly supported radar ball estimates could be compared with the two-camera reconstruction. Median disagreement fell from 17.53 to 3.00 m. The largest remaining difference was 16.16 m. At tick 1731 the disagreement grew from 7.46 to 14.73 m. The two-camera reconstruction uses some of the same observations and has its own estimation error.

The [single-camera rerun with raw radar](validation/single-camera-raw-20261213/noir/index.html) recovered a further 102 possible live samples compared with the original single-camera trial. The result has 4,232 fully supported samples of 5,175. The active ACG report keeps the stronger two-view result.

### Restart taker beyond the goal line

The [current Noir replay](validation/dual-restart-taker-20261213/noir/index.html) covers all 23 positions with observations or supported estimates at 4,493 of 5,187 live samples (86.6%). The previous revision covered 4,471. There are still 694 samples with weak guides. Full reset links increased from 12 to 21 of 111. Neither ball coordinates nor previously supported player positions changed.

At ticks 4264–4272 and 4300–4312, both views show one stationary player behind the ball. Projecting each foot relative to the ball eliminates the unknown camera translation. The calculation assumes a standing height of 1.83 m and a ball radius of 0.11 m. The two estimates differ by 0.48 m. Their mean puts the player approximately 2.25 m beyond the goal line. The solver requires a single unresolved slot, a distinct shirt in both views and a separate deep opponent. It leaves stretches with two possible slots unresolved.

Across intermediate detector frames excluded from fitting, 33 of 34 primary readings and 34 of 34 opposing readings had a body within three pixels of the fitted foot position. One primary frame missed by 29 pixels. This supports a stationary body. The player assignment and world position remain estimates. Do not attribute this action to a named player.

### High ball and clearance

Select **High ball and clearance** at 00:31:48 in [Noir vs ACG](dist/data/scouting-evidence/1664581/home.html). The original ground projection at sample 2579 was 31 m from a radar peak. Treating the peak as a possible horizontal position gave a plausible height on the camera ray. The joint fit uses 16 primary rays and five radar detections. Fourteen opposing-camera samples support the rise and fall. The mean ray residual is 0.56 m and the largest fitted radar discrepancy is 0.96 m.

Samples 2572–2593 are now estimates. The model puts the peak at 9.3 m and the possible touch at sample 2590.2. The outgoing path joins the existing clearance at 2594. None of the 22 player trajectories changed. The previous ball data can be restored exactly. Complete sample coverage remains 4,471 of 5,187. The new sequence replaces an overlapping movement candidate, leaving 76 ordinary candidates in Noir vs ACG.

Of 88 intermediate primary frames excluded from fitting, 71 had a candidate within 30 pixels. Median nearest-candidate error was 13.6 pixels, p90 was 64.3 and the worst was 257.4. A candidate can be a pitch marking. The test reuses camera calibration and establishes neither ground truth height nor player identity. Removing either feed or radar rejects the fit. The browser and native playback checks used all three active reports. Full-motion human review is outstanding.

## Archived Siege and original Noir comparison

[Siege report](validation/active-three-20261213/archived-1658021/away.html) · [Original comparison](validation/stationary-peer-20261213/compare.html)

The profile combines the existing Studio index and playstyle with reported fixture statistics. Rows without a positive match rating have their fixture figures withheld. The reports contain a local snapshot of these data. Regenerate after updating the database. The tracking files are display-only and anonymous. The software cannot attribute a movement, pass or decision to the selected player.

## Match patterns

The offline scan selects non-overlapping two-second ball movements of at least 15 m with at least three direct samples, no weak ball positions, stops or cuts. It describes lateral travel, estimated height and the number of nearby players. The 84 Siege and 77 Noir sequences are candidates for inspection. No pass completion, intent or possession is inferred.

Use Video sync and coaching overlays to attach the primary uncropped 16∶9 broadcast. The default offset assumes a full VOD. Select Trimmed match for a file starting at the first tracking sample. The external source links open separately. The player, map, ball trail, modelled flight, instruction and pitch-space annotations share a playback clock. Camera overlays disappear without a pose. Arrows and circles are temporary analyst suggestions. The optional pause uses the beginning of the selected displacement as a decision cue.

## Tracking audit

### Stationary ball during a camera change

In Noir the old track jumped 14.98 m at tick 4273 and travelled 33.12 m through tick 4287. The opposing camera held the same ball location across 90 consecutive frames, with matching radar fixes on either side. The replay now shows zero displacement over that interval. Ticks 4273–4286 use 14 estimates. The peer image establishes stillness, while radar supplies the estimated pitch location. The goalkeeper appears beyond the touchline or goal line in the opposing view and the corresponding player assignment remains uncertain.

The verifier compares stored detections and camera motion against the second feed cache. Replaying the correction restores the original ball coordinates and subframes for comparison. No player coordinates or Siege ball samples changed from restart-reveal. This correction improves motion accuracy without reducing the weak sample count.

### Continuity across resets

The original motion check skips transitions marked as cuts. The separate reset audit covers all 127 boundaries between adjacent active samples. That set includes scene changes and restarts. A missing link means continuity is unresolved or the game changed scene. No interpolation is claimed for an unmatched marker.

| Match | Resets | At least one player linked | Player links | Ball linked | All 23 linked |
|---|---:|---:|---:|---:|---:|
| Siege | 16 | 3 | 61 | 3 | 1 |
| Noir | 111 | 71 | 1,426 | 64 | 12 |

The solver checks camera motion and matches each side separately using positions and predicted movement. It rejects ambiguous alternatives, implausible steps and close crossings. Both clients interpolate the accepted links as estimates. In 415 links the destination slot changed. In 412 of those, following the original slot number would have moved the marker by over 3 m in one 6 Hz step. All cuts remain in the data. These links do not establish persistent named identities.

To check matching, the verifier shuffled both teams in 1,920 uninterrupted four-frame windows. It accepted at least one link in 1,815 windows. Of 39,362 accepted player links, 16 disagreed with the existing slot order. Intact windows are easier than actual resets, and the original order is not verified ground truth.

At Noir ticks 2380–2390, the camera and ball stayed stationary while the radar became visible. Tracing ten players back from the clear lineup added 71 estimates using 61 matched readings and ten interpolations. The preceding dark frame retains ten adjusted weak guides. One-to-one matches within 1.65 m rose from 139 to 187 on the primary radar and from 106 to 147 on the second radar. Both feeds contributed to the fit. Previously supported samples and all ball positions stayed fixed relative to release-shape. Some players remain weak on the same ticks.

### Sample coverage

Open Tracking reliability beneath the pitch to jump to any weak interval. The browser test checks all 151 intervals against every exported sample, including the division at camera cuts and goal boundaries. Movements crossing into estimated post-goal footage are excluded from scouting patterns.

Outside estimated post-goal footage, Siege has 91 weak samples out of 4,756, including 54 with weak ball positions. Noir has 653 out of 5,113, including 125 with weak ball positions. These counts retain restarts and uncertain camera transitions. Sampled source inspection showed a pause menu clearing before a touchline restart around Siege tick 4206. Both Noir broadcasts showed continuing play across the tracker cuts at 2223 and 4392. Near 2223 the ball disappears against advertising before an aerial challenge. The fit rejected that interval.

Select Reconstructed flight at 00:36:49 in Noir. The 64.9 m clearance spans ticks 4374–4395 and crosses the player reset at 4392. The solver integrates camera flow between calibrated views, fits horizontal deceleration and a vertical parabola, then smooths horizontal deviations using image rays. It retained 96 primary detections and required an independent rise and descent in the second view (97 detections). Five missing camera poses were filled. All 20 interior ball positions are labelled estimates, including 12 formerly weak positions. Weak player positions remain in that interval.

With every fifth primary detection withheld in rotation, the fitted peak ranged from 9.23 to 9.25 m. Of 94 held-out frames with high-confidence candidates, 90 had a candidate within 25 pixels. The median nearest-candidate distance was 1.86 pixels, the 90th percentile 8.74 and the worst 649.19. The test reuses contact endpoints and camera calibration. Neither image agreement nor a second view of the arc establishes true ball height. The full-data peak estimate is 9.33 m.

| Match | Active 6 Hz | All 23 supported | Ball supported | Camera poses | Active 30 Hz |
|---|---:|---:|---:|---:|---:|
| Siege | 4,788 | 4,669 | 4,714 | 4,736 | 23,940 |
| Noir | 5,187 | 4,471 | 5,008 | 4,854 | 25,935 |

The current replay has 835 samples with at least one weak estimate, down from 848 in pan-flight. Of these, 91 fall in estimated post-goal intervals. All previously supported positions and all ball coordinates stayed fixed in this update. At Siege ticks 87–99, the kickoff graphic masks the radar. Camera flow and continuity of all 22 slots across the release allow the solver to use repeated ring and triangle readings and pitch positions on either side. It reconstructed 109 positions. Offscreen players may have moved before the radar returned.

Noir gained 332 estimates during six scoreboard gaps. The solver follows 290 unused readings through time and interpolates 42 positions. A path can begin or end freely at a cut. Within a shot it must join existing positions. Camera feet take priority when matched to radar. The final replay gained 277 one-to-one matches to the combined readings, including 184 corroborated by the second radar and 55 with pitch matches. The groups overlap.

With every fifth reading masked in rotation at this stage, the solver returned a position for 144 of 290 withheld hits. Against the nearest same-side reading to the original fit, median discrepancy was 0.43 m and the 90th percentile was 1.10 m. At ticks 3236 and 3238 the same anonymous slot moved to a different candidate under masking, by 6.37 m and 5.90 m respectively. The full fit has radar and pitch support at 3236. This is a sensitivity test. It cannot verify identity through a crowded corner.

An earlier team solver repaired two missing deep paths in Noir at 6 Hz ticks 1686–1847 and 2559–2609. It recovered 39 weak positions in the second interval. Other players still have weak positions there.

The solver assigns 11 disjoint paths through existing markers and unused radar detections. Visible players receive priority. Longer interpolations require observations at both ends. New positions remain estimates. Slot permutations persist to the next cut and have no verified connection to lineup identities. The audit reconstructs the original slots and repeats the fit from stored scans.

With the second radar withheld from this assignment step, one-to-one matches within 1.65 m on that feed rose from 430 to 473 and from 97 to 110. Earlier tracking stages used both feeds, so this measures consistency only. The final two-feed fit gained 213 primary and 56 secondary matches. Noir same-side overlaps below 0.5 m fell from 609 in net-rebound to 576 after kickoff repairs and 560 after joint assignment.

The flag-run revision recovered 82 weak player samples and 11 weak ball samples relative to through-contact-20261213. The corner approach uses repeated boot-to-ball offsets and post-kick agreement across the two broadcasts. The nominal player height and run timing are approximations. The stationary ball rules require repeat evidence on both sides of a fade.

The net-rebound revision recovers another 242 weak Noir player positions. It adjusts 63 additional guide positions which remain weak. Every previously supported player coordinate stayed fixed. All 871 samples with at least one weak position remain flagged. Of those, 91 are in the estimated post-goal intervals. The report identifies 32 Siege and 74 Noir samples after a goal, excludes movements starting then from scouting patterns, and keeps those frames in the full replay audit.

The Siege goal at [01:34:47 in the broadcast](https://www.twitch.tv/videos/2954983023?t=5687s) exposed a false return toward the goalkeeper. The new fit replaces four interpolated ball samples and two false camera detections with six estimates. It retains the rejected coordinates and image candidates. The 30 Hz path uses the score change, opposing directions of travel, goal dimensions and observations of the rebound. The fit has a median ray residual of 0.50 m. The fitted height and net contact time lack independent ground truth.

## Testing missing player paths

The new pass links unused detections through time before assigning a player slot. It pools camera-to-radar offsets across surrounding frames, prioritizes visible feet and checks for competing players. After a confirmed restart, a slow path can follow a unique exit location backwards with support from both feeds. During uninterrupted play a disputed exit slot disqualifies a new assignment.

In simulated group gaps, the accepted estimates had a 90th-percentile error against withheld pitch detections of 1.01 m on Siege and 1.23 m on Noir. The corresponding straight-line errors were 3.89 m and 3.04 m. These are selected subsets of repeated masking trials. In the more difficult Noir test using only future endpoints and two feeds, the median was 0.77 m and the 90th percentile 1.75 m. The maximum fixed-slot error reached 26.20 m. A plausible position can still belong to a different player. No anonymous estimate qualifies for individual scouting credit.

The [Siege](validation/net-rebound-20261213/siege/local_trials.json) and [Noir](validation/net-rebound-20261213/noir/local_trials.json) window tests exercise the combined solver, including earlier passes. Their worst fixed-slot errors were 14.63 m and 16.13 m respectively. The two test designs use different windows and different missing observations.

An optical-flow fit constrained by camera poses before and after the gap recovered 83 poses. Withholding three interior fits at a time, Siege accepted 2,397 of 3,462 held-out poses and Noir 2,241 of 3,342. Centre disagreement at the 90th percentile was 0.145 m and 0.191 m respectively. The worst discrepancies were 1.48 m and 3.06 m. This measures consistency with existing fits. Absolute pitch accuracy remains unverified.

Automated 30 Hz replay checks found zero missing markers and zero within-segment jump violations in either fixture. Browser and Rust replay tests passed. The overlay checks used a synthetic local video and compared projections against the Python camera model. Visual inspection included selected source passages around the Noir corners at VOD 00:33:55 and 00:38:56. A complete personal full-motion review of both broadcasts remains outstanding. The separate debug executable preserves the installed binary.

## Reproduce from the research root

```powershell
$reports = 'siege-studio/validation/stationary-peer-20261213'
python -m siege_ai_v2.check_reset_links $reports siege-studio/validation/state-lab-20261213
python -m siege_ai_v2.check_open_runs "$reports/noir" siege-studio/validation/pan-flight-20261213/noir
python -m siege_ai_v2.check_pan_flight "$reports/noir" siege-studio/validation/state-lab-20261213
python -m siege_ai_v2.check_continuous_replay $reports
python -m siege_ai_v2.check_view_bridge $reports siege-studio/validation/state-lab-20261213
python -m siege_ai_v2.check_residual_tracks $reports siege-studio/validation/state-lab-20261213
python -m siege_ai_v2.check_residual_tracks $reports siege-studio/validation/state-lab-20261213 exit
$active = 'siege-studio/validation/active-marker-sprint-20261213'
python -m siege_ai_v2.check_marker_sprint "$active/noir" siege-studio/validation/state-lab-20261213
# Reproduce in a new directory with the source measurement caches
python -m siege_ai_v2.check_aerial_touch siege-studio/validation/active-radar-recovery-20261213 siege-studio/validation/state-lab-20261213 NEW_FOLDER/flight
python -m siege_ai_v2.check_player_fusion NEW_FOLDER/flight siege-studio/validation/single-camera-unmarked-20261213 NEW_FOLDER/markers
python -m siege_ai_v2.radar_recovery siege-studio/validation/active-three-20261213/baseline NEW_RADAR_FOLDER
python -m siege_ai_v2.check_deflection "$active/noir" siege-studio/validation/state-lab-20261213 "$reports/noir"
python -m siege_ai_v2.check_revision $active
python -m siege_ai_v2.scout_evidence siege-studio/dist/data/vpg_intelligence.sqlite "$active/noir" "$active/mindset" "$active/villarreal"
python -m siege_ai_v2.check_scout_evidence
python -m unittest discover -s siege_ai_v2 -t .
$env:SIEGE_REVIEW_DIR = (Resolve-Path $active).Path
Set-Location siege-studio
cargo test --offline --bin siege-studio local_profiles -- --ignored
cargo test --offline --bin siege-studio cross_client -- --ignored
```
