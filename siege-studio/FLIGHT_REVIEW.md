# Flight and player tracking review · 13 December 2026

[Compare 11 passages with ball trails](validation/flight-verified-20261213/compare.html) · [Siege](validation/flight-verified-20261213/siege/index.html) · [Noir](validation/flight-verified-20261213/noir/index.html)

## What changed

The ball camera used the pitch projection even when the ball was several metres above the grass. In the 92 Siege flight samples with paired readings, the median vertical discrepancy was 18.62 radar units, or 11.94 m on the pitch. The incoming Noir sensor data had zero explicit flight flags.

[The new model](../siege_ai_v2/ball_depth.py) fits a quadratic apparent-height curve between radar sightings, tests horizontal agreement and rejects camera projections inconsistent with flight. It preserves plausible disagreements and discounts blips unreachable from both ends of a pass. The reported position is the ball's estimated footprint. Physical altitude would require additional calibration. For example, [Van Zandycke and De Vleeschouwer](https://openaccess.thecvf.com/content/CVPR2022W/CVSports/papers/Van_Zandycke_3D_Ball_Localization_From_a_Single_Calibrated_Image_CVPRW_2022_paper.pdf) use calibrated geometry and apparent size for single-image 3D ball localization. The present tracker uses radar and the existing pitch mapping.

At [Siege 78:17](https://www.twitch.tv/videos/2954983023?t=5746s) an aerial challenge changes the direction of the cross. The correction removes the earlier false turn and keeps the reversal at the challenge. At [Noir 52:51](https://www.twitch.tv/videos/2953157619?t=2068s) the ball is high above its landing marker. These are spot checks from each original broadcast.

[Player reconstruction](../siege_ai_v2/path_completion.py) uses direct observations on both sides of a gap, surrounding movement, stationary kickoff evidence and a bounded curve to separate teammates. Touchline forecasts use outward and return motion plus a group at the boundary. Low-confidence paths keep the question mark, including on intermediate playback frames. They remain excluded from analysis and coverage.

## Same live samples at 6 Hz

| Result | Siege | Noir |
|---|---:|---:|
| Live samples | 4,767 | 4,884 |
| All 23 directly measured | 1,177 | 642 |
| All 22 players measured or estimated | 4,635 | 4,415 |
| Ball measured or estimated | 4,590 | 4,585 |
| All 23 in previous review | 4,458 | 4,222 |
| All 23 now | 4,512 | 4,303 |
| Previously complete samples lost | 0 | 0 |
| Still incomplete | 255 | 581 |

The remaining gaps include a Siege ball loss at samples 3298–3338, a Noir corner close-up at 2505–2558 and missing kickoff players. Some visible objects still lack trustworthy coordinates. No estimates identify players or establish contact. The installed release is unchanged.

## Hidden observations and stability

The [four-fold test](validation/path-review-20261213/holdout.py) hides individual radar readings on moving sequences with a large vertical camera discrepancy and similar horizontal positions. It runs the primary ball decoder with and without the depth filter on the same saved calibration. Selection uses the original radar. This is a targeted proxy test, not independently labelled 3D ground truth. Missing decoder outputs count as misses.

| Within 1.6 m of hidden radar | Earlier | Revised | 90th percentile error among returned positions |
|---|---:|---:|---:|
| [Siege](validation/flight-verified-20261213/siege-flight-holdout.json) | 126/189 | 163/189 | 5.78 to 2.55 m |
| [Noir](validation/flight-verified-20261213/noir-flight-holdout.json) | 213/323 | 269/323 | 6.26 to 3.78 m |

The decoder returned one fewer position in each targeted test. Final replay coverage increased in both fixtures. The 24 Hz browser check covered 846,384 player steps including uncertain guides. Neither players nor the ball exceeded the jump limits inside shots. Cuts and inactive intervals are excluded. The short reversal count rose from eight to nine in Siege, including the verified aerial challenge. Close teammate overlaps fell from 50 to 48 in Siege and stayed at 118 in Noir. 662 Python tests passed and the desktop and browser playback hashes matched.

[Continuity](validation/flight-verified-20261213/continuity-audit.json) · [Movement](validation/flight-verified-20261213/movement.json) · [Browser](validation/flight-verified-20261213/browser.json) · [Masked outages](validation/flight-verified-20261213/results.json) · [Siege gaps](validation/flight-verified-20261213/siege-gaps.json) · [Noir gaps](validation/flight-verified-20261213/noir-gaps.json)
