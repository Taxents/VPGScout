# VPG 11v11 VOD Studies (Post-TU 1.3.0 & Season 3)

This directory contains **5 full-match empirical VOD studies** sourced directly from **verified VPG-linked Twitch accounts** (player and team streams mapped from VPG public profiles) across **Esports Premier (3 matches)** and **Elite Pro / Elite A (2 matches)**.

Every single match was played on **2026-12-03** under **FC 27 Title Update 1.3.0** (released Nov 26, 2026) and **Season 3** (Level 70 / 1,869 AP cap update launched Dec 3, 2026), cross-verified against live VPG Season 20 API match records (`06_data/vpg_api/`).

---

## Verified 5-Match Sample

| Study ID | Tier & Competition | Matchday | VPG Match ID | Fixture & Formations | Score | POV & Telemetry | Verified Twitch Source | File |
|---|---|---|---|---|---|---|---|---|
| **EP-01** | **Esports Premier** (Tier 1) | MD28 | `#1654039` | ACG Prolific (`4-3-2-1`) vs Noir Nexo (`3-1-4-2`) | **3–0** | **LCB POV** (`animal`), settings & defensive line view | `twitch.tv/anlmal_` (`player:animal`) | [EP_01_ACG_Prolific_vs_Noir_Nexo.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/EP_01_ACG_Prolific_vs_Noir_Nexo.md) |
| **EP-02** | **Esports Premier** (Tier 1) | MD36 | `#1654143` | HUB EPSILON (`3-1-4-2`) vs GISL XIX (`3-4-2-1`) | **3–0** | **ST POV** (`Absko`), full HT XI cards + 45'/76' pass telemetry | `twitch.tv/absko9` (`player:Absko`) | [EP_02_HUB_EPSILON_vs_GISL_XIX.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/EP_02_HUB_EPSILON_vs_GISL_XIX.md) |
| **EP-03** | **Esports Premier** (Tier 1) | MD28 | `#1654036` | VYRE Heritage (`3-1-4-2`) vs Unity Noir (`3-1-4-2`) | **0–2** | **ST POV** (`HzrryN`), full HT XI cards, 16 combined GK saves | `twitch.tv/harryn___` (`player:HzrryN`) | [EP_03_VYRE_Heritage_vs_Unity_Noir.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/EP_03_VYRE_Heritage_vs_Unity_Noir.md) |
| **ELITE-01** | **Elite Pro** (Tier 2) | MD36 | `#1654790` | New Diamonds vs TRANSFORMERS CF (`3-1-4-2`) | **1–3** | **ST POV** (`guaristiki11`) + **LIVE DUALSENSE OVERLAY** + lobby/HT cards + 76' pass telemetry | `twitch.tv/guaristiki11` (`player:guaristiki11`) | [ELITE_01_New_Diamonds_vs_TRANSFORMERS_CF.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/ELITE_01_New_Diamonds_vs_TRANSFORMERS_CF.md) |
| **ELITE-02** | **Elite A** (Tier 2/3) | MD35 | `#1655418` | Glarung FC (`3-5-2`) vs Viperzz Esports (`3-1-4-2`) | **1–1** | **Human GK POV** (`NUFC_CHARLIE`) + **LIVE DUALSENSE OVERLAY** + Be-A-GK HUD + Level 70 GK build screen + HT stats | `twitch.tv/nufc_charlie` (`player:NUFC_CHARLIE`) | [ELITE_02_Glarung_FC_vs_Viperzz_Esports.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/ELITE_02_Glarung_FC_vs_Viperzz_Esports.md) |

---

## Cross-Match Empirical Highlights

1. **Multi-POV Coverage**: The 5 matches cover **LCB POV (EP-01)**, **ST POV (EP-02, EP-03, ELITE-01)**, and **Human GK POV (ELITE-02)** — plus **two live DualSense controller overlays** (one outfield ST, one human GK) directly verifying exact FC 27 TU 1.3.0 button bindings and rhythm.
2. **How Goals Are Actually Scored in Post-TU 1.3.0 11v11 (14 Goals Analyzed Across 5 Matches)**:
   - **Wide-to-Box Cutbacks / Back-Post Wingback Arrivals**: **6 / 14 goals (42.9%)** — EP-01 `55:35`, EP-02 `58:15`, EP-03 `61:48`, ELITE-01 `07:37` & `30:31`, plus half-space wide-mid cut-in `34:41`!
   - **Set Pieces (Corners, Direct FK, Penalty)**: **4 / 14 goals (28.6%)** — EP-01 `31:13` (Avoidance corner) & `75:35` (direct curled FK), EP-02 `06:54` (pen) & `70:23` (2nd-phase corner).
   - **Direct Vertical / `Long Ball Pass+` Transitions & Half-Space Cuts**: **4 / 14 goals (28.6%)** — EP-03 `14:05`, ELITE-01 `15:26`, ELITE-02 `45'` & `61:58` (GK `RS` pre-read trap).
   - **0 / 14 goals** came from casual FUT-style solo skill-spam or straight single-plane central shots against a set human GK.
3. **Measured Tier Progression in Passing Efficiency**:
   - **Esports Premier**: **81–84%** (`HUB EPSILON`: 78 passes @ 81% HT → 145 @ 84% at 76')
   - **Elite Pro**: **76–80%** (`TRANSFORMERS CF`: 137 @ 80% at 76'; `New Diamonds`: 138 @ 76%)
   - **Elite A**: **61%** (`Viperzz Esports`: 57 @ 61% at HT)
4. **Universal TU 1.3.0 / Season 3 Build Discoveries**:
   - **Triple-`Maestro` midfield** (CDM + 2 CMs) observed on **4 of 4** inspected squads across all three tiers (`ACG Prolific`, `HUB EPSILON`, `TRANSFORMERS CF`, `Viperzz Esports`).
   - **182 cm outfield height convergence** across ST, CM, LM, and RM.
   - **New `Target` (`Point d'appui`) Wingback / Fullback meta** (182 cm / 91–100 kg, 93–98 Pace, 93–94 Physical) observed across EP and Elite (`HUB EPSILON` both WMs, `ACG Prolific` RB, `Viperzz` RM).
   - **Rulebook-driven tier build split**: Elite squads legally deploy `Progressor` CCBs (`Anticipate`) and GK `1v1 Close Down`, both banned in Esports Premier.

---

## Machine-Readable Event Log
All key match events, goals, saves, input patterns, and tactical structures from these 5 VODs are indexed in [vod_observations.jsonl](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/vod_observations.jsonl) for direct AI ingestion and querying.
