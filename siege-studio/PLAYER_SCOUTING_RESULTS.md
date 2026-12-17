# Siege Studio · Player scouting results

14 December 2026 · Competitive FC 27 Clubs 11v11

[Open Siege Studio](dist/siege-studio-history.exe) · [Search players and teams](dist/data/scouting-dossiers/index.html) · [Original plan](PLAYER_SCOUTING_PLAN.md) · [Reproduction commands](SCOUTING_RELEASE.md#engineering-handoff)

**Use the role profiles and reported statistics for shortlisting. Treat video examples as leads to verify.** All 12 match reports are active. The app can show a recurring behaviour, the number of observable opportunities and clips where the player did something different. The automatic video evidence has no influence on grades. Individual responsibility, including credit for a goal or loss of possession, still needs independent validation.

## Try a real recruitment question

**Do two wide midfielders take different starting positions?** Choose **WM**, **Starting width** under **Role situations**, then **Seen in 2+ games**. Open lucas_i_92_i and choose **+** beside Kinho14. Under **Compare video evidence** choose **Same fixtures**. [Open these two players](dist/data/scouting-dossiers/index.html#p52812/WM|p712851/WM) or see the [comparison screenshot](validation/player-scouting-20261214/tactical-search.jpg). The player link preserves the pair and role. Choose the situation and sample in the page.

In the three fixtures with samples for both, the candidate associated with lucas_i_92_i was in an outside lane on 27 of 94 observed teammate controls. For Kinho14 the count was 23 of 46. Outside means over 16 m laterally from the centre. Expand the contributing matches to see an example and a different response. The sample for each player depends on the available observations and identity evidence. Only one and two observations respectively had a text reading at the trigger. Camera coverage, the side of play and team instructions can explain the difference. Use this comparison to decide which sequences to watch before making a claim about role fit.

**What does a midfielder do under pressure?** Open [ttttax at CDM](dist/data/scouting-dossiers/index.html#p859189/CDM). There are 13 grades averaging 7.32 and 11 populated action reports with 178 reported passes, averaging 16.18. The last five populated reports average 17.6 and the prior five 14.2. The pass count sits at P69 among 42 other eligible CDMs. The tackle count sits at P10 and stays between P4 and P11 if any one report is left out. This supports a statement about recorded tackle volume. It cannot decide whether the player protected the middle effectively.

The Mxtion game has 20 distinct provisional actions and [115 off-ball positions](validation/player-scouting-20261214/scouting-positions-live.jpg) for this candidate. Of 16 controls, the next control is a teammate in five cases and unclear in 11. The unresolved outcomes leave a possible teammate share of 31–100%. Four observed controls involved pressure, three led to a teammate and one was unclear. **None of the 20 had player text on the exact action frame.** Check the identity cue and the source before giving the player credit.

- [62:42 · forward under pressure](dist/data/scouting-evidence/1658000/index.html#u859189/m365) uses a marker learned from a nickname. The nearest cue is 0.83 seconds before the action. The button jumps to that reading. [Original footage](https://www.twitch.tv/videos/2954983023?t=4443s)
- [74:22 · delivery and contest](dist/data/scouting-evidence/1658000/index.html#u859189/m419) separates the earlier release, contest and later control. Assigning the eventual loss to the passer is unwarranted. [Original footage](https://www.twitch.tv/videos/2954983023?t=4554s)
- [81:58 · possible intervening touch](dist/data/scouting-evidence/1658000/index.html#u859189/m457) previously implied a direct turnover. A sharp turn near another player appears between the coarse observations. The new check uses the higher-rate image observations, exposes the possible touch at tick 5241 and withholds that credit. The identity of the intervening player remains unknown. [Original footage](https://www.twitch.tv/videos/2954983023?t=4626s)
- [WENELIZE vs Siege · aerial example](dist/data/scouting-evidence/1657983/index.html#match/m12) links the preceding release to the next control. **High point** shows the estimated 5.5 m peak. This is a trajectory estimate. It cannot establish a header, an aerial duel win or a bad clearance.

## What shipped

| Work | Current behaviour |
|---|---|
| Data quality | Ingestion preserves unavailable counters for new data. Previously ambiguous all-zero action lines stay out of activity rates. Genuine zeros in populated reports count. Grades remain visible where eligible. No player rankings use the unsupported interception and possession-won columns. |
| Profiles | Desktop and directory use the registered account, actual fixture role, eligible matches and valid count for each field. Profiles include grade, adjusted position index, reported distribution, date-ordered form, team share where a complete denominator exists and the underlying fixtures. |
| Comparisons | Percentiles use distinct peers in the same role with at least five valid reports and at least ten other players. Constant references are withheld. Stable bands require staying in the same outer quarter after omitting any one appearance, with at least five remaining. Shared-opponent, formation, fixture and league comparisons average within each group before weighting the shared groups equally. |
| Tactical search | Find measured examples, opposite responses, unmeasured outcomes or evidence recurring in at least two fixtures. Questions depend on role. Profiles separate pressure on receipt and release, progression, receiver space, support, cover, width, recovery and flight context. Filtering by game and score state lets scouts examine the circumstances. Direct text, nearby readings and learned marker colours remain distinct. |
| Movement | Sample another player's first control before observing the response. A trajectory requires ten direct observations over 1.5 s on the same undisputed track. The player's movement toward the original reception point is separate from changing separation between two moving players. Each observation links to its replay. |
| Corrections | A reversible local withdrawal removes an account's provisional video attribution for one fixture. It cannot positively assign a replacement player. The original reports and historical directory snapshots remain available. |
| Evaluation | The benchmark scores actual control changes and exchanges, including missed events, duplicates, abstentions, wrong teams, wrong people and unresolved outcomes. One-to-one matching happens before checking the label. Review pages hide the model answer and permit an explicit unobservable interval. |

The full [role questions](PLAYER_SCOUTING_PLAN.md#3-scouting-questions-by-role) include further research targets. The current build does not establish intent, the best available pass, which defender caused a breakdown, offside timing, goalkeeper claim quality or an independent video performance grade.

## What the evidence covers

The [account audit](validation/player-scouting-20261214/profile-audit.json) reconciled 10,790 linked appearances across 2,398 accounts and 172 clubs. There are 7,679 eligible grades for 2,048 players. Of these appearances, 6,669 had populated action data and 1,010 were grade-only. The remaining records comprise 2,843 unreported, 238 score conflicts and 30 lineup conflicts. A total of 1,933 players have a populated action report. The desktop also searches historical and leaderboard names.

The audit checked 13,524 displayed means across 2,468 graded player-role pairs. Of these pairs, 216 have at least one of the 364 stable activity bands. [Changes to the earlier index](validation/player-scouting-20261214/desktop-changes.json) include 186 revised descriptive tags, 21 grade averages corrected by 0.01 and one index corrected by 0.1. Eligible appearance totals stayed the same.

| Video measure | Original eight before | Same eight now | Current twelve |
|---|---:|---:|---:|
| Indexed moments | 2,810 | 2,808 | 4,120 |
| Distinct candidate actions | 517 | 517 | 806 |
| People with action examples | 80 | 80 | 107 |
| Player-role pairs with examples in multiple games | 16 | 16 | 23 |
| Player-role pairs with a resolved next team in multiple games | 6 | 6 | 17 |
| Candidate controls | 440 | 440 | 680 |
| Next teammate / opponent / unclear | 151 / 25 / 264 | 149 / 24 / 267 | 208 / 41 / 431 |
| Off-ball observations in the new profiles | — | 2,182 | 3,876 |
| Fully observed 1.5 s paths | — | 1,787 | 3,210 |
| All 22 and ball supported, active play | 92.31% | 92.31% | 91.61% |
| All 22 and ball supported, classified open play | 94.81% | 94.81% | 94.28% |

[Starting measurements](validation/player-scouting-20261214/before.json) · [Paired results](validation/player-scouting-20261214/after-player.json) · [Tracking audit](validation/player-scouting-20261214/after.json) · [Breakdown by role](validation/player-scouting-20261214/by-role.json)

The eight original tracking revisions, time ranges, phase masks, gaps and motion measurements stayed identical. More conservative credits account for the rise in unclear outcomes there. Four additional fixtures changed the combined coverage. Across 64,522 active samples at 6 Hz, 59,106 have support for all 23 objects including estimates. Only 7,322 samples (11.35%) have all 23 directly observed. There are 157 open-play interruptions lasting at least one second. No motion-limit violations were found. Smooth positions can still be wrong or swap identities.

Of 186 people across 264 lineup places, 107 have a candidate action in at least one match. Only 161 lineup places have such actions. There were 446 identity cues at the action, including 223 direct text readings. Just 72 of 3,876 off-ball observations have text at the trigger. Text can also be ambiguous. A stricter rule requiring a text reading on a resolved control in two or more matches leaves **eight player-role pairs**. Among 185 specific movement opportunities, 155 had an observable path for the subject and only 62 had a measurable response under the full interaction test. Twenty-five transfers have separate candidate evidence for both teammates.

### Coverage by listed role

Each row counts appearances in the 12 recordings. A player can appear in more than one role. “Text” counts a reading on the action frame. “Repeat” requires a resolved next-team outcome in two or more matches in that role. The last column also requires text on those actions.

| Role | Lineup places | Actions | Text | Controls | Unknown next team | Off-ball samples | Repeat | Repeat with text |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GK | 24 | 7 | 1 | 7 | 6 | 10 | 0 | 0 |
| CB | 67 | 188 | 51 | 157 | 96 | 1,378 | 6 | 1 |
| FB | 10 | 44 | 11 | 37 | 22 | 249 | 1 | 1 |
| CDM | 26 | 98 | 28 | 82 | 54 | 409 | 1 | 0 |
| CM | 38 | 196 | 58 | 176 | 107 | 377 | 4 | 3 |
| CAM | 10 | 32 | 6 | 20 | 12 | 127 | 0 | 0 |
| WM | 38 | 89 | 26 | 75 | 46 | 544 | 2 | 2 |
| W | 6 | 22 | 7 | 17 | 12 | 115 | 0 | 0 |
| FW | 4 | 23 | 13 | 23 | 14 | 4 | 0 | 0 |
| ST | 41 | 107 | 22 | 86 | 62 | 663 | 3 | 1 |

The goalkeeper sample is especially thin. The seven candidate controls support only one observed next-team outcome. Coverage should expand across channels, teams and camera types before using these observations to compare keepers.

### Four added fixtures

| Fixture | Result | Support in active play | Candidate actions | Off-ball samples |
|---|---:|---:|---:|---:|
| [FC Famalicão v Noir Nexo](dist/data/scouting-evidence/1654147/index.html) | 3–1 | 93.47% | 96 | 681 |
| [MBK Groningen v Noir Nexo](dist/data/scouting-evidence/1654214/index.html) | 2–1 | 89.79% | 93 | 464 |
| [WENELIZE UNITED v Siege](dist/data/scouting-evidence/1657983/index.html) | 0–3 | 89.55% | 31 | 224 |
| [R4P Rising v Noir Nexo](dist/data/scouting-evidence/1664572/index.html) | 0–1 | 88.43% | 69 | 325 |

These fixtures were selected for recurring players, including three more Noir Nexo games. They are development evidence. Some share a broadcast with a previous game. Fixture 1658021 remains excluded from the video benchmark. Its eligible VPG records remain in the player history. Fixture 1665002 was excluded after a score conflict. A second view of a fixture does not add another match to a player’s sample.

The score display and final results account for 37 goals. The directory links 34 to estimated finish windows. For the other three, **Score changes** opens the original footage starting 25 seconds before the score reading. See [Famalicão 0–1](https://www.twitch.tv/videos/2952239231?t=3819s), [Groningen 2–1](https://www.twitch.tv/videos/2954983539?t=5536s) and [WENELIZE 0–1](https://www.twitch.tv/videos/2953177328?t=2162s). A penalty camera, a cut or a delayed score update can separate the finish from the scoreboard reading. External video availability can change.

## Verification and release limits

- [934 automated tests](validation/scouting-suite-players-all.log) passed. The [desktop suite](validation/desktop-players-binding.log) passed 33 tests and skipped 37 opt-in checks. The [targeted run](validation/desktop-players-live-checked.log) passed 20 scouting tests including local integration checks and verified 264 player and club links. These test sets overlap. The [desktop UI check](validation/desktop-players-binding-ui.log) also passed.
- [Browser checks](validation/scouting-browser-players-installed.log) exercised 12 reports and 4,120 sequences, including decision buttons, identity timings, deep links, history, comparisons and narrow screens. These checks test navigation and evidence consistency. I visually inspected selected time-ordered frames from the original broadcasts, including the added fixtures. I did not watch every game in full motion.
- [Seven deliberately corrupted copies](validation/player-scouting-20261214/corruption-check.json) failed validation, including a forged text cue, an altered clock, the wrong score, a displaced position, a false movement, a changed player slot and a disagreement between summary and replay. [Database checks](validation/player-scouting-20261214/database-integrity.json) found the protected source and approval tables unchanged.
- The [independent review page](dist/data/scouting-validation/0c9cacfcf0c5401d728df80311b461ae3892d0e019196f84397b7f612f1ed674/review.html) has 120 control windows. The [blind movement review](dist/data/scouting-blind/8fd7e3b495d47b5758a8df6cd9fcea2d818ea9ad606f58e8869e517817398ba9/index.html) has 301 proposed situations. Independent labels are outstanding. A temporary draft round-tripped without a submission. No test-generated labels were submitted. **Real-world player attribution precision and recall are unmeasured.**

### How to validate stronger claims

1. Hold out new FC 27 Clubs 11v11 fixtures and broadcasts before tuning. Include more keeper views, midfield overlaps, rapid redirects, post-flight contacts, crowded corners, off-camera runners and ambiguous nicknames. Keep all views of each match together. Separate a representative rate sample from difficult examples.
2. Have two reviewers independently watch the original motion and mark actions, sides, identities, unknowns and missed actions. A third reviewer resolves disagreements. The current review batch can exercise this workflow. Future claims need a separate held-out set.
3. Use `python -m siege_ai_v2.scouting_validation prepare key.json first.json second.json --out judge.html`, then `python -m siege_ai_v2.scouting_validation score key.json first.json second.json ruling.json --out validation.json` with the matching files. Keep the answer key away from reviewers. Follow the [release criteria](PLAYER_SCOUTING_PLAN.md#4-accuracy-and-release-criteria) by role and evidence type before applying any automated video grade.
4. Prioritize identity continuity after player crossings, false possession changes after hidden touches, and first contacts after flight. Evaluate candidate errors and coverage together. For defensive judgement, identify the first broken responsibility separately from emergency cover.

## Correction and recovery

The [withdrawal test](validation/player-scouting-20261214/identity-full-cycle.log) ran on a separate staged copy. Withdrawing account 859189 in match 1658000 removed 21 candidate links, 20 distinct actions and 115 off-ball observations. All 526 match moments and 94 team exchanges remained. Undo restored the exact prior report. No withdrawal was left on the live account.

From the research workspace, `python -m siege_ai_v2.scouting_withdrawals status 1658000 859189` reads the current report key and previous decision number. To correct a confirmed false identity, use the same command with `withdraw` in place of `status`, supplying `--report`, `--previous`, `--author` and `--reason`. Read the new status before `undo`. Use `refresh` to finish an interrupted rebuild. This local correction applies to one account and fixture. It withdraws the provisional attribution from current views and preserves the audit trail.

The active desktop build is [siege-studio-history.exe](dist/siege-studio-history.exe). The [executable record](validation/player-scouting-20261214/native-release.json) records the current and previous hashes. The original `siege-studio.exe` remains untouched. [Local backups](backups/player-scouting-20261214/) contain the prior scouting executable, database, directory history and reports. The [source archive](backups/player-scouting-20261214/scouting-source-20261214.zip) and [hash manifest](backups/player-scouting-20261214/scouting-source-20261214.json) are separate from the live database. Keep these local. Restore into a separate folder first and preserve any newer work.
