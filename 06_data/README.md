# 06 — Unified VPG 11v11 Data Directory

This directory contains **both** raw/tabular empirical datasets pulled directly from the VPG Public API (`vpg_api/`) and **clean, schema-versioned machine-readable JSON datasets** (`structured/`) designed for instant AI ingestion, querying, and coaching workflows.

---

## 1. Machine-Readable Structured Datasets (`06_data/structured/`)

| File | Contents & AI Query Use Case |
|---|---|
| [vpg_rules.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/vpg_rules.json) | Live FC 27 TU 1.3.0 / Season 3 cap (`L70 / 1,869 AP`), universal VPG constraints (`0 Amps`, height caps, 0 subs), exact **Esports Premier 6-ban vs Elite/UK 4-ban** lists, and TU 1.3.0 mechanical deltas. |
| [s20_meta_summary.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/s20_meta_summary.json) | Live **2026-12-07** VPG Season 20 summary across 146 teams & 2,398 played matches: goals/match, draw %, clean sheet %, Back-3/5 vs Back-4 formation breakdown (`n=398` post-Nov-24), and Top 5 standings per league. |
| [input_catalog.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/input_catalog.json) | Complete PS & Xbox operational input catalog across dribbling, passing, shooting vs human GK, defending, Be-A-GK live HUD, and set pieces — verified against live DualSense overlays. |
| [tactical_patterns.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/tactical_patterns.json) | Core VPG 11v11 macro & micro tactical patterns (triggers, execution, counters, formations, and exact VOD timestamp evidence). |
| [position_blueprints.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/position_blueprints.json) | Structured role specifications for all 12 competitive positions (GK, CCB, Wide CB, Back-4 CB, FB, WM/WB, Single CDM, Double CDM, CM, CAM, Wide Forward, ST). |
| [archetype_meta_builds.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/archetype_meta_builds.json) | Season 3 Level-70 VPG-legal archetype templates with explicit `legal_ep` and `legal_elite_uk` boolean flags. |

*(Also see [05_vod_studies/vod_observations.jsonl](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/vod_observations.jsonl) for the 26-event structured VOD observation log across all 5 watched Dec 3 matches.)*

---

## 2. Live VPG Public API Datasets (`06_data/vpg_api/`)

- **Season 20 (FC 27 — Fresh Pull `2026-12-07` via [tools/vpg_fetch.py](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/tools/vpg_fetch.py))**:
  - `vpg_s20_tables.csv` — 146 teams across `Esports-Premier-PS5`, `Elite-Pro`, `Elite-A`, `Elite-B`, `Elite-C`, `English-Premier-CP`.
  - `vpg_s20_matches.csv` — 2,398 played matches (scores, dates, matchdays, formations for post-Nov-24 matches, forfeit flags).
  - `vpg_s20_team_matches.csv` — 4,796 team-perspective match rows (GF, GA, result, formation).
  - `raw/` — Raw cached JSON responses from `https://api.virtualprogaming.com/public/`.
- **Season 19 (FC 26 Historical Baseline Archive)**:
  - `vpg_s19_tables.csv`, `vpg_s19_matches.csv`, `vpg_s19_team_matches.csv`, `vpg_s19_player_matches.csv` (and companion `.md` summaries).
