---
id: in-match-attribute-modifiers
title: "Temporary and in-match attribute modifiers (perks, position boosts, injuries)"
scope: fc27-clubs-11v11-competitive
topics: [perks, attribute-boosts, competitive-position-boosts, injuries, time-wasting, attributes]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, analysis]
confidence: low
updated: 2026-11-03
summary: >
  Systems that change attributes during a match: Clubs perks (+5 to three attributes for 3-6 s), GK
  PlayStyle context boosts, the Competitive position boost sets, injuries, time-wasting and other
  hooks found in the data. Most are In data with unknown activation in Clubs.
related: [attributes, in-match-value-and-specialization-rule, playstyles]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# Temporary and in-match attribute modifiers

**Answer first.**
- Clubs **perks** each give +5 to three attributes for 3-6 seconds with a 10-25 s cooldown `[GAME]` (`Perks/perks_player`, 65 perks). For a striker, +5 Finishing at 85 cuts general shot error by about 5 % `[ANALYSIS]`.
- **Competitive position boosts** exist in the data (attackers +8 to Finishing, Volleys, Long Shots, Shot Power, Positioning, Dribbling, Ball Control, Acceleration, Sprint; +6 Agility, Balance, Reactions) `[GAME]` (`PreMatch/pm_attributeboosts`), but whether and when Clubs applies them is unknown.
- Injury, time-wasting and trajectory-reading hooks exist; whether they run in Clubs is unknown.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): Part 2 › Temporary attribute boosts in a match; Part 2 › Other systems that change attributes in a match. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

## Temporary attribute boosts in a match

- **Clubs perks** (`Perks/perks_player`, 65 perks): each gives **+5** to three attributes for 3–6 seconds (`DurationTimeSec`; most are 4–5), with a 10–25 second cooldown (`CooldownTimeSec`; most are 15 or 20). Their higher-tier value arrays are all 0. Finishing perks:

  | Perk | Boosts | Duration / cooldown |
  |---|---|---|
  | pressandshoot | Finishing, Composure, Curve | 6 / 20 |
  | boxcrash | Finishing, Composure, Volleys | 5 / 20 |
  | engineboxcrash | Finishing, Shot Power, Reactions | 5 / 20 |
  | firsttimer | Composure, Shot Power, Balance | 3 / 15 |

  The rest are in the squad DB `perks` table. +5 at 85 Finishing cuts the general error from ×0.700 to ×0.667, about 5 %.
- **GK PlayStyle context boosts** (`gp_contextbaseattribmodifiers`): see [PLAYSTYLES.md](#gk-boosts).
- **Competitive position boosts** (`PreMatch/pm_attributeboosts`):
  - attackers get +8 to Finishing, Volleys, Long Shots, Shot Power, Positioning, Dribbling, Ball Control, Acceleration and Sprint, and +6 to Agility, Balance and Reactions;
  - midfielder, defender and keeper sets also exist.

  When the game applies these is **Not found**. They're the best match for EA's line that Competitive attributes "are adjusted based on player position". Unconfirmed for Clubs.

## Other systems that change attributes in a match

All **In data**; whether each runs in Clubs is **Not found**.

- **Injuries** (`gp_player_injury`): `Injury_PlayerAttributesMaximumReductionRate` 0.7 (an injured player loses attributes, either down to 70 % or by up to 70 %; which is **Not found**). Injury chance rises with fatigue, ×1.00 for the first half and up to ×1.15 (`ATTR_InjuryProbabilityModifierByFatigue` [1, 1, 1, 1, 1, 1.01, 1.02, 1.04, 1.08, 1.12, 1.15]), and with the contact angle, ×1.2 at the two ends and ×0.3 in the middle (`...ByAngle`).
- **Time-wasting** (`gp_playerbehavior_timewasting`): `TimewastingModifyAttributesEnabled` True. From time-wasting level 1.4 the time-wasting team's attributes are scaled by a spline from 1 (at 10.8) to 0 (at 34.9), and the defending team's from 1 (at 13) to 10 (at 35). The x unit is unknown, and which attributes are scaled is **Not found**.
- **Reading the ball's flight** (`gp_playerbehavior_readingtrajectory` › `readingTimeWeightByAttribute`, attribute unnamed): 0 below 50, 0.5 at 50, 0.75 at 75, 1 from 90.
- **Pre-match conversion** (`pm_playerattribute` › `ATTR_GeneralConvertTbl`): a straight 21-step table, 0 to 1 in steps of 0.05 (one per 5 rating points). It converts ratings linearly with no bonus anywhere.
- **CPU keeper difficulty** (`gp_goalkeeper_cpu_difficulty` › `GK_Customization_Attribute_Additional_Value`): −0.2 to +0.2 by a 0–1 setting. AI keepers only (**Inferred**).
- **Hooks that do nothing in this build** (flat 1): `SHOT_ErrorScalarLevelVsAttribute` (all 10 shooting assets), `AttributeEffectByShotSpeed` (finesse), `dribblerReactionModiferByPlayerAttribute`.

The full list of attribute-driven fields not covered here is in [research/rea/evidence/12_attribute_field_coverage_audit.txt](#appendix-b--212-attribute-input-fields-the-notes-didnt-name-coverage-audit-lists) (another session's name-only audit, 2026-11-01). Most of the rest are AI-only positioning and CPU decision fields.

## Confidence and gaps

- **Low overall:** the numbers are `[GAME]`, but activation in live Clubs 11v11 is unconfirmed for the position boosts, injuries and time-wasting.
- The **CPU keeper difficulty** line applies to AI keepers only; VPG keepers are always human `[USER]`, so it is out of scope for VPG.
- **Gap:** an in-game test (same shot with and without a perk active) would settle whether perks matter for finishing.
