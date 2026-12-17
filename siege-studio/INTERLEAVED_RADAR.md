# Interleaved radar and identity checks

The [Atlântico–Siege broadcast](https://www.twitch.tv/videos/2954983023?t=4970s) is the development fixture. The 900-second sample contains 5,400 camera steps. All comparisons below use that one source. These are engineering checks on continuity and identity, with no independent labels for a full match.

## Sampling and reconstruction

For eligible paired coloured-disc jobs the existing FFmpeg decode now packs two more 224 × 128 radar crops into the unused strip. Camera input stays at 6 Hz. A three-frame local classifier reads those staggered crops at 12 Hz in batches. The path solver orders both readers on a 24 Hz grid. Source frames can repeat. The two readers share the broadcast and can make correlated errors.

The second pass checks local agreement against the same clip shifted 1.5 seconds in either direction. It retries unresolved intervals and rechecks isolated conflicting points. Estimates stay outside statistics. If the extra reader is unavailable, the original paired playback remains usable.

## Measurements before the identity check

| Isolated automatic queue run | Previous reader | Interleaved |
|---|---:|---:|
| Wall seconds | 138.24 | 145.25 |
| Internal role gaps | 465 | 399 |
| Short gaps | 179 | 145 |
| Long gaps | 151 | 140 |
| RCB gaps | 65 | 47 |
| Visible RCB samples | 3,485 | 3,734 |

The camera, control and player logs matched byte for byte. Peak reserved GPU memory was 1,148 MiB on the RTX 4070 Ti. Wall time includes network variation. The isolated queue kept the fixture in review and wrote no player statistics or motifs.

On the separately saved track set, the aligned second reader added 92 windows. Both wrong-time controls added zero. The second-half masking check recovered 181 of 183 clear stretches. The 95th-percentile nominal error rose from 0.839 to 0.920 m and two stretches still exceeded 2 m. The second reader could see the original pixels. This tests recovery of missing primary detections, not complete visual occlusion.

[Gap audit](validation/interleaved-worker-audit.json) and [browser checks](validation/interleaved-browser.json) cover every listed internal gap. The named pitch has a margin to keep the near-post keeper visible. The test checks 92,134 circle draws, gap seeks, source links, raw comparison and adjacent-sample midpoint rendering. It cannot certify which person a dot represents. Leading and trailing absences are outside the gap count.

## Identity before interpolation

At [1h31m31s](https://www.twitch.tv/videos/2954983023?t=5491s) the keeper colour briefly appears near midfield between two goal-line observations. The new check runs before movement windows, evidence and track hashing. It requires two implausible jumps around a short fragment, nearby flanking positions, continuous teammate tracks, live play, no supplied cut, aligned timing and repeated same-colour evidence near the flanks. It uses no fixed goalkeeper zone. Rejected observations are retained separately for inspection. The raw comparison draws orange crosses for the selected role. A changed timeline gets a new review key.

At [1h28m09s](https://www.twitch.tv/videos/2954983023?t=5289s) the right-back colour is ambiguous during a fade. The filter abstains. Both source checks used sampled radar crops. Neither establishes continuous human review.

Reproduce with Python modules under siege_ai_v2. Run test_track_outliers, check_interleaved_controls, check_witness_mask, check_live_worker --radar --paired, check_outlier_worker and check_gap_browser --outlier in that order. The comparisons depend on local numeric fixture archives. The live test uses a temporary database copy. Existing desktop caches remain unchanged.

## Full queue rerun with quarantine

The [146.10-second queue run](validation/outlier-worker.json) reserved 1,148 MiB and remained in review. Six raw readings were removed from the named track. Five had previously qualified for the player log. GK observations fell from 3,608 to 3,603 and segments from 42 to 41. The other ten player records matched exactly. Only the binding keys changed in the control log.

The [updated replay](validation/outlier-review.html) has [398 internal gaps](validation/outlier-audit.json), including 47 at RCB. Two jumps joined into one longer unknown interval. The number of missing role samples rose from 3,187 to 3,194. This reduction of one gap is not a recovery. [Chrome checks](validation/outlier-browser.json) tested 92,126 circle draws and every gap, including the keeper exclusion and [raw comparison](validation/keeper-cross.png). All 418 Python tests passed. No saved user run, deployed model or installed cache was replaced.
