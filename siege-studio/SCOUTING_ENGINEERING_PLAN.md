# Siege Studio | Engineering plan for automated 11v11 scouting

13 December 2026 · Design proposal following the three-fixture camera trial

## Decision

Move the main engineering effort to search, player identification and action attribution. Freeze the current tracker as a reproducible trial. Keep a separate queue for tracking failures that change a scouting conclusion. Leave automatic video grades disabled.

The first useful outcome is a scout searching for a player, seeing every confirmed appearance, and understanding one specific tendency across matches with evidence and uncertainty. A team search should work even if individual names cannot be recovered from a broadcast. Playback, camera footprints and coaching overlays explain findings on demand. They should never be required to discover them.

This plan sequences the existing [product releases](PRODUCT_PLAN.md), [technical design](TECHNICAL_PLAN.md) and [analysis design](ANALYSIS_ENGINE_PLAN.md). It does not declare any release complete. R2 remains open. Work on search can proceed using fixture and lineup records while evidence validation continues.

## 1. What the completed trial establishes

The ACG window contains 6,085 samples at 6 Hz. Mindset and Villarreal each contain 6,360, including non-play periods. The two new camera jobs each processed 31,800 frames. ACG uses two camera views, the other fixtures one each, all supplemented by radar. Counts below use each final revision's own active-play mask. A supported sample may contain reconstructed positions. Direct means every position has observation support at that tick. Neither measure establishes correctness.

| Fixture and replay | Active | All 22 supported | Ball supported | All 23 supported | All 23 direct | Fully linked camera resets |
|---|---:|---:|---:|---:|---:|---:|
| [Noir Nexo vs ACG Prolific](validation/active-three-camera-20261213/noir/index.html) | 5,187 | 4,527 | 5,008 | 4,493 · 86.6% | 635 · 12.2% | 21/111 |
| [Noir Nexo vs Mindset](validation/active-three-camera-20261213/mindset/index.html) | 5,535 | 4,543 | 5,031 | 4,359 · 78.8% | 585 · 10.6% | 1/22 |
| [GMK Villarreal CF vs Noir Nexo](validation/active-three-camera-20261213/villarreal/index.html) | 5,592 | 4,512 | 4,796 | 4,305 · 77.0% | 360 · 6.4% | 0/15 |

Across 16,314 active samples, 13,157 support all 23 positions and 1,580 have all 23 direct. Only 22 of 148 camera resets link every slot. A linked slot alone cannot identify a controller. Longest within-shot gaps for at least one player and for the ball respectively were 9.0 and 5.5 seconds against ACG, 11.5 and 11.8 against Mindset, and 23.3 and 23.0 at Villarreal. Some missing evidence occurs during set-play preparation. Independently label ball-in-play boundaries before changing the denominator.

On identical active ticks from the preceding retrospective radar trial, Mindset rose from 1,900 to 4,349 of 5,376, gaining 2,478 and losing 29. Villarreal rose from 2,603 to 4,305 of 5,451, gaining 1,722 and losing 20. The camera also classified another 159 and 141 ticks as active respectively, with only 10 and zero fully supported. Audit those separately. The earlier raw radar controls in [the evidence notes](SCOUTING_EVIDENCE.md) use a different reconstruction stage.

**Verification boundary.** The 814 Python tests passed, along with the Rust cross-client check, three revision checks and browser checks covering 81,570 active playback ticks. The synthetic browser clock differed by at most 2.1 ms. This checks software synchronization. Actual VOD alignment needs source landmarks. No within-shot steps exceeded the current motion thresholds. Selected original passages were inspected. Full-motion review of the complete source windows remains outstanding. The 77, 92 and 93 selected two-second sequences are ball movement candidates. Do not count them as completed actions. All three manifests have `analysis_eligible=false`.

**Current data constraint.** The local database snapshot has 5,111 fixtures, 25,149 player-match rows, 2,549 player-rating rows and 3,480 aliases. These three lineups contain 66 entries for 47 distinct VPG participants. Positive match ratings exist for 22, 21 and zero entries respectively. Preserve missing data as unknown. The existing publication views return zero approved runs, player records and club motifs from three candidate runs, 66 player records and six motifs. Capture the reason for every failed check before changing publication logic.

## 2. First end-to-end milestone

Build one path through the product before expanding the event catalogue. Use an open-play possession loss followed by the team's response as the first case. It exercises both teams, ball control, individual attribution, defensive context and abstention.

1. Search for Noir Nexo and open its three fixture records. Select an actual repeated participant from the lineups. Resolve the same VPG ID across appearances, including changes of position and club. Show a fixture even when no video is available.
2. Open one candidate turnover. Show the prior controlled sequence, release, intervening loose ball or opponent contact, next secure control and the following five seconds where available. Start with anonymous tracks and team-level evidence.
3. Attach a player only where independent identity evidence covers the relevant contact. Allow an unknown receiver, unknown opponent or contested outcome. Show what prevents attribution. Separate losing possession from responsibility for the loss.
4. Calculate one descriptive rate, confirmed open-play losses per 100 resolved controlled possessions. Show numerator, denominator, unresolved possessions, playable minutes and a link for every included case. Withhold the rate when unresolved outcomes make the comparison unstable.
5. Correct a deliberately wrong identity interval in a sandbox. The event stays with its team if that evidence holds. Remove the old player's credit, recompute both profiles, refresh searches and undo the correction. Verify exact restoration.
6. Repeat on an untouched fixture and on a deliberately ambiguous crossing. The ambiguous case must stay anonymous. If none of the three trials qualifies, demonstrate refusal on real data and use a clearly labelled test fixture for the positive path.

**Milestone exit.** A single local import can produce the above result without hand-editing JSON, choosing a winning revision by eye or running separate scripts. Every displayed claim opens the exact evidence revision. A failed stage leaves the previous accepted result usable.

## 3. Data and publication architecture

Keep Python responsible for decoding, inference and derived artifacts. Rust owns native search, local jobs, corrections and publication transactions. Use SQLite for indexed facts and compact immutable files for dense trajectories. Avoid copying per-frame arrays into every profile.

### Proposed records

| Record | Key fields and constraints |
|---|---|
| Appearance | Fixture, team, VPG user ID, source row, role as reported, participation interval if known. Reject contradictory team membership. Use a separate local participant key for private scrims. |
| Source segment | Fixture, source ID, period, start and end PTS, canonical time mapping, residual error, content hash, access status. Multiple cameras share a fixture. |
| Analysis revision | Fixture, ordered input hashes, parent revision, pipeline and model versions, configuration hash, schema version, stage verdicts, artifact checksums. |
| Track interval | Revision, shot, track ID, team hypothesis, half-open time interval, observation references, quality flags. A slot number is local to a revision and shot. |
| Identity interval | Track interval, candidate participant or unknown, evidence IDs, runner-up, score margin, calibrated probability when available, verdict, reason and correction ID. Enforce one-to-one assignments over overlapping accepted intervals. |
| Control interval and event | Revision, time bounds, state, team, optional actor and target track references, outcome, dependencies and alternative hypotheses. Store named attribution separately. |
| Opportunity | Event or phase, subject, role, eligibility rule version, observable context, available actions, response, outcome and exclusion reason. |
| Metric contribution | Subject, metric version, opportunity ID, numerator, denominator, evidence revision and validity. Unique per subject, opportunity and metric version. |
| Decision history | Immutable correction, old and new values, author, reason, time, superseded decision, affected interval and source revision. |
| Publication | Fixture, scope, revision, accepted checks, effective time, withdrawal reason. One current pointer per fixture and scope. Retain historical snapshots. |

Use integer canonical timestamps with explicit period and half-open intervals. Keep original presentation timestamps and the mapping back to every stream. A stopped scoreboard clock cannot uniquely index video. Keep the 6 Hz evidence grid distinct from the 30 Hz display grid. Five rendered samples never count as five observations.

### Safe migration and corrections

- First exercise backup, restore and migration on a copy. Compare table counts, IDs, manual notes, shortlist entries and private records. Use additive versioned tables and indexes on participant plus fixture date, team plus fixture date, revision plus time, and contribution dependency.
- Keep `src/published.sql` intact. Record separate verdicts for fixture match, source, clock, score, team mapping, control, ball, players and lineup identity. Show why a run was withheld. Existing approved views remain the authority for existing published statistics.
- Introduce proposed interval results in shadow tables. Evaluate them independently. A later explicit migration may permit narrower evidence scopes after acceptance tests. Never let a trial or failed run populate published player totals through a fallback query.
- Compute artifacts in a staging directory. Validate schema, hashes, time bounds, cardinality and foreign keys before atomically switching the database pointer. A crash before commit leaves a recoverable staged artifact. A reader pins one revision for the whole query.
- On correction, follow dependency edges from observation through identity, event, opportunity, metric, cohort aggregate and report. Recompute the entire connected assignment or possession sequence if a local change propagates. Stop at independent anchors. Compare incremental output against a clean rebuild. Withdraw stale claims immediately while replacements are pending.
- Keep corrections tied to original timestamps and evidence. A changed source mapping requires revalidation. Never silently reapply a correction to a recycled slot. Undo appends a superseding decision.

## 4. Search and fixture history

The current `src/scouting_evidence.rs::find` opens the latest matching exported report. Replace that limitation with a native fixture list backed by `src/identity.rs`, `db.rs` and `fixture_library.rs`. Keep the external report as a drill-down.

1. Resolve exact VPG ID, exact current name, historical aliases and then fuzzy suggestions. Normalize Unicode and case for lookup while preserving original spellings. Multiple candidates require disambiguation by club and date. Never equate a VPG username with an EA display name automatically.
2. Query appearances first and left join evidence status. Deduplicate camera views by fixture. Separate confirmed participation, reported lineup only, video available, team evidence, named evidence and withheld analysis. Avoid deriving 90 minutes from one lineup row.
3. Present a player overview with clubs, roles, matches, evidence coverage, strengths under test and saved comparisons. Show club shape and tendencies independently of name availability. Filters include period, competition, role, patch, opponent and evidence quality.
4. Keep VPG statistics, manual scout notes and future video measurements distinct. Preserve genuine zero counts. Treat missing submissions and placeholder ratings explicitly. Restrict private material at query time and exclude it from public cohort calculations and exports by default.
5. Test all 66 appearance links, repeated names, alias collisions, transfers, absent reports, withdrawn revisions, interrupted imports and duplicate streams. Benchmark cold and warm lookup on the actual database before choosing a search index.


## 5. Recover identities across a whole match

Extend `identity_audit.py`, `stage4_identity.py`, `star_identity.py` and the existing state graph. Keep physical continuity, team membership and named identity as three separately testable decisions.

**Construct track fragments.** Split at cuts, impossible transitions, ambiguous crossings, marker changes and unresolved team conflicts. Retain several possible continuations at a crossing. Store which pixels, radar observations and camera transforms support each alternative. Group observations derived from the same frame so correlated detections cannot vote independently.

**Anchor candidates.** Restrict candidates to valid participants on that side at that time, plus unknown. Collect repeated lobby names, unique controller indicators, HUD name changes and verified manual anchors. Check whether each cue actually describes the tracked body, particularly during auto-switches and camera changes. A role is a weak prior. Two players swapping flanks must never force an identity swap. Identical opponent markers may support team tracks indefinitely without names.

**Solve offline.** Generate the best several feasible one-to-one assignments per team at ambiguous boundaries using a constrained assignment solver with dummy unknowns. Run dynamic programming over these alternatives. Score paths using anchor agreement, motion residual scaled by elapsed time and covariance, marker consistency and transition penalties. Require unique concurrent use of a participant. Allow missing players. At long cuts discard motion continuity and demand independent reacquisition. Use backward and forward evidence within a match, including later confirmed names. Split at substitutions, disconnects and control changes when observed.

**Measure ambiguity.** Compare the best path with the best feasible alternative that changes the proposed person. Perturb timing and remove one cue family at a time. If identity changes, flag the interval for review or abstain. A raw solver margin is not a probability. Calibrate on independently labelled fixtures by cue family, team and camera layout. Where names cannot be independently checked, report unknown.

**Evaluate the damage of a swap.** Measure wrong named seconds, accepted named seconds, switches per player-hour, reset recovery and wrong actor credits. Count independent decisions and fixtures as well as frames. Include the case where two same-kit players cross immediately before a turnover. A plausible smooth path to the wrong person is a failure.

## 6. Keep tracking improvements tied to scouting errors

Freeze the three revisions in [the trial library](validation/active-three-camera-20261213/). Keep the previous 97.5% fixture outside the active benchmark. Use the existing three as development cases. All involve Noir Nexo, so they cannot establish transfer to unfamiliar teams.

- **Source alignment.** Fit a piecewise monotone time mapping per half from independent scoreboard transitions and shared motion landmarks. Validate unused landmarks near both ends of each segment. Reject cross-view fusion when the residual could change contact order. Preserve each view's independent result.
- **Player positions.** Prefer calibrated pitch observations when the body and feet are visible. Use radar off camera and as a consistency check. Fit radar lag and smoothing from simultaneous observations by source. Use a robust forward and backward smoother with uncertainty growth through occlusion. Preserve direct coordinates. Long gaps may retain a visual guide while remaining ineligible for contact inference.
- **Ball in flight.** Revisit the original frames around candidate releases, bounces and receptions. Fit competing rolling, deflected and airborne trajectories. Project each candidate through the time-varying camera. Where synchronized views have adequate baseline, triangulate with robust reprojection loss. Otherwise constrain ground endpoints, test several flight durations and vertical accelerations, and retain depth uncertainty. Radar supplies a noisy horizontal cue. A good screen fit alone cannot validate height. Withhold headers, interceptions and precise landing claims when plausible paths disagree.
- **Active play.** Label restarts, ball out, set-play setup, replays and ordinary live play using source evidence independent of tracking success. Audit the extra 300 active ticks in the two new trials. Keep difficult live intervals in the denominator. Preserve weak flags during a hidden radar or camera reset.
- **Targeted regression cases.** Include the ACG referee mistaken for a player near ticks 2225–2232, the runner overlapping an official near 4076–4090, the Mindset corner setup near 5848 and the Villarreal gap near 713. Verify source time and context before assigning a cause. Include both improved and lost intervals from each new run.
- **Prioritization.** Rank problems by affected possessions, wrong player credits, unavailable role evidence and frequency across independent fixtures. Compare on a fixed active mask, then separately report changes to active-play classification. Reject gains that increase false contacts, swaps or invented observations.

Tracking work should resume when a failure changes an event, invalidates a comparison or systematically hides a type of player. Keep full continuity as an explicit open objective. Never fill an evidence gap just to increase a percentage.

## 7. Decode possession, actions and outcomes

Build on `possession.py`, `possession_cues.py`, `review_events.py` and `state_graph.py`. Use a coarse-to-fine pass. Find candidate changes at 6 Hz, then examine native source frames around each boundary. An interpolated playback tick cannot establish a touch.

| State | Evidence needed | Common refusal |
|---|---|---|
| Controlled | Sustained reachable ball, compatible relative motion, subsequent movement or release, optional HUD cue | Nearby opponent equally plausible |
| In transit | Departure from control, separation and consistent travel | Camera pan mistaken for ball motion |
| Contested or loose | Several reachable players, deflection or loss of stable coupling | Nearest player has no sustained control |
| Dead or restart | Boundary, restart animation, clock and source context | Hidden radar alone |
| Unknown | Evidence missing or incompatible | Keep interval unresolved |

Decode a sequence with explicit state durations and transition costs. Compare several plausible histories. Use subsequent control to resolve who received a pass. For evaluating a player's decision, freeze contextual features at release and use only information available then. The later outcome belongs in a separate field. Keep timing bounds when contact falls between frames.

Start with stable control chains, carries, releases, confirmed receptions and changes of team. Derive a completed pass only when distinct teammates and a supported transfer are established. A change of possession after a tackle, rebound, clearance or loose ball needs its own outcome. Leave intended recipient unknown unless evidence supports intent. Scoreboard OCR cues are navigation aids until matched to a confirmed event.

For the first loss metric, use one possession per continuous player control spell. Merge momentary uncertain touches only when both sides of the gap support the same controller and no rival contact is plausible. Exclude dead balls and restarts by rule. If L losses, R resolved spells and U unresolved endings have identified starts, show L/R with sensitivity bounds L/(R+U) through (L+U)/(R+U). Report missing starts separately. These bounds cannot correct for unobserved possessions. Suppress comparisons when the plausible range reverses the conclusion.

Then add shots, saves, duels, recoveries and aerial outcomes one family at a time. Each family needs labels, explicit exclusions, a confusion matrix and an independent acceptance decision. Distinguish a possession ending with a player from a poor decision by that player.

## 8. Automate the off-ball review

Normalize direction by team and half. Estimate role intervals from reported position, stable in-possession and out-of-possession locations, teammate ordering and persistent changes. Keep temporary cover separate from a permanent role change. Condition comparisons on phase, role, score state, opponent shape and available space.

For each opportunity store the trigger, observable alternatives, relevant teammates and opponents, decision time, response window, result and uncertainty. Require adequate visibility for the specific question. An unseen defender can invalidate a passing-lane judgement even when the carrier is clearly visible.

| Scouting question | Trigger and available action | Measure and exclusions |
|---|---|---|
| Does a wide midfielder attack space behind? | Teammate gains controlled forward access, onside channel opens, cover permits release | Run initiation, depth gained, defender moved, pass received separately. Exclude an unobserved defensive line. |
| Does a low-touch DM support progression? | CB receives under pressure with a potential central outlet | Time to create a usable angle, duration of open lane and protection left behind. Receiving the ball is optional. |
| Who caused a transition problem? | Possession breaks with a runner advancing | Record original positioning, first broken responsibility, emergency cover and subsequent recovery separately. Withhold blame when the earlier phase is missing. |
| Do two CDMs protect different threats? | Opponent rotates between the lines while a second runner advances | Ball-side engagement, partner screening, lane exposure and handover. Evaluate both players together. |
| Does the keeper manage depth? | Back line advances or a supported through ball is released | Starting depth, movement relative to defenders, reachable interception window and decision. Exclude unresolved flight paths. |

Implement lane tests with predicted ball travel time and defender reach envelopes estimated from labelled FC 27 Clubs sequences. Vary uncertain positions within their error ranges. If a lane changes from clear to blocked, mark it ambiguous. Group adjacent qualifying ticks into one opportunity. Store successful, missed and untestable cases. A player with no qualifying opportunity receives no negative mark.

For teams, aggregate build-up routes, press responses, transition protection and set-play patterns per qualifying possession. Show frequency, matches, opponents, counterexamples and the most recent supporting evidence. Require recurrence across fixtures before calling something a tendency.

## 9. Dossiers, playstyles and independent ratings

**Dossier first.** Show verified roles and minutes, opportunity counts, observed behaviours, uncertainty, representative sequences and contradictory examples. Keep a separate section for imported VPG records. A playstyle description should say what a player repeatedly does under defined conditions. Do not infer equipped in-game PlayStyles from movement alone.

**Estimate rates.** For a binary behaviour with s positive responses in n eligible opportunities, start with a role-and-phase cohort prior Beta(a,b). The posterior mean is (s+a)/(n+a+b). Estimate prior strength on training fixtures only. Display intervals and fixture count. Use match-level resampling or a hierarchical match effect to account for repeated opportunities within a game. Avoid ranking a player on one high-volume fixture.

**Adjust for context.** Predict expected response or outcome from pre-decision features such as pressure, support, role, phase, score and opposition. Validate against role-average and unadjusted baselines. Separate how often a player attempts something from how well they execute it. Check whether camera layout, team dominance or missing footage changes the apparent ranking.

**Calibrate grades last.** Collect blinded independent scout judgements against explicit role rubrics. Record disagreements. Fit a regularized model mapping opportunity-adjusted components to those judgements. Hold out entire matches and clubs. Compare with simple role averages, raw rates and the existing VPG index where available. Keep `src/rating.rs` outputs separate. Publish only validated components, with model version, sample size, uncertainty and evidence. Suppress the overall grade if a core component is untested. Do not silently redistribute its weight.

**Pre-match mode.** Freeze input availability and model version at the requested cutoff. Include only earlier eligible fixtures and data available then. Keep a snapshot of predictions, evidence and confidence. Evaluate later outcomes in a new record. Whole-match hindsight is appropriate for reconstructing an earlier fixture. Future fixtures must never inform a historical scouting prediction.


## 10. Validation before publication

Create a labelled benchmark before tuning thresholds. Keep development, calibration and final evaluation fixtures separate. Group multiple streams, duplicate uploads and overlapping clips of a fixture together. Reserve unfamiliar clubs, both halves, new HUD layouts, keeper views, weak streams and later matches. Record patch and capture settings. The current three fixtures remain development material.

1. Independently review full source motion for each evaluation window, including inactive periods. Label live boundaries, identity anchors, crossings, contacts, control, outcomes and opportunities. Store source ID, timestamp range, annotator, uncertainty and adjudication. Explicitly label visually unknowable cases.
2. Combine randomly selected continuous windows with a separate stress set of cuts, crowded boxes, hidden radar, referee overlap, long balls, throw-ins and set pieces. Report natural frequency estimates from the random sample. Use the stress set to expose failure modes.
3. Double-label a subset and all disputed high-impact credits. Measure agreement first. Keep a locked evaluation split. If a failure drives a change, move that case to regression tests and replenish the untouched split.
4. Match predicted events one-to-one against labels within a predeclared timing tolerance per family. Score detection, team, actor, receiver and outcome separately. Count duplicate events, false positives and missed visible actions. Report abstentions and unobservable time.
5. Compare radar alone, pitch alone, fused views and offline smoothing on the same labels. For position errors use independent landmarks or a held-out view. Report median and upper-tail error, longest gaps, switches, false contacts and event changes. Never validate a reconstruction purely against its own input.

### Proposed initial release criteria

These are engineering targets to test and revise on calibration data before locking evaluation. They are not measured performance or permission to publish.

| Capability | Proposed test |
|---|---|
| Search | All 66 known appearances resolve to the right fixture and side. No wrong automatic merge in collision, transfer or private-data tests. A missing video cannot hide an appearance. |
| Team possession change | Lower 95% confidence bound for precision at least 95%, with at least 80% recall on independently observable open-play changes. Report each team and camera type. |
| Named event credit | Lower 95% bound for correct actor among published credits at least 99%, with at least 70% coverage of independently identifiable actions. Also report coverage over all actions. Withhold unsupported subgroups. |
| Corrections | No stale credits after withdrawal, restart, undo or replay. Incremental and complete rebuilds agree for every affected aggregate. |
| Off-ball metrics | Reproduce blinded reviewers' opportunity labels and response decisions on unseen matches. Set per-metric tolerances from reviewer agreement before evaluation. No penalty for unobservable opportunities. |
| Ratings | Improve held-out error against the strongest simple baseline with a paired match-level confidence interval excluding zero improvement. Check role-level calibration, stability under removal of one match and refusal on thin evidence. |

A large frame count gives misleading confidence. Even under independent sampling, approximately 300 error-free decisions are needed for a one-sided 95% lower bound near 99%. Decisions from the same match are correlated. Estimate uncertainty by fixture and club, collect more matches when intervals are wide, and label insufficient evidence explicitly. Track coverage alongside precision to expose systems that pass by refusing nearly everything.

## 11. Local operation and implementation order

Turn the current trial commands into a resumable job graph. Reuse `fixture_camera.py`, `fixture_replay.py`, `revision.py`, `scout_evidence.py` and the Rust run manager. A normal user should import a fixture once.

- Resolve fixture and sources, verify access, align periods, cache observations, reconstruct tracks, solve identity, decode possession, derive opportunities, validate outputs, publish accepted scopes and refresh affected indexes.
- Cache per source, time block, model and configuration. Give adjacent blocks overlapping context, reconcile at boundaries and emit each canonical interval once. A changed identity should reuse decoded footage. A changed camera mapping must invalidate dependent coordinates.
- Persist job leases, progress, last successful checksums and failure reasons. Pause heavy inference during gameplay, resume from completed blocks, cap cache use and handle inaccessible VODs without losing notes. Keep review and search available during processing.
- Record wall time, peak GPU memory, disk use, source availability, retries and stage-level rejection counts. Benchmark one and two streams locally. Optimize stages that dominate time after correctness checks pass.
- Exercise clean install, interrupted upgrade, disk pressure, worker crash, expired source, rollback and restore. Verify the installed application separately from the isolated trial build.

| Order | Work package | Demonstration required before moving dependent work forward |
|---|---|---|
| 1 · R0/R1 | Snapshot and restore, rejection diagnostics, appearance index and native history | Search one repeated participant across clubs or fixtures. Show every appearance and honest missing-data states. |
| 2 · R2 | Label benchmark, source mapping, track fragments, identity intervals and review corrections | Resolve a verified crossing, abstain on an ambiguous one, undo a correction and retain team evidence. |
| 3 · R3 | Anonymous control and turnover decoder, then named credit and one descriptive metric | Trace one loss from video to dossier and back. Rebuild after correction. Pass independent tests before enabling publication. |
| 4 · R4 | Role intervals, wide runs, DM support, defensive cover, goalkeeper and set-play opportunities | Compare positive, missed and untestable examples with independent reviewers. |
| 5 · R5/R6 | Searchable tendencies, club comparisons, pre-match snapshots, shortlist and trial questions | Prepare an unseen opponent from earlier evidence and audit predictions after the game. |
| 6 · R7 | Independent component grades, uncertainty and playstyle summaries | Beat baselines, withhold a weak grade and reverse an incorrect attribution. |
| 7 · R8 | Complete packaging and unattended reliability tests | Recover an interrupted overnight batch on a clean installation without duplicate credits or lost work. |

Start reliability and labelling work alongside the first package. Team control can be developed while named identity is unresolved. Named player metrics depend on both. Defer a general-purpose coaching editor, additional visual polish, a universal depth network and broad rating formulas until a measured scouting failure justifies them.

**Next implementation session.** Begin with a read-only rejection report for the three trial runs and a fixture-history query over the 47 participants. Add regression fixtures for duplicate streams, absent ratings, ambiguous names and missing video. Demonstrate the native search path before changing the tracker again. This document records the proposed work only.
