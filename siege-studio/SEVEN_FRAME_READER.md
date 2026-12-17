# Radar motion across a second of footage

[Noir replay](validation/seven-review/lineup.html) · [Mindset replay](validation/seven-mindset.html) · [Mindset camera change](validation/visible-mindset.png)

## Where players disappeared

Two separate failures mattered. In the supported second-half Noir windows, 1,383 of 2,240 opposing-feed triangle sightings missing from the old replay had neither a nearby primary peak at 60/255 nor an auxiliary candidate at 155/255. The earlier threshold audit used all samples with 4–11 confident triangles in a supported window. The [stricter comparison](validation/seven-scores.json) below removes the nine samples at each edge to make the time-shift control comparable.

At [1h34m40s on Mindset](https://www.twitch.tv/videos/2952239231?t=5680s) the reader found 21 markers and the camera classifier excluded the entire sample. Six full-field samples a second apart showed ongoing play and a change of camera framing. Losing every marker for 2.5 seconds here was a visibility decision. Training a stronger detector alone could never resolve that blank replay.

## Local training and repeatable checks

The [seven-frame network](../siege_ai_v2/train_seven.py) starts from the original three-frame network. Its first convolution takes seven BGR images centred on the timestamp, with the original kernel in the middle and zero initial weights for the additional images. At six samples per second the first and last images span one second. The output is a triangle heatmap. Individual names, touches and ratings are outside this model.

The [training run](validation/seven-training.json) used 1,188 windows in the first 400 seconds of the [Noir recording](https://www.twitch.tv/videos/2953157619?t=1480s), with approximate positions from strong primary detections and registered triangles on the opposing broadcast. Augmentation included actual moving pitch backgrounds, varying opacity, horizontal reflection, time reversal and negative windows outside the HUD. Training took 29.92 seconds for 2,400 steps on the RTX 4070 Ti, excluding input preparation. The opposing reader had previously been calibrated on first-half material. Neither view is ground truth.

At 155/255, the seven-frame model recovered 426 of 1,843 absent locations in 702 held-out second-half samples, against 334 for the previous auxiliary model. The delayed control rose from 50 to 66. Detections outside the HUD over 540 samples fell from 824 to 467. More than eleven candidates still occurred on 157 of the 702 radar samples. Independent Mindset raw triangle matches fell from 19 to 18 on the earlier set of 20 marked centres. These limitations rule out trusting raw network output alone.

The [stream reader](../siege_ai_v2/seven_radar.py) holds six crops between batches. The primary reader still provides all measured positions, palette evidence and ball hypotheses. After the original links are fixed, an additional pass tests unclaimed endpoints using primary peaks plus distinct auxiliary peaks of at least 175/255. It checks competing paths, collisions, acceleration, cuts and flank colours. Remaining endpoints may receive short supported extensions. The [isolated extension comparison](validation/seven-paths.json) preceded that additional pass. The combined pass reduced short dips on both recordings where extension alone increased them on Noir.

The [guarded streaming replay](validation/seven-stream.json) read 6,084 samples in 38.55 seconds with 1,018 MiB reserved by PyTorch. The primary arrays were byte-identical. Nonempty auxiliary output matched direct seven-frame inference. Rebuilding the report from those arrays and cached camera analysis took approximately two seconds. This excludes fixture resolution and full camera processing. The Mindset report uses its independently decoded seven-frame arrays and cached primary observations. The new reader runs on supported anonymous triangle jobs. Native named-player playback and previously published reports remain unchanged.

## Separate camera exclusion handling

The [visibility check](../siege_ai_v2/radar_visibility.py) requires a bounded 3–24 sample exclusion, a visible radar on both sides of the interval, sustained moving red markers, sufficient coloured detections and unique local motion paths. It splits at cuts. A frozen radar, abrupt displacement or missing signal blocks recovery. The [viewer](../siege_ai_v2/solo_radar.js) uses separate negative keys and labels the passage **Radar visible · Play unconfirmed**. These direct detections appear in both raw and smoothed playback. They never enter live coverage, ball inference, the player log or rating inputs. Camera exclusions can include set pieces and other inactive passages. The original classification stays intact.

## Result on the default anonymous replay

| Metric | Noir before | Noir after | Mindset before | Mindset after |
|---|---:|---:|---:|---:|
| Total visible marker samples | 81,085 | 84,853 | 87,408 | 92,051 |
| Sum of absolute changes in team counts | 4,030 | 3,562 | 4,720 | 4,110 |
| Short dips on coloured side | 552 | 545 | 679 | 612 |
| Short dips on red side | 406 | 355 | 498 | 444 |
| Samples with all 22 visible | 218 | 268 | 247 | 304 |
| Camera-excluded samples shown | 0 | 132 | 0 | 162 |

[Playback measurements](validation/seven-replay.json) include the display-only layers. A short dip counts a fall below a team count threshold for one to six consecutive samples before that count returns. Each threshold from one to eleven is measured separately. Count changes across both feeds fell 12.3%. Neither metric catches a player swap that keeps the count constant.

In [paired windows](validation/seven-alignment.json), 318 of 922 estimated coloured positions had a nearby confident opposing marker, compared with 215 of 584 previously. The new displaced controls found 45 early and 43 late. Agreement as a fraction fell from 36.8% to 34.5%. The second feed frequently fades too. These results establish more corroborated locations and substantial residual uncertainty.

On [eight additional sampled Mindset frames](validation/seven-centres.json), 56 of 60 manually marked triangle positions matched within two radar pixels, up from 32. All 24 gains came from the three frames at 5680–5682 seconds. That passage motivated the visibility fix and is a regression case. The other five sampled frames remained unchanged. This is a location check with ambiguous markers omitted. No full-match accuracy or identity claim follows.

[Chrome checks](validation/visible-browser.json) covered all 294 newly visible samples and 5,322 detections in both modes. [Replay checks](validation/seven-browser.json) covered 677 timeline samples, 1,851 rendered estimate checks and 2,004 extension positions. [403 Python tests passed](validation/test-visibility-python.txt).

## Reproduce from the research workspace

The first two commands use the original public streams, numeric registration caches and guarded GPU. The later checks use local arrays, saved camera analysis and Chrome.

~~~powershell
python -m siege_ai_v2.check_seven
python -m siege_ai_v2.check_seven_stream
python -m siege_ai_v2.score_seven
python -m siege_ai_v2.check_seven_paths
python -m siege_ai_v2.check_seven_replay
python -m siege_ai_v2.check_seven_links
python -m siege_ai_v2.check_seven_centres
python -m siege_ai_v2.check_visibility_browser
python -m siege_ai_v2.check_solo_browser --seven
python -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
~~~

