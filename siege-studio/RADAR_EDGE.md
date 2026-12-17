# Following markers after a reset

[Replay](validation/edge-review.html) · [Coverage](validation/edge-visibility.json) · [Desktop verification](validation/edge-installed.txt)

In the [Atlantico versus Siege archive](https://www.twitch.tv/videos/2954983023?t=5036s), several players relocate while the HUD fades at samples 397–399. A new play starts at 400. The RCB returns to the original tracker at 416. Two staggered readings of the same HUD agree on the moving disc for 11 of the preceding 12 samples. The viewer estimates the missing centre at 413 between adjacent readings. The path stops at 404 and never crosses the reset.

The [reader](../siege_ai_v2/radar_edge.py) starts at one strong observation beside a gap at the edge of live play. It follows at most four seconds and requires colour agreement on at least 80% of the added samples. A single missing reading can be interpolated between observations. Nearby competing markers, reachable high-confidence colour conflicts, camera disagreement, teammate crossings, recording boundaries and timing failures can veto the path. Older reports receive a separate check for simultaneous team relocations. Estimates stay outside player analysis.

The browser adds 12 RCB samples and five LB samples at 1974–1978. All 11 roles are visible at 2,965 of 4,767 live samples. The RCB still misses 522 samples across 60 gaps. A separate desktop export produced seven proposals. Only the two paths matching the fresh report were migrated. An existing anonymous camera track already covers 404–405 and another covers 413–415. Keeping their coordinates leaves seven new RCB and five new LB positions. The previous cache is in `backups/edge-20261213T111543849Z`. The app executable and saved analysis are unchanged.

## Validation limits

The [mask test](validation/edge-mask.json) hid one side of known paths in 12,336 directional attempts. It retained 5,917 and accepted none of 1,962 nearby teammate substitutions. Across 75,973 comparisons the 95th percentile disagreement was 0.84 nominal metres in both halves. Forty-seven exceeded two metres and the maximum was 4.25. A reachable conflicting colour veto reduced the prior maximum of 7.72. The same HUD underlies both the reader and withheld observations, so these overlapping trials measure consistency only. This is a CPU replay of numeric evidence from one game.

Run `python -m siege_ai_v2.check_partial_mask --edge`, `python -m siege_ai_v2.check_partial_joint --edge` and `python -m siege_ai_v2.check_render_visibility edge` with local inputs. [Python](validation/test-edge-all.txt) passed 580 tests. The Rust suite passed 42 including the installed cache audit.
