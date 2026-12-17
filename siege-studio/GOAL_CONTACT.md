# Corner geometry and goalmouth deflections

[Replay comparison](validation/goal-contact-20261213/compare.html) · [Noir](validation/goal-contact-20261213/noir/index.html) · [Siege](validation/goal-contact-20261213/siege/index.html) · [Baseline](FIELD_GEOMETRY.md)

## Why the third Noir cross broke

The ball descends toward the goalmouth and reverses direction near the goalkeeper. The old reconstruction ended the cross, inserted a weak ground guide, then started the outgoing clearance after a player reset. The browser and desktop both held the ball during that reset.

The corrected model locates the reversal at sample 5188.4. The primary detection is weak at contact. The [other camera](validation/goal-contact-20261213/noir/contact_trials.json) independently detects a reversal one 30 Hz frame earlier. The incoming arc predicts contact height from its downward velocity. The outgoing arc fits the subsequent camera rays and a later landing marker while sharing the same contact position. Height estimates are 2.30 m at 5188, 2.02 m at contact, 3.30 m at 5189 and 5.17 m at 5190. Neither the absolute height nor the player making contact has independent confirmation.

Only the ball receives a continuous path across that reset. Both replay clients check the four intermediate XYZ positions per tracking interval. All 70 reconstructed steps were tested, including the boundary, with a maximum 3D step of 0.626 m. This check covers the fitted clearance. Other flights without intermediate height data still require review.

## Camera and player evidence

The old vertical projection compressed distances across the pitch. The revised model separates the camera centre from the optical axis intersection and places both the touchline and the penalty-area edge at their known pitch coordinates. This also moves the initial corner position prior closer to the flag. Peak estimated heights within the three incoming fits are 3.38, 5.56 and 3.20 m.

The [26 camera holdouts](validation/goal-contact-20261213/noir/corner_trials.json) gave 0.242 m median and 0.643 m maximum disagreement, previously 0.278 and 0.861 m. The five radar holdouts on one delivery gave 0.585 m median and 1.502 m maximum, previously 0.673 and 1.266 m. The largest radar error got worse. These are consistency checks on the same passages used to refine the model.

The new player pass registers visible feet against both teams' radar dots with a shared translation over neighbouring frames. It fits repeated observations only inside weak intervals and checks same-team separation, acceleration and speed. Noir gained 50 player estimates across two corners, comprising 29 camera matches, 16 radar matches and five interpolated positions. Another 45 weak guides adjusted without receiving credit. One weak ball guide became an estimate and 34 existing ball estimates were revised. No direct observations or active boundaries changed. The [Siege comparison](validation/goal-contact-20261213/siege/contact_trials.json) found small rebuild variation in nine estimates (maximum 5.4 mm) and 234 weak guides (maximum 3.04 cm). The cause remains unconfirmed.

## Verification and remaining work

| Match | All 23 displayed at 30 Hz | All 23 supported at 6 Hz | Ball supported at 6 Hz |
|---|---:|---:|---:|
| Siege | 23,940 | 4,648 / 4,788 | 4,696 / 4,788 |
| Noir | 25,935 | 4,436 / 5,187 | 4,976 / 5,187 |

The [browser sweep](validation/goal-contact-20261213/browser.json) found zero missing markers and zero above-threshold horizontal jumps within segments. Same-team proximity counts remain 235 and 609. The [continuity audit](validation/goal-contact-20261213/continuity-audit.json), Rust cross-client test and 731 Python tests passed. The [comparison script](validation/state-lab-20261213/contact_trials.py) checks the active mask, direct observations and the independent reversal.

All 891 previously incomplete active samples still contain at least one weak track. The main concentrations are crowded Noir corners and camera changes around goals. Review included sampled images from both views of the deflection and automated motion checks. Personal full-motion review of the entire broadcasts remains outstanding. This build is for review only and does not change installed binaries or analytical statistics.
