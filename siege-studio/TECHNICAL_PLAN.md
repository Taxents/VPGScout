# Siege Studio | Technical plan for automatic 11v11 scouting

**Decision document · 12 December 2026 · Proposed design** · [Implementation status](IMPLEMENTATION.md) · [Live validation](LIVE_VALIDATION.md) · [Camera tracking and possession checks](CONTROL_VALIDATION.md)

## 1. Decision and definition of success

Build a local, evidence-based match reconstruction system. Use the FC radar as the first candidate for wide tactical coverage, the broadcast camera for interactions, the HUD for identity evidence and VPG for fixture and participant records. Test each source independently. Fuse evidence over time, estimate possession and actions, then derive scouting metrics. A language model can summarize supported findings after those steps.

Every tracked fixture must have a disposition. Every eligible match with accessible footage should receive a chronological analysis of both halves. Every confirmed participant gets a report row even when some or all measures are unavailable. A missing camera angle, anonymous player or absent stream is a measurable coverage gap. No algorithm can retrieve unrecorded actions or private controller inputs from a public broadcast.

**First product milestone.** Open a completed match, see the correct teams and halves, jump to a change of possession, inspect the previous and new controllers, see what happened next, and correct the evidence. Recompute the player, team and opponent reports from that correction without decoding the entire match again. Establish this for a held-out set before expanding the mechanics taxonomy.

### Non-negotiable output rules

- Separate official VPG data, directly observed video evidence, model estimates and analyst interpretation. Preserve conflicting values with their sources. Never overwrite official statistics with estimates.
- Each published finding has a fixture ID, period, game clock, replay timestamp, source, model version, confidence and supporting observations. Show what could not be observed.
- Every rate includes its numerator, denominator and coverage. Unknown outcomes stay out of success-rate denominators. A detected count with incomplete coverage is a lower bound only when false positives have been ruled out. Otherwise label it an estimate.
- Prefer precision for names and player profiles. Keep anonymous team-level actions useful when personal attribution fails. A roster entry alone never proves a track identity.
- All inference and storage stay local by default. Network activity is limited to enabled metadata and authorized media providers. No remote model dependency for routine operation.

## 2. Baseline and capacity

The [December audit](REVIEW.md) documents the existing Rust/Slint desktop, SQLite database and Python worker. The figures below come from a fresh read-only check of the distribution database, the earlier footage test and the separate local training metadata.

| Baseline | Observed | Design implication |
|---|---:|---|
| Full VOD leagues | 10 | Maintain independent coverage and freshness per league |
| Completed, scored, past kickoff, current season, non-administrative | 3,554 | Use this fixture denominator independently of queue state |
| Queued / legacy provisional | 3,553 / 1 | No evidence of 3,553 playable recordings |
| No matching local player-match rows | 2,950 | Audit the data import before relying on player attribution |
| Strict local lineup check | 279 of 3,554 (7.85%) | Exactly 22 rows, 22 unique positive IDs, 11 exact team-name matches per side. Other rows need reconciliation. This is not a VPG availability estimate. |
| Peak day / busiest clock hour, Brussels | 188 / 111 | An evening burst can exceed a single GPU's real-time capacity |
| Earlier local ACG PCS vs DP ESPORT two-half test | 973 seconds of source, 318 seconds including sampling at 3.75 fps | One development run on RTX 4070 Ti 12 GB. No network or audio cost included. |
| Tracking in that test | Ball candidate on 85% of live frames, ≥5 players per side on 33.8%, 14 control spells, zero supported names | Detection frequency is not accuracy. Team coverage and attribution are the immediate blockers. |
| Separate legacy action checkpoint | 45 samples, 36 train, 9 validation, best recorded macro-F1 0.1818 | The older model in `fc27_cv_analytics/weights` is an experimental baseline. It is separate from the current Studio event logic. |

The full six-fps rerun did not complete. Do not extrapolate its speed or accuracy from the short probe. The successful scoreboard replay recovered the final 2–1 result. This checks scoreboard interpretation only.

### Where lineups need work

| League | Eligible | Strict local lineups |
|---|---:|---:|
| Esports Premier PS5 | 455 | 31 |
| Elite Pro | 470 | 23 |
| Elite A | 476 | 21 |
| Elite B | 414 | 31 |
| Elite C | 368 | 32 |
| Championship A | 411 | 21 |
| Championship B | 493 | 19 |
| English Premier CP | 228 | 33 |
| English Championship A | 92 | 30 |
| English Championship B | 147 | 38 |
| **Total** | **3,554** | **279** |

Reproduce from `dist/data/vpg_intelligence.sqlite` in read-only mode. Save the query timestamp for each comparison. The strict check is diagnostic. Validate actual appearances, team IDs and legitimate absences before deciding a fixture is invalid.

```sql
WITH inventory AS (
 SELECT f.league_slug, f.match_id, count(p.match_id) AS n,
        count(DISTINCT CASE WHEN p.vpg_user_id > 0 THEN p.vpg_user_id END) AS ids,
        sum(p.team_name = f.home_team) AS h, sum(p.team_name = f.away_team) AS a
 FROM fixtures f JOIN leagues l USING (league_slug)
 LEFT JOIN player_matches p USING (match_id)
 WHERE f.season = l.season AND l.sync_mode = 'full_vod'
   AND f.status = 'complete' AND f.is_forfeit = 0
   AND julianday(f.kickoff_utc) <= julianday('now')
   AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
 GROUP BY f.league_slug, f.match_id
)
SELECT league_slug, count(*), sum(n = 22 AND ids = 22 AND h = 11 AND a = 11)
FROM inventory GROUP BY league_slug;
```

### Throughput budget

At 318 seconds per match, 3,553 queued games would take **314 running hours** if every recording were available. The busiest day would take **16.6 hours**. These are scenario calculations, not a forecast. Discovery failures, retries, live GPU use, media transfer and real model costs will change both numbers.

| Playable share of 188 fixtures | Games rounded up | Time at 318 s | Maximum mean service time for 8 available hours |
|---|---:|---:|---:|
| 25% | 47 | 4.15 h | 613 s |
| 50% | 94 | 8.30 h | 306 s |
| 75% | 141 | 12.46 h | 204 s |
| 100% | 188 | 16.61 h | 153 s |

Use an initial **120-second average processing budget** for an eight-hour, all-playable peak night, leaving about 22% headroom. It is an optimization target to test. At six samples per second on 973-second recordings, that demands about 49 processed sample frames per second including downstream work. This is why a full-size detector on every frame is a poor default.

Track required worker equivalents as `ceil(playable games × measured mean service seconds / (available seconds × target utilization))`. Apply separately to network, CPU and GPU stages where they overlap. At the old rate, eight free hours and 80% utilization, worst-case demand is three equivalent workers. Benchmark one machine first. If capacity falls short, extend the processing window, queue the additional detail, or add another local worker. Keep the missing work visible.

## 3. Proposed runtime

```text
VPG fixture and lineup sync       Authorized VOD catalogues / local files
            |                                      |
            +----------> Fixture and source registry <----------+
                                    |                          |
                         Match windows and time map      Analyst corrections
                                    |                          |
                     Local decode and observation cache         |
                  /             |               |              |
          Radar and HUD   Camera and ball   Optional second POV |
                  \             |               /              |
                     Tracks, identity and visibility            |
                                    |                          |
                    Possession, actions and phases <-----------+
                                    |
                  Evidence checks and versioned publication
                                    |
                  Match Room / player / club / opponent reports
```

### Process ownership and scheduling

- Keep Rust/Slint for the desktop, search, charts and Match Room. Move the timer loops in `src/main.rs` to a single local supervisor. Default to the existing app lifetime. Offer an explicit start-at-login and continue-in-tray option for unattended operation. Closing the window must say whether work continues.
- Keep SQLite in WAL mode on the local machine with one logical writer, short transactions, bounded busy retries and indexed reads. Send commands and progress through a local named pipe with user-only access. Avoid competing sync writers in `src/vpg_api.rs` and Python. Define one owner per table.
- Keep Python for computer vision, model training and evaluation. Use one persistent inference process per GPU, reusable model sessions, bounded CPU decode queues and backpressure. Do not reload model weights for every fixture. Start with one active GPU batch stream and two CPU preflight workers. Tune under load.
- Separate recurring duties for inventory, lineup repair, catalogue refresh, source validation, analysis, publication and cleanup. Network calls never hold SQLite write locks. Continue lightweight sync during gameplay only if enabled. Stop GPU dispatch as soon as FC starts, checkpoint at the next chunk, release GPU memory and resume after the game closes.
- A supervisor heartbeat and unique process lock prevent duplicate consumers. Jobs have a lease token, heartbeat, expiry and attempt count. Assert the current token on every write and final commit. A skipped or expired worker cannot publish late.
- Priority order starts with explicit requests, then expiring sources, recent Siege matches and upcoming opponents, other new fixtures and historical work. Reserve an initial 15% of available processing time for the oldest eligible jobs when new work is continuously arriving. Assign fair shares across leagues. Avoid repeatedly fetching a dead archive.
- Suggested cadence while active is a five-minute recent-fixture check near scheduled match nights, 15 minutes otherwise, and a daily full reconciliation. Use an overlapping high-water mark only if endpoint ordering is verified. Otherwise paginate completely with deduplication and page-loop detection. Respect provider limits and retry headers.

### Durable state

Keep fixture, source and analysis state independent. A failed view cannot make the game disappear.

| Object | States or key fields |
|---|---|
| Fixture | Scheduled, awaiting result, completed, administrative, disputed. Record provider status and last check. |
| Lineup | Missing, partial, conflicts, checked. Store participant ID, team ID, position, appearance interval if known and source revision. |
| Source | Discovered, pending archive, inaccessible, expired, wrong match, partial, verified. Preserve reason and last attempt. |
| Analysis job | Ready, leased, running, paused, retry due, failed, cancelled, complete. Stage and checkpoint are separate fields. |
| Review | Provisional, team usable, partially named, player validated, superseded. Publish explicit per-metric checks. |

A zero-result lookup is distinct from a timeout, invalid response, rate limit or unavailable endpoint. Retry transient errors with jitter and a cap. Recheck a missing archive after approximately 30 minutes, two hours, eight hours and a day, then on a new channel link or manual request. Preserve a reason for every unresolved fixture. Never label an unreported game a default based on blank player data.


[Siege Studio product plan](PRODUCT_PLAN.html) · [Markdown](PRODUCT_PLAN.md) · Start here for the full app design, release order and acceptance criteria.

## 4. Recover fixtures and find the right footage

### VPG data repair first

1. Compare both local databases, the existing Rust importer, `fc27_cv_analytics/vpg_sync.py` and `siege_ai_v2/fixtures.py` against the same sample of match IDs. Check season scope, scheduled versus complete filters, identifier types, player-row uniqueness, team renames and administrative decisions. Never merge by username alone.
2. Sample 10 fixtures per league across complete, partial and missing local records where available. Retrieve the public match details and match-specific player data. Classify each gap as source missing, delayed submission, schema mismatch, stale flag, wrong season, failed ingestion or local join failure. Publish the counts. Correct the dominant importer failure first.
3. Stage allowlisted fields before committing. Use stable VPG club and player IDs when available, retaining historical aliases with validity dates and source. Reject cross-match rows, duplicate identities on both sides and conflicting revisions. Preserve the previous good lineup on a partial fetch. Handle fewer than 22 legitimate appearances explicitly.
4. Give lineup repair a dedicated rate-limited queue. The current scanner limit of 20 checks per 15 minutes permits at most 80 scheduled checks per hour, excluding worker lookups. Even 2,950 empty records would need nearly 37 hours at that rate with perfect success. Cache successful lookups, prioritize matched footage and recent fixtures, and track provider errors separately.
5. Keep VPG self-reported figures as comparison data. Audit each field for systematic zeros and missing values by league and patch. Never train a possession model against an unpopulated column.

### Source discovery and alignment

- Build one archive index per authorized broadcaster. Use the [Twitch video metadata API](https://dev.twitch.tv/docs/api/videos/) where configured, with app or user authentication as appropriate. Page back to the earliest pending kickoff or provider limit. Catalogue access does not imply access to media. Use authorized playback sources, club-provided files or local imports. Store stable IDs and links, never temporary credentials.
- Fetch metadata once per channel and reuse it across fixtures. Rank candidates using lineup-linked channels, team history, kickoff uncertainty, competition and duration. Remove the fixed first-50 assumption. Use incremental discovery and negative-result expiry.
- Run an inexpensive timeline scan once per archive before full inference. Detect lobby, gameplay, replay, pause, interval, scoreboard, restart, menus and post-match tables. Start with sparse samples, then refine boundaries around changes. Read scoreboard tags, game clock, score sequence and visible participant names. Handle alternate overlays and abbreviations via per-broadcaster templates plus a learned fallback.
- Align all fixtures on a multi-game stream jointly. Match the ordered sequence of candidate windows to the VPG schedule, allowing delays, extra time, rematches, abandoned games and missing segments. Prevent two fixtures claiming the same period of the same view. A repeated scoreline alone is weak evidence. Disagreement or a close tie goes to review. Try the next view before expensive analysis.
- Replace a fixed 19-minute slice with verified start and end points. Extend for pauses and extra time. Retain the best partial half if the other is unavailable. Use source presentation timestamps in integer milliseconds. Map each period to game-clock intervals separately, including stoppage time, pauses, duplicate clock values and resets. Store confidence and source offset for each anchor.
- Select a primary view for clock, radar and camera quality. For a second view, align score changes, clock anchors and matching ball trajectories within each continuous segment. Verify residual timing error before combining evidence. Use extra views only where they improve missing player, identity or action coverage. Deduplicate equivalent events across all views.
- Ingest the end-of-match and interval stat screens opportunistically. Extract exact on-screen values only when the page, selected participant, team, unit and time scope are known. Check totals and repeated readings. Keep separate records for a game's own possession-won figure and a video-derived regain. A visible stat screen can fill a field without reconstructing every touch.

## 5. Reconstruct the match locally

Benchmark alternatives on FC 27 competitive 11v11. Research references below describe algorithms to test. No real-football tactical norms or accuracy claims transfer to this game.

| Component | First implementation | Compare and promote only on measured improvement |
|---|---|---|
| Decode | FFmpeg, original aspect ratio, preserve source timestamps, crop small HUD regions before reducing resolution | Hardware decode versus CPU, keeping identical timestamps and color fidelity |
| Scene and HUD | Existing OpenCV and RapidOCR with stable layout templates, repeated reads and clock constraints | Compact scene classifier and a game-font-specific text recognizer for low-resolution tags |
| Radar | Locate the panel and infer scale, rotation, transparency and team palette. Segment dots, triangles, ball and keeper markers. | Lightweight U-Net or small keypoint heatmap model trained on faded, occluded and custom HUD examples |
| Camera | Existing D-FINE Large as the benchmark and a source of suggested annotations | Fine-tune a small detector for players, keepers, referee, control markers, overhead tags and ball. Compare accuracy at native crops and reduced full-frame resolutions. |
| Ball | Multi-frame heatmap with a no-visible-ball output, plus challenge crops around predicted positions | Compare [TrackNet-style temporal detection](https://arxiv.org/abs/1907.03698) with D-FINE and current motion heuristics. Require recovery after occlusion. |
| Tracking | Camera motion compensation, gated positions, team evidence and short tracklets | Compare current tracker with [ByteTrack-style association](https://arxiv.org/abs/2110.06864), then offline graph stitching. Use DINOv2 only for ambiguous cases where it helps. |
| Possession | Interpretable state machine with explicit loose and contested states | Calibrated temporal classifier plus constrained sequence decoding |
| Actions | Rules and a simple classifier on tracked sequences as benchmarks | Temporal convolution using [MS-TCN-style refinement](https://arxiv.org/abs/1903.01945), then short video crops for hard classes only |
| Language | Deterministic reports and evidence links | Optional local quantized instruction model after numeric validation, with constrained JSON and cited event IDs |

### Sampling and geometry

Initial experimental schedule per available full game, subject to ablation against dense footage:

- Scan archive layout and clock at 0.5–1 Hz. Read the match HUD on changes and periodically at 1–2 Hz. Recognize small text from native-resolution crops.
- Process the small radar and ball regions at 12–15 Hz where supported. Run the full player detector at 3–6 Hz, using tracks between detections. Increase frequency at cuts, occlusions and ambiguous duels. Record every sample interval.
- Revisit two seconds before and after candidate touches, saves, shots, tackles, crosses, loose balls and rapid sequences at source rate up to 30 fps initially. Merge overlapping windows. Use a rolling native-resolution buffer or bounded second pass. Audit random quiet windows to measure actions missed by the trigger.
- Fit radar coordinates to a consistent pitch rectangle. Infer camera mapping from visible field markings and temporally consistent radar-camera correspondences. Reject geometrically degenerate mappings. Estimate registration error using held-out landmarks. Use normalized pitch units until the metre conversion is checked.
- Track direction independently for each period and view. Validate it from restarts, defending goal, keeper positions and repeated team movement. Store source coordinates unchanged plus team-relative coordinates. Suppress directional statistics when orientation is uncertain.
- Distinguish observed, fused, predicted, occluded and absent samples. Store uncertainty for position, team, visibility and ball height. Never count interpolated positions as observed activity. Do not invent 22 players to fill a tactical diagram.

### Identity across 22 participants

[Current validation](PLAYER_EVIDENCE.md) covers fixture-scoped gaming handles, sliding lobby nameplates, two HUD layouts and per-player review clips.

**Lineup-first implementation.** Read the actual VPG fixture lineup and pre-match lobby before inferring names from gameplay. Initialize opening roles from that evidence and follow the visible radar markers. In-game EA IDs are optional supporting observations. Recheck evidence after cuts, crossings, player changes and restarts. The [first tracking report](LINEUP_TRACKING.md) separates lobby matches, role suggestions and observed track segments.

1. Start with anonymous tracklets scoped to a period and view. Associate by motion, team, control-marker appearance and synchronized radar correspondence. Filter spectators, referee and HUD artifacts. Estimate team independently of home/away shirt color assumptions.
2. Build an identity evidence table from verified pre-match lineup screens, readable overhead names, changing active-player plates, stable POV markers, post-match screens and analyst-confirmed aliases. Classify fixed POV plates separately. A fixed plate may identify the broadcaster after verification, never whichever player happens to be nearest the ball.
3. Match exact public handles and confirmed aliases to the fixture roster. Keep OCR alternatives and confusable character costs. Fuzzy matches propose candidates. Require independent observations across time, not adjacent duplicates. Kit embeddings identify teams more reliably than individuals wearing the same kit.
4. Solve an offline assignment over tracklets with an explicit unknown choice. Enforce one identity per simultaneous player and one player per identity across synchronized views. Allow the same person to reappear across non-overlapping cuts. Enforce appearance windows and preserve ambiguity when two players cross.
5. Calibrate confidence on held-out identity links. Apply a higher threshold to profile publication than to candidate suggestions. Split a track at a probable switch instead of assigning the whole match from two readings. Store player ID and supporting time range on every named event.
6. Add a correction interface to bind, split, merge or reject a track segment. Preview linked events and affected aggregates. A binding is fixture-scoped until separately verified as a reusable alias. Retain reversible edits through model reruns.

## 6. Build an event ledger before computing stats

Each observation has source time and quality. Each event references the observations that justify its actor, action and outcome. Keep start, contact and end timestamps separate. Use replay elapsed seconds for mechanical timing and clearly labeled game-clock values for match phases.

### Possession and changes of control

Use a constrained sequence model with states for dead ball, unknown, free ball, contested, pass or shot in flight, keeper possession and controlled by a particular player. Inputs include image-space foot distance normalized by player scale, pitch distance with uncertainty, ball motion relative to players, direction changes, ball visibility, marker evidence, sound timing and preceding/following touches. Audio is optional. Delay final assignment until the next action resolves when possible.

- **Controlled touch.** Require sustained control or a short contact supported by an incoming and outgoing trajectory. This second route captures first-time actions that the current persistence rule misses.
- **Regain.** The previous settled team loses possession and the other team establishes control in continuous open play. Record exactly one team change. Credit a winner only when identified. Separate interception, tackle with retained control, loose-ball recovery and keeper claim. Keep the challenger and final collector distinct.
- **Loss.** Record the last supported controller, attempted action and intended or visible receiver separately. A blocked pass recovered by the same team is not an opposition regain. A restart, period boundary, camera gap or unexplained teleport cannot create one. Record out-of-play losses separately.
- **Second ball.** Identify the initiating aerial duel, clearance, rebound or deflection. Follow the loose phase to the next controlled action. Record duel winner, collector, team retention and subsequent progression independently.
- **Transition.** Store field zone, pressure, cover visible at loss, next receiver, forward distance, shot or box entry and time to recovery. Initial five-second windows use source seconds. Stop at a stoppage, unknown gap or new change of possession. Sensitivity-test these thresholds on annotated footage.
- **Reconciliation.** Every supported open-play team regain has one corresponding opposing team loss. Named plus anonymous events must reconcile to team totals. Team possession shares use observed control time and show unknown time separately. Do not force agreement with the game's own calculation.

### Action and playstyle catalogue

| Family | What to publish when supported | Reasons to withhold detail |
|---|---|---|
| Receiving and carrying | First touch, direction, dwell, carry distance, progression, pressure, dribble attempts and retention | Ball occlusion, unclear defender engagement, unreliable geometry |
| Distribution | Passer, receiver, completion, forward progress, switches, wall passes, third-player combinations, lines bypassed, delivery zone | Unseen receiver, uncertain direction, sparse defensive line |
| Chance creation | Cross, cutback, through ball candidate, box entry, last completed pass leading directly to a shot | No verified subsequent shot means no key-pass credit |
| Finishing and GK | Shot origin, target, visible defenders, keeper displacement, save, rebound, claim and distribution | Scoreboard alone cannot identify shooter, assister or keeper error |
| Defending | Pressure attempt, closing lane, delay, tackle, interception, block, clearance, runner tracked, recoveries | Nearest defender alone is insufficient to identify responsibility |
| Movement | Checks short, overlaps, underlaps, runs behind, decoys as hypotheses, weak-side runs, recovery runs and support angles | Require relevant off-ball visibility and team direction |
| Set pieces | Restart type, delivery, target area, first contact, second ball, marking, counter exposure | Keep separate from open-play rates |
| Mechanics | First-time release, trajectory, power-bar reading, visible precision indicator, confirmed icon flash | Exact button sequences only from synchronized, authorized input evidence for that POV. No hidden build or perk claims. |

For a player profile report counts per verified game, per observed in-game minute and per opportunity as appropriate. Show both sample size and role. Build tendencies from distributions of receiving areas, release times, preferred outlets, pass direction, risk under pressure, off-ball choices and recovery behavior. Compare against same-role 11v11 peers by league, patch and team context. Use shrinkage for small samples. Keep raw observations visible. Withhold comparative labels until repeatability across different opponents is demonstrated.


## 7. Tactical analysis for competitive Clubs

Derive structure from the observed players in each phase. Maintain both sides of the match. Avoid forcing every team into Siege's formation. Separate possession buildup, progression, final third, transition, settled defense, press, set piece and unresolved periods. Use change points and role occupancy over time so a temporary recovery run cannot redefine a player's starting role.

| Question | Required computation | Evidence constraint |
|---|---|---|
| How does the opponent build? | GK and CB outlets, central versus wide exits, first two links, returns, side switches, direct balls and second-ball shape | Group by press faced and successful or failed exit |
| How do they create space? | Width, depth, line spacing, rotations, free receivers, opposing response and run timing | Identify which passing lanes were actually visible |
| How do they defend? | Press triggers on back pass, poor touch or wide receipt, lane closure, line height, weak-side movement and pressing outcome | Include bypassed presses and failed attempts in denominators |
| What happens at a turnover? | Shape before loss, players behind ball, cover and stagger, first press, runner release, time to box entry or recovery | Missing defenders make the count a visible minimum, never proof that cover was absent |
| Where does a repeated pattern work? | Compare matched situations, score states, formations, roles, opponent strength and successes versus failures | Provide examples and counterexamples from separate games |

For Siege's 3-1-4-2, measure the back three's depth spread, the CDM's protection, both CMs' distances and options, wide mids' runs behind and recovery, and both strikers' complementary movements. Check the transition to a defensive block from footage. Against a 3-5-2, explicitly track access to both opposing CDMs, who contests the first ball and who covers the second. Treat fewer than four behind the ball and greater than four metres of back-three stagger as candidate review flags only when coverage and scale are adequate. Validate their usefulness against consequences before scoring them.

### Sequence review and responsibility

For every supported goal, major turnover or high-value chance, retrieve the preceding buildup from the last stable phase and follow the outcome through recovery or restart. Start with roughly 12 seconds before and eight seconds after, expanding to include the true start. Include the score, roles, options available to the carrier, opponent reaction and relevant off-ball movement.

Assess team structure first, followed by off-ball options and coverage, the decision, visible execution and emergency response. Identify the first supported breakdown, contributing actions, the final defender's realistic options and alternative explanations. When the evidence does not establish a cause, ask a review question. Do not assign a negative rating to the player forced into emergency cover.

For recurring patterns, store the trigger, observed response, outcome, opportunities, successes, failures, timestamps and affected roles. A report might say that a side used the same exit in 7 of 12 observed high presses across three games. This is an example of report structure, not an observed Siege result. Detect rare patterns as candidates. Promote them to opponent tendencies only after testing across fixtures.

### Advanced metrics

Start with explainable zone progression, pressure outcomes and transitions. Keep existing xG, xT, VAEP, pitch control and PPDA proxies marked experimental. Train game-specific shot probabilities only after collecting positive and negative outcomes, using angle, distance, visible blocker positions, human GK displacement, shot type and patch. Test calibration by type and score state. Estimate action value from changes in subsequent scoring and conceding probability on disjoint matches. Suppress values when they do not outperform a simple baseline. Never mix these with official rankings by default.

## 8. Data model, evidence and corrections

Extend the existing SQLite schema with additive, versioned migrations. Preserve legacy runs and the existing viewer format during transition. The following are proposed logical tables.

| Entity | Key and essential columns |
|---|---|
| fixture_revision | match_id, revision, league, season, kickoff_utc, club IDs, status, score, payload hash, fetched_at |
| appearances | match_id, side, vpg_user_id, interval, role, source, validation status |
| alias_evidence | public alias, participant_id, scope, validity interval, verification method, evidence_id |
| media_source and match_window | provider, stable source ID, match_id, view, period, start_ms, end_ms, match confidence, access state |
| clock_anchor | window_id, source_ms, period, game_clock_ms, score, confidence, discontinuity |
| job and stage_attempt | unique stage key, dependencies, priority, attempt, lease token, checkpoint, failure code, timings |
| analysis_run | run_id, match_id, source signature, configuration hash, model versions, schema version, coverage, active revision |
| tracklet and assignment | tracklet_id, view, time range, team, candidate player ID, identity confidence, evidence references |
| event and participant | event_id, run_id, parent event, type, outcome, time range, coordinates, actor/receiver/challenger, confidence by field |
| evidence and correction | immutable source references, observed values, previous value, edit, reason, revision, superseded flag |
| metric and aggregate | subject type, stable ID, match scope, metric version, value, support, opportunity count, coverage, uncertainty |

- Keep high-frequency coordinates and cropped features outside SQLite in compressed, time-partitioned Arrow or Parquet files. Use typed arrays and visibility masks. Store a manifest with hashes and indices so the viewer loads only the selected interval. Keep a compatibility export for `match_analysis.json`, overlays and pitch control.
- Compute stage keys from source ID and exact window, relevant upstream hashes, model weights, preprocessing, configuration, operator corrections and schema. An alias correction invalidates identity-dependent events and summaries. A prose change invalidates only the summary. A revised score triggers fixture revalidation.
- Write a temporary immutable run directory, validate hashes and invariants, then publish the active revision pointer and derived rows in one SQLite transaction. Readers use only committed revisions. Recover orphaned directories after restart. Never double-count multiple views or superseded runs.
- Store coverage per period, side, player, action family and zone. Distinguish no opportunity, observed zero, unavailable, ambiguous and below threshold. Show raw local IDs for unresolved tracks.
- Keep provider links and timecodes, compact observations and approved annotations. Delete temporary footage after processing and verify cleanup, including restart recovery. Do not delete user originals. Retain training images or replay clips only under an explicit retention setting and appropriate source permissions. Expired media must be labeled unavailable. Do not retain account credentials in the database, raw public profile responses or unrelated personal fields.
- Measure compressed bytes per analyzed minute on the pilot. At 3,554 matches, even 20 MB per match means about 71 GB. Set configurable quotas and a disk reserve before backfill. Evict reproducible caches first. Pause intake before a storage failure.

## 9. Training and evaluation

### Data acquisition and labels

1. **Pilot.** Select 30 original competitive 11v11 fixtures across all ten leagues where footage is available. Include both halves, changing cameras, similar kits, poor bitrates, different HUD languages, faded radar, multiple fixtures per stream and examples with two POVs. Include negative examples such as lobbies, replays and wrong fixtures. Record sampling bias.
2. **Dense truth.** Fully label six pilot matches for control changes, passes, shots, stoppages and visible identity intervals. Label representative sequences in the other 24, including randomly selected quiet play and disputed actions. Sample approximately 3,000 diverse keyframes for pitch, radar, ball, markers and kits. Interpolate only to suggest labels for review.
3. **Scale.** Start a separate locked evaluation set of at least 20 additional full games with at least two from each league where possible. Expand training toward 100–200 matches only as error analysis warrants. These are starting sizes, not a guarantee of statistical power. Add rare examples until each public metric meets its own evidence requirement.
4. **Annotation workflow.** Build a local hotkey editor for time, actor, receiver, action, result, visibility, uncertainty and evidence source. Allow track interpolation and cross-view alignment. Double-label at least 20% of evaluation sequences and adjudicate disagreements. Time the first two fixtures before estimating labeling labor. Record label provenance and annotator agreement.
5. **Weak supervision.** Reuse `fc27_cv_analytics/auto_dataset.py`, synchronized voluntary controller logs, public on-screen inputs and reliable score changes as suggestions only. The existing harvester uses heuristics for ambiguous clearances, first-time passes and precision. A button press may be cancelled or delayed. Align inputs to visible contacts and verify outcomes. Do not use the same overlay as both target generator and model input when evaluating generalization to overlay-free feeds.
6. **Prevent leakage.** Keep all halves, crops, augmentations, reuploads, alternate views and adjacent clips of one match in the same split. Reserve unseen broadcasters and clubs, plus a future-patch test. Replace the old shuffled-window validation. Use the already inspected ACG–DP footage for development only.
7. **Active learning.** Prioritize disagreements between radar and camera, ID switches, novel overlays, uncertain duel outcomes, weakly represented leagues and high-impact false positives. Include a random sample of confident predictions to uncover silent failures. Never auto-promote a model trained on its own predictions.

### Proposed release gates

These are product targets to validate or revise after the pilot. They are not measured performance. Evaluate events with one-to-one matching by fixture, period, event family and source-time tolerance. Score team correctness and named actor correctness separately. Report confidence intervals clustered by match, coverage at the chosen threshold and per-league breakdowns. No release on a tiny sample or on high precision achieved by suppressing almost everything.

| Capability | Initial target on held-out footage | Failure behavior |
|---|---|---|
| Inventory | 100% reconciliation of eligible fixture IDs, no duplicate active runs | Alert and repair |
| Fixture binding | ≥99.5% precision, ≥95% recall among known accessible complete sources | Review ambiguous windows |
| Synchronization | 95th percentile contact alignment error ≤0.5 source seconds for fused views | Use best single view |
| Ball | ≥90% visible-ball recall within one annotated ball diameter, false positives measured on invisible frames | Mark unknown and reprocess |
| Team geometry | Median position error ≤1.5 m and 95th percentile ≤4 m on calibrated examples. At least 8 observed players per side on ≥75% of live time for full-shape claims | Restrict output to reliably visible regions |
| Identity | ≥99% published named-event precision and ≥80% of independently nameable events linked. Also report named share of all actions and minutes per player. | Keep anonymous or require review |
| Possession | ≥95% team-regain precision, ≥85% recall within ±1 source second, correct side, and named regain mean absolute error ≤1 per fully observed player-match | Withhold unsupported personal totals |
| Passing | ≥90% F1 for pass detection and ≥95% outcome precision on resolved passes. Report receiver accuracy and unresolved fraction. | Publish only validated levels |
| Mechanics | ≥90% precision per displayed subtype, report recall and confusion against parent action | Fall back to broad action |
| Tactical findings | ≥90% of sampled factual claims supported by independent reviewers, 100% valid evidence references | Keep as review candidates |
| Runtime | Measured throughput clears the agreed daily budget with allowance for gameplay, no duplicate writes, no leaked temporary media | Keep deeper stages pending and surface ETA |

Use large enough independent samples for rare errors. For example, even zero mistakes in 20 bindings cannot demonstrate 99.5% precision. Roughly 600 independent error-free decisions are needed for a one-sided 95% lower bound around 99.5% under a simple binomial model. Correlated matches require more care. Keep automatic binding provisional until enough verified decisions exist.

Measure detection precision and recall, track fragmentation, identity switches per player-minute, IDF1, spatial error and team-aware game-state accuracy. Use [SoccerNet-GSR](https://arxiv.org/abs/2404.11335) as a reference for joint localization and identity evaluation. Calibrate probabilities on validation data using reliability diagrams, Brier score and error versus coverage curves. Re-evaluate after every significant game patch, HUD update or model change.

### Test suite and experiment design

- Unit tests cover scoring changes, reordered VPG pages, duplicate users, zero IDs, team renames, clock resets, missing halves, fixed HUD plates, player crossings, anonymous receivers, rebounds, own goals, simultaneous contacts and aerial second balls.
- Integration fixtures cover one stream with several games, one game with several sources, partial audio, missing radar, duplicate fixture revisions and a valid short-handed lineup. Include a test where all identity evidence is removed. No player should be named.
- Compare camera only, radar only, fused, fused with HUD, second view and optional temporal refinement on the same fixtures. Compare dense detection against adaptive sampling on missed events as well as time saved. Keep the simplest configuration that meets each gate.
- Replay a representative 188-fixture night with mocked provider latencies, rate limits, interrupted downloads, process termination, low disk space, a game launch and a cancelled job. Run a 24-hour soak test. Compare database totals, active revisions, temporary storage and restart behavior before and after.


## 10. Optimize and operate on the RTX 4070 Ti

1. Instrument wall time including startup, network wait, decoding, preprocessing, host-to-device copies, each model, association, export and publication. Record p50/p95 latency, real-time factor, CPU load, RAM, VRAM and disk per game. Separate cold starts and warm runs.
2. Benchmark the same 10 varied full matches with the existing pipeline, a persistent FP16 worker, radar-first adaptive sampling, a smaller detector and optional ONNX Runtime or TensorRT engines. Use the [NVIDIA benchmarking guidance](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/benchmarking.html). Record hardware, driver, runtime, batch size, precision and input shape. Verify numerical and event-level parity before switching runtime.
3. Start with small fixed-shape batches, asynchronous copies, bounded queues and overlapping decode. Keep only the working set on the GPU. Use an initial VRAM budget of 9 GB on the 12 GB card and measure spikes. On out-of-memory, reduce the batch, retry the chunk once, then surface failure. Never silently change sample density or precision.
4. Work in 30–60-second chunks with context overlap covering the longest model receptive field. Use deterministic ownership of boundary events. Checkpoint clock state, tracker state and source position. Stitch offline across chunks before assigning final identities.
5. Keep bulk inference independent of prose generation. If a local summarizer is justified, benchmark a small quantized model after unloading vision weights. Feed only structured evidence and examples. Verify all numbers, actor names and references programmatically. Reject inconsistent prose and render the deterministic report.
6. If a second machine is needed, retain the database on the coordinator. Distribute immutable jobs with expiring leases and checksummed artifacts. Workers return results to the coordinator. Never share a writable SQLite database over the network.

### Service objectives and dashboard

- Show separate timestamps for last successful fixture sync, last lineup refresh, archive availability, analysis start and last published report. Live means live progress and recurring discovery. A completed VOD cannot be promised at kickoff.
- Track the weekly funnel per league from eligible fixtures through searched, accessible, correct fixture, complete halves, usable team evidence, named minutes and validated individual metrics. Display the exact denominator at each step.
- Initial objectives are discovery within 15 minutes of the result appearing upstream during active sync, a first source check within 30 minutes when the app is available and a priority report within 30 minutes of usable footage becoming available while the GPU is free. Track provider delay and gaming pause separately. Measure p95 rather than promising those times now.
- Show estimated completion time from observed worker throughput and queue age. Flag stale sync after two missed cycles, stuck leases, unexpected zero rates, declining scoreboard recognition, excessive anonymous tracks, growing backlog and rising disk usage. Provide pause, retry, skip, rebind, change source and reprocess controls.

## 11. Studio integration and rollout

### Product surfaces

- **Competitions.** Each fixture shows source availability, halves present, lineup state and the strongest supported report. All 22 expected slots appear when appropriate. Keep unresolved slots visibly separate from named players.
- **Match Room.** Synchronize replay links, radar, events and the game clock. Filter by actor, recipient, pressure, zone, phase and confidence. Click any metric to see contributing actions. Show excluded sequences and their reasons. Provide a decision trail for corrections.
- **Player.** Separate VPG values, on-screen game values and reconstructed estimates. Show named time, opportunities, uncertainty, linked examples, typical roles and tendencies that hold across multiple matches. Aggregate by stable participant ID, excluding anonymous and superseded rows.
- **Opponent.** Compare recent and season samples, role changes, patterns per opportunity, press triggers, common routes, transition exposures and set pieces. Provide concrete countermeasures as hypotheses tied to examples. Keep tactical reports separate from individual blame.
- **Review inbox.** Rank uncertain matches and edits by likely impact. A single corrected team mapping or alias can resolve many downstream events. Let the analyst approve the evidence at the narrowest applicable scope.

### Code ownership and migration

| Existing area | Proposed change |
|---|---|
| `siege-studio/src/main.rs`, `src/vpg_api.rs` | Extract supervisor, progress transport and one sync owner. Keep UI responsive and retain existing league settings. |
| `src/db.rs`, `src/runs.rs`, `ui/app.slint` | Add versioned migrations, stable-ID profile reads, evidence and status views, time-indexed loading and review tools. |
| `siege_ai_v2/fixtures.py`, `auto_queue.py`, `hls_streamer.py` | Split provider adapters, discovery, retry, lease and media lifecycle responsibilities. |
| `coverage.py`, `stage0_ingest.py`, `stage1_calibration.py` | Period-aware time map, scene segmentation, source alignment and spatial quality checks. |
| `stage2_detectors.py`, `stage3_tracker.py`, `stage4_identity.py` | Separate radar, camera, ball and identity evidence. Add tracklet assignment and calibration. |
| `possession.py`, `stage5_spotting.py`, `stage6_tactics.py` | Shared event ledger, event ownership, phase windows, opportunity denominators and evidence-based analytics. |
| `pipeline.py`, `stage7_analyst.py` | Stage contracts, versioned artifacts, publication checks, deterministic analysis and optional validated summaries. |
| `fc27_cv_analytics` | Reuse relevant input tools and compare existing trackers. Isolate training, labeling and evaluation from production. |

### Delivery order and indicative effort

Estimates assume one experienced developer with access to an 11v11 reviewer and suitable authorized footage. These are engineering ranges, excluding annotation labor, waiting for sources and hardware upgrades. Re-estimate after the first pilot. Each phase has a stopping condition.

| Phase | Effort | Deliverable and exit criterion |
|---|---:|---|
| 0. Baseline and safety | 3–5 days | Snapshot code, database and model versions. Reproduce the baseline and secure a repeatable reference set. Verify restoration on a copy. |
| 1. Data and discovery | 1–2 weeks | Audit 100 fixture records, repair lineup import, introduce source catalogues and timeline alignment. Reconcile all leagues and expose missing reasons. |
| 2. Runtime and annotation | 2–3 weeks | Persistent worker, leased jobs, evidence store and correction UI. Recover from forced interruption without duplicate results. Time annotation and lock test splits. |
| 3. Match reconstruction | 3–5 weeks | Radar, team, calibration, ball, tracking and identity comparisons. Release team-only analysis for passing fixtures. Gate named tracks separately. |
| 4. Possession and actions | 2–4 weeks | Produce traceable regains, losses, second balls, pass outcomes, carries and runs. Pass event gates against independently labeled footage. |
| 5. Scouting reports | 2–4 weeks | Both-team tactics, individual profiles, opponent reports, reviewed mechanics and evidence links. Verify every published metric drills down to its contributing events. |
| 6. Optimization and rollout | 1–3 weeks | Run the load test, measure peak-night capacity, validate migration and rollback, then expand publication across leagues. |

That is roughly **12–22 engineering weeks** if done sequentially. The first useful release is fixture and footage coverage with reliable review links. The hardest uncertainty is how much player identity evidence existing broadcasts actually contain. If the pilot shows a low ceiling, prioritize additional authorized POVs, verified roster screens and an optional recording guide for cooperating clubs before spending more compute on appearance models.

### Release and rollback

1. Freeze the current executable, Python code, schema, model hashes and benchmark results together. The previous binary and database alone do not restore the Python worker.
2. Run the new pipeline in shadow mode against a separate database copy and run directory. Keep current league inventory active. Compare old and new results per match without adding either twice to profiles.
3. Enable validated reporting first for Siege and one non-Siege league with different overlays. Then expand to a representative mixed group and finally all ten. Gate each action family and player attribution separately. Keep every league in discovery throughout.
4. Store release flags for source binding, model version, profile publication, tactical estimates and summaries. On regression, switch the active revision pointer back, quarantine affected reports and replay only invalidated stages. Preserve corrections and newly synchronized fixtures.
5. After rollout, review the error queue weekly and run a patch-specific smoke set whenever gameplay or HUD changes. Retrain only when comparison against frozen data and newly reviewed examples justifies promotion.

## 12. First implementation backlog

| Order | Work item | Acceptance test |
|---|---|---|
| 1 | Freeze current versions and add the read-only coverage audit | Reproduce the fixture and lineup table, record query time and explain every difference |
| 2 | Diagnose the 100-fixture lineup sample | Every gap has a classified cause, an importer test or a recorded upstream limitation |
| 3 | Create a full-match benchmark manifest and annotation schema | No source leakage between splits. Stable game clocks, fixture IDs, view links and adjudicated examples |
| 4 | Add stage timing and coverage diagnostics | Identify where tracks are lost and where time is spent for each representative broadcast |
| 5 | Verify multi-game window matching and post-match screen recovery | Correctly reject wrong games, bind both halves and preserve on-screen stats with provenance |
| 6 | Build the persistent worker and safe restart path | Resume at a chunk boundary after interruption with a single active result |
| 7 | Compare radar-only, camera-only and fused tracking | Report position error, identity switches, observed time, missed duels and cost for identical fixtures |
| 8 | Deliver the first end-to-end regain review | A reviewer can inspect, correct and republish a turnover and see the change reflected once in every affected report |

**Repair the data joins first.** Establish trustworthy labels, recover the ball and participants, validate possession, then add richer roles, mechanics and language. This makes the first engineering cycle useful even if a particular broadcaster never exposes enough information for 22-player attribution.

