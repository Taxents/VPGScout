# Siege Studio · Scouting build · 14 December 2026

The [player scouting release](PLAYER_SCOUTING_RESULTS.md) includes the implementation report, live sample counts, tactical comparisons, validation status and recovery instructions. The latest local scouting executable has SHA-256 `291e9c6c32e0a3ba8dd5adb57c49533425e986e2ac8e21d297eac9fa806f6bbb`.

Open [Siege Studio](dist/siege-studio-history.exe) in its existing folder. The original executable is still available. The [local scouting directory](dist/data/scouting-dossiers/index.html) and the [Siege report](dist/data/scouting-evidence/1658000/index.html#u859189) also open directly in a browser. Keep the executable, its DLLs, the data folder and the project worker in their existing locations.

## Start with a player or club

1. In **Scouting**, enter a player name, club, VPG ID or style. Choose a role. Under **Filters**, choose **Linked fixtures only** to work from eligible appearances. **Has moments** narrows the list to players with video examples for the selected role.
2. Open **Directory** for side-by-side comparisons, team rosters, notes and shortlists. A useful check is [ttttax at CDM](dist/data/scouting-dossiers/index.html#p859189/CDM). The profile shows 13 graded matches, 11 with action data and 16.18 reported passes per populated appearance. Switch to CB for the separate eight-match sample.
3. Open an example to see the buildup, pressure, release and next observed control. The match report also has team shapes, score changes, aerial duels and a synchronized pitch view. Use the source link to check what the broadcast shows. Short names can identify more than one person.
4. To add a game, use **History**. **Analyse VOD** uses the linked candidate, **Choose VOD** handles multiple recordings and **Add VOD** accepts a manual source. **Jobs** shows the processing state. The worker checks the fixture, scoreboard, lineup and source clock. A linked stream can still be unavailable or show another fixture.
5. The capture worker pauses when FC is running or its status cannot be established. Completed measurement blocks can be reused. Resume after closing the game. If the score or players disagree, check the selected fixture, feed and start time. A fixture disagreement should remain visible.

## Reading the numbers

The current [12-match audit](validation/player-scouting-20261214/after.json) covers 4,120 moments, 806 candidate actions and 3,876 off-ball observations. All 37 score changes have links, including three available only in the source. Simultaneous support for 22 players and the ball was 91.61% during active play and 94.28% in classified open play. Both include estimates. All 23 objects were observed directly in 11.35% of active samples. Identity and tactical judgements remain provisional.

For recruitment, choose a role and a question under **Role situations**. Use **Seen in 2+ games** for repeated examples. Choose **+** on another player in that role and open **Compare video evidence** to compare the same trigger in shared fixtures or against shared opponents.

The desktop has 2,515 searchable names across linked records, archives and leaderboards. The directory has 2,398 fixture-linked accounts across 172 clubs. Of those, 2,048 have eligible grades. A player can appear in the lineup without a grade or a personal clip.

The position index uses reported grades adjusted for role and sample size. An all-zero action line alongside a grade is treated as unavailable for action rates. A zero in a populated report is retained. The index cannot answer whether someone covered a runner or caused a turnover. Use the linked evidence for that.

### Earlier eight-match benchmark

The earlier release contained 2,810 moments, 26 score changes and 517 distinct candidate examples across 103 lineup places. The [eight-match audit](validation/recovery-20261214/release-eight.json) recorded 92.31% simultaneous support over active samples and 94.81% during classified open play. Both include estimates. All 23 objects were observed directly at 10.85% of active samples. The [engineering log](RECOVERY_LOG.md#16-eight-match-release-audit) contains the per-game table, paired comparison and failure examples.

## Engineering handoff

The live SQLite file is `dist/data/vpg_intelligence.sqlite`. Do not distribute player data or the local backup. The [intake pipeline](../siege_ai_v2/scouting_pipeline.py) checks measurements and captions, then refreshes reports, the directory and the blind assessment. Each active reconstruction has a revision derived from its timeline. The [report cache](../siege_ai_v2/scouting_report_cache.py) checks source blocks, roster context and code hashes. Keep active and archived reports together so evidence links continue to resolve. Validation directories contain experiments that are excluded from normal selection.

From the **FC 27 RESEARCH** directory, the following commands reproduce the local checks. The browser checks use the installed Chrome with a disposable profile. The expected report count applies to this snapshot.

```powershell
python -m siege_ai_v2.scouting_release_audit --expect 12
python -m siege_ai_v2.scouting_profile_audit --expect 12 --by-role .\siege-studio\validation\coverage-by-role.json
python -m siege_ai_v2.check_scouting_board
python -m siege_ai_v2.check_scouting_dossiers
python -m unittest discover -s siege_ai_v2 -t .
.\siege-studio\build_msvc.cmd test --offline
.\siege-studio\build_msvc.cmd test --offline scouting_ -- --include-ignored
```

For a local refresh from existing measurements, close FC and use the following commands. The first command checks whether the desktop needs a new scouting index. The second rebuilds stale reports from available data without fetching video. Missing measurements require the source job to finish.

```powershell
.\siege-studio\dist\siege-studio-history.exe --refresh-scouting .\siege-studio\dist\data\vpg_intelligence.sqlite
python -m siege_ai_v2.scouting_pipeline --offline
```

The immediate prior build and its database snapshot are in `backups/player-scouting-20261214`. Earlier recovery files are in `backups/recovery-20261214`. For recovery, close the app and worker, preserve the current database with SQLite backup and test restoration in a separate directory. Restoring an old database in place could discard later scouting work. The original `dist/siege-studio.exe` remains in place. The prior eight-match build SHA-256 was `F990054A16E0E068EF3C551B3361053840D98ED0BCA1117C7A3D34E4E4250304`.

### Next experiments

1. Label a fresh set of full 11v11 fixtures from unrelated channels before tuning. Hold out entire broadcasts and teams. Record wrong identity returns, swaps after crossings, incorrect named credits and position error separately from coverage.
2. Use the [two longest problem sequences](RECOVERY_LOG.md#16-eight-match-release-audit) to test wide-view corners and blended broadcast transitions. Compare the original active mask alongside any new phase mask. Never drop difficult footage to improve a percentage.
3. Prioritize the next contact after a flight and the relation between the first defender and the cover player. Evaluate on annotated controls and releases. Keep scorer, passer and defensive responsibility unassigned where competing paths remain credible.
4. Test action availability and the goalkeeper model on additional populated match reports. Score the forecasts against position and individual baselines. Collect independent reviewer judgments before using video to change ratings.

## Earlier eight-match release snapshot

[Source and model archive](backups/recovery-20261214/scouting-source-20261214.zip) · [File hashes](backups/recovery-20261214/scouting-source-20261214.json) · [Browser check](validation/scouting-browser-eight.log) · [Before and after](validation/recovery-20261214/paired-release-eight.json)

The source archive contains the application and worker code, local model files, build definitions, release notes and selected checks. The installed database, match reports, videos and compiled executables are excluded. Existing local tools and source measurements are still needed to run the full pipeline.
