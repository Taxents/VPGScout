# Following the same player through a missing stretch

[Fresh replay](validation/curve-review.html) · [Coverage by role](validation/curve-coverage.png) · [Worker](validation/curve-worker.json) · [Camera checks](validation/curve-check.json) · [Native validation](validation/native-curve-installed.txt)

## Failure in the RCB track

Around [1h27m56s](https://www.twitch.tv/videos/2954983023?t=5276s), one radar reading placed the RCB at pixel (176, 64). The camera marker and the two staggered radar readings placed him near (172, 53). The tracker used that outlier as an endpoint. This broke a four-second passage into two gaps with a brief appearance in the wrong place. Short annotated sequences from the main camera and radar supported following the black-shirted runner toward midfield. The visual check does not establish a name.

[The new solver](../siege_ai_v2/camera_curve.py) fixes both ends to observed locations and fits the intervening positions to the camera measurements, penalising acceleration. It checks speed, timing, competing bodies, marker evidence and separation along the whole step. A gap may contain a single suspect reading. Replacing it requires a strong camera reading, camera support on each side and two nearby staggered radar peaks that agree with the camera. The original observation remains accessible with smoothing off. The curve at this sample is (171.406, 52.523). This is an estimate on the small radar, with no subpixel accuracy claim.

## Results and limitations

Across the [fresh browser replay](validation/curve-visibility.json), CAM, LB, RB and RCB recovered 69 previously absent positions and one correction. All eleven teammates were visible together for 2,892 of 4,767 live samples, up from 2,828. RCB was still absent for 560 samples across 61 interruptions. The native viewer recovered 15 previously missing RCB positions and reused eight anonymous locations. Ten LB positions already existed anonymously. They are now continuous through the handoff. A returning anonymous fragment can be reused for a single further observation if the same named track surrounds it, the radar prediction agrees, and no competing body, cut or keeper interferes. The original measured positions do not move.

The guarded worker processed 900 seconds in 152.26 seconds. Player logs, camera control, marker links, pass proposals, the control ledger and the ball timeline remained byte-identical to the preceding blackout worker. The new paths are estimates in the viewer only. They cannot change scouting credit.

## Challenges

The [mask experiment](../siege_ai_v2/check_camera_curve.py) fits the camera using the opposite team's formation. It withholds same-side radar readings in the interval while retaining separate staggered ticks. Windows overlap, and only accepted paths with sufficiently confident regular sightings can contribute to the error comparison. These are consistency checks. Neither the camera nor the radar is independent ground truth.

| Game and half | Accepted windows / candidates | Comparable locations | Median / 95th / maximum disagreement in nominal metres | Wrong endpoints accepted / challenged |
|---|---:|---:|---:|---:|
| [Atlântico, first](validation/curve-mask.json) | 1,101 / 1,964 | 12,357 | 0.47 / 1.00 / 11.85 | 0 / 575 |
| Atlântico, second | 1,721 / 2,854 | 20,836 | 0.48 / 1.03 / 6.88 | 0 / 1,085 |
| [Red opponent layout, first](validation/transfer-discs/curve-transfer.json) | 589 / 1,357 | 6,849 | 0.54 / 1.18 / 28.03 | 0 / 389 |
| Red opponent layout, second | 569 / 1,288 | 6,524 | 0.53 / 1.20 / 2.27 | 0 / 451 |

The initial solver accepted 10 of 875 substituted returns. Requiring corroboration at the endpoint removed these failures on the development game. The second match is another part of the same stream. Four comparisons there and two on the development game were closer to a teammate than to the withheld dot. Keep the red layout disabled for this recovery method. Independently labelled identity tests and a different channel are still required.

## Installed replay

The previously saved match has a different timeline. The [saved cache builder](../siege_ai_v2/check_curve_saved.py) uses its own CRC and anchors. It preserves the previous spans, joint paths and ball entries. The upgraded cache added 95 displayed player locations and increased displayed ball samples from 1,909 to 2,308. Six earlier estimates changed, with a displayed location within 1.11 nominal metres in each case. The native audit checked all 5,400 samples and found no dropped measurements. The original executable and cache are in [the backup directory](backups/curve-20261213T100259165Z). No saved match evidence or database records were replaced.

## Finding a role and inspecting missing play

The [latest replay](validation/curve-review.html) includes a separate [role timeline](validation/curve-role-trace.png) under Player log. It requires a unique lobby match with repeated exact readings, the same labelled slot, the right side and a corresponding position review. Ten players met these requirements. No CAM name was inferred. Click the strip or use Next estimate and Next gap. The line shows observed markers, replay estimates, missing positions, disputed identity when present, and excluded time. The action log and its linked time remain separate.

The [HUD context reader](../siege_ai_v2/hud_context.py) highlights intervals when neither side has tracked radar markers. It retains all live samples. Clock or score context is added only when team and clock checks pass. The [start of the second half](https://www.twitch.tv/videos/2954983023?t=5452s), the [goal sequence](https://www.twitch.tv/videos/2954983023?t=5688s) and the [following restart](https://www.twitch.tv/videos/2954983023?t=5701s) were checked in annotated source frames. Some gameplay can still occur during these intervals. They remain part of the coverage denominator.

The [final isolated export](validation/curve-context-worker.json) took 153.04 seconds. [Browser checks](validation/curve-visibility.json) exercised all match participants, both timeline controls, camera and radar filters, all 13 shared radar gaps, raw mode and unchanged player logs. [533 Python tests](validation/test-curve-context.txt) and [38 native tests](validation/native-curve-installed.txt) passed. The release build reported 14 warnings.

## Reproduction with the local archives

```powershell
python -m siege_ai_v2.check_camera_curve
python -m siege_ai_v2.check_flight_transfer --markers
python -m siege_ai_v2.check_live_worker --radar --paired
python -m siege_ai_v2.check_curve_worker
python -m siege_ai_v2.check_render_visibility curve
python -m siege_ai_v2.check_curve_saved
python -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
siege-studio\build_msvc.cmd test --offline -- --include-ignored --nocapture
```

