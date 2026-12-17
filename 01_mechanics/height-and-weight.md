---
id: height-and-weight
title: "Height and weight: attribute changes, ranges and animation cost"
scope: fc27-clubs-11v11-competitive
topics: [height-weight, body, attributes, acceleration-types, archetypes, female-pro]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, community, user]
confidence: medium
updated: 2026-11-03
summary: >
  What height and weight do in FC 27 Clubs: the step table that moves up to nine attributes when you
  enter a match, each archetype's height and weight range, the small animation slow-down for tall
  players, and how the VPG Premier height caps (GK 192, CB 187, others 182 cm) interact with them.
related: [acceleration-types, build-rules, attributes, vpg-premier-rules, level55-builds-overview]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# Height and weight

**Answer first.**
- Height and weight move Acceleration, Sprint Speed, Agility, Balance, Jumping, Strength and the GK Diving/Handling/Reflexes attributes by 1-4 points per step away from the archetype default. Shorter and lighter = more Acceleration and Agility, less Jumping and Strength. `[GAME]` (`height_weight_impact`)
- The change applies when you enter a match; the edit screen's bought values (which PlayStyle unlocks and specializations check) do not change. `[EA]` (FC 26 deep dive) and `[USER]` (Attribute Totals ON shows height/weight; unlocks need bought values).
- Tall players animate slightly slower: about 0.6 % at 6'3", 1.4 % at 6'6". `[GAME]` (`ATTR_AnimationPlaybackTimeRatioScaleByHeight`)
- VPG Premier caps: GK 192 cm, CB 187 cm, everyone else 182 cm `[USER]`. 182 cm is also the Explosive limit for men in game `[USER]`; a woman's pro is Explosive only at 164 cm or less `[GAME]` (see `acceleration-types`).
- Finisher example (default 177 cm / 80 kg): at 164 cm / 70 kg you get Accel +6, Agility +6, Balance +2, Sprint -2, Jumping -6, Strength -6 `[GAME]`; the +6 Agility at 164 cm matched what the user saw in game `[USER]`.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): Part 2 › Height and weight; Part 4 › Part B › Weak foot, skill moves, height and weight; Part 5 › 7. Height and weight; OPTIMAL BUILDS › The 13 archetypes at a glance (ranges column). Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

### Height and weight

**In data:** `height_weight_impact` (create-a-player). Each step is 1–4 attribute points, depending on how far you move from the archetype default.

| Change | Accel | Sprint | Agility | Balance | Jumping | Strength | GK Diving | GK Handling | GK Reflexes |
|---|---|---|---|---|---|---|---|---|---|
| Taller | − | + | − | − | + | + | + | − | + |
| Shorter | + | − | + | + | − | − | − | + | − |
| Heavier | − | − | − | + | + | + | − | + | − |
| Lighter | + | + | + | − | − | − | + | − | + |

Step sizes (`height_weight_impact_range` + `height_weight_impact`, **In data**; the units are cm and kg away from the archetype default, read from the ranges, which match the archetype limits): height 1–4 cm → 1 point per attribute, 5–8 → 2, 9–12 → 3, 13–14 → 4; weight 1–8 kg → 1, 9–16 → 2, 17–20 → 3. Example for a Finisher (default 177 cm, 80 kg; range 164–190 cm, 70–90 kg): at 164 cm and 70 kg you get Accel +6, Agility +6, Balance +2, Sprint −2, Jumping −6, Strength −6. Whether live Clubs uses this on-disk table is **Not found** (the game's create screen shows the result).

Archetype height and weight ranges are in [ATTRIBUTE_COSTS.md](#weak-foot-skill-moves-height-and-weight-1).

**Height also slows animations in a match** (**In data**: `gp_actor_movement` › `ATTR_AnimationPlaybackTimeRatioScaleByHeight`, plus `...Dribbling`, `...Female` and `...DribblingFemale` versions; Competitive and Authentic are the same). The x axis runs 5.25–7, which is height in feet (**Inferred**). A ratio above 1 most likely means a longer, slower animation, since the PlayStyle "playback time" boosts that speed things up are below 1 (**Inferred**).

| Height | ≤ 5'7" (170 cm) | 5'11" (181 cm) | 6'3.6" (192 cm) | 6'8" (203 cm) | 7'0" (213 cm) |
|---|---|---|---|---|---|
| Animation time × (men, on and off the ball) | 1.000 | 1.002 | 1.007 | 1.02 | 1.05 |

- Women's curve: 1.002 at 160 cm, 1.007 at 165 cm, 1.02 at 177 cm, 1.05 at 213 cm (the dribbling version starts at 1.0).
- The cost is small until about 6'4": a 6'3" player is about 0.6 % slower, a 6'6" player about 1.4 %. It is on top of the attribute changes in the table above.

### Weak foot, skill moves, height and weight

**In data**, `cm_min_max_attributes` attributes 100–103. Heights are in cm and weights in kg.

| Archetype | Weak foot min / max (stored) | Skill moves min / max (stored) | Height default (range) | Weight default (range) |
|---|---|---|---|---|
| Shot Stopper | 0 / 1 | 1 / 3 | 188 (179–197) | 90 (80–100) |
| Sweeper Keeper | 0 / 2 | 1 / 4 | 192 (184–200) | 90 (80–100) |
| Progressor | 1 / 3 | 3 / 4 | 186 (177–195) | 85 (75–95) |
| Boss | 1 / 2 | 2 / 4 | 188 (180–196) | 90 (80–100) |
| Disruptor | 1 / 3 | 3 / 5 | 178 (168–188) | 75 (65–85) |
| Marauder | 1 / 4 | 3 / 5 | 178 (168–188) | 75 (65–85) |
| Recycler | 1 / 3 | 3 / 5 | 182 (172–192) | 75 (65–85) |
| Maestro | 1 / 4 | 3 / 5 | 175 (162–188) | 75 (65–85) |
| Creator | 1 / 4 | 3 / 5 | 175 (162–188) | 75 (65–85) |
| Spark | 2 / 4 | 3 / 5 | 175 (162–188) | 70 (60–80) |
| Magician | 2 / 4 | 3 / 5 | 175 (162–188) | 70 (60–80) |
| Finisher | 2 / 4 | 3 / 5 | 177 (164–190) | 80 (70–90) |
| Target | 1 / 4 | 2 / 5 | 186 (177–195) | 90 (80–100) |

**Notes:**

- Weak foot and skill moves are stored as small integers.
  - If weak foot is stored 0-based (0 = 1★), the Finisher's 2–4 means 3★–5★ and the Target's 1–4 means 2★–5★. Both match the community figures above.
  - Skill moves 3–5 matches the community figures as plain stars.
  - Neither reading fits every archetype, so the base is **Not found**.
- Height and weight change attributes at creation; the table of effects is in [ATTRIBUTES.md](#height-and-weight).

### Height and weight in the build rules (Part 5 › 7)


- Each archetype has its own height and weight range. A Finisher's is 164–190 cm and 70–90 kg, default 177 cm / 80 kg (**In data**, on-disk create-a-player table; whether live Clubs uses the same range is **Not found**).
- The change applies **when you enter a match**; the archetype's base values don't change (**Community**: EA FC 26). Treat it like a facility boost: it changes what you play with, not what the edit screen checks.
- Step sizes (**In data**, `height_weight_impact`): height 1–4 cm from default = 1 point, 5–8 = 2, 9–12 = 3, 13–14 = 4; weight 1–8 kg = 1, 9–16 = 2, 17–20 = 3.

| Change | Accel | Sprint | Agility | Balance | Jumping | Strength |
|---|---|---|---|---|---|---|
| Shorter | + | − | + | + | − | − |
| Lighter | + | + | + | − | − | − |

- **Finisher at 164 cm (5'5") and 70 kg (the minimum):** Accel +6, Agility +6, Balance +2, Sprint −2, Jumping −6, Strength −6.
- At 165 cm the height step is 3, not 4: Accel and Agility +5, Balance +1, Sprint −1, Jumping and Strength −5. Weight 70 or 71 kg gives the same 2-point step.
- Above 170 cm every animation gets slightly slower: ×1.002 at 181 cm, ×1.007 at 192 cm (**In data**, see [ATTRIBUTES.md](#height-and-weight)).

### Live Clubs ranges per archetype (Community: Pro Clubs HQ)


Signature PlayStyles, specializations and masteries for every archetype are in [Part 5](#1-specializations). Positions, ranges, acceleration types, and skill-move and weak-foot prices (**Community**: Pro Clubs HQ):

| Archetype | Position | Height | Weight | Starts | Skill moves | Weak foot | Page updated |
|---|---|---|---|---|---|---|---|
| Shot Stopper | Keeper | 5'10" to 6'6" (179 to 197 cm) | 176 to 220 lbs | Lengthy | 1★ to 2★ · 5 AP | 1★ to 3★ · 30 AP | 2026-10-26 |
| Sweeper Keeper | Keeper | 6'0" to 6'7" (184 to 200 cm) | 176 to 220 lbs | Lengthy | 1★ to 3★ · 15 AP | 1★ to 4★ · 48 AP | 2026-10-26 |
| Progressor | Defender | 5'10" to 6'5" (177 to 195 cm) | 165 to 209 lbs | Controlled | 2★ to 4★ · 30 AP | 3★ to 4★ · 25 AP | 2026-10-28 |
| Boss | Defender | 5'11" to 6'5" (180 to 196 cm) | 176 to 220 lbs | Lengthy | 2★ to 3★ · 10 AP | 2★ to 4★ · 55 AP | 2026-10-26 |
| Marauder | Defender | 5'6" to 6'2" (168 to 188 cm) | 143 to 187 lbs | Controlled | 2★ to 5★ · 65 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Disruptor | Midfielder | 5'6" to 6'2" (168 to 188 cm) | 143 to 187 lbs | Controlled | 2★ to 4★ · 30 AP | 3★ to 5★ · 85 AP | 2026-10-26 |
| Recycler | Midfielder | 5'8" to 6'4" (172 to 192 cm) | 143 to 187 lbs | Controlled | 2★ to 4★ · 23 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Maestro | Midfielder | 5'4" to 6'2" (162 to 188 cm) | 143 to 187 lbs | Controlled | 2★ to 5★ · 65 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Creator | Midfielder | 5'4" to 6'2" (162 to 188 cm) | 143 to 187 lbs | Controlled | 2★ to 5★ · 65 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Spark | Forward | 5'4" to 6'2" (162 to 188 cm) | 132 to 176 lbs | Controlled | 3★ to 5★ · 40 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Magician | Forward | 5'4" to 6'2" (162 to 188 cm) | 132 to 176 lbs | Controlled | 3★ to 5★ · 55 AP | 3★ to 5★ · 65 AP | 2026-10-26 |
| Finisher | Forward | 5'5" to 6'3" (164 to 190 cm) | 154 to 198 lbs | Controlled | 3★ to 5★ · 40 AP | 3★ to 5★ · 85 AP | 2026-10-26 |
| Target | Forward | 5'10" to 6'5" (177 to 195 cm) | 176 to 220 lbs | Lengthy | 2★ to 5★ · 48 AP | 2★ to 5★ · 105 AP | 2026-10-26 |

## Confidence and gaps

- **High:** the direction and step sizes of the height/weight table `[GAME]`, partly confirmed in game (Agility +6 at 164 cm) `[USER]`.
- **Medium:** that live Clubs uses the on-disk ranges. The on-disk ranges (Part B table) and Pro Clubs HQ's live ranges agree for the Finisher (164-190 cm) but the weight columns use different units (kg vs lbs) and should be re-checked per archetype in game.
- **Gap:** what jump height, aerial duels and shoulder challenges gain from height itself (beyond Jumping and Strength) is not in the data read so far.
- **Gap:** how VPG enforces the height caps (lineup check, screenshots, penalties) is not documented here; see `vpg-premier-rules`.
