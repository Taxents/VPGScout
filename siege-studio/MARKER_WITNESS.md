# Testing RCB continuity in Atlântico–Siege

[Automatic comparison](validation/witness-automatic.html) · [Saved reconstruction](validation/witness-saved.html) · [Per-role measurements](validation/witness-audit.json)

## The handoff

The role review and the native pitch have different inputs. The former follows a radar symbol. The latter follows IDs from the saved world model, including anonymous bodies. An RCB marker can therefore survive a camera change in one view while the desktop loses its path. Of 72 potential additional connections in the saved replay before applying confirmation rules, 26 concerned the RCB marker. Several had a rival colour where the marker was expected.

At [1h25m49s in the source](https://www.twitch.tv/videos/2954983023?t=5149s), twelve successive radar crops at 6 Hz show a faint round marker moving right under a triangle. The RCB hypothesis goes from radar position (118,44) at sample 1076 to (129,43) at 1082. The desktop now carries a single anonymous marker from tracker ID 323 to 326 over those five intervening positions. This sampled check does not verify the controller's name. At [1h23m11s](https://www.twitch.tv/videos/2954983023?t=4991s), marker interference and conflicting colour readings prevent a similar join.

## Method

The [optional temporal detector](../siege_ai_v2/marker_witness.py) evaluates three adjacent HUD crops around each normal 6 Hz sample after the coloured-disc opening is recognized. It uses the two crops per interval already produced by the same decoder. The original 12 Hz peak stream remained byte-identical across the [5,400-sample check](validation/witness-stream.json). The second network was calibrated using first-half material from this match. The two readers share the same pixels and cannot independently establish identity.

The offline solver uses extra candidates only in still-open gaps. The two readings at a timestamp count once. Known cuts, disputed intervals, occupied positions and original links stay protected. Timing is checked by matching visible teammates with the second detector around each passage. The aligned count must reach 12 and at least twice the stronger of two controls shifted 1.5 seconds in either direction. Without this check the two false offsets produced 48 and 37 additional browser paths. With it, both produced zero.

For a proposed change of ID the desktop additionally requires at least three consistent readings covering at least 55% of missing samples, no long unsupported interval, no strong conflicting colour and compatible disjoint ID lifetimes. Both IDs must be anonymous or carry the same name history. A rejected trial at sample 3454 displaced an existing anonymous marker, so the exporter now rejects a colour-only join with occupied space along its route. Camera-supported joins retain their separate checks.

## Scope of verification

- On the same stored detections using the automatic path builder, new candidates closed 49 interruptions across roles. RCB went from 87 to 65 interruptions, including a fall from 28 to 23 gaps lasting up to half a second. The more extensively repaired saved browser comparison went from 47 to 45 RCB interruptions. These are separate baselines.
- The [masked second-half check](validation/witness-mask.json) removed 183 stretches of four to sixteen samples from intact high-confidence paths, including their corresponding primary colour peaks. The temporal detector retained the original pixels. It recovered 181 stretches versus 27 in the primary-only comparison. Across 1,663 filled positions the 95th percentile error was 0.84 nominal metres. Two stretches had a worst error above two metres. The reference is the original detector on clear paths. True occlusions are harder.
- The [browser checks](validation/witness-browser.json) tested 3,394 automatic and 3,669 saved RCB transitions with endpoints on both sides. No midpoint had a missing or duplicated RCB. The automatic comparison still had 151 dimmed transitions and four held positions. The saved comparison had 115 dimmed and three held. Missing endpoints remain outside this check.
- The [native regression](validation/test-witness-rust.txt) compared the new cache against the prior one on the same saved world. It retained every visible marker, added 40 displayed samples, adjusted 50 existing estimates by more than ten centimetres and added three ID handoffs. Nine substeps in each new handoff had a single full-opacity marker. The old cache was [backed up](backups/witness-20261213/auto_1658021_atlantico_cf_vs_siege_at_4970.json). The updated display cache has SHA-256 758622f81fd14385b3ee53beeff2c76b55e0d0275afcb1817b38b0285c2849a1. No source match file, player name, event, ball path or grade was rewritten.


## Full queue verification

The [isolated queue](validation/witness-worker.json) decoded the original 900-second match window, completed camera analysis and wrote the [resulting replay](validation/witness-worker/auto_1658021_atlantico_cf_vs_siege_at_4970/lineup.html) in 138.24 seconds on the RTX 4070 Ti. PyTorch reserved 1,148 MiB. The previous pass took 129.26 seconds and reserved 684 MiB. These are individual runs including network time. The [comparison](validation/witness-worker-comparison.json) reproduced the 514 to 465 interruption change and 87 to 65 RCB result. The desktop export increased from 74 to 78 cross-ID proposals. The track key, camera-control file, lineup-control file and player log were identical between runs. The job remained in review because independent radar validation was incomplete. No profile statistics or club motifs were written.

The installed application reads the supplemental cache when loading the saved match. New automatic jobs use the updated Python worker. The Rust change is a regression test. The executable itself did not require a replacement.

~~~powershell
python -m siege_ai_v2.check_witness_stream
python -m siege_ai_v2.check_marker_witness
python -m siege_ai_v2.check_witness_mask
python -m siege_ai_v2.check_live_worker --radar --paired
python -m siege_ai_v2.check_witness_worker
python -m siege_ai_v2.check_witness_browser
python -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture
~~~

[406 Python tests](validation/test-witness-python.txt) · [23 Rust tests](validation/test-witness-rust.txt)

