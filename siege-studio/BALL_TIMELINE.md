# Control and ball travel

[ATLANTICO CF versus Siege](validation/player-log.html) includes radar, the ball timeline and the player log. [ACG PCS versus DP ESPORT](validation/camera-travel.html) demonstrates the fallback when the opening radar cannot be read. The latter plots camera coordinates and draws the recent visible path. Camera movement affects those coordinates. No video or named actor is reconstructed from that path.

![Ball timeline](validation/ball-timeline.png)

Select an evidence type, use **Previous** or **Next**, then **Replay passage**. The strip spans the recording window. A gap stays in the denominator even when the ball disappears. Source time is in seconds from the start of the broadcast or assembled local recording.

## What counts as evidence

The existing ledger requires repeated camera contacts. The new layer gives every sample a state while keeping those ledger assignments intact. A candidate needs a ball moving with a nearby body for several consecutive observations. A close rival, a stationary body or a fast sweep across the feet can veto that signal. A travel candidate needs an uninterrupted, sufficiently direct path between observed controls with no extra contact or competing motion candidate in the gap. It provides two review windows. It does not award possession time, infer ball height, assign a pass result or add any player credit.

| Stored fixture evidence | ATLANTICO–Siege | ACG–DP |
|---|---:|---:|
| Total samples at 6 Hz | 5,400 | 5,838 |
| Repeated control samples preserved | 686 | 534 |
| Additional motion candidates in samples | 73 | unavailable |
| Travel sequences for review | 8 | 3 |
| Unseen ball during active, non-stationary samples | 1,346 | 2,625 |

The original ACG screen retained no full body boxes. Newly generated camera screens can save compact motion cues instead. The [development check](validation/ball-timeline-check.json) verifies that 7,445 bytes of those cues reproduced the same states as 1,459,767 bytes of body data for Siege. This comparison concerns just the motion inputs. The full radar route still needs its body observations.

The nearest visible radar marker agreed with the camera controller's team on 80 of 244 comparable samples. The camera motion rule agreed on 457 of 457 overlapping samples. It sees the same detector outputs as the reference and can abstain. These numbers measure consistency with existing controls on different subsets. They cannot establish accuracy or validate the extra 73 samples.

## Native frame review

I inspected consecutive 30 fps crops from the two original local ACG–DP halves. The [annotations](../siege_ai_v2/travel_labels.json) store source hashes and inclusive frame ranges. Three proposals selected by the detector supplied 97 frames in total. The examples below are development checks. They do not measure missed passes or whole-match performance.

| Half and local time | Reviewed frames | What was visible |
|---|---|---|
| First, 00:30.53–00:31.47 | 916–944 | Blue played left under pressure towards another blue player by the sideline. |
| First, 05:52.87–05:53.80 | 10586–10614 | A diagonal ball reached a blue player closely shadowed by white. Exact contact was obscured. |
| Second, 00:45.03–00:46.30 | 1351–1389 | Blue carried and accelerated the ball rightwards. A teammate met it with a defender closing. |

In two cases the final control sample fell outside the visually estimated release bracket. In the second half that sample was frame 1355, with release around 1362–1365. All six review windows overlapped their annotated brackets after adjustment on these examples. An unseen game is needed for an independent timing test. No temporary footage was saved.

## Reproduction

Run from the workspace with the original local halves and cached screens.

```powershell
python -m siege_ai_v2.check_ball_timeline
python -m siege_ai_v2.check_camera_timeline
python -m siege_ai_v2.check_match_log
python -m unittest discover -s siege_ai_v2 -t . -p "test_*.py"
```

[Regression log](validation/test-ball-timeline.txt). These checks exercise report construction, filtering, playback, gap handling and original control preservation. Full GPU reprocessing of both fixtures remains outstanding.

## Filling missing radar ball locations

In the [lineup replay](validation/player-log.html), enable **Smooth playback** and open **Estimate details**. Turn smoothing off to compare the original observations. A dashed circle marks an estimate. The replay uses the camera view to fill missing radar locations only when the broadcast supplies enough pairs of visible players and radar markers to calibrate the pitch.

- A camera contact requires sustained control evidence or sustained relative motion near the feet. A neighbouring ground observation on the same side must support the location. Opposing cues, contested contacts, dead play and implausible travel suppress estimates.
- A short path needs anchors on both sides, camera sightings throughout, a speed limit and checks on lateral deviation, curvature and possible height. Long flights stay unresolved. The line represents a possible ground path. It does not measure ball height.
- Two flanking contact locations and a consistent middle sighting can flag an isolated radar jump. The alternative appears only with smoothing enabled. Both original observations and control attribution remain unchanged.

On fixture 1658021 the broadcast supplied 1,517 raw radar ball dots. The replay added 287 camera contact estimates, 44 camera-checked path positions and seven original linear estimates. It flagged isolated disagreements at samples 3072 and 4834. Rebuilding the analysis with and without the display layer preserved all 5,400 ball and controller records and all 47 sustained control spells.

### Hidden radar test

Run `python -X utf8 -m siege_ai_v2.check_pitch_ball` to reproduce the [masked results](validation/pitch-ball-check.json). Each test removes each target once in a staggered window. The camera, player markers and remaining radar samples stay available. The table measures the camera recovery component only. Error percentiles cover returned estimates, excluding abstentions.

| Hidden samples per window | Estimated out of 1,517 | Median difference | 95th percentile | Over 4 m |
|---|---:|---:|---:|---:|
| 1 | 414 | 0.45 m | 1.27 m | 5 |
| 2 | 368 | 0.55 m | 1.51 m | 5 |
| 4 | 295 | 0.61 m | 1.59 m | 6 |
| 8 | 240 | 0.60 m | 1.54 m | 6 |

This is a same-fixture consistency test. The held-out dot can itself be incorrect. The largest single-sample disagreement reached 63.87 m. The data cannot establish which reading was correct. Review the five single-sample discrepancies against original video before using any recovered position in a scouting metric.

