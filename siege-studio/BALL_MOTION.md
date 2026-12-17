# Recovering ball movement through HUD overlaps

[Review the automatic reconstruction](validation/ball-motion-worker/auto_1658021_atlantico_cf_vs_siege_at_4970/lineup.html) or open the saved ATLANTICO CF vs Siege match in Match Room. In the role viewer, smoothing exposes evidence for estimated positions. In Match Room a halo identifies an estimate. Switching smoothing off returns to the saved positions.

## What the two views show

Sampled crops from [the pass at 1h24m30s](https://www.twitch.tv/videos/2954983023?t=1h24m30s) show an orange marker overlapping a triangle. The flat radar classifier frequently reports a second orange teammate even though the orange striker is visible elsewhere. Lowering its ball threshold also admits bright player kits behind the transparent HUD.

The new solver uses the two extra 12 Hz radar readings around each camera sample. It checks velocity, competing detections, camera agreement and continuity across successive estimates. A confused orange detection needs a separate strong orange teammate. Orange is excluded from the teammate fit for the camera projection. The opponent fit reuses the same transformation already computed for player reconstruction. Both fits share the camera ball detector and can share errors.

At [1h33m27s](https://www.twitch.tv/videos/2954983023?t=1h33m27s) a player's legs cross the radar. At [1h34m44s](https://www.twitch.tv/videos/2954983023?t=1h34m44s) the action is concentrated near the right penalty area. The two large disagreements at samples 3825 and 4287 were 33.54 and 46.72 nominal metres. The viewer identifies them as disputed and allows inspection of both paths. Neither is an independently adjudicated label.

## What passed on fixture 1658021

| Measurement | Before | First trial | Revised |
|---|---:|---:|---:|
| Role viewer positions | 1,855 | 2,009 | 1,974 |
| Bracketed interruptions during play | 330 | 338 | 323 |
| Gaps longer than one second | 107 | 97 | 101 |

The first trial showed more flashes. The revised pass keeps 35 isolated positions in the evidence file and suppresses them on screen. Chrome checked 484 playback points including the disputes, labels and raw toggle. The native desktop independently starts with world positions, including camera contacts. Its replay cache adds 178 samples across all recovery methods. Visible-to-missing transitions within continuous play fell from 340 to 290 in both the saved and freshly processed run. Trails end at a gap, cut or implausible jump. The native test checks the sampled state before drawing.

The comparison removed every raw ball from the role track and kept only opponent triangle detections at regular radar timestamps for calibration. Of 1,517 saved radar positions, 536 also had accepted off-cycle estimates. Median disagreement was 0.32 nominal metres and p95 was 0.84. The two large disagreements above remain in the result. Shared video, already derived player tracks and selection toward visible balls limit this comparison. Accuracy during actual occlusions and transfer to other HUDs remain unverified.

The private GPU worker processed 900 seconds in 129.26 seconds and reserved 684 MiB in PyTorch. Match status stayed REVIEW. The ball estimates are available only in playback. Direct observed coverage stays at 37.7%, and the worker wrote zero player statistics or club motifs. Possession events and ratings still need independent validation.

[First trial](validation/paired-ball-check.json) · [Revised replay](validation/ball-motion-check.json) · [Worker](validation/ball-motion-worker.json) · [Rust tests](validation/test-full-ball-motion.txt) · [Python tests](validation/test-ball-motion.txt)

Run python -m siege_ai_v2.check_live_worker --radar --paired for the private worker, python -m siege_ai_v2.check_paired_ball for the masked comparison and browser check, and python -m siege_ai_v2.check_camera_paths --ball for the saved match cache. These tests require the local fixtures. The worker also requires the original VOD.

