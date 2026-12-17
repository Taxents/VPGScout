---
id: fc27-title-updates-clubs
title: FC 27 title updates – what each one changed for 11v11 Clubs
scope: fc27-clubs-11v11-competitive
topics: [patches, title-updates, fatigue, archetypes, attribute-points, bugs]
game_version: "FC 27, TU 1.3.0 live (as of 2026-12-07)"
sources: [ea-official, community, analysis]
confidence: high
updated: 2026-12-07
summary: >
  For each FC 27 update to 2026-11-03 (TU 1.0.1 to 1.1.0, live and server updates, the Archetypes AP update),
  the changes that matter to competitive 11v11 Pro Clubs, quoted from EA's notes. It also covers what TU 1.2.0
  will change and whether each item affects an all-human VPG side. FUT, Career and small-sided items are left
  out unless they share code with 11v11.
related: [fc27-version-timeline, fc27-gameplay-changes-fc26-to-fc27, fc27-known-issues]
---

# FC 27 title updates: what matters for 11v11 Clubs

## Answer first

| Update | Gameplay balance? | What matters for 11v11 Clubs |
|---|---|---|
| TU 1.0.1 | Only Clubs fatigue (and an Authentic-only slider) | **Long-term fatigue is back in 11v11.** League-match ping fix |
| TU 1.0.2 | No | Nothing |
| TU 1.0.3 | No | Grounds matchmaking reliability |
| TU 1.0.4 | No ("no gameplay balance and tuning changes") | Two Grounds UI fixes |
| Live Update #1 | Set-piece exploit only | Deep free-kick exploit closed (unverified on an EA page) |
| Archetypes update | Build economy | **All 13 archetypes re-priced, AP reset,** Attacking Positioning dropped from Specialization requirements |
| TU 1.1.0 | No ("no balance or tuning changes") | Two-GK bug in 11v11 Live Events, Clubs lobby loading, Pro Camera, post-match rating fixes |
| TU 1.2.0 (10 Nov) | Yes (mostly AI/line depth) | 95-depth nerf, fullback/offside AI positioning, kick-off AI line, loose-ball switching, two-GK tactical switch bug fix. Minimal direct impact on all-human 11v11 |
| **TU 1.3.0 (26 Nov)** | **Yes — MAJOR 11v11 balance patch** | **Physical mismatches (height/from-behind bumping); taller-player LS dribbling/trapping/skill agility buffed; stronger GK near-post angles + higher extreme-angle shot error; smaller interception reach for low defensive attributes + cleaner post-interception control + loose-ball trap release; sequential right-stick flicks nerfed; fewer soft box-barge pens** |

The numeric curves extracted from the TU 1.1.0 game files remain the structural baseline for attributes, PlayStyles, and shot/pass pipelines, with **TU 1.3.0** applying direct gameplay tuning deltas to physicality, taller-player dribbling, near-post/extreme-angle shooting vs keepers, interception reach on low-def builds, and right-stick flick spam `[EA + ANALYSIS]`.

---

## TU 1.0.1 (22–24 Sep 2026)

Source: EA forum post [FC 27 v1.0.1](https://forums.ea.com/blog/ea-sports-fc-game-info-hub-en/fc-27-v1-0-1-small-bug-fix-update/13734805) (403 to fetch). Text checked through [Insider Gaming](https://insider-gaming.com/ea-sports-fc-27-title-update-1-0-1-patch-notes-fixes-across-the-grounds-gameplay-ultimate-team-and-more/) and [PatchBot](https://patchbot.io/games/ea-sports-fc-27/articles/1564-ea-sports-fc-27-version-101), which agree word for word.

- [EA] Gameplay: EA isn't changing balance; it wants to "continue preserving the Early Access and launch gameplay tuning".
- [EA] **"In The Grounds 11v11 matches, increased the impact of fatigue on long-term player stamina."**
  - [EA] EA called this "re-introducing long-term fatigue in Clubs" ([@EASFCDirect, 21 Sep, via Operation Sports](https://www.operationsports.com/ea-fc-27-is-removing-unlimited-stamina-from-clubs-and-it-might-radically-change-the-meta/)).
  - [EA] Its stated reason: "infinite stamina could disproportionately benefit Clubs with more players" ([Grounds Developer Launch Update, 2 Oct](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-launch-update)).
  - [USER] Confirmed in game: long-term fatigue applies in 11v11, including to your own controlled pro.
  - [GAME] Which tuning value changed is not found. The on-disk Clubs fields (`clubsLongTermFatigueModifier` 0.5, `EnableClubFatigueBehavior` False) may be overridden by the server. See WR `FC27_RESEARCH_FOR_AI.md`, Stamina.
  - [COMMUNITY, EA forum anecdote via VOD notes `formations.md`] one player said 1.0.1 "feels no different". This is anecdote only.
- [EA] "Jockey and Sprint Jockey Speed default slider values have moderately been increased." This is **Authentic only** (Career, Kick Off) and does not touch Competitive, so it does not affect Clubs.
- [EA] Fixed: custom controller presets sometimes didn't perform the intended inputs.
- [EA] The Grounds, fixed: "Sometimes, players would have unexpectedly high ping in League Matches"; Hot Join failures; 5-star skill moves in Street Football.

**For VPG:** stamina is a real build stat again. Wing-backs and box-to-box roles fade late on [ANALYSIS; see `04_tactics_team_play` and VOD notes `formations.md` §2.5].

## TU 1.0.2 (29 Sep 2026)

- [COMMUNITY: [MP1st](https://mp1st.com/title-updates-and-patches/ea-sports-fc-27-minor-update-1-05-1-000-005-rolled-out-on-september-29)] Console build 1.000.005. It only fixed countries missing from the FC Pro Open registration list.
- No EA page was found. **Nothing for Clubs.**

## TU 1.0.3 (2 Oct 2026)

Source: [EA forum post](https://forums.ea.com/blog/ea-sports-fc-game-info-hub-en/fc-27-v1-0-3---small-bug-fix-update/13763421) (403), read through [PatchBot's copy](https://patchbot.io/games/ea-sports-fc-27/articles/1650-ea-sports-fc-27-v103-small-bug-fix-update).

- [EA] "Improved matchmaking reliability in The Grounds."
- [EA] Fixed: "Some 5 Star Skill Moves could not be used in certain game modes."
- [EA] Fixed: "Transferring a player from the Club Transfers menu could sometimes cause them to be duplicated." This is a menu fix; whether it touches Clubs isn't stated.
- No gameplay section.

## The Grounds & Clubs Developer Launch Update (2 Oct 2026, dev notes)

Source: [EA](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-launch-update).

- [EA] Long-term fatigue was reintroduced in TU 1.0.1. EA will watch it "over the coming days".
- [EA] Fix deployed: high ping in some cross-region Clubs matches.
- [EA] Testing a potential fix: the 11v11 drop-in preferred position not being applied. This matters for Drop-In only, not for organised club matches [ANALYSIS].
- [EA] Investigating: wrong Archetype Point costs for some upgrades. This led to the 19 Oct Archetypes update.
- [EA] A Grounds & Clubs Q&A on the official Discord was promised, date TBA.

## TU 1.0.4 (7 Oct 2026)

Source: [EA](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc27-title-update-v1-0-4). Console build 1.000.007 [COMMUNITY: MP1st].

- [EA] "No gameplay balance and tuning changes."
- [EA] The Grounds: fixed a loading screen that needed a restart after viewing the active club from the Player Profile, and "incorrect post-match UI flow".
- Everything else was FUT and Career.

## Live Update #1 (about 15 Oct 2026, server-side)

- [COMMUNITY: [futfc.gg](https://futfc.gg/fc-title-update/), [soccergaming](https://soccergaming.com/fc-27-freekick-glitch-fixed-with-live-update)] No download; you relaunch the game when prompted. It closed the "deep free kick exploit": direct free kicks scoring from deep, including from a team's own box, with the opponent's keeper out of position.
- [COMMUNITY] EA acknowledged the exploit on 13 Oct and promised a fix within days ([futevolution](https://www.futevolution.com/news/fc-27-free-kick-glitch-fix)).
- **Not verified on an EA page.** Whether the goalkeeper-own-box variant is also closed is unconfirmed.
- The exploit was reported in FUT. It's listed here because set-piece physics is shared with Clubs [ANALYSIS].

## The Grounds Developer Archetypes Update (19 Oct, live by 22 Oct 02:00 PT)

Source: [EA](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update).

- [EA] Why: "certain Attributes had been incorrectly classified, resulting in inaccurate Attribute Point (AP) costs."
- [EA] Attacking Positioning is no longer a requirement for any Archetype Specialization.
- [EA] All AP is reset. Level and total AP per archetype are kept; you re-spend them. Compensation: 5,000 Club Coins plus one 1.75x AXP multiplier for 6 matches.
- [EA] Direction of the cost changes (↑ dearer, ↓ cheaper). EA gives **no numbers**:

| Archetype | Dearer (↑) | Cheaper (↓) |
|---|---|---|
| Shot Stopper | Acceleration, Short Passing, GK Positioning | GK Reflexes |
| Sweeper Keeper | Vision, Ball Control, Long Passing, GK Kicking, GK Reflexes | GK Positioning |
| Progressor | Composure, Long Passing, Defensive Awareness, Standing Tackle | Ball Control |
| Boss | Strength, Heading Accuracy, Sliding Tackle | none |
| Marauder | Acceleration, Balance, Interceptions, Dribbling | Stamina, Crossing |
| Disruptor | Sprint Speed, Crossing, Sliding Tackle | Aggression, Standing Tackle |
| Recycler | Acceleration, Stamina, Aggression, Shot Power, Standing Tackle | Strength, Interceptions, Defensive Awareness |
| Maestro | Strength, Interceptions, Short Passing, Defensive Awareness, Long Shots | Agility, Reactions, Ball Control, Long Passing |
| Creator | Agility, Reactions, Composure, Ball Control, Long Passing | Dribbling, Long Shots, Curve |
| Spark | Vision, Dribbling, Short Passing, Long Shots, Curve | Sprint Speed, Agility |
| Magician | Balance, Composure, Vision, Shot Power, Volleys | Acceleration, Short Passing, Curve |
| **Finisher** | **Acceleration, Sprint Speed, Agility, Vision, Ball Control, Dribbling** | **Reactions, Composure, Finishing, Volleys** |
| Target | Acceleration, Ball Control, Finishing, Short Passing, Curve | Jumping, Strength, Heading Accuracy |

- [ANALYSIS] For the Finisher this is a move toward "shooting is cheap, pace is dear". The post-update prices in WR `ATTRIBUTE_COSTS.md` and the 1,419 AP budget at level 55 [USER, confirmed in game 2026-11-01] already reflect it. Any build or price table dated before 22 Oct is stale.

## TU 1.1 Pitch Notes (26 Oct) and TU 1.1.0 (27 Oct 2026)

Sources: [EA preview](https://www.ea.com/games/ea-sports-fc/fc-27/news/update-v1-1-pitch-notes), [EA full notes](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc27-title-update-v1-1-0). Console build 1.000.008 [COMMUNITY: MP1st]. Steam build 27.0.9287213 [GAME].

- [EA] **"No balance or tuning changes."** Gameplay fixes: the tutorial soft-lock, the PC mouse freezing when playing as GK on mouse and keyboard, and small-sided bugs.
- [EA] Clubs and 11v11, fixed:
  - "In specific circumstances, teams could have 2 goalkeepers in Clubs 11v11 Live Events."
  - "After playing an 11v11 Live Event, the lobby could remain active if all players did not leave the previously completed match."
  - Infinite loading screen when joining a Clubs lobby (after declining cross-play).
  - Stuck in the FC Hub after buying an Amp from the Clubs Store.
  - The Clubs tournament bracket showing a winner right after the semi-final.
  - The Pro Camera rotating wrongly "when the ball rolled past the byline". This matters to every human pro using Pro Camera.
  - Post-match ratings below 6.0 didn't display, and a rating showed 0 at max Archetype level.
  - Players stuck in an invalid matchmaking state after a disconnect while queued.
  - Matches "partially resetting after a player joins an ongoing match after initially failing to Hot Join".
  - After choosing a PlayStyle you were sent to the Attributes tab.
- [EA] Not in 1.1.0: anything on gameplay tuning, drop-in preferred position, or input delay.
- [EA] "New features" for The Grounds and Clubs are planned for "a nearby future update".

## TU 1.2.0 (10 Nov 2026)

Source: EA Official TU 1.2.0 Patch Notes (10 Nov 2026). First gameplay balance patch for FC 27.

| Change [EA] | Effect in all-human VPG 11v11 [ANALYSIS] |
|---|---|
| 95-depth / extreme defensive line height nerf (defenders drop off sooner under heavy press) | AI-line behavior only; human backlines choose their own line height |
| Fullbacks hold defensive line more consistently; attacking AI runners time runs better to stay onside | AI positioning only (irrelevant unless AI fill-ins exist) |
| Higher defensive line immediately after kick-off | AI positioning only; human kick-off shape is player-controlled |
| Improved auto-switching for loose balls after teammate slide tackles, headed passes, missed shots | Does not affect single-pro Clubs players (no switching) |
| Fixed Clubs tactical switch bug that could leave >1 goalkeeper active | Directly fixes a Clubs 11v11 bug |

---

## TU 1.3.0 (26 Nov 2026) — Major 11v11 Meta Patch

Source: EA Official TU 1.3.0 Patch Notes (26 Nov 2026). **This patch directly reshaped competitive 11v11 Clubs gameplay:**

| Change [EA] | Direct 11v11 VPG Competitive Impact [ANALYSIS] |
|---|---|
| **Physical mismatches & height:** shorter players can no longer easily bump much taller opponents off the ball; shoulder challenges directly from behind are less likely to force unnatural stumbles or cheap turnovers | Huge buff to 180–187 cm builds (target STs, 187 cm back-four CDMs, 182 cm CMs/WBs, 187 cm CBs). Small 165–170 cm CAMs/attackers can no longer cheaply body-check tall pivots from behind on counter-presses |
| **Taller player dribbling (PC, PS5, XSX):** improved left-stick dribbling responsiveness, first-touch trapping, and skill-move agility for taller builds in tight spaces | Reduces the agility tax of 178–182 cm outfield builds and 187 cm CDMs/CBs, making mid-to-max-height builds significantly more viable on the ball |
| **Goalkeepers & near-post shots:** GKs take up stronger starting angles and react more reliably to near-post threats; shot error & spread slightly increased on extreme/difficult angles | Directly targets the early-FC 27 low-driven near-post meta. Forces strikers to create cleaner central/far-post angles, move human GKs laterally with across-box passes, or finish from inside higher-percentage lanes |
| **Interceptions & loose balls:** slightly decreased interception reach/reaction range for players with lower defensive attributes; adjusted post-interception ball-recovery distance for cleaner possession; failed traps release lock instead of forcing chase animation | **Massive for 11v11 midfield/attacking pressing:** strikers/CAMs with low Interceptions can no longer vacuum passing lanes effortlessly (especially with Intercept PlayStyle banned in VPG). Defenders/CDMs who invest in Interceptions get cleaner first-touch control after picking off passes. Failed traps stop locking players out of recovery |
| **Skill moves & right-stick flicks:** reduced effectiveness of sequential right-stick flicks and slowed movement immediately post-flick | Curbs repetitive flick-up/juggle spam in tight spaces; favors grounded LS turns, ball rolls, stepovers, and pass combinations |
| **Penalty-area refereeing:** light side-barges and minor stumbles after fair challenges less likely to give penalties | Rewards disciplined shoulder-to-shoulder physical box defending without reckless lunge tackles |
| **Bug fixes:** clean challenges causing recovery-animation fouls; shielding disabling auto-tackles; ball clipping through meshes; Grounds Winter theme & lobby fixes | Cleaner physical duels and shielding interactions |

## Confidence and gaps

- **High:** TU 1.0.4, Archetypes update, TU 1.1.0, TU 1.2.0, and TU 1.3.0 official EA patch changes.
- **Medium:** TU 1.0.1 and TU 1.0.3 (via mirrored EA forum notes).
- **Open gap:** Exact post-TU 1.3.0 binary/asset curve deltas have not been re-dumped from disk; numeric curves in `01_mechanics/` reflect TU 1.1.0 extracted game files annotated with TU 1.3.0 directional changes.
