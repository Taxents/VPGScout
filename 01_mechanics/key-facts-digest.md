---
id: key-facts-digest
title: "Key facts digest: FC 27 11v11 VPG build system, attribute breakpoints, shooting, PlayStyles"
scope: fc27-clubs-11v11-competitive
topics: [key-facts, breakpoints, attributes, shooting, playstyles, build-rules, summary, tu-1-3-0]
game_version: "FC 27, TU 1.3.0 live (game-file curves from TU 1.1.0 + TU 1.2.0/1.3.0 tuning deltas)"
sources: [game-files, ea-official, vpg-data, user, analysis]
confidence: high
updated: 2026-12-07
summary: >
  Clean one-page digest of FC 27 11v11 VPG game mechanics: AP budget and price bands, level rewards,
  masteries, specialization rule, height/weight steps, acceleration types, attribute payoff zones,
  human-keeper shooting facts, PlayStyle multipliers (with VPG bans marked), and TU 1.3.0 gameplay deltas.
related: [attributes, shooting, gk-mechanics, playstyles, attribute-costs, build-rules, acceleration-types, height-and-weight]
---

# Key facts digest (FC 27 11v11 VPG — TU 1.3.0)

> **Strict VPG 11v11 Rules Context:**
> - **All VPG keepers are human** `[VPG-DATA]`. Player-controlled keeper save difficulty weights ball speed (40%), distance from keeper (38%), and placement (16%), with **0% weight on time-to-react** `[GAME]`. (Human reaction time still matters mechanically via the 32-tick dive pre-set and lateral repositioning.)
> - **Long-term fatigue is ON** in 11v11 Clubs (`TU 1.0.1`) and **live substitutions are OFF** in VPG `[VPG-DATA]`. Stamina and Relentless directly impact 60'–90' execution.
> - **VPG PlayStyle bans (silver & PS+):** Esports Premier bans **6** (`Far Reach`, `1v1 Close Down / Rush Out`, `Bruiser`, `Block`, `Anticipate`, `Intercept`). Elite Pro, Elite A–C, UK Premier & UK Elite ban **4** (`Far Reach`, `Bruiser`, `Block`, `Intercept`; `1v1 Close Down` and `Anticipate` allowed).
> - **VPG Height caps:** GK ≤ 192 cm; CB ≤ 187 cm (plus 1 CDM ≤ 187 cm in a back four); all other outfielders ≤ 182 cm. **AMPs banned** in paid leagues.
> - **TU 1.3.0 (26 Nov 2026) key tuning deltas:** Shorter players can no longer easily body-bump taller players from behind; taller players have improved LS dribbling, first-touch trapping, and skill-move agility; GKs have stronger near-post starting angles/reactions and extreme-angle shots have higher error; low-defensive-attribute builds have smaller interception reach; sequential right-stick flicks are nerfed.

## KEY FACTS

A one-page digest. Each line links to the details.

### Build system (live Clubs)

- **Budget:** **1,869 AP at level 70** (Season 3 update, 3 Dec 2026: raised from level 55 / 1,419 AP by +450 AP; levels 56–70 grant 25 AP each with 50 AP milestones at 60, 65, 70) `[EA + COMMUNITY + VOD]`.
- **Prices:** every attribute has a tier per archetype: A = Cheap, B = Low, C = High, D = Expensive. The price of a point depends on the value you raise it **to** (**Community**: Pro Clubs HQ):

| Raising to | ≤ 60 | 61–63 | 64–66 | 67–69 | 70–74 | 75–79 | 80–84 | 85–89 | 90–92 | 93–94 | 95 | 96 | 97 | 98 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A (Cheap) | 1 | 1 | 1 | 1 | 2 | 3 | 3 | 6 | 8 | 10 | 15 | 20 | 25 | 30 | 35 |
| B (Low) | 1 | 1 | 2 | 2 | 3 | 4 | 5 | 8 | 11 | 15 | 20 | 25 | 30 | 35 | 40 |
| C (High) | 1 | 2 | 3 | 3 | 4 | 6 | 7 | 11 | 15 | 20 | 25 | 30 | 35 | 40 | 45 |
| D (Expensive) | 2 | 3 | 4 | 5 | 6 | 8 | 10 | 15 | 20 | 25 | 30 | 35 | 40 | 45 | 50 |

- **Level rewards, the same on every archetype** (**Community**: Pro Clubs HQ):
  - silver PlayStyle slots at levels 5, 15, 40 and 55;
  - signature PlayStyle+ upgrades at 20 and 55;
  - signature perks at 10 and 45;
  - mastery points at 10 (two), 30 and 55.
- **Masteries:** permanent cross-archetype attribute boosts at levels 10, 30, and 55 (Season 3 upgraded Level 30 Mastery from +1 to +2 and added an extra +1 at Level 55). They count on **every** archetype you use.
- **PlayStyle slots (unchanged at Level 70):** always **2 PlayStyle+ and 4 silver PlayStyle slots**.
- **Specialization:** only one at a time. It needs three attributes at 90 / 90 / 92 bought, about 300–620 AP from a fresh archetype. **It replaces one signature PlayStyle+ (your choice) and adds a perk; there's no extra slot** ([all 39](#1-specializations)).
- **PlayStyle unlocks** are the same for every archetype, typically two or three attributes at 75–85 bought ([table](#all-36-playstyles-at-a-glance); the on-disk numbers are **In data**, and live use of them is **Not found**). A silver copy of a PlayStyle you already have as PS+ does nothing.
- **Height and weight** move up to nine attributes when you enter a match (**In data**, step sizes match Pro Clubs HQ's ranges).
  - Height steps, by cm from the archetype default: 1–4 = 1 point, 5–8 = 2, 9–12 = 3, 13–14 = 4.
  - Weight steps, by kg from the default: 1–8 = 1, 9–16 = 2, 17–20 = 3.
  - Taller: Acceleration −, Sprint +, Agility −, Balance −, Jumping +, Strength +, GK Diving +, GK Handling −, GK Reflexes +.
  - Heavier: Acceleration −, Sprint −, Agility −, Balance +, Jumping +, Strength +, GK Diving −, GK Handling +, GK Reflexes −.
  - Shorter and lighter are the reverse ([details](#7-height-and-weight)).
- **Acceleration type:**
  - Explosive needs ≤ 182 cm (**Confirmed in game**; the disk table says 183), Acceleration ≥ 80, Agility ≥ 65, and Agility at least 10 above Strength, all on in-match values (**Confirmed in game**). Explosive is the current meta; a build that can't be Explosive should be Controlled, not Lengthy (user, in game).
  - Lengthy needs ≥ 183 cm and Strength at least 4 above Agility.
  - Anything else is Controlled. What each type changes is **Not found** ([details](#8-acceleration-type)).
- **Resets are free** (**Community**: EA).

### Where attribute points pay (all In data unless marked)

| Attribute | Best zone | What changes |
|---|---|---|
| Sprint Speed | 85–90 best, 75–95 good | Top speed per point: 0.0035 at 85–90, 0.0030 at 90–95, 0.0012 at 95–99. 85 → 90 is +3.5 % top speed. |
| Acceleration | 60–100, linear | Equal value per point. |
| Finishing / Long Shots / Volleys | 41–99, linear; **90 → 91 jump** | Error falls linearly above 40. The incoming-ball error on driven, low-driven, trivela and bicycle first-timers drops from ×0.748 to ×0.640 at 91, the only step in any shot curve. Past 91 it's about 1–1.5 % per point: general error ×0.660 / 0.640 / 0.620 and incoming-ball error ×0.640 / 0.618 / 0.597 at 91 / 94 / 97. That's about 2° off a messy shot's 30° cone at 97, and nothing on clean shots at the 6° floor. Which of the three feeds which shot is **Inferred** from EA's descriptions. |
| Shot Power | above 67 | Ball speed only; no error, launch or spin curve uses it. Each point above 67 counts 2.5×. Full-power laced speed 27.97 at 90, 28.30 at 97 (+1.2 %), 28.39 at 99; power shots gain more (+3 % at 97). |
| Composure | 80–90 for penalties | The penalty needle slows from 9.0 to 6.0. On shots and passes the pressure radius shrinks linearly from 7 ft (50) to 6 ft (99). |
| Curve | 70–80 | Pass swerve 0.31 → 0.72. Finesse full spin at Curve 100, 95 with silver Finesse Shot, 90 with PS+. **No effect on laced or power shots:** their side-spin curves are 0 at every power, so they never bend. Only finesse and trivela shots have side spin. |
| Long Passing | 85–90 | Lob difficulty 0.68 → 0.36. |
| Vision | 80–90 | Complex passes the assist sees: 0.30 → 0.70. Its shot term is always 0. |
| Crossing | 80–95 | Cross spin rate 0.45 → 1.0. |
| Ball Control | ≥ 65 | Nothing below 65. Trap ×0.95 at 80, ×0.90 at 90, ×0.80 at 100. First Touch+ alone is ×0.66. |
| Reactions | linear | Reaction rate 0.90 (50) → 0.998 (99). |
| Interceptions | up to 95 | Block reaction 12 → 2 ticks (2 at 95); trap reaction 20 → 9 ticks (attribute **Inferred**). |
| Standing Tackle | 80–90 | Tackle animation 1.05 → 0.95; foot avoidance always on from 80. |
| Def. Awareness | 80–90 | Jockey reaction 10.0 → 9.25 ticks. |
| Stamina | 80–99 | Fatigue rate 1.0 → 0.765. Long-term fatigue is back in FC 27 Clubs and hits your own pro (**Confirmed in game**), even though Competitive sets `DisableFatigueOnControlledPlayer` = True. Stamina matters. |
| Att. Positioning | 80+ | Drives AI runs only. It does nothing for a human-controlled pro. |
| Heading Accuracy | – | Header error cone 15° (easy) → 70° (hard). It aims headers; who wins the ball is mostly jump, height and Strength. |
| Jumping | – | Base jump height **Not found**. Aerial Fortress adds +0.25 / +0.5 height. |
| GK Diving | 70–90 | Dive coverage 0.20 → 0.90 (0.95 at 95, 0.99 at 99). |
| GK Reflexes | 65–90 | Late-sight delay hits its 2-tick floor at 90; nothing after. |
| GK Handling | 80–99 | Catch weight 0.70 → 0.85 (90) → 0.92 (95) → 0.97 (99). Fast shots are parried whatever the rating. |
| Weak foot | 4★ → 5★ | Shooting ×0.85 → ×1.0. Passing ×0.85 at 3★ → ×1.0 at 5★. |

### Shooting

- **Every shot is one pipeline.** Power and distance set speed, launch and spin. Context terms set a difficulty; attributes shrink each term, PlayStyles multiply the total, and the total sets the error cone ([Part 1](#the-short-version)).
- **First-time shots get no accuracy bonus.** They pay an extra incoming-ball term (reduced sharply at Finishing/Volleys 91: ×0.748 → ×0.640). Against **human keepers**, their advantage is robbing the human player of lateral setup time and forcing guesses before they can get square/pre-set — NOT the AI save-difficulty clock.
- **Human keepers** are scored on ball speed (40 %) and how far the shot lands from them (38 %, maxed at about 2.6 m). Time-to-react has zero weight in the game's save-difficulty formula `[GAME]`. Post-TU 1.3.0, near-post starting angles and extreme-angle shot error were strengthened `[EA]`.
- **Chip Shot is the biggest shot PlayStyle:** error ×0.5 silver, ×0.25 PS+ `[GAME]`. Best used when a human keeper rushes out aggressively.
- **Power shots** have the tightest error cone (10° at difficulty 1.0, against 30° for laced) but a 40-tick wind-up, and their incoming-pass error is 4.5× a laced shot's. Don't take them first time.
- **Laced and power shots have no side spin** (`SHOT_YawSpinVsPowerNear/Far` = 0 at every power, **In data**). They only get topspin from power (−7.7 at half power to −21 at full), so they dip but never bend, and Curve does nothing for them.
- **Trivelas** need Gamechanger; without it the input becomes a laced shot (**Community**: EA).
  - Close in, a first-time trivela is about as accurate as a laced one: same miss bands, the same 91 jump, and Low Driven+ applies.
  - But the outside-foot animation adds +0.2 difficulty with no PlayStyle and with silver Gamechanger (0 with PS+), and silver doesn't scale trivela error at all.
  - From range they're bad: the distance term hits 2.0 at relative distance 0.5, where laced is at 1.0.
  - They have no topspin, so there's no dip.
  - With 5★ weak foot, their main use (avoiding the weak foot) is mostly gone ([details](#trivela)).
- **Don't sprint into a shot:** a full sprint adds 0.36 difficulty and makes the body-angle term ×1.28.
- **Inside about 14–17 m, central, with the shooting attribute at 70+,** three clamps pull misses back toward the net. Below 60 they're off.
- **Competitive and Authentic use the same shot data;** Authentic only changes keeper deflection physics.

### PlayStyles: silver against PlayStyle+ (In data)

| PlayStyle | Silver | PlayStyle+ |
|---|---|---|
| Chip Shot | error ×0.5 | ×0.25 |
| Low Driven Shot | error ×0.85, animation ×0.9 | ×0.8, ×0.8 |
| Finesse Shot | difficulty ×0.95 | ×0.9 |
| Power Shot | difficulty ×0.9, wind-up ×0.9 | ×0.8, ×0.75 |
| Acrobatic | ball height, kick angle and bicycle ×0.9 | ×0.85 |
| First Touch | trap ×0.8 | ×0.66 |
| Quick Step | burst ×1.7 on foot (×1.6 without) | ×1.8 |
| Trickster | no effect found | strafe dribble ×0.8 |
| Jockey | about +3 % jockey speed | about +5 % |
| Intercept | intercept distance ×1.05 | ×1.1 |
| Block | block distance ×1.15 | ×1.3 |
| Pinged Pass | driven ground pass error ×0.85 | ×0.65 |
| Far Reach | dive box ×1.1 | ×1.3 |
| Inventive | **no effect found anywhere in the data** | – |
| Relentless | fatigue recovery; of little use to your own pro in Competitive (**Inferred**) | – |

The full list of 36 is in [Part 3](#all-36-playstyles-at-a-glance).

## Confidence and gaps

- Each line keeps its own legacy label. Live Clubs prices and level rewards are `[COMMUNITY]` (Pro Clubs HQ), with the 1,419 AP budget and price bands confirmed in game `[USER]`.
- Which shooting attribute feeds which shot (Finishing / Long Shots / Volleys) is `[ANALYSIS]` from EA's descriptions, and the user's experience agrees `[USER]`.
- See `in-game-confirmations-2026-11` for what overrides this digest.
