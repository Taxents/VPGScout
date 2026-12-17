# Recovering faded Clubs radar markers from a second broadcast

[Open the comparison](validation/shape-review.html) · [Automatic passage evidence](validation/shape-worker-evidence.json) · [Browser check](validation/shape-browser.json)

Noir Nexo and ACG Prolific show complementary HUDs on fixture 1664581. In one recording Noir appears as coloured triangles and ACG as red discs. In the other recording Noir appears as blue triangles and ACG as coloured discs. A marker which is hard to distinguish from grass in one view can still be located in the other. The recordings carry different compression, HUD offsets and transparency.

## Local model experiment

1. The existing three-frame model trained for white opponent triangles often classified the outlined blue triangles as discs. A second model was trained on the RTX 4070 Ti using synthetic outlined triangles, coloured discs and 11,732 moving background patches from a different archive. [Training record](validation/discs-training.json).
2. The synthetic variant helped on clear frames but missed many faded markers. A second training stage used 358 three-frame examples from the Noir passages starting at 1580 and 1696 seconds paired with matching ACG video. Strong primary positions provided approximate shape targets in the secondary view after correcting the HUD offset. Nearby uncertain pixels were ignored. The training code received neither names nor identities. The [training log](validation/shape-transfer-training.json) records the first-half windows. The second half was excluded from training.
3. [Shape matching](../siege_ai_v2/pair_shapes.py) requires a unique nearby observation in both feeds within two radar pixels. Each class must beat both time shifts of 1.5 seconds and the deliberately reversed class test by at least threefold. An implausible count above eleven rejects that class at that instant. The renderer exposes an optional comparison layer on eligible GPU runs. The previous gold detector continues to supply ball evidence because the transferred model has poor ball sensitivity.
4. Only the two selected 32-second review windows are processed. Crops are held in memory during the comparison. Matching uses fixed local model copies, with no additional network request beyond the existing second broadcast. Insufficient evidence leaves the earlier peak comparison available. The layer cannot create tracks, names, touches, ratings or possession events.

## Results and limitations

Median simultaneous marker agreements per sample on the second-half windows were as follows.

| Noir archive start | Initial model | Synthetic retraining | After first-half transfer |
|---|---:|---:|---:|
| 2040 s | 2 | 1 | 7 |
| 2212 s | 3 | 2 | 9 |

[Initial](validation/shape-evidence-1.json) · [Synthetic](validation/shape-evidence-2.json) · [Transferred](validation/shape-evidence-3.json)

The queue's two selected windows were separately decoded with the primary FrameStore JPEG settings, using the same clock anchors and passage selector as the saved automatic job. Both windows were outside training. The second window overlaps the earlier second-half evaluation by 13 seconds. There were 3,600 agreements over 384 samples, with 51 samples reaching sixteen or more. Two samples were empty and none reached all 22. Excluding nine boundary samples at each end for a fair time comparison gave 3,264 aligned pairs against 318 time-shifted and 22 reversed-class pairs. The browser test checked switching between both layers at every sample. Re-seeking returned seven gold sequences versus six in the earlier full run. These remain unverified.

One [manual spot check](validation/shape-spot.json) covered 19 distinguishable markers on Noir sample 55 of the 2040-second continuous decode. The primary model agreed with all 19. The transferred detector on the faint second feed agreed with just three after offset correction. This is a challenging example, not a population accuracy estimate. No name or colour assignment is inferred from this experiment. Shared game state, noisy teacher positions and tuning on a single fixture mean that transfer to other matches is still unproven.

Use python -m siege_ai_v2.check_shape_worker for the two compressed passages while the originals are available and python -m siege_ai_v2.check_pair_browser --shapes for local navigation checks. The archived full run retains its original page and CRC. The newer comparison is separate.

## Short-clip timing

A direct seek to [Noir at 34m08s](https://www.twitch.tv/videos/2953157619?t=2048s) repeated the first decoded image eight times. The exact visual content first seen at that seek was actually sample 55 of the continuous 2040-second capture. This opening freeze could incorrectly suggest a stationary marker. The offset did not persist through the rest of the clip.

The opposing-view decoder now starts up to four seconds early, trims at the requested frame and rebases output timestamps. The frame count is bounded explicitly. The [six-window comparison](validation/seek-bias.json) tested two start points each on Noir, ACG and Siege, checking every byte of 36 consecutive 224 by 128 BGR radar crops at each start against continuous decoding. All six matched exactly after the change. Two failed with direct seeking. This checks decode consistency on the sampled recordings, not Twitch player scrubbing accuracy. The adjustment applies to the opposing replay clips and the comparison test. The full primary stream is unchanged.

With corrected clip starts the number of empty comparison samples fell from six to two over the 384 timestamps, while the central aligned and control counts were unchanged. [Python suite](validation/test-shapes-python.txt) passed 355 tests. The GPU check exercised the actual comparison function with a compressed primary frame store. Discovery and queue publication were covered in the earlier full run, which predates the shape layer.

