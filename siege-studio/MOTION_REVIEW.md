# Tracking review · 13 December 2026

[Compare ten passages](validation/motion-verified-20261213/compare.html) · [Siege replay](validation/motion-verified-20261213/siege/index.html) · [Noir replay](validation/motion-verified-20261213/noir/index.html)

The review build uses the same active gameplay samples as [the previous build](validation/stable-replay-20261213/compare.html). Each sample represents one sixth of a second. A complete sample requires 22 player positions and a ball position from measurements or bounded estimates. Question marks represent unknowns. Anonymous slots track movement within a shot and cannot establish individual identities.

| Measurement | Siege | Noir |
|---|---:|---:|
| Active samples | 4,767 | 4,884 |
| All 23 before | 4,181 | 4,010 |
| All 23 now | 4,458 | 4,222 |
| All 23 directly measured | 1,187 | 645 |
| All 22 players measured or estimated | 4,564 | 4,380 |
| Ball measured or estimated | 4,590 | 4,539 |
| Newly complete | 282 | 213 |
| Previously complete, now incomplete | 5 | 1 |
| All 22 players unknown | 20 | 116 |

The [motion scan](validation/motion-review-20261213/scan.py) analysed adjacent frames across the full [Siege window](https://www.twitch.tv/videos/2954983023?t=4970s) and [Noir window](https://www.twitch.tv/videos/2953157619?t=1480s), including downtime. It processed 54,000 and 30,384 presentation frames respectively. Visual inspection covered selected sequences from both broadcasts and Noir's second view. This was an automated full-duration scan with visual spot checks. Only numeric motion data was retained from the scan.

## What broke

- Repeated reset flags split single shots into individual samples. Matching the two kits in screen space, with radar corroboration for sparse views, restored 174 transitions in Noir. The shot entry and inactive intervals remain boundaries.
- Player tracks could attach to another player's later readings and leave a valid goalkeeper radar track unused. At Noir 75:38, matching the whole team's later readings to the earlier trajectories recovered 42 radar readings and 30 complete samples. Stationary keeper estimates require four nearby observations, visible teammates and a five-second limit.
- Ball contact flags interrupted visible play. The solver now retains supported touches and uses camera movement and nearby players to assess long passes. The Siege 38:02 flight is an estimate. Kickoffs, corners and goalkeeper holds have separate evidence checks.
- Siege samples 1448–1452 now lack a ball position because the earlier trajectory could not reach the corner in time. Noir sample 4274 lacks one player at a shot transition. These regressions count against the new build.
- The Siege 85:09 keeper hold and 38:21 throw-in still lack usable ball anchors. Noir 43:00 and Siege 72:25 lack a reliable field mapping. At Noir 56:06 the centre spot supports the ball estimate while three player positions remain unknown. No change to the live mask hides these cases.

## Verification

[Continuity](validation/motion-verified-20261213/continuity-audit.json) · [Browser playback](validation/motion-verified-20261213/browser.json) · [Movement](validation/motion-verified-20261213/movement.json) · [Masked tests](validation/motion-verified-20261213/results.json) · [Siege gaps](validation/motion-verified-20261213/siege-gaps.json) · [Noir gaps](validation/motion-verified-20261213/noir-gaps.json)

Across both matches no supported player step exceeded 3 m and no supported ball step exceeded 7.401 m at 6 Hz. At 24 Hz, 829,017 supported playback steps passed the scaled limits. Cuts, inactive time and steps involving unknowns are excluded. Both clients passed the replay parity test. All 656 Python tests passed.

With two seconds of observations hidden and no second view, Siege recovered 27 of 159 ball targets within 1.6 m, up from 8. Noir recovered 65 of 249, up from 49. With the second feed, Noir recovered 86 of 249 and 5,428 of 9,023 player targets. A one-second Noir outage still favours single-view player reconstruction by 74 matches (3,772 versus 3,698). These tests use cached sensors, existing shot boundaries and anonymous radar targets. They measure reconstruction against imperfect readings. Smooth playback alone cannot establish positional accuracy.
