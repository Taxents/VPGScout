---
id: archetype-perks
title: "Archetype perks: every signature and specialization perk, its trigger, boost and timings"
scope: fc27-clubs-11v11-competitive
topics: [perks, archetypes, specializations, signature-perks, in-match-boosts, progression]
game_version: "FC 27 game files from Steam build 27.0.9287213 (TU 1.1.0); checked 2026-11-03"
sources: [game-files, community, analysis]
confidence: high
updated: 2026-11-03
summary: >
  The complete list of the 65 Clubs perks in the FC 27 game files: which archetype gets each one
  (two signature perks per archetype at levels 10 and 45, one per specialization), what triggers it,
  which three attributes it raises by +5, and for how long. The archetype and specialization mapping
  matches Pro Clubs HQ's live lists exactly. Includes what this means for a Finisher striker.
related: [build-rules, in-match-attribute-modifiers, finisher-build-user, attribute-costs, clubs-coverage-map]
---

# Archetype perks

## Answer first

- **A perk is a short, triggered attribute boost.** Every FC 27 Clubs perk gives **+5 to three attributes** for **3 to 6 seconds**, then has a **10 to 25 second cooldown** `[GAME]` (`Fifa/Attribulator/Perks/groups/perks_player/*`, fields `PerkAttributeValues`, `DurationTimeSec`, `CooldownTimeSec`). Every perk is `IsEnabled = True`. The higher-tier value arrays (`...TierOne` to `...TierFour`) are all 0, so a perk has only one strength.
- **Each archetype has at most three perks active:** two signature perks and one specialization perk.
  - Signature perk 1 unlocks at **level 10** and signature perk 2 at **level 45** `[COMMUNITY]` (Pro Clubs HQ level rewards; see `BUILD_RULES.md` §3). The squad DB stores them as `unlockorder` 1 and 2 in `signature_perks` `[GAME]`. The on-disk level curve says levels 10 and 25 (`ATTRIBUTE_COSTS.md` Part B), but that curve doesn't match live Clubs.
  - The specialization perk applies while that specialization is equipped (`BUILD_RULES.md` §1).
- **This part of the game files matches live Clubs.** For all 39 specializations, the squad DB tables `signature_perks` and `specialization_perks` give the same perk as Pro Clubs HQ's live archetype pages (`BUILD_RULES.md` §1), 39 of 39 `[GAME]` + `[COMMUNITY]`. The on-disk AP costs, by contrast, don't match live Clubs.
- **The user's Finisher with Finisher+ has:** Fake to Real (level 10), 1v1 Master (level 45) and 6th Sense (Finisher+) `[GAME]`. See [For a Finisher striker](#for-a-finisher-striker).
- **What +5 is worth:** at 85 Finishing, +5 cuts the general shot error from ×0.700 to ×0.667, about 5 % `[GAME]` + `[ANALYSIS]` (`01_game_mechanics/in-match-attribute-modifiers.md`).

## How perks are stored

| Table or asset | What it holds | Label |
|---|---|---|
| Squad DB `perks` | 65 perks (IDs 0–64), all with `perktier` 3. `typeid` is 0 or 1; its meaning is unknown, and it doesn't separate signature perks from specialization perks | `[GAME]` |
| Squad DB `signature_perks` | archetype ID → two perk IDs, with `unlockorder` 1 and 2 | `[GAME]` |
| Squad DB `specialization_perks` | specialization ID (1–45) → perk ID. Specialization `n` belongs to archetype `ceil(n / 3)` | `[GAME]` |
| Squad DB `archetypes` | 15 archetypes; IDs 14 and 15 have `enabled` = 0 | `[GAME]` |
| `Perks/groups/perks_player/perks_player_<name>` | the boost: three attribute IDs, their values, the duration and the cooldown | `[GAME]` |
| `Perks/groups/perks_trigger/*` | five shared triggers: enter the box from the middle, enter the box from the wing, 1v1, 1v1 defending, and GK 1v1 defending | `[GAME]` |
| Loc `txt_signature_perk_<id>` / `_desc_<id>` | in-game name and description | `[GAME]` |

**Archetype IDs** (from `txt_archetype_desc_<id>` and the signature PlayStyle table) `[GAME]`:

| ID | Archetype | ID | Archetype |
|---|---|---|---|
| 1 | Shot Stopper | 8 | Maestro |
| 2 | Sweeper Keeper | 9 | Creator |
| 3 | Progressor | 10 | Spark |
| 4 | Boss | 11 | Magician |
| 5 | Disruptor | 12 | Finisher |
| 6 | Marauder | 13 | Target |
| 7 | Recycler | | |

- Archetypes 14 and 15 are disabled and can't be played.
- A loc string exists for an "Engine" archetype (`CLUBS_LGM_ARCHETYPE_DESC_ENGINE`) `[GAME]`. It's probably one of the two disabled archetypes `[ANALYSIS]`.

**How each perk was matched to its asset.** No table links a perk ID to its `perks_player_<name>` asset. Each perk was matched by its trigger text and attributes to an asset name, for example `faketoreal`, `firsttimer` or `onevonemaster` `[ANALYSIS]`. For 60 of the 65 perks, all three attributes agree with the in-game text. The other five are listed under [Text vs data mismatches](#text-vs-data-mismatches).

## All 65 perks

How to read the table:

- "+5 to" comes from the game data.
- "Trigger" is the in-game description, shortened.
- "Used by" gives the archetype and the level the perk unlocks at, or the specialization that carries it. Specialization names are as in `BUILD_RULES.md` §1.

| ID | Perk (in-game name) | Trigger (in-game text, shortened) | +5 to (game data) | Duration / cooldown (s) | Used by |
|---|---|---|---|---|---|
| 0 | Fake to Real | Fake shot in the box | Finishing, Shot Power, Composure | 5 / 20 | Finisher signature (level 10) |
| 1 | 1v1 Master | When 1 vs 1 with the Goalkeeper, | Ball Control, Agility, Balance | 4 / 15 | Finisher signature (level 45) |
| 2 | No Look Finisher | Shoot with back to goal in the box | Shot Power, Balance, Finishing | 5 / 15 | Target signature (level 10) |
| 3 | Turnover Finisher | Win possession in the attacking third | Finishing, Composure, Curve | 6 / 20 | Finisher spec 35 (Presser); (disabled 14) spec 42 |
| 4 | First Time Finisher | Take a first-time shot in the box | Composure, Shot Power, Balance | 3 / 15 | Finisher spec 36 (Hunter) |
| 5 | 6th Sense | Shoot with back to goal in the attacking third | Finishing, Balance, Composure | 5 / 20 | Finisher spec 34 (Finisher+) |
| 6 | Physical Shooter | Shield off an opponent, then shoot in the box | Strength, Shot Power, Aggression | 5 / 15 | Target signature (level 45) |
| 7 | Line Breaker | Receive a line-breaking pass in the attacking third | Dribbling, Balance, Composure | 4 / 20 | Target spec 37 (Target+) |
| 8 | Blind Passer | Pass with back to goal in attacking third | Vision, Short Passing, Curve | 5 / 15 | Target spec 38 (Roamer) |
| 9 | High Speed Shooter | Shoot while at full sprint | Shot Power, Strength, Aggression | 5 / 15 | Target spec 39 (Runner); (disabled 14) spec 40 |
| 10 | Getaway Driver | Dribble at full sprint in the opponent's half | Agility, Balance, Reactions | 4 / 15 | Magician signature (level 10) |
| 11 | Ankle Breaker | Fake shot to beat an opponent in the attacking third | Balance, Ball Control, Dribbling | 5 / 20 | Magician signature (level 45) |
| 12 | One, Two | Do a Pass and Go in the opponent's half | Acceleration, Balance, Ball Control | 5 / 20 | Magician spec 31 (Magician+) |
| 13 | Cut and Shoot | Shoot after entering the box from the wing | Curve, Finishing, Shot Power | 4 / 20 | Magician spec 32 (Hotshot) |
| 14 | Silver Platter | Give your teammate a short boost to Composure, Finishing, and Ball Control when receiving your pass in the box. | Composure, Finishing, Ball Control | 5 / 20 | Magician spec 33 (Invader) |
| 15 | Bail Out | Knock-on past an opponent in the attacking wing | Acceleration, Agility, Ball Control | 4 / 20 | Spark signature (level 10) |
| 16 | Cut Back Specialist | Passes after entering the box from the wing | Short Passing, Crossing, Vision | 4 / 20 | Spark signature (level 45) |
| 17 | Twinkle Toes | Skill Move past an opponent on the attacking wing | Acceleration, Agility, Sprint Speed | 5 / 20 | Spark spec 28 (Spark+) |
| 18 | Selfless | Skill Move past an opponent in the opponent's half | Curve, Composure, Short Passing | 5 / 20 | Spark spec 29 (Joker) |
| 19 | Stunning Shooter | Skill Move past an opponent in the attacking third | Curve, Finishing, Shot Power | 5 / 20 | Creator spec 27 (Sniper); Spark spec 30 (Ace) |
| 20 | Grasshopper Passer | Dinked Passes in the opponent's half | Ball Control, Short Passing, Vision | 4 / 10 | Creator signature (level 10) |
| 21 | Bullseye Passer | Precision Passes in the middle third | Curve, Long Passing, Short Passing | 5 / 15 | Creator signature (level 45) |
| 22 | Assistant | Through Passes in the opponent's half | Finishing, Balance, Ball Control | 4 / 20 | Creator spec 25 (Creator+) |
| 23 | Air Mail | Crosses from the attacking wings | Curve, Long Passing, Crossing | 4 / 15 | Creator spec 26 (Architect) |
| 24 | Solo Shooter | Shots after dribbling into the box from the middle | Finishing, Shot Power, Reactions | 4 / 20 | (disabled 14) signature (level 45) |
| 25 | Fly Trap | Shield after an interception in the middle third | Strength, Balance, Ball Control | 5 / 15 | Maestro signature (level 10) |
| 26 | Eagle Eyes | Receive a pass in the defensive half | Long Passing, Vision, Ball Control | 5 / 15 | Maestro signature (level 45) |
| 27 | Turn Over Specialist | Successful Stand Tackle in the defensive half | Short Passing, Long Passing, Vision | 5 / 15 | (disabled 15) signature (level 10) |
| 28 | Box Crash | Enter the opponent's box from the middle | Finishing, Composure, Volleys | 5 / 20 | (disabled 14) signature (level 10) |
| 29 | Foot in and Run | Successful Strong Stand Tackle in the defensive half | Stamina, Reactions, Acceleration | 6 / 20 | Maestro spec 24 (Heartbeat) |
| 30 | Press and Pass | Win the ball in the defensive half | Short Passing, Reactions, Vision | 5 / 15 | Recycler signature (level 10); (disabled 15) signature (level 45) |
| 31 | Physical Passer | Shield the ball from an opponent in the defensive half | Balance, Short Passing, Aggression | 5 / 15 | Recycler signature (level 45) |
| 32 | Hard and Fast | First-time Driven Passes in the defensive half | Short Passing, Vision, Long Passing | 4 / 15 | Recycler spec 19 (Recycler+) |
| 33 | Heart | Successful Stand Tackle in the defensive half | Aggression, Strength, Acceleration | 5 / 20 | Recycler spec 20 (Driver) |
| 34 | Quick Fix | Get a boost in Acceleration, Standing Tackle, and Strength when your team loses the ball in the middle third. | Acceleration, Standing Tackle, Strength | 6 / 20 | Recycler spec 21 (Thief) |
| 35 | Tracker | Jockey near a dribbler in the defensive half | Interceptions, Reactions, Ball Control | 5 / 20 | Disruptor signature (level 10) |
| 36 | Presser | Win the ball in the defensive half | Short Passing, Vision, Balance | 5 / 15 | Disruptor signature (level 45) |
| 37 | Raider | Enter the opponent's box from the middle | Finishing, Shot Power, Reactions | 5 / 20 | Maestro spec 23 (Crasher); (disabled 15) spec 44 |
| 38 | Give and GOOO | Do a Pass and Go in the middle third | Dribbling, Sprint Speed, Agility | 5 / 20 | Disruptor spec 14 (Destroyer); Maestro spec 22 (Maestro+) |
| 39 | Workhorse | Get a boost in Strength, Aggression, and Standing Tackle when your team loses the ball in the middle third. | Strength, Aggression, Standing Tackle | 6 / 20 | Disruptor spec 15 (Anchor) |
| 40 | High Speed Crosser | Crosses while at full sprint on the attacking wing | Agility, Crossing, Curve | 5 / 15 | Marauder signature (level 10) |
| 41 | Tackle and Run | Successful Stand Tackle on the defensive wing | Acceleration, Agility, Sprint Speed | 5 / 15 | Marauder signature (level 45) |
| 42 | On the Move | Do a Pass and Go in the defensive half | Balance, Acceleration, Reactions | 5 / 20 | Marauder spec 16 (Marauder+); (disabled 14) spec 41 |
| 43 | Wing Burner | Knock-on past an opponent in the attacking wing | Acceleration, Agility, Sprint Speed | 4 / 20 | Marauder spec 17 (Speedster) |
| 44 | Wide Recovery | Team loses ball while you are in the defensive wing, | Balance, Sprint Speed, Ball Control | 4 / 20 | Disruptor spec 13 (Disruptor+); Marauder spec 18 (Athlete) |
| 45 | Restarter | Successful Stand Tackle in the defensive half | Long Passing, Short Passing, Vision | 5 / 15 | Progressor signature (level 10) |
| 46 | Goalkeepers Favourite | Receive a pass from GK in the defensive third | Long Passing, Short Passing, Vision | 4 / 15 | Progressor signature (level 45) |
| 47 | Wall Bounce | Intercept the ball in the defensive half | Long Passing, Short Passing, Vision | 5 / 20 | Progressor spec 7 (Progressor+) |
| 48 | Unexpected Forward | Dribble into the attacking third | Ball Control, Composure, Dribbling | 4 / 20 | Progressor spec 8 (Pioneer); (disabled 15) spec 43 |
| 49 | Last Player Back | Be the last player back in the defensive half | Acceleration, Sliding Tackle, Standing Tackle | 5 / 20 | Progressor spec 9 (Janitor) |
| 50 | Shuffler | Jockey near the dribbler in the defensive half | Aggression, Balance, Reactions | 5 / 20 | Boss signature (level 10) |
| 51 | Box Controller | Clear the ball from the defensive box | Jumping, Reactions, Heading Accuracy | 4 / 10 | Boss signature (level 45) |
| 52 | Physical Tackle Specialist | Physical Tackle in the defensive third | Strength, Vision, Aggression | 4 / 15 | Boss spec 10 (Boss+); (disabled 15) spec 45 |
| 53 | Sweeper | Be the last player back in the defensive half | Defensive Awareness, Balance, Interceptions | 5 / 20 | Boss spec 12 (Capitano) |
| 54 | Old School | Successful Slide Tackle in the middle third | Composure, Sliding Tackle, Aggression | 5 / 20 | Boss spec 11 (Enforcer) |
| 55 | Back Option | Receive a Ground Pass in the defensive half | Short Passing, Ball Control, Vision | 5 / 20 | Sweeper Keeper signature (level 10) |
| 56 | Rush Specialist | Rush the dribbler in the box | Acceleration, Aggression, Reactions | 6 / 20 | Sweeper Keeper signature (level 45) |
| 57 | Box Defender | Successful Hard Slide Tackle in the defensive third | Aggression, GK Reflexes, Strength | 4 / 20 | Sweeper Keeper spec 4 (Sweeper keeper+) |
| 58 | Distance Assister | Precision Passes in the defensive half | Curve, Long Passing, GK Kicking | 5 / 15 | Sweeper Keeper spec 5 (Launcher) |
| 59 | El Loco | Fake shot to beat an opponent in the defensive half | Agility, Balance, Ball Control | 5 / 25 | Sweeper Keeper spec 6 (Extra) |
| 60 | Low Shot Saver | Stop a Low Shot | Agility, GK Handling, GK Reflexes | 5 / 20 | Shot Stopper signature (level 10) |
| 61 | Ready to Act | Jockey when the dribbler is in the attacking third | GK Diving, Balance, GK Reflexes | 5 / 20 | Shot Stopper signature (level 45) |
| 62 | Quick Recovery | Successfully save a shot | Reactions, GK Positioning, GK Diving | 6 / 25 | Shot Stopper spec 1 (Shot stopper+) |
| 63 | Boxer | Punch the ball | GK Positioning, GK Diving, Agility | 4 / 20 | Shot Stopper spec 2 (Spider) |
| 64 | Anticipator | Instant Save when near the dribbler | Vision, GK Reflexes, GK Handling | 4 / 20 | Shot Stopper spec 3 (Octopus) |

- **Shared perks.** Three perks are carried by two specializations each `[GAME]`:
  - Stunning Shooter: Sniper and Ace;
  - Give and GOOO: Destroyer and Maestro+;
  - Wide Recovery: Disruptor+ and Athlete.
- **Perks no live build can get.** Solo Shooter, Turn Over Specialist and Box Crash belong only to the disabled archetypes 14 and 15 `[GAME]` + `[ANALYSIS]`.

## Text vs data mismatches

For five perks, the in-game description names a different attribute from the asset the perk most likely uses. Where they disagree, the data is what applies in a match `[ANALYSIS]`.

| Perk | In-game text says | Asset (data) gives | Note |
|---|---|---|---|
| Physical Shooter (Target, level 45) | Strength, Shot Power, Balance | Strength, Shot Power, **Aggression** (`shieldandshoot`) | |
| Blind Passer (Roamer) | Finishing, Balance, Composure | **Vision, Short Passing, Curve** (`passer180`) | The text repeats 6th Sense's, most likely a copy error `[ANALYSIS]` |
| Grasshopper Passer (Creator, level 10) | Ball Control, Short Passing, Curve | Ball Control, Short Passing, **Vision** (`dinkmaster`) | |
| Box Crash (disabled archetype) | Finishing, Composure, Vision | Finishing, Composure, **Volleys** (`boxcrash`) | Not in any live build |
| Wall Bounce (Progressor+) | Balance, Curve, Short Passing | **Long Passing, Short Passing, Vision** (`interceptandpass`) | Matched by trigger only (intercept, then pass), so it is the least certain match `[ANALYSIS]` |

## For a Finisher striker

All rows are `[GAME]` except the last column, which is `[ANALYSIS]`.

| Perk | When you have it | Trigger | +5 to | Lasts / cooldown | Use for a VPG striker |
|---|---|---|---|---|---|
| Fake to Real | always (level 10) | fake shot in the box | Finishing, Shot Power, Composure | 5 s / 20 s | The only way to get +5 Finishing on demand: fake shot, then a real shot within 5 s |
| 1v1 Master | always (level 45) | 1v1 with the keeper | Ball Control, Agility, Balance | 4 s / 15 s | Better touches and turns when through on goal. No shooting attribute |
| 6th Sense | Finisher+ | shot with back to goal in the attacking third | Finishing, Balance, Composure | 5 s / 20 s | The boost starts when you shoot. So it probably helps a follow-up shot or rebound, not the shot that triggered it (not found) |
| First Time Finisher | Hunter | first-time shot in the box | Composure, Shot Power, Balance | 3 s / 15 s | Same timing problem as 6th Sense, and no Finishing in it |
| Turnover Finisher | Presser | win possession in the attacking third | Finishing, Composure, Curve | 6 s / 20 s | The longest Finishing boost of any Finisher perk. Fits a striker who counter-presses (counter-pressing strikers are noted in `04_tactics_team_play/VPG_FORMATIONS_back4_vs_352.md`) |

- **Key open question:** does a perk triggered by a shot boost that same shot? The data gives no order of activation. If it doesn't, 6th Sense and First Time Finisher do little for the shot itself. The perk comparison would then favour Turnover Finisher (Presser), or keeping Finisher+ for its Chip Shot+ rather than its perk `[ANALYSIS]`.
- **The PlayStyle+ should still decide the specialization;** the perk is a small extra on top. See `FINISHER_BUILD.md`, "Finisher+ or no specialization?".
- **Perks and the archetype cap.** Perk boosts are in-match boosts. Like facilities, they most likely add on top of the bought value and can pass the archetype cap, up to 99 `[ANALYSIS]` (`in-match-value-and-specialization-rule.md`).

## Other perk text in the files (not FC 27 Clubs perks)

- **What it is.** The loc also has `PerkName_*` and `IWL_PerkDesc_*` strings, such as Poacher, Clutch Finisher, Distance Shooter and Tireless Runner `[GAME]`.
  - They describe perks that grant traits, for example "Grants the Second Wind and Solid Player Traits".
  - They come from the older Pro Clubs player-growth system (`research/attr/legacy/.../playergrowth`). `ATTRIBUTE_COSTS.md` notes that system is not FC 27's.
- **Why they don't count.** They aren't in the FC 27 `perks` table `[GAME]` + `[ANALYSIS]`, so don't mix them up with the 65 perks above.

## Confidence and gaps

**Confidence:**

- **High:**
  - Boost sizes, durations and cooldowns: read directly from the data.
  - The archetype and specialization mapping: two independent sources agree on all 39 specializations.
- **Medium:** the asset matches for the five perks under [Text vs data mismatches](#text-vs-data-mismatches).

**Gaps:**

- **Live values.** EA's servers could override these values, as they do AP costs. Nothing suggests they do, but nobody has measured them in game.
- **Trigger conditions.** The exact conditions are in code, not data: zone sizes, when the "short boost" starts, and whether the triggering action itself benefits. The `perks_trigger` assets hold only zone and 1v1 settings.
- **Stacking.** Whether perks stack with each other, or re-trigger during the cooldown. The cooldown suggests they don't.
- **The 99 limit.** Whether a perk can push a value past 99. Probably not, since 99 is the in-match limit (`in-game-confirmations-2026-11.md`).
- **`perks.typeid`.** What this column means.
