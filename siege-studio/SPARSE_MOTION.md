# Following a faint RCB marker

In the [Atlântico–Siege passage starting at 5,327 seconds](https://www.twitch.tv/videos/2954983023?t=5327s), the original display lost the brown RCB for 48 consecutive samples. The main camera and the two radar readers each miss part of the movement. A single uniform interpolation across the gap would miss the turn.

## Method

The additional pass in `siege_ai_v2/sparse_motion.py` runs after the other readers. It searches only unfilled intervals between observed endpoints, using staggered radar readings at their quarter-step offsets. It checks speed and changes of direction, tries alternative paths through competing peaks and rejects conflicts with teammates or camera positions. Evidence from the regular radar frames checks the proposal. Longer paths require additional camera sightings. Both radar readers observe the same video and their errors can be correlated.

This is a display estimate. It cannot change a control event or give a player credit for a recovery. The desktop requires two exact endpoints and matching name evidence. It keeps existing anonymous camera coordinates when the entire fragment agrees. Existing saved runs remain unchanged.

## Results

* The [full worker](validation/sparse-worker.json) reconstructed one additional passage, frames 2,147–2,194. There were 57 staggered detections, ten regular radar checks and eight supporting camera readings. The worker processed 900 seconds in 149.6 seconds with 1,148 MiB reserved in PyTorch. It stayed in review with no player-stat or club-motif writes.
* The [browser replay](validation/sparse-review.html) includes a tracking check for intermittent colour readings. [Browser validation](validation/sparse-visibility.json) verified the estimated marker and the raw toggle throughout the passage. Missing RCB samples fell from 645 to 597. There are still 65 missing passages. All eleven teammates were present at 2,818 of 4,767 tracking samples.
* The [desktop test](validation/sparse-native-all.txt) verified all 49 transitions at full opacity, four preserved camera coordinates and 43 net additional locations. Frame 2,185 was already interpolated by the old viewer. The first test compared that estimate as if it were a measurement. The final test distinguishes the previous estimate from the observed positions.
* The [masking experiment](validation/sparse-mask.json) used continuous, high-confidence second-half radar tracks. For each trial it hid the interior positions from the solver and randomly removed 46% of staggered samples in expectation. Of 48 eight-second trials, 46 produced a path. Across those 2,208 positions the median discrepancy was 0.483 m, the 95th percentile 1.082 m and the maximum 1.943 m. Seven positions in shorter trials exceeded 2 m. These errors are relative to the original radar, before the final camera and regular-reader checks. They do not measure identity accuracy during genuine occlusions.
* Applying the same checks to the earlier red-triangle replay without camera projections added no paths. The current result has limited scope. The next gap class is brief losses with weak colour readings on one or both sides.

Run `python -m siege_ai_v2.check_sparse_mask` against the stored numeric observations. The live test uses `python -m siege_ai_v2.check_live_worker --radar --paired` in a private queue copy. The [Python suite](validation/test-sparse-all.txt) passed 478 tests and the Rust suite passed 31.

