# Following anonymous players through longer gaps

[Noir and ACG replay](validation/extended-noir.html) · [Mindset replay](validation/extended-mindset.html) · [Numeric trials](validation/extended-evaluation.json) · [Rust audit](validation/test-extended-rust.txt)

The previous [short motion trial](OPPOSING_MOTION.md) left many interruptions when a player was missing for more than half a second. Blindly extending it to a second and a half caused incorrect handoffs. A returning teammate could look like the best continuation a few frames before the actual player emerged.

## How a proposed movement is checked

For the supported triangle and disc HUD, require measured samples on both sides, a unique destination and compatible motion. Check other players starting or ending within ten samples of the gap. A competing return can cancel the proposal even if it would fail the straight movement test itself. At a close encounter, withhold ambiguous assignments. If the gap exceeds half a second, compare the straight line with a cubic curve using both velocities. Reject substantial disagreement. Beyond a second, require at least two additional weak sightings along the path. Do not extend beyond 1.5 seconds.

The selected estimates appear only in replay. The native worker writes a separate playback file tied to the exact run and match file checksum. It maps both teams through the primary lobby side, verifies each endpoint against the exported position, and skips cuts and non-live play. The renderer first performs its usual same-track interpolation, then considers these links. It refuses to overwrite a measurement, reuse a named track, bridge the keeper, exceed eleven players or cross a cut. The extra observations from the opposing broadcast remain optional in the HTML replay.

## Where the rule failed during development

- Noir sample 5729. Two nearby opponents disappeared in the mask. Movement suggested a return further down the pitch. The held-out marker remained near its original spot. A competing return in the immediate area now prevents a join.
- Mindset sample 1466. A second player appeared after one missing sample. The true marker returned later. The previous comparison considered only players present at a single return time. The new comparison includes alternatives arriving earlier or later.

These cases informed the rule. They are development checks. Masking an existing marker tests recovery of that recorded path, without establishing the real user's identity. The two-player trials select nearby markers within seven nominal metres on at least one sample. They include teammates travelling in parallel and do not establish precision on all crossings.

## Results on retained match observations

| Replay | Added motion samples | Isolated count deficits before and after | All 22 before and after |
|---|---:|---:|---:|
| Noir lineup | 211 | 186 to 165 | 268 to 278 |
| Noir lineup including optional secondary markers | 700 | 186 to 161 | 268 to 280 |
| Mindset lineup | 285 | 201 to 180 | 293 to 299 |
| Noir desktop including contrast repairs | 249 | 196 to 167 | 148 to 156 |

The last row comes from loading the real queue export and applying a separate validation layer in the native renderer. The tests compare exact coordinates for every pre-existing dot and inspect the midpoint as each estimate hands off to the next sample. The desktop and HTML baselines are different. Counts are player samples or team-count deficits, never counts of people. All 22 excludes any ball requirement.

The single-player test masked one to six consecutive samples, removed nearby weak peaks and split the fragment identifiers. Of 4,760 attempts, the system proposed 2,902 joins. All selected the original returning fragment and 2,882 stayed within 1.6 nominal metres at every hidden sample. On the additional two-player schedule starting at sample 14 of each 18-sample cycle, 1,695 of 5,556 hidden tracks received joins. All selected the original returning fragment and 1,694 stayed within tolerance. The schedules overlap and the original detections are fallible. The tests deliberately use clear measured flanks.

In the actual Noir gaps, 96 of the 211 extra positions could be compared with five to eleven opposing-feed detections on that team. Only 57 had a marker within 1.6 metres. When the other feed had eleven detections, 11 of 13 agreed. The sample is small and the other feed misses players too. Do not use the masked success rate as a scouting accuracy figure. No new grades, names or possession claims follow from these estimates.

## Reproduction

Run from the workspace with the retained observations available. The first command prepares the numerical cache used by the native test.

```powershell
python -m siege_ai_v2.check_fragment_motion
python -m siege_ai_v2.check_fragment_browser
siege-studio\build_msvc.cmd test --offline anonymous_gap_audit -- --include-ignored --nocapture
```

