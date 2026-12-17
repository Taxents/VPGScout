# Single-feed recovery on an unfamiliar Clubs radar

[Interactive tracking review](validation/solo-review/lineup.html) · [Browser check](validation/solo-browser.json) · [Movement candidates](validation/solo-runs.json)

## Scope

Fixture 1664581 on [Noir's broadcast](https://www.twitch.tv/videos/2953157619?t=1480s) has coloured triangles and red discs with pale outlines. The earlier kickoff detector returned no usable opening. The automatic job could compare short sections of the two recordings and review the main camera. It could not follow most off-screen markers through the rest of play.

The new single-feed detector takes only Noir's radar crop. It uses the triangle model trained on synthetic motion and background patches from a different source. It does not depend on the transferred disc model or on ACG detections. In this example fixture discovery still benefits from the opposing archive because the scoreboard tags do not establish the clubs. The queue retains its publication checks.

## Implementation

- For roster-enabled CUDA jobs at 1280 by 720 and six samples per second, the decoder feeds the uncompressed 224 by 128 radar region to a three-frame network. Raw crop storage is bounded to 98 images and only sparse detections survive. It stops early when the ordinary opening is recognized, GPU memory is insufficient or the first 160 seconds have too little compatible shape evidence.
- The [tracker](../siege_ai_v2/solo_radar.py) uses the opponent outline, local colour contrast, shape counts and the live mask. It builds short paths from unique reciprocal nearest neighbours. It requires three or more observations, at least two strong readings and no more than eleven surviving markers per shape at each sample. It splits at cuts. A proposed gap of one to six samples needs compatible motion on both sides, a clear advantage over competing paths and no collision. The renderer shows estimated positions hollow. The raw option removes them.
- Gold ball candidates require a unique high-scoring peak, marker support and another compatible sample in the same shot. A candidate is not a touch. The camera view and existing control ledger remain separate. The [viewer](../siege_ai_v2/solo_radar.js) uses the same timestamp for the two views. A local marker number never becomes a roster assignment.
- The review lists long continuous examples with at least 15 nominal metres of displacement and at least 85% observed samples. The off-ball selector examines two-second passages every half second. It requires 13 uninterrupted observed locations for the moving marker, at least four same-shape peers and a gold candidate at every sample, excluding camera cuts, stationary and inactive intervals. The marker must remain six nominal metres from the ball, travel at least eight metres in net displacement and exceed the median peer movement along its path by five metres. Candidate paths must be reasonably straight. These are exploratory thresholds. They do not establish a tactical intention or that the runner was open.

## Measured behaviour

[Raw probe](validation/solo-mask.json) · [Compressed probe](validation/solo-mask-compressed.json) · [Queue decode](validation/solo-stream.json) · [Source checks](validation/solo-spots.json)

The 1,014-second probe covered 6,084 samples, of which the earlier camera report classified 4,884 as live. For the standalone comparison the final extra sample in that camera report was left empty. All the raw detector arrays matched the separate single-pass queue decode exactly.

| Input | Median displayed markers | At least eight per side | All 22 displayed |
|---|---:|---:|---:|
| Indexed JPEG frames | 16 | 1,981 | 136 |
| Original decoder crop | 18 | 2,431 | 197 |

The raw path produced 77,589 observed marker positions, 1,883 estimates and 2,149 supported gold samples. The one-pass video and radar check took 33.74 seconds without audio. Rereading compressed frames cost 24.59 seconds for the radar stage alone. The timings are separate runs and include variable source delivery. A complete marker count cannot establish identity or accuracy.

The masked second-half test removed one player from 170 separated windows selected for strong continuous observations. The tracker restored 94 windows, with no different return endpoint and no maximum error over two nominal metres among those accepted. Only six of 26 one-second removals passed. These are filtered, easy examples measured against the original detector. They do not estimate switching errors when two players cross.

Four whole-second samples with 22 displayed markers were selected across the recording. The spot check identified 55 distinguishable markers in three frames and matched all 55 within two radar pixels. At [27m17s](https://www.twitch.tv/videos/2953157619?t=1637s) the initial four-second lead-in sought two samples late. The continuous reference recheck matched 21 of 22. This recheck followed inspection of the discrepancy. The reference locations and initial mismatches are preserved. The [fixed time origin trial](validation/seek-anchor.json) produced zero whole-sample offsets at seven seek points across three sources, with five byte-identical results. Two later Noir windows differed slightly. Short opposing-view lookups now anchor the frame grid at zero before trimming.

The [first movement example](https://www.twitch.tv/videos/2953157619?t=1532s) was inspected in 13 successive radar crops, samples 315 to 327. A red disc moves toward the penalty area while remaining apart from the gold marker. The displayed shift is about 11.3 nominal metres versus 0.2 for the median of six other disc markers along that direction. This supports a movement observation only. The count of candidates is capped at 40 and favours the more visible marker class. No frequency or rating should be calculated from this list.

## Validation

The [independent example check](../siege_ai_v2/check_solo_examples.py) recomputes distance, peer projections, missing evidence and timeline boundaries from exported samples. It exposed seven earlier examples that overlapped intervals marked stationary or inactive by camera analysis. The selector now excludes these. The [Python suite](validation/test-solo-python.txt) includes checks on dropped frames, boundaries, cancellation, incompatible palettes and streaming batch edges. The interactive test checks raw and estimated positions, movement playback, camera toggles, source links and two older reports rendered with the updated template.

## Automatic publication test

[Published single-feed review](validation/solo-integrated/auto_1664581_noir_nexo_vs_acg_prolific/lineup.html) · [Paired view](validation/solo-integrated/auto_1664581_noir_nexo_vs_acg_prolific/pair-review.html) · [Worker record](validation/solo-integrated.json) · [Verified examples](validation/solo-examples.json)

The full private queue run finished in 483.25 seconds with 1,074 MiB peak reserved by PyTorch. It resolved the match from the available broadcasts and reached REVIEW with one run, zero scouting writes, no outstanding lease and no retained frame directory. The 6,085-sample report matched the raw probe counts above. The exported control, contact and camera-ball JSON files matched the preceding run byte for byte. The active database and its saved matches were untouched.

Chrome verified 677 timeline positions, toggled estimates at 124 of those, checked eight movement buttons, exercised all 40 off-ball examples and also checked 384 paired timestamps with six gold sequences. Independent recomputation covered all 520 samples of the 40 examples. There were 31 disc examples and nine triangle examples. The queue job started before the final fixed-time-origin change for short secondary clips. That change was tested separately on seven seeks. It has no effect on primary single-feed reconstruction.

To reproduce, use python -m siege_ai_v2.check_pair_worker with local dependencies and the public recordings available, then python -m siege_ai_v2.check_solo_browser --worker, python -m siege_ai_v2.check_solo_examples --worker and python -m siege_ai_v2.check_pair_browser --solo. Browser checks require local Chrome and the project's Playwright dependencies.

