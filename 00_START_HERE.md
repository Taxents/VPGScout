# FC 27 11v11 VPG Unified Research & AI Coaching Dataset

> **Live Baseline (`2026-12-07`)**: **EA SPORTS FC 27 — Title Update 1.3.0** (`2026-11-26`) + **Clubs Season 3** (`2026-12-03`, Level 70 / **1,869 AP**, `0 Amps`).  
> **Scope**: Exclusively **all-human 11v11 competitive VPG (Virtual Pro Gaming)** — Esports Premier, Elite Pro, Elite A–C, and UK Premier/Elite. Do **NOT** extrapolate real-life football, FUT/1v1, or casual drop-in Pro Clubs tactics onto this dataset.

---

## Quick AI Routing Table ("Where Do I Look First?")

| Question / Coaching Task | Human-Readable Reference | Machine-Readable Dataset |
|---|---|---|
| **Why is 11v11 VPG completely different from FUT / real football?** | [04_11v11_profile/00_11V11_FUNDAMENTALS.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/00_11V11_FUNDAMENTALS.md) | [06_data/structured/vpg_rules.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/vpg_rules.json) |
| **Exact PS & Xbox inputs (outfield, human GK HUD, corners/FKs)** | [04_11v11_profile/01_INPUTS_AND_MICRO_MECHANICS.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/01_INPUTS_AND_MICRO_MECHANICS.md) | [06_data/structured/input_catalog.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/input_catalog.json) |
| **Formations, matchups & phase-by-phase tactical meta** | [04_11v11_profile/02_FORMATIONS_AND_TACTICAL_META.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/02_FORMATIONS_AND_TACTICAL_META.md) | [06_data/structured/tactical_patterns.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/tactical_patterns.json) |
| **Off-ball movement, spacing geometry, line calls & GK cues** | [04_11v11_profile/03_MOVEMENT_SPACING_AND_BEHAVIOR.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/03_MOVEMENT_SPACING_AND_BEHAVIOR.md) | [06_data/structured/tactical_patterns.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/tactical_patterns.json) |
| **Role-by-role duties for all 11 positions (GK → ST)** | [04_11v11_profile/04_POSITIONS_BLUEPRINT.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/04_POSITIONS_BLUEPRINT.md) | [06_data/structured/position_blueprints.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/position_blueprints.json) |
| **Esports Premier vs Elite Pro vs Elite A empirical gap** | [04_11v11_profile/05_TIER_COMPARISON_EP_VS_ELITE.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/05_TIER_COMPARISON_EP_VS_ELITE.md) | [06_data/structured/s20_meta_summary.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/s20_meta_summary.json) |
| **How to diagnose matches & coach teams/players (5-layer fault tree)** | [04_11v11_profile/06_AI_COACHING_FRAMEWORK.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/04_11v11_profile/06_AI_COACHING_FRAMEWORK.md) | [05_vod_studies/vod_observations.jsonl](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/vod_observations.jsonl) |
| **Season 3 Level-70 VPG-legal meta builds (EP 6-ban vs Elite 4-ban)** | [02_clubs_builds/VPG_META_BUILDS.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/02_clubs_builds/VPG_META_BUILDS.md) | [06_data/structured/archetype_meta_builds.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/archetype_meta_builds.json) |
| **Game-engine attribute formulas, PlayStyles & physics curves** | [01_mechanics/key-facts-digest.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/01_mechanics/key-facts-digest.md) | `01_mechanics/` (18 verified docs) |
| **Official VPG rules, league pyramid & live Dec 7 S20 standings** | [03_vpg_rules_and_scene/LEAGUES_AND_TIERS.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/03_vpg_rules_and_scene/LEAGUES_AND_TIERS.md) | [06_data/vpg_api/](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/README.md) |
| **5 watched post-TU 1.3.0 VPG Twitch VOD studies (3 EP + 2 Elite)** | [05_vod_studies/README.md](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/README.md) | [05_vod_studies/vod_observations.jsonl](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/05_vod_studies/vod_observations.jsonl) |

---

## Clean Unified Directory Architecture

```text
FC 27 RESEARCH/
├── 00_START_HERE.md              # Master AI & human entry point (this file)
├── INDEX.md                      # Auto-generated directory & file catalog
├── manifest.json                 # Machine-readable repository manifest for AI pipelines
├── 01_mechanics/                 # Verified FC 27 engine physics, attributes, PlayStyles, GK mechanics
├── 02_clubs_builds/              # Clubs Level-70 AP economy, specializations & VPG-legal meta builds
├── 03_vpg_rules_and_scene/       # Official VPG rulebooks, bans, glossary, S20 tiers, patch timeline
├── 04_11v11_profile/             # Full 7-part profile of competitive VPG 11v11 + AI coaching framework
├── 05_vod_studies/               # 5 watched Dec 3 VOD studies (3 EP + 2 Elite) + vod_observations.jsonl
├── 06_data/                      # Fresh Dec 7 VPG S20 API CSVs/JSONs + 6 structured AI JSON datasets
├── tools/                        # Live VPG API fetcher, Twitch VOD helper, index/manifest generator
└── .agents/skills/               # 8 database-powered FC 27 11v11 VPG workspace skills
```

*(User-owned external folders `siege-site-refresh/` and `ACG-DP video clips/` are preserved separately and excluded from the research index.)*

---

## Workspace Skills (`.agents/skills/`)
- [`fc27-vod-review`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-vod-review/SKILL.md) — Full-match & clip VOD analysis using the 5-layer fault tree and live benchmarks
- [`fc27-build-maker`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-build-maker/SKILL.md) — Season 3 Level-70 (`1,869 AP`, `0 Amps`) VPG-legal build architect & legality auditor
- [`fc27-facilities-planner`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-facilities-planner/SKILL.md) — Club Facilities budget optimizer (`1.0M–2.5M`) with VPG ban & duplicate checks
- [`fc27-tactics-and-matchup`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-tactics-and-matchup/SKILL.md) — Formation gameplans, matchup counters, press triggers & FC IQ lobby roles
- [`fc27-position-coach`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-position-coach/SKILL.md) — Role-by-role coaching for all 12 positions (`GK` through `ST`)
- [`fc27-vpg-scout`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-vpg-scout/SKILL.md) — Live opponent, team, and league scouting + VPG-linked Twitch VOD discovery
- [`fc27-set-piece-lab`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-set-piece-lab/SKILL.md) — Attacking/defending corners, direct FKs, and goal kicks for all-human 11v11
- [`fc27-mechanics-and-meta-qa`](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/.agents/skills/fc27-mechanics-and-meta-qa/SKILL.md) — Precision game-engine mechanics, PlayStyles, TU 1.3.0 & VPG rulebook lookup

---

## Refreshing Data & Index
- Pull fresh live VPG Season 20 standings, matches, and formations: `python tools/vpg_fetch.py`
- Discover/download VPG-linked Twitch VOD segments: `python tools/twitch_vod_helper.py`
- Regenerate `INDEX.md` and `manifest.json` after any update: `python tools/build_index.py`
