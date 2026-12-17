# Siege Studio | Automatic 11v11 analysis engine

[Siege Studio product plan](PRODUCT_PLAN.html) · [Markdown](PRODUCT_PLAN.md) · Start here for the full app design, release order and acceptance criteria.

**Engineering decision and delivery plan · 12 December 2026**  
[System architecture and queue](TECHNICAL_PLAN.md) · [Worker evidence](validation/radar-worker.json) · [Reconstruction audit](validation/radar-world-audit.json) · [Earlier sequence tests](SEQUENCE_VALIDATION.md)

This plan supersedes the analysis priorities in sections 5–10 of the system plan. Keep VPG syncing, Twitch resolution, queue ownership and the desktop. The unit of work is one fixture, including all available views and both halves. Automatic analysis is the default. A manual import or correction uses exactly the same engine. Nobody should need to watch or approve each match to keep a league current.

## Prerequisite | Competitive 11v11 calibration

[Research protocol, original VPG passages and measured gap errors](CLUBS_CALIBRATION.md) govern each stage below. Start with the actual Clubs mechanisms and source visibility. Use real football to formulate questions. Set thresholds and grade weights only from competitive Clubs evidence. The first development study supports short interpolation trials only. Independent ratings, actor accuracy and tactical norms remain open research.

## 1 | What a successful report answers

- How did each team build, progress, create and defend chances? Which outlets and combinations worked against which shape? Show the opportunities as well as successes.
- Who won possession, who applied pressure, who collected the loose ball, what happened next and how often was each player exposed to that situation?
- Where did each player operate in each phase? What changed when the ball switched sides, a teammate stepped out, the score changed or the opposition changed their press?
- Which decisions recur across matches? Separate a player's tendencies from the demands of the position, the opponent, the game state and the available camera angle.
- Can a scout jump from any claim to its supporting passages, a counterexample and the missing coverage? Can Studio explain why a player got no figure?

**Architecture decision.** Use small local vision models to extract observations, a sequence model to reconstruct control and actions, and explicit football logic over time to calculate tactics. Train a learned tactical classifier only where interpretable rules plateau against independent 11v11 labels. Generate reports from structured facts. A local language model is optional for wording and cannot create events, names or counts. No paid inference API, hosted model, cloud GPU or subscription in the operating path. Hardware, electricity, bandwidth and initial annotation still cost resources.

## 2 | Evidence behind the decision

VPG 1658021, ATLANTICO CF vs Siege, [original recording](https://www.twitch.tv/videos/2954983023?t=4970s). One 900-second development window at six samples per second on the RTX 4070 Ti. The workers used a disposable Studio database. These are engineering measurements from one broadcast.

| Measure | Observed | Consequence |
|---|---:|---|
| Earlier full worker vs radar-assisted worker | 508.0 vs 147.2 s | Keep the faster route as the candidate baseline. Test other HUDs before expanding. |
| At least eight players each side | 2 vs 3,604 of 4,641 live samples | Team shape is now testable. Only 374 samples showed 11 per side. |
| Candidate player samples | 22,205 across nine players on one side | Broken track segments can be linked to a lineup candidate. Zero verified named tracks. |
| Camera feet compared with withheld radar dots | 7,116 comparisons, median 0.58 m, p95 1.38 m | Useful agreement within one source. Independent pitch truth still required. |
| Estimated ball position | 1,731 live samples, 37.3% | Missing trajectories dominate. This is coverage, not recall on visible balls. |
| Export | 12 possible team wins, eight carries, 12 runs and one pass | No credible full-game pass network, PPDA or personal totals yet. |

At [01:37:12 onward](https://www.twitch.tv/videos/2954983023?t=5832s) the sampled sequence shows a reception, touches and release. A short tracked fragment generated a first-time label. Add this to regression tests. The ACG PCS vs DP ESPORT development recording also lacks the same lobby evidence. Both fixtures stay out of final evaluation.

Other implementation findings shape the work. The current tactical code computes some back-line and shape statistics only for home. A ball in the final third alone does not establish controlled territory. Generic anonymous track IDs can generate thousands of short profiles. The experimental candidate grouping, timing-label suppression and checkpoint recovery need integration tests. Keep all existing provisional work isolated from official data.

## 3 | One chronological match representation

| Layer | Work and ownership | Durable result |
|---|---|---|
| Input | Existing auto_queue and pipeline bind fixture, participants, view, periods and offset. Detect duplicate footage and repeated replays. | Versioned fixture manifest and source hashes |
| Observations | camera_screen, camera_stream, radar reader, lobby OCR and compact GPU models | Per-view observations with presentation timestamps, masks and quality |
| Reconstruction | camera_pitch, radar_world and a new association module | Team, position, covariance, visibility, candidate identities and continuous track intervals |
| Ball and control | New temporal ball tracker and control decoder alongside control_ledger | Flight, contested and settled spans, ranked actors and transition evidence |
| Actions | Replace conflicting decisions in stage5_spotting, pass_evidence and possession with one canonical ledger | Possessions, touches, endpoints, outcomes and links |
| Tactics | Split stage6_tactics into phase, team shape, space, pressure, movement and pattern modules | Phase intervals, opportunities, contributions and outcomes for both teams |
| Reports | Match Room, player and opposition queries all consume the same version | Counts, denominators, uncertainty, source jumps and release status |

**Time.** Keep original source timestamps in integer microseconds for every observation. Store a separate piecewise mapping to period and game clock. Use source seconds for physical motion, reaction latency and pressure windows. Exclude pauses and cut gaps from elapsed live time. Never estimate speed from accelerated match-clock minutes. Reset motion at cuts, half changes and unresolved clock jumps. Deduplicate replays against the original period, clock, score and action sequence.

**Coordinate system.** Keep screen pixels, raw radar coordinates and a common 105 × 68 reference pitch. Resolve orientation separately per view and period using keeper, kickoff and goal geometry. Transform each team into its own attacking direction for metrics, rotating both axes. Preserve the original view for review. Treat pitch metres as estimates. Unknown direction permits relative distances but blocks forward progress, left/right, line height and offside claims.

**Two views.** Start with the best source. When a complementary feed exists, use its lobby and radar for the other team and select intervals where it could recover missing actions. Align via clock anchors, then correlate ball trajectories, restarts and contacts with a monotonic time map. Require p95 contact disagreement ≤0.5 s for team intervals and ≤one sampled frame for individual contact fusion. Disagreeing views stay separate. Merge one physical event once and retain both sources. A single feed may never reveal 22 identities.

## 4 | Track the lineup through the game

1. Read the actual VPG appearance records by match, team and stable vpg_user_id. Retain role, substitutions, disconnects, bots, disputed records and missing slots explicitly. Keep VPG display names separate from EA handles.
2. Scan the pregame lobby over time. Classify layout, align slot boxes, combine repeated OCR reads and solve a one-to-one assignment against that match's participants. Use role and team constraints. An ambiguous spelling, matchday position alone or a single uncertain read cannot establish a person.
3. At kickoff and subsequent verified restarts infer marker ownership from lobby slots, recurring overhead symbols, starting shape and cross-view position agreement. Test whether a marker follows one player on that HUD. If it switches with selection, use it only as momentary evidence. Never require a visible EA ID.
4. Track radar dots and camera feet separately. Fit camera perspective per uninterrupted view, update pan and zoom from concurrent anchors and reject outliers. Withhold the tested player's own marker when checking its projection. Estimate positional uncertainty by resolution, anchor spread, blur and location.
5. Associate locally with gated minimum-cost matching using predicted motion, team, marker, projection error and appearance. Use a second pass over short track segments to resolve crossings with future context. Reject physically implausible motion and simultaneous assignments of the same person. Track identity confidence separately from coordinate confidence.
6. Reacquire after every cut, collision, role swap and halftime. Require fresh evidence before attaching the previous identity. A role swap updates the role interval. Do not assume standard football substitutions in competitive Clubs. Verify any participant change independently before ending the old identity interval. Split uncertain stretches and leave them anonymous. Carry no inferred name across an unobserved substitution.
7. Emit one player-match row per participant, keyed by fixture, team and user ID. Name only supported samples and actions. Count the union of visible intervals across cameras. Report anonymous team work separately. Expose named minutes, missing periods, conflicts, switches and longest gap.

**Fallback order.** Radar plus camera, radar only for team movement, camera only where calibration holds, then isolated visible events. An unreadable lobby limits naming. It need not block team-level analysis. Benchmark classic and circle radar, both halves, mirrored views and hidden indicators separately.

## 5 | Recover the ball and infer control first

**First engineering priority.** Build a timestamped ball benchmark before adding more metrics. Label visible centre and diameter, occlusion, likely airborne state, motion blur, camera cuts, contact body, team, clear controller and uncertainty. Sample random quiet play as well as crowded boxes, deflections, aerials and rapid combinations.

- Keep several ball hypotheses per sample from the radar, camera heatmap and local motion. Train a compact multi-frame heatmap model on short aligned crops, with explicit absent and occluded classes. Include player indicators, pitch markings, boots and crowd artefacts as hard negatives. Use wider recovery searches when the track is lost.
- Compare the current six-Hz screen with cheap higher-rate radar reads and a rolling source-resolution crop buffer. Escalate to 12–15 Hz for changes of direction, nearby challenges, pass endpoints and missing contacts. Inspect native cadence around uncertain first touches where available. Always probe random low-activity intervals to measure events missed by the trigger.
- Decode the best trajectory offline with alternative paths for ground travel, airborne travel, deflection, occlusion and out-of-play. Use speed and acceleration plausibility, motion relative to the camera, radar visibility and player proximity. Avoid ground-plane projection of a high ball. Keep raw observations distinct from predictions. Predictions can guide a crop, never independently award a touch.
- Build a control decoder with explicit states for dead ball, unknown, free travel, contested, keeper held and controlled by a particular player or anonymous team. Features include foot-to-ball distance relative to player size, velocity agreement, separation after contact, directional change, opponents, overhead marker continuity and next reception. Start with scored emissions and duration-aware sequence decoding. Compare a compact temporal convolutional model trained on the same sequences.
- Separate a touch from settled team possession. Allow rapid one-touch releases only when arrival, contact and outgoing ball path are visible. Learn different durations for dribbles, tackles and rebounds. Keep control uncertainty through a scrum. One disputed frame cannot create two turnovers.

**Selection experiment.** Freeze the inputs and compare current rules, better ball tracking alone, new control decoding alone, then both with adaptive sampling. Report changes in visible-ball precision and recall, contact timing, controller accuracy, regain and pass recall, false events per minute and additional seconds per match. Choose the fastest configuration meeting the quality gates. If none pass, retain review status and inspect the largest error class.


## 6 | The player timeline is the core product

Maintain a synchronized record for every match participant, including the goalkeeper, from entry to exit. Every live interval gets an explicit status. No event filter may erase ordinary positioning, sustained cover or an interval where the player could not be located. Compress repeated states as intervals and retain links to the underlying samples. Time on the pitch, time visible, time securely identified and time eligible for a particular judgement are different quantities.

| Record | Contents |
|---|---|
| Appearance | Fixture, participant, club, source lineup, nominal position, substitutions, evidence, start and end bounds |
| Observation | Time, view, player and ball coordinates, camera box, marker, confidence, direction, motion, uncertainty and missing reason |
| Role interval | Functional role, side, line, nearest partners, direct opponent candidates, possession phase, score, team shape and switches |
| Behaviour interval | Start, trigger, initial position, movement path, target space, nearby players, options created or removed, ending position, evidence and alternatives |
| Decision | Information visible before action, viable options, selected action, observed execution, immediate outcome, downstream outcome and uncertainty |
| Contribution | One link from a person to an episode such as support, pressure, tackle, screen, forced error candidate, recovery or emergency cover |
| Evaluation | Metric version, comparable opportunities, reference population, contribution estimate, uncertainty, source passages and excluded examples |

A scout can select any participant and scrub the whole match or filter their involvements, off-ball decisions, defensive work, errors, high-value actions, quiet periods and unresolved intervals. A click opens a synchronized pitch, source time and teammates' paths, with the evidence for each label. Each observation can be traced back to the source even if the VOD expires, though playback may no longer be possible.

### Continuous off-ball analysis

At each reliable tactical sample build a graph of players, ball, goals, pitch boundaries, defensive lines and space. Cache nearest neighbours, angles, distances, relative velocity, line membership, goal-side position and estimated arrival times. Recompute locally around changed players. Segment motion using changes in direction, speed, line crossing, possession, role or opportunity. Use smoothing within uninterrupted tracks and retain uncertainty around starts and stops. A held position is a meaningful interval.

Run a second timeline driven by **opportunities**, independently of detected actions. At every controlled reception, switch, pressured touch, runner departure, defender step, turnover and restart, ask what each player could realistically affect. Scan quiet intervals too. Relate movement during the preceding 2–5 seconds to the next action and following team response. Extend to the start of the phase when the relevant movement began earlier. All durations here are initial source-time hypotheses to tune against 11v11 footage.

| Question | Detector and evidence | Avoid this error |
|---|---|---|
| Did a player offer support? | Reachable receiving point, own-team passing angle, interception margin, distance, time available and cover behind. Measure duration open, selected and ignored. | Counting a player behind an opponent as open |
| Did a run help without a touch? | Track run onset against the passer's control, defender reaction, newly reachable teammate or lane and whether the team exploited it. | Crediting every sprint or assuming intent |
| Was holding width useful? | Measure weak-side separation, switch availability, nearby defender width and alternative occupation of the same lane. | Penalizing a stationary winger who preserves an outlet |
| Was the line protected? | Track depth relative to line, central access, runner handover, defender stepping out, cover arrival and ball pressure. | Charging the covering CB for the original breach |
| Did the player miss an opportunity? | Require the player, relevant space, defenders and timing to be observable, the option to remain feasible and competing duties to be checked. | Calling an unobserved run a failure |
| Was the recovery effective? | Measure reaction time, goal-side restoration, blocked lanes, delay until support and subsequent threat. | Equating distance run with defensive value |

For each eligible decision, estimate feasible space using player-specific or role-conditioned acceleration, turn delay and ball travel curves learned from FC footage. Initially compare simple reach-time rules with a learned pass-reception model. Evaluate only local candidate lanes at high frequency. Compute a coarse pitch grid at phase boundaries and refine around contested spaces. Re-evaluate plausible position errors and alternative track assignments. If the verdict changes, suppress the judgement.

### Model the decision separately from the result

Freeze a **before-action snapshot** at the last frame before release or commitment. A model using only data up to that moment ranks feasible short outlets, carries, recycling, switches and direct options by likelihood of retaining control, progressing and conceding a dangerous transition. Only consider options consistent with the body orientation and pressure the video supports. Missing opponents can invalidate the comparison. A second model uses later footage to assess execution and outcome. Never feed future outcomes into option ranking or role inference at decision time.

For off-ball value, compare the observed route with a short, plausible continuation of the player's earlier motion and with matched situations in the same role. Estimate how accessible space and defensive protection change over a short horizon. The alternative route must preserve realistic speed, acceleration and obligations. Test the estimate against blinded scout judgement and placebo runs where defenders did not respond. Label this a model estimate. A defender moving after a run is insufficient proof the runner caused it.

## 7 | Every change of possession gets an investigation

Trigger from the union of control changes, ball reversals, deflections, interrupted passes, challenges, indicator changes, keeper actions, restarts and disagreements across views. Independently scan every adjacent stable control span so a missed tackle proposal cannot hide a change. Reconcile all live time into settled, flight, contested, unknown and dead intervals. Keep unresolved boundaries in an audit list.

### Episode construction

1. Walk backward from the next secure control to the last secure opponent control. Extend the context to include the preceding options, pressure trigger and support movement. Walk forward to retention, immediate loss, entry, shot or stoppage. Store outcomes at 2, 5 and 10 live seconds when observable.
2. Run the high-rate contact pass forward and backward over the gap. Recover the release, potential deflection, challenge, touch order, ball path and collector. Record separate times for disruption, first touch and secured control. Store time bounds when only the interval is clear.
3. Compare competing explanations. Include misdirected pass, receiver miscontrol, intercepted lane, tackle, failed take-on, pressured clearance, aerial duel, keeper intervention, ricochet, loose-ball collection, restart and unknown. Check the preceding option set, pressure onset, receiving angle, defender movement before release and evidence of contact. Retain the best alternative and what would distinguish it.
4. Allocate distinct roles. Record previous controller, passer, intended receiver if inferable, player whose execution failed, potential earlier decision error, first presser, lane blocker, challenger, decisive winner, first secure controller, next outlet and cover. One person can have several roles. Several people can contribute. No individual fault is required.
5. Produce one team change with linked gain and loss, then attach role-specific credits. A deliberate restart is a separate possession origin. Same-team second balls do not add a regain. An uncontrolled deflection does not reset possession. Only a genuinely secured intervening possession can create a second turnover.
6. Reconcile totals with the episode ledger. Every counted gain has one corresponding opponent loss. Every player credit links to exactly one team episode and a supporting interval. A team event may have zero named participants. Display unresolved attribution rates by role, team and match.

**Definition of possession won.** Award the individual win to the identifiable player whose supported intervention directly broke opposition control and led to their team's secured possession in the same contest. Record a separate recovery for the first player to secure the ball. If an opponent simply passes to a stationary player, record the collection and assess whether positioning constitutes an interception. If the decisive intervention is unclear, record only the supported roles. Display interventions won, recoveries, pressure contributions and their overlap separately. Never sum them as team wins.

**Definition of responsibility.** Record who last touched the ball independently from why the move failed. A playable ball mishandled under little pressure supports a receiver execution error. A pass released into an already covered lane with safer reachable options supports a passer decision error. An otherwise open lane closed by a defender after release supports anticipation. A rushed release with multiple closed outlets may support coordinated pressure or insufficient support. A desperate clearance after a teammate was beaten can be the best available action. Assign joint, opposed or unresolved explanations when alternatives remain plausible. Test both successful and failed versions of the same choice.

**Example output contract.** This is an illustrative scenario, separate from the measured replay.

> Right CB loses the passing lane into midfield as the striker curves the press. The near midfielder moves behind the screen. The CB plays inside, the opponent's CM steps across the lane and a teammate collects. The CM gets the interception and win, the teammate gets the recovery and the striker gets a pressure contribution. Review whether the CB had a viable reset or the midfielder could have supported earlier. The evidence does not establish individual fault yet.

For every named assertion store the actor, timestamp, club, source observations, confidence in the track, confidence in the action and confidence in the explanation separately. Require direct visual support or validated context for the explanation. Do not infer mental intent, communication, controller input, camera scanning or a coach's instructions.

### Two footage-driven regression cases

- ACG PCS vs DP ESPORT, fixture 1653934, [first half](../ACG-DP%20video%20clips/01-first-half.mp4), local 01:04–01:08. A white attack reaches a cluster of blue defenders near the box. Blue emerges with the ball moving away. The [saved sequence ledger](validation/gpu-sequence/lineup-control.json) flags 66.0 s after the original movement check withheld the change. Comparing the surrounding sampled play and 36 consecutive frames from 66.20–67.37 s supports the team outcome. Do not assume the first candidate timestamp is settled control or that the collector made the challenge.
- Same half, local 03:54–03:57, around sample 1414. Players converge near the edge of the six-yard area and the earlier tracker loses the ball. Use the full-resolution interaction crop, another angle if available and subsequent possession to test recovery. A later exit cannot identify the exact touch by itself. These are development windows, not a full-motion match review.

## 8 | Tactical analysis for both clubs

Use overlapping descriptions. A team can be in build-up, under a high press and preparing a switch simultaneously. Infer phase from control, line heights, ball zone, forward speed, team distribution, opponent organization and time since restart or turnover. Smooth only where evidence remains continuous. Keep ambiguous intervals. Compare a transparent state machine with a lightweight sequence classifier on labelled phase transitions.

| Phase | Team and unit measurements | Individual evidence |
|---|---|---|
| GK distribution and first build-up | First-line numbers, outlets against pressers, pivot access, short vs direct, clean exits and second-ball structure | GK decision and execution, CB separation, pivot visibility, CM support, striker contest and next receiver |
| Progression | Passing network by phase, bypassed lines, third-player links, carries, switches, entries between lines and recycling under pressure | Pre-reception separation, turn or bounce, pressure escape, progressive option taken or declined |
| Final third | Entry lane, isolation, overload, pins, box occupation, cutback and cross targets, shot chain, rebound cover | Near/far run timing, patience at penalty spot, keeper displacement, pass into space, finish and second action |
| Defensive shape | Functional high, middle or low block, line spacing, width, compactness, depth, weak-side exposure and box protection | Screening, runner tracking, handovers, central protection, step and cover, back-post responsibility |
| Pressing | Trigger opportunities, press height, acceleration, angle, support, exits denied, escapes, regains and threat conceded | Initiator, second presser, outlet denied, delay, recovery after being beaten and line behind |
| Attacking transition | Starting zone, time and actions to forward progress, numerical balance, available runners, box entry or retention | First secure touch, outlet choice, early run, carry vs release, cover retained |
| Defensive transition | Rest defence at loss, central protection, numbers against runners, counterpress vs retreat, time to reset and next threat | Original exposure, immediate pressure, recovery route, emergency delay and cover |
| Dead balls | Restart type, repeated deliveries, blockers, marking, first contact, second ball, counter exposure | Starting assignment, movement, duel, clearance and follow-up |
| Goalkeeper | Distribution under pressure, claim opportunities, sweeping, position at release, rebounds and defensive line relationship | Starting depth, commitment time, save direction, outlet choice and uncertainty in shot visibility |

**Team shape.** Learn recurring functional shapes from player positions relative to ball, teammates and opponents. Fit role templates over intervals with assignment penalties for unnecessary switches. Use the lobby formation as a prior. Exclude the GK from outfield lines only where identified. Report shape by phase and game state, with change points and uncertainty. Require observed relevant players for each measurement. Eight players on each side alone cannot establish that the back post was empty. Calculate rest defence symmetrically at loss and during sustained attacks, including numerical balance, staggering and central access. Test the local four-behind convention against outcomes rather than encoding it as a universal grade.

**Pressing.** Enumerate trigger opportunities even when nobody presses. Start with short GK distribution, return pass, poor touch, touchline reception, isolated pivot and a receiver constrained facing their own goal. Measure the potential presser's time to intervene, closing speed, approach arc, open lanes before and after, cover behind, teammate arrival and opponent response. A nearby player may be screening without pressing. Group coordinated actions into one press. Report attempts per trigger, forced resets, long releases, traps, regain locations, broken presses and resulting threat separately. Test 2, 3 and 5 source-second counterpress windows. Publish PPDA only after pass and defensive-action recall pass and the zone definition is fixed.

**Mechanics.** Separate observable first-touch direction and distance, touches before release, time under pressure, pass trajectory, carry direction, change of pace, shielding, challenge timing, aerial contact, shot and rebound from inferred inputs. Require arrival and release at adequate cadence for first-time play. Require height evidence for aerial categories. Count a visible HUD activation only as that activation. Avoid claiming exact buttons, attributes or PlayStyles from a movement alone.

### Pattern discovery with negative examples

Seed tests from [movement and spacing](../04_11v11_profile/03_MOVEMENT_SPACING_AND_BEHAVIOR.md), [formation research](../04_11v11_profile/02_FORMATIONS_AND_TACTICAL_META.md), [tier comparisons](../04_11v11_profile/05_TIER_COMPARISON_EP_VS_ELITE.md), [pattern catalogue](../06_data/structured/tactical_patterns.json) and [VOD studies](../05_vod_studies/README.md). Treat each claim as a testable hypothesis and verify the referenced match, patch and passage before using it as truth.

- Against a 3-5-2 track access to **both** pivots. Check whether a striker screens one, a CM can jump to the other, and which route opens behind that CM. Compare escapes when the second pivot remains free.
- In a 3-1-4-2 test paired striker movements, a WM running behind when space opens, outside CB stepping, near CM support, far-side protection and the DM's ability to cover. Track what the opponent does in response.
- Detect up-back-through by distinct endpoints, a checking player, a layoff and progression past a line. Count failed layoffs and occasions when the third player was unavailable.
- At a wide release track central pinning, the weak-side WM's run, far defender recovery, keeper movement and near-post versus cutback coverage. Compare crosses with the same opening where the attack recycled.
- For repeated losses identify the route into the turnover as well as the final action. Normalize by attempts in the same corridor against comparable pressure. Separate a recurring tactical vulnerability from one player's isolated mistake.

Encode sequences as role, zone, movement, pressure and outcome tokens. Retrieve similar sequences with time-tolerant matching, then cluster trajectories relative to ball and attack direction. Preserve actual side for asymmetry analysis. Discover frequent patterns on training fixtures and test on later fixtures. Compare against matched opportunities with the same shape, opponent pressure and score. Deduplicate overlapping windows, control for multiple comparisons, report support across distinct opponents and show failures alongside successes.


## 9 | Continuous reconstruction without flicker

**Delivery contract.** Generate a continuous match clock with 22 participant slots plus the ball. Store a state for every slot at every 1/30 source second of play, including exact integer seconds. Use original timestamps for measurements and action timing. Also expose a 1 Hz export and a continuous interpolated renderer. At 900 seconds this is about 621,000 object states. Store as compact typed arrays or spline segments with exceptions, separate from observations. An absent, sent-off, substituted or unidentifiable participant has an explicit state. No fabricated extra players. No single-frame dropouts, jumping nameplates or unmarked extrapolation.

### Solve the whole trajectory before displaying it

1. **Collect observations independently.** Read the small radar crop at native cadence where feasible. Detect camera bodies at the affordable baseline rate, track between detections using local motion compensated for camera pan and zoom, and preserve native-rate ball crops around contacts. Benchmark the cost of each stream. Fuse repeated identical observations once.
2. **Associate before smoothing.** Match stable symbols, team, probable motion and camera projections across frames. During crossings retain multiple path hypotheses and resolve them using later separation. Optimize a one-to-one assignment over the full uninterrupted segment. Penalize identity switches and acceleration spikes. A radar dot briefly vanishing under a ball icon is an occlusion, not a new person.
3. **Filter measurement noise.** Estimate per-source variance from held-out residuals. Use robust outlier rejection and a forward motion filter followed by a backward smoother using future observations. Test a constant-velocity baseline against switching stationary, turning, running and sprinting models. Preserve sharp turns at supported times. Calibrate speed limits from high-quality FC tracks, separately for keeper movement.
4. **Fill short gaps.** Between consistent same-identity anchors use a velocity-constrained cubic Hermite path or the smoother's conditional mean. Bound overshoot, acceleration and pitch limits. Prefer near-linear movement when endpoint velocities are unreliable. Include measurement variance, gap length and competing paths in positional uncertainty. Start testing player gaps of 0.25, 0.5, 1, 2 and 4 seconds. Select the longest trusted horizon separately by camera, movement and crowding.
5. **Recover long gaps.** Revisit the raw camera and radar, including faded dots, neighbouring frames and the alternate broadcast. Fit several plausible routes conditioned on last and next verified positions and local team motion. Use formation only as a weak prior. If routes disagree materially, show a shaded reachable region or dashed estimated route with uncertainty. Never move a player back into their nominal role just to complete a shape. If no bounds exist, preserve unknown state.
6. **Solve the ball separately.** Segment by contact, travel, rolling, bouncing, potential aerial path, save, deflection and dead ball. Use a possession-relative offset only during verified control. Fit piecewise paths with change points at contacts and alternative paths through occlusions. Test gaps of 1, 2, 4, 8 and 15 native frames at each cadence. Never spline straight through a tackle, bounce, shot or keeper catch. Reinspect full cadence at reversals. Without adequate height evidence retain a 2D estimate and unknown height.
7. **Respect discontinuities.** A camera cut during uninterrupted live play can be bridged on the pitch if the clock, identity and motion constraints agree. A replay, missing source interval, teleport at restart, substitution, disconnected controller or half change ends the trajectory. Restart from fresh anchors. Do not animate across a time jump.
8. **Render stable states.** Precompute the final track before playback, interpolate at display refresh, use confidence hysteresis for labels and smoothly transition visual uncertainty. Preserve the player slot and colour while resolving an occlusion. Show observed, interpolated and unresolved paths distinctly. Keep a raw overlay available for audit. Use the same reconstructed geometry in every view.

Every state contains position or uncertainty region, velocity, covariance, identity probability, source mask, reconstruction method, preceding and following anchor IDs and eligibility flags. Trusted short interpolation may enter movement statistics after passing the gap-specific tests. No inferred point alone can establish a winning touch, pass, missed interception, marking failure or rating penalty. Use the original evidence for disputed events. Missing time always remains in the coverage denominator.

**Acceptance test.** Hide known tracks in realistic blocks, including crossings, fast changes, overlaps, fades, tackles and long balls. Compare reconstructed positions, speed, timing, name switches, impossible jumps, jerk, distance inflation, direction changes and downstream event decisions against withheld observations and independent annotations. Compare linear interpolation, constrained splines and smoothing on identical gaps. Measure p50, p95 and worst cases by duration and scenario. Require zero one-frame disappearing/reappearing markers where compatible anchors exist, zero name swaps in the crossing regression set, zero false bridges over discontinuities and zero invented contacts from interpolation. Review reconstructed and original movement side by side at normal speed and slow motion. A smooth but inaccurate path fails.

## 10 | Automated scouting and ratings

### What gets rated

Build separate player dimensions for decision quality, technical execution, availability and space creation, progression, chance creation and finishing, pressure, defensive prevention, transitions and role discipline. Goalkeepers get distribution, starting position, claims, sweeping, shot prevention and rebound handling. Physical output is descriptive unless the phase and opportunity make it meaningful. Keep match influence separate from long-term ability and tactical fit.

| Role | High-value evidence beyond the event count |
|---|---|
| GK | Starting depth against the through ball, safe outlet under pressure, claim window and rebound destination |
| Central CB | Leadership of the line as observed through movement, cover depth, anticipation, protection when a partner jumps and pass selection |
| Outside CB or fullback | Step timing, channel defence, runner handover, progressive outlet and recovery behind a wide teammate |
| DM | Screening both sides, availability behind the press, protection of a vacated lane, pressure escape and control after a regain |
| CM or CAM | Third-player availability, arrival timing, access between lines, second balls and cover when the partner advances |
| Wide midfielder or winger | Width, timed depth, far-post occupation, choice of delivery, recovery to the weak side and support of the outside CB |
| Striker | Complementary movement, defender displacement, layoff quality, space for a teammate, pressing angle and shot choice |

Score the role actually played in each phase. A player changing role midway gets separate intervals. A CB with no tackles can rate highly for preventing access. A striker with a goal can still have poor movement across other opportunities. No fixed bonus for a winning team, popular formation, official EA rating, total touches or raw running distance.

### How to calculate a defensible grade

1. Define eligible situations before looking at outcomes. Group by role, pitch zone, available support, opponent, score state, phase and patch. Exclude unknown outcomes and situations where the camera cannot support the judgement. Record exclusions.
2. Estimate expected success and risk from earlier fixtures using a regularized baseline. Compare it with a small tree model. Split by fixture and time. Avoid using player name, final result or post-action data as shortcuts. Separate how difficult an action was from whether a better option existed.
3. Compute decision value from expected value of the chosen option relative to feasible alternatives. Compute execution from actual movement or action against its expected quality. Assess off-ball contributions from the space, options and protection they changed. Measure realized team impact separately. Never charge the same loss again as an independent penalty for the resulting shot and goal.
4. Aggregate once per opportunity, with uncertainty weights and caps per possession. Keep volume, efficiency and reliability separate. A 20-frame press is one effort. Estimate role-relative dimensions with partial pooling toward comparable players when evidence is sparse. Missing dimensions stay unavailable and do not silently become average or zero.
5. Build an independent scout benchmark. Review original continuous passages with sufficient lead-in and aftermath, then full matches for holistic grades. Blind reviewers to the model's output, EA rating and aggregate stats. Ask for paired player comparisons by role, reasons, uncertainty and counterexamples. Double-review disputed cases. If reviewers disagree systematically, refine the definition before training.
6. Learn constrained role weights from adjudicated comparisons. Compare a stats-only baseline, an event model, a model with positioning and a model including opportunity and decision context. Require the richer model to outperform simpler models on new matches and clubs. Investigate disagreements case by case. Freeze and version the scale before publication.
7. Display dimension scores, an optional calibrated 1–10 match grade, confidence interval, role benchmark, named coverage and the strongest supporting and contradicting episodes. Withhold the overall grade if the essential role dimensions lack coverage, if plausible alternative tracks change it materially or if uncertainty is too large. A partial scouting report is still useful.

**Player profile.** Aggregate by stable user ID, role, period and patch. Show typical behaviour, variation, matchup dependence, recent changes, examples and reliability. Separate how often a player had an opportunity from how often they took it. Compare like roles and adjust for club style, opposition and score. Do not infer permanent ability from a handful of appearances.

**Club profile.** Aggregate by club, lineup core, shape, opponent and game state. Identify buildup routes, pressing triggers, vulnerable exits, recurring combinations, rest-defence habits, change after taking the lead, set pieces and counters that have actually worked against them. Hold back recommendations unsupported by comparable fixtures. Produce opponent previews with trigger, likely response, evidence, plausible counter and risks. Show how much of the pattern survives lineup changes.

## 11 | Research, training and evaluation

### Research decisions

- [FIFA Training Centre's analysis of US build-up against New Zealand](https://www.fifatrainingcentre.com/en/game/tournaments/olympic-football-tournament/2024/men/usa-methodical-build-up.php) provides a model for studying a buildup mechanism in the context of the opposing press. Transfer the scouting question to 11v11. Fit distances and timings on FC footage.
- [StatsBomb's counterpress study](https://blogarchive.statsbomb.com/articles/soccer/how-statsbomb-data-helps-measure-counter-pressing/) motivates measuring pressure after loss separately from recovery. Compare multiple timing windows against actual Clubs play.
- [Space and Control in Soccer](https://pmc.ncbi.nlm.nih.gov/articles/PMC8322620/) informs the distinction between controlling space and possessing the ball. Test estimates of space created against observed defender response and independent scout judgements.
- [TrackNet](https://arxiv.org/abs/1907.03698) motivates the multi-frame heatmap experiment for a small fast ball. Train and validate on FC video. Published results on other sports provide no estimate of Studio accuracy.

### Dataset and labelling

Start with 30 development fixtures across tracked leagues, including both halves, multiple viewpoints, different cameras, radar types, kits, bitrate, overlays and patches. Fully annotate six, then targeted and randomly chosen intervals from the remainder. Begin with about 3,000 diverse geometry frames plus consecutive high-rate contact windows. Add an untouched set of at least 20 additional matches, aiming for two per league. Expand until confidence bounds support each claim. Retain all views, reuploads, halves and clips of one match in one split. Reserve unseen clubs, broadcasters and future patches.

Use continuous original motion at normal speed for context, slow motion and consecutive frames for contact order, and other views for disputed identities. Label both successful and missed opportunities. Annotate quiet passages and unknown states. Double-label at least 20% of evaluation sequences and all disputed responsibility cases. Do not score against model-generated labels or VPG totals as truth. Use disagreement, difficult conditions and random high-confidence cases to select further training examples. Store labels and links, avoid retaining temporary source footage.

### Independent release criteria

These are proposed targets. Report confidence intervals clustered by fixture, failure rates by league, source type and patch, and coverage of all eligible actions. Evaluate automatic analysis before manual corrections. Tune only on development data.

| Capability | Initial target on unseen fixtures |
|---|---|
| Reconstruction | Player median ≤1.5 m, p95 ≤4 m against independent reference. Eight observed per side in ≥75% of live time. Publish observed and reconstructed coverage separately. |
| Identity | ≥99% precision for published named actions and ≥80% recall of independently nameable actions. Report switches per player-minute and longest uncertain interval. |
| Ball | ≥90% visible-ball recall within one annotated diameter with ≥95% precision. Test false positives while hidden and contact timing separately. |
| Regains | ≥95% team precision and ≥85% recall within one source second. Mean absolute named win-count error ≤1 per fully observed player-match. Score decisive winner and collector independently. |
| Passes and carries | ≥90% precision and ≥85% recall per released class. Evaluate correct direction, receiver, completion and boundaries separately. |
| Pressing and runs | ≥90% precision and ≥80% recall of clearly observable episodes per published family. Check start time, actor, opportunity and effect separately. |
| Attribution | Require ≥95% agreement with independently adjudicated clear cases for each released loss explanation, plus identity gate. Report abstentions and unresolved cases. Never publish speculative blame. |
| Tactical phases | Target macro F1 ≥0.85 and compare boundaries with human disagreement. Validate each formation and phase separately. |
| Scouting grades | Beat stats-only and event-only comparators on held-out pairwise scout choices with a positive lower confidence bound. Check agreement against human consistency, bias by role, stability and interval calibration. |
| Operations | No duplicated events, cross-fixture leakage, lost checkpoints, double publication or material impact while gaming. Average ≤120 s per playable fixture on a representative peak mix. |

Use one-to-one temporal event matching, actor-aware precision and recall, opportunity coverage, fragmentation, positional error by gap length, calibration curves and match-level count error. Add mirrored-side, name permutation, cut insertion, downsampling and missing-camera tests. Replay the same observations through each model version. A change that improves smoothness while worsening contact accuracy fails. Require metric-specific approval from benchmark evidence. Automatic publishing then needs no per-match human approval where the validated source conditions and confidence gates hold.


## 12 | Local performance and operation

The historical peak was 188 fixtures in a day. Eight available hours gives 153 seconds per fixture if all have playable recordings. At the single measured 147.2 seconds this would consume 7.69 hours before retries. A 120-second mean would use 6.27 hours. The benchmark does not establish either throughput across leagues. Measure queue delay, network, CPU, GPU, fallback, second views, retries and export separately and together.

| Proposed average budget | Seconds | Experiment |
|---|---:|---|
| Source access, decode and alignment | 25 | One sequential decode, bounded ring buffer, reuse the existing source manifest and overlap IO |
| Radar, lobby and geometry | 15 | Crop before processing, reuse HUD alignment, vectorize marker tracking |
| Camera and temporal ball models | 40 | Persistent GPU worker, mixed precision against FP32 reference, batched crops and native-rate recovery |
| Association, interpolation and possession | 15 | Sparse candidate pairs, array-based filters, offline backward pass and interval indexes |
| Tactical opportunities and grades | 15 | Shared spatial graph, cached reachable regions, dense evaluation only for consequential windows |
| Persistence and reports | 10 | Compact columnar trajectories, indexed events, incremental aggregation and template reports |

These are allocation targets for measured critical-path time. Profile before optimizing. Benchmark batches 4, 8 and 16 on the RTX 4070 Ti 12 GB with the existing four Torch and two OpenCV threads as the reference. Capture total VRAM, CPU, RAM, thermal behaviour, p50, p95 and worst-case wall time. Compare accelerated inference only on the same locked examples. Fall back to smaller batches on memory pressure. Keep the existing game guard, pause safely and resume from validated checkpoints.

**Spend compute where it changes an answer.** Use a cheap first pass on every match, then prioritize uncertain events by likely effect on attribution, tactical conclusions and grades. Retain a random verification budget to detect silent misses. Test a heavier local teacher on uncertain clips and distill into the small worker only with reviewed labels. If a second view supplies the opposite lineup or resolves the ball, process those intervals first. If the high-quality path exceeds the budget, queue refinement and expose partial coverage. Never lower evidence thresholds to empty the queue.

**Storage and replay.** Keep SQLite for manifests, job leases, participants, events, metric versions and indexes. Store immutable per-view observations and compressed per-period arrays in run folders. Key caches by source, offsets, model hashes, settings and relevant code versions. Checkpoint per chunk with overlap, deduplicate boundary episodes and publish revisions atomically. Recompute from the earliest changed dependency after a correction. Changes to report wording never trigger fresh inference. Store original links and timestamps. Release temporary media after processing and verify removal.

**Failure containment.** Version each metric and its dependencies. If the HUD changes or a detector drifts, disable affected claims for that source family, continue supported analysis and reprocess from cached evidence after calibration. Compare shadow output with the last released version before switching. Roll back by selecting the prior immutable revision. Keep provisional estimates out of official stats and long-term rankings.

## 13 | Delivery order

Each phase ends in a runnable benchmark, a versioned report and a decision to promote, revise or withhold. Durations depend on labels and measured errors. Time the first two full annotations before setting a calendar commitment.

| Order | Implementation | Exit demonstration |
|---|---|---|
| Research | Check original Clubs footage, role and camera constraints, unselected controls and counterexamples before each model family. | Document hypotheses, failure cases and the permitted scope of each experiment in the calibration report. |
| 0 | Freeze current results and curate independent fixtures. Verify the in-progress profile grouping, first-touch regression, mirrored team calculations and interrupted queue recovery. | Reproducible baseline, failure inventory, no profile per anonymous fragment |
| 1 | Introduce the timebase, per-player ledger, source masks, annotation format and synchronized replay. | Trace any second or participant to original evidence and gaps |
| 2 | Implement native radar observation, lineup association, bidirectional tracking, interpolation and multi-view alignment. | Withheld trajectory benchmark including cuts, flicker, crossings, hidden IDs and both halves |
| 3 | Train and compare temporal ball models, high-rate contact crops and control decoding. | Blind ball, touch-order and control tests, including missed actions found independently |
| 4 | Build the possession investigation ledger, passes, carries, duels, shots, exits and restarts. | Every transition reconciled, winners and loss reasons tested independently, unsupported roles left open |
| 5 | Add both teams' phases, spatial graphs, pressing, runs, off-ball opportunities, keeper and set-piece analysis. | Source-linked positive and negative examples with role-specific coverage |
| 6 | Add decision alternatives, recurring patterns, club tendencies and profile aggregation. | Reproduce and challenge each claim against comparable matches and counterexamples |
| 7 | Calibrate ratings against blinded scouts and test against simpler baselines. | Release validated dimensions independently, withhold weak grades |
| 8 | Shadow-run all league types, stress peak bursts, test resume and game guard, measure real storage and speed. | Automatic promotion for validated metrics, rollback tested, every fixture has a disposition |

**First experiment to run.** On identical ACG and Siege windows plus new development sources, compare the existing six-Hz pipeline, higher-rate radar with offline smoothing, adaptive ball crops, and the combined pipeline. Include random unflagged sequences, not only known failures. Measure named trajectory continuity, ball recall, team changes, decisive actor accuracy, exact release timing and total wall time. Use those results to decide whether the next engineering investment belongs in marker association, ball localization or control decoding. Keep the held-out league evaluation sealed.

