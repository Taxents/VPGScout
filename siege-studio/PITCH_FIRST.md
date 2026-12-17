# Pitch-first tracking • 13 December 2026

This is the original baseline. See the [current replay and continuity audit](CONTINUOUS_REPLAY.md) for updated results.

Open [Siege](validation/pitch-first-20261213T131603684362Z/siege/index.html) or [Noir](validation/pitch-first-20261213T131603684362Z/noir/index.html) locally. Each folder includes Review.cmd to launch the desktop development build. New compatible queue runs expose **Pitch replay** in Match Room after the worker validates the source and camera alignment. Existing installations and archived reports remain unchanged.

## What the dots mean

Both sides have eleven places. Project visible feet onto the pitch, then match the whole side against radar observations. Prefer a supported camera position (gold outline). Keep radar (solid) when the camera misses a player or contradicts a known symbol. A synchronized second feed can supply a missing observation (purple). Unmarked players can stay anonymous.

Hollow markers are linear estimates between observations in the same live shot. The limits at six samples per second are 18 missing samples with continuing track evidence, six for uncertain player associations and six for the ball. Reject player paths through occupied positions. Clear tracks at cuts and breaks. Leave unsupported positions blank. The ball follows a separate sequence of camera, radar and unknown states because airborne balls can project poorly onto grass. No estimated marker awards possession, distance, a touch or a rating.

## Frozen comparison

The [measurements](validation/pitch-first-20261213T131603684362Z/results.json) compare identical live samples from saved FC 27 detections. This measures position availability, including anonymous and interpolated positions. It does not establish identity accuracy or constitute a full-motion match review.

| Live samples with | Siege out of 4,767, before → after | Noir out of 4,884, before → after |
|---|---:|---:|
| Both teams complete | 783 → 2,954 | 72 → 1,393 |
| Ball | 2,505 → 3,815 | 1,982 → 3,916 |
| Both teams and ball | 475 → 2,584 | 45 → 1,299 |
| Both teams and ball without position interpolation | 94 → 1,281 | 45 → 748 |

Camera calibration can itself use nearby samples. In the separate worker adapter test, the current Noir inputs with registered peer tracks produced 1,350 complete samples. Use the frozen comparison above for before and after results.

## Failure tests

Every six seconds, hide a rotating subset of both teams' radar tracks and the ball for 0.5, 1 or 2 seconds. Disable the peer and refit. Repeat with all sources hidden. At one second in the partial test, 1,078 of 1,208 Siege and 801 of 1,122 Noir player targets had a spatial match within 1.6 pitch metres. These are one-to-one spatial matches and may involve a different player.

Only 76 of 119 Siege and 44 of 116 Noir withheld ball readings matched within that distance. The 95th percentile error among returned ball positions reached 34.15 and 25.92 metres respectively. Radar is a noisy reference. Independently label ball flight, camera cuts and crowded crossings before relying on these paths for event attribution.

## Engineering references

* [Group Guided Data Association](https://openaccess.thecvf.com/content/ACCV2022/papers/Wu_Group_Guided_Data_Association_for_Multiple_Object_Tracking_ACCV_2022_paper.pdf) motivates using team constraints. This implementation uses a Hungarian assignment per side and checks associations in both time directions.
* [Off-screen football prediction](https://www.nature.com/articles/s41598-022-12547-0) and [DBHP](https://arxiv.org/abs/2408.10878) informed the use of observations on both sides of a gap and motion during matching. The replay uses bounded linear interpolation and requires no trained model.
* [Ball trajectory inference from player context](https://arxiv.org/abs/2306.08206) offers an alternative when the ball disappears. This implementation requires ball observations at both ends of a gap. Player proximity alone cannot establish a touch.

## Reproduction

From the workspace root with the archived fixtures available, run `python -m siege_ai_v2.build_pitch_first` for a new comparison and `python -m siege_ai_v2.check_pitch_package` for isolated worker packaging and stale-source rejection. The desktop and browser read a shared versioned timeline. The development build passed 46 Rust tests, including the fixture checks. The Python suite passed 628 tests. Both desktop review windows passed a launch and responsiveness check. A new VOD ingestion and release installation were outside this validation.
