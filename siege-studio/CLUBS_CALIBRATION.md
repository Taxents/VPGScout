# Competitive 11v11 research and calibration

12 December 2026 · [Analysis plan](ANALYSIS_ENGINE_PLAN.md) · Development evidence only

## Research before implementation

Start each model family with the same sequence. Define the football question, retrieve original VPG 11v11 passages, check the feed against the fixture, record what is visible, identify competing explanations, measure a baseline, then change the code. Require an independent test before publishing grades. Apply this cycle again for new source types, patches and tactical categories.

I matched the five [study records](../05_vod_studies/README.md) to the [Season 20 team export](../06_data/vpg_api/vpg_s20_team_matches.csv) and Studio's fixture table by match ID, teams and result. These five fixtures have zero player-match rows in this copy of Studio. Nine of ten team formations are populated in the export. New Diamonds has no declared formation there. Preserve the unknown. The [26 logged observations](../05_vod_studies/vod_observations.jsonl) are an index of interesting plays, heavily selected for goals and unusual events. They cannot establish normal pass success, role quality or tier differences. Patch and competition labels are from the archive. Validate rules at fixture date before stratifying by allowed abilities.

I checked public Twitch footage in memory. The windows below were inspected via ordered samples from the original streams, including both-half clock checks, without storing video. These are selected passages, not five full-match reviews. The scoreboard abbreviation TBE in the first source needs a separate team alias check before automated fixture binding. No role, controller button, identity or causal attribution below is verified by a formation sheet.

| Fixture and source seconds | Observed | Change to the analysis design |
|---|---|---|
| Premier 1654039, [6970–6988](https://www.twitch.tv/videos/2948251667?t=6970s) | A short restart near the left box, a close approach to the outlet, play travelling back toward the opposite box and a crowded finish. The TBE score changes from one to two. | Start the investigation at the restart. Check the first receiver's outlets and secondary pressure before attributing the turnover. The last visible defender is insufficient evidence of fault. |
| Premier 1654143, [5925–5944](https://www.twitch.tv/videos/2948253387?t=5925s) | Attack toward the left goal, far-side and central arrivals and a crowded six-yard area, then transition to kickoff. Radar contrast changes significantly. | Track both wide players before the final ball. Test whether the far-side run preceded release. Withhold exact assignments without anchors. Terminate paths at the cut. |
| Premier 1654036, [2797–2820](https://www.twitch.tv/videos/2948259650?t=2797s) | Bodies clear the right box, movement passes through midfield and an attack returns to that box. The score advances to 0–2. | Extend context across a second attack. Resolve whether the defence ever secured control. Do not equate territory or a clearance with a new possession. |
| Elite Pro 1654790, [1083–1106](https://www.twitch.tv/videos/2948311502?t=1083s) | A runner gets beyond the retreating line as play moves from halfway toward the left goal. The keeper advances. A celebration and kickoff follow. | Evaluate the release, pressure on the passer, defender alignment, runner departure and keeper commitment separately. Never interpolate back through kickoff. |
| Elite A 1655418, [3399–3410](https://www.twitch.tv/videos/2948264707?t=3399s) | Behind-goal camera rotates toward the play, the keeper moves across and dives, and GFC equalizes. A control overlay occupies part of the view. | Calculate motion relative to the goal and radar, never by screen displacement alone. Route GK footage separately from broadcast camera calibration. A dive direction cannot establish stick input. |

## Direct calibration on real match observations

On Siege fixture 1658021 at 6 Hz, I removed consecutive samples inside otherwise complete runs. I estimated the central missing sample by linear interpolation of the two remaining endpoints and measured displacement relative to the withheld radar reading on the reference pitch. Coloured markers required confidence ≥0.82 and the same symbol and segment. Opponents required the same anonymous track. All windows were live without an internal cut.

| Missing samples | Coloured n / p95 m | Opposition n / p95 m | Ball n / p95 m |
|---|---:|---:|---:|
| 1 | 27,006 / 0.84 | 37,732 / 0.87 | 1,009 / 1.26 |
| 2 | 24,472 / 0.90 | 35,656 / 0.93 | 918 / 1.68 |
| 3 | 22,382 / 1.10 | 33,772 / 1.10 | 849 / 2.62 |
| 6 | 17,736 / 2.00 | 28,792 / 1.97 | 697 / 4.94 |
| 12 | 11,954 / 4.44 | 21,240 / 4.35 | 478 / 10.36 |

Overlapping observations from one broadcast are correlated. Clear runs underrepresent actual occlusion and crossings. This measures agreement with the marker, not identity accuracy or true physical position. Start the display experiment with up to three missing player samples and one missing ball sample at this cadence. Reject disputed identities, cuts, non-live gaps, competing bodies, excessive displacement and possible ball interactions. Keep inferred locations out of action credit, raw sightings and rating inputs. Compare alternative paths on the same withheld windows.

## Remaining research gates

- **Timing and mechanics.** Label native-rate arrival, contact and departure, pass travel, turn, acceleration, challenge, collision, delayed possession, goalkeeper reaction and second-ball episodes. Fit timing by situation with uncertainty. A game clock can advance several seconds in one source second. Never use it to compute speed.
- **Positional evidence.** Sample controls without goals, failed presses, missed runs, deliberate holds and successful covering alongside highlights. Split by functional role, side, actual line structure and game state. Test both pivots in a 3-5-2 and the support behind wide runs. Include teams outside Siege. Compare attempts to opportunities, including occasions where the player did nothing.
- **Counterexamples.** Match each claim to the same setup with the opposite result. Ask whether the observed behaviour still deserves credit. Double-label ambiguous blame, contact order and prevention. Keep unknowns. Review player passages at full speed before grading.
- **Scale.** Reserve the five sources here, ACG–DP and Siege for development. Follow the main plan's 30-game pilot and untouched league sample. Freeze club, fixture and view splits. Run the measurement again after each relevant patch. No role weights, player norms, effect sizes or production thresholds are established by this pilot.

