# Passing options during controlled possession

Open the [local lineup replay](validation/player-log.html) and choose a route. The pitch plays the short passage with the ball origin, the possible receiver and nearby defender. Where another forward option remained visibly clear, the replay draws that option too. [Example frame](validation/lane-route.png)

At [1h25m13s in the original archive](https://www.twitch.tv/videos/2954983023?t=1h25m13s), samples 862–866 show an example of a possible screen. The projected route is 17.59 m long with 14.85 m forward gain. The closest defender is 1.02 m from the line at the median sample, the next is 6.99 m away and the receiving point has 3.84 m of space. The defensive marker has a candidate link to Sharifinho. At least nine defenders were observed. A missing defender, lofted pass or different choice could change the reading. No player receives a defensive action or grade from this geometry.

## What qualifies

- Require a live control sample, a corroborated or camera-contact ball, an observed holder within 3.5 m, at least seven attackers including the holder, and nine defenders. Reject duplicate tracks. The receiver must be observed on radar.
- Check straight ground routes 6–38 m long gaining at least 4 m. Exclude receivers clearly beyond the second deepest observed defender in the attacking half. This filter cannot decide offside.
- Ignore the first and last 2 m of the segment when measuring screens. A defender within 1.8 m of the interior counts as a possible screen. A second defender within 1.8 m shares it, one between 1.8 and 3 m represents nearby cover. Measure receiving space separately. A visibly open option requires at least 3 m of interior clearance and 4 m of room at reception.
- Require at least three consecutive observations spanning at least 0.3 s. Split at cuts, gaps, implausible jumps, orientation or controller changes, and changes of screen or classification. An alternative must stay clear throughout. A name requires a single matching player interval covering the entire route.
- All distances and thresholds are provisional. The model cannot infer pass height, intent, defender reaction, or what would have happened along a different route.

## Real fixture checks

[ATLANTICO CF vs Siege, fixture 1658021](validation/match-log-check.json) yielded 351 eligible samples out of 686 control samples. Across 25 spells the report found 63 routes, including 19 single screens. Five of those had a consistently clear alternative. Multiple options can belong to one moment. These counts measure what the software proposed. They provide no independent accuracy estimate.

[Reconstruction audit](validation/reconstruction-1658021.json) uses the stricter requirement of a unique tracked controller for possession analysis. Of 4,594 live samples, 1,731 had an observed ball, 411 had that controller and 205 survived the duration check. There were 47 sustained spells. Eight or more players on both teams appeared in 3,604 samples. Only 272 samples in 130 of 780 live source seconds contained all 22 positions and the ball. A second qualifies with one simultaneous sample. Repeated track fragments do not count as additional names.

## Camera fallback and recovery

[Two-half private benchmark](validation/private-full-check.json) used 480 s and 493 s of ACG PCS vs DP ESPORT. The original run took 541.35 s inside the pipeline, excluding private import preparation. No live sample had all 22 positions with the ball. The 15 control spells failed the control check. No VPG names were assigned and no private run entered the league database. This baseline predates the new cut isolation and control diagnostics.

[Short private rerun](validation/private-retry-check.json) tests interruption on the actual local GPU. Run `python -X utf8 -m siege_ai_v2.check_private_gpu` from the workspace with the game closed. It interrupts the first pass, verifies the saved detector chunk, resumes in an isolated folder and checks that opening the same recording again leaves the report unchanged. Only the diagnostic summary remains. Private input decoding is repeated. Completed detector batches can be reused.

A full-match team shape assessment requires eight or more observed players on each side in at least 75% of live samples. Passing that coverage check alone never certifies position accuracy or identity. The next measurement is independent camera-foot and radar alignment on dropped contacts, split by camera motion, marker visibility and kit. Keep whole-match ratings withheld until the product plan's independent tests pass.

