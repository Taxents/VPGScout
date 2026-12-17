# Siege Studio reconstruction review · 13 December 2026

**Release decision — keep production unchanged.** This is an isolated development build. The desktop and browser now read a common revision. Coverage and identification still fall short of the [engineering decision](ENGINEERING_DECISION.md). No position in these packages is eligible for automatic player credit.

## Open the review

| Fixture | Desktop with local corrections | Browser with source links |
|---|---|---|
| Atlântico CF vs Siege | [Launch desktop](validation/reconstruction-20261213T125818430401Z/siege/Review.cmd) | [Open review](validation/reconstruction-20261213T125818430401Z/siege/index.html) |
| Noir Nexo vs ACG Prolific, provisional pairing | [Launch desktop](validation/reconstruction-20261213T125818430401Z/noir/Review.cmd) | [Open review](validation/reconstruction-20261213T125818430401Z/noir/index.html) |

Desktop launchers use the workspace debug executable with `--review`. This branch runs before normal database initialization. The Siege desktop opens at sample 3889. Use **Next row** to move between previous control, pressure, intervention, collection, emergency cover and cause of loss. **Confirm** or **Dispute** saves a decision and optional note for that row. **Reset** reopens it. Switching rows discards unsaved edits. The sidecar database stores the current revision and append-only decision history. These judgments do not rewrite source tracks. **Switch review list** moves to disputed anchors, then gaps and back to the collection case. Browser pages are static and do not display later desktop edits.

The browser starts on the RCB gap. Choose **Changes of control** for the [collection example](https://www.twitch.tv/videos/2954983023?t=5618s). Two tracks approached before the loss. One ended 9.7 nominal metres from the collector, the other 0.47 m from a possible continuation. Neither proves who intervened. The camera control record changes from AWAY at 3889 to HOME at 3899 and 3900. At 5320–5328 the interrupted ball path remains unresolved. The camera control state and radar ball visibility are separate observations.

## Measurement

[Fixture results](validation/reconstruction-20261213T125818430401Z/results.json) · [Per-role coverage and review rows](validation/reconstruction-20261213T125818430401Z/review-summary.json) · [Source sampling experiment](validation/source-rates-20261213T125244901653Z.json)

| Live samples at 6 Hz | Siege | Noir |
|---|---:|---:|
| Total | 4,767 | 4,884 |
| All 22 displayed | 783 | 72 |
| All 22 and ball displayed | 475 | 45 |
| All 22 and ball from primary markers only | 94 | 37 |

These counts describe visibility. They cannot establish 22 identities. Siege retains the existing reconstructed positions, including 1,853 estimated and 500 absent RCB samples. Its longest RCB absence is 5.83 seconds. The new conflict queue flags 37 readings where a saved marker is separated from a sustained three-reading return ending at a raw observation. The [fading radar at 5654 seconds](https://www.twitch.tv/videos/2954983023?t=5654s) includes sample 4112, where the RCB position is 7.56 nominal metres from the adjacent colour candidate. The original observation remains unchanged.

Four short Siege source passages were decoded into memory on CPU. The same 60 Hz image sequence was subsampled at 6, 12 and 15 Hz. The higher rates gave some additional short runs but did not establish the true trajectory. At RCB 1599–1614, 0 of 16, 2 of 32 and 4 of 40 respective sample centres had unique strong readings supported on both sides. CAM 150–190 gave 0/41, 3/82 and 1/102. RB 1255–1309 gave 2/55, 9/110 and 15/138. Sampling phase differs between rates. This experiment and the inspected radar strip are not a full-motion match review or a full worker benchmark. No video was retained.

## What the paired engine establishes

The new raw route uses capacity-one temporal assignments, separate uncertain single sightings, explicit cut boundaries, per-period registration checks and opposing feed evidence. It does not reuse zero-score interpolations. The [two broadcasts](PAIRED_BROADCASTS.md) still have a provisional VPG fixture binding. Aligned one-to-one marker counts were 2,341 and 1,466 in the two periods. Moving the opposing feed by 1.5 seconds yielded at most 229 and 173. Reversing sides yielded 26 and 25. This validates useful timing for these development intervals only.

The new tracker alone displays 22 players on 52 samples. Adding 3,135 separate location readings raises this to 64. Adding 467 peer positions raises it to 72. Of those 467, 177 lie between track anchors, while 290 rely on local agreement of other players. The earlier 641 count was before retaining ambiguous primary sightings. Their overlap must not be counted twice. The older anonymous viewer showed 268 complete samples including estimates. The new route deliberately withholds a track ID through ambiguous crossings and has lower overall coverage.

A rotating strip test hid 13,689 high-score primary observations. Of 566 opposing readings returned in the hidden region, 532 matched within 1.6 nominal metres. That recovers just 3.9% of the reference. Removing the entire primary HUD for one second returned 232 positions, of which 220 matched 12,309 reference observations. For natural ambiguous sightings, 1,179 of 1,770 checked positions had a distinct nearby peer. Peer visibility is incomplete and discrepancies are not adjudicated errors.

## Reproduce

From the workspace root, use `python -m siege_ai_v2.build_review` for fresh dated packages, or `python -m siege_ai_v2.build_review --lineup siege-studio/validation/peak-review.html` for a content-addressed classic worker report. The latter uses core evidence only. Existing compatible revisions are verified and reused. The paired loader currently uses the frozen Noir inputs. The local review library stores one active pointer per fixture. A failed validation leaves the previous pointer intact.

```powershell
$review = (Resolve-Path 'siege-studio/validation/reconstruction-20261213T125818430401Z').Path
python -m siege_ai_v2.check_revision $review
python -m siege_ai_v2.check_shadow_review "$review/siege"
python -m siege_ai_v2.review_summary $review
$env:SIEGE_REVIEW_DIR = $review
siege-studio\build_msvc.cmd test --offline -- --include-ignored
python -X utf8 -m unittest discover -s siege_ai_v2 -t . -p 'test_*.py'
```

The cross-client test compares a rolling checksum of source time, live status, cuts, layer IDs, segments, observation states, coordinates at 0.001 radar units, ball and control codes at every tick and quarter tick in reverse. It checks data parity, not pixel-identical rendering. The SQLite test repeats an edit, reopens the store, resets a different row and checks history. The review summary reads current decisions once per active revision, without writing to profiles.

## Outstanding release work

The raw paired path is a separate prototype. The classic route still consumes upstream motion layers. Full joint 22-player and ball inference, calibrated uncertainty, new detector training, verified identity intervals, causal attribution, profile republishing, independent scout labels and a sealed fixture evaluation are incomplete. The [earlier fragment benchmark](SHADOW_RECONSTRUCTION.md) remains blocked. Worker throughput, game pause, unattended recovery and rollout are unproven for this build. The next comparison needs independently labelled natural outages and ordinary play across unseen broadcasts, including a different layout. Do not select a release by visual completeness alone.
