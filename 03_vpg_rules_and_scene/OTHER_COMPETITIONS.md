---
id: other-competitions
title: "Other top FC 27 11v11 competitions: VPG cups, European Pro Series, Zewonka League, internationals, invite and cash cups"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, cups, cash-cups, zewonka-league, european-pro-series, internationals, calendar]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [vpg-data, vod, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  Lists the non-league competitions where VPG Premier and Elite Pro clubs play in FC 27: organiser, format, prize (where known), participating top clubs and calendar.
  Covers VPG's European Pro Series HT, UK Pro Series HT, SuperLeague Series, the national cups, the Champions/Europe eLeague and internationals (FC 26 editions only so far), the Zewonka League (League 1), Clubs Leagues, the AquaEdge Premier INVITE and the cash cups.
related: [leagues-and-tiers, rulebooks, club-directory, where-to-find-footage]
---

# Other top competitions (FC 27)

**Answer first.**
- **VPG European Pro Series HT** is the main cross-pyramid cup that is live now `[VPG-DATA]`:
  - 128 teams, including most of Esports Premier, Elite Pro and the top national clubs;
  - a single-table league phase on **Thursdays 20:25 UTC** (rounds on 29 Oct, 5 Nov, 12 Nov so far).
- Outside VPG, the strongest FC 27 league is the **Zewonka League "League 1"** `[VOD]` `[COMMUNITY]`:
  - French-run on club-champions.eu, with English casts;
  - midweek (Tue/Wed); started 14 Oct 2026;
  - includes ACG Prolific, TeamACG, ACG PCS, Imperio XI, FC Famalicão, DP ESPORT, TRANSFORMERS and Zenturions.
- The **Champions eLeague / Europe eLeague** and the **VPG World Cup / International eLeague** have no FC 27 edition on the platform yet. The latest are FC 26 (Jan–Mar and Apr–Jun 2026).
- **Cash cups** with top clubs exist (DIGITAL Sports, ACG Prolific, G Unit, Positivity, FC 27 launch weeks), but no organiser, prize or bracket is published.

## 1. VPG cups running in FC 27 Season 20 `[VPG-DATA]`

All of these come from `/tournaments/<slug>/` (groups, teams, matches), pulled 2026-11-03.

| Competition (slug) | Organiser | Format (observed) | Teams | Calendar (UTC) | Prize | Top clubs entered |
|---|---|---|---|---|---|---|
| **European Pro Series HT** (`European-Pro-Series-HT`), season 20 | VPG Europe ("HT" = high tier) | One league table of 128 (group 0); 1 match per round so far, Swiss-style league phase. `knockout total_rounds` = 0 so far | 128 | Round 1 **Thu 29 Oct 20:25**, round 2 **Thu 5 Nov**, round 3 **Thu 12 Nov** (one stray rescheduled game on 16 Nov) | Not published (not a cash cup in the API: `is_cashcup=false`) | Virtually all of Esports Premier and Elite Pro: ACG Prolific, DIGITAL, BTD, Famalicão, Imperio XI, NeoMZ, TeamACG, Inter Pingu, SUZAKU, Zenturions, TRANSFORMERS, Velocity X, APOEL, GMK Villarreal… Plus national clubs: HUSTLE, Gaziantep FK, Konyaspor, Caykur Rizespor, TSV Buchbach, Türkgücü München, RWA |
| European Pro Series MT / LT | VPG Europe (mid/low tier) | Same format | 124 / 126 | Same Thursdays | – | Lower tiers (e.g. SCUDERIA FC, HELIOS in MT) |
| **UK Pro Series HT** (`UK-Pro-Series-HT`), S20 | VPG UK | One table of 78, league phase | 78 | **Mondays 20:25**: 26 Oct, 2 Nov, 9 Nov… | – | ACG Prolific, BTD, Unity Noir, Focus, G Unit, MBK OTB, Noir Nexo, Velocity X, R4P, Positivity, DECISIVE |
| **SuperLeague Series** (`SuperLeague-Series`), S20 | VPG-hosted "SuperLeague Sundays" community | 60-team table, **3 rounds every Sunday** | 59–60 | Sundays 1, 8, 15, 22, 29 Nov (20:15–21:15) | – | APOEL, Positivity, Focus, Lincoln City, DECISIVE, R4P, RSN, ACG Primal, ACG MaesG (mostly UK/Elite level) |
| **VPG Balkan Cup** (`Balkan-eLeague-Cup`), S19 | VPG Balkan | 124-team knockout, 6 rounds | 124 | Mondays 19:35: 9 Nov → 14 Dec | – | APOEL, Omonoia, Dinamo eSport, Hellas, RYVL, KSK, Exile |
| **VPG Swiss Cup** (`VPGT`), S13 | VPG Swiss | Knockout, 7 rounds | 352 entries | 26 Oct → 7 Dec | – | HUB EPSILON, FCVB, LWG, WOLFREAL; mixed level |
| Coupe de France, Coppa Italia, VPG GER Pokal, Puchar Polski, De Hollandse Cup, Coupe Belgique | National communities | Knockout | 64–528 | FC 27 editions not yet listed. The latest API editions are FC 26 (May–June 2026). France rule: cup on Thu by 23:15; Italy: Coppa on Wednesdays 22:40 Italy | Italy Coppa/Supercoppa use Serie A PlayStyle bans for everyone | Coppa Italia 26 S2 (FC 26): REMIND US, REAL CASAREA, GISL XIX, HELIOS, SCUDERIA… |

## 2. VPG European and international club/nation competitions (FC 26 editions = history)

| Competition | Last edition on platform | Format | Notes |
|---|---|---|---|
| **Champions eLeague** (`Champions-eleague-ps5`), season 16 | **[FC 26]** 19 Jan → 4 Mar 2026 | 32 groups of 3–4, then 6 knockout rounds | Structure page: "20+ domestic nations… the best ranked teams qualify". Rulebook § 20: knockouts use **away goals**, then ET + pens; level at 0-0 or 9-9 aggregate goes straight to pens; CL/EL default day **Wednesday**. France schedules European cups on **Tuesday 21:25** Paris |
| **Europe eLeague** (`Europe-eLeague`), S16 | **[FC 26]** 19 Jan → 3 Mar 2026 | Same shape as the CL, second tier | – |
| **VPG World Cup** (`World-Esports-Cup`, community `VPG-World-Cup`), S4 | **[FC 26]** 24 Apr → 13 Jun 2026 | 8 groups of 6, 5 KO rounds; 88 national teams | Weekend matches. National rules: same as VPG Europe, 3 PlayStyles banned (Far Reach, Bruiser, Block); 26-player limit; correct nationality |
| **International eLeague** (`International-eLeague-KO`), S3 | **[FC 26]** 25 Apr → 7 Jun 2026 | 4 groups of 6 + KO; 53 entries (A teams, B teams, "AC" teams) | Nations League = unlimited roster |
| UK Pro Series LAN (`UKProSeriesLAN`) | **[FC 26]** 12 Jul 2026, single day | 15-team KO | APOEL, Famalicão, Focus, Positivity, R4P, RSN, Viperzz, Exito: a useful list of the clubs VPG treats as its elite |
| Premier Pre-Season, VPG Europe Pre-Season | 2023–24 | One-night KO | History only |

`[ANALYSIS]` FC 27 editions of the Champions/Europe eLeague most likely follow the FC 26 calendar (January, mid-season break). Until then there is **no live international or European club competition on VPG** for FC 27.

## 3. Zewonka League (League 1) `[VOD]` `[COMMUNITY]`

| Field | Value |
|---|---|
| Organiser | **Zewonka** (French streamer; Twitch `zewonka`, plays CDM for Mercier). Platform **club-champions.eu**. Its API (`api.club-champions.eu`) returns 403 without login, so it was not queried |
| Launch | "Lancement Zewonka League Jour J" VOD 2900741151 (~15 Oct 2026). A "Début ZeWonka League mercredi 14/10" title confirms **14 Oct 2026** |
| Nights | Titles appear on Tue/Wed (28 Oct, 1 Nov = Sunday as well). "Multiplex" broadcasts. English cast by **sirpigasus** ("CASTING THE BEST | 11v11 Pro Clubs | @ZeWonka League", 25 Oct) |
| Tiers | "League 1" is the top division (scout table, 25 Oct). Other divisions are implied but not confirmed |
| League 1 clubs (table on 2026-10-25 cast) | ACG, ACG Prolific, Imperio XI, FC Famalicão, ACG PCS, DP ESPORTS, Control, TRANSFORMERS CF, AD Ceuta, Capri FC, Versailles Eoz, Zenturions ES, Audax, Team Gmask, Mindset, No Mercy, Pirat SC, HG HeadsUp, OesteGaming SCUT, Mercier (20 teams) |
| Standard | **At or above VPG Premier**: 8 of 20 are Esports Premier clubs (incl. #1, #4, #5, #7, #14) and 3 are Elite Pro `[ANALYSIS]` |
| Prize, rules | Not found (site is JS/auth-gated). Assume VPG-like height rules; unverified |
| Results seen | TRANSFORMERS 0-2 Zenturions (1 Nov), SVE/Versailles vs Zenturions (2 Nov), MRC vs NXI (1 Nov) `[VOD]`, from scout/elite.md |

## 4. Invite cups and other organisers

| Competition | Organiser | What is known | Top clubs |
|---|---|---|---|
| **"AquaEdge – Premier INVITE"** | Unknown (title of kaidowvlr VOD 2917852199, 2 Nov 2026) | Invite-only, Premier-level, on a Monday night. No web footprint (web search, 2026-11-03) | NeoMZ (lobby shows xSeenti ST, stox, shaazl); opponents unknown |
| **Clubs Leagues** (clubsleagues.com; casts by Pro Clubs Weekly on YouTube) | Clubs Leagues | Season 5, Elite Division + Division 1; Pre-Season Cup (Oct 2026); weekly cast MD1–MD6 | Elite Division: MBK, MBK II, Exito, Patronus, JDR, Afon eSports. Overlaps partly with VPG UK. Level probably around UK Premier/Elite `[ANALYSIS]` |
| **PLG** (Spain) | Unknown ("PLG" overlay in Spanish VODs) | Spanish clubs play it alongside VPG España (Thunder Gaming, Las Palmas Unity, Ceuta Guardians, GMK Villarreal) | Spanish top flight |
| **VPL / VPA / CPG** (Portugal) | Unknown | Portuguese stream titles ("VPL Portugal", "VPA", "CPG") next to "VPG Portugal" | GD Chaves, Repulse, OesteGaming |
| **PFL, eLudo, "Pro League"** (Italy) | Unknown | Italian titles next to "VPG ITA" | WOLFREAL, HELIOS, SCUDERIA |
| **xsp efoot / VFT 11v11 cup** (France) | VFT | Group stage 1 Nov 2026 | XSP efoot (GISL XIX CB) |
| BRFC Midweek, Baffins league | VPG-hosted communities | UK midweek leagues; DECISIVE, Positivity, R4P appear | UK sides |

## 5. Cash cups `[VOD]` `[COMMUNITY]`

| Event | Date | Clubs seen | Organiser / prize |
|---|---|---|---|
| "Digital Sports / Cash Cup" (FazingZ VODs 2908825780, 2909787310) | 23–24 Oct 2026 | DIGITAL Sports | Not named |
| "ACG Prolific-CashCup" (ANlMAL_ 2909780997, 2908792850) | 23–24 Oct 2026 | ACG Prolific's CB guesting/playing; HUD shows **G Unit vs TBE** | Not named |
| "G Unit – 11v11 – CC" (jackdedmann 2910742635) | 25 Oct 2026 | G Unit | Not named |
| "Ceuta Guardians cc" (arjon1ta 2905343037, 2903569561) | ~18–19 Oct 2026 | Ceuta Guardians (Superliga A) | Not named |
| BRFC Cash Cup (eicesports 2906221269, 2906159852) | ~18–19 Oct 2026 | VfB Eichstätt | BRFC community |
| Pro Elite Clubs (PEC) Elite Cup | ongoing | Mostly mid-level | proeliteclubs.com, **€25 entry per team**; prizes not shown |
| Juanlukaku "Cashcup" 2898237941 | 11 Oct 2026 | Espartanos ("ESP" vs "APO") | Not named |

`[ANALYSIS]`: cash cups cluster in the **two pre-season weeks (10–25 Oct 2026)** before VPG S20 started. Since 26 Oct the elite clubs' weekend nights go to Zewonka and SuperLeague Sundays. **No FC 27 cash-cup bracket, winner list or prize has been published anywhere we could reach.** Treat them as scrim-plus, not as a ranking signal.

## 6. Weekly calendar of a top club in November 2026 `[VPG-DATA]` `[ANALYSIS]`

| Day | UTC | Competition |
|---|---|---|
| Mon | 20:00–20:50 | UK Premier/Elite (UK sides) |
| Mon | 20:25 | UK Pro Series HT |
| Mon | 20:45 + 21:15 | Esports Premier / Elite Pro / Elite A–C (2 MDs) |
| Mon | 21:40 / 22:00 | Serie A, Ligue 1 (also 20:20) / Superliga España |
| Tue | same Europe slots | Esports Premier etc. (2 MDs) |
| Tue/Wed | evening | Zewonka League. Coppa Italia (Wed). CL/EL default day (Wed) when running |
| Thu | 20:25 | **European Pro Series HT** |
| Thu | 20:45 + 21:15 | Esports Premier etc. (2 MDs) |
| Thu | 21:40 / 22:00 | Serie A, Ligue 1, Superliga |
| Sun | 20:15–21:15 | SuperLeague Series (3 rounds) |

## Confidence and gaps

- **High** for VPG tournaments (API).
- **Medium** for Zewonka League: from VOD titles, frames and the scout table, with the site gated.
- **Low** for invite and cash cups: titles only, organisers unnamed.
- **Gaps:**
  - EPS HT final format, knockout and prize.
  - Zewonka divisions, prize and rules.
  - AquaEdge organiser.
  - FC 27 dates for the Champions/Europe eLeague and internationals.
  - Clubs Leagues standings.
  - Whether VPG national cups (Coupe de France, Coppa Italia) have FC 27 editions yet; none listed on 2026-11-03.
