# Following a player back into view

[Replay](validation/partial-review.html) · [Browser coverage](validation/partial-visibility.json) · [Installed desktop audit](validation/partial-installed.txt)

A long loss can contain a well-observed return. On fixture 1658021 the RCB disappears between samples 1598 and 1626. At [the return in the original archive](https://www.twitch.tv/videos/2954983023?t=5239s), the numerical camera and radar observations support 1615–1625. The first 16 missing samples stay unresolved. The [solver](../siege_ai_v2/partial_joint.py) tests both ends separately, retains only an unambiguous single proposal and stops at joint camera and radar evidence. It requires the colour on both staggered radar readings at the measured endpoint. It also checks reachability to the far end, continuous separation from teammates, live boundaries and competing evidence. The two HUD readings are correlated.

## Verification

The [stress test](../siege_ai_v2/check_partial_mask.py) removes teammate data from camera calibration, masks 19 interior samples and tries linking each side separately. Nearby teammate substitutions initially passed in both halves. A high-confidence colour check at the measured endpoint rejected all 1,724 substitutions on the rerun. Of 9,174 directional attempts, 886 passed. Across 9,473 comparisons against withheld strong tracker positions, median disagreement was about 0.54 nominal metres and p95 was 1.01 in each half. The largest disagreement was 7.08 metres. These overlapping windows share one game and are development evidence. No attribution or rating uses these estimates. [Mask results](validation/partial-mask.json).

From the stored worker measurements the browser gained 32 samples, 16 each for RCB and CAM. Complete team coverage went from 2,940 to 2,958 of 4,767 live samples. The RCB still has 60 gaps covering 534 missing samples. No dim or duplicate transition was seen between adjacent available positions. Missing detections remain visible as gaps.

The saved desktop run has different anchors. It accepted RCB 1964–1968 and CAM 3454–3460 and 3525–3533. The 1615 return was absent from the desktop export. The installed cache adds five positions and revises three earlier estimates by 0.41–0.68 metres. All measured coordinates remain. The original cache is in `backups/partial-20261213T110908339Z`. The app executable and saved analysis are unchanged. Reopen the replay to load the cache.

Run `python -m siege_ai_v2.check_partial_joint`, `python -m siege_ai_v2.check_partial_mask` and `python -m siege_ai_v2.check_render_visibility partial` with the local numeric fixtures. The [Python suite](validation/test-partial-all.txt) passed 576 tests. The desktop suite passed 41 including the local fixture audits.
