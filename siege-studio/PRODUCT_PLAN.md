# Siege Studio
## 01 · Product direction

**A private scouting department for competitive FC 11v11.** Choose the leagues once. Studio keeps up with the matches, reconstructs the play, builds a memory of players and clubs, and brings the most useful decisions to the coach. Every conclusion opens at the moment that supports it.

**Product specification · 12 December 2026 · Proposed design.** This is the master plan for the Windows app. It governs priorities and user experience. The [system plan](TECHNICAL_PLAN.md), [analysis specification](ANALYSIS_ENGINE_PLAN.md) and [Clubs calibration report](CLUBS_CALIBRATION.md) supply the technical detail. The [implementation record](IMPLEMENTATION.md) and validation files describe earlier builds. Features below are planned unless explicitly identified as observed.

### What the manager should be able to do

1. **Prepare the next match.** Understand the opponent's likely lineup, where their first line can be broken, how they adapt and what to do if they change shape. Take a short, evidence-backed plan into the lobby.
2. **Understand the last match.** Trace a goal or loss back to the earliest avoidable problem. Recognize the player who protected the team, even when they never touched the ball.
3. **Recruit for a job.** Find someone who can perform a particular responsibility alongside the current squad. Compare the candidates in similar situations. Decide what to test at trial.
4. **Develop the team.** Turn recurring findings into a small number of coaching objectives. Recognize improvement in comparable situations across later matches.
5. **Explore the competition.** Discover emerging players, changes in the meta and tactical ideas that work against similar opposition. Inspect contrary examples before adopting them.

The default experience assumes one coach, a local PC, Siege as the initial managed club and multiple tracked competitions. Allow changing the managed club without losing the underlying match library. No paid inference, required hosted account or dependency on a continuously available language model. The user owns the choices, notes, corrections and source library.

### Product principles

- Automate routine watching. Human review is available for learning, high-impact ambiguity and corrections. A match can finish with useful partial results without anyone pressing Approve.
- Make the player timeline the unit of analysis and the football decision the unit of presentation. A raw track, a VPG player and a scouting judgement are different records.
- Use competitive Clubs footage to establish what is realistic. Formations and declared positions suggest questions. Observed behaviour answers them.
- Make coverage a property of each conclusion. A clear team trend can coexist with uncertain individual attribution in one match.
- Preserve the quality of quiet play. Evaluate availability, discipline, pressure, movement and prevention even when the outcome is unremarkable.
- Prefer a short useful brief over a compulsory dashboard tour. Power users can always reach the observations, uncertainties and definitions.

**Success test.** On a normal match night a coach opens Studio, learns what changed, watches the decisive examples, makes a team or recruitment decision and can revisit whether that decision worked. The coach never has to operate a model or maintain the processing queue.

## 02 · Starting point and gaps

### What exists

The [desktop](ui/app.slint) already has Squad, Scouting, Rankings, Competitions, Clubs, Match Room and Model Lab. [Rust callbacks](src/main.rs) support comparison, two league tables, a shortlist, squad depth, formation changes, manual VOD analysis, tactical overlays, arrows and queue controls. Keep the useful interactions and the existing graphite and green visual language. Move from separate tabs toward shared records and saved context.

A read-only check of the distribution SQLite database on 12 December found ten full-VOD leagues, 3,554 eligible fixtures, 2,908 with no player-match rows and 313 passing the strict 22-player join. The remaining 333 have some records but fail at least one check. The queue also has 3,554 queued entries. Equal counts require an ID reconciliation. Only one match-window row is present. Neither queue size nor that row count establishes the availability of public footage. Reproduce the inventory with the eligibility query in [baseline.py](../siege_ai_v2/baseline.py).

A [development replay](validation/radar-worker.json) took 147.2 seconds for 900 seconds of source. The [resume test](validation/radar-resume.json) restored 240 samples, then finished in 163.2 seconds after restart. On this fixture, 77.7% of live samples contained eight or more players on both sides, ball coverage was 37.3% and nine players had candidate links. The [22 timeline records](validation/clubs-evidence.json) explicitly include unknown time. The [smooth replay](validation/clubs-motion.html) is a display experiment. None of these measurements validate 22 individual grades or league-wide throughput.

### Product decisions resulting from the audit

| Gap or failure | Decision | How to prove the fix |
|---|---|---|
| A fixture enters the queue before it has usable participant records | Reconcile lineups independently of VOD work. Retry missing submissions and relink stored evidence when records arrive. | Compare eligible fixture IDs with dispositions and roster states nightly. No silent omissions. |
| A renamed player can lose a shortlist entry | Migrate username-based references to stable VPG user IDs with historical aliases and unresolved rows. | Rename and transfer a player in a test copy. Notes, squad plans and history follow the correct person. |
| Processing depends on an open desktop | Keep that default. Offer an explicit tray mode with one worker owner, visible status and a real Quit command. | Closing, sleeping, waking and restarting never duplicate a job. |
| Sampled HUD evidence is easier to recover than ball contacts | Give ball and control reconstruction priority over new headline metrics. | Hold out games and count missed passes, false contacts and controller switches. |
| A smooth estimate can look like evidence | Distinguish observed, estimated and unknown intervals in both native and standalone viewers. | Switching smoothing on or off leaves the ledger, grades and event counts identical. |
| Scouting ratings can reward team prestige or incomplete submissions | Keep the current VPG Index separate. Introduce independently validated role assessments and disclose sample bias. | Compare the new method against existing stats on unseen players and clubs. |
| Two viewers and several outputs can disagree | Use one versioned event and timeline contract. Native and standalone reports read the same revision. | Open one event from a table, dossier, queue and export. All land on the same passage. |
| Some shape figures are home-only and missing evidence can yield default numbers | Rebuild derived metrics symmetrically with explicit denominators and nullable values. | Mirror the teams and coordinates. Values switch sides, unsupported fields stay empty. |
| High-level conclusions can outlive a correction or a patch | Track dependency versions and publish revisions atomically. Label stale views until recomputation. | Correct one actor and verify every dependent summary changes exactly once. |
| Setup currently depends on sibling files and a working Python environment | Ship a versioned local runtime and a preflight check for GPU, codecs, paths, models, storage and offline readiness. | Test a clean Windows install, upgrade, repair and rollback without the development checkout. |

## 03 · The desktop experience

### Navigation

Use six destinations in the main navigation. A global search field, current club, season and background status remain accessible everywhere. Treat players, clubs, fixtures and saved investigations as objects that can be opened from any destination.

| Destination | First view | Main actions |
|---|---|---|
| **Today** | Next fixture, latest analysis and changes that matter | Prepare, review, resume an investigation |
| **Matches** | Fixture library and Match Room | Open replay, import footage, filter events, create a playlist |
| **Scouting** | Role searches, watchlists and comparisons | Discover, inspect, shortlist, trial |
| **Clubs** | Managed club, opponents and tactical profiles | Analyse, compare, prepare a match plan |
| **Squad** | Formation, roles, depth and development | Change a plan, test a pairing, fill a need |
| **Competitions** | Tables, fixtures, rankings, trends and coverage | Track, benchmark, compare leagues |

Rankings stays directly reachable from Scouting and Competitions through the same saved table. Model Lab moves to **Settings / Analysis diagnostics**. The queue becomes an expandable **Activity** panel. Diagnostics and raw errors remain available without taking up football workspace.

**Global interaction rules**

- Search by current or historical name, stable ID, fixture, club, saved search, action or tactical tag. Show team and season to disambiguate. Provide recent items, pinned views, keyboard navigation and a command palette.
- Preserve table sort, filter, scroll, selected player, camera, replay position and comparison side when moving between views. Back returns to the exact prior state.
- A number opens its definition, numerator, denominator, eligible minutes, source and contributing passages. A recommendation opens its examples and strongest counterexample. A blank explains the missing input.
- Offer an optional plain-language question box. Translate only supported questions into typed filters, show the query and scope before answering, and link the result rows. Unsupported questions open a relevant investigation without inventing an answer.
- When a job finishes, update the list immediately. Keep an open evaluation on its original revision until the user chooses the newer one. Show which figures changed.
- Preserve the existing compact desktop table, position badge, pitch and drag interaction styles. Use green for selection and positive status, amber for review, blue for estimates and muted text for unavailable data. Pair colour with icons, line styles and words. Avoid using red to imply culpability.

### Layout and accessibility

Design for 1440 × 900 logical pixels, validate 1280 × 720 through ultrawide and Windows scaling up to 200%. Use a collapsible navigation rail, a flexible main view and an optional evidence pane. On narrow windows the pane replaces the main view with a back path. Allow Match Room to fill a second monitor. Virtualize long lists, persist column layouts and keep player names and sample sizes pinned during horizontal scrolling.

Support keyboard-only navigation, visible focus, contrast and reduced motion. Provide alternatives to dragging a player and to interpreting a heatmap. Space toggles playback, arrows step the timeline, brackets mark a passage and Escape closes the current overlay. Disable shortcuts in text inputs. Explain each shortcut in the relevant control.

## 04 · Today and the match-night loop

### First launch

1. Detect the existing database and saved plans. Show a migration preview and create a recoverable backup before changing schema. Never discard historical notes or user-authored selections.
2. Select the managed club, competitions and seasons. Preserve existing tracked leagues. Explain the difference between results, lineups, available footage and supported personal analysis.
3. Run a local hardware and storage check. Recommend Balanced for the RTX 4070 Ti. Show the estimated nightly queue, actual last benchmark and the option to pause while playing.
4. Start metadata sync before the first VOD finishes. The coach can immediately browse fixtures, select players and create a squad. Show a real example when one becomes available.
5. Offer optional tray processing, source retention and notifications separately. Avoid forcing an account or external connection for local files.

### Returning home

The top of Today answers **Who do we play next, what changed, and what needs attention?** The top item is the next fixture with kickoff in local time, opponent, preparation status and one action. If there is no upcoming fixture, show the latest match review or a saved recruitment need. Beneath it show three short lists.

- **Since your last visit** surfaces a changed tendency, newly available participant evidence, a correction affecting a decision or a watchlist update. Group by decision and suppress repeated low-value notices.
- **Our last match** offers a two-minute review playlist, key tactical change, unresolved moment and a direct link to the full match. Show both positives and fixes.
- **Work in progress** restores pinned player comparisons, squad alternatives, trial questions and coaching objectives.

### The preparation cycle

| When | Automatic work | Coach receives |
|---|---|---|
| Upcoming fixture discovered | Match opponent by stable club ID, collect comparable matches available before kickoff and identify roster uncertainty | Initial opponent file with coverage |
| New opponent footage arrives | Re-evaluate pattern support and compare against the existing brief | A concise change list and updated passages |
| Before the match | Freeze a time-stamped plan with one fallback and role instructions | One-page briefing and optional short playlist |
| During play | Pause heavy GPU work while FC is active. Continue lightweight metadata work only within the configured budget. | Quiet mode, no gameplay overlays or interruptions |
| Result and footage arrive | Confirm fixture, reconstruct both halves, compare predicted situations to observed opportunities | Post-match review with evidence for and against the preparation |
| Later fixtures | Track recurrence and compare like situations | Evidence of improvement, regression or insufficient comparable play |

This cycle distinguishes timely results and queue updates from completed video analysis. A live score does not imply a live scouting judgement. A rescheduled or cancelled fixture invalidates preparation reminders and preserves the previous plan as history.


## 05 · Matches and Match Room

### One fixture, many sources

The library is searchable by competition, season, team, opponent, date, formation, player, action, score state, source quality and analysis status. Show one row per fixture with both halves, source count, lineup status and the latest usable report. Alternate POVs and revised analyses live beneath it. Never show three recordings as three matches.

**Manual work is first-class.** Open a local file, multiple half files or an authorized public VOD link. Propose matching fixtures using teams, date, clock and score. Allow custom scrims with private participants. Let the coach trim periods, align a second feed, correct kits, enter a known appearance or select a specific research question. Original files remain untouched. Unbound footage stays in a private collection until explicitly linked. Automatic and manual work use identical analysis and evidence formats.

### Match Room layout

| Area | Default | Advanced |
|---|---|---|
| Header | Teams, score, period, game clock, source time and usable coverage | Source selector, revision history, alignment and calibration |
| Centre | Synchronized original footage where available and a top-down pitch | Multi-angle comparison, full pitch, single player follow or side-by-side passage comparison |
| Timeline | Possessions, goals, changes, shots, selected player's participation and gaps | Presses, runs, team shape, camera cuts, substitutions or disconnect evidence, confidence and corrections |
| Evidence pane | What happened, participants, why it matters and what remains uncertain | Raw observations, alternative explanations, rule version, related examples and correction controls |
| Footer | Playback, frame step, speed, mark in/out, bookmark and save | Draw paths, freeze before a decision, export an evidence set, switch observed and smoothed paths |

Start in a usable summary showing the story of each half, turning points and the most reliable findings. Open directly at the selected event when arriving from another view. If the VOD is unavailable, the reconstructed pitch, source references and retained annotations still work. Label the missing original clearly.

Offer overlays in small named groups. **Shape** shows lines and units. **Movement** shows paths, speed changes and player relationships. **Options** shows potential receivers and uncertain passing corridors. **Pressure** shows approach and covered outlets. **Transition** shows the structure before and after the turnover. Enable one main layer by default. Keep inferred arrows and reconstructed estimates visually distinct from observed travel and manual drawings.

### Possession investigation

Every candidate transition gets a stable case, including unresolved cases. Open at the earliest relevant buildup, show the loss at normal speed, then the aftermath. The default sequence contains the following steps.

1. **Before.** Who had controlled possession, what options were available, who offered support, who removed access and what earlier decision created the situation?
2. **Disruption.** Identify the release, challenge, touch order or deflection. Classify pass error, reception error, pressure, tackle, interception, denial, aerial contest, loose ball, clearance or unknown. A team gaining territory does not demonstrate control.
3. **Recovery.** Distinguish the decisive intervention from first secured control. Store the last controller, possibly responsible contributors, presser, lane blocker, challenger, winner, collector and covering players independently. Allow joint credit and unknown responsibility.
4. **Consequence.** Record retention, reset, progression, immediate loss, entry or shot at supported horizons. A clearance under pressure may be a good decision despite possession changing.
5. **Recurrence.** Search for the same trigger, lane and role relationships, including successful escapes. Report comparable opportunities and distinct opponents before calling something a weakness.

One team gain pairs with one opponent loss within the same contest. A same-team rebound, unconfirmed ricochet or restart does not create an extra open-play regain. Never sum recoveries, interceptions and pressure contributions as separate team wins.

**Illustrative case.** A right CB receives a return pass. The striker curves across the pivot lane. The near CM checks too late. An opposing midfielder steps into the pass and another player secures it. The midfielder may deserve the interception, the teammate the recovery and the striker pressure credit. Freeze before release to assess the CB's alternatives. If the far side is missing, leave the claim that a better switch existed open. The emergency defender does not inherit the original error.

### Coaching and review tools

- **Freeze before release.** Hide the outcome, inspect available options and save a judgement. Reveal what followed and compare the engine's explanation. Use this mode for blind evaluation and player coaching.
- **Find similar situations.** Select an action, player role, ball zone or drawn path. Return comparable passages with the same trigger, a different response and a different outcome. Mirror sources for comparison while retaining the original side.
- **One-click evidence sets.** Save a moment with context, original VOD time, pitch state, annotations and revision. Assemble by theme, person or opponent. Include positive examples and counterexamples.
- **Correct at the source.** Mark wrong fixture, wrong identity interval, missing contact, incorrect outcome, cut, disputed responsibility or unclear. Preview affected reports and apply to one interval by default. Store the original result, correction and reason. Undo and reapply without silently retraining models.

## 06 · The player record and automated eye test

### A complete timeline even when observation is incomplete

Every fixture participant has a record from entry to exit. Store live intervals for observed identity, candidate identity, anonymous track, uncertain position, missing source and unavailable phase. Preserve raw timestamps and references to interpolated display paths. A missing actor may support an anonymous team event. A roster position never transfers credit to an unseen player.

For every reliable interval retain functional role, nearby partners and opponents, relative line, phase, score, movement, ball relationship, hazard and opportunity. Split when the player changes job, pressure changes, a teammate steps, the ball switches or control changes. Record staying in place where it preserves a useful position. Every interval remains accessible even if no highlight is generated.

### Player dossier

| View | What the coach sees |
|---|---|
| Overview | Current and historical clubs, functional roles, strongest repeatable tendencies, limitations, latest form and why the sample is reliable or weak |
| Match log | Every appearance, lineup position, actual role intervals, source and named coverage, match assessment and direct replay links |
| With the ball | Receiving, first touch, release timing, pass choices, progression, pressure escapes, carrying, finishing and errors by opportunity |
| Without the ball | Support windows, unused runs, decoys, occupation, width, tracking, screens, cover, reaction after changes and periods of disciplined holding |
| Tactical fit | Behaviour with different partners, formations, opposition press and score. Separate proven roles from projections. |
| Development | Changes over time, saved trial questions, recurring risks, coaching objectives and follow-up evidence |
| Sources | Official VPG fields, footage estimates, corrections, uncertainties, model versions and excluded matches |

**Role-specific interpretation**

| Job | Evidence that can change the evaluation |
|---|---|
| Human goalkeeper | Starting position relative to release, line movement, claim window, lateral commitment, rebound destination, distribution against pressure |
| Central CB | Protection when partners step out, depth, anticipation, line coherence, delay and release choices |
| Outside CB or fullback | Step timing, channel protection, handovers, recovery behind the wide player and outlet quality |
| Single or double pivot | Access in buildup, central screening, support behind an attack, coordination with the other pivot, response when a teammate vacates space |
| CM or CAM | Third-player availability, pressure escape, timed arrivals, second balls and cover behind the partner |
| Wide midfielder or winger | Holding width, timely depth when space opens, weak-side arrival, delivery selection and far-side recovery |
| Striker | Complementary runs, checking and pinning, space created for another player, layoff quality, press angle and shot choice |

### Ratings and uncertainty

Keep four separate readings. The VPG record displays submitted figures. The **VPG Index** keeps the existing structured-data method and formula version. The **match assessment** evaluates observed decisions and execution by role. **Squad fit** answers how well a player may cover a particular responsibility alongside specific teammates. Do not mix the existing index, EA grade or team prestige into the independent eye test.

1. Define the opportunity before seeing the outcome. Use only information available at the time to estimate realistic options. Treat play after the decision as execution and consequence evidence.
2. Compare like situations by functional role, support, pressure, phase, patch, opponent and score. Calibrate available actions and interception windows using 11v11 passages. Avoid claiming knowledge of intention, private controller inputs or voice communication.
3. Score decision, execution, off-ball contribution, defensive prevention and tactical protection separately. Hold volume and difficulty apart from effectiveness. Cap repeated contributions within one episode. Avoid charging one mistake again for the later shot and goal.
4. Learn role weights from adjudicated, blinded comparisons. Test against a stats-only baseline and an event-only baseline on unseen fixtures and clubs. Investigate discrepancies, especially quiet defenders, goalkeepers and forwards on weaker teams.
5. Publish supported dimensions with examples first. Display a calibrated 1–10 match grade only where core role dimensions and uncertainty pass their gates. A sparse match remains ungraded. Do not turn unavailable dimensions into zeros.
6. Build long-term profiles with partial pooling, role and patch splits, comparable minutes, opponent diversity and uncertainty. Display recent form separately from established ability. Expose rating revisions and the reason a grade moved.

**Counterexample.** A DM making two tackles may have prevented more dangerous entries than one making seven. To claim it, check the opponent's access when the DM held the lane, whether the opponent had another route, how often the DM was bypassed, and comparable situations where the player stepped instead. If those observations are unavailable, explain what was measured and withhold the comparison.

## 07 · Recruitment and trials

### Start with a need

A scout can start from an empty position, an existing player's weakness, a desired pattern, a shortlist or an open league search. A recruitment brief captures formation, job, must-have behaviours, tolerable trade-offs, expected partners, competition range, patch and evidence requirements. Provide a structured editor and saved presets. A free-text request populates editable filters where supported.

**Example brief.** Find an outside CB for a 3-1-4-2 who protects the channel when the RM runs behind, can delay a counter without drawing out the central CB, and can pass through the first press. Offer filters for comparable exposures, successful delays, cover arrivals, bypasses and pass choice under pressure. Show whether each measurement is direct, projected or unavailable.

### Discovery and comparison

- Keep structured-data discovery available for players with little video. Place these leads in a research group. Do not rank missing footage as poor performance.
- Explain the shortlist order with role fit, opportunity quality, confidence, recent form and actual weaknesses. Allow sorting by one dimension. Offer alternate candidates with different strengths.
- Add a **blind comparison** that hides names, crests and headline ratings until the coach records a judgement. Align passages by the same problem, normalize attacking direction and offer a successful and unsuccessful example for each candidate.
- Add **find a similar player** by playing behaviour and **find a complement** by partner requirements. A matching style and a complementary style are separate queries.
- Show coverage differences, role changes, small samples, dominant-team bias and uncertain cross-league comparability. Restrict conclusions when the conditions differ too much.

### Shortlist through trial

Use saved stages of Discovered, Watching, Shortlisted, Trial planned, Trial reviewed, Signed and Passed. Store multiple boards, private notes, tagged clips, decision date and reason. Keep availability, contact status and contract details user-entered unless a trusted source provides them. Never contact anyone automatically.

A trial creates two or three observable questions from the biggest uncertainties. For the outside CB example, test a wide turnover with no immediate support, a recovery after the RM advances and an exit under pressure. A private trial VOD can update a private assessment. Keep it separate from competition benchmarks. If the situation never arose, report **untested**. Once a player joins, compare early actual behaviour to the recruitment projection.

## 08 · Clubs, opponent preparation and tactical learning

Build a club record across competitions with lineup snapshots, stable participant IDs, patch periods, formation families, tactical phases and opposition context. Distinguish the whole club's history from the current lineup core. A mass roster change should reduce the relevance of older patterns without deleting them.

### Tactical profile

| Situation | What to derive |
|---|---|
| First buildup | GK distribution, spare player, pivot access, pressure routes, short exits, direct options and second-ball organization |
| Progression | Passing sequences, switches, carries, third-player links, bypassed lines, changes of tempo and pressure escape |
| Final third | Entry lanes, box occupation, striker pairing, wide runs, far-post and cutback options, displacement of the keeper and shots |
| Defensive organization | Height, compactness, line spacing, early drops, channel protection, runner handovers, screens and weak-side defence |
| Pressing | Trigger opportunities, press attempts, approach angles, outlets denied, support, forced releases, clean escapes and risk after bypass |
| Transition | Players protecting the attack at loss, central access, pressure vs retreat, first outlet, time to threat, recovery and reorganization |
| Dead balls | Delivery zones, near and far runs, blockers, marking, first contacts, short routines, second phases and counter exposure |
| Adaptation | Which structures change when ahead, behind, after halftime, after repeated failure or with different partners |

Functional formation comes from observed positions and responsibilities across phases. Show the declared formation alongside it. Do not assume a back three operates as a five in every defensive situation. Against a 3-5-2 separately inspect access to both pivots. For a 3-1-4-2 track the wide runner, outside CB, near CM, protecting DM and far-side response as a connected sequence.

### Opponent brief

The brief is a one-page plan with a deeper evidence view. Lead with three recurring threats and two exploitable problems where supported. For each, show trigger, opponent action, supporting passages, a counterexample, number of comparable opportunities, likely consequence, proposed response and fallback. If only one finding survives, publish one.

Include expected lineup scenarios, absences only when verified, alternative structures, dead balls, danger players, individual matchups and a late-game contingency. Provide a shareable position-by-position version in short plain language. Example instruction for an observed setup would be **Far CM — when the first striker screens the near pivot, check the far pivot before jumping to the CB.** Mark it as a proposed instruction until tested.

### Tactical library and feedback

Save a recurring sequence as a reusable pattern with conditions, examples, ineffective variations, known counters and patch. Search by trigger or draw a run. Cluster similar passages across clubs after normalizing orientation, then test on later fixtures. Require support across distinct matches and compare with eligible opportunities. Distinguish a frequent action from an effective one.

Maintain a **prediction record** for every prepared fixture. Freeze the evidence available before kickoff. Afterward mark each hypothesis observed, contradicted, untested or obscured. Compare the planned counter with the response actually used. This is how Studio learns whether its recommendations are useful without treating the final score as proof.


## 09 · Squad, coaching and development

Keep the existing formation board, drag and swap, position groups, starters and depth. Preserve saved plans. Add custom formations from editable coordinates, role assignments for each phase and independent plans for different opponents. Allow a player to appear in alternatives but prevent duplicate starters in one XI. Auto-fill creates a preview with a rationale and undo.

**Plan by function.** A slot has duties in buildup, progression, chance creation, defensive block, transitions and dead balls. The coach can mark a duty essential, preferred or experimental. The squad view shows which responsibilities are covered, uncertain, duplicated or missing. A role label alone cannot settle that question.

- **Partnerships.** Evaluate CB pairs, double pivots, striker pairs and wide triangles in comparable actual minutes. Show shared samples and how opponents differed. For untested combinations describe expected strengths and risks as projections.
- **Scenario test.** Place a trialist into a saved plan and replay representative situations from the managed club. Compare the job to the candidate's actual behaviour in similar episodes. Avoid simulated certainty about chemistry, score or win probability.
- **Depth and contingency.** Mark availability per fixture manually, record backups and show which other jobs become uncovered after a change. Save a fallback team sheet. A backup indicates squad planning, without assuming live substitutions are permitted.
- **Diagnosis to recruitment.** Selecting a gap opens the corresponding search with role, partner, formation and evidence filters already set. Preserve the plan on return.
- **Player coaching.** Select one positive passage, one correctable behaviour and an alternate example. Save a trigger, desired action, observable success criterion and review window. Create a private playlist and a short role sheet.
- **Follow-up.** Find later opportunities automatically. Compare frequency and effectiveness under comparable conditions, display counterexamples and avoid grading a behaviour when the player was assigned a different job.

## 10 · Competitions, rankings and league coverage

Retain dual tables and recent fixtures. Add a calendar by matchday, club and competition with clear status for scheduled, played, administrative, postponed or disputed games. Connect each result to lineup, source, analysis and opposing club. Preserve prior seasons and time-zone-correct kickoff display.

**Coverage funnel per league.** Show eligible fixtures, reconciled lineups, public source found, bound, both halves present, team analysis usable, individual analysis usable and graded. Permit drilling into exclusions at every step. Report recent freshness and backfill separately. Show how many unique clubs and roles are represented. Never use processed games as the denominator for overall coverage.

**Tracking settings.** Offer Tables, Fixtures and lineups, and Full analysis. Preserve the ten existing full leagues. Set lookback, priority, storage and optional club focus. Prioritizing Siege, upcoming opponents or watched players changes order while all eligible tracked games retain a route to processing. Show expected backlog changes before adjusting a league.

**Rankings.** Offer official VPG statistics, the legacy VPG Index and independently supported role rankings as distinct views. Filter by patch, competition, season, actual role, formation, exposure and evidence. Show the comparison pool and sample. Suppress unsupported ranks and show ties where uncertainty overwhelms the difference. Keep an ungraded prospect view. A decline in broadcast availability must never appear as a drop in player ability.

**League research.** Display how styles, functional shapes, pressing and chance creation vary by tier and patch. Compare teams with similar schedules and roster stability. Explain sampling bias when broadcasters cover only selected clubs. A data change after a patch triggers recalibration before Studio declares a tactical trend.

## 11 · Background operation and match discovery

### Ownership and job lifecycle

Rust owns desktop state, scheduling intent, settings and service lifetime. A single supervised local worker owns GPU inference. CPU work overlaps network and metadata tasks within a bounded budget. Start with one admitted heavy job. Keep existing leases and checkpoint recovery. Reject duplicate owners using a process lock plus database leases. Store a heartbeat and reclaim expired leases only after verifying ownership.

Keep four state dimensions for each fixture. One overall progress percentage cannot represent them.

| Dimension | Examples | Recovery |
|---|---|---|
| Fixture and lineup | Scheduled, confirmed, lineup incomplete, administrative, disputed | Reconcile by ID, recheck changed data, preserve raw versions |
| Footage | Looking, available, partial, bound, ambiguous, expired, unavailable | Search another public account, retry later, request an optional manual link |
| Processing | Queued, extracting, reconstructing, refining, paused, retryable, finished | Resume validated chunks, retry the failing stage, expose useful partial results |
| Publication | Metadata, team evidence, provisional names, validated dimensions, graded, superseded | Gate each claim, retain prior revision, withdraw invalid claims |

**Discovery.** Reuse the VPG-linked public account resolver. Search across both teams and relevant participants. Deduplicate channels, archives and repeated recordings. A stream may contain several matches. Bind each window independently using kickoff tolerance, clubs and aliases, score progression, final result, clock continuity, lobby and adjacent fixtures. Never accept a score alone. Preserve the reason for choosing or rejecting a window. Store stable source links and offsets, never short-lived signed URLs or access credentials.

**Scheduling.** Retain 15-minute routine scanning as the starting configuration. Refresh known match windows more frequently near expected results where provider limits allow. Back off with jitter on failures and rate limits. Prioritize sources likely to expire, imminent opponents, the managed club and newly completed matches. Reserve a share of capacity for the oldest eligible fixtures, rotate leagues and measure oldest waiting age. Revisit missing sources after archives or lineup data become available. Expiry is distinct from a failed model.

**Interruption.** Pause heavy work on FC launch, thermal or memory pressure, explicit pause or low disk. Resume from the last verified compatible chunk. A restart can still require re-fetching source media. Use model, code, source, period, settings and input fingerprints before reuse. Store no permanent source video by default. Allow an explicit local archive policy only for material the user is entitled to retain. Never delete user-provided originals.

**Activity drawer.** Show current job, stage, remaining work, next fixture, last successful sync, reason for any pause and time of next retry. Offer prioritize, retry, pause, skip, supply source, inspect evidence and open report. Bulk actions preview affected fixture counts. Quiet by default. Surface only meaningful changes, blocked work with an action or a requested digest.

## 12 · Analysis architecture and local performance

The complete specification lives in the [analysis engine plan](ANALYSIS_ENGINE_PLAN.md). The following boundaries are binding across the product.

### Match processing

1. **Verify the source.** Identify live intervals, periods, breaks, replays, score changes and discontinuities. Preserve presentation timestamps and separately mapped game clocks. Use real elapsed source time for physics.
2. **Initialize identities.** Start from the VPG appearance record and lobby. Combine multiple OCR reads, role and team constraints, kickoff and marker consistency. EA IDs are optional. A display name, shirt colour or single role observation is insufficient.
3. **Observe both teams.** Combine native-rate radar crops where supported, compact local PlayerNet, heavier fallback detection, kit checks, camera calibration and overhead marks. Treat identical opposition symbols and switching indicators conservatively. Handle alternative GK views separately.
4. **Align additional sources.** Use public alternate POVs for missing identities and disputed contacts. Fit a piecewise time map from clock anchors and matching motion. Process useful intervals first. Refuse uncertain fusion and count the event once.
5. **Reconstruct trajectories.** Associate detections using motion, side, marker and perspective. Preserve alternative assignments during crossings. Resolve from later evidence. Apply forward and backward smoothing within reliable segments. Evaluate constrained interpolation against hidden intervals. Keep original observations and uncertainty. Provide 30 Hz display and 1 Hz export targets for every slot and the ball, including explicit unknown states.
6. **Resolve the ball and control.** Train a local multi-frame heatmap model for FC footage. Use adaptive higher-rate crops around contacts, abrupt direction changes, aerials and crowded challenges. Separate contact, contested ball, control, travel, keeper hold and dead ball. Preserve uncertain touch order. Never award a touch from an invented intermediate point.
7. **Build one action ledger.** Link touches, releases, receivers, carries, pressure, challenges, passes, shots, blocks, saves, rebounds, restarts and recoveries to the same possession chronology. Assign outcomes and contributors independently. Avoid hidden input claims and duplicated events.
8. **Analyse the whole team.** Build a shared spatial graph of players, lanes and space. Estimate realistic arrival, turn and ball travel using FC examples. Generate opportunities independently of recorded successes. Account for stationary positioning and alternate duties. Reuse local calculations across all 22 participants.
9. **Evaluate choices and patterns.** Use only information available before a choice to assess options. Compare the observed action and later outcome separately. Use role-relative baselines and compact temporal models where they outperform explicit rules. Search for patterns in training fixtures and confirm against later ones. State limitations.
10. **Publish supported claims.** Create structured summaries with source jumps, denominators, alternative explanations and missing evidence. Template reports work offline. An optional small local language model may phrase validated findings, with a fact check against the ledger. It cannot change the event store, invent counts or assign personal fault.

### Compute strategy for the RTX 4070 Ti

Treat the single measured fast run as a baseline for one layout. Test typical, difficult, multi-view and unsupported broadcasts. First pass estimates coverage and flags high-value windows. A second pass spends compute on ambiguities likely to change the actor, outcome or grade. Audit random apparently easy passages to catch systematic misses. Heavy fallback work enters a separate refinement queue.

Use FFmpeg for sequential decode and benchmark hardware decode. Crop radar before full-frame inference. Keep local PyTorch weights warm. Test mixed precision, batch sizes 4, 8 and 16 and accelerated inference against the same locked examples. Profile CPU preprocessing, transfer, total VRAM, shared GPU load, network and export. Reduce batch size on memory pressure, release allocations for gaming and avoid mandatory scene-by-scene language inference.

| Capacity target | Meaning |
|---|---|
| 120 seconds mean per playable fixture | Includes source acquisition, inference, refinement and export in the measured workload. Track p50, p95 and fallback share separately. |
| 188 playable fixtures per peak day | At the target mean, about 6 h 16 min of service. An eight-hour window allows roughly 153 seconds per fixture. A burst of 111 in an hour will queue. |
| 3,554 historical fixtures | At 120 seconds each, the all-playable scenario is about 118.5 continuous hours. Do not promise that every archive exists. |
| Interactive desktop | Proposed p95 under 200 ms for local indexed navigation and under 500 ms to seek already decoded local evidence. Measure cold and warm starts separately. |
| Zero required inference fees | Include model and codec availability in preflight. Expose measured disk, transfer and GPU use. Electricity and storage remain real costs. |

If targets conflict, preserve measurement integrity. Shorten the wait for preliminary team reports, reuse cached observations and defer refinement. Never relax identity or responsibility thresholds to empty a queue.

## 13 · Data, integrity and privacy

### The records Studio owns

| Record family | Keys and facts | Lifecycle |
|---|---|---|
| Competition, club, player, alias, membership | Provider IDs, source, valid dates, season, patch and team history | Version new information and retain historical spellings |
| Fixture, appearance, lineup slot, participation interval | Fixture plus team and stable participant ID where confirmed, nominal slot and evidence | Store placeholders independently until resolved |
| Archive, view, period, source map | Provider, archive ID, window, presentation times, clock anchors, hashes and rights mode | Refresh availability independently of the analysis |
| Job, chunk, run, revision | Fixture, source fingerprints, stage, model versions, lease, retry, quality and publication pointer | Atomic publication and rollback |
| Observation, trajectory, role interval | Time, view, object, position, uncertainty, candidate identity and estimator | Immutable measurements, replaceable derived arrays |
| Episode, action, opportunity, contribution | Time range, actors, team, type, outcome, dependencies and unresolved hypotheses | Stable references across revisions or explicit supersession |
| Metric, assessment, recommendation | Subject, scope, numerator, denominator, eligible time, confidence, version, supporting and contradicting episodes | Recompute only affected dependencies |
| Search, board, trial, squad plan, brief, playlist, objective | Local owner, stable links, private copy, timestamps and decision history | Preserve through roster changes, corrections and updates |

Keep SQLite for indexed relations and user data, immutable compressed files for positions and dense arrays. Store run manifests and checksums. Use indexes over fixture/time, subject/role/date, action/zone and job readiness. Materialize summaries for browsing. Load long trajectories on demand in chunks. At 30 Hz, 23 slots over 900 seconds yield 621,000 states. Even 16 bytes per state would be about 9.9 MB per match before indexes and evidence. Benchmark real retention costs and avoid storing redundant expanded arrays.

### Identity migration

Back up and verify the database. Inventory username references in shortlists, saved squad JSON, dossiers, comparison and historical runs. Add stable ID fields alongside legacy names. Resolve only unique historical matches with supporting club and appearance evidence. Preserve unmatched entries visibly. Compare before and after counts and references, including the two current shortlist entries and one saved squad plan. Switch reads only after reconciliation. Test on copies and retain a reversible migration.

### Publication, corrections and backups

- Quarantine historical video estimates without valid provenance. A database row is insufficient evidence of approval. Preserve original structured records and separate private observations.
- Store the version of every source, rule, model and benchmark. Each published metric references one consistent revision. Exclude superseded contributions from aggregates.
- Corrections append a scoped override. Preview downstream effects, recompute in staging, validate, then swap the active revision. If an event splits, flag affected bookmarks rather than silently moving them. Keep human decisions distinct from automatic evaluation.
- Preserve frozen pre-match plans and historical assessments. Show a revision notice on old exports. Allow comparing the original report with the corrected one.
- Separate database, settings, models, derived evidence, temporary media and user-provided originals in storage controls. Show what is recoverable and what a cleanup would remove. Verify recovery from an interrupted write and a backup restore.
- Keep personal notes, private trials and contact details local. Export only chosen content. No automatic messages, external publishing or cloud uploads. Sanitize provider text and imported files, escape report output and omit tokens and private paths from diagnostics.

## 14 · Deliverables inside the app

| Output | Audience and format | Required content |
|---|---|---|
| Instant match summary | Coach, desktop | Coverage, key passages, turning points, top uncertainties and what changed |
| Full player review | Scout, dossier and offline HTML | Role, opportunities, positive and negative episodes, development, uncertainty and comparison pool |
| Opponent briefing | Coaches, printable one-page report | Triggers, likely routes, counters, fallback, lineup alternatives and source references |
| Team role sheet | Players, copyable plain text grouped by position | Short trigger and action instructions, individual jobs and coordination with partners |
| Recruitment report | Manager, comparison and trial board | Role fit, evidence, weaknesses, sample limitations, trade-offs and trial questions |
| Playlist | Coach or player, local viewing or timestamp manifest | Context, annotations, identity and source states, original times and missing playback indicators |
| Research export | Analyst, CSV and versioned JSON | Definitions, IDs, periods, observations vs estimates, opportunities, missingness and model revision |

Provide a share preview with private notes off by default, optional pseudonyms and a clear statement of which links require the original archive. Generate text and exports locally. Keep a portable, offline evidence viewer for machines without Studio. Do not expose provisional individual blame in a player-facing role sheet.


## 15 · Engineering ownership and release order

### Keep the current stack and split by responsibility

| Existing area | Proposed boundary | First change |
|---|---|---|
| [app.slint](ui/app.slint) and [main.rs](src/main.rs) | Shared shell, route state, workspace components, search and background supervisor | Extract one workspace at a time behind current callbacks. Add typed navigation by entity and evidence time. |
| [db.rs](src/db.rs), [vpg_api.rs](src/vpg_api.rs) and [fixtures.py](../siege_ai_v2/fixtures.py) | Provider adapters, canonical identity, read queries and versioned migrations | Give each table one migration owner and test the Rust/Python contract on the same fixtures. |
| [auto_queue.py](../siege_ai_v2/auto_queue.py), [queue_lease.py](../siege_ai_v2/queue_lease.py) and [hls_streamer.py](../siege_ai_v2/hls_streamer.py) | Source discovery, bound windows, scheduling, streaming and checkpoint lifecycle | Separate eligibility, availability, progress and publication. Reconcile all tracked IDs. |
| [pipeline.py](../siege_ai_v2/pipeline.py), [radar_world.py](../siege_ai_v2/radar_world.py) and [replay_motion.py](../siege_ai_v2/replay_motion.py) | Observations, tracking, trajectory storage and rendering | Freeze source and clock interfaces. Keep display estimates separate from evidence. |
| [control_ledger.py](../siege_ai_v2/control_ledger.py), [match_evidence.py](../siege_ai_v2/match_evidence.py) and [stage6_tactics.py](../siege_ai_v2/stage6_tactics.py) | One possession ledger, player intervals, team phases, actions and opportunity evaluation | Consolidate duplicate calculations, require both-team tests and classify missing evidence explicitly. |
| [runs.rs](src/runs.rs) and [pitch.rs](src/pitch.rs) | Versioned report reader, source-time lookup and native rendering | Open the same event from the desktop and standalone report. Support older runs as read-only. |
| [rating.rs](src/rating.rs) and [squad.rs](src/squad.rs) | Legacy index, validated video assessments, squad plans and fit projections | Preserve legacy index semantics, introduce separate assessment records and stable participant references. |

Use a versioned local job manifest and result manifest. Rust submits work, receives progress and reads validated outputs. Python owns inference and writes analysis artifacts in staging. Database writes use short transactions and verified ownership. Avoid loading entire seasons or video arrays on the UI thread. Keep model training, benchmarking and release promotion separate from ordinary analysis.

### Delivery sequence

Each release should be useful in its own right. Finish its acceptance test before enabling dependent claims. User-facing features that rely only on metadata may ship while vision work continues.

| Release | Scope | Demonstration required before moving on |
|---|---|---|
| **R0 · Protect existing work** | Backup, migration tests, coverage audit, lineup repair, source provenance, legacy report isolation | Restore a copy. Preserve the shortlist, saved squad, contracts and manual notes. Reconcile all eligible IDs and explain missing lineups. |
| **R1 · Connected desktop** | Today, global navigation, Activity, fixture library, stable IDs, typed evidence links, manual import and health checks | From a real fixture open a participant and return to the same passage. Import a private scrim without affecting league records. |
| **R2 · Trustworthy replay** | Period synchronization, lobby identity, both-side tracking, interpolation, evidence viewer, correction workflow and alternate views | Compare original and reconstructed passages including crossings, hidden names, keeper view, failed source, restart and both halves. No invented contact or duplicated fixture. |
| **R3 · Possession and actions** | Temporal ball model, control decoder, contacts, passes, carries, regains, duels, shots, saves and outcomes | Trace a team change from release to aftermath. Evaluate independently across unseen games. The wrong player never receives credit by default. |
| **R4 · Automated eye test** | Role intervals, shape, lane availability, off-ball opportunities, pressing, transitions, goalkeeper and set-play modules | Produce an evidence-backed account for a low-touch DM, wide player, emergency cover defender and GK. Show negative cases and uncertainty. |
| **R5 · Scouting and opposition** | Dossiers, comparisons, tactical library, club patterns, saved searches, pre-match brief and feedback | Prepare a previously unseen fixture using only earlier footage. Reopen after the match and audit each prediction. |
| **R6 · Decisions and development** | Squad duties, partnerships, recruitment briefs, blind trials, playlists, role sheets and objectives | Trace a squad need into a trial question, then evaluate it against later footage. Demonstrate a case that stays untested. |
| **R7 · Independent ratings** | Blinded scout calibration, opportunity adjustment, confidence, cohort rankings and stable revisions | Beat simpler baselines on unseen matches. Demonstrate withholding a weak grade and reversing an erroneous attribution. |
| **R8 · Unattended operation** | Packaged runtime, recovery, storage policy, optional tray, peak-night scheduling, accessibility and performance | A clean PC install, interrupted upgrade, gaming pause, expired VOD, overnight batch, restore and rollback all pass without corrupting local work. |

Reliability, evaluation and performance tests run from R0. R8 is the final acceptance exercise for unattended release. Treat the older engineering estimates as scope references. Forecast calendar time after timing full annotations, measuring held-out failure rates and profiling several real match nights. The absence of a defensible accuracy estimate should never be hidden behind a launch date.

### First implementation backlog

| ID | Deliverable | Depends on | Acceptance |
|---|---|---|---|
| 01 | Read-only inventory and discrepancy report | Existing database | List duplicate or missing IDs, cached views, legacy estimates, unresolved references and source freshness. |
| 02 | Backup, migration dry run and rollback | 01 | Compare checksums and row invariants before and after a test restore. |
| 03 | Stable player and club references | 02 | Handle aliases, absent IDs, transfers and conflicting names without merging individuals. |
| 04 | Lineup repair and historical reconciliation | 03 | Reconcile the 2,908 missing and 333 incomplete cases by explicit disposition. Show availability separately from import failure. |
| 05 | Versioned fixture, source and report contracts | 02 | Read prior runs, reject mismatched sources, isolate unverified historical statistics. |
| 06 | Fixed development and held-out datasets | 01 | Freeze source hashes, annotations, patch, role and split definitions. Prevent reuploads crossing splits. |
| 07 | Evidence navigation and shared report reader | 03, 05 | Match Room, player, club and queue all reach the same time and revision. |
| 08 | Today, Activity and manual import | 04, 07 | Resume context, explain failed jobs, protect originals and avoid duplicate match records. |
| 09 | Real replay comparison harness | 05, 06 | Test identity, interpolation, cross-view alignment and contact errors, including unflagged play. |
| 10 | Adaptive ball and control experiments | 09 | Compare accuracy, latency and resource cost against the existing worker. Promote only improvements that satisfy coverage gates. |

**First complete demonstration.** Choose an actual tracked match. From Today open a possession change, view the approach and second ball, inspect the candidate actor's timeline, correct an ambiguous contact, verify dependent reports update once, then return to the original search. Repeat after a restart. Demonstrate the same workflow with incomplete footage. This is the initial vertical slice used to keep every layer connected.

## 16 · Quality, acceptance and continuous improvement

### Evidence release policy

Publish separately by source family, action type and claim. A game can have a validated team chronology, provisional tactical analysis and no player grades. Unsupported cells carry a missing reason, never a placeholder zero. Operators can review experimental outcomes locally without allowing them into published aggregate rankings.

Use the [full benchmark definitions](ANALYSIS_ENGINE_PLAN.md) with at least 30 development fixtures and an independent initial set of at least 20 additional games across tracked leagues where available. Expand until each important claim has enough independent evidence. Split by fixture, club, broadcaster and time, keeping alternate views and reuploads together. Include low-quality sources, both halves, unseen patches and quiet passages. Review original continuous movement, double-label disputed cases and measure reviewer agreement.

| Release gate | Proposed acceptance target |
|---|---|
| Inventory and durability | Every eligible fixture accounted for. Zero lost user decisions or duplicate active revisions in recovery tests. |
| Binding | At least 99.5% precision and 95% recall on known accessible complete sources. Withhold ambiguous windows. |
| Reconstruction | Median position error ≤1.5 m and p95 ≤4 m against independent reference. Eight observed players each side for ≥75% of live time for broad team-shape eligibility. Require specific players for specific claims. |
| Identity | At least 99% precision on published named actions and 80% recall on independently nameable actions. Report share of all actions as well. |
| Ball and control | At least 95% ball precision and 90% visible-ball recall. Team regains at least 95% precision and 85% recall within one source second. Score actor and collector separately. |
| Behaviour | Validate each action and explanation separately. Measure missing opportunities and false claims per match alongside detection accuracy. |
| Ratings | Outperform stats-only and event-only models on blind evaluations with uncertainty bounds. Check role, tier and source quality bias. |
| Operations | No accidental publication, lost checkpoints, repeated jobs or gaming interference in the validated workload. Measure real throughput including failures and refinement. |

### Product tests beyond model accuracy

- **Coach usefulness.** Time finding the evidence for a claim, preparing a brief, comparing two candidates and identifying a reason for missing data. Initial design goals are three interactions from a finding to its evidence and a usable pre-match summary in under two minutes when data is ready.
- **Trust.** Audit a random sample of confident decisions, missed quiet passages and corrections by category. Record how often unsupported personal claims would have reached a user. Correctness matters before the number of generated insights.
- **Fairness.** Monitor who is missing from player rankings by league, role, kit visibility, team strength, footage source and patch. Separate less broadcast from worse player.
- **Regression.** Test side swaps, mirrored pitch, missing markers, name collisions, anonymous opponents, incomplete lineups, contact reversals, multiple matches per VOD, same score twice, replays, halftime, scrims, keeper perspective, network loss and low disk.
- **Operations.** Measure queue age by league, capture before expiry, retry reasons, end-to-end wall time, memory, disk growth, temperature, gaming pause latency and correction recomputation. Keep diagnostics local and exportable after redaction.

### What deliberately waits

A public player marketplace, cloud collaboration, automated outreach, live in-game coaching, generated controller claims, guessed player builds and fully simulated match predictions are outside this release. They add distribution, consent or reliability problems before the core scouting experience is proven. Preserve export and provider boundaries so future work does not require replacing the match record.

**Definition of done.** Studio can run through a competition cycle, preserve its own evidence, explain what it could not see, independently evaluate supported play, prepare the next opponent, help recruit for a role and revisit the results. A coach can challenge any conclusion and see the original moment behind it.

