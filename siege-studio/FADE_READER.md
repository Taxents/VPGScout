# Recovering anonymous movement at the edge of a visible track

[Open the replay](validation/fade-review/lineup.html) · [Preview](validation/fade-preview.png) · [Streaming measurements](validation/fade-stream.json) · [Model comparison](validation/transparent-metrics.json)

In the replay, expand **Recovered movement** under the pitch. Select a passage and use half-speed replay. Disable smoothing and replay the same passage to see the primary detections alone. Dashed white circles mark estimates. The larger solid ring follows the chosen marker.

## What changed

The [local training run](validation/transparent-training.json) used 984 triplets of radar crops from the first half of [Noir Nexo against ACG Prolific](https://www.twitch.tv/videos/2953157619?t=1480s), fixture 1664581. Strong detections provided approximate centres. The [training code](../siege_ai_v2/train_transparency.py) blended these with grass and moving pitch lines outside the radar, varied transparency, and simulated noise and motion reversal. The second half was excluded from training this model. No real player names or event labels entered training. The 1,250 optimization steps took 12.27 seconds, excluding source reading and preparation. The candidate is a separate 360 kB weight file.

Replacing the original reader raised the second-half median from 18 to 19 but decreased opposing-view disc agreements from 7,448 to 6,541 across 1,314 comparison samples. The replacement also produced more frames with too many triangle paths. We retained the original model and its full output.

The additional reader runs on the same 98-crop batches when the red-disc HUD is detected. No second decode or opposing VOD is required for this step. With insufficient GPU memory, failed optional weights or an incompatible HUD, the primary reader remains available. The [path extension](../siege_ai_v2/fade_extension.py) requires a continuous auxiliary path aligned with two successive observed samples on the same primary track. It can extend forward or backward by at most nine samples (1.5 seconds) without crossing a cut, exceeding 11 markers on a side, or approaching another player too closely. It rejects sharp changes of direction, ambiguous proposals and unsupported short fragments. All extensions carry quality zero. They cannot provide an observed position for a selected player, a ball candidate, or an off-ball example. An extension can still follow the wrong player.

## Real streaming test

The [rehearsal](../siege_ai_v2/check_fade_stream.py) processed 6,084 primary samples in 38.74 seconds on the RTX 4070 Ti. PyTorch reserved up to 1,018 MiB. The earlier single-reader run took 33.74 seconds. Network time varies between runs. Rebuilding the report took another 1.18 seconds using archived camera analysis and one additional inactive sample. These timings exclude the full camera detector, fixture discovery and other queue work. The original primary peak arrays matched byte for byte. All prior marker positions, gold candidates and the camera control ledger were preserved.

| Full recording | Previous | With extensions |
|---|---:|---:|
| Live samples | 4,884 | 4,884 |
| Median markers displayed | 18 | 18 |
| At least eight per side | 2,462 | 2,628 |
| All 22 displayed | 203 | 218 |

The 1,046 additional positions belong to 364 passages across 337 anonymous tracks. At [39m05s on Noir](https://www.twitch.tv/videos/2953157619?t=2345s) a faint triangle moves up from the lower part of the radar. Five sample pairs were inspected with [the opposing feed](https://www.twitch.tv/videos/2953135352?t=3850s). The second feed is extremely faint and cannot verify each centre or establish the player's identity.

## Validation limits

- [Simulated dropouts](validation/extension-metrics.json) removed a triangle from the primary detector output for three to nine samples. The auxiliary model could still see the original pixels. Across five seeds and 515 trials on repeated second-half windows, the new pass restored 1,744 of 2,476 positions still missing after the existing tracker. The 95th percentile deviation from the original detection was 0.84 nominal metres and the maximum was 1.39. No restored point was more than 0.15 metres closer to another observed triangle than its intended target. This checks primary detector failure on previously strong paths. It does not simulate both readers losing all visual information.
- In the supported second-half comparison sections, 115 of 259 new positions agreed with a unique opposing-view marker within two radar pixels. Shifting that comparison by half a second either way produced 33 matches each. Reversing the team produced two. Both detectors can miss or confuse players, especially in overlapping clusters.
- [Negative controls](validation/fade-controls.json) replaced the auxiliary input for 90 seconds with the area outside the radar. The standalone model found 992 triangle peaks there, but no extensions survived the tracking checks versus 58 using the radar. Shifting the auxiliary feed by one second across the match still produced 147 or 171 extensions, versus 1,046 aligned. At five seconds this fell to 47 or 68. These tests are on a single fixture.
- [Browser verification](validation/fade-browser.json) checked all proposed passages and anchors, raw and smooth playback, 1,542 estimated marker pixels and 677 timeline samples. The [independent movement check](validation/fade-examples.json) recomputed 40 examples. The [Python suite](validation/test-fade-python.txt) passed 379 tests.

The new replay is a separate validation export using archived camera evidence. It does not modify existing saved reports, the native renderer or player profiles. Future supported streaming reviews use the auxiliary reader automatically. The next validation need is a separately labelled fixture with this HUD, including wrong-player checks at close crossings.

