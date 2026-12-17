---
id: long-term-fatigue-model
title: "Long-term fatigue in 11v11 Clubs: the data model and what it means for a pro"
scope: fc27-clubs-11v11-competitive
topics: [fatigue, stamina, relentless, sprint-speed, team-tactics, clubs-mode, injuries]
game_version: "FC 27 game files from Steam build 27.0.9287213 (TU 1.1.0); EA notes to 2026-11-03"
sources: [game-files, ea-official, user, vod, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  How fatigue is modelled in the FC 27 game files: two meters (long-term and short-term), how Stamina
  and Relentless change them, how strongly tiredness hits attributes and sprint speed, Clubs-specific
  multipliers, and team-tactic fatigue costs. Pulls together fields the collection hadn't decoded
  and links to the patch history (long-term fatigue back in 11v11 since TU 1.0.1) without repeating it.
related: [attributes, playstyles, in-match-attribute-modifiers, clubs-coverage-map]
---

# Long-term fatigue in 11v11 Clubs

## Answer first

- **Long-term fatigue is on in 11v11 Clubs and hits your own pro.**
  - EA reintroduced it in TU 1.0.1: "increased the impact of fatigue on long-term player stamina" in The Grounds 11v11 `[EA]`.
  - The user confirmed in game that it hits your own pro `[USER]`.
  - The history is in `10_patches_and_versions/TITLE_UPDATES.md` and `GAMEPLAY_CHANGES_FC26_TO_FC27.md` §5. Not repeated here.
- **There are two meters** `[GAME]` (`gp_playerattribute_attributes`, Competitive):
  - **long-term fatigue**, which builds over the match and barely recovers;
  - **short-term fatigue**, the sprint meter, which drains and refills.
  - Stamina slows both; Relentless speeds recovery. The tables are already in `ATTRIBUTES.md` (Stamina) and `PLAYSTYLES.md` (Relentless).
- **The cost of being tired is back-loaded** `[GAME]`. `ATTR_FatigueEffectTbl`, most likely how much of the fatigue penalty applies at each fatigue level `[ANALYSIS]`:

  | Fatigue (0 = fresh, 1 = exhausted) | 0.0–0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
  |---|---|---|---|---|---|---|---|---|---|
  | Penalty share | 0 | 0.025 | 0.06 | 0.13 | 0.21 | 0.31 | 0.45 | 0.65 | 1.00 |

  Up to about 30 % fatigue you lose almost nothing; past 70 % the penalty climbs steeply.
- **A tired pro's sprint is much slower.** `ATTR_SprintSpeedFatiguedTblMinMax` is [0.33, 0.375], against the normal sprint range `ATTR_SprintSpeedTblMinMax` [0.42, 0.53] `[GAME]`. At full fatigue, the top of the sprint range falls by about 29 % (0.53 → 0.375) `[ESTIMATE]`. The estimate assumes the two ranges are the same units and are blended by the effect table above.
- **On disk, Clubs has its own multipliers but they are switched off:** `clubsLongTermFatigueModifier` 0.5, `clubsShortTermFatigueModifier` 1.075, `EnableClubFatigueBehavior` False `[GAME]`.
  - If EA's server turned that switch on with TU 1.0.1, Clubs players would tire long-term at half the normal rate and short-term 7.5 % faster `[ANALYSIS]`. That is a hypothesis; it hasn't been measured.
  - The installed files are from TU 1.1.0, which is after TU 1.0.1, and they still say False. So the live change is server-side or in code `[ANALYSIS]`.

## Fields the collection hadn't decoded

All `[GAME]`, `gp_playerattribute_attributes` (Competitive). Axes aren't labelled; the meanings are `[ANALYSIS]`.

| Field | Shape | Most likely meaning |
|---|---|---|
| `ATTR_LongTermFatigueIncreaseRate` | S-curve, x 0–1 → y 0 to 0.88: flat to 0.2, steep from 0.3 to 0.75, flat again near 0.85 | How fast long-term fatigue builds against exertion (for example sprint share or speed). Jogging adds almost nothing; hard running adds most of it |
| `ATTR_ShortTermFatigueIncreaseRate` | x 0–1 → y −0.099 to +0.102; crosses 0 at about x = 0.55 | Below about 55 % effort the sprint meter refills (negative); above it, it drains |
| `ATTR_FatigueLongTermAffectOnShort` | x 0–1 → y 0.57 to 1.0; rises fastest between 0.4 and 0.66 | How long-term fatigue limits the sprint meter. The more tired you are long-term, the less of the sprint meter comes back |
| `ATTR_FatigueModifier` | linear, 0.5 → 1.0 over x 0–1 | A general fatigue scale, input unknown |
| `fixedLongTermFatigueModifier` / `fixedShortTermFatigueModifier` | 0.9 / 0.95 | Global scales on the two meters |
| `ATTR_LongTermFatigueSpeedFactor` | 0.95 (Authentic 0.85) | How much long-term fatigue cuts speed |
| `ATTR_ShortTermFatigueSlowdownThreshold` / `...SlowdownRate` | 0.84 / 0.25 | Once the sprint meter is 84 % used, you slow at rate 0.25 |
| `fatigueModifierForPressureTactics` | 6.5 | Fatigue cost of the pressing team tactic ("Constant Pressure") |
| `fatigueModifierForBallOverloading` | 4 | Fatigue cost of overloading the ball side |
| `fatigueModifierForPartialTeamPress` | 1.4 | Fatigue cost of a partial team press |
| `maxFatigueModifierForPressureTypes` | 8 | Cap on those tactic costs |
| `DisableFatigueOnControlledPlayer` | True (Authentic False) | Overridden live: the user's pro does tire `[USER]` |

**Team tactics** `[ANALYSIS]`:

- The in-game tactic text warns that constant pressure leaves players "increasingly fatigued, leading to them being pushed out of position" (`tm_DefenceConstantPressureDescr`) `[GAME]`.
- With multipliers of 6.5 and 4, a pressing or overloading team setting is by far the biggest fatigue lever in the data.
- These modifiers most likely act on players run by the positioning AI, which includes your pro when you aren't controlling them. Whether they also hit a human-controlled player is Not found.

## What this means for a VPG pro and team

All `[ANALYSIS]` unless marked.

- **Stamina has a real price now.**
  - From 80 to 99 Stamina, the long-term fatigue rate falls from 1.00 to 0.765, and recovery rises from 0.90 to 0.995 (`ATTRIBUTES.md`, Stamina).
  - Because the penalty is back-loaded, slower fatigue keeps a pro below the steep 0.7+ zone for longer. That is worth most in the last 20 minutes.
- **Sprint less, not slower.** The long-term increase curve is flat at low effort and steep at high effort. Jogging back instead of sprinting saves far more long-term fatigue than its share of distance suggests.
- **Wide players and wing-backs pay most.** This matches the VOD-based formation notes: wing-back fatigue in a 3-5-2, and tired wide CAMs late on (`04_tactics_team_play/VPG_FORMATIONS_back4_vs_352.md`) `[VOD]`.
- **Relentless matters for your pro** `[USER]`. PlayStyle+ more than doubles the first recovery step (`PLAYSTYLES.md`, Relentless). For a Finisher, the Presser specialization (Relentless+) is the in-archetype route, at the cost of Chip Shot+ or First Touch+ (`FINISHER_BUILD.md`).
- **Injuries:** injury chance rises with fatigue, up to ×1.15 (`in-match-attribute-modifiers.md`). Whether injuries run in Clubs is Not found.

## Confidence and gaps

- **High:** fatigue is on and hits your pro (`[EA]` + `[USER]`), and the field values (read directly).
- **Medium:** the effect-table and sprint-range readings.
- **Low:** what the unlabelled curves take as input, and whether the Clubs multipliers are live.
- **Gaps:**
  - How big the TU 1.0.1 change was. EA didn't give numbers, and no on-disk field shows it.
  - What the 7 slots of `ATTR_FatigueRecoverAmount` index. Half-time or stoppage recovery is a guess.
  - Whether halftime fully or partly resets long-term fatigue.
  - Whether human pros can be substituted in 11v11. If not, fatigue can't be managed by subs, only by position swaps and work rate.
  - A field test: one pro's sprint speed (time over a fixed distance) at 0', 60' and 85' with set Stamina values.
