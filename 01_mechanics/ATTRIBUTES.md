---
id: attributes
title: "FC 27 attributes: what every attribute does"
scope: fc27-clubs-11v11-competitive
topics: [attributes, attribute-effects, pace, shooting, passing, dribbling, defending, physical, goalkeeping, weak-foot, height-weight, fatigue]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, ea-official, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  Per-attribute effects read from the installed FC 27 game data: rating tables, breakpoints and
  where each attribute stops paying. Answers 'what does attribute X do and where is it worth
  buying'. Older than the master doc on two points: fatigue on your own pro (now confirmed ON in
  game) and contact-speed notes; see CONFLICTS.
related: [attributes-binary-exe, playstyles, shooting, attribute-costs, key-facts-digest, in-match-attribute-modifiers]
ingested_from: "WR/ATTRIBUTES.md"
label_scheme: legacy (In data / Inferred / Community / In game / Not found); see _meta/GLOSSARY.md
---

# FC 27 attributes: what every attribute does

For **11v11 Pro Clubs, Competitive gameplay**. Authentic differences are side notes.

Source: the installed FC 27 PC game data (read-only), 2026-11-01. Companion files:

- [PLAYSTYLES.md](PLAYSTYLES.md): every PlayStyle in detail.
- [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md): what each point costs per archetype.
- [SHOOTING.md](SHOOTING.md): the full shot model.

## How to read this

**Labels.** Every claim has one:

| Label | Meaning |
|---|---|
| **In data** | I read the field and its numbers in the game files, and the field names the attribute. |
| **Inferred** | The numbers are in the data, but the field just says "Attribute". I matched it to an attribute from the asset name (for example, a curve in the cross asset → Crossing). |
| **Not found** | No tuning field for this exists in the data. The logic is in compiled code. |
| **Community** | Not in the data. An outside source, cited. |

**Rating tables.** The columns are your attribute rating. Most curves in the game are keyed by rating ÷ 100, and values between points are straight lines.

**Units.**

- Distances and heights are in **feet**. The field `Airflow_WindSpeedVsHeightAboveGroundFeet` names the unit, and the ball radius is 0.365 (a real ball is 0.36 ft).
- Speeds and times use game units that aren't labelled. Times are in **ticks**, the game's simulation step.

**What "lower is better" means.** Many effects are multipliers on difficulty, time or error. A value of 0.8 means 20 % less than the baseline.

**Biggest limitation.** Most shooting and passing curves are shared by several attributes and only say "Attribute". The code that picks which attribute feeds which curve isn't in the data. Where I say "Finishing / Long Shots / Volleys", that split comes from EA's attribute descriptions, not from a field.

---

## Quick table: where each attribute stops paying off

| Attribute | Best value per point | Flat or weak zone | Why (details below) |
|---|---|---|---|
| Sprint Speed | 75–95 | below 70; 95–99 | The curve is steepest between 80 and 90 (about 3.6× a point below 70). |
| Acceleration | 60–99, equal per point | below 60 | Linear from 60 to 100. |
| Finishing / Long Shots / Volleys | 41–99, equal per point | ≤ 40 does nothing | Linear error cut. Incoming-ball error has a jump at **90 → 91**. |
| Shot Power | 67–99 | below 67 | The speed penalty shrinks 2.5× faster per point above 67. |
| Composure | 80–90 for penalties | shots: linear | The penalty needle slows sharply between 80 and 90. |
| Curve | 70–80 | below 65 | Pass swerve jumps from 0.31 to 0.72 between 70 and 80. |
| Long Passing | 85–90 | ≤ 65 | Lob difficulty halves between 85 and 90. |
| Crossing | 80–95 | ≤ 70 | Cross spin rate rises from 0.45 to 1 between 80 and 95. |
| Positioning | 85–99 (AI runs only) | below 80 | Run reactions and smart runs only switch on at 80+. |
| Stamina | 80–99 | below 80 | The fatigue rate drops from 1.0 to 0.765 between 80 and 99. |
| GK Diving | 70–90 | ≤ 60 does nothing | Dive coverage goes from 0.2 to 0.9 between 70 and 90. |
| GK Reflexes | 65–90 | 90+ | The late-sight delay hits its floor of 2 ticks at 90. |
| GK Handling | 80–99 | ≤ 60 | The catch weight is steepest between 80 and 95. |

---

## Pace

### Acceleration

**In short:** how quickly you reach top speed after starting or turning. It's also one of the gates for Explosive / Lengthy acceleration types.

**Numbers (In data):** `gp_actor_movement` › `ATTR_SprintAcceleration`, used with `ATTR_SprintAccelerationTblMinMax` = [0.01333, 0.01667].

| Rating | Curve value | Acceleration per tick (min + value × range) |
|---|---|---|
| 50 | 0.26 | 0.01420 |
| 60 | 0.40 | 0.01467 |
| 65 | 0.475 | 0.01492 |
| 70 | 0.55 | 0.01517 |
| 75 | 0.625 | 0.01542 |
| 80 | 0.70 | 0.01567 |
| 85 | 0.775 | 0.01592 |
| 90 | 0.85 | 0.01617 |
| 91 | 0.865 | 0.01622 |
| 95 | 0.925 | 0.01642 |
| 99 | 0.985 | 0.01662 |

**Notes:**

- The curve is a straight line from 60 to 100 (+0.015 per point), so every point is worth the same there. Below 60 it is flatter (30 → 0.07, 40 → 0.15, 50 → 0.26), so points below 60 are worth a little less.
- The right-hand column assumes the curve value picks a point between the min and max. That is the usual pattern for these `TblMinMax` pairs, but the code isn't visible (**Inferred**).
- `ATTR_AccelerationShortTermFatigueReduction` is 0.25 at 0.8 and 0.40 at 0.95. Its X axis isn't named (**In data**, axis unknown).
- **Acceleration types** (`PreMatch/pm_playerattribute_accelcurvetype`, **In data**):
  - Explosive: Accel ≥ 80, Agility ≥ 65, Agility − Strength ≥ 10, height ≤ 183 cm.
  - Lengthy: Strength ≥ 65, Accel ≥ 40, Strength − Agility ≥ 4, height ≥ 185 cm.
  - What each type changes in the run is **Not found** in data.
- Height and weight change it at creation: taller or heavier → lower (see [Height and weight](#height-and-weight)).

**PlayStyles:**

- **Quick Step**: the burst-acceleration multiplier goes 1.6 (none) → 1.7 → 1.8 (PS+) on foot, 2 → 2.1 → 2.2 dribbling and 1.2 → 1.3 → 1.4 jockeying ([PLAYSTYLES.md](PLAYSTYLES.md#quick-step)).
- **Rush Out** (GK): +25 / +50 Accel while rushing.
- Unlock requirement for Rapid 75, Trickster 80, Quick Step 75 and Rush Out 80.

### Sprint Speed

**In short:** your top speed when sprinting.

**Numbers (In data):** `ATTR_SprintSpeed`, used with `ATTR_SprintSpeedTblMinMax` = [0.42, 0.53].

| Rating | Curve value | Top speed (min + value × range) | % of a 99 |
|---|---|---|---|
| 50 | 0.175 | 0.4393 | 83 % |
| 60 | 0.252 | 0.4477 | 85 % |
| 65 | 0.294 | 0.4523 | 86 % |
| 70 | 0.348 | 0.4583 | 87 % |
| 75 | 0.402 | 0.4642 | 88 % |
| 80 | 0.515 | 0.4767 | 90 % |
| 85 | 0.655 | 0.4920 | 93 % |
| 90 | 0.812 | 0.5093 | 96 % |
| 91 | 0.839 | 0.5123 | 97 % |
| 95 | 0.948 | 0.5243 | 99 % |
| 99 | 0.99 | 0.5289 | 100 % |

**Notes:**

- Value per point: about 0.00095 between 50 and 70, 0.0031 between 80 and 85, **0.0035 between 85 and 90**, 0.0030 between 90 and 95, then only 0.0012 between 95 and 99. The best zone for points is 75–95.
- As with Acceleration, the min/max blend is the usual pattern but **Inferred**.
- `ATTR_SprintSpeedShortTermFatigueReduction`: 0 up to 0.6, 0.2 at 0.8, 0.5 at 0.9, 1 at 1.0. Its X axis isn't named.
- Jog speed is a flat 0.3 for everyone (`ATTR_JogSpeed`; Authentic 0.25).

**PlayStyles:**

- **Rapid**: no extra sprint speed. It adds +0.03 / +0.05 to the sprint-dribble slowdown rate (in the same direction as a higher rating) and makes the sprint-dribble animation faster (×0.97 / 0.94). See [PLAYSTYLES.md](PLAYSTYLES.md#rapid).
- **Technical**: controlled sprint (slow-sprint dribble) +0.05 / +0.075. This is the only dribble speed boost from a PlayStyle.
- **Rush Out** (GK): +25 / +50.
- Unlock requirement for Rapid 80 and Quick Step 80.

---

## Shooting

### Finishing, Long Shots and Volleys (shot accuracy)

**In short:** how much the game shrinks the error on your shots. EA describes Finishing as shots inside the box, Long Shots as outside, and Volleys as balls in the air. The data has one set of error curves per shot type, all keyed by an unnamed "Attribute".

**Numbers (In data, attribute Inferred):** `gp_kickerror_passshotcontexteffectshot*` › `*_Attribute_ReduceRate`. Each value is the share of that difficulty you keep, so lower is better.

| Rating | General error (body angle, distance, animation, pressure) | Incoming ball (pass speed and angle) | Ball height, first-time shot | Ball height, not first-time | Your own running speed |
|---|---|---|---|---|---|
| ≤ 40 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| 50 | 0.933 | 0.950 | 0.917 | 0.967 | 0.950 |
| 60 | 0.867 | 0.899 | 0.833 | 0.933 | 0.900 |
| 65 | 0.833 | 0.874 | 0.792 | 0.917 | 0.875 |
| 70 | 0.800 | 0.849 | 0.750 | 0.900 | 0.850 |
| 75 | 0.767 | 0.823 | 0.708 | 0.883 | 0.825 |
| 80 | 0.733 | 0.798 | 0.667 | 0.867 | 0.800 |
| 85 | 0.700 | 0.773 | 0.625 | 0.850 | 0.775 |
| 90 | 0.667 | 0.748 | 0.583 | 0.833 | 0.750 |
| **91** | 0.660 | **0.640** | 0.575 | 0.830 | 0.745 |
| 95 | 0.633 | 0.611 | 0.542 | 0.817 | 0.725 |
| 99 | 0.607 | 0.582 | 0.508 | 0.803 | 0.705 |

**Notes:**

- **Nothing happens at 40 or below.** Above 40 the general curve is a straight line, −0.67 % per point. There is no "sweet spot" except one:
- **The 90 → 91 jump.** For driven, low driven and trivela shots off an incoming ball, the incoming-ball reduction drops from 0.748 to 0.640 in one point. No other curve has a step like this.
- **First-time shots get more out of the attribute on ball height.** At 99 the first-time ball-height error is halved (×0.508); a shot after a touch keeps ×0.80. Power, chip and header shots have no first-time ball-height curve.
- **The vertical-speed reduction** (ball rising or dropping at contact) uses the same values as the first-time ball-height column (×0.5 at 100; finesse ×0.7).
- **Per shot type** (×N = value at 100):
  - Balance context: shots ×0.6, headers ×0.3.
  - Kick angle: ×0.6 (finesse 0.7, header 0.75).
  - Ball height: power / chip / header ×0.5, others ×0.8.
  - Incoming ball: finesse is already 0.75 at 70 and 0.7 at 100; power / chip / header 0.7.
- **Force-in-net clamp** (`gp_kickerror_balltoucheffect` › `ForceInNetClampRateVsAttribute`, attribute unnamed):

  | Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | Clamp | 0 | 0 | 0.458 | **0.915** | 0.924 | 0.932 | 0.941 | 0.95 | 0.978 | 1 |

  It switches on between 60 and 70, then barely grows. Most likely it pulls near-miss shots back onto the frame. How it is applied is **Not found**.
- `GKAvoid` and `PrefLeftRight` clamps (same asset): 60 → 0, 70 → 0.5, 80 → 0.8, 90 → 0.95, 99 → 1.
- How the reduced difficulties add up, the error cone, and every context are in [SHOOTING.md](SHOOTING.md).
- **OVR share:** Finishing is 18 % of ST OVR, 11 % CF, 10 % W. Long Shots 3–5 %. Volleys 2 % of ST.
- **Face stat:** SHO = 0.45 Finishing + 0.20 Long Shots + 0.20 Shot Power + 0.05 Positioning + 0.05 Volleys + 0.05 Penalties.

**PlayStyles:**

- Finishing is required for Finesse 75, Power Shot 80, Low Driven 75 and Gamechanger 75.
- Long Shots is required for Power Shot 80.
- Volleys is required for Acrobatic 75.
- The shot PlayStyles multiply the total difficulty. For example, Finesse is ×0.95 / 0.9 and Chip is ×0.5 / 0.25 ([PLAYSTYLES.md](PLAYSTYLES.md)).

### Shot Power

**In short:** how fast your shots travel. Low Shot Power takes speed off every shot; high Shot Power removes most of that penalty.

**Numbers (In data, attribute Inferred from the field name and EA's description):** `gp_kickshot_*` › `SHOT_Normal_AttributeSpeedReductionGraph`. It is the speed taken off the shot, so lower is better.

| Rating | Laced (normal) shot | Power shot | Finesse shot |
|---|---|---|---|
| 50 | −2.29 | −4.50 | −0.90 |
| 60 | −2.11 | −4.25 | −0.60 |
| 65 | −2.02 | −4.12 | −0.45 |
| 70 | −1.84 | −4.00 | −0.30 |
| 75 | −1.61 | −3.73 | −0.25 |
| 80 | −1.38 | −3.45 | −0.20 |
| 85 | −1.14 | −3.18 | −0.15 |
| 90 | −0.907 | −2.90 | −0.10 |
| 91 | −0.86 | −2.85 | −0.09 |
| 95 | −0.672 | −2.43 | −0.05 |
| 97 | −0.579 | −2.13 | −0.03 |
| 99 | −0.485 | −1.57 | −0.01 |

**Notes:**

- A full-power laced shot's base speed is 28.875 (`SHOT_NearSpeedGraph` at full power). At 99 Shot Power you keep 98 % of it; at 50 you keep 92 %.
- The laced curve is `0.2 → 2.84, 0.67 → 1.98, 1.0 → 0.44`. The penalty drops 0.018 per point below 67 and **0.047 per point above 67**, so points above 67 are worth about 2.5× more.
- Power shots: `0.3 → 5, 0.5 → 4.5, 0.7 → 4, 0.913 → 2.83, 0.966 → 2.26, 1 → 1.29`. From 91 to 99 the penalty almost halves. The steepest part is 97 → 99 (0.28 per point), then 91 → 97 (0.11 per point).
- Semi-assisted laced shots (`shootinglace_semi`) use the same curve with two extra points, (0.815, 1.51) and (0.932, 0.93). That makes semi slightly worse in the 80s and 90s (−1.09 at 90, −0.66 at 97) and the same at 99.
- **Shot Power changes only ball speed.** No launch-angle, spin or error field in the shot data takes it: launch angle and topspin come from the power-bar graphs, which no attribute scales. A faster ball also has less time to dip, so if anything high Shot Power makes a shot dip slightly *less* over the same distance (**Inferred** from the flight model; the game's exact Magnus formula isn't in the data).
- What the top points buy (costs **Community**: Pro Clubs HQ, tier C as for the Finisher): 90 → 97 costs 160 AP for +0.33 laced speed (+1.2 %) and +0.77 power-shot speed (+3 %); 97 → 99 costs 85 AP for +0.09 laced (+0.3 %) and +0.56 power-shot speed (+2 %).
- Chip shots have no attribute speed penalty (flat 0).
- `lacespecific` › `AttributeEffectByContactSpeed`: contact speed 20 → 0.82, 23 → 1. The attribute effect is scaled down on slow contacts. Power shots use a flat 1.
- OVR: 10 % of ST, 5 % of CF.

**PlayStyles:**

- Required for Power Shot 75, Dead Ball 80 and Low Driven 80.
- Since FC 27, Low Driven no longer adds speed. Its speed scalar is a flat 1 in the data, which matches EA's FC 27 Deep Dive (**Community**: EA).

### Penalties

**In short:** penalty power and accuracy.

**Numbers (In data, attribute Inferred, penalty asset):** `gp_setplayshot_pk*` › `SETPLAY_SHOT_AttributePowerMapping` and `SETPLAY_SHOT_AttributeErrorMapping`.

| Rating | Power (share of max) | Error (lower is better) |
|---|---|---|
| 50 | 0.75 | 0.990 |
| 60 | 0.77 | 0.968 |
| 70 | 0.79 | 0.934 |
| 75 | 0.80 | 0.918 |
| 80 | 0.85 | 0.901 |
| 85 | 0.90 | 0.881 |
| 90 | 0.933 | 0.819 |
| 95 | 0.967 | 0.758 |
| 99 | 0.993 | 0.709 |

**Notes:**

- Both curves gain most above 75 (power) and 85 (error).
- On penalties, Composure controls the needle (see [Composure](#composure)).
- **Two more error layers** in the same assets (`pk`, `pkchip`, `pkfinesse`, **In data**; x axes unnamed, most likely input power, and the attribute most likely Penalties, both **Inferred**). Each blends a low-attribute curve into a high-attribute curve, with the blend running linearly from 0 to 1 by attribute:

  | Curve | x 0 | 0.1 | 0.41 | 0.5 | 0.72 | 0.82 | 0.99 | 1.0 |
  |---|---|---|---|---|---|---|---|---|
  | Power error, low attribute | 1 | | 0.84 | | 0.50 | | 0.2 | 2 |
  | Power error, high attribute | 1.5 | 0.023 | | 0.085 | | 0.36 | 0.65 | 2 |
  | Random aim error, low attribute | 0 | 0 (to 0.2) | | 0.07 | 0.10 (0.75) | | 0.13 | 0.8 |
  | Random aim error, high attribute | 0.44 | | 0.47 (0.24) | 0.54 | 0.69 (0.75) | 0.85 (0.88) | | 0.9 |

  The aim blend stays at 0 up to attribute 45, then rises to 1 at 100. Every curve jumps at x = 1, so a completely full bar is punished. A high-attribute taker has almost no power error over most of the bar. Why the high-attribute aim curve is larger is **Not found**.
- **Run-up** (`gp_setplay_penaltykick`, attribute unnamed): from 70 to 100 the allowed inside run-up angle widens 45° → 90°, the outside one 5° → 30°, and an angle-scale bonus grows 0 → 0.5. Below 70 there is no bonus.
- Penalties isn't in any OVR. It is 5 % of SHO.

**PlayStyles:** none require it.

### Positioning

**In short:** when and where your player makes runs **while the AI controls them**. On a Pro you control all match, its main real effect is OVR (13 % of ST and CF).

**Numbers (In data, attribute Inferred from the asset name):** `gp_positioning_attacking_attributes` › `attackingReactionTimeNoFatigue`. These are ticks before the AI reacts, so lower is better.

| Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 91 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Run reaction (ticks) | 16 | 15 | 14.5 | 14 | 13 | 12 | 10 | 8 | 7.2 | 4 | 0.8 |

**Notes:**

- `runTiming`: 0 below 80, 0.5 at 90, 1 at 99.
- Smart-run switches by rating:
  - 80: `openUpToSpaceThreshold`, `dropToMfRoleThreshold`;
  - 90: `intellegentCFThreshold`, `fakeCrossRunThreshold`, `useTargetTimeDiffForRunThroughThreshold`.
- No shooting field uses it.

**PlayStyles:** none require it.

---

## Passing

### Vision

**In short:** which passes the assist "sees" and how wide the pass-assist fan is. It does nothing for shots.

**Numbers (In data):** `gp_kickpass_passing` › `PASS_VisionAtMaxComplexityVsAttribute` and `PASS_FanScalarVsVision`.

| Rating | Complex passes seen | Assist fan width |
|---|---|---|
| 50 | 0 | 0.498 |
| 60 | 0 | 0.645 |
| 65 | 0.05 | 0.718 |
| 70 | 0.10 | 0.770 |
| 75 | 0.15 | 0.808 |
| 80 | 0.30 | 0.846 |
| 85 | 0.45 | 0.885 |
| 90 | 0.70 | 0.923 |
| 95 | 0.85 | 0.962 |
| 99 | 0.97 | 0.992 |

**Notes:**

- "Complex passes seen" does nothing up to 60, then gains most between 80 and 90.
- The fan curve has diminishing returns above 70.
- Two more fan curves in the same asset take an **unnamed** attribute (**In data**; which passing attribute is **Not found**):
  - `PASS_FanScalarVsAttribute` (x is 0–100): 0.35 at 40, 0.41 at 62, 0.56 at 75, 0.75 at 83, 0.82 at 90, 0.86 at 100. Most of the gain is between 70 and 85.
  - `PASS_FanOpennessScalarVsAttribute`: 0 up to 55, 0.1 at 60, 0.35 at 70, 0.65 at 80, 0.9 at 90, 1 from 95.

**PlayStyles:**

- Required for Finesse 80, Incisive 75, Long Ball 85, Long Throw 75 and Far Throw 75.
- Vision is the main reason a striker needs points here: Finesse Shot needs Vision 80.

### Crossing

**In short:** how much spin and shape your crosses get.

**Numbers (In data, attribute Inferred, cross asset):** `gp_kickpass_cross` › `PASS_CrossSpinRateVsAttribute`.

| Rating | 50 | 70 | 80 | 90 | 95+ |
|---|---|---|---|---|---|
| Cross spin rate | 0.10 | 0.225 | 0.45 | 0.80 | 1.0 |

**Notes:**

- The gain is concentrated between 80 and 95.
- Cross accuracy itself shares the pass error system. No separate crossing-accuracy field was found.

**PlayStyles:**

- **Whipped Pass**: cross spin ×1.1 / 1.2, +0.02 / +0.05 attribute boost, and faster lofted crosses.
- Required for Dead Ball 80 and Whipped 80.

### Short Passing

**In short:** accuracy, speed and travel time of ground passes.

**Numbers (In data):**

- `PASS_SpeedReduceRateByAttr` 0.25 and `PASS_TravelTimeReduceRateByAttr` 0.15: up to 25 % of the pass-speed penalty and 15 % of the travel time scale with the attribute.
- Dink rate (`PASS_DinkRateVsAttribute`, attribute unnamed):

| Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|
| Dink rate | 0 | 0.188 | 0.285 | 0.393 | 0.5 | 0.603 | 0.701 | 0.797 | 0.898 | 0.98 |

**PlayStyles:**

- **Tiki Taka** and **Pinged Pass** change ground-pass difficulty and speed.
- Required for Pinged 80 and Tiki Taka 75.

### Long Passing

**In short:** lobbed passes and through balls.

**Numbers (In data):**

- `PASS_ThroughAttributeEffect`.
- `gp_kickerror_passprecision` › `LOB_AttributeToDiffMultiplier` (difficulty ×, lower is better).

| Rating | Through-ball effect | Lob difficulty |
|---|---|---|
| 50 | 0 | 1.00 |
| 60 | 0 | 1.00 |
| 70 | 0.10 | 0.952 |
| 75 | 0.15 | 0.892 |
| 80 | 0.20 | 0.827 |
| 85 | 0.308 | 0.68 |
| 90 | 0.458 | **0.36** |
| 95 | 0.763 | 0.233 |
| 99 | 0.964 | 0.207 |

**Notes:**

- Lob difficulty more than halves between 85 and 90. That's the best 5 points on the curve.
- Authentic sets the lob over-hit scalar to 1 (Competitive 1.5).

**PlayStyles:** required for Incisive 80, Pinged 85, Long Ball 80, Whipped 75, Inventive 75 and Far Throw 75.

### Curve

**In short:** bend on passes, shots and free kicks.

**Numbers (In data):**

- `SwerveAbilityVsAttribute`.
- `PASS_ForceSwerve_CurveAttributeWeight` 0.6.
- Finesse-shot spin `finessespecific` › `SHOT_YawSpinScalarVsAttribute` (no PlayStyle row).

| Rating | Pass swerve | Finesse-shot spin (no PS) |
|---|---|---|
| 50 | 0.084 | about 0.55 |
| 60 | 0.105 | about 0.70 |
| 70 | 0.312 | 0.85 |
| 75 | 0.453 | about 0.875 |
| 80 | **0.72** | 0.90 |
| 85 | 0.787 | about 0.925 |
| 90 | 0.88 | 0.95 |
| 95 | 0.967 | about 0.975 |
| 99 | 0.993 | about 0.995 |

**Notes:**

- Pass swerve gains most between 70 and 80 (+0.41).
- Finesse spin points: 0 → 0.20, 40 → 0.40, 70 → 0.85, 100 → 1.0. Values marked "about" are interpolated between those points.
- Free kicks: `gp_setplay_ballaim_fkshot` › `CurveAttributeYawSpinMapping` 50 → 11, 87 → 20, 100 → 30 spin.
- Trivela spin vs attribute: 0 → 0.85, 80 → 1, 100 → 1.2. The attribute is unnamed.
- Curve is in no OVR (only 5 % of PAS).

**PlayStyles:**

- **Finesse Shot** moves the full-spin point: 100 (none) → 95 (PS) → 90 (PS+).
- Required for Finesse 80, Gamechanger 80, Incisive 80 and Inventive 80.

### FK Accuracy

**In short:** free-kick accuracy.

**Numbers:** **Not found.** The free-kick assets have power and curve mappings and the Dead Ball boosts, but no accuracy-vs-attribute curve. `gp_setplay_setplay` has `SETPLAY_FK_FinesseShotAttributeModifier` [2, 50, 3] and `SETPLAY_FK_PowerShotAttributeModifier` [4, 50, 3]; what the three numbers mean is **Not found**.

**Notes:** its only visible use is the Dead Ball unlock and 5 % of PAS.

**PlayStyles:**

- **Dead Ball**: set-piece curve, power and accuracy +0.15 / +0.2, and a longer aim preview.
- Required for Dead Ball 75.

---

## Dribbling and control

### Agility

**In short:** how sharply you turn and how well you stay on your feet when nudged.

**Numbers (In data):**

- `StumbleDribble_Deflection` weighs Agility, Balance and Dribbling ⅓ each. Max knock-off angle is 12° at ≤ 50, falling to 1° at 99.
- `StumbleDribble_AttributeGate_Threshold` 75.
- `ATTR_MinSkillFor45ComboTurns` 0.8: most likely 45° combo turns need 80 (the attribute isn't named).

**Notes:**

- Required for Explosive acceleration (Agility ≥ 65 and at least 10 above Strength).
- Taller → lower Agility at creation.

**PlayStyles:** required for Acrobatic 80, Jockey 75, Block 80, Trickster 75, Relentless 80, Footwork 80, Rush Out 75 and Far Reach 80.

### Balance

**In short:** how fast you recover from contact and stay upright.

**Numbers (In data):** `gp_kickerror_balance` › `ATTR_BalanceRecoveryRate` (higher is faster).

| Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|
| Recovery rate | 0.85 | 0.88 | 0.895 | 0.91 | 0.925 | 0.94 | 0.955 | 0.97 | 0.985 | 0.997 |

**Notes:**

- Stumble thresholds: light 0.15, medium 0.27, medium-strong 0.35, strong 0.5, very strong 0.68.
- The rest of the balance model (`gp_kickerror_balance`, **In data**; how the parts combine is **Not found**): base recovery `ATTR_BalanceRecoveryBaseRate` 0.03, a speed modifier ×1.25 (`ModifierBySpeed`), an action modifier 0.1 (`ModifierByAction`), a final modifier 0.05, and a contact-angle table `ModifierByAngle` [0, 0.1, 0.15, 0.18, 0.19, 0.18, 0.15, 0.1, 0] that peaks in the middle bin (most likely a side-on hit, **Inferred**). Dribbler resistance is 1 and keeper resistance 0.
- The shot error model has a "Balance" context: the shooter is off balance, reduced to ×0.6 for shots and ×0.3 for headers at 100. The field (`Balance_Attribute_ReduceRate`) doesn't say whether Balance or the shooting attribute does the reducing.
- Also in the stumble mix (see [Agility](#agility)).

**PlayStyles:** required for Anticipate 80, Technical 80, Enforcer 80 and Footwork 80.

### Reactions

**In short:** how fast you respond to the ball: loose balls, rebounds and deflections.

**Numbers (In data):** `gp_actor_movement` › `ATTR_ReactionTimeRate`.

| Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|
| Reaction rate | 0.90 | 0.92 | 0.93 | 0.94 | 0.95 | 0.96 | 0.97 | 0.98 | 0.99 | 0.998 |

**Notes:**

- The rate is linear (+0.002 per point) and starts at 0.8 at rating 0.
- `gp_playerattribute_reaction` › `REACTION_*`: perception increase 0.32–0.38; distance effect near 12 / far 21 ft.
- `readingTimeWeightByAttribute` (reading a ball's flight, attribute unnamed) may also be Reactions; see [Other systems](#other-systems-that-change-attributes-in-a-match).
- OVR: 8 % of ST, 11 % of GK.

**PlayStyles:**

- Required for Chip 75, Acrobatic 80, Tiki Taka 80, Block 80 and Far Reach 80.
- GK PlayStyles add +5 / +15 Reactions while active.

### Ball Control

**In short:** your first touch and how cleanly you trap passes.

**Numbers (In data, attribute Inferred, trap asset):** `gp_kickerror_trapcontexteffect` › `PlayerAttribs_GlobalDifficultyScalars`.

| Rating | ≤ 65 | 80 | 90 | 100 |
|---|---|---|---|---|
| Trap difficulty × | 1.0 | 0.95 | 0.90 | 0.80 |

**Notes:**

- Nothing happens until 65.
- `gp_kickerror_balltouch` › `ATTR_BallTouchDifficultyToMissRate{Min,Max}For{Min,Max}Attr`: at the hardest touches the miss rate is 0.97–1.0 at the lowest attribute and 0.61–0.8 at the highest.
- `DribbleTrapBallTargetExtraAngle` 0 → 55 (attribute unnamed).
- Authentic makes trapping harder under pressure: difficulty 0.8 → 1.25.
- OVR: 10 % of ST, 15 % of CF and CAM.

**PlayStyles:**

- **First Touch**: trap difficulty ×0.8 / 0.66.
- **Technical**: trap ball-target angle +5 / +10.
- Required for Chip 80, Tiki Taka 80, Technical 75, First Touch 75, Press Proven 80 and Enforcer 80.

### Dribbling

**In short:** how quickly dribble touches, turns and skill moves play out.

**Numbers (In data, attribute Inferred, field names):** `gp_actor_movement`, [11] arrays. Lower time is better.

| Rating | Dribble anim time | Turn time | Skill-move time |
|---|---|---|---|
| 50 | 0.95 | 1.00 | 1.00 |
| 60 | 0.90 | 0.99 | 0.97 |
| 70 | 0.85 | 0.975 | 0.936 |
| 75 | 0.835 | 0.962 | 0.918 |
| 80 | 0.82 | 0.95 | 0.90 |
| 85 | 0.80 | 0.931 | 0.88 |
| 90 | 0.78 | 0.913 | 0.86 |
| 95 | 0.76 | 0.894 | 0.84 |
| 99 | 0.744 | 0.879 | 0.824 |

**Notes:**

- `ATTR_DribbleInterruptDelay` 30 → 10.
- `DribbleControlledSprintSpeed`: 0.5 → 0.38, 0.6 → 0.40, 1 → 0.44 (attribute unnamed). Authentic: 0.4 / 0.45 / 0.46 / 0.5.
- Authentic: the skill-move curve ends at 0.9 instead of 0.82.
- **Dribble touch errors** (`gp_kickerror_dribblemissrate` and its over / under / upper / lower-hit versions, **In data**, x axis unnamed): four curves, low-attribute and "perfect"-attribute, each for low and high difficulty. At the top of the x axis: low attribute 1.0 (hard) / 0.09 (easy), perfect attribute 0.72 / 0.06. A top dribbler roughly cuts touch errors by a quarter to a third. Which attribute sets low vs perfect is **Inferred** (Dribbling, from the asset name).
- **Feints** (`gp_defense_feints`, **In data**, attribute unnamed, and whose attribute is **Not found**: the dribbler's or the defender's):

  | x (attribute ÷ 100) | 0 | 0.45 | 0.53 | 0.59 | 0.66 | 0.76 | 1.0 |
  |---|---|---|---|---|---|---|---|
  | `FeintReactionTimeVsAttribute` | 7.5 | 5.1 | 4.0 | 2.0 | 0.5 | −0.7 | −2 |

  Reaction time drops sharply between 45 and 76. `FeintAngleScalarVsAttribute` is 1.5 up to 10, 1.27 at 57, 1.06 at 80 and 1.0 from 91. If this is the defender's attribute, a high-rated defender reacts to a feint almost at once (or early); if it's the dribbler's, a high-rated dribbler's feints barely fool anyone, which seems less likely.
- `gp_customization` › `ScalarFor_{Increased,Reduced}DribbleTouchInterval_FromDribblingAttribute`: increased 1 at 75 → 0.5 at 100, reduced 0.75 at 75 → 1 at 100. Most likely these scale the custom-settings dribble-touch option by Dribbling (**Inferred**).

**PlayStyles:**

- **Technical**: faster jog animation ×0.97 / 0.94.
- **Rapid**.
- **Trickster**: strafe ×1 / 0.8.
- Required for Technical 80, Rapid 80 and Trickster 80.

### Composure

**In short:** how close a defender has to be before he counts as "pressure" on your shot. Also how slow the penalty needle moves.

**Numbers (In data):**

- `PASSSHOT_CONTEXTEFFECT_Pressure_ScoreMaxDistVsComposure` (outer pressure radius) and `..._MinDistVsComposure` (full-pressure radius), in feet.
- `gp_setplaycomposure_pk` › `ComposureAttributeMaxNeedleSpeedMapping` and `IdealZoneSize`.

| Rating | Pressure radius (outer) | Full-pressure radius | Penalty needle speed | Penalty ideal zone |
|---|---|---|---|---|
| 50 | 7.0 | 1.75 | 11.2 | 0.020 |
| 60 | 6.8 | 1.70 | 11.1 | 0.030 |
| 65 | 6.7 | 1.675 | 11.0 | 0.035 |
| 70 | 6.6 | 1.65 | 10.5 | 0.040 |
| 75 | 6.5 | 1.625 | 10.0 | 0.0433 |
| 80 | 6.4 | 1.60 | 9.0 | 0.0467 |
| 85 | 6.3 | 1.575 | 7.5 | 0.050 |
| 90 | 6.2 | 1.55 | **6.0** | **0.080** |
| 95 | 6.1 | 1.525 | 5.5 | 0.090 |
| 99 | 6.02 | 1.505 | 5.1 | 0.098 |

**Notes:**

- On shots it's linear and small: a 50 feels pressure from defenders up to 7 ft away, a 99 only up to 6 ft.
- Pressure also depends on where the defender is: in front ×1.30, beside (90°) ×1.17, behind ×0.90.
- A second, general pressure radius in `gp_evaluation_evaluation` (`EVAL_PressureMaxDistVsComposure` 8 → 6 ft, `EVAL_PressureMinDistVsComposure` 2 → 1.5 ft, from 0 to 100) is most likely the game's overall "under pressure" check, not the shot one (**Inferred**).
- On penalties, 80 → 90 is huge: the needle goes from 9 to 6 and the ideal zone grows from 0.047 to 0.08.
- Composure is in **no OVR**.

**PlayStyles:** required for Chip 80, Low Driven 80, Gamechanger 80, Inventive 80, First Touch 80 and Press Proven 80. A finisher needs 80 for three of those.

---

## Defending

### Interceptions

**In short:** how quickly you react to reach and cut out passes.

**Numbers (In data, attribute Inferred):** `gp_defense_blockintercept`.

- `Block_ReactionTimeToAnimation` 12 → 2 ticks (2 at 95).
- `Trap_ReactionTimeToAnimation` 20 up to 60 → 9 at 95.
- `Trap_DistanceAi`: 0 → 2, 0.8 → 2.25, 1 → 2.5. Authentic is much wider: 2.5 / 4.25 / 5.

**PlayStyles:**

- **Intercept**: intercept distance ×1.05 / 1.1.
- Required for Intercept 80.

### Heading Accuracy

**In short:** accuracy of your headers.

**Numbers (In data, attribute Inferred):** the header shot-error asset.

- Error cone vs difficulty: 15° up to 0.4, 16° at 1.0, 29.6° at 1.5, 48.7° at 2.0, 70° at 2.4.
- Ball-height difficulty is lowest at 6 ft: 0 ft → 0.71, 6 ft → 0, 10 ft → 0.43.
- Header speed comes from `SHOT_Header_SpeedGraphFromTraitLevel`: none 16 → 20.3, PS 17 → 22, PS+ 18 → 24.

**Notes:**

- Header reduce rates: ×0.5 on ball height and ×0.3 on balance at 100.
- OVR: 10 % of ST and CB.
- EA's FC 26 Deep Dive (**Community**: EA) says Competitive has more heading error than Authentic.

**PlayStyles:**

- **Precision Header**: difficulty ×0.95 / 0.9, plus faster headers.
- **Aerial Fortress**: higher jump.
- Required for Precision Header 75 and Aerial Fortress 75.

### Def. Awareness

**In short:** how quickly you react when jockeying, and how well the AI marks and reacts when it controls you.

**Numbers (In data):**

- `gp_defense_jockey` › `Jockey_ReactionTime` (ticks).
- `gp_positioning_defending_attributes` › `defenderReactionTimeLegendary` (ticks, AI only).

| Rating | Jockey reaction | AI defender reaction |
|---|---|---|
| 50 | 11.0 | 40 |
| 60 | 10.8 | 36 |
| 70 | 10.5 | 28 |
| 75 | 10.2 | 26 |
| 80 | 10.0 | 24 |
| 85 | 9.62 | 20 |
| 90 | 9.25 | 16 |
| 95 | 8.62 | 10.9 |
| 99 | 8.12 | 6.91 |

**Notes:**

- The AI curve comes in one version per difficulty level; Legendary is shown.
- More AI marking fields (`gp_positioning_*`, **In data**; that the attribute is Def. Awareness, once called "Marking", is **Inferred**, weak). They only matter when the AI moves the player:
  - `AttributeMappingDuringZoneMarking`: 0.8 at 0, 0.9 at 10, then +0.01 per 10 points to 1.0 at 100.
  - `ZoneMarkingTightnessFor{Min,Max}Attrib`: 0.5 → 1 by 40 (min) and by 25 (max).
  - About ten on / off thresholds such as `fbAlwaysMarkWingerAttributeThreshold`, `trackRunWhenMarkedWellAttributeThreshold` and `lazyRunTrackerAttributeThreshold` switch smarter marking on above a rating.
- `gp_gestures_hands_behind` › `MinDefensiveAwarenessAttribute` 0.5: the hands-behind-back gesture in the box needs Def. Awareness 50 (**Inferred**).

**PlayStyles:**

- **Jockey**: faster jockey movement.
- **Anticipate**: tackle vision ×1.2 / 1.5.
- Required for Jockey 80, Anticipate 75 and Bruiser 80.

### Standing Tackle

**In short:** how fast your standing tackles and blocks come out.

**Numbers (In data, attribute Inferred, field names):** `AnimationPlaybackTimeRatioStandTackling` (lower is faster).

| Rating | 50 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|---|
| Tackle anim time | 1.40 | 1.30 | 1.20 | 1.10 | 1.08 | 1.05 | 1.00 | 0.95 | 0.925 | 0.905 |

**Notes:**

- The block animation goes 1.8 → 0.8.
- `Tackle_BlockMinimumContactTimeVsAttribute` 10 → 0.
- `Tackle_OpponentFootAvoidance_AlwaysEnableAttrThreshold_StandTackle` 0.8: foot avoidance is always on at 80+.
- The biggest gains are from 50 to 70 (1.4 → 1.1).
- **Community** (EA FC 26 Deep Dive): below 71 Standing Tackle you only get basic tackle animations.

**PlayStyles:** required for Jockey 80 and Anticipate 80.

### Sliding Tackle

**In short:** slide reach and success.

**Numbers (In data; the X axis is 0–1 but not named, so whether it's the attribute is Inferred):** `gp_defense_tackling`.

- `Tackle_SlideTicksToLookAhead`: 30 up to 0.3, then +5 per 0.1, to 60 at 0.9.
- `Tackle_SlideForceTackleTicks`: 0 → 2 (0.3) → 4 (0.5–0.7) → 6 (0.8) → 10 (0.9) → 12 (0.95).
- `Tackle_BallOut_Slide_MaxAngle`: 100° at 0.25, 160° at 0.42, 180° at 0.6, 220° at 0.75, 260° at 1.

**Notes:** if the X axis is Sliding Tackle ÷ 100, a high rating lets slides look further ahead and win the ball over a wider angle. That reading isn't confirmed.

**PlayStyles:**

- **Slide Tackle**.
- Required for Slide Tackle 75.

---

## Physical

### Jumping

**In short:** how high you jump.

**Numbers:** **Not found** for the base jump.

**Notes:**

- **Aerial Fortress** adds height boost +0.25 / +0.5 (`gp_playerattribute_traits`; unit unlabelled).
- Taller and heavier → higher Jumping at creation.
- 3 % of CB OVR.

**PlayStyles:** required for Precision Header 80, Aerial Fortress 75 and Cross Claimer 80.

### Stamina

**In short:** how fast you tire and how fast you recover.

**Numbers (In data):** `gp_playerattribute_attributes` › `ATTR_FatigueRateByStamina` (lower is better) and `ATTR_FatigueRecoverRate` (higher is better).

| Rating | Fatigue rate | Recovery rate |
|---|---|---|
| 50 | 1.17 | 0.75 |
| 60 | 1.10 | 0.80 |
| 65 | 1.08 | 0.825 |
| 70 | 1.05 | 0.85 |
| 75 | 1.02 | 0.875 |
| 80 | 1.00 | 0.90 |
| 85 | 0.95 | 0.925 |
| 90 | 0.90 | 0.95 |
| 95 | 0.825 | 0.975 |
| 99 | 0.765 | 0.995 |

**Notes:**

- Below 80 each point is worth little (0.006 per point). From 80 to 99 it's 0.012 per point. You tire 23.5 % slower at 99 than at 80.

**Short-term (sprint) fatigue** (**In data**; indexing by Stamina is **Inferred** from the field names): `ATTR_FatigueRateByStaminaForShortTerm` [11] (lower is better) and `ATTR_shortTermFatigueRecoveryRateByStamina` (higher is better).

| Rating | 0 | 50 | 60 | 70 | 80 | 90 | 99 |
|---|---|---|---|---|---|---|---|
| Sprint tiring rate | 1.45 | 1.05 | 0.95 | 0.90 | 0.85 | 0.80 | 0.755 |
| Sprint recovery rate | 1.02 | 1.32 | 1.40 | 1.46 | 1.50 | 1.55 | 1.61 |

- Here the gains are spread evenly: 70 → 99 tires about 16 % slower and recovers about 10 % faster on sprints.
- Other fatigue fields (**In data**, x axis unnamed): `ATTR_FatigueEffectTbl` [0, 0, 0, 0.025, 0.06, 0.13, 0.21, 0.31, 0.45, 0.65, 1] (most likely how strongly fatigue hits your attributes as you tire: almost nothing in the first 30 %, then steeply worse), `ATTR_ShortTermFatigueSlowdownThreshold` 0.84 with `...SlowdownRate` 0.25 (most likely you start slowing once short-term fatigue passes 84 %), and `ATTR_SprintSpeedFatiguedTblMinMax` [0.33, 0.375] against the normal sprint range [0.42, 0.53].
- **Community** (EA, FC 27 TU 1.0.1): "In The Grounds 11v11 matches, increased the impact of fatigue on long-term player stamina" ([Insider Gaming](https://insider-gaming.com/ea-sports-fc-27-title-update-1-0-1-patch-notes-fixes-across-the-grounds-gameplay-ultimate-team-and-more/)). Which field that changed is **Not found**.
- Competitive: `DisableFatigueOnControlledPlayer` is True. In Authentic it's False and `ATTR_LongTermFatigueSpeedFactor` is 0.85 instead of 0.95.
- Clubs-specific: `clubsLongTermFatigueModifier` 0.5 and `clubsShortTermFatigueModifier` 1.075, but `EnableClubFatigueBehavior` is False.
- What "disable fatigue on controlled player" turns off exactly is **Not found**.

**PlayStyles:**

- **Relentless**: more recovery ([PLAYSTYLES.md](PLAYSTYLES.md#relentless)).
- Required for Quick Step 80 and Relentless 80.

### Strength

**In short:** shoulder battles, holding players off, and winning headers against a defender.

**Numbers (In data):**

- `gp_collision_playercollision`:
  - `PushStrengthModifier` 1.7 → 0.55;
  - `TensionStrengthModifier` 1.2 → 0.8;
  - `HeaderVelocityCompBasedOnStrengthDiff` is 0.3 when you're 40 points weaker and 1 when equal or stronger.
- `gp_defense_jostlePushOff` › `StrengthFactor` (−0.4, 1.3) to (0.4, 0.7) by strength difference.
- `gp_twoplayerheader`: StrongStrengthDelta 20, WeakStrengthDelta −30.
- `gp_physics_ragdoll` › `Ragdoll_ShieldMassBiasAttribFactorMin` −0.4 / `...Max` +0.3: the shielding mass bias runs from −0.4 for the lowest attribute to +0.3 for the highest. The attribute is unnamed; Strength is **Inferred**.

**Notes:**

- Most effects compare your Strength with the opponent's, so the difference matters, not the raw number.
- Heavier → stronger at creation.
- OVR: 5 % of ST, 10 % of CB. 50 % of PHY.

**PlayStyles:**

- **Bruiser** and **Enforcer** add strength in contact.
- **Press Proven** adds shield strength.
- Required for Block 75, Press Proven 75, Long Throw 80, Bruiser 75, Enforcer 75, Cross Claimer 80 and Deflector 75.

### Aggression

**In short:** how hard you go into duels.

**Numbers:** **Not found.** The only field is a CPU AI tactic multiplier (`CPUAI_StandingTackle_RangeModifier_AggressionTactic` 1.05). That's a team tactic, not the attribute.

**Notes:** 5 % of CDM and 7 % of CB OVR. 20 % of PHY.

**PlayStyles:** required for Precision Header 80, Intercept 80, Slide Tackle 80, Bruiser 80 and Rush Out 80.

---

## Goalkeeping

How saves work overall is in [SHOOTING.md](SHOOTING.md#goalkeepers).

### GK Diving

**In short:** how much of the goal a dive covers.

**Numbers (In data):** `gp_goalkeeper_goalkeeper` › `GK_Diving_CoverageModifier_PointGraph`.

| Rating | ≤ 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|---|
| Dive coverage | 0 | 0.10 | 0.20 | 0.35 | 0.50 | 0.70 | **0.90** | 0.95 | 0.99 |

**Notes:**

- Nothing up to 60. Huge gains 70–90. Little after 90.
- 21 % of GK OVR.

**PlayStyles:**

- **Far Reach** extends the dive box ×1.1 / 1.3.
- Required for Far Reach 75 and Deflector 80.

### GK Handling

**In short:** how often you catch instead of parry.

**Numbers (In data):** `gp_goalkeeper_gkpp` › `GKCatchVsDeflectHandlingWeight`.

| Rating | ≤ 60 | 70 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|
| Catch weight | 0.60 | 0.65 | 0.70 | 0.78 | 0.85 | 0.92 | 0.97 |

**Notes:**

- The catch-or-parry choice also scores ball speed (`GKCatchVsDeflect*`): easy-catch speed 0.55 (score 1.2), slow threshold 0.6 close / 1.15 far, fast threshold 1.15 close / 1.7 far. A fast ball scores 0 toward a catch, so hard shots are most likely parried whatever the Handling (how the scores combine is Not found).
- 21 % of GK OVR.

**PlayStyles:** none require it.

### GK Reflexes

**In short:** how quickly you react to a shot you see late (through bodies or from a deflection).

**Numbers (In data, attribute Inferred from the asset):** `gp_goalkeeper_line_of_sight` › `GKLineOfSightDelayedReaction` (ticks).

| Rating | ≤ 60 | 65 | 70 | 75 | 80 | 85 | 90+ |
|---|---|---|---|---|---|---|---|
| Late-sight delay | 12 | 11 | 10 | 8 | 6 | 4 | 2 |

**Notes:**

- Two more GK curves use an unnamed attribute and could be Reflexes or Diving:
  - `AnimationPlaybackTimeRatioGK` (save animation time): 1.4 up to 40, 1.35 at 50, 1.25 at 60, 1.2 at 70, 1.15 at 80, 1.125 at 90, 1.1 at 100;
  - `GKTicksForLaunchIndecision`: 5.9 ticks up to about 79, 3.9 at 89, 1.9 at 98.
- 21 % of GK OVR.

**PlayStyles:**

- Context boost `gkquickreflexes`: Reflexes +20 / +40. It has no PlayStyle ID in FC 27's list (see [PLAYSTYLES.md](PLAYSTYLES.md#gk-boosts)).
- Required for Footwork 75 and Deflector 75.

### GK Positioning

**In short:** where the keeper stands before the shot.

**Numbers (In data):** `saveBehaviorPrefs` › `GK_ErrorExclusionRangeVsAttribute` 2.5 / 3 / 3.5.

**Notes:**

- Most positioning logic (near-post bias, cover angles) is not keyed by an attribute in the data.
- 21 % of GK OVR.

**PlayStyles:**

- Rush Out and Cross Claimer boost it +5 / +15 while active.
- Required for Cross Claimer 75.

### GK Kicking

**In short:** goal-kick and kick distance.

**Numbers:** **Not found.**

**Notes:**

- Far Throw's throw distances are in data: GK throw 40 / 45 / 50 and standing throw 35 / 37.5 / 40 for none / PS / PS+.
- `gp_kickpass_passing` › `PASS_GKAttributeRemap_{ShortPass,LongPass}` (**In data**) remap a keeper's passing value upward: short 0.2 → 0.4, 0.5 → 0.65, 0.6 → 0.88, 0.7 → 0.91; long 0.2 → 0.3, 0.5 → 0.55, 0.6 → 0.69, 0.7 → 0.83. Most likely a keeper with passing in the 50s–70s passes like a much better outfield player (**Inferred**). Which keeper attribute is the input is **Not found**.
- 5 % of GK OVR.

**PlayStyles:** required for Far Throw 80.

---

## Weak foot, skill moves, height and weight

### Weak Foot

**In data:** `gp_playerattribute_attributes`.

| Stars | General | Shooting | Passing |
|---|---|---|---|
| 1★ | 0.60 | 0.55 | 0.85 |
| 2★ | 0.70 | 0.65 | 0.85 |
| 3★ | 0.80 | 0.75 | 0.85 |
| 4★ | 0.90 | 0.85 | 0.90 |
| 5★ | 1.00 | 1.00 | 1.00 |

**Notes:**

- On the weak foot, passing barely suffers; shooting suffers a lot.
- What the multiplier applies to is **Not found**.
- **Community** ([playgoals](https://playgoals.com/en/stats-guide)): it multiplies the accuracy attribute. If so, 4★ with 90 Finishing shoots like about 76 off the weak foot.
- Finesse shots pick the foot that matches the curve direction (`finessespecific` › `SwerveDirection_LockFootednessToSwerveDirection` True). On first-time finesse shots this only applies when it isn't awkward (`..._OnlyWhenNotAwkward_FirstTime` True), so an awkward first-timer can come off the other foot, and the weak foot table applies.

### Skill Moves

**In data:**

- `skillMoveStarAttributeModTbl` = [0.88, 0.91, 0.94, 0.97, 1.00, 1.03].
- `ATTR_SkillMovesTimeRatioForMaxAttrib5Star` 0.8.
- `skilMoveFirstTimeDefaultAddtionalError` 1.5.
- `gp_skillmoves` › `Skillmove_Error` 0.25, `First_Time_Error` 0.5.

What the table multiplies is **Not found**.

### Height and weight

**In data:** `height_weight_impact` (create-a-player). Each step is 1–4 attribute points, depending on how far you move from the archetype default.

| Change | Accel | Sprint | Agility | Balance | Jumping | Strength | GK Diving | GK Handling | GK Reflexes |
|---|---|---|---|---|---|---|---|---|---|
| Taller | − | + | − | − | + | + | + | − | + |
| Shorter | + | − | + | + | − | − | − | + | − |
| Heavier | − | − | − | + | + | + | − | + | − |
| Lighter | + | + | + | − | − | − | + | − | + |

Step sizes (`height_weight_impact_range` + `height_weight_impact`, **In data**; the units are cm and kg away from the archetype default, read from the ranges, which match the archetype limits): height 1–4 cm → 1 point per attribute, 5–8 → 2, 9–12 → 3, 13–14 → 4; weight 1–8 kg → 1, 9–16 → 2, 17–20 → 3. Example for a Finisher (default 177 cm, 80 kg; range 164–190 cm, 70–90 kg): at 164 cm and 70 kg you get Accel +6, Agility +6, Balance +2, Sprint −2, Jumping −6, Strength −6. Whether live Clubs uses this on-disk table is **Not found** (the game's create screen shows the result).

Archetype height and weight ranges are in [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md#weak-foot-skill-moves-height-and-weight).

**Height also slows animations in a match** (**In data**: `gp_actor_movement` › `ATTR_AnimationPlaybackTimeRatioScaleByHeight`, plus `...Dribbling`, `...Female` and `...DribblingFemale` versions; Competitive and Authentic are the same). The x axis runs 5.25–7, which is height in feet (**Inferred**). A ratio above 1 most likely means a longer, slower animation, since the PlayStyle "playback time" boosts that speed things up are below 1 (**Inferred**).

| Height | ≤ 5'7" (170 cm) | 5'11" (181 cm) | 6'3.6" (192 cm) | 6'8" (203 cm) | 7'0" (213 cm) |
|---|---|---|---|---|---|
| Animation time × (men, on and off the ball) | 1.000 | 1.002 | 1.007 | 1.02 | 1.05 |

- Women's curve: 1.002 at 160 cm, 1.007 at 165 cm, 1.02 at 177 cm, 1.05 at 213 cm (the dribbling version starts at 1.0).
- The cost is small until about 6'4": a 6'3" player is about 0.6 % slower, a 6'6" player about 1.4 %. It is on top of the attribute changes in the table above.

---

## Temporary attribute boosts in a match

- **Clubs perks** (`Perks/perks_player`, 65 perks): each gives **+5** to three attributes for 3–6 seconds (`DurationTimeSec`; most are 4–5), with a 10–25 second cooldown (`CooldownTimeSec`; most are 15 or 20). Their higher-tier value arrays are all 0. Finishing perks:

  | Perk | Boosts | Duration / cooldown |
  |---|---|---|
  | pressandshoot | Finishing, Composure, Curve | 6 / 20 |
  | boxcrash | Finishing, Composure, Volleys | 5 / 20 |
  | engineboxcrash | Finishing, Shot Power, Reactions | 5 / 20 |
  | firsttimer | Composure, Shot Power, Balance | 3 / 15 |

  The rest are in the squad DB `perks` table. +5 at 85 Finishing cuts the general error from ×0.700 to ×0.667, about 5 %.
- **GK PlayStyle context boosts** (`gp_contextbaseattribmodifiers`): see [PLAYSTYLES.md](PLAYSTYLES.md#gk-boosts).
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

The full list of attribute-driven fields not covered here is in [research/rea/evidence/12_attribute_field_coverage_audit.txt](rea/evidence/12_attribute_field_coverage_audit.txt) (another session's name-only audit, 2026-11-01). Most of the rest are AI-only positioning and CPU decision fields.

---

## OVR weights per position (% of OVR, squad DB `attributeprefpositionformula`)

| Attribute | ST | CF | W | M | CAM | CM | CDM | CB | FB | WB | GK |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Finishing | 18 | 11 | 10 | 6 | 7 | 2 | | | | | |
| Positioning | 13 | 13 | 9 | 8 | 9 | 6 | | | | | |
| Heading | 10 | 2 | | | | | | 10 | 4 | | |
| Shot Power | 10 | 5 | | | | | | | | | |
| Ball Control | 10 | 15 | 14 | 13 | 15 | 14 | 10 | 4 | 7 | 8 | |
| Reactions | 8 | 9 | 7 | 7 | 7 | 8 | 7 | 5 | 8 | 8 | 11 |
| Dribbling | 7 | 14 | 16 | 15 | 13 | 7 | | | | 4 | |
| Short Passing | 5 | 9 | 9 | 11 | 16 | 17 | 14 | 5 | 7 | 10 | |
| Strength | 5 | | | | | | 4 | 10 | | | |
| Sprint Speed | 5 | 5 | 6 | 6 | 3 | | | 2 | 7 | 6 | |
| Acceleration | 4 | 5 | 7 | 7 | 4 | | | | 5 | 4 | |
| Long Shots | 3 | 4 | 4 | | 5 | 4 | | | | | |
| Volleys | 2 | | | | | | | | | | |
| Vision | | 8 | 6 | 7 | 14 | 13 | 4 | | | | |
| Crossing | | | 9 | 10 | | | | | 9 | 12 | |
| Agility | | | 3 | | 3 | | | | | | |
| Long Passing | | | | 5 | 4 | 13 | 10 | | | | |
| Stamina | | | | 5 | | 6 | 6 | | 8 | 10 | |
| Interceptions | | | | | | 5 | 14 | 13 | 12 | 12 | |
| Def. Awareness | | | | | | | 9 | 14 | 8 | 7 | |
| Standing Tackle | | | | | | 5 | 12 | 17 | 11 | 8 | |
| Sliding Tackle | | | | | | | 5 | 10 | 14 | 11 | |
| Aggression | | | | | | | 5 | 7 | | | |
| Jumping | | | | | | | | 3 | | | |
| GK Div / Han / Ref / Pos | | | | | | | | | | | 21 each |
| GK Kicking | | | | | | | | | | | 5 |

**Notes:**

- Never in any OVR: Composure, Balance, Curve, FK Accuracy and Penalties.
- Checked against the shipped players: ST, W, CAM, CM and CB match exactly for 97–99 % of players. GK and CDM come out +1 and full-backs +2, from a constant not in this table.

**Face stats** (fit exactly to 19,230 shipped players):

| Face stat | Formula |
|---|---|
| PAC | 0.45 Accel + 0.55 Sprint |
| SHO | 0.45 Fin + 0.20 LS + 0.20 SP + 0.05 Pos + 0.05 Vol + 0.05 Pen |
| PAS | 0.35 Short + 0.20 Vis + 0.20 Cross + 0.15 Long + 0.05 Curve + 0.05 FK |
| DRI | 0.45 Drib + 0.30 BC + 0.10 Agi + 0.05 Bal + 0.05 Reac + 0.05 Comp |
| DEF | 0.30 DefAw + 0.30 Stand + 0.20 Int + 0.10 Head + 0.10 Slide |
| PHY | 0.50 Str + 0.25 Stam + 0.20 Aggr + 0.05 Jump |

---

## Where the data lives

- **Competitive tuning:** `Fifa/Attribulator/Gameplay/groups/...`. The main groups are `gp_actor_movement`, `gp_playerattribute_*`, `gp_kickerror_*`, `gp_kickshot_*`, `gp_kickpass_*`, `gp_defense_*`, `gp_positioning_*`, `gp_goalkeeper_*`, `gp_setplay*` and `gp_collision_playercollision`.
- **Authentic overrides:** `.../databases/simulation/groups/...`.
- **Squad DB:** `data/db/fifa_ng_db.db`. My dump is `research/attr/fifa_ng_db.tsv`, used for the OVR, face-stat, PlayStyle-requirement, height/weight and Clubs-progression tables.
- **Attribute ID order:** the editor SDK enum `PlayerAttribute`.
- **Dumps:** `research/attr/ebx/`.
