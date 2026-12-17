# Camera tracking and possession review

12 December 2026 · [Full review](validation/full-lineup.html) · [Fast review](validation/live-lineup.html) · [Control audit](validation/control-audit.json) · [Player identity method](PLAYER_EVIDENCE.md)

## Reviewing a match

Select a role under **Lineup tracking**. Use **Camera track** or **Possible control** in the clip menu where available. The upper pitch shows radar observations. The separate camera diagram shows the locations of visible markers on the broadcast screen. A player running across this diagram can also reflect camera motion. Missing players remain missing.

**Possession wins under review** shows a potential recovery and the opposing loss together. Select a timestamp to replay and use **Footage** to open the original sequence. **Movement with the ball** requires evidence on both sides. **Indicator change only** surfaces changes in the selected avatar with limited ball evidence. Those do not contribute to the possible win totals. **Review** allows an observer to confirm an open-play change, identify the previous controller and collector separately, or record another outcome. Leave an unknown player blank. A last touch alone does not establish fault.

Export the decisions before closing the viewer. Import restores them only on matching evidence. The review file identifies the fixture, source and a digest of the evidence, roster and model output. Each selected ID must belong to the correct side. Decisions remain local and separate from published statistics.

## Implementation

- Both local worker paths read overhead indicators from player regions already in memory. The camera recognizer needs no nameplate during play. Repeated pre-match lobby readings, stable match participant IDs and kickoff colours determine who is eligible. The classic radar layout currently supports named review clips. Identical opponent markers, weak roles and unsupported layouts stay anonymous.
- Tracks stop at cuts, non-live gaps, duplicate colours, competing peaks, large jumps or implausible size changes. Common camera displacement is estimated from at least four colours. Positions are never interpolated. To check a colour, remove it from the projection fit and use at least four other camera and radar correspondences. Reject poor fits and excessive extrapolation. Two agreements within five radar pixels on one segment and no large conflict are required for an individual camera clip. The local projection tests consistency only. It supplies no new pitch coordinates.
- A supported control interval needs measured ball movement relative to visible feet. Gaps, bouncing paths, depth drift and interrupted views can invalidate a proposed switch. A brief contact needs follow-up ball evidence. One supported transition contributes one gain and one opposing loss. Actor attribution separately needs repeated same-track readings on the ball, consistent with the lobby assignment and direct or nearby radar evidence. The actor remains provisional. The output separates missed ball samples, unsettled contact, unassigned visible ball, exclusions, stationary time and observed control.
- The worker writes `lineup.html`, `lineup-control.json` and `lineup-players.json`. Saved camera detections support offline reruns without downloading the archive. Reports carry review status. Neither the worker nor the viewer promotes this evidence to player profiles.

## Real footage checks

The [ATLANTICO CF vs Siege archive](https://www.twitch.tv/videos/2954983023?t=4970s) covers fixture 1658021. The test processed 5,400 samples at 6 Hz over 900 seconds, including 4,641 classified as live. Both queue runs used disposable database copies and left published player and club rows unchanged. Timings on the local RTX 4070 Ti include streaming. The full report was regenerated from retained detections after the control rules changed.

| Measurement | Fast | Full |
|---|---:|---:|
| [Fast](validation/live-screen.json) and [full](validation/live-worker.json) worker wall time | 124.6 s | 504.4 s |
| Camera observations in short tracks | 23,521 | 24,384 |
| Close cross-view agreements / large conflicts | 4,903 / 6 | 5,387 / 13 |
| Additional player samples beyond radar for nine eligible players | 1,642 | 1,697 |
| Raw change proposals | 24 | 29 |
| Visually supported changes among those proposals | 19 | 22 |
| Changes kept by movement checks | 9 | 13 |
| Visually supported among kept changes | 9 | 12 |
| Kept with unclear prior possession | 0 | 1 |
| Named control intervals with a matching visible colour | 12 / 12 | 16 / 16 |

The two runs overlap. Several intervals are parts of the same play. The [labels](../siege_ai_v2/control_labels.json) come from three-second crops sampled at 4 Hz, with extra samples for disputed views. The checks cover selected proposals and were used in development. They cannot establish full-match recall, continuous identity, independent accuracy or account ownership. The full pass assigned only about 116 seconds to observed team control. The other seconds must stay outside possession shares.

[Rapid interception and immediate loss](https://www.twitch.tv/videos/2954983023?t=5546s) survived both passes. A [shot through defenders](https://www.twitch.tv/videos/2954983023?t=5480s) and a [lofted delivery](https://www.twitch.tv/videos/2954983023?t=5648s) failed the movement checks. Both passes suggested the same RCB at [the midfield interception](https://www.twitch.tv/videos/2954983023?t=5812s). Only one possible Siege regain had enough evidence for a name in each pass.

The separate [ACG PCS vs DP ESPORT check](validation/gpu-auto-kit/lineup.html) covered both local halves in 85.1 seconds. All four known positive examples occurred among 20 raw proposals within one second. None passed strict control checks. All four appeared among 12 indicator review windows. Three other proposals passed movement checks and have no independent verdict. This broadcast needs better ball recovery around occlusions. No league-wide rollout of automatic possession statistics is justified by these samples.

## Reproduction

From the research workspace, run the following against the existing validation results.

~~~powershell
python -X utf8 -m siege_ai_v2.replay_markers --compare
python -X utf8 -m siege_ai_v2.check_control
python -X utf8 -m siege_ai_v2.check_review_ui
python -X utf8 -m unittest discover -s siege_ai_v2 -t . -v
~~~

For fresh inputs use the [worker validation commands](LIVE_VALIDATION.md). Both halves of the local pilot and the original public archive must be available. The [regression log](validation/test-control.txt) includes the database simulation. Its simulated jobs do not measure video throughput. Temporary preview crops were deleted after inspection.
