---
id: rulebooks
title: "VPG rulebooks for FC 27 11v11: heights, banned PlayStyles, AMPs, subs, disconnections, lag, settings, by league"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, rules, height-caps, playstyle-bans, amps, substitutions, disconnections, lag, servers, set-pieces, vpg]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [vpg-data, user, analysis]
confidence: high
updated: 2026-11-03
summary: >
  Compares the published VPG rulebooks for FC 27, taken from VPG's own rule posts (API /communities/<slug>/posts/):
  VPG Europe/UK (12/09/26), Spain (s12.1, 27/08/26), Italy (26/10/26), France, Germany, Switzerland (18/10/26),
  Balkan (12/10/26), Internationals (23/04/26) and North America.
  Covers height caps, banned PlayStyles per tier, AMPs, live substitutions, crashes and disconnections, servers and ping, set-piece and keeper rules, the draw/own-goal stats rule, and the proof that must be recorded.
  Confirms the user's Premier rules and shows that the Elite tiers ban only 4 PlayStyles.
related: [vpg-premier-rules, leagues-and-tiers, other-competitions, build-rules]
---

# VPG rulebooks (FC 27)

**Answer first.**
- The VPG Europe rulebook ("VPG Rules & Regulations", **updated 12/09/26**, § 12 "PLAYER HEIGHTS & PLAYSTYLE RESTRICTIONS – FC27") confirms the user's Premier rules exactly `[VPG-DATA]` `[USER]`:
  - heights GK 192 / CB 187 / others 182 cm;
  - six PlayStyles banned in **Esports Premier**: Far Reach, Rush Out, Bruiser, Block, Anticipate, Intercept, both silver and gold.
- **New facts** `[VPG-DATA]`:
  1. **Elite Pro, Elite A/B/C, UK Premier and UK Elite ban only four**: Far Reach, Bruiser, Block, Intercept. **Rush Out and Anticipate are legal there.**
  2. **AMPs are banned** in paid leagues.
  3. In a **back four only the CDM may also be 187 cm**, alongside the 2 CBs. Fullbacks are 182.
  4. **Live substitutions must be turned off.**
  5. Heights must be requested **within 8 minutes of kick-off / before half-time** and recorded **in cm**.
  6. **Draws:** both teams must play extra time and one side must score an own goal, so EA stats get recorded.
- National leagues copy the height table almost word for word. Their PlayStyle bans vary: France Ligue 1 = the same 6 as Premier; Spain, Italy Serie A and Balkan Premier = the 4-ban set; Internationals = 3.

Source posts (VPG public API `/communities/<slug>/posts/`, read 2026-11-03):

| Community | Post | Version/date stated |
|---|---|---|
| VPG Europe (also governs UK) | "VPG Europe Rules" (`VPG-Europe-Rules-NEW`) | Updated 12/09/26 |
| VPG España | "TEMPORADA 12" (`normativa-vpg-t12`) | Version s12.1.27082026 |
| VPG Italy | "REGOLAMENTO" (`REGOLAMENTO-VPG-ITALY`) | Aggiornato 26/10/2026 |
| VPG France | "Règlement VPG France" + "Règlement Coupe de France" | Mentions 19 Oct – 13 Dec 2026 |
| VPG Germany | "Regelwerk VPG - Germany" | Undated; entry fees "ab der 2. Saison (08.02.2025)" |
| VPG Swiss | "Règlement VPG Suisse, MISE À JOUR du 18 Octobre 2026" + "RESTRICTIONS DES TAILLES 2026-2027 (MAJ Octobre 2026)" | 18/10/26 |
| VPG Balkan | "Balkan Rules EAFC27" | Updated 12/10/26 |
| World Esports (internationals) | "VPG International Rules" | Updated 23/04/2026 (FC 26 cycle) |
| VPG North America | "Rules \| VPG NA" | Undated |

## 1. Height caps (all paid VPG leagues) `[VPG-DATA]`

| Position | Max | Notes |
|---|---|---|
| GK | **192 cm** (6'4") | All communities |
| CB | **187 cm** (6'2") | Back three: all 3 CBs may be 187. Back five (DE, FR, Balkan): 3 CBs at 187 |
| CDM in a back four | **187 cm** | Europe: "IF IN A 4 BACK FORMATION – ONLY THE CDM CAN GO 187cm". Spain, Italy, France, Germany, Balkan, Internationals: "2 CB + 1 CDM ≤ 187" |
| Everyone else (FB, WB, CM, CAM, wingers, ST) | **182 cm** (6'0") | Italy states fullbacks explicitly: "terzini inclusi" |

**Proof procedure (Europe).**
- Higher tiers must record heights **in cm**; middle and lower tiers may use feet.
- Heights must be requested **within 8 minutes of starting the match (before half-time)**.
- A team claiming a default must also record its own heights.

**Proof procedure (other communities).**

| Community | Request deadline | How proof is shown | Penalty |
|---|---|---|---|
| Italy | By the **45th minute**, via the club-panel bot | Captains film heights at HT; a clip must show heights, opponent IDs and the score | Not in cm = forfeit |
| France | At half-time, in the league's "tailles" Discord channel; the video is compulsory every half | – | Clear violation = **1-0 to opponent**. Not in cm = forfeit |
| Spain | At half-time; video due by 23:00 next day, manager to manager | – | Missing video = match lost. Late-video strike ladder: warning, warning, 2, 6, 12 games |
| Germany | Height and perk proof must be in every stream (§ 3.10.3) | – | Missing proof = automatic violation (def. loss). Systematic height requests are "not wanted" |
| Internationals | At HT | Heights + perks clip | Default 3-0 |

**Spain only (§ 3.7.3).** 187 cm players may **not swap positions on the pitch**, except at set pieces and in natural situations. A CB who effectively plays as a forward = match lost `[VPG-DATA]`. Watch for this in Spanish VODs `[ANALYSIS]`.

## 2. Banned PlayStyles (silver and gold/PlayStyle+), by competition `[VPG-DATA]`

| Competition | Far Reach | Rush Out (in game: 1v1 Close Down) | Bruiser | Block | Anticipate | Intercept | Source |
|---|---|---|---|---|---|---|---|
| **VPG Esports Premier** | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | Europe § 12.2 |
| **Elite Pro, Elite A, B, C, UK Premier, UK Elite** ("Higher Tier") | ✗ | ok | ✗ | ✗ | ok | ✗ | Europe § 12.3 |
| Championship and below; UK Championship and below | ok | ok | ok | ok | ok | ok | Europe § 12.4 (heights only) |
| **Ligue 1 (France)**, L1 only | ✗ ("Classe de loin GK") | ✗ ("Sortie rapide GK") | ✗ ("Agressif") | ✗ ("Contre") | ✗ ("Anticipation") | ✗ ("Interception") | FR § 4.16 |
| **Superliga, 2ª, 3ª (Spain)** | ✗ (Largo Alcance) | ok | ✗ (Leñero) | ✗ (Autobloqueo) | ok | ✗ (Intercepción) | ES § 3.7.0 |
| **Serie A + Final Eight, Coppa/Supercoppa (Italy)** | ✗ ("Allungo migliorato") | ok | ✗ ("Mastino") | ✗ ("Blocco") | ok | ✗ ("Intercetto") | IT § 6.11. Serie B–D: no bans |
| **Liga 1 (Germany)** | ? | ? | ? | ? | ? | ? | DE § 3.10.3: "Perk-Beschränkungen (Liga 1!)" exist, but the list is not in the public post |
| **Balkan Premier** | ✗ | ok | ✗ | ✗ | ok | ✗ | Balkan § 12 |
| **Internationals** (World Cup / Nations League) | ✗ | ok | ✗ | ✗ | ok | ok | International rules, "TOP Tier PlayStyles" |

- **Enforcement.** Using a banned PlayStyle can lead to a match default after admin review (Europe § 12.5). Internationals: "Using forbidden playstyles = default loss".
- **Name note.** "Rush Out" = the in-game **1v1 Close Down** (same PlayStyle) `[GAME]`; see `vpg-premier-rules`.
- **For the user's Finisher** `[ANALYSIS]`: none of the banned PlayStyles are attacking ones. The bans hit keepers (Far Reach, Rush Out) and defenders (Bruiser, Block, Anticipate, Intercept). A striker's build is legal in every VPG tier as long as height ≤ 182 cm and no AMPs.

## 3. AMPs and attribute modifiers `[VPG-DATA]`

| Competition | Rule |
|---|---|
| VPG Europe/UK paid leagues | "AMPS BANNED" (§ 12.1) |
| Italy | Mods/AMPs banned in **all** official matches, every series and cup. Valid complaint = forfeit (§ 3.6.2) |
| Spain | "QUEDAN PROHIBIDOS LOS POTENCIADORES EN TODAS LAS DIVISIONES" (§ 3.7.5). Illegal attribute editing = 2-year community ban (§ 3.8.6) |
| France | Buying or using paid stat boosts ("amplificateurs") is banned (§ 4.15); also applies in the Cup |
| Switzerland | "L'utilisation d'amplificateurs … strictement interdite dans toutes nos ligues" |
| Germany, Balkan, Internationals | Not explicit in the public post (gap) |

## 4. Substitutions `[VPG-DATA]`

- **Live substitutions must be turned off for all VPG fixtures**:
  - Europe § 1.4, Balkan § 1.4;
  - Italy § 3.6.1: a live sub may be given as a forfeit, and both captains must check the match settings before kick-off;
  - France § 5.2: an in-match substitution = immediate forfeit;
  - Switzerland § 2.3.7 / 5.2.11.
- **Spain:** no **reconnections and no entries from the bench** (§ 3.8.5.7).
- **North America:** after a half-time restart, no changes to formation, positions, PlayStyles, builds or lineup (§ 7.2).
- **Practical** `[ANALYSIS]`: in VPG the 11 who start are the 11 who finish, apart from disconnections. Long-term fatigue (`[USER]`, back in FC 27 11v11) cannot be managed by subbing, only by role and positioning.

## 5. Disconnections, crashes, restarts `[VPG-DATA]`

| Competition | Early quit / restart | Mid-game crash | Mass disconnect |
|---|---|---|---|
| Europe/UK | Quit only if <10' played **and** no goals, or a valid lag-out with video. Visible lag-out at kick-off: reset before 10', goals don't count. **Max 2 back-outs**; the 3rd start must be played | Both teams crash before HT: full replay, goals carry over. 2nd half: video proof required. If tied: full replay. If one team leads: only the remaining minutes are replayed, with manual stats (7.5 rating; 3 tackles, 10 passes, 3 saves per player) | 2+ players crash before HT at 0-0: restart from the same score |
| Spain | Each team may restart once per match (§ 3.6). Goals before a restart count unless both agree 0-0 | Error before 35': replay the 1st half as a new match, clock run to the minute. 35'–HT: new match, 1st half only. 2nd half to 85': replay. From 85': match over; scores add up | ≥4 players drop: leave, replay remaining minutes at the same score. If play continued, the result stands |
| Italy | Valid interruption only if the whole team leaves within 5'; max 2 per team; a red card loses the right | – | 4+ simultaneous disconnects: match continues; staff may order a replay from that minute at the same score |
| France | 2 restarts allowed in the first 10' (no red card or penalty); a goal before 10' stands | Crash = ticket to admins | Rage quit = 6-month ban from all VPG |
| Germany | Disconnect in the first 5 in-game minutes: restart (within the 10-min lateness tolerance) | After 5': **no leaving; play on with the remaining players**. Leaving = loss by at least the current score | – |

## 6. Servers, ping, lag `[VPG-DATA]`

| Competition | Rule |
|---|---|
| Europe | **European servers**, EU captain. A host whose invite shows **80+ ping must hand over** to a new host (§ 1.5) |
| UK domestic | **British Isles server** (§ 17.2) |
| Balkan | Nearest EA server (Eastern Europe recommended). If either team has 80+ ping, move to a neutral server or reschedule (§ 1.5) |
| France | Home side invites. **French host mandatory** |
| Italy | Heavy lag during celebrations: wait for play to resume before kick-off. Complaints are not accepted if you kick off at once |
| North America | NA servers only |
| Banned lag exploits | "Speed-up lag goals" (Europe § 14). NA: a goal conceded while players freeze from the speed-up glitch is void |

## 7. Lobby, kit and game settings `[VPG-DATA]`

- **Lobby/team requirements.**
  - At least **11 players from Premier to League 4** (10 outfield + GK). A team must field a GK and an "Any" unless Premium or a full 11.
  - Spain: 11 required in Primera with a GK.
  - Italy Serie A/B: 11 on the pitch, only the GK may be a bot.
  - France: minimum 10. Germany: 11, with two 9-man "jokers" per half-season.
- **Match settings named in the rules:**
  - live subs off;
  - Spain: **CLQ (Any player slot) mandatory**;
  - Spain bans stadiums that bug the co-op/keeper camera and pitches with excessive brightness. An affected match restarts and counts as the home side's restart (§ 2.7–2.8).
- **Kits.** No VPG kit-clash rule was found. Europe allows a delay for "kit glitch" with proof (§ 3.5.1).
- **Draw rule** (Europe § 1.4.7, Italy § 4.1.1):
  - after a 90' draw, both teams play extra time and one side scores **one own goal**, while the other side holds the ball in the corner (no passing, tackling or extra goals);
  - stats-boosting in this phase = stat wipe;
  - teams that quit get **no player stats**.
  - `[ANALYSIS]`: this is how VPG gets EA's API to record drawn games; the league result stays a draw (tables show draws). **Ignore extra time in drawn-match VODs**: it is a staged own goal.
- **Kick-off lateness:**
  - Europe league: 10-min delay allowed if notified 10 min before; cup 5 min. Lateness default: 5 min non-premium, 10 min premium. **25-minute gap required between matches.**
  - UK back-to-back games: max 5 min delay.
- **Default score:** 3-0 (Europe), 1-0 (Spain, Italy, France).

## 8. Set-piece, keeper and exploit rules (affect what you see in VODs) `[VPG-DATA]`

- **Europe § 14 (cheating):** any glitch EA bans; "speed-up lag goals"; **knocking over players on set pieces**; **AI goalkeeper pause abuse**; **blocking the GK on goal kicks**.
- **Spain:**
  - Keeper interference: you may not bump or press the keeper while he holds the ball, or in the 6-yard box without the ball. An intercepted kick after pressing the GK = ball returned, goal annulled.
  - Direct free kicks: no defender on or under the goal line.
  - **Corners: only one player per post plus the keeper; a third may come in 5 s after the corner is taken.** Violation and a goal = goal awarded.
  - The "called second player" next to a set-piece taker must wait 5 s.
  - Wall-stuck bug: ball out after 5 s.
- **Italy § 3.6:**
  - no "R1" at set pieces to dodge the distance or impede the GK/receiver (the post doesn't say which R1 function it means);
  - no blocks or tackles to disrupt set pieces;
  - **no players on the goal line at free kicks** (forfeit, with video).
- **France:** no blocking the keeper; no player on the line at a free kick; time-wasting at the corner flag over 10 s = forfeit.
- **Germany:** no blocking the GK at goal kicks and no entering the opposing box at the GK kick. Time-wasting at the corner flag is banned. **Body-glitch** abuse (height/weight ratio) is punished.

## 9. Streaming and evidence obligations `[VPG-DATA]`

- **Europe:** managers must stream matches (§ 5.4). Default claims need video proof (§ 11.2).
- **Italy:** a live stream is mandatory for every match, registered in the club panel. **The person who starts the match must be the one streaming** (an EAFC27 limitation).
- **Spain:** must stream and keep all match streams until 2 weeks after the season.
- **France:** stream mandatory, VOD kept ≥ 3 days.
- **Germany:** stream or recording kept 7 days, with proof of perks and heights.
- **Consequence** `[ANALYSIS]`: almost every top-flight national match is streamed by at least one player, but VODs may be deleted after 3–14 days. Grab footage early (see WHERE_TO_FIND_FOOTAGE).

## 10. Other notable rules `[VPG-DATA]`

- **SkedAC anti-cheat:** mandatory for **PC players in Esports Premier** (Europe § 2.8). Not running it = default loss.
- **Squad nationality:**
  - UK: 6 UK players in the XI.
  - Italy: at least 8 Italians on the pitch.
  - Germany: max 5 squad members living outside D-A-CH.
  - Internationals: players must be from the correct nation.
- **Squad size:**
  - Europe: max 20, or 30 with Premium.
  - Italy: 13–25 (30 Premium). Germany: 16–25. France: max 30.
- **Cards do not carry suspensions in Spain** (§ 3.9.1).
- **Facilities:** no VPG rule on Clubs facilities was found in any rulebook (gap; see `vpg-premier-rules` § 3).

## Confidence and gaps

- **High.** Verbatim rule posts from VPG's own API, dated September–October 2026, mostly explicitly "FC27"/"EAFC27". The Premier height and PlayStyle rules match the user's statement `[USER]`.
- **Gaps:**
  - Germany's Liga 1 perk list.
  - Portugal and Türkiye rulebooks (no public post).
  - The European Pro Series and Champions/Europe eLeague rules for FC 27 (the CL rules post is dated 30/1/2023).
  - Whether VPG Europe treats banned **signature** PlayStyles (e.g. Boss → Bruiser) any differently. The rules say "including both Silver and Gold", which implies an archetype whose signature is banned can't be used in that tier unless its specialization replaces the signature `[ANALYSIS]`.
  - No rule on skill moves, weak foot, archetypes, kits or difficulty/half length. The half length is EA's fixed Clubs setting.
