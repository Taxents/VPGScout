---
id: club-directory
title: "Club directory: the top ~45 FC 27 11v11 clubs, with leagues, positions, formations and stream channels"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, clubs, formations, streams, twitch, youtube, vpg]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [vpg-data, vod, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  One row per top club (Esports Premier, Elite Pro, UK Premier leaders, national top-flight leaders): every VPG league it plays and its table position on 2026-11-03, its main formation(s) from VPG match data, and its public Twitch/YouTube channels with whether VODs are public, subscriber-only or absent.
  Merges the earlier scout files (vpg_premier, uk_premier, elite, elite2, deep, youtube_cash) with a new pull for national-league clubs.
related: [leagues-and-tiers, where-to-find-footage, other-competitions, formations]
---

# Club directory (FC 27, VPG Season 20)

**Answer first.**
- The top ~45 clubs are listed below.
- **Formations are overwhelmingly back threes** (3-1-4-2 or 3-5-2, two strikers) `[VPG-DATA]`. The exceptions are the back fours of ACG Prolific (switched to 4-2-3-1 at MD4/5), BTD eSports (4-2-3-1), MBK On The Bridle (4-2-3-1), TeamACG (4-3-2-1 / 4-2-1-3), LWG Symphony (4-3-3) and Positivity (4-1-2-1-2).
- **Public VODs are the exception at the very top.** Most Premier strikers have no Twitch archive. The best public sources are:
  - CB/CAM POVs (ANlMAL_, FazingZ, nayshor, xSB9);
  - a few striker POVs (harryn___, sxntos_797, kek_kapodi, izmirboy35, guaristiki11, xkanela_, ers_912_).

**Method `[VPG-DATA]`**
- League membership comes from `/teams/<slug>/leagues/`.
- Positions come from `/leagues/<slug>/table/`.
- Formations are the team-reported `home_formation`/`away_formation` from `/matches/<id>/`, over each club's 8 most recent completed league matches (26 Oct – 2 Nov 2026).
- Channels come from team `streams` and players' VPG profile `twitch`/`youtube` fields, with gamertags only.
- VOD status is from yt-dlp listings and frame checks in `scout/*.md` (earlier threads) and `scout/regions.md` (this thread).
- **Status values:**
  - **public** = archived VODs exist and play logged out;
  - **sub-only** = archived but subscriber-only;
  - **none** = no archive, or FUT/other games only;
  - **?** = not checked.

## 1. Esports Premier clubs (tier 1)

| Club (VPG slug) | Leagues and position (2026-11-03) | Main formation(s) (n of last 8) | Twitch / YouTube (position) | VODs |
|---|---|---|---|---|
| **ACG Prolific** (`ACG-Prolific`) | EP 1st (21 pts/8); UK Premier 1st; EPS HT; UK Pro Series HT; Zewonka L1 | 4-2-3-1 (5), 3-1-4-2 (3); switched at MD4/5 | ANlMAL_ (CB); jakecruijff (CDM, none); Dominhoo_x (ST, none); teamacg_ (org) | **public** (ANlMAL_ posts every league night and Zewonka) |
| **DIGITAL Sports** (`Digital-Sports`) | EP 2nd; Liga 1 GER 2nd; EPS HT | 3-5-2 (8) | FazingZ (CB); jeff97x, pippooojunior (team); dtheglive and kalisto100 (ST, none) | **public** (FazingZ) |
| **BTD eSports** (`BTD-eSports`) | EP 3rd; UK Premier 2nd | 4-2-3-1 (8) | DonUnsal (CM), NoLuvPara (ST): none. dawss98 (CB): FC 26 cash cups only | none |
| **FC Famalicão** (`FC-Fama`) | EP 4th; Liga 1 PT 1st (7-0); Zewonka L1; EPS HT | 3-1-4-2 (8) | nayshor (CAM); itsjohny19 (team/CDM); bernasjony29 (ST, none) | **public** (nayshor) |
| **Imperio XI** (`ImperioXI`) | EP 5th; Segunda B (Spain); Zewonka L1; EPS HT | 3-1-4-2 (7) | 10arj, MrAlvaro30, ZeonBooM_, ladisjr: no archives | none |
| **NeoMZ** (`Mz-eFoot`) | EP 6th; Ligue 1 2nd; AquaEdge invite; Swiss champion (FC 26) | 3-5-2 (8; one 4-1-2-1-2) | kaidowvlr (CM); shaazl7, neziaatv, Kpri92 | **public** (kaidowvlr) |
| **TeamACG** (`ACG1`) | EP 7th; Ligue 1 **1st** (11-1-0); Zewonka L1 | 4-3-2-1 (5), 4-2-1-3 (3), earlier 4-1-2-1-2, 3-5-2 | Pulgish (CAM, **sub-only**); Bxrisha (GK, GOALS content); luca_nr1 (ST) | sub-only |
| **Unity Noir** (`Unity-Noir`) | EP 8th; UK Premier 3rd | 3-1-4-2 (8) | unitybluefin (team, **sub-only**); crimmmy_ (ST, none) | sub-only |
| **GISL XIX** (`GISL-XIX`) | EP 9th; Serie A 4th | 3-1-4-2 (8) | tavros25_ (CB; other comps); Pulgish (sub-only) | partial |
| **Noir Nexo** (`Noir-Nexo`) | EP 10th; UK Premier 5th | 3-5-2 (8) | xSB9 (CM/CAM); trerobertsxn and xLiam71 (ST, none) | **public** (xSB9) |
| **VfB Eichstätt** (`Eichstaett-eSp`) | EP 11th | 3-5-2 (7) | eicesports (team) | **public** |
| **VYRE Heritage** (`Heritage`) | EP 12th; UK Premier 13th | 3-1-4-2 (8) | **harryn___ (ST, team stream)**; teags7x | **public** (ST POV) |
| **ACG PCS** (`PCSESPORT`) | EP 14th; Ligue 1 3rd; Zewonka L1 | mixed: 3-5-2 (4), 4-2-1-3 (2), 4-2-3-1 (2) | Fonartis (CAM/CDM); Dyboster (CDM) | **public** |
| **HUB EPSILON** (`HUBEPSILON`) | EP 15th; Ligue 1 4th; Swiss Raiffeisen 1st (8-0) | 3-1-4-2 (8+) | Senzeaa (ST, none) | none |
| **OesteGaming / SCUT** (`OesteGaming-SCUT`) | EP 16th; Liga 1 PT 2nd; Zewonka L1 | 3-1-4-2 (8) | **sxntos_797 (ST)** | **public** (ST POV) |
| **Casa Pia AC – Grow uP** (`CasaPia-GrowUp`) | EP 17th; Liga 1 PT 5th | 3-1-4-2 (8) | **kek_kapodi (ST, Finisher)** | **public** (ST POV) |
| **GMK Villarreal CF** (`Team-GMASK`) | EP 19th; Superliga B 2nd; Zewonka L1 ("Team Gmask"); EPS HT | 3-1-4-2 / 4-2-3-1 (split) | **xkanela_ (ST, team stream)**; lykano14 (team, none) | **public** (ST POV) |

Other EP clubs with footage:
- DECISIVE FC: triplex_1949 (CM).
- DP ESPORT: absko9 (plays ST in lobby), xNogz10 (CM), ShisuiShiki (sub-only).
- Mindset: blickzino_ (CDM).
- Reis FC: aredian5.
- RSN eSports: xBlxey on YouTube; sub-only on Twitch.

## 2. Elite Pro clubs (top of tier 2)

| Club (slug) | Leagues and position | Main formation(s) | Twitch / YouTube | VODs |
|---|---|---|---|---|
| **Inter Pingu** (`Inter-GER`) | Elite Pro **1st** (22 pts, 30-9); Liga 1 GER 3rd | 3-5-2 (8) | **izmirboy35 (ST)**; xbenji27 (team, no archive) | **public** (ST POV) |
| **Velocity X** (`Velocity-X`) | Elite Pro 2nd; UK Premier 15th | 3-1-4-2 (7), 3-5-2 (2) | baller_x69 (CM); vKrnk, xBSesko | **public** |
| **SUZAKU ESPORTS** (`SUZAKU-ESPORTS`) | Elite Pro 3rd; Superliga A 2nd | 3-1-4-2 (10) | hectorop96 (CB) | ? |
| **Facility Sports** (`Facility-Sports`) | Elite Pro 4th; Liga 1 GER **1st** (6-0) | 3-5-2 (9) | epan_472 (FUT only) | none |
| **REAL CASAREA** (`REAL-CASAREA`) | Elite Pro 5th; Serie A 11th | 3-1-4-2 (8) | LoreMonogatari (GK) | ? |
| **Zenturions** (`ZenturionsEAFC`) | Elite Pro 6th; Superliga A 3rd; Zewonka L1 | 3-1-4-2 (10) | legacyelevenfc (team; POV of Lykano, CB) | **public** |
| **MBK On The Bridle** (`OnTheBridle`) | Elite Pro 7th; UK Premier 6th | 4-2-3-1 (8) | coledoesntmiss, vluco_ (CDM); JBennyG (ST, one clip) | none |
| **ACG Primal** (`ACGPrimal`) | Elite Pro 8th; UK Premier 9th; SuperLeague Sundays | 3-1-4-2 (6), 3-5-2 (2) | NHopwood93, sn0wy03, Hodgo_5 (ST): no usable archives | none |
| **Arrano 1903** (`Arrano-1903`) | Elite Pro 9th | 3-5-2 (7) | bigvarmi, itzdiiego8, efederjimmy | ? |
| **APOEL FC eSports** (`APOELFC`) | Elite Pro 10th; Balkan Premier **1st**; SuperLeague Series 1st | 3-5-2 (9) | xDiop_, paul_balaroutsos | ? |
| **TRANSFORMERS CF** (`elpatiocf`) | Elite Pro 12th; Superliga B 3rd; Zewonka L1; EPS HT | 3-1-4-2 (8) | **guaristiki11 (ST)**; nestor07_ (ST, FC 26) | **public** (ST POV) |
| **REMIND US** (`REMIND-US`) | Elite Pro 15th; Serie A 2nd | 3-1-4-2 (8) | remindusxi (team); dtheglive, kalisto100 (ST) | ? |
| **Positivity** (`Positivity`) | Elite Pro 19th; UK Premier 17th | 4-1-2-1-2 (4), 3-1-4-2 (2), 3-5-2 (2) | xjrdz (RCB); zdaddywelsh (team) | **public** |
| Rote Teufel, FC Alverca, ReCo Tigers, Mortifera, AC Omonoia, EOZ Versailles, New Diamonds, SoRare, Audax | Elite Pro 11th–24th | (not pulled) | Mortifera: ixi21. New Diamonds: iskuuuu (ST), godeku92 (GK). SoRare: legendzlash7. EOZ: deankal20 (sub-only) | see `scout/elite2.md` |

## 3. UK Premier and Elite A sides not listed above

| Club | Leagues and position | Formation | Channels | VODs |
|---|---|---|---|---|
| **Focus** (`Focus`) | UK Premier 4th; Elite Pro 21st | 3-5-2 (8) | mav3rick_live (CAM), Lordharri5on (CB); iTz Superfly (GK, YouTube) | **public** |
| **G Unit** (`G-Unit`) | Elite A **1st**; UK Premier 7th | 3-5-2 (7) | jackdedmann (CB); Mattlogic, BenBalmer, osoflairy (ST: none or FUT) | **public** (CB) |
| **R4P Esports** (`R4PEsports`) | UK Premier 8th; Elite Pro 16th | 3-5-2 (8) | R4Prelentless (CB) | **public** |
| **Crimson** (`CrimsonCF`) | Elite A 2nd | 3-1-4-2 (8) | **xakvshi (ST)** | **public** |

## 4. National top-flight leaders (not in the Premier or Elite Pro rows above)

| Club (slug) | Leagues and position | Formation | Channels | VODs |
|---|---|---|---|---|
| **Espartanos CF** (`Espartanos-CF`) | Superliga A **1st** (10-0, 32-3); no Europe league | 3-5-2 (6), 4-2-3-1 (2) | juanlukaku (LM; also listed at ACG Prolific); k1misszn; joselitorj7 | **public** (juanlukaku "Clubes") |
| **CEUTA GUARDIANS** (`ceuta-guardians`) | Superliga A 5th | 3-1-4-2 (8) | **arjon1ta (ST)**; isekinha (CB); scrypter1 (GK) | **public** (ST POV) |
| **LYOKFOX ESPORTS** (`Alpha-WolfS`) | Superliga B **1st**; Elite A 6th | 3-1-4-2 (9) | – | ? |
| **HUSTLE** (`HUSTLE`) | Serie A **1st**; Elite C 8th | 3-5-2 (8) | – (seen from FCVB's POV) | ? |
| **VILLAINS ESPORT** (`VillainsEsport-EAFC`) | Serie A 3rd; Elite A 11th | 3-1-4-2 (8) | – | ? |
| **WOLFREAL SPORTEC** (`WOLFREAL-SPORTEC`) | Serie A 5th; Elite B 20th; EPS HT | 3-1-4-2 (7) | wolfrealsportec (team: one VOD per match, ~20–40 min) | **public** |
| HELIOS X ALL STAR / SCUDERIA FC | Serie A 7th / 8th | – | helios_proclub; fcscuderia, khioga23 | **public** (single-match VODs) |
| **LFC Braunschweig** (`LFCBraunschweig`) | Liga 1 GER 4th | 3-5-2 (6) | lfcproclubs (team; yt-dlp failed); criaturaaaaa (CAM) | partial |
| Club Sheriff | Liga 1 GER 7th | – | **younessheriff (ST, YouTube @YounesSheriff)** | **public** |
| **GTZ Esports** (`GTZ-Esports`) | Liga 1 PT 3rd; Elite B 21st | 3-5-2 (6), 3-1-4-2 (2) | xsoares10, kintas1906 (team; no archive) | none |
| GD Chaves NoLimits / For Glory / Repulse | Liga 1 PT 10th / 7th / 9th | – | nldiogo (LM); elblankbolt (RM, YouTube); miro_no_teu_u, xrazj | **public** |
| OLV SERENITY / FCVB eSport | Ligue 1 11th / 9th (FCVB also Elite C, Swiss 3rd) | – | serenity____x (ST); **ers_912_ (ST, Finisher archetype)** | **public** |
| **Dinamo eSport** (`Crvena-Zvezda-eSports`) | Prva Liga Balkan **1st**; Championship B | 3-1-4-2 (8) | YouTube: BALKAN PROCLUBS (@balkanproclubs), vpgdavid | **public** (YouTube) |
| **Gaziantep FK** (`gaziantepfk`) | VPG Türkiye 1. Lig **1st**; TEF Ligi; Elite C; EPS HT | 3-5-2 (8) | okaz94 (CM), q7resma10, samo31xc (ST) | **public** (okaz94) |
| **LWG Symphony** (`LWG-Symphony`) | Ligue 1 7th; Swiss 2nd; Elite B 12th | **4-3-3 (9)** | – | ? |

## 5. Formation summary for these clubs `[VPG-DATA]`

| Shape | Clubs (main shape) |
|---|---|
| 3-1-4-2 | Famalicão, Imperio XI, Unity Noir, GISL XIX, VYRE, HUB EPSILON, OesteGaming, Casa Pia, Velocity X, SUZAKU, REAL CASAREA, Zenturions, ACG Primal, TRANSFORMERS, REMIND US, Crimson, Ceuta Guardians, LYOKFOX, VILLAINS, WOLFREAL, Dinamo eSport |
| 3-5-2 | DIGITAL, NeoMZ, Noir Nexo, VfB Eichstätt, Inter Pingu, Facility Sports, Arrano, APOEL, Focus, G Unit, R4P, Espartanos, HUSTLE, LFC Braunschweig, GTZ, Gaziantep |
| 4-2-3-1 | ACG Prolific (since MD4/5), BTD, MBK On The Bridle (GMK Villarreal half the time) |
| Other back fours | TeamACG (4-3-2-1 / 4-2-1-3), LWG Symphony (4-3-3), Positivity (4-1-2-1-2) |

- Of the ~45 clubs with formation data, **about 37 mainly play a back three with two strikers** `[VPG-DATA]`. The rest are back-four sides or mixed (ACG PCS, GMK Villarreal).
- The table leaders with back fours are ACG Prolific (EP 1st) and TeamACG (Ligue 1 1st). This matches the formation study in `04_tactics_team_play` (VPG_FORMATIONS).
- For a two-striker team, the national leagues add many more 3-1-4-2/3-5-2 examples beyond the Premier sample `[ANALYSIS]`.

## Confidence and gaps

- **Medium.** League membership, positions and formations are exact `[VPG-DATA]` (n ≤ 8 matches per club, early season). Channel lists come from self-entered profile fields: they can be stale, miss channels, or point to a player's non-Clubs content.
- **"?"** means not checked in any scout thread: SUZAKU, REAL CASAREA, Arrano, APOEL, REMIND US, LYOKFOX, HUSTLE, VILLAINS, LWG.
- **Gaps:**
  - No social links beyond Twitch/YouTube (X/Twitter is required by VPG rules but wasn't harvested).
  - YouTube channels exist only for a handful of clubs.
  - Zewonka-only clubs (Control, Capri FC, No Mercy, Pirat SC, Mercier) are not profiled; they are not on VPG tables under those names.
