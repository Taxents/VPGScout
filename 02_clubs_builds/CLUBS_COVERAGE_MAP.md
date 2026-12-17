---
id: clubs-coverage-map
title: "Clubs-mode mechanics coverage map: what is known, where it is, what is still unknown"
scope: fc27-clubs-11v11-competitive
topics: [coverage-map, clubs-mode, archetypes, perks, skill-points, playstyles, facilities, height-weight, acceleration-types, positions, roles, amps, masteries, consumables, keepers, fatigue, settings]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [game-files, ea-official, community, vod, user, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  One table per Clubs-mode mechanic for FC 27 11v11: what is known, the file and section that holds
  it, how solid it is, and what is still unknown. Use it to find the right file, or to pick the next
  research or in-game test. Written by the clubs-gaps thread after reading every Clubs file in the
  collection and the WR master documents.
related: [build-rules, attribute-costs, archetype-perks, club-facilities, clubs-positions-roles-keepers-lobby, amps-consumables-progression, long-term-fatigue-model, acceleration-types, height-and-weight, in-game-confirmations-2026-11, vpg-premier-rules]
---

# Clubs-mode coverage map

**How to read this.** "Where" gives the file, then the section after a `›`. Paths are relative to the collection root. Confidence: **H** = game data or an in-game check; **M** = consistent community or EA sources; **L** = a single source or inference.

## 1. Coverage by topic

| Topic | What is known (short) | Where | Conf. | Still unknown |
|---|---|---|---|---|
| **Archetypes** (13) | Names, groups, signatures, ranges, starting acceleration type, IDs 1–13; two disabled archetypes (14, 15) in the files | `02_clubs_mode/BUILD_RULES.md` › 1; `90_master_docs/FC27_RESEARCH_FOR_AI.md` › The 13 archetypes at a glance; `02_clubs_mode/ARCHETYPE_PERKS.md` › How perks are stored | H | Female height ranges per archetype (only one range in the data) |
| **Level-up rewards** | Silver slots at 5/15/40/55; PlayStyle+ at 20/55; perks at 10/45; masteries at 10 (two), 30, 55 | `BUILD_RULES.md` › 3–4; `90_master_docs/FC27_RESEARCH_FOR_AI.md` › KEY FACTS › Build system | M | Exact level of each reward, checked in game |
| **Perks** (new) | All 65: trigger, +5 to 3 attributes, 3–6 s, 10–25 s cooldown, which archetype or specialization gets each one | `02_clubs_mode/ARCHETYPE_PERKS.md` | H | Does a shot-triggered perk boost that same shot? Live server overrides? |
| **Skill points (AP) and caps** | 1,419 AP at 55; tiers A–D; price by target value; caps per archetype; WF/SM prices | `02_clubs_mode/ATTRIBUTE_COSTS.md` › Part A; `02_clubs_mode/in-game-confirmations-2026-11.md` | H | none important |
| **PlayStyle and PS+ slots** | 2 PS+ and 4 silver at 55; a specialization PS+ replaces a signature (user's choice); the replaced signature can return as silver | `BUILD_RULES.md` › 1–2; `02_clubs_mode/in-match-value-and-specialization-rule.md` | H | Live PlayStyle unlock thresholds, compared with the on-disk table |
| **Specializations** (39) | Requirements, PS+, perk, AP from fresh | `BUILD_RULES.md` › 1; perks confirmed from game data in `ARCHETYPE_PERKS.md` | H | Pro Clubs HQ lines that still list Att. Positioning (removed 22 Oct) |
| **Masteries** | +2/+2 per archetype, permanent, count on every archetype, not AMPs | `BUILD_RULES.md` › 4; `AMPS_CONSUMABLES_PROGRESSION.md` › AMPs vs the other boosts | H | Whether masteries count toward unlocks (Attribute Totals ON shows them) |
| **Facilities** (new detail) | Human vs AI cards, apply in League, Playoff and Friendly; budget never spent; reputation budget 1.9–2.5 M at levels 7–10; 34-card on-disk catalogue; the live catalogue differs | `02_clubs_mode/CLUB_FACILITIES.md` | M | Live card list and values; budget at levels 1–6 |
| **How the in-match value is built** | bought + masteries + height/weight + facilities (+ AMPs), up to 99; the cap limits bought only | `02_clubs_mode/in-match-value-and-specialization-rule.md` | H | Where perks fit at 99 |
| **Height and weight** | Step table, direction per attribute, animation-time cost of height (men and women) | `01_game_mechanics/height-and-weight.md`; `01_game_mechanics/ATTRIBUTES.md` › Height and weight | H | none important |
| **Acceleration types, both genders** | Men: Explosive ≤ 6.0 ft; women ≤ 5.4 ft (164.6 cm); Lengthy ≥ 6.06 ft (184.7 cm) men, ≥ 5.63 ft (171.6 cm) women; in-match values are read | `01_game_mechanics/acceleration-types.md`; and see section 2 below | H | What each type changes in movement |
| **Positions** (new) | No archetype lock in Clubs leagues (VOD); OVR recalculated per slot; four Competitive position boost sets in the data | `02_clubs_mode/POSITIONS_ROLES_KEEPERS_LOBBY.md` › Positions and the Competitive position boosts | M | Do the position boosts run in Clubs? (ST vs CM slot test) |
| **Roles and familiarity** (new) | Roles are per slot and set by the captain; no Clubs familiarity system (career only) | `POSITIONS_ROLES_KEEPERS_LOBBY.md` › Answer first, Roles seen | M | Whether roles change how the AI positions your pro when you're not in control |
| **AMPs** (new detail) | Match-limited consumable on one archetype; tiers and slots; affinity; EA can disable specific AMPs; boosts tagged "Via Amps"; VPG bans them | `02_clubs_mode/AMPS_CONSUMABLES_PROGRESSION.md`; `BUILD_RULES.md` › 5 | M | Boost sizes and durations; whether Friendly lobbies support AMPs |
| **Consumables** | AXP items (instant, multipliers, group items with level caps); no reset items needed | `AMPS_CONSUMABLES_PROGRESSION.md` › Other consumables | M | – |
| **Progression limits** | Level 55; hourly AXP cap; weekly Skill Games AXP cap; event entry requirements | `AMPS_CONSUMABLES_PROGRESSION.md` › Progression limits | M | The cap values |
| **Keeper: AI vs human** | Find GK option; matchmaking by human/CPU keeper slot; events can ban GK archetypes; VPG is always human; which save model applies | `POSITIONS_ROLES_KEEPERS_LOBBY.md` › Keepers; `01_game_mechanics/SHOOTING.md` › Save difficulty | H | – |
| **Long-term fatigue** (new detail) | On in 11v11 since TU 1.0.1, and it hits your pro; two meters; back-loaded penalty; tired sprint range; Clubs multipliers on disk but off; tactic fatigue costs | `01_game_mechanics/LONG_TERM_FATIGUE_MODEL.md`; history in `10_patches_and_versions/TITLE_UPDATES.md` | M | Size of the live change; halftime recovery; whether human pros can be subbed |
| **Kit and settings** | Lobby and matchmaking settings, GK kit, cross-play; kits are cosmetic | `POSITIONS_ROLES_KEEPERS_LOBBY.md` › Lobby, match and kit settings | M | Assistance and controller settings are global, out of scope |
| **League rules (VPG)** | Height caps, PlayStyle bans, human keepers, AMP ban; VPG games are Club Friendly lobbies (VOD) | `03_competitive_scene/vpg-premier-rules.md`; `CLUB_FACILITIES.md` › Answer first | M | Rulebook text; facility rules; archetype or position rules |
| **Builds** | Level 55 builds per archetype; the user's Finisher | `02_clubs_mode/level55-builds-*.md`; `02_clubs_mode/FINISHER_BUILD.md` | M | Re-pricing for the VPG PlayStyle bans (`_meta/CONFLICTS.md`) |

## 2. Acceleration type for both genders (summary)

The rules are already in `01_game_mechanics/acceleration-types.md`. This section adds only what that file doesn't say.

| Gate | Men | Women | Label |
|---|---|---|---|
| Explosive max height | 6.0 ft = **182.9 cm** | 5.4 ft = **164.6 cm** | `[GAME]` `PureExplosive_MaxHeight(_Female)` |
| Explosive Acceleration / Agility | ≥ 80 / ≥ 65 | same | `[GAME]` |
| Explosive Agility − Strength | ≥ 10 | same | `[GAME]` |
| Lengthy min height | 6.06 ft = **184.7 cm** | 5.63 ft = **171.6 cm** | `[GAME]` `PureLengthy_MinHeight(_Female)` |
| Lengthy Strength − Agility | ≥ 4 | same | `[GAME]` |
| Lengthy min Strength / min Acceleration | ≥ 65 / ≥ 40 | same | `[GAME]` `PureLengthy_MinStrength`, `_MinAcceleration` (not in the acceleration-types file) |

- **The 183 vs 182 cm conflict is a unit issue.** The asset stores height in **feet**: 6.0 ft = 182.88 cm. So the largest whole-centimetre height that passes is 182 cm, which matches the in-game check `[GAME]` + `[USER]`. The earlier "≤ 183 cm on disk" was a conversion error, not a difference between data and game `[ANALYSIS]`. Logged in `_meta/CONFLICTS.md`.
- **Pro Clubs HQ's "Lengthy at 183 cm or more" doesn't match the data** for men (184.7 cm). At 183–184 cm a man is Controlled, not Lengthy, unless the live game differs `[GAME]` vs `[COMMUNITY]`. Under the VPG CB cap (187 cm), a CB at 185–187 cm can be Lengthy.
- **Women under VPG caps:**
  - a woman is Explosive only at ≤ 164 cm;
  - she is Lengthy-capable from 172 cm, if Strength ≥ 65 and Strength − Agility ≥ 4;
  - so a woman at 172–182 cm can end up **Lengthy** where a man of the same height would be Controlled or Explosive.
  - The related session's finding fits this: a 5'9" (175 cm) woman is Controlled while a man at that height is Explosive. With Strength 4 or more above Agility, she would be Lengthy, which the user wants to avoid `[USER]` + `[ANALYSIS]`.
- **The user's Finisher** (woman, 164 cm, the archetype minimum) passes the female Explosive height gate with 0.6 cm to spare `[ANALYSIS]`.

## 3. Highest-value open questions (in-game tests)

1. **Competitive position boosts:** the same pro's in-match Finishing in an ST slot and a CM slot. A +8 difference means slot choice changes attributes.
2. **Shot-triggered perks:** does 6th Sense or First Time Finisher boost the triggering shot? Hard to test directly. Comparing the HUD perk pop-up time with ball contact on a replay is one way.
3. **Live facility catalogue:** a screenshot of each card's tiers on the club's Facilities screen. That replaces the on-disk table in `CLUB_FACILITIES.md`.
4. **Fatigue size:** sprint time over a fixed distance at 0', 60' and 85', at two Stamina values.
5. **AMPs in Friendly lobbies:** does an equipped AMP use a charge in a Club Friendly? That decides whether the VPG ban needs enforcing.

## Confidence and gaps

- **This map is an index.** It is only as good as the files it points to; each file has its own "Confidence and gaps" section.
- **Not reviewed for this map:** `06_goalkeeping` beyond the keeper-slot question, `09_training`, and per-VOD notes other than lobby, role and friendly evidence.
- **No file yet covers:**
  - Club reputation and Club Milestones in detail (fans needed per level);
  - Club Tournaments and House Rules (out of scope unless VPG uses them);
  - whether human players can be substituted in 11v11.
