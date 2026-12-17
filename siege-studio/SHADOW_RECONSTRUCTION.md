# Reconstruction prototype · 13 December 2026

[Open Siege review](validation/review-20261213T124029896212Z/index.html) · [Detector audit](validation/review-20261213T124029896212Z/audit.json) · [Anonymous benchmark](validation/shadow-20261213T123948029600Z/scores.json) · [Design](ENGINEERING_DECISION.md)

## Two independent experiments

The Siege page uses the saved browser replay. The anonymous association experiment runs separately on Mindset and Noir. Neither changes installed playback, player profiles, control decisions or the database.

The offline review combines both sides, the ball, 504 gaps and 52 control episodes on one source clock. Select Changes of control for samples 3889–3900. The proposed continuation at 0.47 m and separate track at 9.7 m illustrate why a collector and a player applying pressure need separate evidence. Roles refer to radar slots. No identity or causal attribution is added. The timeline inherits the current viewer's interpretation of raw and estimated samples. Missing positions have no coordinates.

Of 3,756 absent Siege role samples, 1,298 have a strong colour candidate away from other raw teammates. Only 332 have a unique strong candidate in a run of at least three consecutive live readings after excluding occupied viewer locations and excessive steps. RCB has 153 strong candidates across 500 missing samples and only 15 repeated readings. Inspect the first RCB example at 1599–1614. The last two samples have repeated evidence. Filling the entire gap from them would be unjustified.

The peak archive and viewer have different revision keys. The audit checks source, rate, length and spatial registration per symbol in both recording halves. Against raw visible samples 30,890 of 30,890 repeated readings agree within 1.6 nominal metres. Shifting by 1.5 seconds gives 2,964/22,867 and 2,920/22,934. These are correlated readings from the same feed. This checks alignment only. No natural-gap accuracy claim follows. Candidate diamonds stay outside the replay positions.

## Association decision

The [old experimental solver](validation/path-cover-20261213T123440381834Z.json) now exits unsuccessfully on the two known Mindset variants. The new graph competes over simultaneous, immediate and delayed fragment returns under three velocity models, with an unmatched option. A reachability check retains alternatives that score poorly. Overlapping feasible returns block graph-only estimates. The graph and conservative tracker propose independently. Conflicting endpoint claims or crowded paths are withheld. Existing contrast estimates reserve capacity. No global name binding occurs.

| Mask benchmark | Conservative | Combined |
|---|---:|---:|
| Tested windows | 33,036 | 33,036 |
| Accepted links | 11,847 | 12,247 |
| Correct exit and every sample within 1.6 m | 11,807 | 12,204 |
| Correct exit but above tolerance | 40 | 43 |
| Wrong exits | 0 | 0 |

**Blocked.** Noir paired phases 5, 8 and 10 each added one out-of-tolerance path. Only 59 of 100 natural Noir estimates with enough peer markers were near a same-side peer marker. This tests spatial agreement and cannot prove identity. Mindset lacks peer verification. Added phases 2 and 10 were used during development. None of these windows are a sealed test. Mask trials overlap and hide existing high-quality tracks. Association alone took 0.31 s on Mindset and 0.24 s on Noir.

Next, prioritize independent observations in naturally hidden intervals. Compare camera or aligned peer evidence with manually adjudicated crossings and turns before permitting longer estimates. A new accuracy gate must be tested on untouched fixtures. Native parity, correction persistence, full observation-level tracking and deployment remain open.

## Reproduce from workspace root

- `python -m siege_ai_v2.shadow_review` builds a new local review directory.
- `python -m siege_ai_v2.check_shadow_review siege-studio/validation/review-20261213T124029896212Z` checks every passage, seek and generated source URL. It does not check remote archive availability.
- `python -m siege_ai_v2.check_shadow_tracks` writes fresh scores and returns nonzero on regression.
- `python -m siege_ai_v2.check_path_cover` reproduces the older failure in a fresh report.
- `python -m unittest siege_ai_v2.test_shadow_tracks siege_ai_v2.test_colour_paths siege_ai_v2.test_fragment_motion` runs the focused tests.
