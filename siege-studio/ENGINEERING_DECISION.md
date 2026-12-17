# Siege Studio engineering decision · 13 December 2026

**Proposal for R2 through R4.** Build a single offline match reconstruction that can explain where each player could be, which observations support that conclusion and when the evidence runs out. Keep the existing desktop, discovery, database and review tools. Freeze further production gap fillers while testing the replacement beside them. Deliver one useful possession review through the same architecture before expanding to profiles.

## Where the engineering effort pays off

I ran [a read-only browser audit](../siege_ai_v2/replay_ceiling.py) on the [saved Atlântico vs Siege viewer](validation/peak-review.html). The [result and ranked queue](validation/replay-ceiling-1658021.json) cover 4,767 live samples at 6 Hz, one team, fixture 1658021. The viewer already includes estimates. For each sample I counted the set of missing roles. A hypothetical repair completes the side only if it resolves every missing role at that sample.

| Hypothetical perfect repair | Missing role samples addressed | Extra samples with all 11 visible | Ceiling |
|---|---:|---:|---:|
| Current viewer | 0 | 0 | 63.0% |
| Every brief loss, up to one second | 602 | 321 | 69.8% |
| Every team reset | 275 | 25 | 63.5% |
| Every long interior loss | 1,432 | 872 | 81.3% |
| Every play boundary loss | 1,447 | 319 | 69.7% |
| Long and boundary losses together | 2,879 | 1,241 | 89.0% |

These are separate upper bounds, not forecasts. Categories describe the viewer's gaps, not their causes. A boundary could reflect a bad live mask, a genuine cut, a late first observation or an invisible HUD. Never extend a track across a cut to hit the ceiling. Keep the original denominator and report any revised live labels separately.

RCB has 2,414 raw, 1,853 estimated and 500 absent samples. Only 78 absences are brief. Of its visible samples 43.4% are already estimates. CAM is the sole missing role 346 times, RB 214 and RCB 141. All eleven are missing together 117 times. A single visibility score would reward inventing positions. Measure correct observation recovery, continuity and identity separately.

Reproduce from the workspace root with `python -m siege_ai_v2.replay_ceiling`. The queue's `alone` counts samples where only that role is missing. Links begin three seconds early. The top ten gaps account for 271 such samples. Use them for diagnosis only. Archive availability and original video have not been checked in this audit.

## Change the unit of work

The [earlier redesign](TRACKING_REDESIGN.md) already calls for persistent tracks. The architectural obstacle is where decisions happen. In [pipeline.py](../siege_ai_v2/pipeline.py), profiles and the match log can be built before paired playback adds paths. Runner review subsequently sees that extra layer. [Rust playback](src/playback.rs) prepares layers separately. The [anonymous experiment](../siege_ai_v2/path_cover.py) reserves earlier links, prunes candidates and then measures alternatives on the remaining graph. A large margin can coexist with a wrong exit. Its loop already looks ahead ten samples. Merely extending the three-sample output limit would miss the issue.

Introduce one versioned result per fixture revision. Move decisions upstream of reports and both viewers. Keep the current readers as evidence producers. Ship the new engine initially as a command that reads frozen inputs and writes a separate directory. Do not feed old smoothed positions back as measurements.

| Artifact | Required fields and invariant |
|---|---|
| Source timeline | Fixture, feed, source presentation timestamp, period, continuous segment, clock fit and uncertainty, HUD state, camera transform and residual. Retain original time even after alignment. |
| Observations | Unique observation ID, source frame and detector family, native coordinates, pitch point and uncertainty if registered, marker class distribution, shape, occlusion and shared pixel group. Multiple passes over one crop share provenance. |
| Trajectories | Segment, tick, opaque track ID, side probability, measured / estimated / unknown, nullable position, uncertainty region, supporting observation IDs and competing continuation IDs. Separate ball stream. |
| Identity intervals | Track, interval, candidate VPG user IDs, lobby or tag evidence, conflicts, optional confirmed binding. Keep participation, human control and tactical role independent. |
| Action evidence | Interval, actor candidates by responsibility, supporting and contradicting observation IDs, decision status and revision. No implicit eligibility from visibility. |

Use compact typed arrays per segment with a JSON manifest for hashes, versions and timestamps. Keep SQLite for revision pointers, review decisions and job status. Write immutable outputs, check references and hashes, then activate a revision in one transaction. A failed job leaves the previous revision active. Cache by input hashes and stage version. An identity correction reruns attribution and affected aggregates without decoding the VOD. A clock correction invalidates alignment and all dependent stages. Preserve manual decisions with their source references and flag stale ones.

## First experiment · locate the missing information

Start with [RB 1255–1309](https://www.twitch.tv/videos/2954983023?t=5176s), [CAM 150–190](https://www.twitch.tv/videos/2954983023?t=4992s) and [RCB 1599–1614](https://www.twitch.tv/videos/2954983023?t=5233s). Include boundary outages, crossings, ordinary play and both halves. Check the suspect RCB anchor near sample 4112 independently. Use original footage where available. Mark unavailable evidence explicitly.

1. For each labelled instant record whether a reviewer can locate the player, whether a candidate exists before suppression, whether registration succeeds, whether association retains it and whether the viewer shows it. Log the first failing stage. Include false detections and wrong names on apparently complete frames.
2. Run an oracle experiment on the same passages. First let a reviewer choose among existing candidates. Then allow insertion of genuinely visible missed centres. Finally add a separately aligned camera or opposing view. Measure incremental recoverable seconds and identity errors at each step. An oracle is a diagnostic upper bound. Never use reviewer-selected points as test predictions.
3. If centres exist but links fail, invest in association. If visible centres are absent, train a colour-independent centre detector with separate shape and match-specific palette heads. If no marker is visible, test an independent view. If every view is blind, preserve unknown. For shared outages, test HUD registration and live segmentation first.
4. Benchmark current 6 Hz against a higher-rate radar-only crop on the same decode. Keep camera rate fixed. Record full worker time, peak GPU memory, disk per fixture and recovery by failure class. Keep extra samples only if they improve adjudicated outcomes. Use the existing game guard.

## Reconstruction algorithm

- Split on hard discontinuities. Model a faded HUD as reduced observation probability across the team. Distinguish a camera cut from a radar discontinuity. Fit peer timing per continuous interval and require true alignment to outperform shifted-time and reversed-side controls on held-out anchors. The [paired pitch audit](PAIRED_PITCH.md) shows why camera points need this gate.
- Generate high-purity short fragments from measurements. For each ambiguous neighbourhood, jointly consider continuation, missed observation, clutter, new fragment and unresolved exit. Include adjacent returns and longer plausible returns in competition even if too uncertain to display. Record why every candidate was removed. Avoid irrevocably reserving baseline links.
- Prototype a sparse minimum-cost flow with capacity one per physical detection, explicit start/end costs and skip edges priced by elapsed time, movement uncertainty, appearance and HUD visibility. Bound active tracks by known participation. Never require eleven detections. For merged blobs allow separate predicted tracks with a shared occlusion flag and no duplicated measurement. Use a second pass for interactions that simple flow cannot represent. Enumerate competing assignments only within ambiguous connected groups, cap work and abstain on overflow.
- Smooth each surviving hypothesis forward and backward in source time. Compare best alternatives under removal of neighbouring observations and leave-one-feed-out tests. If several plausible paths agree spatially but disagree on identity, display an anonymous position. If paths diverge, show uncertainty or unknown. Never average two distinct players into a midpoint. Fit display bounds against held-out error by outage length and layout.
- Resolve names after trajectories using actual appearances, lobby and time-local identity evidence. Permit anonymous opponents and conflicting tags. A role swap changes the role interval. It does not rename a trajectory. Keep ball location independent of ownership. Decode free, flight, contested, controlled and unknown states from temporal evidence. Require separate contact evidence before naming an actor.

## Ship a useful slice while tracking improves

Use [the existing collection example](COLLECTION_TRACE.md) as the first Match Room acceptance case. Open at the lead-up to sample 3889, show possible movement through 3890–3898 and established home control at 3899–3900. Keep the decisive intervention unresolved. Show the previous controller, pressure, collector and emergency cover in separate rows with source jumps. A reviewer can confirm one row without accepting the rest. Sample 5320 tests withholding an unsupported bridge.

Have browser and native playback consume the same trajectory samples and reason codes. Permit visual interpolation only inside permitted intervals. Compare track ID, state, position and source time at ticks and fractional seeks, including reverse scrubbing. Show raw evidence on demand. A selected player remains in the side panel through unknown intervals. Do not draw a stationary dot at the last known point.

Release team-level passages when team control is supported. Allow anonymous runs for review. Require verified identity and metric-specific evidence for personal credit. Test a correction, replay it twice, reverse it and verify one contribution per fixture in every affected profile. Keep recruitment, ratings and unattended publishing behind their own [product gates](PRODUCT_PLAN.md).

## Promotion decision

1. **Regression gate.** Make the evaluation command return nonzero for wrong exits. Preserve Mindset phase 12 at index 4746 with five and six masked samples as one incident with two variants. Log all proposed exits, pruning reasons, reservations and alternatives. Require the correct return or explicit abstention. Report accepted correct links alongside errors so rejecting everything cannot pass.
2. **Comparison gate.** Freeze baseline, inputs and splits by fixture, including all views of each match. Siege, Noir and Mindset are development cases. Use a fresh sealed fixture set across layouts. Compare baseline, new association on identical measurements, new observations alone and the combined engine. Score natural occlusions separately from synthetic masks. Peer proximity checks location only.
3. **Quality gate.** At matched accepted coverage require fewer wrong continuations, or at matched error require more correct tracked seconds. Report per-side and per-role observed, estimated and unknown time, identity switches, longest outage, p50/p95 position error, false fills during cuts, and ball and actor accuracy separately. Use fixture-level uncertainty intervals. Inconclusive results stay in shadow. Any known wrong named credit, duplicate observation use or estimate-only contact blocks promotion.
4. **Product gate.** Demonstrate the collection review, a disputed crossing, a failed source, restart recovery, identical native/browser evidence and reversible correction on a database copy. Benchmark end-to-end throughput before league rollout. Keep current production active until these checks pass.

**Stop rule.** If the oracle finds little unused information in existing candidates, stop tuning association on those cases. If extra feeds cannot be aligned or do not add independently verified coverage, stop filling those intervals. Deliver the review with its evidence gaps visible.

