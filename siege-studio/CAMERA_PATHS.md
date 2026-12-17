# Camera-assisted replay on VPG 11v11

[Automatic replay](validation/cross-view-worker/auto_1658021_atlantico_cf_vs_siege_at_4970/lineup.html) · [Two-detector comparison](validation/camera-paths.html) · [Source at the RCB turn](https://www.twitch.tv/videos/2954983023?t=1h32m42s)

ATLANTICO CF vs Siege, fixture 1658021, 900 seconds starting at VOD second 4970. During the sampled RCB turn the radar faded while the overhead marker remained visible. A role and overhead colour can support a path without establishing the player's account. The test used sampled source crops and continuous numerical tracks. It does not establish full-match identity accuracy.

## Where the new information comes from

1. Fit anonymous opposition feet to the distribution of opposition radar dots. Check gaps in calibration against other visible teammates and reject unstable pans. Camera and radar still share broadcast errors.
2. Project marked feet into pitch coordinates. Reject ambiguous colours and locations occupied by a teammate. Allow an unmarked body only on a short, uniquely supported path bracketed by the same colour.
3. Search between reliable endpoints. Require camera support on at least 55% of missing samples and strong readings on at least 35%. Leave at most two consecutive samples to interpolation. Skip cuts, inactive play, disputes, excessive speed and incompatible evidence.
4. For desktop playback, require matching saved coordinates and disjoint track lifetimes with compatible names. A path already supplied by radar needs camera agreement to connect different IDs. A complete unnamed outfield fragment can supply a display slot if at least three readings follow the path, every reading is within two nominal metres and a majority are within one. A competing nearby body cancels the replacement. Raw mode, controls, player logs and match files retain the original tracks.

## What changed

| Role replay | Before camera | With camera |
|---|---:|---:|
| Automatic interruptions | 615 | 514 |
| Automatic gaps over one second | 209 | 169 |
| Automatic RCB interruptions | 111 | 87 |
| Two-detector interruptions | 500 | 425 |
| Two-detector gaps up to half a second | 177 | 165 |

An interruption is a missing interval bracketed by sightings in one continuous live passage. These are counts in the role viewer. They exclude missing starts and ends. The native desktop independently accepted 62 of 75 proposed cross-ID joins on the saved replay. It retained the gap where the two-detector path disagreed with the camera during the RCB turn. The automatic path passed the native test through samples 3553–3588, including anonymous fragments 2151, 2153 and 2157. Giving one fragment a conflicting name blocked the join.

## Withheld position test

The camera fit was rebuilt with the tested symbol removed from the team track throughout. The path solver received bracketing endpoints. Error is distance to strong withheld radar readings on accepted second-half windows, in nominal pitch metres. These are agreement tests on one source, with selection bias toward visible, separable players.

| Hidden samples | Windows accepted | Camera median / p95 | Linear median / p95 |
|---|---:|---:|---:|
| 3 | 1,839 / 4,251 | 0.52 / 1.14 | 0.48 / 1.09 |
| 24 | 230 / 712 | 0.53 / 1.13 | 2.80 / 8.17 |
| 48 | 58 / 332 | 0.54 / 1.14 | 6.01 / 17.10 |

Keep simple interpolation first for short gaps. In accepted four-second windows six of 4,897 checked points missed by over two metres. Independent labels, other broadcasts, keeper coverage and ball control remain open. No scouting credit flows from playback estimates.

## Reproduction

Run python -m siege_ai_v2.check_cross_view and python -m siege_ai_v2.check_camera_paths with the local numeric fixtures and private worker output present. The browser test checked 3,740 automatic and 2,500 two-detector playback points for missing and duplicate role markers. The private worker processed the 900 seconds in 135.51 seconds, with 684 MiB reserved by PyTorch. It returned REVIEW. The observed ball rate was 37.7%. Independent radar validation remains open.

[Withheld results](validation/cross-view.json) · [Worker](validation/cross-view-worker.json) · [Browser](validation/camera-paths.json) · [Native tests](validation/test-full-camera-paths.txt) · [Python tests](validation/test-camera-paths.txt)

