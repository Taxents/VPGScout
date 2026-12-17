# Camera ball tracking and control review

**Update** — [Live tests and automatic kit checks](LIVE_VALIDATION.md) extend these development results. The fast review can now match scoreboard colours to shirt clusters on supported broadcasts. Manual kit confirmation remains available for benchmarks.

[Open the expanded review](validation/camera-review.html) · [Original seven sequences](validation/review.html) · [Lineup-first identity](LINEUP_TRACKING.md) · [Earlier baseline](GPU_VALIDATION.md)

**Scope.** This is a development check on VPG fixture 1653934, ACG PCS 2–1 DP ESPORT. The two local videos total 973 seconds at 30 fps. Studio evaluated 5,838 samples at six per second. The sample labels, model development and evaluation all come from this same fixture. No league-wide accuracy claim follows. Do not assign player totals from the camera candidates.

## What changed

- The earlier detector could reject the ball's own shadow and prefer a player marker. The [new local camera model](../siege_ai_v2/camera_ball.py) predicts centres at stride two from a 960 × 540 image. The model weights are local to the Python worker. It can observe a ball without reading a minimap or overhead name.
- Bright pitch-side advertising merged with the white scoreboard. When the default locator fails, Studio checks the green badge, both team rows and the clock. [Scoreboard coverage](validation/ball-coverage.json) increased from 749 to 921 seconds with the same final score and all three score changes. This includes stoppages with a visible clock.
- The player detector used to exclude the entire lower centre even after the radar faded. It now compares the brightness of the panel and nearby pitch to retain visible feet. Calibration still masks the panel to avoid using its lines as pitch markings.
- Camera inference shares decoded live batches with D-FINE. There is no second network request or full-frame spool. The worker limits its additional batch to eight, reduces it after GPU allocation failure and isolates sidecar errors. It writes camera-control.json for review on verified CUDA runs. The Match Room lineup report includes potential changes and linked source times when available.
- [Temporal tracking](../siege_ai_v2/ball_path.py) considers multiple peaks and neighbouring observations in both directions. It rejects ambiguous, isolated and implausibly displaced peaks. The tracker writes no interpolated ball. [Control analysis](../siege_ai_v2/camera_control.py) compares ball and foot positions in units of player height, checks opposing challengers and relative motion, separates long stationary spells and breaks on excluded frames, cuts and supplied period boundaries. A selection icon alone never creates an event. A visible delivery can support a candidate when the receiving touch is hidden. Events keep contact and marker counts for both teams.

## Ball observations

The [95 selected centres](validation/ball-centres.json) come from the first half, outside ten seconds on either side of the three original first-half review moments. Training used original and re-encoded frames, scale and colour variation, flips and same-frame negatives. The [second model](validation/ball-training-v2.json) also saw high-scoring mistakes from the first model. Labels are approximate and the mine contains repeated negatives.

| Selected visible centres | First model | Second model | After temporal filtering |
|---|---:|---:|---:|
| Half one | 17 / 20 | 18 / 20 | 18 / 20 |
| Half two | 16 / 21 | 20 / 21 | 17 / 21 |
| Both | 33 / 41 | 38 / 41 | 35 / 41 |

[Checks](validation/ball-checks.json) use a four-pixel radius at 960 × 540. The first two columns use the highest peak through Studio's resize and JPEG path. These are selected visible samples around the four reference regains. They omit obscured centres. The filter removed six centres and accepted no misplaced point on this set. [Standalone ball timing](validation/ball-bench.json) measured 32.98 seconds in the second detector, including resize and transfers. The full isolated check took 80.96 seconds, including file verification, decoding, compression and paired checks.

The filtered path covered 2,916 of 5,526 scoreboard-visible samples. A [random crop screen](validation/ball-screening.json) of 80 accepted second-half observations outside the original check neighbourhoods found one apparent indicator error and one unresolved overlap. Several frames show the ball waiting for a restart. The screen does not estimate missed-ball frequency. Consecutive detections in a single recording are correlated.

## Control review

The [expanded queue](validation/camera-review.html) uses the known white home and blue away kit mapping for this fixture. It merges matching events by half, side and time. The seven original dispositions remain intact. Fifteen additional candidates are pending. [Cropped sequence notes](validation/camera-screening.json) are prompts for review only. In particular the aerial contest at 173 seconds needs a second-ball check. The original totals still reflect four reviewed regains, with only one individually credited pair.

| Original reference in source seconds | Side | New camera candidate |
|---|---|---|
| H1 17.95 | ACG | H1 18.333 |
| H1 235.50 | ACG | H1 235.667 |
| H2 137.83 | DP | H2 138.500 |
| H2 365.12 | ACG | H2 365.333 |

The [camera comparison](validation/camera-comparison.json) matches all four on the correct side within one source second. The reviewed throw-in, second ball and unclear delivery did not receive a matching proposal. The earlier baseline matched zero. Three of the four recovered examples have partial contact evidence. These windows informed development and cannot be used to pass the plan's held-out precision and recall gates.

The viewer can toggle the ball ring, seek between observed frames, inspect an individual proposal and export a correction. Corrections for the expanded queue are tied to the source files, model output, parent review and revision. Import them from the workspace with the following command using the actual export path.

~~~powershell
python -m siege_ai_v2.camera_review "path/to/camera-corrections.json"
~~~

The import rejects stale revisions, foreign runs, unknown or duplicate event IDs and inconsistent sides. It does not update the live player database.

## Worker replay

On the RTX 4070 Ti the [balanced worker](validation/gpu-camera.json) took 488.11 seconds from local decode through export and reserved up to 582 MiB in PyTorch. It used a temporary database copy with the fixture lineup, an isolated output directory and no network retrieval. The [integrated comparison](validation/camera-integrated.json) found 2,916 ball samples, 732 possible contacts and 22 candidate changes with the worker's own kit classifier. The camera result matched the four reference regains. The older pitch-based branch matched zero and its evidence check failed. Only 180 samples had cross-calibration. No player track passed identity verification.

This run preceded the final co-motion check that filters passes travelling close to stationary players. The separate ACG–DP review uses that check and a known kit mapping. It found 19 camera proposals, four of which matched the seven existing decisions. The merged queue has 22 rows. The merged count and the earlier worker count happen to coincide. They describe different sets of events.

## Lightweight player model

[PlayerNet](../siege_ai_v2/fast_players.py) estimates body centres, offsets and visible height. [Local training](validation/player-training.json) took 31.31 seconds and reserved 1,010 MiB. It used 8,609 D-FINE boxes from 474 frames in the first half, excluding windows within ten seconds of the original labels. The student saw no second-half training frames. The first experiment selected border padding in place of players. Masking the unsupervised border before peak selection resolved that failure. A synthetic regression case puts stronger false responses along the right edge.

| Isolated camera pass | Time | H2 reference positions matched | Fraction of student positions matched | Regains matched |
|---|---:|---:|---:|---:|
| [Native 540p frames](validation/fast-camera.json) | 49.22 s | 45,339 / 46,088 | 79.32% | 2 / 4 |
| [Worker resize and JPEG](validation/fast-stored-camera.json) | 103.75 s | 45,291 / 46,088 | 80.20% | 4 / 4 |

Both passes use the saved broadcast mask and known kit order. They include local read, detections, kit features and candidate extraction. They exclude coverage discovery, calibration, full tracking, identity and export. The native shortcut also flagged the unresolved delivery. Retain the worker codec for evaluation. Each row uses a one-to-one assignment within seven pixels at 960 × 540 and a D-FINE threshold of 0.5. Extra detections can be false positives or D-FINE omissions. Agreement cannot measure true precision or identity continuity.

### Transfer to a different recording

[Three public opening excerpts](validation/camera-transfer.json) are from the same Siege broadcast. Each covers 20 seconds. These are candidate fixture mappings as discussed in the [lineup checks](LINEUP_TRACKING.md). The larger model is the reference.

| Archive | Live samples | Accepted ball samples | Reference positions matched | Student positions matched |
|---|---:|---:|---:|---:|
| [SG–ILL](https://www.twitch.tv/videos/2954983023?t=2768s) | 120 | 80 | 91.33% | 86.43% |
| [VPG–SG](https://www.twitch.tv/videos/2954983023?t=3792s) | 120 | 71 | 96.94% | 81.21% |
| [ATL–SG](https://www.twitch.tv/videos/2954983023?t=4986s) | 117 | 101 | 94.65% | 87.55% |

Twelve evenly spaced accepted observations per opening were screened in crops. Most had a visible ball at the predicted position. A boot overlap near ATL sample 107 is ambiguous. No missed-ball, possession or identity labels were collected from these clips. Temporary crops were removed and frame stores closed.

## Experimental worker and action checks

The [first integrated PlayerNet run](validation/gpu-student.json) took 377.7 seconds including local decode, 22.6% less wall time than the earlier full run. It reserved 426 MiB of PyTorch memory. Both runs used six samples per second on the same local files. They are single runs and the implementation changed between them. The small model is confined to an isolated benchmark with publication disabled. The worker's camera branch [matched all four reference changes](validation/student-integrated.json) among 21 proposals. Cross-calibrated samples decreased from 180 to 137. No individual identity passed. The older pitch-based branch matched one of four regains.

The raw event count rose from 104 to 538. This is a warning. The action detector allowed the nearest player within 4.2 metres to become the receiver after two samples. The separate control detector requires a more sustained observation. A player running past a ball or a switch in tracker ID can produce a false pass. In the initial experimental export, the ball adapter also inherited the previous detector's source label. The source named dfine in that specific student run means the local camera ball model. Subsequent runs record camera_ball separately.

The [pass check](../siege_ai_v2/pass_evidence.py) now runs before tactical aggregation. A possible pass needs a known receiver, adjacent control spells in one segment, agreement on time, team, track and position, and no reuse of the same transition. An interception must also have a matching defensive observation. When the camera stream is available, both ends require at least two contact samples on the expected side. Held candidates remain in pass-proposals.json with reasons. The proposals are excluded from pass, interception and downstream tactical calculations. If the camera stream is unavailable, the coverage field pass_camera_check records that only the control check ran.

| [Replay of the recorded event streams](validation/pass-audit.json) | D-FINE | PlayerNet |
|---|---:|---:|
| Initial pass proposals | 78 | 321 |
| Initial interception labels | 8 | 102 |
| Passes supported by consecutive control spells and paired outcomes | 0 | 9 |
| Remaining with camera contact checks | 0 | 5 |
| Of those, possible completions / interceptions | 0 / 0 | 4 / 1 |

**These counts are insufficient for a passing profile.** The contact rule was developed on the same nine examples. It can miss quick one-touch combinations and occluded touches. The two checks share inputs and do not provide independent validation. The D-FINE run illustrates the risk of suppressing real actions. A blank candidate set means insufficient evidence.

### Inspect the nine clips

Open **Pass review** in the [expanded replay](validation/camera-review.html). Each button seeks to 2.5 seconds before the proposal. H1 and H2 times below are seconds within the local source files. The following notes come from sampled sequences at six Hz. They are separate from accepted corrections and player ratings.

| Half and time | Initial call | Sample observations |
|---|---|---|
| H1 20.17 | White completion | White releases near the circle and a teammate receives. |
| H1 246.17 | Blue completion | Held. Blue appears to keep dribbling around white pressure. |
| H1 306.17 | Blue completion | Two blue players appear to combine before another challenge. |
| H1 343.17 | Blue loss | Held. A clean release and interception are unclear. |
| H1 447.00 | Blue loss | Held. White emerges with the ball from a crowd. A tackle is possible. |
| H1 448.33 | White completion | White moves it out of pressure. The exact release is obscured. |
| H2 138.67 | White loss | Held. Blue appears to have already won possession and then passes. |
| H2 330.50 | Blue loss | Blue releases towards a white defender who receives. |
| H2 332.50 | White completion | White plays out from the back to a teammate. |

The initial worker output predates the control filter. The replay table applies the final checks to those saved candidate streams. Temporary review crops were removed after inspection.

### Integration check

The [control-filtered worker rerun](validation/gpu-student-checked.json) took 376.2 seconds. It exported 128 events of all types and withheld 410 pass and interception labels. [Its report](validation/student-checked-integrated.json) records that the extra camera contact check was not active yet. The updated ball source label was present. A [regression test](../siege_ai_v2/test_camera.py) reconstructs the original 423 pass and interception proposals from retained and withheld records, then replays them through the final worker function with that run's actual camera stream. It keeps five passes and one corresponding interception, writes 417 proposals to an isolated review file, and rejects an incorrect source offset. This last result is an action-stage replay. The full downstream pipeline has not been timed with this last check.

## First-pass capacity

The [local screen](../siege_ai_v2/camera_screen.py) took [84.30 seconds](validation/gpu-screen.json) from opening the two local files to closing the frame store after report generation. Decode and compression took 19.59 seconds. The scoreboard and coverage check took 12.56 seconds. A single prefetch thread overlapped JPEG reads with GPU batches of eight. Peak PyTorch reservation was 874 MiB with no allocation retries. This excludes the Python interpreter startup, networking and the post-run comparison. The [screen report](validation/gpu-screen/lineup.html) contained 22 roster entries, 20 possible changes, 728 contact samples and all four reference regains. The opening radar was unsupported. There were no named tracks.

This first pass requires checked team tags, a complete fixture roster, a final score and an explicit choice of which side has the lighter kit. A luminosity check rejects close kits. The fixture check cannot establish the correctness of a supplied kit assignment. No publication or automatic queue routing is enabled for this model. It omits pitch reconstruction, player embeddings, event classification and tactical output. It does not replace the full worker.

At this single measured rate, 188 identical local fixtures would take about **4.40 hours** for the first pass, compared with about **19.7 hours** for the experimental full worker. The first-pass target of 120 seconds was met on one recording. These projections exclude unavailable or late sources, retries, downloads, latency, coaching review, other programs and active gameplay. There has been no 188-video replay or 24-hour soak. The scheduler test uses simulated jobs.

## Reproduction

Run from the FC 27 RESEARCH workspace with the installed Python environment, the original footage, the local weights and the validation manifests. The worker benchmarks use isolated copies. Preserve previous results before repeating benchmarks because each command replaces its corresponding validation outputs. For the original unfiltered comparison keep the archived gpu-camera and gpu-student folders.

~~~powershell
python -m siege_ai_v2.lineup_report
python -m siege_ai_v2.check_camera_run
python -m siege_ai_v2.check_camera_run --student
python -m siege_ai_v2.check_camera_run --student --checked
python -m siege_ai_v2.pass_evidence
python -m siege_ai_v2.camera_review
python -X utf8 -m siege_ai_v2.check_review_ui
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout siege_ai_v2.test_acceleration siege_ai_v2.test_lineup_tracking siege_ai_v2.test_camera -v
~~~

For a fresh benchmark use the following commands on an idle GPU. The transfer check requires the public archive to remain available. Omit it for offline use.

~~~powershell
python -m siege_ai_v2.fast_bench
python -m siege_ai_v2.fast_bench --stored
python -m siege_ai_v2.camera_screen
python -m siege_ai_v2.camera_transfer
python -m siege_ai_v2.gpu_bench --match --camera --student --checked
python -m siege_ai_v2.check_camera_run --student --checked
~~~

The [test log](validation/test-camera.txt) covers recoverability, scheduling, tracking, camera detections and replay decisions. The local browser smoke test also covers switching halves, source seeks, correction export and import, overlap protection, unsupported openings and a 390-pixel viewport. Native app launch and a production-wide rollout remain untested.
