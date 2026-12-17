# Scouting implementation | 14 December 2026

[Open the test build](dist/siege-studio-history.exe) · [Engineering plan](SCOUTING_ENGINEERING_PLAN.md)

In Scouting, enter a VPG ID, handle or club and press Enter or **History**. A local list separates reused names by participant ID. Try VPG 378892 to inspect one participant across all three fixtures. **Live VPG** remains available for an explicit online lookup. The native player and club pages also expose **Fixture history**. It lists non-forfeit player-match records, including rows without reports. It groups multiple rows by fixture and withholds report links for contradictory player lineups. The release executable is separate from the installed build. It shares the existing local database. No publication rules changed.

**Import VOD** accepts a fixture ID and home and away scoreboard tags. Leave the other boxes empty to reuse a verified source or look for one eligible broadcast in the local club catalogue. If several sources match, enter a Twitch VOD ID or URL. To specify a match within an archive, supply its start and duration in seconds, including both halves. Studio checks the lineup, advancing match clock, both tags, score transitions and final score before camera reconstruction. These checks are a screen for source mismatches. They cannot establish that the submitted abbreviations belong to those clubs.

**Refresh trials** runs the three original revisions offline through the local Python workspace. **Import replay** accepts an absolute folder with manifest.json and timeline.json, checks the revision and the 22-person fixture roster, and can retrieve missing observations from the registered broadcast. A single request survives restart in scouting-requests.sqlite. The gameplay guard pauses processing if FC is running or Windows process visibility is unavailable. The coordinator retries a paused request after a minute. A failed request can be submitted again. Completed observation blocks remain on disk.

The public broadcast workflow currently requires a compatible 720p HUD, CUDA inference, FFmpeg, the project Python environment and a completed 22-person fixture. It reads a single broadcast and can reuse previously reconstructed multi-camera replays. The 6 Hz screening pass and radar extraction share the temporary frame store. Camera measurements use 30 Hz ball and 15 Hz body detections with one second of adjacent context. A combined source pass reads names and overhead markers. Partial controller blocks are discarded and recovered independently. Reconstruction preserves a source-bound radar control for comparison and refuses unexplained motion jumps.

**Recruitment** opens [the comparison view](dist/data/scouting-dossiers/index.html). Search by ID, name or club. Compare the same role across players, inspect every eligible fixture, and save a trial question and notes to the browser shortlist. Export the shortlist to preserve it outside that browser. Local snapshots contain VPG records. Keep them private.

The first capture includes 10,790 appearances across 3,558 completed fixtures. Appearance eligibility requires an unambiguous participant and matching side name and slug. The view omits future kickoffs marked complete, forfeits and unconfirmed lineups. Positive reported match ratings serve as a proxy for available stats. The snapshot stores no game rating as a video grade. It records 933 formation forecasts across 586 scheduled fixtures. A forecast requires a strict majority of up to eight previous reported formations and at least three examples. The panel links each example, including counterexamples. These forecasts have no measured accuracy yet.

Capture time is the earliest supported availability time for legacy records. A historical query before the first capture fails. Later refreshes compare the first forecast with an unchanged fixture, date and sides once a formation is reported. Use an ISO timestamp with UTC offset to rebuild the last available snapshot at a cutoff. Dossiers link to the immutable report directory under each fixture's history folder. Current and archived reports have separate checksum checks.

## Report evidence

| Fixture | Repeated lobby matches | Control spells | Transfers to inspect | Turnovers to inspect | Unresolved spell endings | Observable movement windows |
|---|---:|---:|---:|---:|---:|---:|
| [Noir Nexo vs ACG Prolific](dist/data/scouting-evidence/1664581/index.html) | 11 | 151 | 14 | 5 | 132 | 154/490 |
| [Noir Nexo vs Mindset](dist/data/scouting-evidence/1654168/index.html) | 0 | 127 | 8 | 0 | 119 | 158/366 |
| [GMK Villarreal CF vs Noir Nexo](dist/data/scouting-evidence/1654206/index.html) | 10 | 114 | 7 | 0 | 107 | 146/435 |

These are anonymous candidates derived from observed proximity. They are unsuitable for pass completion, turnover rates or individual credit. Zero candidates does not establish that no event occurred. ACG and Villarreal share participants. The sum of lobby matches counts fixture appearances. Lobby links open the earliest and latest qualifying source reads. The Mindset fallback examined 180 pre-kickoff samples without identifying a usable formation.

**Unresolved changes of side** lists rejection reasons. Short gaps within a shot open on the map. Long gaps and cuts remain separate. Movement windows describe forward displacement and the distance of opponents to a straight line. They cannot establish intent, opportunity quality or responsibility. The earlier-fixture comparison uses the same VPG participant and position group, earlier kickoffs and reported statistics. Historic import times are unavailable. The existing Studio index and playstyle are separate from the trial analysis.

## Source-frame and identity checks

The separate nameplate scan processed 18,805 timeline samples. It reads a PC badge and text, looks for a unique exact normalized handle on the fixture roster and tests whether one visible body can be assigned to one projected track. Each interval needs repeated matches, a stable segment, shirt evidence trained outside the current time block and side agreement from other participants. Identity suggestions remain experimental. The method misses other badge designs, hidden names and many crossings.

| Fixture | Nameplate intervals | Participants with leads | Full possible controls inside intervals | Source checks with both ends supported | Recovery windows | Central outlet windows |
|---|---:|---:|---:|---:|---:|---:|
| ACG | 11 | 3 | 1 | 5/14 | 4 | 69 |
| Mindset | 7 | 4 | 0 | 0/4 | 0 | 69 |
| Villarreal | 11 | 4 | 5 | 3/18 | 2 | 85 |

All six possible controls with nameplate coverage have unresolved endings. Do not infer named turnovers or a loss rate. The profile buttons show the observation count and jump to a proposed track interval. The review form may suggest a participant for a fully covered control. An operator must check the source and team independently. Draft changes and reversals update the affected profile in the current report.

A separate scan used overhead controller colours, shirt evidence, time-separated nameplate anchors and track continuity. It produced 450 candidate intervals for four participants, comprising 124 at ACG, 87 at Mindset and 239 at Villarreal. The 22 same-broadcast time-block checks cannot establish identity accuracy. The 13 proposed Villarreal controls include three possible transfers and ten unresolved endings. None qualifies for named publication.

**Blind assessment** opens [69 anonymous cases](dist/data/scouting-blind/4bc96dd789e2de4e9ff33da2b0bcf29686f850ca075214976111af196575e803/index.html). These include 22 defensive cover, 17 central support, 16 goal protection and 14 wide movement prompts. No throw qualified. The deepest player is a geometric proxy. Check the role before drawing conclusions. The reviewer locks an opportunity judgement before seeing the next two seconds. Export individual responses and keep key.json separate from reviewers. Local blinding is procedural. Simulated browser reviewers test export and disagreement handling only.

Source checks use cached 30 Hz ball and 15 Hz body detections. Five of eight supported changes were previously unresolved. Only two met the separate sustained-run check. Source checks remain independent of the published credit path. Selected original frames were inspected for ACG, Mindset and Villarreal. These samples do not establish precision, recall or full-motion review. At ACG ticks 2077–2080 a shirt mismatch during an aerial challenge rejected an otherwise plausible overhead match.

The defensive response panel separates movement before a possible loss from recovery over the following two seconds. It withholds ambiguous crossings and interrupted paths. Deepest-player and second-deepest measurements are geometric references. An inferred role, a defensive error or a feasible pass needs further evidence.

## Correction workflow

1. Open a report and expand **Review an identity interval**. Use **View interval** and the source footage to check the selected anonymous track. Choose the mint team only when its side can be verified.
2. Enter side evidence, reviewer, participant and justification. Record a change, correct it or undo it. Drafts are tab-local. Export the JSON before closing.
3. Validate and import a draft into a new isolated SQLite ledger. Supply the matching revision folder and a new filename. The importer refuses a mismatched revision, unsupported interval, wrong team, duplicate attribution or existing target.

```powershell
python -m siege_ai_v2.scouting_annotations siege-studio/validation/active-three-camera-20261213/noir review.json review.sqlite
```

The ledger contains the input, append-only decisions and current review credits. Record an open-play outcome separately from identity. Reassigning an actor preserves the reviewed outcome. The reviewed rate excludes ineligible spells and stays unavailable while any included outcome is unknown. Its sensitivity range shows the two extreme treatments of unresolved outcomes. It describes only the reviewed subset. Export the draft for durable storage.

The positioning panel compares the subject two seconds before, at and two seconds after the trigger. It reports depth, rank, line distance and opponent separation. A full direct fragment with no crossing can be selected in the identity review form. A positional rank describes that moment only. It cannot verify an assigned role. Blinded reviewers should complete their assessments before they see this panel.

Run `python -m siege_ai_v2.scouting_consensus path/to/batch --reviews first.json second.json --ledgers review.sqlite` to reconcile independent scores and identities. Supply one current ledger per fixture. A disputed score, a reviewer shared with the identity decision, or partial identity coverage withholds the case. The result includes case IDs and equally weighted match fractions only after multiple matches. It never writes published grades. Reviewer codes are self-declared. Independence still requires external oversight.

## Engineering checks

Run from the repository root. The browser check uses temporary synthetic assignments and a generated clock video. It exercises correction export, isolated import, reversal and synchronized playback. It does not validate real-world identity or source motion.

```powershell
python -m siege_ai_v2.scouting_audit
# Optional network step for the three staged public VODs, with gameplay guard
python -m siege_ai_v2.scouting_name_scan noir mindset villarreal
python -m siege_ai_v2.scouting_controller_scan noir mindset villarreal
# Cached offline run and browser tests
python -m siege_ai_v2.scouting_pipeline --offline
python -m siege_ai_v2.check_scouting_dossiers
python -m siege_ai_v2.check_scouting_blind
python -m siege_ai_v2.check_scouting_consensus
python -m siege_ai_v2.check_scout_evidence
python -m unittest discover -s siege_ai_v2 -t .
siege-studio/build_msvc.cmd test --offline scouting_evidence -- --include-ignored
```

For an earlier capture use `python -m siege_ai_v2.scouting_dossiers --as-of 2026-12-13T23:06:00Z`. Compare independent exports with `python -m siege_ai_v2.scouting_blind path/to/key.json reviewer1.json reviewer2.json`. Use `python -m siege_ai_v2.scouting_benchmark adjudicated.json` for one-to-one possession change matching. The input specifies tolerance_ticks and non-overlapping windows with fixture, report hash, revision, start inclusive, end exclusive, observable, reviewers, full_motion, adjudicated, mint side and changes. The tick of each reference is the first secure receipt and team is the losing side. Timing determines the match. Team, actor, receiver and outcome are scored separately. Anonymous predictions abstain on named credit. The per-fixture bootstrap is exploratory and cannot authorize publication.

The preflight snapshot was restored independently and passed SQLite integrity and logical dump checks. Three legacy runs in the database refer to fixture 1658021 or no fixture. None belongs to the three trial reports. Existing approved player rows remain at zero. The refresh uses a snapshot, an exclusive SQLite lock, input hashes, staged files and per-report cache validation. A failed refresh can be retried. The earlier report index stays available until its replacement is complete.

The Python worker stores stage attempts, elapsed seconds, pause and failure reasons, and free space before and after each attempt in scouting-jobs.sqlite. Free space includes other Windows processes. When the next worker obtains the exclusive lease, it marks unfinished attempts interrupted and checks saved blocks again. The native queue pins the tracking revision for an imported replay. The project still requires local Python dependencies.

## 14 December verification

The Windows test executable matched the release output. The Python suite passed 835 tests. The default Rust suite passed 17 with 32 ignored. A separate native history run passed both tests including the local fixture check. Browser replay exercised 81,570 active playback ticks. This verifies playback and exports with synthetic checks. Full-motion validation against original gameplay remains open.

The guarded offline retry resumed after FC closed, completed all 12 fixture stages and regenerated the dossiers and anonymous assessment. The three archived reports passed checksum checks. Browser tests used temporary identity assignments and simulated outcomes. No verified player records were published.

| Fixture | Positioning windows | Continuous fragments eligible for identity review | Blind cases with continuous fragments |
|---|---:|---:|---:|
| ACG | 115 | 93 | 17 |
| Mindset | 114 | 84 | 17 |
| Villarreal | 82 | 63 | 16 |
| Total | 311 | 240 | 50 |

Near possible controls the two-player crossing comparison found one isolated ACG case at tick 3845 and excluded three others. It compares both exit permutations using changes in velocity and checks whether trimming the observation window alters the result. A lower motion cost cannot certify an identity. The synthetic crossing test verifies an exchange and abstention on a tie. The other two matches had no eligible direct close pairs near controls. Crossings during missing observations remain unmeasured.

## Fourth development fixture

[Casa Pia AC - Grow uP vs VYRE Heritage](dist/data/scouting-evidence/1654178/index.html) used Twitch 2953180100 from 1290 to 2280 seconds. The initial estimated offset showed a different fixture. The registered window passed the clock, team tag and score screens. The capture predates the capture-version manifest and is marked legacy. This fixture was used during development and cannot supply independent evaluation.

Run `python -m siege_ai_v2.scouting_intake --reports 1654178 auto auto auto CUP HTG` from the workspace. The same source can be pinned with `1654178 2953180100 1290 990 CUP HTG`. The process checks for FC before and during processing. It retains measurements and local report revisions. The match has 5,940 timeline samples at 6 Hz, including 4,932 active samples.

| Supported positions | First fused version | Ball-only camera recovery |
|---|---:|---:|
| All 22 players | 2,614 | 2,614 |
| Ball | 2,891 | 3,139 |
| All 23 together | 2,494 | 2,496 |

646 active samples had all 23 directly observed. Support includes reconstruction. Neither number measures positional or identity accuracy. Radar alone supported 1,455 of 4,911 active samples. The final reconstruction gained 1,079 and lost 38 on the common active samples. No motion jumps exceeded the configured limits. Applying the extra camera fits to players reduced joint support to 2,472, so only ball reconstruction uses those fits. Direct player coordinates were unchanged. Some estimated positions and display guides changed. The new fits are excluded from action and identity claims.

The report contains 107 possible control spells, 10 possible completed transfers, one possible turnover and 96 unresolved outcomes. The [turnover passage](https://www.twitch.tv/videos/2953180100?t=1713s) was inspected in selected source frames. The change of possession looks plausible. The evidence cannot establish responsibility. The 91 positioning windows include 16 selected for blind review. The evidence screen and independent assessment remain separate.

The revised OCR reader compares three character widths, counts at most one observation per crop and rejects conflicting participant IDs. Each new reader and roster mapping has a separate cache. Interrupted scans leave the previous complete set selected. The number of exact reads rose from 99 to 192 and body associations from 28 to 59. Six short intervals across three participants met the internal consistency checks, totalling 38 player ticks. Five overlap possible control spells and one contains a complete spell. All five outcomes are unresolved. No independent confirmation or published credit follows from these overlaps.

The revised Python suite passed 844 tests. Three native history tests passed, including searches for all 88 player appearances across the four fixtures. The Windows test build still requires the Python workspace. The local browser exercises use simulated review decisions where identity confirmation is required.

## Outstanding release gates

- Validate the native interaction on a clean installation and exercise direct ID, conflicting aliases and historical club searches through the packaged UI.
- Obtain independent controller and body anchors. Evaluate crossings, resets and withheld cases against labelled footage. The current assignment solver compares alternatives inside fragments and splits at ambiguous crossings.
- Validate control boundaries on original frames and expand action types. Recheck all missed changes of side and evaluate untouched fixtures outside the Noir Nexo cohort.
- Validate role intervals, defensive handovers, keeper decisions, lane timing and opportunity denominators. Do not equate every movement window with an opportunity.
- Assemble evidence for longitudinal video tendencies, validated pre-match snapshots and recruitment decisions. Prior fixture medians are descriptive.
- Collect independent blinded labels for role-specific calibration. The offline evaluator rejects overlapping clubs and sources, compares a regularized model with role and raw baselines and estimates fixture-level uncertainty. Its synthetic tests establish code behaviour only.
- Exercise clean install, interrupted upgrade, gaming pause during sustained work, expired VOD, overnight import and rollback. Staged report refresh is one part of unattended ingestion.
