---
id: attribute-costs
title: "FC 27 attribute costs: every attribute x level x archetype"
scope: fc27-clubs-11v11-competitive
topics: [attribute-costs, skill-points, ap, archetypes, tiers, caps, weak-foot, skill-moves, specializations]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [community, ea-official, game-files]
confidence: medium
updated: 2026-11-03
summary: >
  Clubs AP prices: the live system (Pro Clubs HQ, after EA's 22 Oct 2026 re-pricing) with tiers,
  starts and caps for every attribute x archetype, and the different, non-live cost system in the
  installed files. Answers 'what does it cost to raise X to Y on archetype Z'. The 1,419 AP budget
  at level 55 was later confirmed in game.
related: [build-rules, attributes, level55-builds-overview]
ingested_from: "WR/ATTRIBUTE_COSTS.md"
label_scheme: legacy (In data / Inferred / Community / In game / Not found); see _meta/GLOSSARY.md
---

# FC 27 attribute costs: every attribute × level × archetype

For **11v11 Pro Clubs** (FC 27 "Clubs", part of The Grounds), as of 2026-11-01.

Companion files: [ATTRIBUTES.md](ATTRIBUTES.md) (what each point does), [PLAYSTYLES.md](PLAYSTYLES.md), [SHOOTING.md](SHOOTING.md).

## Read this first: two different cost systems

1. **Live Clubs costs are not in the installed game files.**
   - The installed squad DB has a complete cost system (tables `cm_attribute_upgrade_cost`, `cm_attr_upgrade_cost_curve_map`, `cm_min_max_attributes`, `cm_level_curve_progress`). `cm_` is the DB's prefix for career-mode tables.
   - It does **not** match live Clubs. Its specialization criteria, starting values, caps, costs and AP budget all differ from what EA and players report after the 22 October 2026 re-pricing. Example: the DB says Finisher specialization 34 needs Composure 92, Finishing 90 and Volleys 90; live Clubs (per Pro Clubs HQ) has Finisher+ needing Ball Control 90, Composure 92 and Reactions 90.
   - So live Clubs most likely gets its costs from EA's servers.
2. **Part A** below is live Clubs, from community data (**Community**, labelled). **Part B** is the in-data system from the game files (**In data**), kept complete because you asked for the game files first.

**Sources for Part A:**

- **EA (official)**, [The Grounds Developer Archetypes Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update), 19 Oct 2026. It says which attributes got cheaper or dearer per archetype, but gives **no numbers**.
- **Pro Clubs HQ** archetype pages (e.g. [Finisher](https://proclubshq.com/blog/pro-clubs-finisher-stats/), [Spark](https://proclubshq.com/blog/pro-clubs-spark-stats/)), updated 22–28 Oct 2026. The site says its prices are "the retail game's" but doesn't say how they were collected.
  - I checked that its per-point table reproduces its own totals: Finisher Reactions 75 → 90 = 65 AP, Accel 75 → 90 = 177, Disruptor Finishing 50 → 90 = 271, Progressor Stand Tackle 75 → 92 = 217. All match.
  - I can't check it against the game.

---

## Part A. Live Clubs (Community: Pro Clubs HQ, after the 22 Oct 2026 re-pricing)

### How it works

- Every attribute of every archetype is in one of **four price tiers**. I call them **A** (cheapest) to **D** (most expensive); the site's own labels vary.
- The cost of a point depends on the tier and **the value you are raising it to**. Raising 75 → 76 costs the "75–79" price.
- **Each attribute has its own cap per archetype.** For example, a Finisher can't take Standing Tackle past 75.
- **Budget:** Pro Clubs HQ says 1,419 AP at level 55, the cap. Other guides conflict: [Dexerto](https://www.dexerto.com/wikis/ea-fc-27/how-to-level-up-archetypes/) says max level 75, and another guide says level 40 with 962 AP. EA's post confirms only that your level and total AP stayed the same through the reset.

### Cost of one point, by tier and target value

| Raising to | A (cheapest) | B | C | D (most expensive) |
|---|---|---|---|---|
| up to 60 | 1 | 1 | 1 | 2 |
| 61–63 | 1 | 1 | 2 | 3 |
| 64–66 | 1 | 2 | 3 | 4 |
| 67–69 | 1 | 2 | 3 | 5 |
| 70–74 | 2 | 3 | 4 | 6 |
| 75–79 | 3 | 4 | 6 | 8 |
| 80–84 | 3 | 5 | 7 | 10 |
| 85–89 | 6 | 8 | 11 | 15 |
| 90–92 | 8 | 11 | 15 | 20 |
| 93–94 | 10 | 15 | 20 | 25 |
| 95 | 15 | 20 | 25 | 30 |
| 96 | 20 | 25 | 30 | 35 |
| 97 | 25 | 30 | 35 | 40 |
| 98 | 30 | 35 | 40 | 45 |
| 99 | 35 | 40 | 45 | 50 |

**Notes:**

- Below 70, all tiers are cheap (1–5 per point).
- From 85, prices jump: a D-tier point at 85–89 costs 15, and 95–99 costs 30–50 per point.
- The last 5 points (95 → 99) cost 110 (A) to 170 (D), more than taking a C-tier attribute from 75 to 90 (129).

### Cumulative cost between common values

| From → to | A | B | C | D |
|---|---|---|---|---|
| 40 → 50 | 10 | 10 | 10 | 20 |
| 50 → 60 | 10 | 10 | 10 | 20 |
| 60 → 70 | 11 | 18 | 28 | 42 |
| 65 → 75 | 17 | 27 | 38 | 57 |
| 70 → 75 | 11 | 16 | 22 | 32 |
| 70 → 80 | 26 | 37 | 53 | 74 |
| 75 → 80 | 15 | 21 | 31 | 42 |
| 75 → 85 | 33 | 49 | 70 | 97 |
| 75 → 90 | 65 | 92 | 129 | 177 |
| 80 → 85 | 18 | 28 | 39 | 55 |
| 80 → 90 | 50 | 71 | 98 | 135 |
| 85 → 90 | 32 | 43 | 59 | 80 |
| 90 → 95 | 51 | 72 | 95 | 120 |
| 90 → 99 | 161 | 202 | 245 | 290 |
| 95 → 99 | 110 | 130 | 150 | 170 |
| 50 → 99 | 258 | 338 | 434 | 561 |
| 60 → 99 | 248 | 328 | 424 | 541 |
| 70 → 99 | 237 | 310 | 396 | 499 |
| 75 → 99 | 226 | 294 | 374 | 467 |

Compare this with what the points do ([ATTRIBUTES.md](ATTRIBUTES.md)). Most shooting curves are linear above 40, so each point between 90 and 99 does the same as a point between 70 and 80 but costs 3–8× more. The exceptions where high values pay are:

- Sprint Speed 80–95;
- Shot Power 91–99 for power shots;
- Composure 80–90 for penalties;
- the incoming-ball jump at 90 → 91.

### Tier, starting value and cap for every attribute × archetype

Format: `tier start/cap`. Cap is blank where the source didn't give one. "–" means the archetype doesn't have that attribute (outfield players have no GK attributes).

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Marauder | Disruptor | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | C 75/92 | D 75/92 | D 70/92 | D 70/90 | D 75/95 | C 75 | D 70/90 | D 70 | D 70/92 | D 75 | C 75 | D 75 | D 70/90 |
| Sprint Speed | D 55/85 | D 65/88 | D 72/92 | D 70/90 | C 75/95 | D 70 | D 70/90 | D 65 | D 65/92 | C 75 | D 70 | D 70 | D 65/92 |
| Agility | D 50/90 | D 65/90 | D 70/92 | D 65/90 | D 70/95 | D 68 | D 68/92 | C 75 | D 72/99 | C 75 | D 72 | D 72 | D 70/92 |
| Balance | C 65/90 | C 70/90 | C 70/92 | C 75/90 | C 65/92 | C 75 | C 75/92 | C 70 | C 65/96 | C 75 | C 75 | C 75 | B 75/92 |
| Jumping | B 65/96 | B 75/99 | B 75/99 | A 75/99 | B 60/92 | B 65 | B 65/90 | B 60 | B 60/90 | B 55/85 | B 60/85 | B 65 | A 75/96 |
| Stamina | B 65/90 | B 75/92 | B 65/92 | B 70/92 | A 75/96 | A 75 | B 72/96 | B 65 | B 65/92 | B 65 | B 65 | B 65 | B 60/92 |
| Strength | C 65/96 | C 70/96 | C 70/96 | B 75/99 | C 60/92 | C 75 | B 72/96 | C 65 | C 65/92 | C 65 | C 65 | C 70 | B 75/99 |
| Reactions | A 75/96 | B 75/96 | B 65/99 | B 60/99 | B 70/99 | B 70 | B 65/99 | A 65 | B 75/99 | B 75 | B 75 | A 75 | B 75/99 |
| Aggression | B 65/92 | B 75/96 | B 65/96 | A 75/99 | B 72/96 | A 70 | B 75/96 | B 65 | B 55/92 | B 50 | B 55 | B 65 | B 65/92 |
| Composure | C 55/90 | C 75/92 | B 75/96 | C 65/92 | C 65/92 | C 70 | C 72/99 | C 75 | C 72/96 | C 72 | C 72 | B 75 | C 72/96 |
| Interceptions | D 65/90 | D 75/96 | D 75/96 | D 75/96 | D 70/96 | D 75 | C 75/99 | D 75 | D 55/85 | D 55/85 | D 50/82 | D 60/85 | D 50/82 |
| Att. Position | B 50/85 | B 50/85 | B 70/90 | B 75/90 | B 65/92 | B 70 | B 70/90 | B 80 | B 80/99 | B 80 | B 80 | B 80 | B 80/96 |
| Vision | C 65/92 | B 75/99 | C 75/92 | C 55/90 | C 60/92 | C 65 | C 75/96 | C 75 | B 75/99 | B 75 | C 75 | C 65 | C 65/92 |
| Ball Control | C 65/85 | B 65/90 | B 70/96 | C 65/92 | C 70/96 | C 65 | C 65/96 | B 75 | C 75/96 | C 75 | B 75 | C 75 | C 70/92 |
| Crossing | C 40/82 | C 40/85 | C 50/92 | C 45/90 | B 75/99 | C 65 | C 65/92 | C 75 | C 75/96 | C 75 | C 65 | C 55 | C 50/90 |
| Dribbling | D 45/75 | D 65/85 | D 65/92 | D 60/88 | D 70/92 | D 65 | D 65/92 | D 65/96 | C 75/96 | C 75 | D 75 | D 70 | D 70/92 |
| Finishing | D 40/75 | D 40/75 | D 50/85 | D 45/82 | D 55/90 | D 50 | D 55/90 | D 65 | D 65/96 | D 65 | D 75 | C 75 | D 72/96 |
| FK Acc. | B 40/75 | B 40/75 | B 45/90 | B 50/90 | B 60/95 | B 50 | B 50/99 | B 75 | B 75/99 | B 65 | B 65 | B 65 | B 65/99 |
| Heading Acc. | C 40/75 | C 65/90 | C 75/96 | B 75/99 | C 65/90 | C 65 | C 60/90 | C 50/85 | C 50/85 | C 50/85 | C 65/85 | C 75 | B 75/99 |
| Long Pass | C 65/90 | B 75/96 | B 75/96 | C 65/90 | C 65/92 | C 70 | C 75/96 | B 75 | C 75/96 | C 65 | C 50 | C 50 | C 50/92 |
| Short Pass | C 65/92 | D 50/92 | D 75/96 | D 65/92 | D 65/92 | D 75 | C 70/96 | D 75 | D 75/96 | D 75 | C 75 | D 70 | D 75/96 |
| Def. Aware | C 40/75 | C 40/75 | B 75/99 | C 75/96 | C 70/96 | C 70 | B 75/99 | C 65 | C 50/85 | C 50/85 | C 45/82 | C 55/85 | C 50/82 |
| Shot Power | C 50/75 | C 50/75 | C 65/92 | C 70/96 | C 65/92 | C 70 | C 70/96 | C 70 | C 72/96 | C 65 | C 70 | C 75 | C 75/99 |
| Long Shots | C 40/60 | C 45/60 | C 50/85 | C 60/85 | C 60/90 | C 65/85 | C 65/96 | C 70 | B 72/99 | C 65 | C 65 | C 60 | C 65/96 |
| Stand Tackle | D 40/75 | D 50/85 | D 75/99 | D 75/96 | D 70/96 | C 70 | D 75/96 | D 72 | D 65/90 | D 55/80 | D 40/75 | D 50/75 | D 45/75 |
| Slide Tackle | C 50/70 | C 65/90 | C 75/96 | C 75/99 | B 75/96 | C 75 | C 75/92 | C 50 | C 50/90 | C 45/75 | C 40/75 | C 40/75 | C 40/75 |
| Volleys | B 40/60 | B 40/60 | B 50/75 | B 60/80 | B 65/96 | B 65 | B 65/90 | B 65 | B 72/96 | B 72 | B 72 | A 75 | B 72/96 |
| Curve | B 40/75 | B 40/75 | B 50/85 | B 50/75 | B 75/96 | B 65 | B 65/90 | B 70 | A 75/99 | B 75 | A 75 | B 70 | B 55/90 |
| Penalties | B 40/70 | B 55/80 | B 65/92 | B 65/92 | B 65/96 | B 65 | B 65/92 | B 70 | B 75/99 | B 75 | B 75 | B 75 | B 75/99 |
| GK Diving | C 75/99 | C 75/99 | – | – | – | – | – | – | – | – | – | – | – |
| GK Handling | C 75/99 | D 65/99 | – | – | – | – | – | – | – | – | – | – | – |
| GK Kicking | D 65/99 | C 75/99 | – | – | – | – | – | – | – | – | – | – | – |
| GK Reflexes | C 75/99 | D 75/99 | – | – | – | – | – | – | – | – | – | – | – |
| GK Pos. | D 75/99 | C 75/99 | – | – | – | – | – | – | – | – | – | – | – |

**Tier counts and lists:**

| Archetype | A | B | C | D |
|---|---|---|---|---|
| Shot Stopper | Reactions | Jumping, Aggression, Stamina, Att. Position, Curve, FK Acc., Penalties, Volleys | GK Diving, GK Handling, GK Reflexes, Strength, Short Pass, Vision, Composure, Balance, Long Pass, Acceleration, Crossing, Ball Control, Def. Aware, Heading Acc., Shot Power, Slide Tackle, Long Shots | GK Kicking, GK Pos., Agility, Interceptions, Sprint Speed, Finishing, Stand Tackle, Dribbling |
| Sweeper Keeper | – | Aggression, Long Pass, Reactions, Jumping, Vision, Ball Control, Stamina, Att. Position, Penalties, Curve, FK Acc., Volleys | GK Diving, GK Kicking, GK Pos., Strength, Heading Acc., Slide Tackle, Composure, Balance, Crossing, Def. Aware, Shot Power, Long Shots | GK Handling, GK Reflexes, Interceptions, Short Pass, Agility, Acceleration, Sprint Speed, Stand Tackle, Dribbling, Finishing |
| Progressor | – | Reactions, Def. Aware, Jumping, Aggression, Ball Control, Composure, Long Pass, FK Acc., Penalties, Stamina, Att. Position, Curve, Volleys | Strength, Heading Acc., Slide Tackle, Crossing, Shot Power, Balance, Vision, Long Shots | Stand Tackle, Interceptions, Short Pass, Dribbling, Acceleration, Agility, Sprint Speed, Finishing |
| Boss | Aggression, Jumping | Reactions, Heading Acc., Strength, Penalties, FK Acc., Stamina, Att. Position, Volleys, Curve | Slide Tackle, Shot Power, Def. Aware, Ball Control, Composure, Crossing, Vision, Long Pass, Balance, Long Shots | Interceptions, Stand Tackle, Short Pass, Agility, Dribbling, Acceleration, Sprint Speed, Finishing |
| Marauder | Stamina | Reactions, Crossing, Penalties, Volleys, Aggression, FK Acc., Curve, Slide Tackle, Jumping, Att. Position | Ball Control, Def. Aware, Sprint Speed, Strength, Vision, Balance, Composure, Long Pass, Shot Power, Long Shots, Heading Acc. | Interceptions, Stand Tackle, Agility, Acceleration, Short Pass, Finishing, Dribbling |
| Disruptor | Stamina, Aggression | Att. Position, Reactions, Curve, Jumping, Penalties, Volleys, FK Acc. | Long Shots, Acceleration, Balance, Slide Tackle, Strength, Composure, Def. Aware, Long Pass, Shot Power, Stand Tackle, Ball Control, Crossing, Heading Acc., Vision | Interceptions, Short Pass, Sprint Speed, Agility, Dribbling, Finishing |
| Recycler | – | FK Acc., Reactions, Def. Aware, Stamina, Strength, Aggression, Penalties, Curve, Jumping, Volleys, Att. Position | Composure, Interceptions, Ball Control, Long Shots, Short Pass, Shot Power, Long Pass, Vision, Crossing, Heading Acc., Balance, Slide Tackle | Stand Tackle, Dribbling, Finishing, Agility, Acceleration, Sprint Speed |
| Maestro | Reactions | Att. Position, Ball Control, FK Acc., Long Pass, Curve, Penalties, Aggression, Stamina, Volleys, Jumping | Agility, Composure, Crossing, Vision, Heading Acc., Balance, Long Shots, Shot Power, Def. Aware, Strength, Slide Tackle | Interceptions, Short Pass, Stand Tackle, Acceleration, Dribbling, Finishing, Sprint Speed |
| Creator | Curve | Long Shots, FK Acc., Penalties, Reactions, Vision, Att. Position, Volleys, Aggression, Stamina, Jumping | Balance, Composure, Shot Power, Ball Control, Crossing, Dribbling, Long Pass, Strength, Slide Tackle, Def. Aware, Heading Acc. | Agility, Finishing, Short Pass, Sprint Speed, Acceleration, Stand Tackle, Interceptions |
| Spark | – | Att. Position, Jumping, Curve, Penalties, Reactions, Vision, Volleys, FK Acc., Stamina, Aggression | Slide Tackle, Agility, Balance, Ball Control, Crossing, Dribbling, Sprint Speed, Def. Aware, Heading Acc., Composure, Long Pass, Long Shots, Shot Power, Strength | Stand Tackle, Acceleration, Short Pass, Interceptions, Finishing |
| Magician | Curve | Att. Position, Jumping, Ball Control, Penalties, Reactions, Volleys, FK Acc., Stamina, Aggression | Slide Tackle, Heading Acc., Def. Aware, Acceleration, Balance, Short Pass, Vision, Composure, Shot Power, Crossing, Long Shots, Strength, Long Pass | Stand Tackle, Interceptions, Dribbling, Finishing, Agility, Sprint Speed |
| Finisher | Reactions, Volleys | Att. Position, Composure, Penalties, Curve, Aggression, FK Acc., Jumping, Stamina | Slide Tackle, Def. Aware, Balance, Ball Control, Finishing, Heading Acc., Shot Power, Strength, Vision, Long Shots, Crossing, Long Pass | Stand Tackle, Interceptions, Acceleration, Agility, Dribbling, Short Pass, Sprint Speed |
| Target | Jumping | FK Acc., Heading Acc., Penalties, Reactions, Strength, Volleys, Att. Position, Stamina, Aggression, Curve, Balance | Shot Power, Long Shots, Composure, Long Pass, Vision, Crossing, Ball Control, Def. Aware, Slide Tackle | Finishing, Short Pass, Sprint Speed, Agility, Dribbling, Acceleration, Interceptions, Stand Tackle |

### Cost from the starting value to 90 (or to the cap, if the cap is below 90)

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Marauder | Disruptor | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | 129 | 177 | 209 | 209 | 177 | 129 | 209 | 209 | 209 | 177 | 129 | 177 | 209 |
| Sprint Speed | 181 (→85) | 199 (→88) | 197 | 209 | 129 | 209 | 209 | 234 | 234 | 129 | 209 | 209 | 234 |
| Agility | 271 | 234 | 209 | 234 | 209 | 220 | 220 | 129 | 197 | 129 | 197 | 197 | 209 |
| Balance | 167 | 151 | 151 | 129 | 167 | 129 | 129 | 151 | 167 | 129 | 129 | 129 | 92 |
| Jumping | 119 | 92 | 92 | 65 | 126 | 119 | 119 | 126 | 126 | 88 (→85) | 83 (→85) | 119 | 65 |
| Stamina | 119 | 92 | 119 | 108 | 65 | 65 | 102 | 119 | 119 | 119 | 119 | 119 | 126 |
| Strength | 167 | 151 | 151 | 92 | 179 | 129 | 102 | 167 | 167 | 167 | 167 | 151 | 92 |
| Reactions | 65 | 92 | 119 | 126 | 108 | 108 | 119 | 82 | 92 | 92 | 92 | 65 | 92 |
| Aggression | 119 | 92 | 119 | 65 | 102 | 76 | 92 | 119 | 131 | 136 | 131 | 119 | 119 |
| Composure | 184 | 129 | 92 | 167 | 167 | 151 | 143 | 129 | 143 | 143 | 143 | 92 | 143 |
| Interceptions | 234 | 177 | 177 | 177 | 209 | 177 | 129 | 177 | 181 (→85) | 181 (→85) | 156 (→82) | 171 (→85) | 156 (→82) |
| Att. Position | 93 (→85) | 93 (→85) | 108 | 92 | 119 | 108 | 108 | 71 | 71 | 71 | 71 | 71 | 71 |
| Vision | 167 | 92 | 129 | 184 | 179 | 167 | 129 | 129 | 92 | 92 | 129 | 167 | 167 |
| Ball Control | 108 (→85) | 119 | 108 | 167 | 151 | 167 | 167 | 92 | 129 | 129 | 92 | 129 | 151 |
| Crossing | 115 (→82) | 140 (→85) | 189 | 194 | 92 | 167 | 167 | 129 | 129 | 129 | 167 | 184 | 189 |
| Dribbling | 104 (→75) | 154 (→85) | 234 | 216 (→88) | 209 | 234 | 234 | 234 | 129 | 129 | 177 | 209 | 209 |
| Finishing | 114 (→75) | 114 (→75) | 191 (→85) | 166 (→82) | 261 | 271 | 261 | 234 | 234 | 234 | 177 | 129 | 197 |
| FK Acc. | 54 (→75) | 54 (→75) | 141 | 136 | 126 | 136 | 136 | 92 | 92 | 119 | 119 | 119 | 119 |
| Heading Acc. | 70 (→75) | 167 | 129 | 92 | 167 | 167 | 179 | 130 (→85) | 130 (→85) | 130 (→85) | 108 (→85) | 129 | 92 |
| Long Pass | 167 | 92 | 92 | 167 | 167 | 151 | 129 | 92 | 129 | 167 | 189 | 189 | 189 |
| Short Pass | 167 | 271 | 177 | 234 | 234 | 177 | 151 | 177 | 177 | 177 | 129 | 209 | 177 |
| Def. Aware | 70 (→75) | 70 (→75) | 92 | 129 | 151 | 151 | 92 | 167 | 130 (→85) | 130 (→85) | 110 (→82) | 125 (→85) | 105 (→82) |
| Shot Power | 60 (→75) | 60 (→75) | 167 | 151 | 167 | 151 | 151 | 151 | 143 | 167 | 151 | 129 | 129 |
| Long Shots | 20 (→60) | 15 (→60) | 130 (→85) | 120 (→85) | 179 | 108 (→85) | 167 | 151 | 102 | 167 | 167 | 179 | 167 |
| Stand Tackle | 114 (→75) | 191 (→85) | 177 | 177 | 209 | 151 | 177 | 197 | 234 | 126 (→80) | 114 (→75) | 94 (→75) | 104 (→75) |
| Slide Tackle | 38 (→70) | 167 | 129 | 129 | 92 | 129 | 129 | 189 | 189 | 65 (→75) | 70 (→75) | 70 (→75) | 70 (→75) |
| Volleys | 20 (→60) | 20 (→60) | 44 (→75) | 55 (→80) | 119 | 119 | 119 | 119 | 102 | 102 | 102 | 65 | 102 |
| Curve | 54 (→75) | 54 (→75) | 93 (→85) | 44 (→75) | 92 | 119 | 119 | 108 | 65 | 92 | 65 | 108 | 131 |
| Penalties | 38 (→70) | 60 (→80) | 119 | 119 | 119 | 119 | 119 | 108 | 92 | 92 | 92 | 92 | 92 |
| GK Diving | 129 | 129 | – | – | – | – | – | – | – | – | – | – | – |
| GK Handling | 129 | 234 | – | – | – | – | – | – | – | – | – | – | – |
| GK Kicking | 234 | 129 | – | – | – | – | – | – | – | – | – | – | – |
| GK Reflexes | 129 | 177 | – | – | – | – | – | – | – | – | – | – | – |
| GK Pos. | 177 | 129 | – | – | – | – | – | – | – | – | – | – | – |

### Cost from the starting value to the cap

"?" = cap not given by the source.

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Marauder | Disruptor | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | 159 (→92) | 217 (→92) | 249 (→92) | 209 (→90) | 297 (→95) | ? | 209 (→90) | ? | 249 (→92) | ? | ? | ? | 209 (→90) |
| Sprint Speed | 181 (→85) | 199 (→88) | 237 (→92) | 209 (→90) | 224 (→95) | ? | 209 (→90) | ? | 274 (→92) | ? | ? | ? | 274 (→92) |
| Agility | 271 (→90) | 234 (→90) | 249 (→92) | 234 (→90) | 329 (→95) | ? | 260 (→92) | ? | 487 (→99) | ? | ? | ? | 249 (→92) |
| Balance | 167 (→90) | 151 (→90) | 181 (→92) | 129 (→90) | 197 (→92) | ? | 159 (→92) | ? | 292 (→96) | ? | ? | ? | 114 (→92) |
| Jumping | 216 (→96) | 294 (→99) | 294 (→99) | 226 (→99) | 148 (→92) | ? | 119 (→90) | ? | 126 (→90) | 88 (→85) | 83 (→85) | ? | 136 (→96) |
| Stamina | 119 (→90) | 114 (→92) | 141 (→92) | 130 (→92) | 136 (→96) | ? | 199 (→96) | ? | 141 (→92) | ? | ? | ? | 148 (→92) |
| Strength | 292 (→96) | 276 (→96) | 276 (→96) | 294 (→99) | 209 (→92) | ? | 199 (→96) | ? | 197 (→92) | ? | ? | ? | 294 (→99) |
| Reactions | 136 (→96) | 189 (→96) | 321 (→99) | 328 (→99) | 310 (→99) | ? | 321 (→99) | ? | 294 (→99) | ? | ? | ? | 294 (→99) |
| Aggression | 141 (→92) | 189 (→96) | 216 (→96) | 226 (→99) | 199 (→96) | ? | 189 (→96) | ? | 153 (→92) | ? | ? | ? | 141 (→92) |
| Composure | 184 (→90) | 159 (→92) | 189 (→96) | 197 (→92) | 197 (→92) | ? | 388 (→99) | ? | 268 (→96) | ? | ? | ? | 268 (→96) |
| Interceptions | 234 (→90) | 332 (→96) | 332 (→96) | 332 (→96) | 364 (→96) | ? | 374 (→99) | ? | 181 (→85) | 181 (→85) | 156 (→82) | 171 (→85) | 156 (→82) |
| Att. Position | 93 (→85) | 93 (→85) | 108 (→90) | 92 (→90) | 141 (→92) | ? | 108 (→90) | ? | 273 (→99) | ? | ? | ? | 168 (→96) |
| Vision | 197 (→92) | 294 (→99) | 159 (→92) | 184 (→90) | 209 (→92) | ? | 254 (→96) | ? | 294 (→99) | ? | ? | ? | 197 (→92) |
| Ball Control | 108 (→85) | 119 (→90) | 205 (→96) | 197 (→92) | 276 (→96) | ? | 292 (→96) | ? | 254 (→96) | ? | ? | ? | 181 (→92) |
| Crossing | 115 (→82) | 140 (→85) | 219 (→92) | 194 (→90) | 294 (→99) | ? | 197 (→92) | ? | 254 (→96) | ? | ? | ? | 189 (→90) |
| Dribbling | 104 (→75) | 154 (→85) | 274 (→92) | 216 (→88) | 249 (→92) | ? | 274 (→92) | 389 (→96) | 254 (→96) | ? | ? | ? | 249 (→92) |
| Finishing | 114 (→75) | 114 (→75) | 191 (→85) | 166 (→82) | 261 (→90) | ? | 261 (→90) | ? | 389 (→96) | ? | ? | ? | 352 (→96) |
| FK Acc. | 54 (→75) | 54 (→75) | 141 (→90) | 136 (→90) | 198 (→95) | ? | 338 (→99) | ? | 294 (→99) | ? | ? | ? | 321 (→99) |
| Heading Acc. | 70 (→75) | 167 (→90) | 254 (→96) | 294 (→99) | 167 (→90) | ? | 179 (→90) | 130 (→85) | 130 (→85) | 130 (→85) | 108 (→85) | ? | 294 (→99) |
| Long Pass | 167 (→90) | 189 (→96) | 189 (→96) | 167 (→90) | 197 (→92) | ? | 254 (→96) | ? | 254 (→96) | ? | ? | ? | 219 (→92) |
| Short Pass | 197 (→92) | 311 (→92) | 332 (→96) | 274 (→92) | 274 (→92) | ? | 276 (→96) | ? | 332 (→96) | ? | ? | ? | 332 (→96) |
| Def. Aware | 70 (→75) | 70 (→75) | 294 (→99) | 254 (→96) | 276 (→96) | ? | 294 (→99) | ? | 130 (→85) | 130 (→85) | 110 (→82) | 125 (→85) | 105 (→82) |
| Shot Power | 60 (→75) | 60 (→75) | 197 (→92) | 276 (→96) | 197 (→92) | ? | 276 (→96) | ? | 268 (→96) | ? | ? | ? | 374 (→99) |
| Long Shots | 20 (→60) | 15 (→60) | 130 (→85) | 120 (→85) | 179 (→90) | 108 (→85) | 292 (→96) | ? | 304 (→99) | ? | ? | ? | 292 (→96) |
| Stand Tackle | 114 (→75) | 191 (→85) | 467 (→99) | 332 (→96) | 364 (→96) | ? | 332 (→96) | ? | 234 (→90) | 126 (→80) | 114 (→75) | 94 (→75) | 104 (→75) |
| Slide Tackle | 38 (→70) | 167 (→90) | 254 (→96) | 374 (→99) | 189 (→96) | ? | 159 (→92) | ? | 189 (→90) | 65 (→75) | 70 (→75) | 70 (→75) | 70 (→75) |
| Volleys | 20 (→60) | 20 (→60) | 44 (→75) | 55 (→80) | 216 (→96) | ? | 119 (→90) | ? | 199 (→96) | ? | ? | ? | 199 (→96) |
| Curve | 54 (→75) | 54 (→75) | 93 (→85) | 44 (→75) | 189 (→96) | ? | 119 (→90) | ? | 226 (→99) | ? | ? | ? | 131 (→90) |
| Penalties | 38 (→70) | 60 (→80) | 141 (→92) | 141 (→92) | 216 (→96) | ? | 141 (→92) | ? | 294 (→99) | ? | ? | ? | 294 (→99) |
| GK Diving | 374 (→99) | 374 (→99) | – | – | – | – | – | – | – | – | – | – | – |
| GK Handling | 374 (→99) | 524 (→99) | – | – | – | – | – | – | – | – | – | – | – |
| GK Kicking | 524 (→99) | 374 (→99) | – | – | – | – | – | – | – | – | – | – | – |
| GK Reflexes | 374 (→99) | 467 (→99) | – | – | – | – | – | – | – | – | – | – | – |
| GK Pos. | 467 (→99) | 374 (→99) | – | – | – | – | – | – | – | – | – | – | – |

### Weak foot and skill moves (Community, Pro Clubs HQ)

| Archetype | Skill moves | Weak foot |
|---|---|---|
| Shot Stopper | 1★ → 2★, 5 AP | 1★ → 3★, 30 AP |
| Sweeper Keeper | 1★ → 3★, 15 AP | 1★ → 4★, 48 AP |
| Progressor | 2★ → 4★, 30 AP | 3★ → 4★, 25 AP |
| Boss | 2★ → 3★, 10 AP | 2★ → 4★, 55 AP |
| Marauder | 2★ → 5★ (cost not given) | 3★ → 5★ (cost not given) |
| Disruptor | 2★ → 4★, 30 AP | 3★ → 5★, 85 AP |
| Recycler | 2★ → 4★, 23 AP | 3★ → 5★, 65 AP |
| Maestro | starts 2★ | starts 3★ |
| Creator | 2★ → 5★, 65 AP | 3★ → 5★, 65 AP |
| Spark | 3★ → 5★ (cost not given) | 3★ → 5★ (cost not given) |
| Magician | starts 3★ | starts 3★ |
| Finisher | 3★ → 5★, 40 AP (15 + 25) | 3★ → 5★, 85 AP (35 + 50) |
| Target | 2★ → 5★, 48 AP | 2★ → 5★, 105 AP |

### What EA itself changed on 22 October 2026 (EA, official)

| Archetype | Costs more AP | Costs less AP |
|---|---|---|
| Shot Stopper | Acceleration, Short Passing, GK Positioning | GK Reflexes |
| Sweeper Keeper | Vision, Ball Control, Long Passing, GK Kicking, GK Reflexes | GK Positioning |
| Progressor | Composure, Long Passing, Def. Awareness, Standing Tackle | Ball Control |
| Boss | Strength, Heading Accuracy, Sliding Tackle | none |
| Marauder | Acceleration, Balance, Interceptions, Dribbling | Stamina, Crossing |
| Disruptor | Sprint Speed, Crossing, Sliding Tackle | Aggression, Standing Tackle |
| Recycler | Acceleration, Stamina, Aggression, Shot Power, Standing Tackle | Strength, Interceptions, Def. Awareness |
| Maestro | Strength, Interceptions, Short Passing, Def. Awareness, Long Shots | Agility, Reactions, Ball Control, Long Passing |
| Creator | Agility, Reactions, Composure, Ball Control, Long Passing | Dribbling, Long Shots, Curve |
| Spark | Vision, Dribbling, Short Passing, Long Shots, Curve | Sprint Speed, Agility |
| Magician | Balance, Composure, Vision, Shot Power, Volleys | Acceleration, Short Passing, Curve |
| Finisher | Acceleration, Sprint Speed, Agility, Vision, Ball Control, Dribbling | Reactions, Composure, Finishing, Volleys |
| Target | Acceleration, Ball Control, Finishing, Short Passing, Curve | Jumping, Strength, Heading Accuracy |

**Notes:**

- EA also removed Attacking Positioning as a requirement for archetype specializations.
- Pro Clubs HQ's Finisher page still lists a Hunter specialization needing Att. Position 90, so parts of that page may predate the change.
- Where the community tiers and EA's list overlap, they agree. For example, Finisher Reactions and Volleys are tier A, and Acceleration, Agility and Dribbling are tier D.

### Specializations (Community, Pro Clubs HQ)

Each archetype has three specializations. Each unlocks a PlayStyle+ when three attributes reach 90 / 90 / 92. The full list per archetype is on each Pro Clubs HQ page. Finisher example:

- Finisher+ (Chip Shot+): Ball Control 90, Composure 92, Reactions 90.
- Hunter (Gamechanger+): Att. Position 90, Finishing 90, Curve 92.
- Presser (Relentless+): Agility 90, Stamina 92, Aggression 90.

---

## Part B. The cost system in the installed game files (In data)

Squad DB `data/db/fifa_ng_db.db`, dumped to `research/attr/fifa_ng_db.tsv`. **This doesn't match live Clubs** (see the top). It's complete and exact for what's on disk.

### How it works (In data)

- `cm_attr_upgrade_cost_curve_map` gives each archetype × attribute one of three cost curves. I call them T1 (cheap) to T3 (expensive).
- `cm_attribute_upgrade_cost` gives the cost of each value on each curve.
- The strength in `attribute_strengths` decides the curve, with one exception: archetype 5's Shot Power has strength 2 but uses curve T3.
- `cm_min_max_attributes` gives starting values. The max is 99 for every attribute.
- `cm_level_curve_progress`:
  - outfield archetypes earn **1,070 AP** by level 50; keepers earn **354**;
  - per-level AP for outfield rises from 2 (levels 2–4) to 54 at level 50;
  - signature perks unlock at levels 10 and 25.
- Weak foot / skill moves cost 10 / 15 / 20 / 30 / 40 per star step (`cm_attribute_upgrade_cost`, attributes 102 / 103).
- `reset_cost` is 0 AP per point.

### Cost of one point and running total from 50 (In data)

| Rating | Tier 1 cost of this point | Tier 1 total from 50 | Tier 2 cost of this point | Tier 2 total from 50 | Tier 3 cost of this point | Tier 3 total from 50 |
|---|---|---|---|---|---|---|
| 51 | 1 | 1 | 1 | 1 | 1 | 1 |
| 52 | 1 | 2 | 1 | 2 | 1 | 2 |
| 53 | 1 | 3 | 1 | 3 | 1 | 3 |
| 54 | 1 | 4 | 1 | 4 | 1 | 4 |
| 55 | 1 | 5 | 1 | 5 | 1 | 5 |
| 56 | 1 | 6 | 1 | 6 | 1 | 6 |
| 57 | 1 | 7 | 1 | 7 | 1 | 7 |
| 58 | 1 | 8 | 1 | 8 | 1 | 8 |
| 59 | 1 | 9 | 1 | 9 | 1 | 9 |
| 60 | 1 | 10 | 1 | 10 | 1 | 10 |
| 61 | 1 | 11 | 1 | 11 | 1 | 11 |
| 62 | 1 | 12 | 1 | 12 | 1 | 12 |
| 63 | 1 | 13 | 1 | 13 | 1 | 13 |
| 64 | 1 | 14 | 1 | 14 | 1 | 14 |
| 65 | 1 | 15 | 1 | 15 | 1 | 15 |
| 66 | 1 | 16 | 1 | 16 | 1 | 16 |
| 67 | 1 | 17 | 1 | 17 | 1 | 17 |
| 68 | 1 | 18 | 1 | 18 | 1 | 18 |
| 69 | 1 | 19 | 1 | 19 | 1 | 19 |
| 70 | 1 | 20 | 1 | 20 | 1 | 20 |
| 71 | 1 | 21 | 1 | 21 | 1 | 21 |
| 72 | 1 | 22 | 1 | 22 | 1 | 22 |
| 73 | 1 | 23 | 1 | 23 | 1 | 23 |
| 74 | 1 | 24 | 1 | 24 | 1 | 24 |
| 75 | 1 | 25 | 1 | 25 | 2 | 26 |
| 76 | 1 | 26 | 1 | 26 | 2 | 28 |
| 77 | 1 | 27 | 1 | 27 | 2 | 30 |
| 78 | 1 | 28 | 1 | 28 | 2 | 32 |
| 79 | 1 | 29 | 1 | 29 | 2 | 34 |
| 80 | 1 | 30 | 2 | 31 | 3 | 37 |
| 81 | 1 | 31 | 2 | 33 | 3 | 40 |
| 82 | 1 | 32 | 2 | 35 | 3 | 43 |
| 83 | 1 | 33 | 2 | 37 | 3 | 46 |
| 84 | 1 | 34 | 2 | 39 | 3 | 49 |
| 85 | 1 | 35 | 2 | 41 | 3 | 52 |
| 86 | 1 | 36 | 2 | 43 | 3 | 55 |
| 87 | 1 | 37 | 2 | 45 | 3 | 58 |
| 88 | 1 | 38 | 2 | 47 | 3 | 61 |
| 89 | 1 | 39 | 2 | 49 | 3 | 64 |
| 90 | 2 | 41 | 3 | 52 | 4 | 68 |
| 91 | 2 | 43 | 3 | 55 | 4 | 72 |
| 92 | 2 | 45 | 3 | 58 | 4 | 76 |
| 93 | 2 | 47 | 3 | 61 | 4 | 80 |
| 94 | 2 | 49 | 3 | 64 | 4 | 84 |
| 95 | 2 | 51 | 3 | 67 | 4 | 88 |
| 96 | 2 | 53 | 3 | 70 | 4 | 92 |
| 97 | 2 | 55 | 3 | 73 | 4 | 96 |
| 98 | 2 | 57 | 3 | 76 | 4 | 100 |
| 99 | 2 | 59 | 3 | 79 | 4 | 104 |

**Totals from 50 → 99:** T1 = 59, T2 = 79, T3 = 104.

### Tier per attribute × archetype (In data)

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Disruptor | Marauder | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | T1 | T2 | T3 | T3 | T3 | T2 | T3 | T3 | T3 | T1 | T1 | T2 | T3 |
| Sprint Speed | T3 | T3 | T2 | T2 | T2 | T1 | T3 | T3 | T3 | T2 | T3 | T3 | T3 |
| Agility | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T2 | T1 | T2 | T2 | T3 |
| Balance | T3 | T2 | T2 | T2 | T3 | T3 | T2 | T2 | T3 | T2 | T1 | T2 | T2 |
| Jumping | T3 | T2 | T2 | T2 | T2 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T1 |
| Stamina | T3 | T2 | T3 | T3 | T1 | T1 | T2 | T3 | T3 | T3 | T2 | T3 | T3 |
| Strength | T3 | T3 | T2 | T1 | T3 | T3 | T1 | T3 | T3 | T3 | T3 | T2 | T1 |
| Reactions | T2 | T2 | T3 | T3 | T3 | T2 | T3 | T3 | T2 | T2 | T2 | T1 | T2 |
| Aggression | T3 | T2 | T2 | T1 | T3 | T2 | T2 | T3 | T3 | T3 | T3 | T3 | T2 |
| Composure | T3 | T2 | T1 | T3 | T3 | T2 | T2 | T1 | T2 | T2 | T2 | T1 | T2 |
| Interceptions | T3 | T2 | T2 | T2 | T1 | T2 | T1 | T2 | T3 | T3 | T3 | T3 | T3 |
| Positioning | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T2 | T2 | T2 | T2 | T2 |
| Vision | T3 | T2 | T2 | T3 | T3 | T3 | T2 | T1 | T1 | T2 | T2 | T3 | T3 |
| Ball Control | T3 | T3 | T2 | T3 | T3 | T2 | T3 | T1 | T2 | T1 | T2 | T2 | T3 |
| Crossing | T3 | T3 | T3 | T3 | T3 | T1 | T3 | T2 | T2 | T2 | T3 | T3 | T3 |
| Dribbling | T3 | T3 | T2 | T3 | T3 | T3 | T3 | T3 | T2 | T1 | T2 | T2 | T3 |
| Finishing | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T1 | T1 | T2 |
| FK Accuracy | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T2 | T3 | T3 | T3 | T3 |
| Heading Acc. | T3 | T3 | T2 | T1 | T2 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T1 |
| Long Passing | T3 | T1 | T1 | T3 | T3 | T3 | T2 | T1 | T2 | T3 | T3 | T3 | T3 |
| Short Passing | T3 | T3 | T2 | T3 | T1 | T3 | T3 | T2 | T1 | T2 | T2 | T2 | T2 |
| Def. Awareness | T3 | T3 | T1 | T2 | T3 | T2 | T1 | T3 | T3 | T3 | T3 | T3 | T3 |
| Shot Power | T3 | T3 | T3 | T2 | T3 | T3 | T2 | T3 | T2 | T3 | T2 | T2 | T1 |
| Long Shots | T3 | T3 | T3 | T3 | T3 | T3 | T1 | T3 | T1 | T3 | T3 | T3 | T3 |
| Standing Tackle | T3 | T3 | T1 | T2 | T1 | T3 | T2 | T2 | T3 | T3 | T3 | T3 | T3 |
| Sliding Tackle | T3 | T3 | T2 | T1 | T2 | T1 | T2 | T3 | T3 | T3 | T3 | T3 | T3 |
| Volleys | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T2 | T2 | T1 | T2 |
| Curve | T3 | T3 | T3 | T3 | T3 | T2 | T3 | T3 | T1 | T2 | T1 | T2 | T3 |
| Penalties | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T2 | T2 | T2 | T2 | T2 |
| GK Diving | T1 | T1 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 |
| GK Handling | T1 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 |
| GK Kicking | T3 | T1 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 |
| GK Reflexes | T1 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 |
| GK Positioning | T3 | T1 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 | T3 |

### Starting value per attribute × archetype (In data)

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Disruptor | Marauder | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | 69 | 70 | 70 | 71 | 70 | 69 | 70 | 71 | 70 | 75 | 69 | 70 | 71 |
| Sprint Speed | 66 | 65 | 67 | 60 | 65 | 66 | 65 | 70 | 75 | 69 | 70 | 70 | 71 |
| Agility | 70 | 69 | 70 | 69 | 70 | 71 | 70 | 69 | 70 | 70 | 70 | 71 | 70 |
| Balance | 70 | 70 | 71 | 70 | 69 | 70 | 70 | 69 | 70 | 71 | 70 | 69 | 70 |
| Jumping | 71 | 71 | 70 | 70 | 70 | 65 | 64 | 65 | 66 | 65 | 66 | 64 | 70 |
| Stamina | 71 | 70 | 69 | 70 | 75 | 70 | 70 | 70 | 70 | 69 | 70 | 71 | 70 |
| Strength | 66 | 64 | 70 | 75 | 70 | 70 | 65 | 65 | 65 | 65 | 64 | 66 | 70 |
| Reactions | 70 | 70 | 70 | 70 | 70 | 69 | 70 | 70 | 69 | 70 | 71 | 70 | 69 |
| Aggression | 65 | 65 | 69 | 70 | 71 | 70 | 65 | 70 | 66 | 67 | 68 | 67 | 67 |
| Composure | 65 | 64 | 65 | 66 | 65 | 64 | 66 | 65 | 66 | 64 | 65 | 65 | 65 |
| Interceptions | 65 | 65 | 70 | 70 | 70 | 65 | 60 | 65 | 60 | 55 | 55 | 55 | 55 |
| Positioning | 51 | 53 | 52 | 52 | 53 | 55 | 65 | 65 | 65 | 65 | 70 | 71 | 69 |
| Vision | 70 | 70 | 70 | 70 | 70 | 70 | 65 | 70 | 70 | 65 | 75 | 65 | 65 |
| Ball Control | 61 | 62 | 65 | 62 | 60 | 65 | 70 | 70 | 70 | 70 | 75 | 72 | 71 |
| Crossing | 50 | 50 | 61 | 61 | 60 | 65 | 70 | 65 | 66 | 75 | 64 | 60 | 60 |
| Dribbling | 40 | 40 | 65 | 61 | 62 | 65 | 65 | 65 | 65 | 75 | 75 | 71 | 71 |
| Finishing | 40 | 40 | 50 | 50 | 60 | 60 | 60 | 60 | 65 | 60 | 70 | 75 | 70 |
| FK Accuracy | 60 | 60 | 60 | 60 | 60 | 64 | 67 | 66 | 71 | 70 | 70 | 70 | 71 |
| Heading Acc. | 50 | 50 | 66 | 70 | 65 | 64 | 65 | 66 | 65 | 64 | 70 | 70 | 75 |
| Long Passing | 70 | 70 | 70 | 60 | 60 | 70 | 75 | 70 | 71 | 71 | 61 | 60 | 62 |
| Short Passing | 65 | 65 | 70 | 65 | 65 | 70 | 75 | 70 | 75 | 70 | 65 | 65 | 65 |
| Def. Awareness | 65 | 65 | 70 | 70 | 70 | 70 | 70 | 70 | 65 | 65 | 50 | 50 | 50 |
| Shot Power | 60 | 60 | 51 | 51 | 51 | 51 | 60 | 65 | 66 | 70 | 74 | 70 | 74 |
| Long Shots | 60 | 60 | 60 | 60 | 60 | 60 | 65 | 65 | 65 | 66 | 75 | 70 | 70 |
| Standing Tackle | 60 | 60 | 75 | 75 | 75 | 70 | 65 | 65 | 60 | 60 | 60 | 60 | 60 |
| Sliding Tackle | 65 | 50 | 75 | 75 | 75 | 70 | 66 | 65 | 61 | 61 | 60 | 60 | 60 |
| Volleys | 40 | 40 | 50 | 50 | 50 | 65 | 65 | 65 | 70 | 65 | 75 | 75 | 75 |
| Curve | 40 | 40 | 61 | 60 | 61 | 60 | 65 | 65 | 65 | 70 | 74 | 75 | 75 |
| Penalties | 50 | 50 | 57 | 54 | 55 | 62 | 63 | 62 | 67 | 66 | 70 | 74 | 70 |
| GK Diving | 70 | 70 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |
| GK Handling | 70 | 70 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |
| GK Kicking | 70 | 70 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |
| GK Reflexes | 65 | 65 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |
| GK Positioning | 70 | 70 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |

### Cost from the starting value to 99 (In data)

| Attribute | Shot Stopper | Sweeper Keeper | Progressor | Boss | Disruptor | Marauder | Recycler | Maestro | Creator | Spark | Magician | Finisher | Target |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Acceleration | 40 | 59 | 84 | 83 | 84 | 60 | 84 | 83 | 84 | 34 | 40 | 59 | 83 |
| Sprint Speed | 88 | 89 | 62 | 69 | 64 | 43 | 89 | 84 | 78 | 60 | 84 | 84 | 83 |
| Agility | 84 | 85 | 84 | 85 | 84 | 83 | 84 | 60 | 59 | 39 | 59 | 58 | 84 |
| Balance | 84 | 59 | 58 | 59 | 85 | 84 | 59 | 60 | 84 | 58 | 39 | 60 | 59 |
| Jumping | 83 | 58 | 59 | 59 | 59 | 89 | 90 | 89 | 88 | 89 | 88 | 90 | 39 |
| Stamina | 83 | 59 | 85 | 84 | 34 | 39 | 59 | 84 | 84 | 85 | 59 | 83 | 84 |
| Strength | 88 | 90 | 59 | 34 | 84 | 84 | 44 | 89 | 89 | 89 | 90 | 63 | 39 |
| Reactions | 59 | 59 | 84 | 84 | 84 | 60 | 84 | 84 | 60 | 59 | 58 | 39 | 60 |
| Aggression | 89 | 64 | 60 | 39 | 83 | 59 | 64 | 84 | 88 | 87 | 86 | 87 | 62 |
| Composure | 89 | 65 | 44 | 88 | 89 | 65 | 63 | 44 | 63 | 65 | 64 | 44 | 64 |
| Interceptions | 89 | 64 | 59 | 59 | 39 | 64 | 49 | 64 | 94 | 99 | 99 | 99 | 99 |
| Positioning | 103 | 101 | 102 | 102 | 101 | 99 | 89 | 64 | 64 | 64 | 59 | 58 | 60 |
| Vision | 84 | 59 | 59 | 84 | 84 | 84 | 64 | 39 | 39 | 64 | 54 | 89 | 89 |
| Ball Control | 93 | 92 | 64 | 92 | 94 | 64 | 84 | 39 | 59 | 39 | 54 | 57 | 83 |
| Crossing | 104 | 104 | 93 | 93 | 94 | 44 | 84 | 64 | 63 | 54 | 90 | 94 | 94 |
| Dribbling | 114 | 114 | 64 | 93 | 92 | 89 | 89 | 89 | 64 | 34 | 54 | 58 | 83 |
| Finishing | 114 | 114 | 104 | 104 | 94 | 94 | 94 | 94 | 89 | 94 | 39 | 34 | 59 |
| FK Accuracy | 94 | 94 | 94 | 94 | 94 | 90 | 87 | 63 | 58 | 84 | 84 | 84 | 83 |
| Heading Acc. | 104 | 104 | 63 | 39 | 64 | 90 | 89 | 88 | 89 | 90 | 84 | 59 | 34 |
| Long Passing | 84 | 39 | 39 | 94 | 94 | 84 | 54 | 39 | 58 | 83 | 93 | 94 | 92 |
| Short Passing | 89 | 89 | 59 | 89 | 44 | 84 | 78 | 59 | 34 | 59 | 64 | 64 | 64 |
| Def. Awareness | 89 | 89 | 39 | 59 | 84 | 59 | 39 | 84 | 89 | 89 | 104 | 104 | 104 |
| Shot Power | 94 | 94 | 103 | 78 | 103 | 103 | 69 | 89 | 63 | 84 | 55 | 59 | 35 |
| Long Shots | 94 | 94 | 94 | 94 | 94 | 94 | 44 | 89 | 44 | 88 | 78 | 84 | 84 |
| Standing Tackle | 94 | 94 | 34 | 54 | 34 | 84 | 64 | 64 | 94 | 94 | 94 | 94 | 94 |
| Sliding Tackle | 89 | 104 | 54 | 34 | 54 | 39 | 63 | 89 | 93 | 93 | 94 | 94 | 94 |
| Volleys | 114 | 114 | 104 | 104 | 104 | 89 | 89 | 89 | 59 | 64 | 54 | 34 | 54 |
| Curve | 114 | 114 | 93 | 94 | 93 | 69 | 89 | 89 | 44 | 59 | 35 | 54 | 78 |
| Penalties | 104 | 104 | 97 | 100 | 99 | 92 | 91 | 92 | 62 | 63 | 59 | 55 | 59 |
| GK Diving | 39 | 39 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 |
| GK Handling | 39 | 84 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 |
| GK Kicking | 84 | 39 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 |
| GK Reflexes | 44 | 89 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 |
| GK Positioning | 84 | 39 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 | 114 |

### Totals per archetype (In data)

| Archetype | Cost to take every attribute from start to 99 | Tier 1 attrs | Tier 2 attrs | Tier 3 attrs |
|---|---|---|---|---|
| Shot Stopper | 2941 | Acceleration, GK Diving, GK Handling, GK Reflexes | Reactions | Sprint Speed, Agility, Balance, Jumping, Stamina, Strength, Aggression, Composure, Interceptions, Positioning, Vision, Ball Control, Crossing, Dribbling, Finishing, FK Accuracy, Heading Acc., Long Passing, Short Passing, Def. Awareness, Shot Power, Long Shots, Standing Tackle, Sliding Tackle, Volleys, Curve, Penalties, GK Kicking, GK Positioning |
| Sweeper Keeper | 2758 | Long Passing, GK Diving, GK Kicking, GK Positioning | Acceleration, Balance, Jumping, Stamina, Reactions, Aggression, Composure, Interceptions, Vision | Sprint Speed, Agility, Strength, Positioning, Ball Control, Crossing, Dribbling, Finishing, FK Accuracy, Heading Acc., Short Passing, Def. Awareness, Shot Power, Long Shots, Standing Tackle, Sliding Tackle, Volleys, Curve, Penalties, GK Handling, GK Reflexes |
| Progressor | 2667 | Composure, Long Passing, Def. Awareness, Standing Tackle | Sprint Speed, Balance, Jumping, Strength, Aggression, Interceptions, Vision, Ball Control, Dribbling, Heading Acc., Short Passing, Sliding Tackle | Acceleration, Agility, Stamina, Reactions, Positioning, Crossing, Finishing, FK Accuracy, Shot Power, Long Shots, Volleys, Curve, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Boss | 2814 | Strength, Aggression, Heading Acc., Sliding Tackle | Sprint Speed, Balance, Jumping, Interceptions, Def. Awareness, Shot Power, Standing Tackle | Acceleration, Agility, Stamina, Reactions, Composure, Positioning, Vision, Ball Control, Crossing, Dribbling, Finishing, FK Accuracy, Long Passing, Short Passing, Long Shots, Volleys, Curve, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Disruptor | 2879 | Stamina, Interceptions, Short Passing, Standing Tackle | Sprint Speed, Jumping, Heading Acc., Sliding Tackle | Acceleration, Agility, Balance, Strength, Reactions, Aggression, Composure, Positioning, Vision, Ball Control, Crossing, Dribbling, Finishing, FK Accuracy, Long Passing, Def. Awareness, Shot Power, Long Shots, Volleys, Curve, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Marauder | 2751 | Sprint Speed, Stamina, Crossing, Sliding Tackle | Acceleration, Reactions, Aggression, Composure, Interceptions, Ball Control, Def. Awareness, Curve | Agility, Balance, Jumping, Strength, Positioning, Vision, Dribbling, Finishing, FK Accuracy, Heading Acc., Long Passing, Short Passing, Shot Power, Long Shots, Standing Tackle, Volleys, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Recycler | 2699 | Strength, Interceptions, Def. Awareness, Long Shots | Balance, Stamina, Aggression, Composure, Vision, Long Passing, Shot Power, Standing Tackle, Sliding Tackle | Acceleration, Sprint Speed, Agility, Jumping, Reactions, Positioning, Ball Control, Crossing, Dribbling, Finishing, FK Accuracy, Heading Acc., Short Passing, Volleys, Curve, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Maestro | 2718 | Composure, Vision, Ball Control, Long Passing | Agility, Balance, Interceptions, Positioning, Crossing, FK Accuracy, Short Passing, Standing Tackle | Acceleration, Sprint Speed, Jumping, Stamina, Strength, Reactions, Aggression, Dribbling, Finishing, Heading Acc., Def. Awareness, Shot Power, Long Shots, Sliding Tackle, Volleys, Curve, Penalties, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Creator | 2606 | Vision, Short Passing, Long Shots, Curve | Agility, Reactions, Composure, Positioning, Ball Control, Crossing, Dribbling, FK Accuracy, Long Passing, Shot Power, Volleys, Penalties | Acceleration, Sprint Speed, Balance, Jumping, Stamina, Strength, Aggression, Interceptions, Finishing, Heading Acc., Def. Awareness, Standing Tackle, Sliding Tackle, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Spark | 2633 | Acceleration, Agility, Ball Control, Dribbling | Sprint Speed, Balance, Reactions, Composure, Positioning, Vision, Crossing, Short Passing, Volleys, Curve, Penalties | Jumping, Stamina, Strength, Aggression, Interceptions, Finishing, FK Accuracy, Heading Acc., Long Passing, Def. Awareness, Shot Power, Long Shots, Standing Tackle, Sliding Tackle, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Magician | 2584 | Acceleration, Balance, Finishing, Curve | Agility, Stamina, Reactions, Composure, Positioning, Vision, Ball Control, Dribbling, Short Passing, Shot Power, Volleys, Penalties | Sprint Speed, Jumping, Strength, Aggression, Interceptions, Crossing, FK Accuracy, Heading Acc., Long Passing, Def. Awareness, Long Shots, Standing Tackle, Sliding Tackle, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Finisher | 2605 | Reactions, Composure, Finishing, Volleys | Acceleration, Agility, Balance, Strength, Positioning, Ball Control, Dribbling, Heading Acc., Short Passing, Shot Power, Curve, Penalties | Sprint Speed, Jumping, Stamina, Aggression, Interceptions, Vision, Crossing, FK Accuracy, Long Passing, Def. Awareness, Long Shots, Standing Tackle, Sliding Tackle, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |
| Target | 2669 | Jumping, Strength, Heading Acc., Shot Power | Balance, Reactions, Aggression, Composure, Positioning, Finishing, Short Passing, Volleys, Penalties | Acceleration, Sprint Speed, Agility, Stamina, Interceptions, Vision, Ball Control, Crossing, Dribbling, FK Accuracy, Long Passing, Def. Awareness, Long Shots, Standing Tackle, Sliding Tackle, Curve, GK Diving, GK Handling, GK Kicking, GK Reflexes, GK Positioning |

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
- Height and weight change attributes at creation; the table of effects is in [ATTRIBUTES.md](ATTRIBUTES.md#height-and-weight).

### Not decoded (In data, meaning unknown)

- `level_caps` (values 40 / 25 by archetype and type).
- `signatureabilitymap`.
- `specialization_attr_strengths` (strength 1–3 per specialization × attribute). This may be how specializations change costs, but that's unconfirmed.

### Older system, for reference only

`research/attr/legacy/data/proclub/playergrowth/*.csv` is an old Pro Clubs growth system (99 XP levels, trait unlocks). It is **not** FC 27's.
