# Siege Studio · Automated player scouting

14 December 2026 · FC 27 Clubs 11v11

## Goal

A scout opens the app, searches a person or team and can follow a claim back to the game, clock, source and identity evidence. League settings define what to collect. The app should work while open, pause during play, recover on restart and finish with an honest result even when a recording is missing or ambiguous.

## Where the last build falls short

- The desktop’s automatic queue still ends in the previous replay worker. Its success does not guarantee a current player report or a refreshed search index. The manual import path uses the newer tracking and evidence engine.
- The initial 12 accepted reports contain 264 player appearances. Just seven provisional controls belong to registered goalkeepers. Across those 24 keeper appearances only 105 name readings matched isolated on-pitch bodies. In the Siege example the outfield kit check also rejected all 146 marker observations in an isolated goal area sample. Missing names and position-specific appearance both matter.
- A club catalogue can miss other views recorded by confirmed participants. The first public account pass increased the number of prospective fixtures from 43 to 74, before verification. A published recording and a completed fixture are separate facts.
- Marker colours, names and the position of a graphic can share failure modes. Agreement within one channel is a weak test of identity. An estimate keeping the replay moving cannot establish an individual action.
- A season total or a team result says little about a player's response in a specific situation. Scouts need opportunities, context, alternative examples, gaps and the option to inspect the footage.

## Work in order

1. **Make the existing automatic queue produce current scouting reports.** Preserve tracked leagues, explicit requests, game and disk guards, cancellation, cooldowns and restarts. Refresh public channels of actual lineup IDs and reuse recent lookups. Rank views by evidence, seek the kickoff and added time automatically, and keep trying alternate eligible views after a bad source. Separate restricted, unavailable, incomplete and contradictory footage. Save reasons and retry times, keep user withdrawals and exclusions, and never count two views of a fixture as two games.
2. **Measure and recover tracking inputs.** Compare alternate radar readers on faint recordings before a change. Check the same live ticks, support for both teams and the ball, motion jumps and presentation of estimated gaps. Keep original measurements and reproducible revisions. Do not silently relax the reconstruction gates.
3. **Test individual attribution with evidence held out of the model.** Distinguish an on-screen handle, a shirt label, a calibrated marker and a roster role. Check time-aligned, independent display regions and alternate perspectives when available. Quantify conflicts, unanswered cases and actual opportunities. Keep validation fixtures together across streams. Save no invented reviewer labels. Machine agreement is a diagnostic, and a human-level precision claim needs independent ground truth.
4. **Build deeper role evidence.** Look for keeper-specific visual evidence separately from outfield kit votes. Check the actual role and person, local body, independent time blocks and pitch orientation. Preserve team context where the person cannot be established. For defensive midfielders, measure central protection, outlet availability and responses to a lost ball using the context at the decision. Protect all roles from invented responsibility, duplicate samples and missing denominators.
5. **Publish useful results automatically.** Search, player profiles, comparisons and reports must share evidence and exclusions. Explain missing data, show counterexamples, provide a direct route to footage and separate reported performance from estimated behaviour. Automatically withhold unsupported video grades. Independent audits remain optional for a scout using the app.
6. **Verify the installed workflow.** Test fresh intake, repeat processing, alternate feeds, interruptions, stale data and withdrawals on isolated copies. Compare old/new fixture coverage, attribution checks, motion and player totals. Check the native UI and browser reports, profile load time and offline recovery. Preserve rollback copies and record what the live build actually contains.

## Method and evidence

These checks separate localization, role, identity and player-specific responsibility. The [SoccerNet reconstruction task](https://www.soccer-net.org/tasks/game-state-reconstruction) and its [game-state reconstruction study](https://openaccess.thecvf.com/content/CVPR2024W/CVsports/papers/Somers_SoccerNet_Game_State_Reconstruction_End-to-End_Athlete_Tracking_and_Identification_on_CVPRW_2024_paper.pdf#page=6) describe the first three as distinct technical problems. The [selective prediction literature](https://proceedings.mlr.press/v97/geifman19a) motivates measuring coverage alongside errors. Actual thresholds, roles and examples here must be checked on FC 27 11v11 recordings. No real-football benchmark is evidence for a Clubs player’s ability.

The [previous results](PLAYER_SCOUTING_RESULTS.md) establish the baseline. The [role scouting plan](PLAYER_SCOUTING_PLAN.md#4-accuracy-and-release-criteria) describes the release gates for independent grades.
