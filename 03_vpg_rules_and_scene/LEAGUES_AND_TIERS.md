---
id: leagues-and-tiers
title: "VPG leagues and tiers for FC 27 11v11 Clubs: every region's top flight, structure, dates and promotion"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, vpg, leagues, tiers, calendar, promotion-relegation, schedule]
game_version: "FC 27, TU 1.3.0 / Season 3 (as of 2026-12-07)"
sources: [vpg-data, analysis]
confidence: high
updated: 2026-12-07
summary: >
  Maps the VPG pyramid for FC 27 (VPG Season 20 in Europe/UK), and the top flights of the national VPG communities: Spain, Italy, France, Germany, Portugal, Balkan, Türkiye, Switzerland, Netherlands and others.
  For each it gives team count, season dates, kick-off times, standings on 2026-11-03 and promotion/relegation where published.
  The key finding: the same ~40 elite clubs play in two or three VPG leagues at once. For example, TeamACG, NeoMZ and ACG PCS play both Esports Premier and Ligue 1 France.
related: [rulebooks, other-competitions, club-directory, where-to-find-footage, vpg-premier-rules]
---

# VPG leagues and tiers (FC 27)

**Answer first.**
- VPG runs FC 27 Pro Clubs on separate **communities**. Each community has its own season counter, pyramid, rulebook and night.
- The top of the game is the **VPG Europe Cross-Play** pyramid, in VPG Season 20 (26 Oct – 21 Dec 2026) `[VPG-DATA]`:
  - **Esports Premier** (tier 1, 26 teams);
  - **Elite Pro** (tier 2a, 26 teams);
  - **Elite A / B / C** (tier 2, 26/26/24 teams).
- **VPG United Kingdom** runs in parallel: **UK Premier** (18 teams) and **UK Elite** (14 teams).
- The national communities run their own top flights:
  - Superliga España (2×14);
  - Serie A (22);
  - Ligue 1 (22);
  - Liga 1 Germany (18);
  - Liga 1 Portugal (18);
  - Balkan Premier and Prva Liga (16 each);
  - VPG Türkiye 1. Lig (16).
- Most of the strongest clubs play in **two or three of these at once**: one Europe-pyramid league plus their national league (see § 4).
- All data: VPG public API `https://api.virtualprogaming.com/public/` (`/communities/`, `/communities/<slug>/leagues/`, `/leagues/<slug>/table/`, `/leagues/<slug>/matches/?status=complete|scheduled`), pulled 2026-11-03. No personal fields were kept.

## 1. VPG Europe Cross-Play (community `VPG-Europe`, Season 20, PS5/Xbox/PC cross-play)

### 1.1 Pyramid and tier system

VPG's own **Player Tier** system defines the tiers `[VPG-DATA]` (rulebook § 2.31, "VPG Europe Rules", updated 12/09/26):

| VPG tier | Leagues (slug) | Teams S20 | Notes |
|---|---|---|---|
| Tier 1 | **Esports Premier** (`Esports-Premier-PS5`) | 26 | Strictest PlayStyle bans (6). PC players must run SkedAC anti-cheat |
| Tier 2 | **Elite Pro** (`Elite-Pro`) | 26 | Created for FC 27 (league id 2531, the newest top-tier league). Top of tier 2 |
| Tier 2 | **Elite A** (`Elite-A`) | 26 | |
| Tier 2 | **Elite B** (`Elite-B`) | 26 | |
| Tier 2 | **Elite C** (`Elite-C`) | 24 | Plays 46 matchdays, so it ends 15 Dec |
| Tier 2 | Elite D (`Elite-D`) | 2 | Placeholder, essentially empty |
| Tier 3 | Championship A / B | 26 / 26 | No PlayStyle bans |
| Tier 4 | League One, League Two | 24 / 24 | Out of scope |
| Tier 5 | League Three to Six (A/B/C) | 24–27 each | Out of scope |
| Tier 6 | Conference Premier A–D, Conference Championship A/B | 16–17 each | Out of scope |
| Separate | Champions League (`Champions-League`, 3 teams listed) | – | European cup shell; see OTHER_COMPETITIONS |

- **Player Tier rule.** A player gets the tier of the highest level they play 10 matches at, and may then drop at most one tier `[VPG-DATA]`. A team may register at most 3 players from higher tiers.
- **Org limit.** One organisation may have at most **2 teams in the same league**, or 3 if the third earned promotion `[VPG-DATA]` (rulebook § 2.7). This is why ACG has ACG Prolific, TeamACG, ACG PCS (Premier), ACG Primal (Elite Pro), ACG MaesG (Elite C) and others.
- **Elite Pro sits under Esports Premier but shares Tier 2 with Elite A–C.** Elite Pro is above Elite A in the pyramid, but the rulebook groups "Elite Pro and Elite A B C" together for player tiers and PlayStyle bans `[VPG-DATA]`.

### 1.2 Season 20 calendar (FC 27's first VPG season) `[VPG-DATA]`

| League | Format | First match | Last scheduled | Nights | Kick-offs (UTC) | Matches 26 Oct–3 Nov |
|---|---|---|---|---|---|---|
| Esports Premier | 26 teams, double round robin = **50 matchdays** (650 games) | 2026-10-26 | 2026-12-21 | Mon, Tue, Thu; **2 matchdays per night** | 20:45 and 21:15 | 101 played |
| Elite Pro | 26 teams, 50 MD | 2026-10-26 | 2026-12-21 | Mon, Tue, Thu | 20:45, 21:15 | 97 |
| Elite A | 26 teams, 50 MD | 2026-10-26 | 2026-12-21 | Mon, Tue, Thu | 20:45, 21:15 | 102 |
| Elite B | 26 teams, 50 MD | 2026-10-26 | 2026-12-21 | Mon, Tue, Thu | 20:45, 21:15 | 101 |
| Elite C | 24 teams, 46 MD | 2026-10-26 | 2026-12-15 | Mon, Tue, Thu | 20:45, 21:15 | 93 |
| Championship A | 26 teams, 50 MD | 2026-10-26 | 2026-12-21 | Mon, Tue, Thu | 20:45, 21:15 | 102 |

- The 25 league nights are: 26/27/29 Oct; 2/3/5, 9/10/12, 16/17/19, 23/24/26 and 30 Nov; 1/3, 7/8/10, 14/15/17 and 21 Dec.
- The UK switched to GMT on 25 Oct, so 20:45 UTC = 20:45 UK = 21:45 CET.
- **Transfer windows:** week 1 open, weeks 2–3 closed, week 4 open, weeks 5–8 closed, post-season open `[VPG-DATA]` (rulebook § 2.4).
- **Playoff roster lock:** only players registered before the end of the regular season may play in the playoffs `[VPG-DATA]` (§ 2.5). So end-of-season playoffs exist, but their format is not published in the API or the rule posts (gap).
- **Promotion/relegation:** the numbers per league are **not published** in the API or the public rule posts; VPG announces them on Discord (gap). The rulebook does say:
  - folded teams are replaced only before the halfway point;
  - "teams with proven higher-level history may join higher leagues";
  - strong teams may not drop down "for easy titles".

  So placement is partly by application, not just by promotion `[VPG-DATA]` (§ 2.1–2.3).

### 1.3 Live Season 20 Standings & League Metrics on 2026-12-07 (~35–41 of 50 MD played) `[VPG-DATA]`

Pulled live from `https://api.virtualprogaming.com/public/` on **2026-12-07** (`2,398` played matches across 6 core Europe/UK leagues; full tables and CSVs in `06_data/vpg_api/` and `06_data/structured/s20_meta_summary.json`):

| League | Teams | Played Matches (Non-Forfeit) | Goals / Match | Draw % | Clean Sheet % | Back 3/5 vs Back 4 (`n=398` post-Nov-24) | Top 5 Standings (Pts / Played / GD) |
|---|---:|---:|---:|---:|---:|---|---|
| **Esports Premier** | 26 | 430 (382) | **2.48** | 21.2% | **36.5%** | **75.0%** vs **25.0%** (`3-1-4-2` 45.1%) | 1. **Imperio XI** 87 (36, +63) · 2. **ACG Prolific** 84 (35, +54) · 3. **BTD eSports** 83 (37, +57) · 4. **FC Famalicão** 73 (31, +52) · 5. **Noir Nexo** 73 (36, +40) |
| **Elite Pro** | 26 | 448 (423) | **2.92** | 14.2% | **33.0%** | **80.2%** vs **19.8%** (`3-5-2` 40.5%, `3-1-4-2` 38.8%) | 1. **REAL CASAREA** 90 (37, +56) · 2. **Inter Pingu** 85 (35, +75) · 3. **SUZAKU ESPORTS** 83 (36, +49) · 4. **Velocity X** 82 (34, +54) · 5. **Facility Sports** 82 (36, +51) |
| **Elite A** | 26 | 437 (418) | **3.07** | 15.3% | **30.7%** | **93.2%** vs **6.8%** (`3-5-2` 49.6%, `3-1-4-2` 43.6%) | 1. **G Unit** 96 (36, +81) · 2. **NXS Esport** 79 (36, +44) · 3. **Lincoln City eSports** 76 (36, +34) · 4. **Cavaliers** 71 (34, +42) · 5. **Viperzz Esports** 71 (39, +39) |
| **Elite B** | 26 | 451 (415) | **2.82** | 20.5% | **31.3%** | – | 1. **WGG Fluenta** 98 (41, +68) · 2. **R4P Rising** 79 (41, +25) · 3. **LR x** 73 (33, +40) · 4. **FUR1A ESPORT** 72 (36, +34) · 5. **GUINEA PINK** 71 (35, +36) |
| **Elite C** | 24 | 409 (375) | **2.70** | 21.3% | **32.9%** | – | 1. **Relentless** 76 (35, +51) · 2. **FCVB eSport** 76 (36, +35) · 3. **NAZA LORIENT FC** 73 (35, +48) · 4. **AD CEUTA ESPORTS** 71 (35, +41) · 5. **HUSTLE** 66 (35, +26) |
| **UK Premier** | 18 | 223 (223) | **2.55** | 14.8% | **35.2%** | – | 1. **ACG Prolific** 66 (25, +55) · 2. **BTD eSports** 58 (25, +32) · 3. **Unity Noir** 58 (24, +30) · 4. **G Unit** 57 (27, +30) · 5. **VYRE Heritage** 51 (26, +18) |

> *(Archived early-season 2026-11-03 snapshot preserved below for historical reference.)*

### 1.3b Historical Snapshot on 2026-11-03 (after ~8 of 50 MD) `[VPG-DATA]`

**Esports Premier**, points (played):
1 ACG Prolific 21 (8) · 2 DIGITAL Sports 20 (8) · 3 BTD eSports 17 (8) · 4 FC Famalicão 16 (8) · 5 Imperio XI 16 (7) · 6 NeoMZ 15 (8) · 7 TeamACG 14 (8) · 8 Unity Noir 13 (8) · 9 GISL XIX 13 (8) · 10 Noir Nexo 12 (8) · 11 VfB Eichstätt 12 (8) · 12 VYRE Heritage 11 (6) · 13 DECISIVE FC 11 (8) · 14 ACG PCS 11 (7) · 15 HUB EPSILON 11 (8) · 16 OesteGaming / SCUT 11 (8) · 17 Casa Pia AC - Grow uP 8 (7) · 18 RSN eSports 8 (7) · 19 GMK Villarreal CF 8 (8) · 20 PFC FEARLESS 8 (8) · 21 DP ESPORT 7 (8) · 22 Mindset 7 (8) · 23 Reis FC 4 (8) · 24 Kasımpaşa 2 (8) · 25 Fenerbahçe Espor 2 (8) · 26 MBK Groningen 2 (8).

**Elite Pro**:
1 Inter Pingu 22 (8, 30-9 GD) · 2 Velocity X 19 · 3 SUZAKU ESPORTS 18 (7) · 4 Facility Sports 18 · 5 REAL CASAREA 17 · 6 Zenturions 16 (7) · 7 MBK On The Bridle 16 · 8 ACG Primal 14 · 9 Arrano 1903 13 (7) · 10 APOEL FC eSports 13 (7) · 11 Rote Teufel E-Sport 12 · 12 TRANSFORMERS CF 11 (7) · 13 FC Alverca 11 (6) · 14 ReCo Tigers 11 · 15 REMIND US 10 (6) · 16 R4P Esports 10 · 17 Mortifera 10 · 18 AC Omonoia eSports 10 · 19 Positivity 6 · 20 EOZ VERSAILLES 5 · 21 Focus 4 · 22 New Diamonds 3 · 23 SoRare FC 3 · 24 Audax 3 · 25 VISTA ESPORT 0 · 26 Exile Esports 0.

**Elite A top 8:** G Unit 21, Crimson 18, Lincoln City eSports 18, Cavaliers 17, Glarung FC 17, LYOKFOX ESPORTS 16, ULG REBORN 16, MELILLA TITANS 15.

**Elite B top 8:** ARKHAM 18, Anatolian Lions 18, GUINEA PINK 17, WGG Fluenta 17, SSC XFENRIR 17, AC Strenua 16, BLACK PANTHER ESPORT 15, SV Fühlingen-Chorweiler 15.

**Elite C top 8:** NAZA LORIENT FC 19, Relentless 18, ACG MaesG 17, Delete Club 17, AD CEUTA ESPORTS 14, Wandenreich 13, Expusion 13, HUSTLE 13.

Elite Pro is visibly lopsided after 8 MD:
- the bottom two have 0 points and a 2-28 goal difference;
- Inter Pingu are +21.

Expect a big spread in Elite Pro VOD quality: matches against the bottom four are not top-level evidence `[ANALYSIS]`.

## 2. VPG United Kingdom (community `VPGEngland`, Season 20)

| League | Slug | Teams | Format | Dates | Kick-offs (UTC) | Rules tier |
|---|---|---|---|---|---|---|
| **UK Premier** | `English-Premier-CP` | 18 (the league list says 20; the table has 18) | Double RR, **34 MD** | 2026-10-26 → 2026-12-22 | 20:00 and 20:25 (back-to-back, max 5 min delay) | Higher tier (4 bans) |
| **UK Elite** | `English-Championship-A` | 14 | 26 MD | 2026-10-26 → 2026-12-08 | 20:00, 20:25 | Higher tier (4 bans) |
| UK Championship | `English-Championship-B` | 14 | – | – | – | Middle tier (no PS bans) |
| UK League One A/B … Eight | various | 14–18 | – | – | – | out of scope |

- VPG UK has **one** UK Elite league, not UK Elite A/B/C `[VPG-DATA]`. This agrees with `scout/elite2.md`.
- Domestic rules: **6 UK players in the starting XI**; matches on **British Isles servers** `[VPG-DATA]` (rulebook § 17).
- UK nights finish at about 20:50 UTC, before the Europe slot at 20:45/21:15. This is how UK sides (ACG Prolific, BTD, Unity Noir, Noir Nexo, Focus, MBK OTB, G Unit, R4P) also play Esports Premier, Elite Pro or Elite A on the same nights.

**UK Premier (2026-11-03):** 1 ACG Prolific 15 (5) · 2 BTD eSports 15 · 3 Unity Noir 15 · 4 Focus 11 · 5 Noir Nexo 10 · 6 MBK On The Bridle 8 · 7 G Unit 7 · 8 R4P Esports 7 · 9 ACG Primal 6 (4) · 10 MBK Groningen 6 · 11 DECISIVE FC 5 · 12 R4P Rising 4 · 13 VYRE Heritage 4 (4) · 14 Lincoln City eSports 4 · 15 Velocity X 3 · 16 SoRare FC 3 · 17 Positivity 2 · 18 Bine 0.

**UK Elite:** 1 LR x 15 · 2 ACG MaesG 13 · 3 Relentless 9 · 4 BSK eSports 9 · 5 Composure 9 · 6 Spartans X 9 · 7 Viperzz Esports 7 · 8 Clarity Noir 6 …

## 3. National communities: top flights

Season numbers are each community's own counter. Times are UTC; CET = UTC+1 since 26 Oct. "Rules tier" refers to RULEBOOKS.md.

| Community (slug) | Top flight (slug) | Teams | Format / dates | Nights & kick-off (UTC) | Promotion / relegation (published) | Prize (published) | Leader 2026-11-03 |
|---|---|---|---|---|---|---|---|
| **VPG España** (`VPG-espana-ps5`), Temporada 12 | **Superliga España Impact Game A and B** (`superliga-spain-a`, `-b`) | 14 + 14 | Two groups, double RR = 26 MD each, **26 Oct → 24 Nov**. Then the **"VPG Elite"** phase, **25 Nov → 16 Dec** (to MD 18). Then **The Finals / Final Four 21–23 Dec** | Mon–Thu (Sun/Thu for postponed games). 22:00 & 22:20 (= 23:00/23:20 Spain). Cup 22:10 | Per the T11 post: each Superliga group's **11th plays a promotion playoff**; the **bottom 3 of each group go down**. 2ª División: top 4 up directly; 3rd/4th of each group play BO3 crossovers, and the winners meet the Superliga 11th places | Season prize pool **US$4,050**. Primera: US$1,100 Final Four champion, US$100 finalist, US$150/50 VPG Elite 1st/2nd | A: **Espartanos CF 30 pts (10-0-0, 32-3)**, SUZAKU 25, Zenturions 20. B: **LYOKFOX 23**, GMK Villarreal 20, TRANSFORMERS 20, Levante UD Esports 20 |
| **VPG ITALY** (`VPG-Italy`), season 11 = "EAFC27 S1" | **SERIE A** (`Serie-A-PS5`) | 22 | Double RR = **42 MD**, **26 Oct 2026 → 16 Feb 2027**. Then the **Final Eight** (top 8: QF 1v8…, SF, final; single games, ET + pens) | **Mon, Tue, Thu 21:40** (= 22:40 Italy, +10 min grace). Coppa Italia on Wed 22:40 Italy | **4 relegated** from A; **4 promoted** from B | Serie A: US$800 / 450 / 270 / 150 / 100 / 80 / 50 / 50 for 1st–8th. Final Eight winner US$200 | **HUSTLE 12 (4-0)**, REMIND US 10, VILLAINS 10, GISL XIX 9 (3) |
| **VPG France** (`VPGFRANCE`), season 20 | **LIGUE 1** (`LIGUE1`) | 22 | 42 MD, **19 Oct → 21 Dec 2026**; playoffs mentioned (roster lock) | **Mon & Thu, 21:20 and 22:40 Paris** (= 20:20/21:40 UTC). Coupe de France Thu by 23:15. European cups Tue 21:25 | Not public (the rulebook only says promoted clubs may not refuse promotion) | Entry fee €120 (L1). Redistribution "as announced" | **TeamACG 34 (11-1-0)**, NeoMZ 29, ACG PCS 24 |
| **VPG Germany Crossplay** (`VPGermany`), season 20 | **Liga 1 VPG** (`liga1vpgger`) | 18 | 34 MD. 4 matchdays a week, **Mon & Thu 21:00 & 21:25 German time** (= 20:00/20:25 UTC). Ends ~21 Dec | as left | **Bottom 4 of Liga 1 relegated**; relegation playoffs possible | Liga 1 champion €300; places 2–4 paid; Team of the Season bonus per player (exact table mapping partly unclear) | **Facility Sports 18 (6-0)**, DIGITAL Sports 15, Inter Pingu 15 (5), LFC Braunschweig 15 |
| **VPG Liga Portugal** (`VPGPortugal`), season 9 | **Liga 1 Portugal** (`Liga-1-portugal`) | 18 | 34 MD, **26 Oct → 8 Dec** | 21:45 & 22:15 UTC (= 21:45/22:15 Lisbon) | Not public | Not public | **FC Famalicão 21 (7-0, 22-3)**, OesteGaming/SCUT 18, GTZ 15, TxT Gaming 15 |
| **VPG BALKAN** (`VPG-Balkan`), season 19 | **Balkan Premier** (`Balkan-Premier`) and **Prva Liga Balkan** (`Prva-Liga-Balkan`) | 16 + 16 | 30 MD each, **19 Oct → 7 Dec** | 19:00/19:25 and 20:00/20:25 UTC | Not public | Not public | Balkan Premier: **APOEL FC eSports 20**, Hellas eSports 17, RYVL 16. Prva Liga: **Dinamo eSport 25**, Infinity 24, Jedinstvo 22 |
| **VPG Türkiye** (`VpgTurkey`), season 12 | **VPG Türkiye 1. Lig** (`vpgturkeygrupa`) | 16 | 30 MD, **18 Oct → 20 Dec** | 19:30–20:30 UTC | Not public | Not public | **Gaziantep FK 23**, Fenerbahçe Espor 22, Revenge Power 21 |
| VPG Türkiye Official (`TR`), season 11 | Türkiye Espor Futbol Ligi (`tefligi`) | 20 | 38 MD, **20 Oct 2026 → 9 Feb 2027** | 19:00–20:00 UTC | – | – | Beşiktaş Esports 10, Sivasspor 10 (real-club brands) |
| VPG SWISS (`PS5SWI`), season 13 | **RAIFFEISEN** (`RAIFFEISEN`) | 14 | 26 MD, **19 Oct → 15 Dec** | ~20:00 UTC | – | – | **HUB EPSILON 24 (8-0)**, LWG Symphony 18, FCVB 16 |
| VPG BELGIQUE (`VPGBELGIQUE`), season 14 | Jupiler Pro/Superleague | 22 | API table empty for slug `jupiler superleague` | – | Entry €50 (L1) | – | – (French-language; below scope level) |
| VPG Holland (`Holland`), season 20 | Eerste Divisie | 10 | 18 MD, 26 Oct → 3 Dec, 20:00 UTC | – | – | – | Domination eSp 12; Mortifera (Elite Pro) 3rd. Small league, mixed level |
| VPG Polska (`VPGPoland`) | Polska 1. Liga (`PPL`) | 14 | Last completed data is FC 26 (Feb–Apr 2026) | – | – | – | FC 26: Bloodline e-sport champion (now 2nd in Championship A) |
| VPG North America (`NACL`) | VPG NA Premier | 13–16 | Only FC 26 data (Oct–Dec 2025) | 02:00–03:30 UTC | – | – | No FC 27 season visible yet |
| 11X11 ARGENTINA | Pro League #2 (groups A/B) | 11 + 13 | FC 26 data (Mar 2026) | 02:00 UTC | – | – | No FC 27 season visible yet |

**Level check (are these "the same standard"?)** `[ANALYSIS]` from cross-membership in § 4:
- **Ligue 1 France, Superliga España, Liga 1 Portugal, Liga 1 Germany and Serie A** have several Esports Premier or Elite Pro clubs in their top 4. Treat their top halves as Premier/Elite Pro standard.
- **Balkan Premier** (APOEL and Omonoia are Elite Pro) and **VPG Türkiye 1. Lig** (Kasımpaşa and Fenerbahçe are Premier, but bottom three) are roughly Elite A–C level at the top.
- **Swiss Raiffeisen** is led by Premier/Elite clubs (HUB EPSILON, LWG, FCVB), but the depth is thin.
- Netherlands, Belgium, Poland and NA are below scope for FC 27 at the moment.

## 4. Cross-league membership: who plays where (top clubs) `[VPG-DATA]`

From `/teams/<slug>/leagues/`. Each row is a club playing in more than one league at once.

| Club | Europe pyramid | UK | National |
|---|---|---|---|
| ACG Prolific | Esports Premier 1st | UK Premier 1st | – |
| DIGITAL Sports | Esports Premier 2nd | – | Liga 1 Germany 2nd |
| BTD eSports | Esports Premier 3rd | UK Premier 2nd | – |
| FC Famalicão | Esports Premier 4th | – | Liga 1 Portugal 1st |
| Imperio XI | Esports Premier 5th | – | Segunda División B (Spain) |
| NeoMZ | Esports Premier 6th | – | Ligue 1 2nd |
| TeamACG | Esports Premier 7th | – | Ligue 1 1st |
| Unity Noir / Noir Nexo / VYRE Heritage | Esports Premier 8th / 10th / 12th | UK Premier 3rd / 5th / 13th | – |
| GISL XIX | Esports Premier 9th | – | Serie A 4th |
| ACG PCS / HUB EPSILON | Esports Premier 14th / 15th | – | Ligue 1 3rd / 4th (HUB also Swiss Raiffeisen 1st) |
| OesteGaming/SCUT, Casa Pia | Esports Premier 16th / 17th | – | Liga 1 Portugal 2nd / 5th |
| GMK Villarreal CF | Esports Premier 19th | – | Superliga B 2nd |
| Inter Pingu, Facility Sports | Elite Pro 1st / 4th | – | Liga 1 Germany 3rd / 1st |
| SUZAKU, Zenturions | Elite Pro 3rd / 6th | – | Superliga A 2nd / 3rd |
| TRANSFORMERS CF | Elite Pro 12th | – | Superliga B 3rd |
| REAL CASAREA, REMIND US | Elite Pro 5th / 15th | – | Serie A 11th / 2nd |
| APOEL, AC Omonoia | Elite Pro 10th / 18th | – | Balkan Premier 1st / 6th |
| Velocity X, MBK OTB, ACG Primal, R4P Esports, Positivity, Focus | Elite Pro | UK Premier | – |
| HUSTLE / VILLAINS / WOLFREAL | Elite C / Elite A / Elite B | – | Serie A 1st / 3rd / 5th |
| LYOKFOX ESPORTS | Elite A 6th | – | Superliga B 1st |
| Gaziantep FK | Elite C | – | VPG Türkiye 1. Lig 1st |

**Practical consequence for footage** `[ANALYSIS]`: one club's stream on a Monday often holds an Esports Premier/Elite game at 20:45–21:30 UTC, then a national-league game at 21:40 UTC (Italy/France) or 22:00 UTC (Spain). Always match each game in a VOD to its competition.

## Confidence and gaps

- **High:** league structure, team counts, dates, kick-off times and standings (`[VPG-DATA]`, n = all fixtures in each league, pulled 2026-11-03). National prize, relegation and time rules come from each community's rule post on the VPG API.
- **Gaps:**
  - VPG Europe/UK promotion and relegation numbers and the playoff format (Discord only).
  - Prize money for Esports Premier and Elite tiers: a "Financial Fair Play – Esports Premier" Google Doc is linked in the rulebook but was not opened.
  - Germany's exact prize mapping.
  - Portugal, Balkan and Türkiye rule posts are not on the API.
  - Belgium's top-flight slug returned an empty table.
- Season-20 tables cover only ~15–20% of the season. Positions will move.
- Unknown: whether VPG Europe and VPG UK rank teams by points then goal difference; Italy's rule is points → goal difference → head-to-head.
