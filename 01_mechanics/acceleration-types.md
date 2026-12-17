---
id: acceleration-types
title: "Acceleration types (Explosive, Controlled, Lengthy)"
scope: fc27-clubs-11v11-competitive
topics: [acceleration-types, explosive, controlled, lengthy, pace, height-weight, female-pro]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, community, user]
confidence: medium
updated: 2026-11-03
summary: >
  How the game decides a pro's acceleration type (Explosive, Controlled, Lengthy), which values it
  reads (in-match, confirmed in game), the 182 cm Explosive limit for men and 164 cm for women, and
  why Explosive is the meta.
related: [height-and-weight, attributes, build-rules, in-game-confirmations-2026-11]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# Acceleration types

**Answer first.**
- **Explosive** needs Acceleration >= 80, Agility >= 65, Agility at least 10 above Strength, and height <= 182 cm for men. The game reads **in-match** values (bought + masteries + height/weight + facilities). `[USER]` confirmed in game 2026-11-02; the on-disk table says <= 183 cm `[GAME]` (`pm_playerattribute_accelcurvetype`).
- **Lengthy** needs >= 183 cm and Strength at least 4 above Agility `[COMMUNITY]` (Pro Clubs HQ). Everything else is **Controlled**.
- **Women:** Explosive needs <= 5.4 ft (164.6 cm), Lengthy >= 5.63 ft (171.6 cm) `[GAME]` (`*_Female` fields). A female pro is Explosive only at 164 cm or less.
- **Which to aim for:** Explosive is the current meta; a build that cannot be Explosive should be Controlled, not Lengthy `[USER]`.
- **What each type changes** in movement is not in the data read so far (gap).
- The in-game name is "Acceleration Type" with values Explosive / Controlled / Lengthy `[GAME]` (loc strings `tm_accelerationcurve_*`). Community name "AcceleRATE" is the same thing.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): Part 5 › 8. Acceleration type; KEY FACTS › Build system › Acceleration type; CONFIRMED IN GAME › Movement and fatigue. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

### 8. Acceleration type

**In data** (`pm_playerattribute_accelcurvetype`): **Explosive** needs Accel ≥ 80, Agility ≥ 65, Agility − Strength ≥ 10, height ≤ 183 cm. In game the type is read from **in-match** values and the height limit is **182 cm** (**Confirmed in game**). The type matters: Explosive is the meta, Lengthy should be avoided, and a build that can't be Explosive should be Controlled (user, in game). What each type changes in the data is **Not found**.

**Community** (Pro Clubs HQ, every archetype page): Explosive needs 182 cm or under with Agility at least 10 above Strength; Lengthy needs 183 cm or over with Strength at least 4 above Agility; anything else is Controlled. Each archetype starts as one type (Shot Stopper, Sweeper Keeper, Boss and Target start Lengthy; the rest Controlled). The builds use the stricter ≤ 182 cm.

**Women have their own limits** (**In data**, same asset, `*_Female` fields, heights in feet): Explosive needs **5.4 ft (164.6 cm) or under** (men 6.0 ft), and Lengthy needs 5.63 ft (171.6 cm) or over (men 6.06 ft). The Accel, Agility and Strength gates are the same. So a woman's pro is Explosive only at 164 cm or less: a female Finisher must stay at the 164 cm minimum. Other female-only fields: a separate height → animation-time curve (see [Height and weight](#height-and-weight)) and run-style body classes (`gp_locomotion_runstyle`: short 1.66 m, tall 1.72 m; skinny weights 57 / 62 / 66 kg), which pick the running animation; whether they change speed is **Not found**.

### In-game confirmations (CONFIRMED IN GAME › Movement and fatigue)


| Question | Answer | Source |
|---|---|---|
| Which values set the acceleration type? | In-match values. | Confirmed in game |
| Explosive height limit | 182 cm. The disk table says 183. | Confirmed in game |
| Do acceleration types matter? | Yes. Explosive is the meta. Avoid Lengthy; a build that can't be Explosive should be Controlled. | User, in game |
| Does your own pro get tired? | Yes. Long-term fatigue is back in FC 27 Clubs, so Stamina (and Relentless) matter. Earlier parts of this file assumed fatigue was off for your pro. | Confirmed in game |

## Confidence and gaps

- **High:** the thresholds and that in-match values are read `[USER]`, `[GAME]`.
- **Gap:** the actual movement difference between the three types (acceleration curve shapes) has not been decoded. The claim that Explosive is the meta is the user's in-game judgement, not a measurement.
- **Conflict logged:** 183 cm (disk, older topic files) vs 182 cm (in game). See `_meta/CONFLICTS.md`.
