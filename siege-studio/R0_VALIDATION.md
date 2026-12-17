# R0 · Preserving saved work and repairing lineups

13 December 2026 in Brussels · [Product plan](PRODUCT_PLAN.md) · [Fixture inventory](validation/fixture-inventory.json)

## Live database changes

The migration copied the distribution database with the SQLite backup API. It checked the restored file against the SHA-256 manifest and ran the migration twice on a disposable copy. It restored the original again to check rollback. The live writer used one immediate transaction, compared the outcome to the rehearsal and verified the original shortlist, contracts and squad data before committing.

[Migration result](validation/r0-applied.json) · [Independent readback](validation/r0-readback.json) · [Original database manifest](backups/r0-20261212T230848-778001Z/manifest.json) · [Index revision](validation/r0-indexes.json)

The first before/after comparison found 373 added appearance rows and no prior appearance removed or replaced. The two shortlist entries, one saved squad plan, 94 contract records, all queue records, historical player stats and club motif rows matched. Both shortlist entries and all 27 squad slots linked to stable VPG participant IDs. Of the 94 contract references, 74 had compatible evidence, seven lacked confirmation with the listed club and 13 lacked a known ID. No contract was reassigned.

| Local lineup state | Before | After |
|---|---:|---:|
| Complete under strict 22-player join | 313 | 349 |
| No player rows | 2,908 | 2,878 |
| Only one team | 246 | 245 |
| Both teams partial | 34 | 35 |
| Team mismatch | 42 | 42 |
| Missing or duplicate ID | 8 | 2 |
| Extra appearances | 3 | 3 |
| Total eligible | 3,554 | 3,554 |

The 3,554 eligible fixtures each had one matching queue entry with the same league, teams, kickoff and score. There were 772 administrative queue entries outside the eligible set. Only one fixture had a cached window. A complete lineup is not proof of available footage, appearance in a particular video or individual attribution.

## Public source verification

The [46 public fixture responses](validation/r0-sources) contain match and appearance fields from VPG, including both reported flags where available. Six development fixtures were selected explicitly. The other 40 were two missing and two incomplete local records per tracked league. The responses contained 16 complete, 22 partial and eight empty lists. Both reported flags can be true even when the returned list is empty. Preserve that distinction.

Fifteen complete and four partial lineups added information. Eighteen partial revisions were retained as evidence without replacing existing rows. Empty responses did not erase appearances. Fixture 1658023 returned 22 player IDs, but the local table also had an extra zero-ID row. It remains disputed. The migration preserved the historical row and recorded the discrepancy. The source checks do not constitute a league-wide availability estimate.

A [second cohort](validation/r0-priority-report.json) used the independent research database to select 21 incomplete fixtures with 22 candidate rows elsewhere. Public VPG responses confirmed all 21. Fifteen merged immediately. Six required [repair of 123 placeholders](validation/r0-placeholder-report.json). Each required all 22 player handles and teams to match and every existing positive ID to agree. Only zero-ID rows with empty match context and no statistical values qualified. The original 123 records in `lineup_placeholders` matched the pre-repair backup field for field. Per-player profile lookups now skip complete matches, existing IDs and already occupied handles.

The [final readback](validation/r0-final-readback.json) compared all 22,731 original appearance keys and fields with the installed database. It found 692 additional rows, no removals, the 123 archived placeholders and five result corrections for [fixture 1657480](validation/r0-priority/1657480.json). Those five records had a blank result and zero goals against. The source confirmed a 0–3 loss. All other fields on these five records were unchanged.

Of 2,878 fixtures without local appearances, 2,869 have no recorded lineup health result and nine have an empty source response. The scan rotates across leagues, selecting up to 20 due matches. The checked batch contained two from every league. Unseen records precede retries within a league. Existing scans run while Studio is open with automatic processing enabled. A single batch does not finish the backlog.

## Identity and evidence controls

- The original saved names remain intact. The reference table associates each saved slot with a provider ID when supported. If an ID cannot be assigned, the reference remains unresolved. Aliases use participant records and historical club appearances. They cannot establish an EA handle.
- The desktop resolves saved names against unique provider IDs, carries existing bindings through formation edits and preserves unknown JSON fields. Position-filtered appearance queries also use the participant ID. The older structured VPG Index still has separate name-based aggregation logic and requires its own migration.
- [Published data views](src/published.sql) require the current completed queue revision, matching fixture and source, passing coverage and a supported team or player link. Three older runs lack current evidence and remain outside these profile queries. No historical run was deleted. These checks do not establish independent model accuracy.
- [Lookup benchmark](validation/r0-lookup.json) measures two participant queries for the 27 saved names in a memory copy. Median across ten batches was 57.7 ms before indexing and 1.3 ms afterward. It excludes desktop rendering, networking and inference.

## Reproduction and recovery

1. Run `python -m siege_ai_v2.inventory` from the workspace for a read-only database check. It refreshes the fixture JSON in validation.
2. Run `python -m siege_ai_v2.rollout_saved` for another backup and rehearsal of the captured development sources. The default does not apply the revision to Studio. Already checked sources are skipped.
3. Run `python -m unittest discover -s siege_ai_v2 -t . -p "test_*.py"` and `cargo test --manifest-path siege-studio/Cargo.toml --offline`. See [Python results](validation/test-r0.txt) and [native tests](validation/test-r0-rust.txt).
4. For recovery, use `siege_ai_v2.preservation.restore(backup_directory, fresh_path)` with the original manifest and a new filename. The helper rejects a checksum mismatch or an existing destination and checks restored integrity. Compare edits made since the snapshot before switching files with Studio closed. The original snapshot predates the new player rows.

## Contract reconciliation and installation

[Four public rosters](validation/contract-sources.json) supplied 92 active contracts. Exact club and handle matches confirmed 91 cached slots. Two other slots already had historical club evidence. [The resulting references](validation/r0-contracts.json) link 93 of the 94 cached slots. The remaining name stays unresolved. This preserves the historical cache and does not assert that every cached player is currently signed. Run `python -m siege_ai_v2.contract_links` for a read-only rehearsal against Studio using the captured responses.

The desktop verifies the club ID and writes the roster and its references in one transaction. Empty, malformed, explicitly paginated, duplicated or conflicting inputs leave the cache intact. An unpaginated list silently truncated by the provider may still appear complete. Reused handles retain separate alias evidence. An alias cannot transfer personal metadata from the old account to the new one through this importer.

The [optimized Windows build](validation/r0-install-profile.json) passed a [hidden startup and shutdown check](validation/native-r0-profile.json) against an isolated database copy with processing disabled. The refresh changed only roster timestamps. The installation was verified against the tested SHA-256 digest. The pre-migration binary is beside the original database snapshot in [the recovery folder](backups/r0-20261212T230848-778001Z). The build reported 14 unused-code warnings. All 187 Python and four Rust tests passed. The simulated jobs measure SQLite work only.

## Outstanding verification

Exercise interactive navigation and background recovery for a real match night, reconcile the remaining incomplete fixtures, resolve club aliases and test the independent evaluation gates in the product plan. The distribution still uses the local Python worker and dependencies. None of these inventory figures qualifies a player grade.

