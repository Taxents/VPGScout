# Siege Studio GPU validation

12 December 2026 · [Open the replay review](validation/review.html) · [Earlier implementation report](IMPLEMENTATION.md)

The [subsequent lineup tracking build](LINEUP_TRACKING.md) adds a native Match Room link and separate radar validation. The measurements below describe the earlier build.

**Decision — withhold automatic possession totals and player credit.** The current reconstruction failed the control check. This was a local test using copies of the Studio database. No new grades, player stats or run metadata were written to the live database. The Python worker and the review opened from Studio have changed. The native executable is unchanged.

## Full replay

The [six-fps benchmark](validation/gpu-match.json) used both original 960×540 local halves of VPG fixture 1653934, ACG PCS vs DP ESPORT. The reference manifest locks each file by SHA-256. The test joined the halves at 480 seconds, used the frozen 22-person VPG lineup in a temporary database, and processed 5,838 samples at 1280×720. The files have no audio. The run used balanced mode and omitted JPEG export. It included local decoding, model loading, processing and export. It excluded interpreter startup, external streaming, queue time and database cloning.

The RTX 4070 Ti ran with driver 621.24 and PyTorch 2.11.0+cu128. CPU limits for the benchmark were four Torch threads and two OpenCV threads. The baseline took **471.4 seconds for 973 seconds of footage**, roughly 2.06× playback speed. The PyTorch allocator reported 392 MiB peak reserved memory. This excludes the driver, other applications and non-PyTorch allocations. The model and runtime were already available locally.

| Work | Seconds |
|---|---:|
| Verify sources, decode and store | 20.4 |
| Broadcast coverage | 14.4 |
| Radar and camera detector | 223.5 |
| Camera handoff, calibration and ball | 91.6 |
| Appearance embeddings and kit classification | 70.8 |
| Tracking | 19.7 |
| Identity and mechanics | 28.1 |
| Remaining processing and export | 2.9 |

### What the video exposed

- Clock coverage passed all nine bins. Both clubs and all three score changes matched the 2–1 result. The model marked 749 seconds as live.
- The [match output](validation/gpu-match/match_analysis.json) contained 11 control spells, zero regains and zero named tracks. The [comparison](validation/pilot-comparison.json) matched none of four reviewed regains within one second on the correct side. Four examples from development footage cannot establish general recall.
- Only 150 of 4,494 live samples used cross-camera calibration. In 4,211 samples the model used its smoothed estimate. Both sides had at least ten tracked players in only two samples. No sample had all 22.
- The first reviewed regain lacked a ball estimate at 18.0 seconds. At 235.5 seconds the camera showed the ball inside the penalty area. The estimate was at 53.79 m along the pitch, close to halfway. At the second-half examples the radar was faded. A ball position was reported in 84.4% of live samples. That percentage measures availability and says nothing about location accuracy.
- The synchronized pitch view shows the saved estimates. Select the second regain, then step to the challenge to see the spatial error. The preview stays separate from the archived corrections.

## Tag review

[Tag OCR](validation/tag-evidence.json) read 1,351 overhead strips in 19.7 seconds. Requiring three nearby, consistent reads produced four spans for two possible names. The first shape-based grouping mixed distinct players. The revised pass suppresses the background and requires each member to match the exemplar. It grouped 903 strips into 53 groups. The [visual audit](validation/tag-audit.png) shows each representative beside two of its weakest matches.

Manual inspection of those examples produced 16 approximate tag readings. Seven agree with a unique, same-side roster spelling after normalization. The other nine remain unlinked. The [review notes](validation/tag-notes.json) are bound to this run and the exact group membership. The review offers 154 multi-frame intervals plus isolated sightings for two labels with no repeated interval. These are selection indicators. A selected player can be off the ball. No automatic credit flows from the gallery.

## Optimizations and safeguards

- [FP16 detector test](validation/gpu-detector.json) over 96 real frames from both halves measured 25.0, 34.5, 41.7 and 42.3 fps at batches 2, 4, 8 and 16. Batch size changed some ball candidates. The existing balanced and full sizes remain 4 and 8.
- One background reader now decodes the next JPEG batch during GPU inference. [Interleaved warm trials](validation/prefetch-bench.json) at fixed batch sizes produced identical detection records across all trials. Median time fell from 2.821 to 2.588 seconds for batch 4 and from 2.449 to 2.259 seconds for batch 8. Camera inference retries one smaller batch on a CUDA allocation failure. A repeated failure propagates.
- [OpenCV mask test](validation/mask-bench.json) compared 72 real triplets. All three masks were byte-identical. Median mask construction time fell from 7.278 to 2.359 ms per set. This excludes decoding and the rest of calibration.
- The [one-minute baseline](validation/gpu-60.json) and [updated run](validation/gpu-60-optimized.json) produced identical frame coordinates, possession, event data, player telemetry and coverage. Their cold timings were **37.96 and 43.55 seconds**, respectively. The time to the first 40-frame progress update after entering detection increased from 6.5 to 15.0 seconds. The original run hit a Windows database cleanup error after export. Explicit connection closure fixed cleanup on both later runs.
- The full replay ran before the optimization changes. There is no measured end-to-end speedup for a complete match yet. The local runs included other development activity. No peak-night GPU capacity claim follows from this sample.

## Verification and next gate

[42 tests passed](validation/test-acceleration.txt). Local Chrome also verified all seven event seeks, the missing ball display, tag previews, correction export, preview edit protection, scoreboard navigation and a 390-pixel viewport. From the research root, run these checks with the original clips and validation files in place.

```powershell
python -X utf8 -m unittest siege_ai_v2.test_review siege_ai_v2.test_rollout siege_ai_v2.test_acceleration -v
python -m siege_ai_v2.review_report
python -m siege_ai_v2.check_review_ui
python -m siege_ai_v2.pilot_compare
```

The benchmark commands below replace their corresponding local validation outputs. Use an idle GPU. Preserve earlier results before rerunning. The stored full-match output is the pre-optimization reference.

```powershell
python -m siege_ai_v2.gpu_bench
python -m siege_ai_v2.gpu_bench --seconds 60
python -m siege_ai_v2.gpu_bench --match
python -m siege_ai_v2.prefetch_bench
python -m siege_ai_v2.mask_bench
```

The next accuracy work is to label ball centers and possession through dense sequences, include quiet play and restarts, and enforce agreement between camera and radar when both are visible. Evaluate camera-only intervals independently. Avoid crediting possession using a projected position when calibration is unsupported. Validate on independent games before enabling league-wide player attribution or drawing tactical conclusions.
