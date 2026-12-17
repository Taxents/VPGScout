# Siege Studio engineering review

**Decision requested** — Design a way to turn an entire VPG matchday into accurate, searchable FC 27 Clubs 11v11 scouting data as quickly as possible. Assess whether a 100× throughput gain is feasible, define which results can arrive when, and give the owner a technical plan with costs, accuracy evidence and failure behavior.

**Snapshot** — 14 December 2026, Windows development workspace. The last review checks took place around 17:30 UTC. Implementation stopped at the owner's request. Two already-running tests finished in isolated copies. This is a review brief. No solution has been selected for the next implementation. Return a proposal before making further changes.

## 1. Read this first

The main product is a scouting database. A recruiter searches for a team or player, filters by league, role and attributes, and sees how the player actually plays in competitive 11v11. A match replay is useful to audit an observation. The desired unit of output is a decision about a player or team, supported by traceable evidence.

The current system can ingest reports much faster than it can interpret footage. There is also a second, independent bottleneck. A smooth, anonymous path often cannot be tied to a real person strongly enough to publish an individual statistic. Optimizing frames per second alone could leave the recruiter with the same sparse profile.

| Finding | What it means for the design |
| --- | --- |
| On 7 December the ten tracked leagues had 218 completed fixtures, 43 administrative results and 175 played matches. Two kickoff groups contained 68 and 66 played matches. | The load arrives in bursts. A daily average conceals the peak queue. |
| A paced public reader checked 163 full reports in 83.34 seconds across two historical dates. A separate offline replay of 175 matches took 42.54 seconds including five native index refreshes. | Fast publication of reported facts is plausible. Neither measurement is an end-to-end live matchday trial. |
| Six successful Balanced video jobs averaged 1,024.2 s each. Two matched experiments using shared frames took 548.2 and 614.2 s. | The paired reduction is 41.8%. At the experimental mean, one worker would take 28 h 15 min for 175 successful videos, before failures and waiting. |
| A 100× speedup over the six-run mean would allow 10.24 worker-seconds per successfully processed recording. | This is about 352 matches/hour. The two-run experimental mean still needs about a 57× increase in throughput. |
| Across 18 stored timelines, all 22 players and the ball had usable positions at 89.41% of active ticks. All 23 were directly observed together at 9.38%. | An interpolated position, a direct measurement, a stable identity and a verified action are four different claims. Continuous supported tracking remains unsolved. |
| In the 17-match profile experiment, 232 unique participants were listed. Only 107 had qualifying focused video observations. Two of 34 goalkeeper appearances had any such event. | A faster reconstruction still has limited scouting value if it cannot identify the actor or count the opportunities. |
| One faster run had exactly the same 4,320 supported ticks and zero detected jumps as its reference. Three player summaries changed. | Treat identity, spatial accuracy and scouting outcomes as separate acceptance criteria. The regression case is in section 9. |

### Navigation

| Question | Section |
| --- | --- |
| Which files and results belong together? | [2. Versions and test populations](#2-versions-and-test-populations) |
| What does the product require? | [3. Product and evidence contract](#3-product-and-evidence-contract) |
| How does a fixture reach search? | [4. Runtime and data flow](#4-runtime-and-data-flow), [5. VPG ingestion](#5-vpg-ingestion-identity-keys-and-the-search-index), [6. Source discovery](#6-finding-and-verifying-public-footage) |
| How is video turned into tracks? | [7. Image processing](#7-image-processing-and-shared-work) and [8. Reconstruction](#8-reconstruction-of-both-elevens-and-the-ball) |
| How reliable is the tracking? | [9. Quality gates and failure cases](#9-quality-gates-measured-gaps-and-regressions) |
| How do observations become player claims? | [10. Attribution](#10-from-anonymous-motion-to-a-player-action), [11. Role statistics](#11-role-statistics-chance-value-and-clips) and [12. Ratings and interface](#12-rating-model-search-and-presentation) |
| What are the actual costs? | [13. Timing ledger](#13-timing-ledger) and [14. Capacity and storage](#14-capacity-and-storage-model) |
| What must a new plan resolve? | [15. Issue register](#15-issue-register-for-the-design-review), [16. Design questions](#16-design-questions-for-the-next-agent) and [17. Evaluation protocol](#17-evaluation-protocol-for-a-proposed-solution) |
| Which local artifacts back these numbers? | [18. Evidence map and review instructions](#18-evidence-map-and-review-instructions) |

**Fastest route for a reviewer.** Read the two matched regressions in [section 9](#9-quality-gates-measured-gaps-and-regressions), the timing and capacity figures in [sections 13](#13-timing-ledger) and [14](#14-capacity-and-storage-model), then the [28 known issues](#15-issue-register-for-the-design-review) and [requested proposal](#16-design-questions-for-the-next-agent). Use [section 18](#18-evidence-map-and-review-instructions) to trace any disputed figure. No application changes are needed for this review.

**Terminology.** A *fixture* is one scheduled contest. A *VOD* is a recorded broadcast that can hold several fixtures. A *view* is one perspective on a fixture. The *HUD* is the in-game display, including the radar. A *tick* is one sixth of a source second. A *slot* is a path assigned to one member of a side. A *VPG account* identifies a participant in the league database. Matching the two is a separate inference. A *focused event* is a selected, attributed action that passed the current rules for a player profile. The rules have yet to be validated against independent labels.

## 2. Versions and test populations

The workspace root is `C:/Users/taxen/Documents/FC 27 RESEARCH`. In this document `app/` means [siege-studio](./), `engine/` means [siege_ai_v2](../siege_ai_v2/) and `lab/` means [the isolated validation directory](validation/attribution-20261214/). All database counts below are snapshot counts. There is no single release containing every experiment.

| Artifact | Verified state at handoff | How to interpret it |
| --- | --- | --- |
| `app/dist/siege-studio-history.exe` | SHA-256 prefix `291e9c6c32e0a3ba`, built 11:29 UTC | Installed scouting binary referenced by [SCOUTING_RELEASE.md](SCOUTING_RELEASE.md). The earlier `dist/siege-studio.exe` remains separate. |
| `app/target/release/siege-studio.exe` | Prefix `de220fb68ff31ea2`, built 16:20 UTC | Later uninstalled native build used for the index timing. Source changes continued afterward. |
| `app/src/`, `app/ui/` and `engine/` | Working source at the pause | Includes experimental changes. The executable invokes a Python module from the project, so an older executable can encounter newer worker code. A binary hash alone cannot reproduce a run. |
| `app/dist/data/vpg_intelligence.sqlite` | 5,111 fixtures, 25,149 player-match rows, 2,515 rating rows, 12 active reconstructions, 4,333 queue records | Live user state. One saved squad plan. No validation database was promoted over it. |
| `lab/automatic/data/` | Same earlier VPG snapshot, 156 channel rows, 144 catalogue records, 18 active reconstructions and 18 summaries | Baseline for tracking. Only two summaries contain the latest `focus` section. Its manually arranged benchmark queue does not represent live priorities. |
| `lab/season/data/` | 5,122 fixtures, 81,136 player-match rows, 28,796 leaderboard rows in 100 snapshots | Expanded ingestion experiment. The inherited 2,515 rating rows are stale relative to these inputs. |
| `lab/design/data/` | 5,111 fixtures, 80,993 player-match rows, 4,731 rating rows, 6,427 role rows, 15,466 league rows, 17 summaries with `focus` | Native UI and attribution experiment. Includes copied report material. A report copy is distinct from an installed, active reconstruction. |
| `lab/stage/data/` | Separate accepted candidate 1664625 | Do not add it to the 18-match denominator or count duplicate archives twice. |
| `lab/speed/full-fast-1/data/` and `full-fast-2/data/` | One separately processed match in each, with copied database/catalogue context and fresh local measurement directories | Matched timing comparisons. Each generated reports against a much smaller report collection than the earlier full directory. |
| `lab/matchday/` | Separate VPG verification data and historical replays under `test1/data/` and `test2/data/` | Offline resets were confined to disposable copies. Their result rows and queue states are synthetic replays of actual reports. |

The file [HANDOFF.md](HANDOFF.md) describes the earlier 13 December state. [PRODUCT_PLAN.md](PRODUCT_PLAN.md), [AUTOMATED_SCOUTING_PLAN.md](AUTOMATED_SCOUTING_PLAN.md), [PLAYER_SCOUTING_RESULTS.md](PLAYER_SCOUTING_RESULTS.md) and [RECOVERY_LOG.md](RECOVERY_LOG.md) preserve useful design decisions and historical baselines. Their numbers refer to different test sets. The owner's latest instructions and observed code take precedence over older proposals.

**Important distinction for anyone auditing the figures.** The 12 installed matches contain 186 distinct participant accounts and 4,120 moments. The 18-match tracking copy has 234 accounts and 5,690 moments. The 17-match profile copy has 232 accounts and 5,415 moments. A moment can concern a whole team or an anonymous player. Do not divide moment counts by account counts to estimate individual evidence.

## 3. Product and evidence contract

1. **Coverage.** Track all configured leagues, teams and players. Make current season totals and every applicable league visible, with per-league filtering and an all-leagues view. Preserve multi-position appearances. A missing historical league stays blank. Treat unreported fields separately from real zeroes.
2. **Player search.** Support primary position only and any position played, league, role, multiple thresholds, all/any logic, saved searches and comparisons. A secondary CDM is evaluated on their CDM sample when that role is selected. Provide concise, role-specific 1–20 attributes, playstyle, strengths and weaknesses. Leave unsupported fields empty.
3. **11v11 context.** Use roles as they occur in Clubs. A wide centre-back in a three is routinely exposed in the channel. The central defender may provide emergency cover. A defensive midfielder can screen a lane without making a tackle. Separate the initial loss, the first defender, the recovery runner and the player who eventually wins the ball.
4. **Video.** The aspiration is continuous, stable tracking of both elevens and the ball through active play. Use any method that meets the accuracy and speed requirement. Pitch, radar, whole-match inference and multiple streams were ideas from the owner. The owner has given the engineering team discretion over the method. The recording is usually available offline, so evidence from before and after an event is usable.
5. **Evidence.** A position may be estimated. A named tackle, goal, missed runner or negative attribute needs independent support for the person, the action and the opportunity. Keep the fixture, source time, observation, inference, sample size and revision recoverable. A missing source must leave the player's legitimate VPG evidence usable.
6. **Presentation.** The native product should be compact and consistent, with clear hierarchy, league dropdowns, persistent squads and unobtrusive empty states. The owner wants strong current-season weight. Offer up to three exceptional clips per person across all roles and leagues, with low storage use. No routine video library on player cards. Team replay and synchronized overlays remain useful for verification.
7. **Operation.** Background processing is intended to run automatically while the desktop is open, respect game activity, resume safely and expose failures. Public recordings can be missing, delayed, mislabeled, incomplete or restricted. Do not infer access, upload data, or assume a cloud budget. Existing local-first operation is the baseline.

**Four delivery times matter.** Record when the provider exposes a result, when its verified VPG facts are searchable, when a public source becomes usable, and when its video evidence is searchable. A job may reach the second milestone and never have a usable recording. The owner has asked about 100×. This review uses 175 games in 30 minutes as a sizing example. The owner has not set a separate batch deadline.

## 4. Runtime and data flow

### What runs where

The native Windows process is Rust with Slint. [main.rs](src/main.rs) owns startup, tabs, background threads and hidden Python child processes. [db.rs](src/db.rs) opens SQLite, implements search and reports queue state. [app.slint](ui/app.slint) contains the screen layouts. The engine is Python with FFmpeg, OpenCV, PyTorch/CUDA, ONNX Runtime, NumPy and SciPy. It also produces local HTML/JavaScript evidence, team and recruitment views. A browser page, a Rust index row and a Python report are separate products that can have different revisions.

~~~text
enabled VPG leagues
    -> fixture inventory -> verified result and participant rows -> native rating/index refresh
    -> standings and ranking snapshots -------------------------> season totals and attributes
    -> automatic queue (full_vod only)
         -> participant and club channel catalogue -> candidate broadcast(s)
         -> scoreboard and lineup binding -> preview radar/live mask -> camera measurements
         -> primary solution -> additional signals and pitch fits -> joint solution -> admission
         -> event/control inference -> person and role evidence -> integrity checks
         -> fixture report -> directory, observations, review packages -> native cache invalidation
~~~

There are two important clocks in [the native loop](src/main.rs#L3066). The scanner and automatic video worker run on different threads. Both inspect shutdown and automatic-mode flags about every three seconds. The scanner thread also handles explicit queued requests, so manual work can postpone another scan. The automatic worker waits for the results check and a queue permit, yields to explicit requests, and launches one `python -m siege_ai_v2.auto_queue --action scout-next` process. The older `process-next` path remains in [auto_queue.py](../siege_ai_v2/auto_queue.py). Tests of one path cannot certify the other.

A successful process exit by itself has little meaning. The desktop parses the `SCOUT_RESULT` record and checks `status == DONE`. It invalidates video caches and refreshes the visible rows. The expensive native `rating::refresh_ratings` calculation is triggered by startup and VPG refresh, separately from video completion. The queue's “Player reports and search updated” message is insufficient proof that every independent index and an already-open card or browser tab reflect the newest data.

### Ownership, interruption and publication

- [queue_lease.py](../siege_ai_v2/queue_lease.py) maintains an exclusive database worker lock, per-job ownership tokens, an expiry and a fingerprint of the fixture, source and participants. Claiming a job is transactional. The worker checks its token and inputs again while working and before completing the row. The expiry is 45 minutes. A heartbeat renews it.
- [scouting_dispatch.Progress](../siege_ai_v2/scouting_dispatch.py#L257) runs the game guard, checks ownership and input consistency, and updates status. Ordinary callbacks are gated to roughly two seconds, with a service update at least every 30 seconds when callbacks continue. Eco, Balanced and Full add checkpoint idle factors of 0.32, 0.05 and 0, capped at two seconds per pause. The detector cadence stays fixed.
- The worker pauses when FC is running or the guard cannot establish a safe state. A fresh video attempt requires at least 5 GiB free disk. The CUDA guard checks PyTorch reserved memory against 9 GiB. Those checks do not measure total process memory or the space needed for a season.
- [scouting_intake.execute](../siege_ai_v2/scouting_intake.py#L428) takes a second lock scoped to the registered recording. A source folder records attempts, elapsed seconds, end time and peak reserved GPU bytes. Completed minute blocks can survive interruption. Candidate timelines have independent content-derived revisions. Publication also involves report directories, a jobs database, active pointers and the VPG queue.
- [scouting_pipeline.py](../siege_ai_v2/scouting_pipeline.py) checks measurements, names, controller evidence and reports before rebuilding the recruitment directory and preparing control and blind-review samples. Generating a review package does not mean a human reviewed it. A match with no assessment windows can have a report. Recognition or publication failures must remain distinguishable from missing footage.

**Concurrency consequence.** The current exclusive worker lock and shared directory writers make running many copies against the same database unsafe or ineffective. Multiple machines would need explicit ownership, immutable inputs, a merge protocol, conflict handling and a single authority for publishing each fixture revision. No distributed runner is installed.

**Observed stale state.** The live snapshot shows 3,523 queued, 775 default skips, 33 waiting for a recording, one review and one processing row. Fixture 1664584 has a recorded expiry of 01:51:21 UTC on 14 December, long before this snapshot. Its stale row is not evidence that a worker is still running. No lease was cleared for this review. A queue count is also a poor estimate of the number of processable videos.

## 5. VPG ingestion, identity keys and the search index

### Fixture and roster ingestion

[fixtures.py](../siege_ai_v2/fixtures.py) fetches completed and scheduled pages for the enabled league and season. VPG can reorder results that share a kickoff. The pager walks back to the beginning of a trailing kickoff group and verifies counts and unique IDs. A complete inventory can reconcile removed fixtures. A short live poll cannot safely remove old fixtures. A regular scan can reuse an unchanged first-page fingerprint and total for up to six hours. Manual synchronization can force a full check. A hidden correction on a later page with an unchanged total can stay undetected until a full scan.

[scouting_matchday.py](../siege_ai_v2/scouting_matchday.py) limits the short poll to current-season scheduled or incomplete played fixtures between eight minutes and four hours after kickoff. It checks the newest completed pages of affected leagues, prioritizes Siege, and fetches missing player data in batches of at most 36. Recent partial or empty lineups can be retried after four minutes. Other cases follow the general retry policy. The desktop source checks for a matchday about every 90 seconds while active, with a 30-second delay after a pause. The regular scan has a 15-minute cadence.

**Integration gap at the pause.** The latest Python batch returns `more`. The Rust loop has no fast follow-up for that flag. The replay harness called successive batches directly. In the actual loop, five batches could incur four additional scheduling gaps. A poll that overlaps the regular scan or manual work can be later still. The last changes to `scouting_feed.py`, `auto_queue.py`, `fixtures.py` and `scouting_matchday.py` are working files. The individual reader and offline replay were tested. The combined shipped desktop path was never validated.

[scouting_feed.Session](../siege_ai_v2/scouting_feed.py) reuses one HTTPS connection per scan with requests spaced at least 250 ms apart at dispatch. It respects a shared SQLite cooldown for HTTP 429 and 503, honors Retry-After, reconnects once on a broken reused connection and uses the existing urllib transport for configured HTTPS proxies. It does not impose a single requests-per-second budget across every process. A network failure, provider cooldown or partial result must remain distinguishable from a genuine zero.

The fixture list alone lacks the participant IDs, formation and reported-side detail required for attribution. [lineups.hydrate](../siege_ai_v2/lineups.py#L147) therefore requests `matches/{id}/` and `matches/{id}/data/`. HTTP finishes before the SQLite writer transaction. The validator checks match ID, league, season, completed status, score, team IDs, reported sides, positive unique user IDs, handle collisions, numeric ranges and side sizes. It rechecks fixture context and competing observations inside the write lock.

A verified one-sided submission can contribute that side's reports. It cannot certify 22 participants. A mismatch can leave an archived revision in `lineup_revisions` and a diagnostic in `lineup_health`. The merge fills missing participants, repairs tightly constrained placeholder IDs/team spacing and corrects score context. It generally preserves previous individual statistics on existing records. A later correction to a specific action count may therefore need explicit reconciliation. Treat source revisions as potentially conflicting observations.

### Which numbers reach a player

- The stable join is `vpg_user_id` with fixture and club membership. A VPG username, EA handle, shirt label and Twitch login are distinct. Alias collisions can prevent a join. An account may change team and role during a season.
- [scouting_sample.sql](../siege_ai_v2/scouting_sample.sql) filters out forfeits, future results and invalid account IDs. It checks duplicate identities, actual home/away linkage, score mismatch and impossible aggregate goals or assists. It distinguishes lineup conflicts, score conflicts, invalid grades, unreported grades and observed grades. A valid grade by itself cannot establish a count of passes or tackles.
- Of 81,136 season rows, 13,411 lacked a linked fixture. Joining to completed, non-forfeit fixtures gave 66,942 rows. At the snapshot time `scouting_sample.sql` excluded a further 62 rows flagged as forfeits on the player side, 24 without a positive account ID and 22 with a future scheduled kickoff. Of the **66,834** remaining, 58,087 were classified as observed across 3,639 accounts, 7,324 unreported, 1,380 score conflicts and 43 lineup conflicts. The native ledger applies further role, season and field checks. The time filter is relative to the query clock.
- A populated report can contain a meaningful zero. An all-zero action line alongside a grade may mean the statistic was never entered. Rates use each field's usable count. Conversion and keeper shot stopping require paired numerator and denominator observations. Keeper goals conceded require two full sides, one keeper per side, no keeper red card, compatible clean-sheet and score evidence, saves and a matching opponent goal total. Own goals, substitutions and partial reports can make that proxy unreliable.
- [scouting_roles.sql](src/scouting_roles.sql) and [scouting_matchups.py](../siege_ai_v2/scouting_matchups.py) use recorded formations and position indices. Role selection counts actual linked appearances, including ungraded ones. Ties use most recent role, then role name. If exact slots are ambiguous, a generic CB is safer than an invented WCB or CCB.

### Tables, leaderboards and season totals

[scouting_standings.py](../siege_ai_v2/scouting_standings.py) handles league tables independently. [scouting_boards.py](../siege_ai_v2/scouting_boards.py) collects ten categories per league. The observed leaderboard endpoint returned at most 30 rows even for larger requested limits. It can repeat accounts around unstable ties. The reader checks ordering and counts, groups equal values, requests overlapping pages around ambiguous boundaries and writes a validated snapshot atomically. Very large zero-value ties are left incomplete. It avoids fabricating a missing account's zero. The normal worker rotates four due categories per call, with a 12-hour freshness window and cooldown after a failed attempt.

The staged dataset contains 100 category snapshots and 28,796 player/club/category rows. Coverage metadata exists for 92 snapshots. It records 5,675 scorer rows and 5,527 assist rows against 6,905 expected slots in each category. Profile and league joins can reduce coverage further. There are 6,904 observed highest-rated rows overall. A count of 100 stored snapshots does not establish full leaderboard coverage.

[scouting_season.rs](src/scouting_season.rs) uses a general leaderboard sample as the official appearance count when available. Matching scorer and assist game counts can establish a larger total than the grade board. Otherwise the linked lineup count is a fallback. Position-specific boards can overlap, so adding them double-counts appearances. A goal or assist total requires a compatible denominator. A separate count weights reported grades. The current policy can favor a stale official denominator over more recent linked appearances. The review should explicitly address corrections, transfers, partial boards and recency.

Two regression examples from the native tests are useful. A midfielder with overlapping boards should show 38 appearances, 22 goals, 19 assists and an 8.04 average. The cross-league example has 47 appearances, 44 rated games, 10 goals, two assists and a 6.87 average. Neither position changes nor ungraded appearances should erase the record.

## 6. Finding and verifying public footage

### Eligibility and prioritization

[scouting_sources.sql](src/scouting_sources.sql) is shared by the desktop and Python discovery. It requires a past, completed, non-forfeit fixture, distinct teams, exactly 22 positive unique account IDs and 11 actual members on each team. A known club channel or confirmed participant can supply a candidate. The catalogue restricts the game, recording ID, duration, approximate kickoff window and known access restrictions. A positive match is a screening candidate only.

| Database population | Played fixtures | Eligible rosters | Fixtures with at least one candidate | Distinct candidate VODs |
| --- | ---: | ---: | ---: | ---: |
| Installed | 3,560 | 418 | 43 | 22 |
| Automatic experiment, earlier lineups plus wider channel discovery | 3,560 | 418 | 105 | 65 |
| Season experiment, expanded lineups plus older channel catalogue | 3,575 | 2,578 | 112 | 49 |

These are separate snapshots. Their candidate counts overlap. A single broadcast can contain several games and one fixture can have several broadcasts. The number of sources available for the eventual merged database is unmeasured.

[scouting_discovery.py](../siege_ai_v2/scouting_discovery.py) checks public account IDs and usernames, caches channel lookups and recent archives, and ranks candidates. The queue requests up to eight account lookups and twelve archive updates per fixture after looking for official club links. Recent fixtures use a five-minute archive freshness window, older ones six hours. Goalkeeper and CDM views were prioritized partly to study underrepresented roles. That preference can favor a difficult end-on camera and biases the sample. No usable source should be inferred from a team name alone.

[scheduling.next_ready](../siege_ai_v2/scheduling.py#L33) prioritizes explicit requests, then recent Siege or linked matches. It tracks actual service seconds across leagues over a rolling day and reserves some capacity for fixtures older than seven days when their share is below 15%. Unsuccessful attempts consume time as well. The full queue can include incomplete rosters and games for which no broadcast will ever exist. A large backfill and a busy matchday can compete for the same resource.

### Source binding

1. [scouting_sources.discover](../siege_ai_v2/scouting_sources.py#L237) searches near scheduled kickoff, initially from 450 seconds early to as much as 1,800 seconds late, bounded by recording length. It samples coarse 90-second offsets. A later first-half reading can propose earlier times. It requires three compatible readings with an early observation within the first 13 in-game minutes, consistent club tags and plausible clock advance.
2. The normal acquisition window starts around kickoff, usually covers 1,020 seconds of source time and can extend for stoppage time. [scouting_intake.register](../siege_ai_v2/scouting_intake.py#L17) accepts 480–1,800 seconds and binds fixture, recording, start, duration, both tags, clubs, final score, sampling cadence and sorted account-side pairs. A SHA-256 digest of that specification keys the intake directory.
3. [coverage.assess](../siege_ai_v2/coverage.py#L144) checks neighboring OCR readings for a plausible clock rate, nine ten-minute game-clock bins, both club tags, a minimum of 480 live source seconds, early and late readings and sustained clock resets. [scout_evidence.validate_cues](../siege_ai_v2/scout_evidence.py#L199) checks score progression and the registered final score. A scoreboard can vanish during live play or remain during stoppage, so the first live mask is a hypothesis.
4. The stronger admission clock check in section 9 currently happens late. A view can consume much of a job before failing. [scouting_dispatch.process_views](../siege_ai_v2/scouting_dispatch.py#L144) records view-specific outcomes, skips previously rejected combinations until due, and tries other eligible recordings when the failure is source-specific. It stops at the first accepted report. A current report can be rechecked offline.
5. The reconstruction engine can use an independently bound second angle. The normal automatic path ranks **alternatives** and usually solves one accepted recording. It does not routinely process two entire streams, pick the larger confidence per frame or establish names from a second radar. Same-fixture feeds share game state, so their errors are correlated. Never count them as separate appearances or split them across training and evaluation.

For missing lineups or footage shortly after kickoff, the new dispatch code can retry after five minutes in the first 90 minutes and twelve minutes until four hours. General backoff uses longer intervals, including 30, 120, 480 and 1,440 minutes. Restricted views have their own cooldown. Retry delays add waiting time. GPU work is timed separately. Availability delay, access rights and archive expiration are outside the tracker's control.

## 7. Image processing and shared work

### Time and coordinate conventions

| Representation | Convention | Hazard |
| --- | --- | --- |
| Source archive | Seconds from the start of the broadcast. The registered start is an integer. | An identical VOD can contain several fixtures. A scheduled kickoff is an estimate. |
| In-game clock | OCR anchors with stoppages and jumps, handled by `scouting_observation.MatchClock` | Ninety in-game minutes do not equal 90 real minutes. A missing interval cannot be filled with an assumed clock speed. |
| Main timeline | 6 Hz, one frame per tick `t`. A typical 1,020 s window has 6,120 ticks. | Active samples are a subset. Keep an independent accounting of cuts, stoppages and restored gameplay. |
| Dense measurements | 30 Hz, five rows per tick. The aligned 6 Hz picture is row `5t + 2`. | Row zero of a group is earlier. The even-row player detector uses the closest selected body row, commonly `5t + 2 - (t mod 2)`. |
| Screen | FFmpeg emits 1280 × 720 BGR. Many camera detections and masks use 960 × 540. Flow uses 480 × 270. | Multiplying by the wrong scale or applying a crop offset twice corrupts projected locations. |
| Common pitch plane | HUD origin (14, 11), pitch extent 194 × 106 in HUD units. Multiply offsets by (105/194, 68/106) to obtain the model's metres. | The geometry is a game model. A screen pixel is a ray, especially for airborne balls. Side of broadcast and attacking direction can differ. |

[Source alignment](../siege_ai_v2/source_alignment.py) seeks to an earlier whole second, usually six seconds before the target, applies the requested FPS filter from a fixed zero and trims the pre-roll. This reduces repeated leading frames after a keyframe seek. A legacy repair can replace a frozen prefix only after comparing motion at the join. It does not catch every timestamp shift. Align by source time and check image continuity as well as row counts.

### Preview and source admission

The older preview decoded a 6 Hz sequence and retained a larger JPEG frame store. [scouting_preview.py](../siege_ai_v2/scouting_preview.py) now streams 6 Hz with a bounded 12-image lookahead and three image-preparation workers. It preserves a full sampled picture every third frame for scoreboard processing. For the other two it JPEG-roundtrips a block-aligned section at quality 93 and keeps a 300 × 160 radar tile in original source coordinates. The compressed sampling convention matters because a few pixels can change a faint marker. Full 720p raw frames still cross the FFmpeg pipe.

[scouting_intake.capture](../siege_ai_v2/scouting_intake.py#L126) persists `screen.json`, a checksum-bound `radar.npz` containing live/cut masks and variable-length observations with offsets, and `source.json`. The primary HUD reader supports disc and triangle layouts. [scouting_hud.py](../siege_ai_v2/scouting_hud.py) and [recovery_white.py](../siege_ai_v2/recovery_white.py) cover additional blue, tilted and white variants. A low-opacity retry can recover a weak initial read. It must not count the same peak as two independent observations.

This pass exists to check the clubs, clock, score and potential to recover both teams before the expensive camera run. The ordinary primary builder has a two-sided screen. It looks for at least five markers on one side and eight on the other in at least `max(30, 0.35 × live ticks)` samples. Passing this preliminary check says little about full coverage. The later joint solution can change the live mask, reject banner-shaped detections or alter the fused tracks and then fail its own test.

### Dense observation path

[scouting_capture.py](../siege_ai_v2/scouting_capture.py) uses a separate 30 Hz decode and bounded batches of 12 with three neighboring frames on each side. The three-frame context is temporal evidence for the ball. A reader thread feeds a CPU preparation pool. The CPU and GPU divide the observation work as follows.

| Operation | Input and output | Why retain it |
| --- | --- | --- |
| Camera motion | Adjacent 480 × 270 grayscale frames give motion features. | A smooth camera pan should not look like a simultaneous sprint by every player. |
| Radar | Small restored HUD crops go through a temporal pair detector. A tilted layout also uses white-disc evidence. | Off-screen players and ball footprints are often observable when the camera is elsewhere. The HUD is smoothed and can overlap, disappear or lag. |
| Players | [fast_players.py](../siege_ai_v2/fast_players.py) reads 960 × 540 on even dense rows, about 15 Hz. Capture threshold 0.28. Body candidates get shirt color samples. Later side assignment uses stronger checks. | Feet provide better immediate pitch positions for visible bodies. Officials, kits, keepers and occlusion make team assignment difficult. |
| Ball | [temporal_ball.py](../siege_ai_v2/temporal_ball.py) runs a five-channel convolutional heatmap at 1280 × 720 on every dense row. The three BGR channels are combined with absolute grayscale differences against rows `i−3` and `i+3`. It uses half precision on CUDA, masked areas, 5 × 5 local maxima and up to eight peaks at score ≥0.25. | A ball is tiny, can move across a player in a few frames, and must be separated from boots, painted lines and indicators. A top candidate can be wrong. |
| Field | On each center row, compute pitch markings and up to 24 Hough segments. Fine registration uses line masks and matched turf features. | Pitch-to-screen geometry is needed for metric movement, direction, camera visibility and ball height. |

The persisted row contains motion, ball peaks, radar candidates, players with shirt features when sampled, and line segments when sampled. Each minute is 1,800 dense rows compressed as JSON with gzip. A complete block is written through a temporary file before becoming available. A 17-minute fixture normally has 17 blocks. The blocks contain numerical measurements. They omit the raw video frames.

### What the faster experiment actually changed

Previously, dense acquisition, initial reconstruction, recognition and detailed field calibration revisited much of the same imagery in succession. [scouting_overlap.py](../siege_ai_v2/scouting_overlap.py) now shares the middle picture of each five-row group with [scouting_block_reader.py](../siege_ai_v2/scouting_block_reader.py) and two field workers during a fresh capture. The temporal detector still receives all five rows. Across eight sampled comparisons in [compare-rate.log](validation/attribution-20261214/compare-rate.log), all 384 center frames matched the independently decoded 6 Hz frames.

1. The stream retains the center BGR image and precomputed marking masks. One ordered recognition worker processes 360-tick blocks using a two-frame radar margin on each side. It extracts pitch cues, overhead text, controller markers, screen graphics, panel readings, captions, color evidence and the recovery radar. RapidOCR uses two intra-operation CPU threads. Some reader state crosses block boundaries.
2. Up to two submitted recognition blocks can be outstanding, with the next block filling. One minute of uncompressed 6 Hz images is about 0.93 GiB. Backpressure limits memory by making capture wait if the reader falls behind. Field workers retain compressed masks and point matches, then fit selected geometry once the camera model is available. The two measured mask buffers occupied 130.5 and 128.1 MiB.
3. Before shared observations are consumed, the code checks source binding, ordered camera block hashes, lineup, reader version, detector weights and completeness. Existing measurements, an existing primary or less than 6 GiB available RAM select the older resumable path. Partially completed imports therefore have a different timing profile.
4. Dense capture can now take a little longer in isolation because recognition competes for resources. Total wall time falls because the separate recognition and geometry phases shrink. The 6 Hz preview, source search, lobby pass, primary reconstruction, joint reconstruction, reporting and occasional targeted rereads still exist. Calling this whole pipeline a single decode would be inaccurate.

## 8. Reconstruction of both elevens and the ball

### Why there are two solutions

[scouting_intake.reconstruct](../siege_ai_v2/scouting_intake.py#L324) first compiles radar observations into a control timeline. It then invokes [fixture_camera.reconstruct](../siege_ai_v2/fixture_camera.py#L56) and the main state solver. The primary result becomes an immutable, checksum-bound baseline. [recovery_engine.import_match](../siege_ai_v2/recovery_engine.py#L159) loads or creates it and gathers new signals. [recovery_solver.reconstruct](../siege_ai_v2/recovery_solver.py#L12) builds a second scene and solves it again with extra evidence.

The second pass can restore gameplay that lost its scoreboard, merge original and recovery HUD detections, mask banners, use additional pitch features, revisit camera geometry and repair throws, restarts, flicks, rebounds, contested balls, clearances, goal sequences and tracking gaps. Its comparison against the same source is a safeguard. Both solutions share upstream sensors and assumptions. Agreement between them cannot expose every error. Removing one solution would also remove the current paired test unless an alternative control is designed.

### Player localization and identity continuity

- [solo_radar.py](../siege_ai_v2/solo_radar.py) creates short chains on either side of cuts, suppresses conflicting excess tracks and tries supported bridges. Marker colors and symbols can persist while bodies leave the screen. A missing observation can mean genuine off-screen play, weak HUD contrast, an overlay or two markers occupying almost the same pixels.
- The camera fit uses both teams, the baseline player distribution, body footpoints, line features, kit clusters and track motion. The shirt model can be learned from the match when enough labels are available and a comparison improves both correct and wrong-side outcomes. A third-color veto helps prevent officials becoming additional players. Goalkeepers can wear a legitimate third kit.
- [state_geometry.Pose](../siege_ai_v2/state_geometry.py#L23) models a zero-roll, fixed-azimuth camera with ground center, scale, lens, aspect/foreshortening ratio and residual uncertainty. It maps pixels to ground intersections or rays through 3D space. A local fit is refined with landmarks and flow. This assumption fits side-on broadcasts better than an end-on goalkeeper camera. [scouting_pose.py](../siege_ai_v2/scouting_pose.py) can use anonymous radar peaks for a temporally supported fit. That geometry alone cannot establish who touched the ball.
- [pitch_first.fuse](../siege_ai_v2/pitch_first.py#L208) pairs camera feet and same-side radar positions by minimum-cost assignment inside a 2.1 m gate. A compatible persistent camera observation or a sufficiently close match can replace the radar location. The marker may preserve the track key. Extra camera detections need temporal evidence, a free slot and separation from already represented players. A bound peer stream can add spatial support.
- Association operates in both time directions. [pitch_first.resolve](../siege_ai_v2/pitch_first.py#L309) checks the endpoints, reverse agreement, gaps and occupied positions before interpolating. [continuous_replay.py](../siege_ai_v2/continuous_replay.py) assigns persistent display slots and handles fragment reconnection, bounded bridges, restarts and weak reference points. Players crossing in a crowded area can leave on different assignments while each path remains smooth.
- [state_graph.Imputer](../siege_ai_v2/state_graph.py#L64) learns motion from the match in both directions. Ridge models use geometric and neighboring-player features at horizons 1, 3, 6, 12 and 24 ticks. Held-out blocks supply residual calibration. [state_players.py](../siege_ai_v2/state_players.py) combines forward and backward priors with available observations, uses one-to-one allocation with unmatched options, and optimizes paths. [state_smoother.py](../siege_ai_v2/state_smoother.py) and [recovery_estimate.py](../siege_ai_v2/recovery_estimate.py) provide further bounded estimates.
- [game_state.solve](../siege_ai_v2/game_state.py#L15) and the recovery functions contain numerous ordered special cases. Late edits to a path can affect motion, occupancy, geometry and downstream contact hypotheses. A tiny change in one window can alter match-wide fitted parameters. The code already uses future context. “Use the future” by itself is insufficient as a new proposal.

### Ball position, flight and depth

A ground-plane projection of a high ball can be metres away from the point underneath it. Radar provides an uncertain horizontal footprint. A camera peak constrains a ray. One view without extra information cannot uniquely determine depth.

1. [state_ball.rank](../siege_ai_v2/state_ball.py#L184) rejects persistent screen artifacts, projects plausible peaks to the pitch and compares nearby peaks over dense frames. A cross-fitted logistic ranking uses persistence, score, movement, field context and radar agreement. Radar labels can themselves be smoothed. The ranking is only as independent as those inputs.
2. The state solver checks contacts, gaps, boundaries and restart hypotheses. [state_arc.py](../siege_ai_v2/state_arc.py) fits continuous flight motion from camera rays and radar footprints. A verified second camera can support triangulation if the rays are usable. One of the 18 stored evaluations, fixture 1664581, records 4,339 peer frames and 511 peer rays. The other 17 record zero in those fields.
3. [recovery_air.solve](../siege_ai_v2/recovery_air.py#L316) fits candidate 3D curves over eligible windows spanning 5–35 six-Hz intervals. It uses three dense phases for fitting and the remaining two for testing. It requires at least six distinct high-confidence test instants. Near-tied curves with materially different height are rejected. The winning curve must improve held-out reprojection against the old solution and a flat alternative, then pass continuity checks. The model estimates effective gravity from game imagery.
4. Accepted changes retain the prior, anchors and validation diagnostics. The resulting ball sample is a forecast. An accepted trajectory supplies motion and height estimates. A header or last touch needs separate contact evidence.

Across the 18 saved timelines there are 8,478 live ticks carrying `flight3d` and 186 accepted `air_validation` records. Over 3,138 held-out peak comparisons inside those **selected** fits, the share within 14 screen pixels rose from 1,736 to 2,712. Weighted mean error, clipped at 46 pixels, went from 18.34 to 8.91 pixels. The corresponding flat comparison had 26 inliers. These are selection-conditioned computer-vision diagnostics. Rejected flights, missed launches, uncertain bounces and true height errors are not measured by this test.

### Reconstruction and replay use different evidence standards

[scout_evidence.html](../siege_ai_v2/scout_evidence.html#L182) reconstructs the camera polygon by mapping the four screen corners through the current camera fit. The browser synchronizes the pitch, overlay and selected moment using the source offset and replay time. It can interpolate compatible adjacent poses. A valid footprint shows the estimated field of view. A player inside it may still be occluded, poorly detected or unidentified. The player profile must not infer direct evidence from what the renderer can draw.

## 9. Quality gates, measured gaps and regressions

### Definitions that control the result

The 6 Hz timeline stores eleven rows in `team`, eleven in `other` and a ball. A player row starts with a track key, x, y and a source code. The ball starts with x, y and its source code. [tracking_quality](../siege_ai_v2/scout_evidence.py#L125) uses the following categories.

| Code | Source | Player sample count | Ball sample count | Direct? | Counts as supported? |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | Radar | 530,878 | 18,706 | Yes | Yes |
| 2 | Interpolated estimate | 71,295 | 9,726 | No | Yes |
| 3 | Peer camera or feed | 1,638 | 26 | Yes | Yes |
| 4 | Camera | 1,249,541 | 44,451 | Yes | Yes |
| 5 | Supported bridge | 204,083 | 7,947 | No | Yes |
| 6 | Forecast or fitted recovery | 22,769 | 9,438 | No | Yes |
| 7 | Weak reference for display | 28,848 | 5,572 | No | No |

A renderer can always show 23 objects. **Complete** requires all 23 to avoid code 7 at a live tick. **Direct** requires all 23 to have code 1, 3 or 4 together. The per-player direct rate uses `22 × live` as its denominator. The ball direct rate uses `live`. A direct detection can still be associated with the wrong person. A player line shown on a screen is never proof of a name.

| Saved cohort | Live ticks | All players supported | Ball supported | All 23 supported | All 23 direct | Direct player samples | Direct ball samples | All 23 supported in open play |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Installed 12 | 64,522 | 60,893 | 61,498 | 59,106 (91.61%) | 7,322 (11.35%) | 86.22% | 66.64% | 57,111 / 60,578 (94.28%) |
| Six additional fixtures | 31,344 | 28,066 | 28,796 | 26,611 (84.90%) | 1,672 (5.33%) | 80.95% | 64.39% | 26,209 / 30,406 (86.20%) |
| Combined 18 | 95,866 | 88,959 | 90,294 | 85,717 (89.41%) | 8,994 (9.38%) | 84.50% | 65.91% | 83,320 / 90,984 (91.58%) |

These figures were recomputed from the stored active timelines. They are weighted by ticks. The six additional fixtures include difficult layouts. The difference between cohorts reflects selection and source variation as well as model behavior. These are accepted recordings, which exclude failures and unlinked fixtures. Their support rates cannot be presented as precision or league-wide reliability.

[scouting_release_audit.interruptions](../siege_ai_v2/scouting_release_audit.py#L21) starts a new interruption at cuts or renewed support and keeps counting when the missing object changes. There were **10,149 unsupported ticks in 603 interruptions**, of which 394 lasted at least one second. On 4,577 ticks only players lacked support, on 3,242 only the ball did, and on 2,330 both did. Of the 10,149, 1,868 also lacked a camera pose. Missing calibration explains only part of the problem. A recorded pose can itself be wrong.

### Per-fixture reproduction index

These rows refer to `lab/automatic/data`. The two speed experiments are separate. “22” and “Ball” give supported ticks independently. “Together” gives their intersection. The last three columns identify the longest unsupported interval. The VOD timestamp is `registered start + gap tick / 6` in real seconds. Public archives may expire. The local numerical timeline remains the reproducible reference.

| Fixture | Layout or source | Live | 22 | Ball | Together | Direct 23 | Gap | Tick | VOD and gap start |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1664549 | triangles | 5442 | 4661 | 5098 | 4460 (82.0%) | 159 | 13.0 s | 4260 | 2946428703 @ 2376.0 s |
| 1664631 | discs | 5481 | 4926 | 4894 | 4551 (83.0%) | 137 | 10.7 s | 2158 | 2952225218 @ 4947.7 s |
| 1664573 | blue | 5097 | 4418 | 4813 | 4320 (84.8%) | 193 | 18.5 s | 1661 | 2948254024 @ 1129.8 s |
| 1664610 | tilted | 5010 | 4584 | 4479 | 4262 (85.1%) | 395 | 19.5 s | 4522 | 2954982603 @ 2612.7 s |
| 1656146 | white | 5358 | 4874 | 4833 | 4572 (85.3%) | 155 | 12.3 s | 4333 | 2954927681 @ 7411.2 s |
| 1664557 | discs | 5091 | 4513 | 4827 | 4401 (86.4%) | 226 | 12.5 s | 4866 | 2952246630 @ 4083.0 s |
| 1656068 | white | 5446 | 5202 | 4899 | 4797 (88.1%) | 105 | 14.5 s | 3453 | 2952207287 @ 7409.5 s |
| 1654215 | tilted | 5223 | 4964 | 4685 | 4617 (88.4%) | 562 | 22.8 s | 279 | 2954982603 @ 4632.5 s |
| 1664572 | discs | 5721 | 5322 | 5277 | 5059 (88.4%) | 518 | 12.5 s | 4432 | 2953157619 @ 770.7 s |
| 1657983 | discs | 5274 | 4947 | 4927 | 4723 (89.6%) | 836 | 14.8 s | 1635 | 2953177328 @ 2282.5 s |
| 1654214 | discs | 5739 | 5305 | 5445 | 5153 (89.8%) | 750 | 17.2 s | 2599 | 2954983539 @ 5109.2 s |
| 1658000 | discs | 5042 | 4792 | 4834 | 4688 (93.0%) | 1436 | 9.5 s | 4461 | 2954983023 @ 4498.5 s |
| 1654147 | discs | 5115 | 4826 | 4992 | 4781 (93.5%) | 588 | 9.3 s | 109 | 2952239231 @ 3712.2 s |
| 1664581 | paired | 5191 | 4906 | 5083 | 4863 (93.7%) | 902 | 6.8 s | 1018 | 2953157619 @ 1649.7 s |
| 1654206 | archive | 5634 | 5345 | 5502 | 5286 (93.8%) | 522 | 6.2 s | 5474 | 2954983539 @ 3955.3 s |
| 1654168 | archive | 5625 | 5387 | 5471 | 5295 (94.1%) | 563 | 5.3 s | 716 | 2952239231 @ 5086.3 s |
| 1654167 | discs | 5355 | 5115 | 5273 | 5058 (94.5%) | 356 | 8.5 s | 5187 | 2952246630 @ 5425.5 s |
| 1654178 | discs | 5022 | 4872 | 4962 | 4831 (96.2%) | 591 | 5.3 s | 195 | 2953180100 @ 1322.5 s |

The longest interruption is fixture 1654215, ticks 279–415 inclusive. Across its 137 ticks the ball was unsupported throughout, the player set also lacked support for 78 ticks, and 82 ticks had no pose. Up to 20 players lacked support together. This is a useful stress test for a new proposal. Compare fixture 1664549, where 638 of 982 unsupported ticks are player-only, and 1656068, where 405 of 649 are ball-only.

### Current admission criteria

1. [recovery_engine.decide](../siege_ai_v2/recovery_engine.py#L55) compares the new timeline with its immutable primary on the original active samples. It rejects motion jumps, lost live ticks and reduced simultaneous support. It allows each individual player-set or ball count to fall by at most `max(2, 0.005 × previous count)` and requires direct player observations to retain at least 98% of the previous count.
2. [scouting_gate.inspect](../siege_ai_v2/scouting_gate.py#L46) reopens the revision, checks source registration, version, score and evaluation, then recomputes quality and motion. The stronger clock test requires at least 60 anchors, kickoff within the first two in-game minutes, a last anchor at or after 90:00, and at least two distinct clock times in each 15-minute interval.
3. At least 3,600 live ticks, 80% simultaneous support, 70% direct player samples and 50% direct ball samples are required. These are admission floors for provisional analysis. An 80% pass can still hide a long uninterrupted loss, and these gates do not measure identity accuracy.
4. [state_motion.measure](../siege_ai_v2/state_motion.py#L82) checks finite positions and 30 Hz substeps across continuous samples. The horizontal step limits are 0.6002 m for a player and 1.4803 m for the ball where ball motion is checked. Fitted 3D steps have a separate 1.48 m limit. Cuts and some stopped-ball intervals are treated differently. Same-side pairs closer than 0.5 m contribute to an overlap diagnostic. Zero jump flags only mean these checks passed.
5. The comparison is between a primary and its own recovery. A newly generated primary can change and still pass. Comparing independent builds requires a fixed external reference, including the original active mask, named events and negative examples.

### The two matched speed experiments

**1664610, tilted HUD.** Wall time fell from 1,054.1 to 614.2 seconds. All 17 compressed camera blocks matched. Recognition checksums matched. All 6,120 frame dictionaries were equal. There were 4,262 complete ticks out of 5,010 and 395 simultaneous direct ticks, with zero player and ball jumps. Eleven player summaries gained the new `focus` field because the older baseline predates that report feature. Frame parity here is strong evidence for the scheduling change on this recording. It is not a full report equivalence test across versions.

**1664573, blue HUD.** Wall time fell from 943.8 to 548.2 seconds. All 17 camera blocks and recognition checksums matched. The reference and experiment each supported 4,320 of 5,097 ticks with zero motion jumps. The all-player count changed from 4,418 to 4,420, the all-direct count from 193 to 191, direct player samples from 89,295 to 89,242 and direct ball samples from 3,585 to 3,587. The overlap count increased from 360 to 369.

An older short field-registration read around ticks 2440–2518 started ten seconds out of alignment on the 50 images for which the offset could be matched. The other 29 gave no unambiguous offset. A wider independent 6 Hz decode matched the center of the continuous 30 Hz decode on all 150 checked images. The wider and continuous checks matched on the tested field fits and motion. See [line-up.log](validation/attribution-20261214/line-up.log). This supports the continuous reader's timing in that interval. It does not settle the football identity of each returning player.

The consequences extended beyond the misaligned read. Here is a reproducible comparison of the two stored revisions.

- Compare `312324e8c5…` in the automatic copy with `4c12123933…` in `full-fast-1`. Use recording 2948254024, registered start 853 s. Inspect ticks 2440–2813, approximately source 1259.7–1321.8 s, including the cut at tick 2493. The full log reports differences in 3,769 `team` rows, 3,455 `other` rows, 111 balls and 127 poses. A field difference can be rounding, a changed source code, a position difference or a reassignment.
- At each common live tick, compare corresponding slots with code other than 7 in both versions in model metres. The median displacement was zero on both sides. There were 839 and 1,574 paired player samples more than 2 m apart. Three paired ball samples exceeded 2 m. The largest ball difference was about 2.25 m at tick 2509.
- Restrict to ticks where all eleven on a given side are supported in both builds. Count corresponding slots over 2 m apart. Then solve the minimum-sum one-to-one assignment of the two unlabeled point sets using Euclidean distance and count over 2 m again. The counts fall from **622 to 59** on the first side and **1,316 to 179** on the other. Much of the apparent displacement is a permutation of slots. Some genuine spatial disagreements remain. A set match cannot establish whose identity is correct.
- Three of 22 player summaries changed in `detail`, `plays`, `top` or `ticks`. They concerned an ST, a CDM and a CB. The focused event data were identical. The correct interpretation is an unresolved continuity and attribution risk. A speed gain should not be released solely on the equality of the complete-tick count.

### Other observed failures worth keeping

| Fixture or artifact | Failure | Why the reviewer needs it |
| --- | --- | --- |
| 1656115, VOD 2952216689 @ 6609 s | End-on keeper perspective. The blue HUD was acquired but camera or kit calibration was ambiguous after dense processing. | A known unsuitable camera can consume minutes. The dispatcher now recognizes that error as a reason to try another source. A successful alternative for this fixture has not been demonstrated. |
| 1654180, VOD 2953139369 @ 4187 s | Final score disagreed with the fixture. The command exited successfully and the job went back to waiting. | Check semantic status and preserve score validation. |
| 1654188 | First view on 2953139369 failed the joint two-sided HUD check after about 980 s. Another lacked a match. The third, 2953135352 @ 5853 s, reached an intake checkpoint before the benchmark was intentionally requeued. | A successful preview cannot guarantee joint recovery. The third view remains unfinished. No accepted result is claimed. |
| 1664631 | One attempt failed on an import error in 37.3 s. A later run completed. | Local software failures and unusable recordings need separate treatment. |
| [Historical path-cover regression](validation/path-cover-test.json) | `mindset.trials.12.after.wrong_exit = 2` despite a zero process exit. | Two synthetic occlusions reconnected to the wrong returning player. Preserve this negative case. It does not prove that the unmasked source itself lost those players. |
| 1658021 | The owner removed the earlier comparison recording. | Keep it outside new validation cohorts. The working exclusion and live database differ. Avoid accidentally reintroducing it through queue reconciliation. |

## 10. From anonymous motion to a player action

### The attribution chain

1. **Who could be present?** [scout_evidence.roster](../siege_ai_v2/scout_evidence.py#L10) obtains the exact participants, sides, reported positions and relevant fixture context. Lobby evidence, official gaming handles and corroborated names can link a visible label to an account. Similar usernames, nicknames, the streamer's channel and a formation position are individually weak identifiers.
2. **Where is the person?** [scouting_links.py](../siege_ai_v2/scouting_links.py) binds nameplate blocks to fixture, reader, tick and reconstruction revision. It uses actual camera bodies, projection, shirt-side evidence and isolated periods. [scouting_identity.fragments](../siege_ai_v2/scouting_identity.py#L9) splits at camera cuts, weak or disputed slots, same-side proximity below 1.8 m or steps beyond 3 m. Losing identity at a crossing is preferable to silently carrying it into the wrong player's profile.
3. **Which cues agree?** [scouting_continuity.py](../siege_ai_v2/scouting_continuity.py), [scouting_marker_identity.py](../siege_ai_v2/scouting_marker_identity.py) and [scouting_broadcast.py](../siege_ai_v2/scouting_broadcast.py) combine bounded marker continuity, text and corroborated broadcast panels. The marker cross-check requires held-out agreement and no observed disagreement for a proposal. A separate diagnostic withholds contiguous two-second OCR blocks. Same-feed OCR and color evidence can fail together. The generic assignment solver in `scouting_identity.py` is an experimental candidate mechanism. Its output has no publication authority.
4. **Who was in control?** [scouting_contacts.py](../siege_ai_v2/scouting_contacts.py) examines high-rate source evidence around feet and the ball. [scouting_control.py](../siege_ai_v2/scouting_control.py) evaluates 26 states per tick, comprising 22 possible holders and moving, contested, airborne or unknown ball. Distance, relative motion, height, contact, visibility, rivals and limited focus evidence contribute to local scores. Viterbi decoding and backward scores compare the best path with alternatives. A score margin is not a calibrated probability. Cuts, blocked phases and dead balls terminate spans.
5. **What happened next?** A sequence of control by one slot is a spell. The connection to the next spell can represent retention, transfer, a change of side or unresolved play. A change of side does not automatically identify the player responsible. Hidden contacts, contested balls and rebounds can change the interpretation. At fixture 1658000 around in-game 81:58, an intermediate turn near another body at tick 5241 invalidated an apparently direct turnover. The earlier analysis and source references are in [PLAYER_SCOUTING_RESULTS.md](PLAYER_SCOUTING_RESULTS.md).
6. **Was the individual observed at the action?** [scouting_matchups.anchor](../siege_ai_v2/scouting_matchups.py#L46) requires a direct player sample and consistent nearby identity readings on an unbroken path. A bounded non-strict observation may use a cue up to two ticks away if bracketed by readings on both sides. A highlight requires zero offset. A disputed path or a competing slot for the same account blocks credit.
7. **Can the claim be reproduced?** [scouting_focus.collect](../siege_ai_v2/scouting_focus.py#L64) deduplicates by account, event type and tick. The compact record stores outcome, event time, slot, cue time, bounds, cue type, offset and optional coordinates. [scouting_integrity.validate](../siege_ai_v2/scouting_integrity.py#L19) checks roster, orientation, revision, withdrawn identities and event derivation by recomputing from evidence. This catches stale or inconsistent outputs. The same incorrect inference can reproduce perfectly.

A useful division for review is **tracked location → inferred possession → named actor → tactical interpretation → grade**. Losing evidence on the right should preserve justified evidence on the left. For example, an anonymous recovery can inform a team counterpress. It cannot give the nearest named CB a tackle.

### Typed opportunities and tactical interpretation

[scouting_pitch.py](../siege_ai_v2/scouting_pitch.py) orients the pitch and derives observed velocity, pressure and available route context. Disputed slots are treated as unknown for decisions. [scouting_tactics.py](../siege_ai_v2/scouting_tactics.py) decodes combinations, pressure, movement, defensive response, aerial windows and set plays. [scouting_structure.py](../siege_ai_v2/scouting_structure.py) summarizes team shape. [scouting_details.py](../siege_ai_v2/scouting_details.py) links spells to individual opportunities. Historical team formations also inform the directory's last-eight-formation forecast. A reported formation is a starting hypothesis. Mid-game switches and manual instructions are generally unavailable.

| Opportunity | Current operational definition | Main failure mode |
| --- | --- | --- |
| Possession lost or won | Use a supported change of side with direct release and reception positions. Bind the losing and gaining players independently. | A missed identity can leave only one end credited. A redirected pass or loose ball can obscure responsibility. |
| Passing | Require a qualified release and later control, distance at least 4 m, at least two ticks, no unresolved intervening actor. Failed passes have additional lane and shot exclusions. | Failed passes are less observable. The resulting share is biased upward. A known transfer is easier to label than an intercepted attempt. |
| Progressive or line-breaking pass | Measure reduction in distance to goal of at least 10 m or a box entry for progression. Line breaking needs the defending line to be observable. | A risky central pass and an uncontested switch can move similar distances. Structure and pressure matter. |
| Run in behind | Observe a non-carrier over nine intervals, 1.5 s, beginning in front of the line, moving at least 5 m forward and breaking the initial line with checks against the final line. | A delayed defensive line, inaccurate orientation or missing weak-side player can change the trigger. Starting at a teammate control misses runs between triggers. |
| Runner tracked | Select a uniquely plausible goal-side defender at the trigger. Require direct continuity, proximity and response. Withhold an apparent failure if another marker could have taken over. | A deliberate handoff, zonal defense, offside trap or emergency cover can look like poor tracking. There are virtually no labeled negative examples. |
| Wide and central 1v1 | Identify an isolated first defender, approach, measured close contest, then a confirmed recovery or attacker carrying beyond that defender. Reject nearby extra challengers. | The isolation requirement excludes the congested situations most likely to matter. Defender identity often disappears at the contest itself. |
| Cover, interception and counter stop | Check the preceding turnover, lane, movement, nearby challenge and secured outcome where appropriate. | Counting recoveries alone rewards the last responder and hides who created or prevented danger. Some definitions identify successes only. |
| Aerial, claim and sweep | Use estimated flight and pressure, a later controlled reception, geometry and keeper role where applicable. | Winning control after the ball lands does not prove first aerial contact. Height, keeper intent and decision quality remain uncertain. |
| Shots, goals and key passes | [scouting_shots.py](../siege_ai_v2/scouting_shots.py) links a plausible attempt and trajectory to a goal, save or other resolved result. `scouting_focus.py` examines the preceding transfer and verifies continuity. | A scoreboard change verifies the team result. A previous passer can be mistaken for the shooter. The credit and clip rules are stricter in some places than the raw shot and key-pass paths. |

### How much individualized evidence exists

The following counts come from the 17 `design` summaries. They describe what the current pipeline selected. None is a human-labeled accuracy result.

| Reported role | Appearances | Appearances with any candidate control | Candidate controls | Appearances with any focused event |
| --- | ---: | ---: | ---: | ---: |
| GK | 34 | 7 | 11 | 2 |
| CB | 96 | 69 | 224 | 51 |
| FB | 12 | 8 | 41 | 7 |
| CDM | 40 | 32 | 134 | 21 |
| CM | 50 | 34 | 223 | 26 |
| CAM | 16 | 11 | 50 | 7 |
| WM | 56 | 37 | 117 | 28 |
| W | 6 | 3 | 17 | 3 |
| FW | 4 | 3 | 23 | 3 |
| ST | 60 | 31 | 109 | 21 |
| **Total** | **374** | **235** | **949** | **169** |

Of 949 candidate controls, 272 had a next teammate, 55 a next opponent and **622 remained unclear**. These control summaries and the more selective event records use different predicates. They should never be combined into one pass denominator.

The focused records yielded 185 completions from 193 selected passing opportunities, 30 of 32 pressured passes, 33 credited gains, 41 credited losses, 58 progressive passes, 21 progressive carries, 30 attacking runs, 19 tracked responses, four interceptions, two aerial wins and two named shot records. The 19 runner responses were all successes. No named defensive 1v1 or wide 1v1 reached the focused index. These are key weaknesses for the intended 11v11 product. In particular, 185/193 cannot be advertised as general pass completion and 19/19 cannot establish flawless defending.

The 17-match observation file contains 107 unique accounts and 472 overlapping role/league projections. Ninety-one accounts have passing evidence, 42 have a possession balance and eight have a tracked-run statistic. Only one account qualifies for a focused video strength and none for a video weakness. The majority of displayed attributes and pros/cons therefore still come from reported data.

## 11. Role statistics, chance value and clips

### Current five-field priorities

[scouting_observations.FOCUS](../siege_ai_v2/scouting_observations.py#L17) defines the priorities below. [scouting_card.rs](src/scouting_card.rs) supplies selected VPG-derived values and limits the visible list to five. A field in this table is a target that may be empty. It is not proof of available, unbiased measurements. Overall appearances, ratings, goals and assists can also appear in the season header.

| Role | Focus 1 | Focus 2 | Focus 3 | Focus 4 | Focus 5 |
| --- | --- | --- | --- | --- | --- |
| GK | Save percentage | 1v1 stops | Crosses claimed | Sweeps won | Outlet completion |
| WCB in a three | Wide 1v1s | Runs tracked in behind | Cutbacks stopped | Possessions won/lost | Progressive passes |
| CCB in a three | Cover stops | Runs tracked in behind | Aerial wins | Possessions won/lost | Interceptions |
| CB in a four or uncertain CB job | 1v1s | Runs tracked in behind | Aerial wins | Possessions won/lost | Progressive passes |
| FB | Wide 1v1s | Runs tracked in behind | Possessions won/lost | Progressive carries | xA |
| WB | Runs tracked in behind | Possessions won/lost | Runs in behind | Cutbacks completed | xA |
| CDM | Possessions won/lost | Interceptions | Counters stopped | Passes under pressure | Line-breaking passes |
| CM | Possessions won/lost | Pass completion | Progressive passes | xT gained | xA |
| CAM | xG | xA | xT gained | Key passes | Pass completion |
| WM | Runs in behind | Runs tracked in behind | Possessions won/lost | Cutbacks completed | xA |
| W | Take-ons | Runs in behind | Key passes | xG | xA |
| FW | xG | xA | Key passes | Layoffs retained | Box touches |
| ST | xG | xA | Shot conversion | Runs in behind | Box touches |

Subroles require a unique 11-player side, coherent formation, a keeper at index −1 or 0 and exactly the ten outfield indices. Three-back center-backs at indices 1, 2 and 3 give WCB, CCB and WCB. In a four, indices 2 and 3 give CB4. Single or double pivots and three-back wide midfielders have additional job tags. The focused aggregate specializes a CB only when its job is unambiguous. Mixed roles, substitutions and in-game swaps need review. Reported season totals and focused samples answer different questions.

Possessions won and lost are displayed as one paired field when there is qualifying evidence. An absent counterpart can currently appear as zero observed within that selected sample. It cannot establish that no other loss or win occurred. Key passes are event counts. A defensible per-90 figure would need credible exposure, including actual minutes, availability and observed opportunities. The match-clock span alone does not supply that information.

### Chance and possession models

[scouting_value.py](../siege_ai_v2/scouting_value.py) estimates value from FC Clubs observations. It uses a logistic model with an intercept, negative log distance to goal and log goal aperture, normalizes features, uses a ridge penalty on the slopes and limits the influence of unusually readable fixtures. Coordinates are oriented toward the target goal.

- **Shot value (xG)** uses the modeled goal probability of a resolved attempt. **Expected assists (xA)** use the corresponding chance at the end of a supported key transfer. These are conditional on what the tracker resolved. Missing attempts and key passes are not zero-value events.
- **Possession value** uses selected measured controls followed through supported transfers or retention until a supported change or a near-term tracked goal. A chain longer than 90 ticks is excluded. Unknown endings are excluded. The displayed **xT gained** sums only positive changes, `max(0, V(end) − V(start))`, on supported completed moves. It is a fitted location-value proxy. It omits the cost of lost possession and is not net value or a complete action model.
- Each scored fixture is excluded from fitting its own probabilities. Nested validation holds out fixtures in up to 12 groups. The minimum sample is 80 attempts or 300 controls, at least 12 fixtures, at least 20 examples of each outcome, and at least seven fixtures containing each outcome. Weighted Brier error must beat the training-prevalence baseline by more than 2%, average bias must be at most 0.04, and distance and angle checks must pass. Prediction needs at least five nearby examples within 7.5 m for chances or 13 m for controls after reflecting the flanks.
- For a scoped sum, all of its selected input events must have predictions. One unsupported point can suppress the sum. The role and league filter is applied before aggregating. The current model metadata covers the 17-match corpus. A particular match-excluded fit can still abstain.

**Measured availability.** The controls model had 419 observations from 17 games and 24 positive labels. Its internal weighted Brier score was 0.045992 versus 0.054275 for prevalence. Eighty-two accounts had some xT value. The chance model had 25 attempts from 11 fixtures and seven goals. It failed multiple minimums. Zero accounts had xG or xA. The labels come from the tracking pipeline. Even the passing controls result is preliminary and does not establish accuracy on unseen competitions, patches or manually judged footage.

### Selected highlights

[scouting_focus.py](../siege_ai_v2/scouting_focus.py) recognizes outside-box and tight-angle goals, a last-defender tackle, a one-on-one save and a line-breaking assist. A candidate needs a direct identity cue at the event and corroborating readings. Category-specific checks include trajectory, danger, subsequent control and compatible reported counts. For example, the last-defender check evaluates available cover before the recovery and looks for a controlled gain.

[select_clips](../siege_ai_v2/scouting_observations.py#L53) ranks the categories by importance, halves the weight for each older season, then uses date and deterministic tie-breaks. It suppresses near-duplicates inside ten seconds and caps at three **per account before role or league filtering**. [scouting_highlight.py](../siege_ai_v2/scouting_highlight.py) revalidates the account, report key, event and withdrawal before resolving the public stream. Native playback buffers nine silent seconds at 800 × 450, 24 FPS and at most 16 MiB encoded. The decoder expects exactly 216 JPEG frames. [scouting_playback.rs](src/scouting_playback.rs) handles playback controls and buffer lifetime.

Only one example qualified in the 17-match copy, a tight-angle goal in 1654168 at tick 714, source second 5,086 of archive 2952239231. One eligible example is useful for playback testing. It cannot validate every highlight type, false positives, deduplication under load or future archive availability. The cap saves persistent storage. Expired archives can still take the clip away.

### Worked example from the recording to a striker profile

Fixture **1654168** is a useful way to audit the boundary between a supported action and an unsupported player path. The [automatic timeline revision](validation/attribution-20261214/automatic/data/scouting-reconstructions/1654168/5e8af3a3d831ffcef44e8c51d6af4aab0f4b4ae4bd63cc6aea4a8975cce8a9cb/) and [design report metadata](validation/attribution-20261214/design/data/scouting-evidence/1654168/refresh.json) agree on revision `5e8af3a3…`. Their report keys differ because the analyses differ. Use the design key `e592f6a1…` for this profile.

| Step | Evidence in the saved artifacts | Interpretation |
| --- | --- | --- |
| Identify the opportunity | The striker's VPG row has one shot and one goal. The [report](validation/attribution-20261214/design/data/scouting-evidence/1654168/insights.json) lists `focus.major` with `kind = angle`, slot 17 and clock 653 s (10:53 in-game). | The report constrains how many goals can be credited. It cannot identify the release frame. |
| Locate the measured contact | On recording 2952239231 the start is 4,967 s. Tick 714 gives `4967 + 714 / 6 = 5086` s (01:24:46). The cue is a handle spanning ticks 712–714. At 714, both `other[6]` and the ball have source code 4. | Slot 17 is the seventh path on the second side. The handle is anchored at the measured contact with zero offset. |
| Separate touch and launch | The shot event is at 715, when that player has code 6. The ball remains camera-supported from 714 through 719. [The shot matcher](../siege_ai_v2/scouting_shots.py#L163) allows a goal launch one tick after the last named touch under continuity, proximity and competing-contact checks. | Zero cue offset is relative to the contact. The shot and identity ticks differ by one. Counting the striker as directly seen at launch would overstate the evidence. |
| Classify and publish | The oriented contact point is (94.2, 46.4) m. It lies inside the box, about 16.4 m from goal center and 12.4 m off-axis, with a goal aperture near 17.1°. The rule requires more than 10 m lateral offset, at most 18° aperture and at least 12 m distance. | The [observation index](validation/attribution-20261214/design/data/scouting-dossiers/observations.json) contains the tight-angle clip. Its ST sample also lists one box touch, two completed passes out of two selected, one progressive pass and 0.01 xT gained. No xG or xA passed the model checks. |
| Inspect the subsequent gap | Slot 17 has code 7 for ticks 716–747 inclusive, a 5.33 s interruption. The ball also has code 7 at 726–732. Six of these 32 ticks count as open play, 11 as post-goal and 15 as kickoff. The nine-second playback window starts at 5,080.5 s. | The full interruption spans more than the open-play loss. The source clip covers the contact and part of the gap. A person evaluating the complete return needs the longer interval. |

This trace verifies the transformation of stored data into a candidate claim. The actual shooter, exact last touch and correctness of the returning player's identity still need independent motion labels. A replacement should preserve the ability to inspect that distinction even if the storage format changes.

## 12. Rating model, search and presentation

### What the rating represents

The current native rating measures relative **reported performance in a role**. A profile can also show tactical observations. There is no validated independent tactical grade blended into the main rating. In [rating.rs](src/rating.rs) the `vod_tactical` pillar is null. The distinction matters because a recruiter may otherwise assume the headline number already incorporates the automated eye test.

1. [scouting_stats.rs](src/scouting_stats.rs) compares the player's mean eligible VPG grade with other reports at the same role, excluding the player's own reports. It requires at least 20 other graded reports. Let `n` be the player's eligible count and `d` the difference from the role peer mean. The baseline index is `clamp(60 + 35 × d × n / (n + 8), 15, 99)`, rounded to one decimal. The star display maps the resulting index to a presentation scale. A sparse role can have appearances but no index.
2. [scouting_history.rs](src/scouting_history.rs) caps each earlier season at 18 reports, then weights it by `0.5^age`. Total older effective weight is capped at `n/3`, so current reports carry at least 75% of the combined report weight. The index uses the sum of current and historical lifts relative to the reference grade with the same eight-report shrinkage. This is a chosen recency policy. Its predictive value for future 11v11 performance remains unproven.
3. [scouting_attributes.rs](src/scouting_attributes.rs) estimates role-relative 1–20 attributes from populated rates and selected leaderboards. A typical field needs four observations and a reference set of at least 16 entries before removal of self. All-tied cohorts abstain. The empirical percentile uses midranks. If `p` is that percentile and `m` the usable sample, the adjusted percentile is `0.5 + (p − 0.5) × m / (m + 6)`. The display is `round(1 + 19 × adjusted percentile)`. Shot conversion has additional paired-shot requirements.
4. The reported strengths and weaknesses require at least five samples and directional separation. Typical positive thresholds are grade ≥13 and percentile ≥0.68. Typical negative thresholds are grade ≤8 and percentile ≤0.32. Volume, clean sheets, team effects and defensive-role attacking output have exceptions. A video-based strength or weakness requires at least six relevant opportunities across three fixtures and a success share of at least 80% or at most 20%. Success-only opportunity generation can still bias that rule.
5. The 4,731-row design index contains 4,092 rows with positive account IDs, 2,952 with at least one numeric attribute, 1,798 with reported pros, 1,914 with reported cons and 1,273 with both. A board-only card is not automatically an identified VPG account. Do not equate 4,731 rows with 4,731 fully assessed players.

A high tackle frequency can reflect repeated exposure. Pass volume partly reflects team possession and formation. Grade consistency can mean consistently weak performance. The peer group, opponents, tactical job, team strength, opportunity mix, minutes, game patch and source readability all matter. The current rating uses several of these as context or filters. It has no demonstrated causal adjustment for all of them.

### Native and browser paths

- [scouting_cache.rs](src/scouting_cache.rs) fingerprints inputs. [rating::refresh_ratings](src/rating.rs#L69) opens an immediate transaction, checks the fingerprint and rebuilds the player, role and league projections when necessary. Rebuilding broadly prevents stale peer distributions. It also occupies the writer during expensive computation. Repeated rebuilds can compete with queue heartbeats and user saves. Timing an unchanged cache hit is different from timing a rebuild.
- [scouting_search.rs](src/scouting_search.rs) implements editable conditions, all/any matching, presets and saved searches. [scouting_rankings.rs](src/scouting_rankings.rs) separates official category ranks from scouting comparisons. [scouting_compare.rs](src/scouting_compare.rs) and [scouting_card.rs](src/scouting_card.rs) render role-specific samples, attributes, observations and season summaries. On the design snapshot the CDM filter gave 522 primary and 933 any-position matches. Championship B gave 100 and 168. These counts are fixture-dependent regression examples.
- [scouting_observations.rs](src/scouting_observations.rs) verifies a small index against the active report, season, league, orientation and roster. It drops unsupported profiles and clips. If the source set is incomplete, it removes cross-fixture expected values. `scouting-dossiers/observations.json` is a checksum line followed by a JSON body. A generic JSON reader will fail on the entire file. The native reader has a 64 MiB limit. The current 17-match example is 257,191 bytes.
- The compact native layout uses dropdown leagues, role filters, rounded dark controls, blank missing fields and an abbreviated profile. Model Lab was removed from the current navigation. [squad.rs](src/squad.rs) keeps the active plan and slot, persists plans and bench entries, remaps formation slots by maximum-weight assignment and fills vacancies. The save path has failure and restoration tests. Preserve these user-owned records during any ingestion or schema transition.
- The [browser directory](../siege_ai_v2/scouting_directory.js) and [browser player view](../siege_ai_v2/scouting_player.js) have a separate presentation and older assumptions about explanations, sample selection and footage. Native styling and the three-clip rule cannot be assumed across every browser surface. [scouting_dossiers.py](../siege_ai_v2/scouting_dossiers.py) rebuilds the local directory and stores historical snapshots. Full-dataset rebuilds and self-contained HTML can become expensive as the library grows.
- [scouting_report_cache.py](../siege_ai_v2/scouting_report_cache.py), [scouting_refresh.py](../siege_ai_v2/scouting_refresh.py) and [scouting_withdrawals.py](../siege_ai_v2/scouting_withdrawals.py) preserve source binding, report keys and identity suppression. A staged historical withdrawal in fixture 1658000 removed 21 candidate links, 20 distinct actions and 115 off-ball observations while retaining 526 match moments and 94 team exchanges. Undo restored the old report. The latest full path still needs an end-to-end withdrawal check that includes search, expected-value denominators, comparisons and highlights.

## 13. Timing ledger

### What was timed

This PC reported Windows 11, eight physical AMD CPU cores and sixteen logical processors, about 31.2 GiB usable RAM and an NVIDIA GeForce RTX 4070 Ti. The local Python environment reported Python 3.14.2, PyTorch 2.11.0+cu128, NumPy 2.5.2, SciPy 1.18.1, OpenCV 5.1.0.95, ONNX Runtime 1.32.0 and RapidOCR ONNX Runtime 1.2.3. FFmpeg reads public streams. Source resolution, compression, provider latency, thermal state, OS load and competing CPU work vary.

The timed queue harness selected one known fixture at a time in a copy, forced its priority for repeatability and ran the real `scout-next` worker in Balanced mode. It timed input registration through subprocess exit. Only jobs with `DONE` and an accepted revision enter the success mean. The queue measurement includes source checks, intake, report generation and the Python directory step. It excludes waiting in the prior queue, the time before an archive exists, pauses while playing, later native UI painting and any independent human review.

The two faster cases were run on the same fixtures and recording windows as their references. They had copied database/catalogue context and fresh local measurement directories. The first tested shared acquisition before the new preview. The second also used the streaming preview and partly overlapped a separate CPU/HTTP benchmark. Their report libraries were smaller. Treat these as two paired observations. A controlled comparison isolating each change and a production latency distribution remain outstanding.

### Successful job times

| Fixture | Source seconds | Queue wall | Intake seconds | Outside intake | Reserved GPU GB | Log |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1664549 | 1,051 | 17m 17.4s | 1,026.9 | 10.5 | 1.48 | [auto-faint](validation/attribution-20261214/auto-faint.log) |
| 1654215 | 1,020 | 17m 27.6s | 1,015.7 | 31.9 | 1.67 | [auto-views](validation/attribution-20261214/auto-views.log) |
| 1664631 | 1,051 | 18m 59.8s | 1,115.3 | 24.5 | 1.68 | [continued-views](validation/attribution-20261214/continued-views.log) |
| 1664573 | 1,020 | 15m 43.8s | 918.2 | 25.6 | 1.54 | [continued-views](validation/attribution-20261214/continued-views.log) |
| 1664610 | 1,020 | 17m 34.1s | 1,024.6 | 29.5 | 1.54 | [next-views](validation/attribution-20261214/next-views.log) |
| 1664557 | 1,020 | 15m 22.4s | 911.8 | 10.6 | 1.48 | [next-views](validation/attribution-20261214/next-views.log) |
| 1664573 shared | 1,020 | **9m 08.2s** | 526.6 | 21.6 | 2.01 | [full-fast-1](validation/attribution-20261214/full-fast-1.log) |
| 1664610 shared and new preview | 1,020 | **10m 14.2s** | 583.8 | 30.4 | 1.90 | [full-fast-2](validation/attribution-20261214/full-fast-2.log) |

“Outside intake” is the remainder of the queue timer, including process startup, discovery, registration and completion. GPU GB is peak PyTorch reserved bytes divided by 10⁹. It excludes CPU memory, the decoder and other programs. For 1664549 and 1664557, saved preview and lobby information predates the timed attempt. Their wall times include reuse. The six-run mean is 17m 04.2s and the median is 17m 22.5s. Reporting every run as cold would misrepresent the data.

### Where the paired jobs spent time

The following seconds are approximate differences between artifact modification times anchored to `attempts.jsonl`. The order follows the worker's dependency chain. “Recognition tail” means time until the complete signal manifest after the primary baseline is available. The expensive recognition work is already running during the shared capture. An interval near zero means the work was hidden by overlap. It did not become free.

| Stage, seconds | 1664573 prior | 1664573 shared | 1664610 prior | 1664610 shared |
| --- | ---: | ---: | ---: | ---: |
| Queue outside intake | 25.6 | 21.6 | 29.5 | 30.4 |
| Start through scoreboard record | 48.8 | 40.6 | 53.8 | 62.0 |
| Remaining radar processing through saved NPZ | 37.1 | 32.7 | 38.9 | 16.7 |
| Lobby and account context | 7.3 | 6.1 | 7.6 | 8.1 |
| Radar setup and dense capture through last minute block | 279.3 | 321.1 | 331.1 | 337.5 |
| Primary reconstruction through `primary.txt` | 51.4 | 41.3 | 42.2 | 59.5 |
| Recognition tail through signal manifest | 260.3 | 0.4 | 320.4 | 4.6 |
| Remaining auxiliary data and field fitting | 155.8 | 28.1 | 162.8 | 24.3 |
| Joint reconstruction through saved timeline | 64.1 | 46.4 | 52.8 | 57.2 |
| Admission, evidence, directory, assessment and activation tail | 14.1 | 9.9 | 15.0 | 13.9 |
| **Queue wall time** | **943.8** | **548.2** | **1,054.1** | **614.2** |

The 1664573 saving was 395.6 seconds (41.9%). The 1664610 saving was 439.9 seconds (41.7%). Together 1,997.9 seconds fell to 1,162.4 seconds. The gross speedup is 1.72× on those two jobs. The largest reductions appeared in the recognition and field preparation intervals as the new reader reused images during capture. Dense capture by itself occupied more wall time in both cases.

For a second cross-check, the prior fully timed 1654215 and 1664631 runs took about 328 and 316 seconds for dense acquisition, 346 and 314 seconds for recognition, 134 and 259 seconds for remaining field work, and 52 and 63 seconds for the joint solve. Field cost varies strongly between games. Standalone report generation in the jobs database was about 5.8–8.0 seconds across the six references and 5.9/9.0 seconds in the paired trials. This report stage is already included in the end-of-job interval.

### Microbenchmarks and other timed paths

| Measurement | Observed result | Interpretation and limitation |
| --- | --- | --- |
| [Preview only](validation/attribution-20261214/preview-speed.log) | 33.13 s for 1664573, 75.31 s for 1664610, 39.05 s for 1664557 | Same saved registration, scoreboard and tested radar arrays. The tilted view needed extra processing. These were separate runs. Do not subtract these times again from the paired jobs. |
| [Dense detector loop](validation/attribution-20261214/inference-times.log) | Batch 12 averaged 116.9 source frames/s or 8.554 ms/frame. Ball 5.584 ms, radar 1.410 ms, player calls amortized 1.049 ms, guard 0.220 ms, shirt sampling 0.209 ms. | Repeated work on a short warmed sequence with prepared inputs. Timing surrounds calls and includes relevant synchronization. It is not a GPU kernel trace or a full stream. |
| Detector batch sweep | Sizes 6, 12, 24, 36 and 48 produced 124.23, 116.90, 121.15, 129.93 and 122.22 frames/s. Peak reserved memory rose from 0.82 to 8.24 GB across the sweep. | Larger batches gave modest, non-monotonic gains. The fastest tested size would still require roughly 236 s for 30,600 frames in this loop alone. |
| [CPU recognition probe](validation/attribution-20261214/profile-cpu.log) | Per 6 Hz image, approximately 16.54 ms text, 12.80 ms pitch cues, 5.97 ms extra captions, 5.63 ms panel, 5.50 ms markers and 5.24 ms panel OCR. | Sample of 240 images. At 6,120 observations the text and pitch portions extrapolate to roughly 101 and 78 seconds of serial work. Streaming overlaps and reuses several operations. |
| CPU geometry probe | Approximately 16.25 ms line fit, 16.15 ms turf preparation, 5.30 ms flow and 4.23 ms markings per tested image. | Some routines repeat preparation and the full solver selects a subset. Adding these numbers to the shared capture would double count work. |
| [Early shared-reader probe](validation/attribution-20261214/fast-camera-1.log) | 73.49 s total for the test window, 3.85 s final geometry, process peak working set about 4,564 MB. | This diagnostic covered a short slice. Early block comparisons showed radar differences. Use the subsequent full matched logs for the two final comparisons. |
| [VPG complete and scheduled inventory](validation/attribution-20261214/verified-inventory.log) | 209 historical page reads, about 82.5 s summed across ten leagues. | 4,450 complete and 668 scheduled records were inventoried. Four additional rows were retained as unlisted. |
| [Earlier season lineup backfill](validation/attribution-20261214/season-fixtures.log) | 3,135 attempts in about 4,089 s, roughly 68 minutes. | Earlier reader and policy. Initially 2,169 complete, 604 partial, 268 club conflicts, 91 empty and three identity conflicts. Subsequent repair and fresh fixtures changed the snapshot. |
| [Ranking snapshots](validation/attribution-20261214/boards-confirmed.log) | The last two corrected scorer and assist fetches took 69.6 and 69.3 s. The previous [larger run](validation/attribution-20261214/boards-full.log) spanned about 538 s and ended at 98 categories. | Multiple attempts used different tie handling. There is no single clean wall time for all 100 categories under the latest code. Standings, profile discovery and inventory refresh have separate schedules. |
| [Public VPG session](validation/attribution-20261214/dayfeed.log) | 51 reports in 25.95 s and 112 in 57.39 s, 326 requests total. | Historical complete responses for which the test copy lacked archived payloads. Some player rows already existed. This revalidated 3,586 lineup slots. It did not create 3,586 new appearances or include native indexing. |
| [Offline 175-game replay](validation/attribution-20261214/dayreplay1.log) | 1.25 s with cached responses and no native refresh. 429 logical requests in five batches. | Fixture and roster handling only. All status classifications matched the saved reference. |
| [Same replay plus native release index](validation/attribution-20261214/dayreplay2.log) | 42.54 s after a separate initial 8.16 s index build. The five timed refreshes took 7.84, 7.54, 9.01, 8.09 and 8.63 s. | Cached responses, five successive direct calls, 4,731 cards. Indexing consumed 41.11 s of 42.54 s. The harness bypassed the 90-second desktop scheduler. |
| [17-report refresh and checks](validation/attribution-20261214/preview-pins.log) | Approximately 194 s between log creation and completion. | Includes multiple operations and checks on existing inputs. It is neither the cost of a new VOD nor the incremental cost of one card. |
| [Native display audit](validation/attribution-20261214/profiles13.log) | Test-mode rebuild 18.76 s. Headless paints from 69 to 364 ms, advanced search about 157 ms, compare 150 ms. | Unoptimized software-rendered test views at different sizes. These timings do not establish interactive typing latency or sustained frame rate. |
| [Highlight interaction](validation/attribution-20261214/native-play2.log) | One playback test completed in 3.63 s. | Includes accelerated control checks such as pause, scrub and replay. Video duration remains nine seconds. Network time varies. |
| [Native build](validation/attribution-20261214/native-release.log) | One optimized build took 4m 43s. | Development overhead only. This build predates the last working-tree changes. |

The historical replay restored 134 complete lineups, 33 partial, seven empty and one club conflict, wrote 3,340 player rows and queued 175 fixture records. Queue entry did not imply full-video eligibility. The test reconstructed a historical day against an existing larger database. It did not simulate the future absence of already-known season totals, delayed provider edits or an organically arriving workload. The two ingestion measurements cannot be added and presented as a measured live turnaround.

At one request every 250 ms, 429 request slots alone imply roughly 107 seconds if responses are quick. Adding the measured offline processing gives a rough two-and-a-half-minute **illustration** for a promptly drained, similar batch. The current scheduler's polling gaps, rate limits, retries, league scans, player corrections and publication delay can increase that substantially. There is no measured live end-of-match to complete-search percentile yet.

### Time lost on unsuccessful attempts

| Fixture | Elapsed | Outcome |
| --- | ---: | --- |
| 1654180 | 115.4 s queue, 69.69 s intake | Withheld for scoreboard disagreement, returned to waiting. |
| 1656115 | 418.6 s queue, 392.51 s first intake | Ambiguous keeper camera or kit calibration. A subsequent diagnostic failed quickly on reusable observations. |
| 1654188 | 1,118.7 s across the partial exercise | 980.29 s first intake failed, another view was screened, and 73.21 s of the third intake ended when the test was requeued. This is an interrupted job. |
| 1664631 | 37.3 s on the failed attempt | Software import failure, followed later by the separate successful 1,139.8 s run. |

Unmeasured or incompletely measured costs include footage publication latency, complete night-long queue behavior, missed or unavailable recordings, additional streams, GPU startup across many separate processes, a warm unchanged index refresh, energy, bandwidth, manual correction burden and multi-worker conflicts. A reliable estimate needs separate counters for attempted, rejected, retried and successfully indexed games.

## 14. Capacity and storage model

### Throughput is distinct from single-match latency

Let `N` be played fixtures, `p` the fraction with an eligible usable archive, `T` mean successful worker seconds, `R` total worker seconds spent on unsuccessful attempts, and `W` genuinely independent workers. A lower bound on processing time after inputs arrive is `(N × p × T + R) / W`, before serial publication, scheduling, transfer and resource contention. Single-match latency includes queue wait as well. If a fraction of games has no footage, report its size separately. A smaller processed fraction is not a speedup.

| Assumption | Worker s per video | Matches per worker-hour | 175 videos serial | 200 videos serial | 300 videos serial |
| --- | ---: | ---: | ---: | ---: | ---: |
| Six-job observed mean | 1,024.2 | 3.51 | 49.79 h | 56.90 h | 85.35 h |
| Two-job experimental mean | 581.2 | 6.19 | 28.25 h | 32.29 h | 48.43 h |
| Hypothetical one-minute engine | 60 | 60 | 2.92 h | 3.33 h | 5.00 h |
| 100× relative to original mean | 10.24 | 351.5 | 29.9 min | 34.1 min | 51.2 min |

The two lower rows are hypothetical targets. All columns assume that each fixture has a usable recording and every attempt succeeds. The number of available recordings on a real matchday is unknown. No implementation here achieved either full-video time. At 581.2 s, 175 simultaneous jobs in 30 minutes require 56.5 worker-equivalents by total work. Even if every job took exactly the mean, an indivisible worker could finish only three jobs in the window, so the batch would need at least **59** such workers. At 614.2 s, a worker can finish only two in that window. The earlier rough estimate of 54 worker-equivalents used the single 548.2 s run and continuous throughput. None of these calculations establishes an affordable or authorized deployment.

### Constraints any 100× proposal has to confront

- A nominal full video contains 30,600 dense frames. At 10.24 seconds the pipeline would have to process about 2,988 dense frames/s. The best isolated detector loop measured about 130. At 5.584 ms per dense frame, the current ball head alone extrapolates to 171 seconds.
- Exactly one 1,020 s, 30 Hz raw 720p BGR pipe carries 84.60 GB of decoded bytes. The separate 6 Hz preview carries another 16.92 GB. These figures describe local byte movement. The files on disk and the network transfer have different sizes. A ten-second design using the same pipe would move roughly 10 GB/s through these two boundaries alone, before copies, features and inference. Actual network traffic depends on the compressed source's bitrate and repeated reads.
- Even eliminating the entire measured 321.1-second capture interval from the 548.2-second run would leave about 227 seconds if everything else stayed fixed. That optimistic calculation also erases recognition that currently overlaps capture. The actual residual would be larger unless the architecture changed other work too.
- The standalone fastest measured preview was already 33.13 seconds. The current primary and joint solutions together consumed roughly 88–117 seconds in the two experiments. Changing the ball detector alone cannot close the gap.
- If a cheap pass costs `C` and a fraction `f` of full jobs still pay an extra `D`, then average work is `C + f × D`. For an illustrative 5 s pass and a 581 s full fallback, fewer than 1% of games could use that fallback and still average 10.24 s. Local fallback windows have a different cost curve because seeking, decoder warm-up, neighborhood evidence and whole-match recalibration are expensive.

### Local storage

The installed `dist/data` occupied about 2,103 MiB at review time. It includes roughly 988 MiB of intake data, 613 MiB of reconstructions, 381 MiB of reports and history, 66 MiB of signals and a 29.7 MiB main database. It contains multiple revisions and some incomplete work. The 18-match automatic copy occupied roughly 2,571 MiB. The native design database alone reached about 195 MiB after indexing. Some active archival sources live outside the main data directory.

| Two isolated examples | 1664573 | 1664610 |
| --- | ---: | ---: |
| Compressed dense camera measurements | 9.43 MiB | 8.90 MiB |
| Primary timeline directory | 17.71 MiB | 18.77 MiB |
| Joint timeline directory | 18.69 MiB | 19.69 MiB |
| Intake total including the three rows above | 47.04 MiB | 48.34 MiB |
| Recognition signals | 2.98 MiB | 5.02 MiB |
| Evidence and related files | 14.87 MiB | 17.53 MiB |
| Directory outputs in the isolated copy | 4.50 MiB | 4.74 MiB |

Intake, signals and evidence alone amount to about 65–71 MiB per game in these examples. Using 70 MiB as a scenario, 200 fixtures add about 13.7 GiB. Storing 3,575 played fixtures that way would take about 244 GiB before shared indexes, repeat revisions and backups. The disk had roughly 179 GiB free when checked. A single per-job 5 GiB check does not solve retention. The current highlight path stores references and buffers playback on demand. The larger storage risk is duplicated timelines, reports and revision history. Any retention proposal must preserve enough evidence to audit, withdraw, reproduce and recover a published claim.

## 15. Issue register for the design review

The entries below separate confirmed failures, limitations visible in the code and untested risks. They are ordered by the impact of a wrong scouting conclusion or unfinished matchday. The register covers known issues at the pause. Further faults may emerge in validation.

### A. Correctness and evidence

| ID | Evidence or mechanism | Consequence and question to resolve |
| --- | --- | --- |
| A1 | **Observed.** Nearly 11% of active ticks in the 18-match copy contain a reference position. Active play is itself inferred from on-screen graphics and later recovery. | Report coverage on a fixed reference mask as well as a proposed new mask. How much active play was never recognized? |
| A2 | **Observed.** Slot permutations after the 1664573 timing correction and two incorrect synthetic returns in the older path-cover trial. | A stable curve can belong to the wrong player. How will track continuity, side, actual account and event ownership be validated independently? |
| A3 | **Observed.** Missing poses during some gaps, ambiguous keeper calibration and weak or partially hidden radar. | Which cameras are supported? What low-cost evidence predicts that a source is unusable, and what is the false-rejection rate? |
| A4 | **Observed.** A narrow seek shifted evidence by ten seconds. Equality of block length did not detect it. | How will all signals, restarts, saved chunks, alternate feeds and clip clocks share a verified time base under packet loss, repeated frames and frame-rate conversion? |
| A5 | **Model limitation.** Sparse overhead names, controller colors, shirt aliases and panels can repeat or conflict. Some apparent agreement uses the same underlying graphic. | What genuinely independent evidence can recover the same identity after a screen exit or crossing? How should the system abstain and then recover? |
| A6 | **Model limitation.** Ball height is inferred and detector candidates define the fit test. The next controlled reception can follow an unseen contact. | Measure launch, bounce, apex, first contact, last touch, goalkeeper deflection and landing separately. Specify what can be learned when only a single view survives. |
| A7 | **Observed.** 622 of 949 candidate controls have unresolved next-team outcomes. Available passes and tracked runs are dominated by successes. | An observed-only percentage can overstate performance. Model the opportunity denominator and missingness before ranking players. |
| A8 | **Observed.** No focused defensive 1v1 result and only two GK appearances with any focused event in 17 games. | These are crucial positions. Is the problem detection, view geometry, direct-sample requirements, identification, the event definition or all of them? |
| A9 | **Observed.** In all 81,136 rows of the season copy, `possession_won` and `interceptions` had zero positive values and no SQL nulls. The older 25,149-row copy had the same pattern. | Treat these provider columns as unavailable for comparative scoring. A database default may conceal missing input. Never infer that every player won zero possessions. |
| A10 | **Observed.** The shot sample has 25 resolved examples and seven goals. Expected goals and assists are unavailable. The possession target is derived from selected inferred events. | What sample, labeling and calibration would support xG, xA and a defensible possession-value metric by role and situation? |
| A11 | **Code risk.** The raw named-shot path checks some contrary count evidence. Major goals impose a stronger observed-report and per-player budget condition. The preceding key transfer has its own conditions. | Verify that a score conflict, absent shooter, intercepted final ball or repeated candidate cannot inflate shots, key passes, assists or features. Keep the candidate and confirmed levels separate. |
| A12 | **Observed.** Position boards overlap. Goal and assist ties are incomplete. Some names lack an account and some accounts have different names or clubs. | Define authoritative sample dates and conflict resolution for uploads, renamed clubs, transferred players, partial reports, duplicate IDs, board-only profiles and delayed corrections. |
| A13 | **Model limitation.** Exact starting role is sometimes unknown, and a lineup label does not encode changes in responsibility. | A runner passed between defenders or a CB stepping out on instruction cannot be graded solely by measured separation. Specify counterexamples and reviewer criteria for tactical claims. |
| A14 | **Evidence gap.** The current video studies are development fixtures. Some share opponents and VODs. A package for review is not an adjudicated reference. | No independent human-level precision, complete player identity accuracy, unbiased action rate or calibrated video grade has been established. |

### B. Throughput, reliability and release

| ID | Evidence or mechanism | Consequence and question to resolve |
| --- | --- | --- |
| B1 | **Observed.** The experimental mean still requires 28+ serial hours for 175 available videos. The preview alone usually exceeds the ten-second target. | Which facts really need a dense image pass, and what is the cheapest trustworthy source for each? |
| B2 | **Observed.** Full-window ball inference, CPU text/geometry and two whole-match solves all have material cost. | A faster isolated detector can expose a CPU bottleneck. Measure wall time, overlap, memory traffic and consumer backpressure together. |
| B3 | **Structural.** A stream can contain multiple matches or duplicate an already evaluated fixture. Source search and score verification operate largely per candidate. | Can shared stream indexing or verified clock ranges be reused without assigning the wrong game or counting an alternate twice? |
| B4 | **Observed.** A 980-second failure and a 418.6-second keeper attempt consumed capacity before rejection. | Include failed work in throughput. Design early checks that retain recoverable alternate layouts and do not silently reject difficult roles. |
| B5 | **Integration gap.** The Rust scanner does not consume `more`. Manual processing and periodic database scans can occupy the same thread. Provider pacing is per session and cooldown is shared. | Model a burst, late scores, partial lineups, new archive availability, a busy GPU and an extended game pause. Measure when the last eligible profile becomes visible. |
| B6 | **Structural.** One worker lock, per-job leases, an immediate indexing transaction, active pointers and shared derived files limit concurrency. | Give a precise strategy for write ordering, stale jobs, crash recovery, idempotent retries and atomic activation. Unbounded parallel workers against one SQLite file would invalidate the current assumptions. |
| B7 | **Observed.** Full native refreshes consumed 41.11 of 42.54 offline replay seconds. Directory and cross-fixture models depend on the complete report set. | Which work can be incremental? A single corrected match can change teammates, opponents, peer scores, season totals and other matches' model fits. |
| B8 | **Structural.** Interrupted work can reuse camera blocks but cannot always resume the overlapping schedule. Source, solver and reader hashes deliberately reject incompatible caches. | Specify the minimal versioned dependency graph. Which numerical measurements remain valid across model, lineup, clock, score and UI-only changes? |
| B9 | **Observed.** Most disk use is in timeline copies, evidence HTML, measurements and history. The 64 MiB focused index limit is finite. | Give a season storage budget, compact format and retention rules. What survives source expiry, a withdrawal or a request to reproduce an older score? |
| B10 | **Structural.** Native and web views read different data paths. A rankings table can refresh before a player card, saved search, club profile or browser snapshot. | Specify a visible revision boundary, stale-data handling, pending versus unavailable signals and consistent league/role scope. Maintain blank unknowns and a compact layout. |
| B11 | **Observed.** The installed executable, latest native source, Python worker and benchmark DBs are at different stages. A live lease has expired. | Plan a compatible migration and rollback without overwriting squad plans, settings, exclusions, withdrawals, aliases, ratings history or unrelated user edits. |
| B12 | **Untested at scale.** Two speed comparisons, one working clip type and historical API checks do not establish P95 latency or unattended reliability. | Include a full matchday endurance test with interruption, expired URLs, no footage, restricted feeds and real asynchronous arrival. Report what actually completed. |
| B13 | **Structural.** Public archives are opportunistic. The app-open requirement and game guard can delay the exact evening period the owner cares about. | Quantify wait versus compute. Identify which operations are safe during play under the owner's performance constraint. Keep a measurable backlog age and explicit reasons for unavailable fixtures. |
| B14 | **Unmeasured.** Full-motion evidence for the entire 18-match population has not been independently reviewed. Playback, decoding, still samples and aggregate checks establish different facts. | A reviewer must be able to reproduce errors from continuous footage where it is available. State what remains unobservable where it has expired. |

## 16. Design questions for the next agent

The owner welcomes a fundamental change of approach. The next agent should evaluate these candidates against the same criteria. A credible response should consider methods that share neither the current detector architecture nor the current workflow.

| Candidate direction | What it could save | What would disprove it |
| --- | --- | --- |
| Publish independent data products as evidence arrives | A verified result and an initial role profile need not wait for video. Grouping updates can amortize indexing. | Provisional or stale numbers masquerade as confirmed, or the real video queue never catches up. |
| Identify a richer sanctioned structured source | If available and authorized, direct event, roster or replay data could remove whole classes of visual inference. | The data do not exist for public league games, access requires cooperation unavailable at scale, or the source omits off-ball play. No such input is established here. |
| Index a broadcast once and reuse boundaries, calibration and channel information | Repeated fixture searches and handling the same archive could become cheaper. | Reused calibration breaks across setting changes, different sessions, overlays or cuts. Team identity remains uncertain. |
| Reconstruct a cheap full timeline, then verify selected windows | Radar, sparse pitch observations, optical motion and future context might reduce dense frame work. | The cheap pass misses entire high-value actions, cannot detect its own errors, or fallback work approaches a full run. Include a random audit of apparently easy windows. |
| Generate ball proposals or use a smaller specialized model | Reduce high-resolution convolutional work while preserving fast motion and airborne candidates. | Candidate recall drops on long passes, bright kits, crowding, goalmouth action, cuts or unexpected deflections. A detector can be confidently wrong. |
| Rebuild the inference schedule or representation | Shared decoding, early cropping, inference fusion, device-side preprocessing, compact numeric arrays and fewer materialized passes could remove overhead. | CPU readers, original network delivery, memory movement, solver time or reporting become the critical path. A throughput claim must include all stages. |
| Replace sequential corrections with a shared temporal inference model | Joint hypotheses for identity, space, ball, contacts and uncertainty might prevent local repairs from cascading through the match. | It becomes less inspectable, needs labels that do not exist, degrades a rare role or loses the independent comparison currently provided by the primary baseline. |
| Scale by independent fixture workers | A pool may reduce queue time when many eligible VODs arrive together. | Cost, uplink, provider throttling, storage, privacy, serial merging and tail latency make the target infeasible. Give a local-only result and clearly separate optional infrastructure. |

Prior art worth evaluating includes [Glimpse's use of trigger frames](https://www.microsoft.com/en-us/research/publication/glimpse-continuous-real-time-object-recognition-mobile-devices/), the [SoccerNet game-state reconstruction task](https://www.soccer-net.org/tasks/game-state-reconstruction), [selective prediction](https://proceedings.mlr.press/v97/geifman19a.html) and the existing [project tracking research](TRACKING_RESEARCH.md). Look at what each method assumes about visibility, ground truth, camera geometry and compute. Performance from real football, mobile recognition or another game cannot be transferred directly to this application.

### What the owner needs in the proposal

1. **A precise definition of success.** State separate service levels for fixture discovery, reports searchable, first qualified video evidence, complete video evidence and corrections. Say which denominator the 100× claim refers to. Include the number of people receiving useful new evidence.
2. **A comparison of materially different architectures.** Explain why each component exists, the information it adds and the cost of dropping it. Show at least one route that does not assume the current pipeline is fundamentally right.
3. **A capacity model.** Use observed arrival bursts, eligible roster and recording fractions, failed-source cost, fallback rate, hardware, provider limits, concurrent writes, storage and tail latency. Identify the first physical bottleneck and give the expected range, including a pessimistic case.
4. **An accuracy and trust design.** Define the observation, identity, control, tactical attribution and grade criteria separately. Specify handling of estimates, gaps, negative evidence and cases where the software must leave a field blank.
5. **A decisive experiment plan.** For each risky assumption give the smallest discriminating test, baseline, holdout, thresholds, failure signal and fallback. Avoid a chain of tiny threshold changes justified by the same few recordings.
6. **A release plan.** Show component ownership, versioning, migration, index consistency, failure recovery, how to preserve user state and how to roll back. Flag any external service, ongoing cost, access requirement or user decision explicitly. Return the plan for review before implementation.

## 17. Evaluation protocol for a proposed solution

This is a way to make competing plans comparable. Proposed product targets and historical thresholds below are distinct from the current automated admission checks.

### Freeze outcomes before measuring performance

1. **Fix the population.** Record scheduled, completed, played, verified lineup, candidate recording, usable recording, failed source, accepted reconstruction, report and named-evidence counts. Group all streams of a fixture together. Keep an untouched later block of matches from new channels, teams and camera types. The current 18 have already influenced development.
2. **Preserve two samples.** Use representative continuous windows to estimate event rates and a separate stress collection for rare failures. Include both halves, HUD fades, crossings, off-screen movement, end-on views, wide CB isolation, high balls, fast redirects, second balls, crowded corners, halftime, scoreboard overlays, replay cuts, penalties and transfers between clubs. Use the exact regression cases from section 9 as development tests.
3. **Establish independent labels.** For accuracy claims, use original motion, observable and unobservable intervals, reviewers blinded to model output, and a process for resolving disagreements. The earlier evaluation design calls for two independent reviewers plus adjudication. Independent review belongs in model evaluation. Day-to-day scouting should remain automatic. Sampling stills or successfully decoding a recording is insufficient to claim full-motion review.
4. **Compare like with like.** For performance parity, keep source range, timestamps, role sample, roster, category versions, model weights, hardware and report-library size fixed. Separate warm and cold paths. Preserve the reference live mask and also report gains/losses on any newly classified live ticks. Test the identical source first, then alternate perspectives and held-out matches.
5. **Account for unknowns.** For selected observations with `S` known successes, `F` known alternatives and `U` unresolved outcomes, show the range `[S/N, (S+U)/N]` where `N = S + F + U`. This expresses what the unresolved outcomes permit. It is not a statistical confidence interval and cannot correct selection bias. In the 17-match sample the next-teammate count permits 272/949 through 894/949, roughly 29–94%. That is far too wide for a recruitment percentile.

### Record the following metrics together

| Layer | Measurements |
| --- | --- |
| Source and time | Correct fixture and sides, clock residuals, score transitions, duplicate frames, missing intervals and false rejections by camera and HUD type. |
| Detection and position | Per-entity direct, estimated and unknown samples. All-23 simultaneous support. Fixed-mask and open-play rates. Position error quantiles at matched times, both identity-aware and unordered. Number and maximum duration of interruptions. |
| Identity | Correct returns after crossings, swaps, wrong-side credits, ambiguous aliases, unnamed but spatially correct tracks, wrongly confident names, coverage per role and number of independent games per player. |
| Ball | Ground position, projection error, candidate recall, false or missed flights, apex and landing time, after-bounce error, first contact, final toucher, camera-cut behavior and uncertainty calibration. Mark unobservable height separately. |
| Actions | Event precision, recall and timing. Match by time before checking actor. Score correct team, correct actor and correct outcome both separately and jointly. Count missed events, extra events, duplicates and abstentions. |
| Tactical value | True available opportunities, correct initial versus covering defender, keeper inclusion, uncertainty by role, frequency of credible counterexamples, repeated evidence across opponents and failure examples where the player did nothing wrong. |
| Ratings | Cohort size and stability, score changes after removing a game, role and league leakage, recency sensitivity, independent reviewer agreement, calibration and performance against reported-grade, role-only, player-history and event-only baselines. |
| Delivery | P50, P90, P95 and worst elapsed time from provider availability to search, first trusted video update and final revision. Report failures per attempted source, CPU/GPU busy time, bytes, peak RAM/VRAM, write-lock time, queue age and backlog after the last kickoff. |

[PLAYER_SCOUTING_PLAN.md](PLAYER_SCOUTING_PLAN.md#4-accuracy-and-release-criteria) proposes a one-sided 95% lower confidence bound of at least 95% precision and at least 80% recall on observable team changes. For individual credits it proposes a 99% lower precision bound and at least 70% coverage of independently identifiable actions. These higher goals are **unproven**. Repeated frames are correlated. Use fixture- and club-aware uncertainty alongside a conservative finite-sample calculation. A bootstrap on a handful of perfect examples is inadequate. The existing [benchmark code](../siege_ai_v2/scouting_benchmark.py) provides timing-based one-to-one pairing and breakdowns. Its output needs genuine independent labels.

### Existing evidence that can save the reviewer time

- [Earlier masked-player experiment](validation/recovery-20261214/context.json) and [its explanation](RECOVERY_LOG.md) used 468,000 withheld positions at horizons up to six seconds. Historical median error against the withheld tracker measurement was 5.24 m for holding, 4.63 m for a straight line, 3.55 m for nearby teammates and 2.69 m for the fitted model. The latter's P90 was 8.44 m. A more confident subset of 83,767 had a median of 0.66 m. Artificially hiding an otherwise visible player is easier than many real occlusions.
- [Earlier clock evaluation](validation/recovery-20261214/clock-validation.json) reported mean error of 0.89 in-game seconds on 1,434 held-out readings versus 1.53 for straight interpolation. The P99 remained nine seconds. Source links must use the source timeline and preserve their offsets.
- The [installed 12-match report](PLAYER_SCOUTING_RESULTS.md) found 806 distinct candidate actions, 680 candidate controls and 3,876 off-ball observations. Of 186 accounts, 107 had at least one candidate action. Only eight player-role pairs had resolved next-team outcomes with a text cue in multiple games. This is a different definition from the 107 focused accounts in the 17-game experiment.
- The earlier release generated 120 control windows and 301 blind movement situations. Those are review materials. There is no completed independent benchmark establishing the required video grades.

### Failure and recovery scenarios a release plan should cover

Simulate application close during preview, camera minute, joint solve, report activation and index transaction. Reopen with an expired lease. Change a fixture score and a participant while work is in flight. Supply a stale weights hash, missing block, interrupted archive, duplicate source, withdrawn user, limited disk, active game and provider cooldown. Check that completed evidence remains readable, incomplete work is clearly identified, no game is counted twice, and protected squad and user records survive.

For a real matchday trial, log the actual provider publication time whenever possible, first poll, roster acceptance, each source decision, first usable frame, final camera block, reconstruction, admission, report activation, native index revision and visible UI result. Record residual unfinished jobs after the target window. Run long enough to show whether the system drains a backlog before new fixtures arrive.

## 18. Evidence map and review instructions

### Local artifacts

| Purpose | Where to inspect |
| --- | --- |
| Earlier product intent and engineering assumptions | [Product plan](PRODUCT_PLAN.md), [technical plan](TECHNICAL_PLAN.md), [engine plan](ANALYSIS_ENGINE_PLAN.md), [tracking redesign](TRACKING_REDESIGN.md), [Clubs calibration](CLUBS_CALIBRATION.md) |
| Previous installed build | [Release note](SCOUTING_RELEASE.md), [player results](PLAYER_SCOUTING_RESULTS.md), [12-match timeline audit](validation/player-scouting-20261214/after.json), [profile audit](validation/player-scouting-20261214/profile-audit.json), [role audit](validation/player-scouting-20261214/by-role.json) |
| Source coverage and difficult recordings | [Discovery proposals](validation/attribution-20261214/proposals.json), [additional view attempts](validation/attribution-20261214/more-views.log), [keeper diagnostic](validation/attribution-20261214/debug-keeper.log), [HUD variants](validation/attribution-20261214/hud-comparison.log) |
| Baseline and experimental versions | [Pre-optimization code subset](validation/attribution-20261214/speed/reference/), [recorded hashes](validation/attribution-20261214/speed/reference/versions.json), [matched case 1](validation/attribution-20261214/full-fast-1.log), [matched case 2](validation/attribution-20261214/full-fast-2.log). The subset is not a complete reproducible environment. |
| CPU, dense detector, preview and clock | [CPU](validation/attribution-20261214/profile-cpu.log), [dense model loop](validation/attribution-20261214/inference-times.log), [6 Hz to 30 Hz alignment](validation/attribution-20261214/compare-rate.log), [preview](validation/attribution-20261214/preview-speed.log), [field seek alignment](validation/attribution-20261214/line-up.log) |
| Fixture, leaderboard and historical replay | [Full inventory](validation/attribution-20261214/verified-inventory.log), [season backfill](validation/attribution-20261214/season-fixtures.log), [leaderboard tie repair](validation/attribution-20261214/boards-confirmed.log), [public reader](validation/attribution-20261214/dayfeed.log), [offline replay](validation/attribution-20261214/dayreplay1.log), [offline replay with native index](validation/attribution-20261214/dayreplay2.log) |
| Identity, focus, display and corrections | [Earlier identity study](validation/attribution-20261214/diagnostic.json), [panel diagnostic](validation/attribution-20261214/panels.json), [17-report verification](validation/attribution-20261214/preview-pins.log), [native screen audit](validation/attribution-20261214/profiles13.log), [highlight test](validation/attribution-20261214/native-play2.log), [withdrawal round trip](validation/player-scouting-20261214/identity-full-cycle.log) |
| Prior test runs | [Preservation tests](validation/attribution-20261214/py-preserve.log), [season and related tests](validation/attribution-20261214/hotday-tests.log), [native automation tests](validation/attribution-20261214/native-auto.log). The 84-test and 65-test Python runs cover earlier states. They overlap and do not certify every later edit. |

### How to trace one result without changing the app

1. Start with a known dataset from section 2. Keep the report, database and source pointers from that same dataset. Use read-only SQLite access. A copy of the main file alone may omit WAL transactions, auxiliary databases, outside archive folders and active report revisions.
2. For a fixture, inspect `fixtures`, `player_matches`, `lineup_health`, `lineup_revisions` and `vod_processing_queue`. A table introduced by a newer experiment may be absent from an older database. Use `scouting_sources.sql` to understand which matches are eligible. Multiple candidate rows represent views of one match.
3. Follow `scouting-evidence/<fixture>/refresh.json` and `insights.json`. Match the revision to `scouting-intake/<source-key>/<revision>/timeline.json` or the active `scouting-reconstructions/<fixture>/` revision. For older archives see [active source selection](../siege_ai_v2/scouting_report_cache.py). Never choose the newest folder solely by modification time.
4. Inspect the paired `evaluation.json`, `primary.txt`, `active.txt`, `source.json`, `screen.json` and `attempts.jsonl`. Match the primary camera block hashes and replay revision. The intake timer starts at `ended − seconds`. A modification time earlier than that start means the file was reused. Use the matching queue log for total wall time. The separate `scouting-jobs.sqlite` stage rows cover reporting steps only.
5. To reproduce the coverage tables, traverse each active timeline once, retain `live` ticks, apply the code tests in section 9 and sum numerators and denominators across fixtures. For the open-play subset require `review_phase` equal to `open`, using `open` for an absent field. Use [interruptions](../siege_ai_v2/scouting_release_audit.py#L21) for contiguous gaps. For the paired experiment compare by fixture, VOD, start, tick, team and slot before any spatial reassignment.
6. For an individual event, inspect the account's `focus.events` record, raw cue span, control spell, relevant neighboring actions, role and withdrawal state. Compare the summary with the directory's checksum-prefixed observations file. Match the native `stats_summary_json` sample and league to its original reports. Keep raw tactical evidence and grade inputs distinct.
7. For historical data quality, check the exact definition of each audit. [scouting_release_audit.py](../siege_ai_v2/scouting_release_audit.py) checks timeline and report integrity. [scouting_profile_audit.py](../siege_ai_v2/scouting_profile_audit.py) checks displayed data. [scouting_validation.py](../siege_ai_v2/scouting_validation.py) prepares independent observation windows. [scouting_benchmark.py](../siege_ai_v2/scouting_benchmark.py) evaluates labels. The tools serve different purposes and some validate the current code fingerprint, so an older valid artifact can fail a newer compatibility check.

### Scope of the review

The requested next deliverable is a reasoned engineering plan. Preserve the present state while reviewing it. Do not start the desktop, dispatch jobs, refresh live data, overwrite binaries, migrate databases or publish footage as part of this review. A calculation or historical result should be labeled as such. Independent validation remains outstanding.

This document can be handed to another agent by itself. The links provide local evidence if the reviewer also has workspace access. Keep the databases, user-owned squad data, personal identifiers, account mappings, private notes and provider access details local. The central decision is which architecture can produce reliable, current player information at matchday volume, with measurable coverage, latency and cost.
