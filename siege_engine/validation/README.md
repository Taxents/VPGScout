# Blinded release audit

This is an offline evaluation tool for an independent study steward. It never writes to the library, publishes a rating or downloads footage. Every command uses a new output file or directory. Keep the candidate package and study database copy fixed between registration, export and scoring. Run commands from the workspace root.

## 1. Check what exists and reserve a block

```powershell
$py = '.\siege-studio\runtime\v3\Scripts\python.exe'
$db = 'D:\audit\private\vpg_intelligence.sqlite'
$study = 'D:\audit'
& $py -B -m siege_engine.validation status --db $db --out "$study\private\inventory.json"
& $py -B -m siege_engine.validation schema --out "$study\private\formats.json"
& $py -B -m siege_engine.validation draft --db $db --start '2026-12-15T00:00:00Z' --stop '2026-12-22T00:00:00Z' --out "$study\private\plan.json"
```

The example dates describe a potential week. Choose an untouched block before testing. The included start and excluded end are absolute UTC instants. Registration requires that the entire block has elapsed. The earliest allowed kickoff is 15 December 2026 UTC. A future fixture flagged complete is ineligible. The inventory command always reports preliminary readiness and never interprets existing archival results as held-out trials.

The draft is private and deliberately incomplete. The schema command describes the plan, prediction file, response file and fixed scoring rules. An independent steward must check the following before registration.

- Extend `development` beyond automatically recovered runs and confirmed recordings. Include every fixture, recording, camera pilot and training source seen during development. Preserve each recording's actual fingerprint. A missing fingerprint is allowed only for a previously confirmed historical VOD that had no saved digest.
- Check every source login and stable owner identifier. Record aliases under the same owner. The cached catalogue is cross-checked whenever available. Unknown owners remain unresolved. Never infer ownership from a player's name.
- Validate club continuity. Exact provider slugs, season and league membership, official names, recorded lineup repairs and historical provider identifiers form club groups across leagues. The optional entries in `club_ids` can link verified older aliases and must agree with local provider IDs. Ambiguous groups are withheld. A stable, verified slug does not require an additional numeric ID.
- Account for every completed, played fixture. For each recording, remove its fixture from `unavailable` and add a view for **every** perspective to `views`. Keep a short reason when no usable source exists. Include end-on and unfamiliar cameras. Do not select by reconstruction success. The steward checks both teams, the fixture, recording ownership, clock and source boundaries independently of the model.
- Each view supplies `match_id`, `source_type`, `source_key`, `source_sha`, `channel`, `channel_id`, `camera`, `halves_ms` and `stress_ms`. Use the numeric Twitch VOD id as text or the local content fingerprint as the source key. A Twitch fingerprint may remain null until candidate ingest. Local media require their verified digest at registration. Half ranges are two disjoint [start, end) intervals in **absolute source milliseconds**. They span entire halves including quiet passages and cuts. Use an empty stress list or nominate difficult 20-second passages with `at_ms` and a brief `reason`.
- Pin the candidate algorithm, training cutoff and separate SHA-256 digests of the video and VPG-only grading models. Training must end by the earliest allowed kickoff. Leave both model fields null when no independent grade comparison is available. The tool can still measure event accuracy. A missing baseline or candidate blocks qualification.
- Confirm `complete_inventory` and `sources_verified` only after genuine checks. Preserve the plan, registration and printed SHA-256 receipts outside the editable review folders. The hashes detect changes but cannot prove who prepared a file or whether a human watched the motion.

```powershell
& $py -B -m siege_engine.validation register --db $db --plan "$study\private\plan.json" --out "$study\private\registration.json"
```

Registration rejects prior attempts in the held-out block. It records both missing and disqualified sources. All views of a fixture stay together. Any development overlap disqualifies the fixture. The draw selects one perspective deterministically without inspecting detection confidence, names, live masks or outcomes. Up to ten 20-second windows per half, balanced across fixtures, provide up to 240 draws. The reserve allows for obscured motion. All draws remain in the audit. Stress requests overlapping a primary draw are skipped and counted separately.

## 2. Run the fixed candidate once and seal forecasts

Run the normal candidate worker against the registered source and full fixture range in the study copy. The chosen perspectives are in `payload.frozen.selected` in the private registration. Keep failed attempts. A rejected or review-only result contributes zero predicted actions. An attempt that cannot be bound to the exact source remains a missing prerequisite. Do not tune, select among retries or replace failed matches.

If forecasts exist, provide one record for each registered fixture, VPG account and verified role, even for an abstention. Use null for an unavailable grade. The registered candidate and VPG-only baseline must use the same 1–10 target without access to review labels. The VPG-only forecast must exclude video inputs. The tool independently calculates the historical position mean from verified, reported pre-cutoff 11v11 fixtures. It hashes the contributing history and never substitutes held-out VPG grades for independent labels.

```powershell
& $py -B -m siege_engine.validation export --db $db --registration "$study\private\registration.json" --forecasts "$study\private\forecasts.json" --private "$study\private\sealed" --packet "$study\review"
```

Omit `--forecasts` for an event-only audit. Export fixes the candidate revision, active unsuppressed actor credits, roster, timings, source fingerprints and forecasts before review. Protect `sealed\key.json`. Only the independent motion preparer needs `sealed\steward.json`. Both files stay private. Share only the separate review folder and blinded original motion with the reviewers.

## 3. Prepare independent motion and two reviews

The steward file maps anonymous media ids to original source ranges, VPG accounts and sides. Prepare temporary motion under those opaque filenames. File names use the task id and a media extension such as `.mp4`. Event files are exactly 20 seconds. Preserve the original timing. Mark unobservable spans when motion is genuinely obscured. Hidden intervals use milliseconds relative to the start of the scored window. They cannot overlap an annotated action. An uncertain actor alone does not hide an event.

Supply a neutral roster key for event review. Team A is the recorded home fixture side and B is away. Actor tokens require independent visual identification against verified accounts. Never use inferred player ordering, VPG usernames as gaming handles, model tracks or candidate assignments for the key. Leave uncertain actors null. Do not expose candidate outputs, rating history or the private key.

Prepare role targets from both original halves. The steward must independently identify the indicated subject, mask names and score, and keep the target anonymous. Record unavailability if a role cannot be assessed. Have each reviewer complete role grades before event identification. The separate grade and event ids deliberately differ. Discard temporary media after review according to the agreed recording policy.

Two independent human reviewers each open their own copy of `review.html`. The offline worksheet uses local motion files and saves drafts on request. The blank `response.json` is also available for controlled data entry. Empty windows require explicit complete review. Missing labels, duplicate keys, invalid accounts, cross-side bindings, hidden-time annotations, incomplete attestations and stale packet digests are rejected.

```powershell
& $py -B -m siege_engine.validation check --packet "$study\review\packet.json" --response "$study\private\first.json"
& $py -B -m siege_engine.validation import --db $db --key "$study\private\sealed\key.json" --first "$study\private\first.json" --second "$study\private\second.json" --adjudication "$study\disputes" --out "$study\private\initial.json"
```

When the first two reviewers disagree, the initial report identifies how many tasks require adjudication. Give only the dispute packet and the corresponding blind motion to a third independent human. Their own survey resolves the disagreements. They never see the first two answers or the predictions.

```powershell
& $py -B -m siege_engine.validation import --db $db --key "$study\private\sealed\key.json" --first "$study\private\first.json" --second "$study\private\second.json" --third "$study\private\third.json" --out "$study\private\result.json"
```

## 4. Interpret the result

- Matching uses action type and source time only. It maximizes one-to-one matches within 500 ms and then minimizes total timing error. A hidden interval separates assignments. Sides, actors and outcomes are checked only after pairing. Any disagreement in these fields, difficulty, observability or event count requires adjudication. Two grades within half a point are averaged. Other grade disagreements require the third reviewer.
- The primary score uses all visible portions of all representative draws. At least 200 fully observable continuous windows are required. Separate stress results cannot raise the primary score. Team precision counts correct team events over all predictions. Recall uses independently team-identifiable truth. Named precision counts correct actor and team over every named prediction, including extras and unverifiable claims. The report also shows upper bounds for unverifiable claims, coverage, misses, duplicates, abstentions, timing and sample sizes.
- The requested point thresholds are 95% team precision, 80% team recall and 98% named precision. Paired held-out mean absolute error must strictly beat both registered VPG-only forecasts and the historical position mean. The tool also reports RMSE, role and league slices, reviewer agreement, exact one-sided 95% binomial lower bounds, whole-fixture and whole-club bootstrap diagnostics and worst leave-one-fixture-out rating differences. Correlated observations limit the binomial interpretation. Inspect sample size, uncertainty, missed opportunities and sensitivity before any independent release decision.
- Exit 2 means prerequisites are missing. Exit 3 means completed evidence failed a requested threshold. Exit 4 identifies invalid inputs, stale records or unsafe paths. Exit 0 on a completed evaluation means eligible for independent review only. The command never activates `vod_tactical` or changes the VPG index.
