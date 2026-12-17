---
id: shooting
title: "FC 27 shooting: the full shot model"
scope: fc27-clubs-11v11-competitive
topics: [shooting, shot-types, shot-error, first-time-shots, keepers, save-difficulty, finishing]
game_version: "FC 27, TU 1.3.0 live (game-file curves from TU 1.1.0 + TU 1.3.0 near-post & extreme-angle tuning)"
sources: [game-files, ea-official, analysis]
confidence: high
updated: 2026-12-07
summary: >
  The full FC 27 shot pipeline extracted from game files: shot types, ball flight, difficulty terms,
  attribute and PlayStyle multipliers, first-time shots, and player-controlled keeper save difficulty.
  Updated for VPG all-human keepers and TU 1.3.0 near-post/extreme-angle adjustments.
related: [attributes, playstyles, gk-mechanics, key-facts-digest]
---

# FC 27 shooting: the full shot model

For **11v11 Pro Clubs, Competitive gameplay**. Authentic differences are side notes.

Source: the installed FC 27 PC game data (read-only), 2026-11-01, plus EA and community sources where the data stops. Companion files:

- [ATTRIBUTES.md](ATTRIBUTES.md): every attribute, with rating tables.
- [PLAYSTYLES.md](PLAYSTYLES.md): every PlayStyle in detail.
- [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md): what each point costs.

## How to read this

**Labels** (same as ATTRIBUTES.md):

| Label | Meaning |
|---|---|
| **In data** | I read the field and its numbers in the game files. |
| **Inferred** | The numbers are in the data, but what they mean, or which attribute or axis they use, comes from the field name or from how the curves fit together. |
| **Not found** | No tuning field for this exists. The logic is in compiled code. |
| **Community** | Not in the data. An EA post or a community source, cited. |

**Units.**

- Distances and heights are in **feet** (the ball radius is 0.365 ft, and one field names feet). 1 m = 3.28 ft; the box edge (16.5 m) is 54 ft.
- Times are in **ticks**, the game's simulation step. The tick rate isn't in the data.
- Shot speeds aren't labelled. If they're m/s, a full-power laced shot is about 104 km/h (**Inferred**: the air-drag model uses SI air values and its Reynolds thresholds fit m/s at these speeds).
- **Power** means the shot-power bar, 0 to 1.

**Biggest limitation.** The data holds the curves, not the code that combines them. Where I say how terms add up, that's **Inferred** from field names.

**What isn't in FC 27 at all:**

- **Timed finishing.** EA removed it in FC 26 ("Timed Finishing has been removed", [FC 26 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-gameplay-deep-dive)). FC 27 has no timing field for shots either; double-tap now means Low Driven (**Community**: EA). There's no green window.
- **A first-time shot type.** There is no first-time asset, PlayStyle or slider. First-time shots use the normal shot assets with a few first-time terms (see [First-time shots](#first-time-shots)).

---

## The short version

1. **Every shot is the same pipeline.** Power and distance set speed, launch angle and spin. A list of "difficulty" terms sets the error. Your attributes shrink each term, PlayStyles multiply the total, and the total picks an error cone and a miss type.
2. **No field links pass direction to spin.** The **diagonal-pass topspin** idea isn't supported by the data. Laced shots get **topspin from power at every distance** (−7.7 at half power, −14.3 at 0.9, −21 at full). What the data does show is that the **incoming-pass angle changes the error**, from ×0.2 to ×1.5.
3. **First-time shots have no accuracy bonus.** They pay an extra incoming-ball error term (reduced sharply at Finishing/Volleys 91). Against **human keepers** (all VPG matches), the player-keeper save model gives time-to-react **0% weight** (`[GAME]`), so the real advantage of a first-time shot in 11v11 is depriving the human GK of lateral setup time and forcing an un-set dive or guess. *(Note: the AI keeper's 49% time-to-react model documented later in this file applies ONLY to AI fill-ins/practice arena, never VPG league play.)*
4. **TU 1.3.0 (26 Nov 2026) delta:** EA strengthened GK starting angles/reactions on near-post shots and slightly increased shot error/spread on difficult/extreme angles `[EA]`.
5. **The 90 → 91 jump.** For driven, low-driven and trivela shots, the incoming-ball reduction drops from 0.748 to 0.640 in one point. It's the only step in any shooting curve.
5. **The "rise and dip" window is real but it's power, not timing.** From 20 m out, laced shots at power 0.64–0.90 launch at a nearly flat 11.6–13.3° while topspin grows from −8 to −14. More power in that band means more dip, not more height. From 0.96 to full power the launch angle jumps to 18.8°. Close in (≤ 5.5 m) there is no plateau: launch angle climbs with power (10° at 0.6, 20° at 0.8).
6. **Power shots have the tightest error cone:** 10° at difficulty 1.0, against 30° for laced and finesse. They need a 40-tick wind-up (36 with PS, 34 with PS+).
7. **Inside about 14–17 m, central, at low difficulty, with the shooting attribute at 70+**, three clamps pull misses back toward the net and away from the keeper. Below 60 they're off.
8. **Human keepers are scored differently from AI keepers.** In the player-keeper asset, time-to-react has **zero** weight. Save difficulty is 40 % ball speed and 38 % how far the shot lands from the keeper.
9. **Chips:** the AI keeper makes **no trajectory error** on chips (errors switched off, and a 120-tick recovery time against 30 for a normal shot). A chip has to beat the keeper's position, not the keeper's read of it. The Chip PlayStyle cuts difficulty ×0.5 / ×0.25, the biggest shot PlayStyle effect.
10. **Competitive and Authentic use identical shot data.** Authentic only changes keeper deflection physics.

---

## How a shot is built

1. **Shot type.** Your input and PlayStyles pick one of the shot assets below.
2. **Kick.** Speed, launch angle and spin are read from power graphs, blended by distance. Shot Power and a few modifiers take speed off.
3. **Error.**
   - Each context (distance, body angle, pressure, running speed, incoming ball, ball height and more) gives a difficulty.
   - Your attribute scales each one down with its own "reduce rate".
   - The PlayStyle scalar multiplies the result.
   - The total sets the error cone (`MaxYawAngleVsDiff`) and which kind of miss can happen (`MissRateDistribution_*`).
   - Clamps can pull a miss back on target.
4. **Flight.** Air drag, Magnus force from spin, and a seam force at low spin.
5. **Keeper.** The keeper scores the shot's save difficulty, which sets how much error the AI keeper makes and whether a catch is allowed.

**How step 3 combines (Inferred).** The field names say each `*_Difficulty` is scaled by a matching `*_Attribute_ReduceRate`, and the total goes into `DifficultyScalarPlayStyle`, `MaxYawAngleVsDiff` and the `DifficultyLevels` thresholds. Whether the terms add or multiply is **Not found**.

---

## Shot types

| Shot | Kick asset (`gp_kickshot_*`) | Error asset (`gp_kickerror_passshotcontexteffectshot*`) | AI keeper error asset | Notes |
|---|---|---|---|---|
| Driven (laced, normal) | `shootinglace` | `driven` | default | The baseline. |
| Low driven | `shootinglace` + low-driven graphs | `lowdriven` | default | Launch angle forced to 0. |
| Finesse | `shootingfinesse` | `finesse` | `FinesseShot` | Side spin from Curve. |
| Finesse low driven | `shootingfinesse` | `finesselowdriven` | `FinesseShotLow` | |
| Power shot | `shootingpowershot` | `powershot` | default | 40-tick wind-up. |
| Power low driven | `shootingpowershot` | `powershotlowdriven` | default | |
| Trivela | `shootingtrivela` | `trivela` | default | Needs Gamechanger; otherwise it becomes a laced shot (**Community**: [EA FC 26 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-gameplay-deep-dive)). |
| Trivela low driven | `shootingtrivela` | `trivelalowdriven` | default | |
| Chip | `shootingchip` | `chip` | `chipshot` (errors off) | Backspin. |
| Header | header graphs in each kick asset | `header` | `Bicycle` asset | |
| Header low driven | same | `headerlowdriven` | `Bicycle` asset | Launch angle down to −22°. |
| Bicycle / acrobatic | – | `bicycle` | `Bicycle` | |

**Notes:**

- Volleys and half-volleys have no asset of their own. They're the shots above with the ball-height and vertical-speed terms switched on (see [Shot error](#shot-error)).
- **Knuckleball** and **top-spin volley** are recognised shot flags with their own slots (`gp_goalkeeper_gkpp_errortrajectoryKnuckleball`, `..._saveBehaviorPrefsKnuckleBall`, `gp_kickerror_balltoucheffectinairtopspinvolley`). Every one points to the generic asset, so neither gets special tuning (**In data**).
- `_semi` kick assets (lace, finesse, chip, trivela) exist for semi-assisted shooting. See [Precision shooting](#precision-shooting-the-_semi-assets) for what they change.

### Precision shooting (the `_semi` assets)

FC 27's shot assistance setting has Assisted, Manual and **Precision** (**Community**: [fifauteam](https://fifauteam.com/fc-27-controller-settings/), [Red Bull](https://www.redbull.com/au-en/ea-fc-27-best-settings); no official EA description found). The game files have one extra copy of the laced, finesse, chip and trivela kick assets, named `_semi`. That these are the Precision assets is **Inferred**: Precision is the in-between option, and no other shot assets exist per setting. Everything that differs (**In data**, normal vs `_semi`):

| Field | Normal | `_semi` (Precision, Inferred) | Shots |
|---|---|---|---|
| Error when aimed inside the post (`SHOT_ErrorScalarVsAimInsidePost_Min/MaxAssist`) | ×1 | **×0.85** | laced, finesse, chip, trivela |
| Error when aimed just outside the post (`..._AimOutsidePost_...`) | ×1 | ×0.85 at 0.2 → ×1 at 0.5 | laced, finesse, chip, trivela |
| How far outside the post your aim can go (`SHOT_TargetAngleVsAimOutsidePost`) | fixed 0.82 | 0.82 → 1.09 (0.44) → 1.41 (0.83) → **1.80** at full | laced, finesse, trivela; chip 0.70 → 2.0 |
| Laced "contact" and "min" speed graphs (`shot_near/farspeedgraphcontact`, `...min`, power 0.2–0.7; what they set is **Not found**) | e.g. near contact 22 at 0.68 | +0.5 to +1.7 (near contact 23 at 0.68; near min 19.3 → 21) | laced; trivela the same except its near contact graph is 0.6–1.5 **lower** |
| Finesse speed (`SHOT_Near/FarSpeedGraph`) | 23 / 26 / 27 near, 24 / 27 / 28 far | **+0.5 at every power** | finesse |
| Shot Power speed penalty | straight line 0.67 → 1.0 | two extra points: −1.51 at 81.5, −0.93 at 93.2 (a bit more penalty in the 80s and 90s, the same at 99) | laced, trivela |

- In plain terms: Precision rewards aiming inside the frame (×0.85 error, the same bonus power shots get on every setting) and lets you aim well outside the post, so a bad aim can go wide. Shots are slightly quicker at low and medium power, and finesse shots are quicker at every power. That fits Red Bull's line that Precision "seemingly adds more power" (**Community**).
- The main laced and trivela speed graphs (`SHOT_NearSpeedGraph`, `SHOT_FarSpeedGraph`) are unchanged, so full-power laced speed is the same.
- `UserAction_Aim_Diff` adds aim difficulty in one of three aim modes only (see [Every difficulty term](#every-difficulty-term)). Which mode that is is **Not found**.

---

## Ball flight: speed, launch angle and spin

### Near and far graphs (In data; the blend reading is Inferred)

- Each kick asset has a **Near** and a **Far** graph for speed, elevation (launch angle) and pitch spin, all keyed by power.
- A `DistanceBlendRate_*` curve keyed by shot distance (ft) blends them. I read 0 as fully Near and 1 as fully Far.

| Blend | Laced / power / trivela | Finesse | Chip |
|---|---|---|---|
| Elevation | Near up to 18 ft, Far from 66 ft | Near up to 24 ft, Far from 66 ft | Near only |
| Speed | Near up to 35 ft, 0.6 at 50 ft, Far from 70 ft (power: 0.35 → 1 from 0 to 70 ft) | Near up to 50, Far from 60 | Near up to 40, Far from 145 |
| Pitch spin | **Far at every distance** | Far at every distance | Near up to 40, Far from 145 |

### Laced (driven) shot: launch angle by distance and power

Values are the blended `NearElevationGraph` / `FarElevationGraph`, in degrees. **In data** curves; the blend is **Inferred**.

| Distance | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|
| ≤ 18 ft (≤ 5.5 m) | 3.9 | 6.4 | 10.3 | 15.8 | 19.8 | 23.0 | 25.0 |
| 30 ft (9 m) | 4.2 | 6.9 | 10.4 | 14.9 | 17.9 | 20.6 | 23.4 |
| 42 ft (13 m) | 4.5 | 7.4 | 10.5 | 13.9 | 16.1 | 18.2 | 21.9 |
| 54 ft (16.5 m, box edge) | 4.9 | 8.0 | 10.6 | 12.9 | 14.2 | 15.7 | 20.3 |
| ≥ 66 ft (≥ 20 m) | 5.2 | 8.5 | 10.7 | **11.9** | **12.4** | **13.3** | 18.8 |

**Notes:**

- The Far graph is almost flat from 0.64 (11.6°) to 0.90 (13.3°), then 14.6° at 0.96 and 18.75° at 1.0.
- The Near graph has no plateau: every 0.1 of power adds 4–5°.
- Several graphs end with a second, different point at x = 1 (Far elevation 20.8°, pitch −28, speed 30; Near elevation stays 25°). Which one applies at exactly full power is **Not found**.

### Laced shot: speed and topspin by power

| Power | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| Speed (Near and Far are almost the same) | 15.0 | 25.0 | 27.0 | 27.4 | 27.75 | 28.1 | 28.5 | 28.9 |
| Pitch spin (`FarPitchRotateGraph`) | +8.05 | −5.6 | −7.7 | −7.7 | −9.1 | −11.3 | −14.3 | −21 |

**Notes:**

- Speed is nearly flat above 0.5 (27 → 28.9, +7 %). Below 0.4 it falls fast.
- **Negative pitch = topspin (Inferred).** Chips, which should have backspin, have large positive pitch (+20 to +52), and laced shots go negative as power rises.
- `NearPitchRotateGraph` for laced shots is 0 everywhere, but the blend uses Far at all distances, so **laced shots always get this topspin**.
- Below about 0.36 power the spin turns to backspin (+8 at 0.3).
- Power shots share the pitch curve and, above 0.5, the Far speed curve with laced shots. Their Near speed differs, and they add a `powershotspecific` top-spin rule (see [Power shot](#power-shot)).

### Finesse shot

| Distance | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|
| Launch, ≤ 24 ft | 5.0 | 8.8 | 12.5 | 16.3 | 20.1 | 22.7 | 22.7 |
| Launch, 54 ft | 11.0 | 13.3 | 15.5 | 17.8 | 20.1 | 21.6 | 21.6 |
| Launch, ≥ 66 ft | 13.4 | 15.1 | 16.7 | 18.4 | 20.0 | 21.2 | 21.2 |
| Speed, close | 24.5 | 25.25 | 26.0 | 26.25 | 26.5 | 26.75 | 27.0 |
| Topspin | −3.8 | −7.0 | **−9.0** | −3.5 | −3.5 | −3.5 | −3.5 |

**Notes (In data):**

- **Topspin peaks at power 0.6** and drops to −3.5 from 0.7 up. For dip on a finesse shot, about 0.6 power is the only peak in the data.
- Side spin: `YawSpinVsPowerNear/Far` is a flat 18, scaled by Curve through `finessespecific` › `SHOT_YawSpinScalarVsAttribute` (straight lines between points):
  - no PS: Curve 0 → 0.20, 40 → 0.40, 70 → 0.85, 100 → 1.0;
  - Finesse PS: 0 → 0.22, 35 → 0.40, 65 → 0.85, 95 → 1.0;
  - Finesse PS+: 0 → 0.24, 30 → 0.40, 60 → 0.85, 90 → 1.0.
- Finesse is slower than laced: 23–27 close, 24–28 far (laced 25–28.9).
- `Spin` = [35 | 9] (laced [6 | 11], chip [0 | 12]); what the two numbers are is **Not found**.
- The kicking foot is locked to the curl direction. On first-time finesse shots only when it isn't awkward (`SwerveDirection_LockFootedness*`).

### Power shot

**In data** (`shootingpowershot`, `powershotspecific`, `signatureabilityeffects`):

- **Wind-up:** `PowerVsMinTicksToContact` = 40 ticks (also for first-time shots). Scaled by `MinTicksToContactTraitScalar` [1 | 0.9 | 0.85] (none / PS / PS+), so 40 / 36 / 34. Animation `PS_PowerShot_AnimPlaybackScale` [1 | 0.9 | 0.75].
- **Standing still costs speed:** `PlayerSpeedShotSpeedScalar` 0 → ×0.70, 0.05 → ×0.85, 0.069 and above → ×1. Any movement gives full speed. Other shots: flat 1.
- **Topspin rule:** `ApplyTopSpin_Probability` 100, `ApplyTopSpin_MaxBallHeight` 0.7, `YawSpinMagAndRange` [20 | 10], `PitchSpinMinMaxSpeed` [0.001 | 1]. Inferred: a power shot struck with the ball at or below 0.7 ft always gets extra topspin.
- **Speed graphs:**
  - Near: 0.5 → 22.8, 0.8 → 25.1, 1.0 → 25.6;
  - Far: same as laced, 28.9 at full;
  - distance blend 0.35 at 0 ft → 1 at 70 ft.
- **Shot Power penalty** is 1.6–5 against 0.5–2.8 for laced (table in [ATTRIBUTES.md](ATTRIBUTES.md#shot-power)).
- Power shots also have `shot_*speedgraphcontact` / `min` / `adj` graphs. How the five speed graphs combine is **Not found**, so I can't rank power-shot speed against laced speed from data. EA and players say power shots are faster (**Community**: EA PlayStyle text "Performs power shots faster and with increased speed").

### Low driven

**In data:**

- Low-driven variants use `NearElevationGraph_LowDriven` / `FarElevationGraph_LowDriven` = **0° at every power**, so the shot launches flat.
- `LowDriven_AllowOnFirstTime` True.
- All `PlayStyleLowDriven_Speed*` graphs are a flat 1. **The FC 27 low-driven speed boost is gone**, matching EA's Deep Dive (**Community**: EA). The PlayStyle keeps an error cut (see [PlayStyle multipliers](#playstyle-multipliers)).
- **Overpowering is punished.** Every low-driven error asset has `UserAction_RelPower_Diff`: 0 up to relative power 1.0, then **+2.4 difficulty at 1.1**. Other shots have none. That's as much difficulty as the worst kick angle.
- **Relative power** (Inferred) is your power divided by `Height_MaxPowerVsDist` for the distance:

  | Distance | ≤ 30 ft (9 m) | 54 ft (16.5 m) | 60 ft (18 m) | 137 ft (42 m) |
  |---|---|---|---|---|
  | Max power (laced / finesse / trivela) | 0.76 | 0.81 | 0.86 | 0.95 |
  | Max power (power shot) | 0.76 at 35 ft | | | 0.95 at 80 ft |

  So a low driven from 9 m starts adding error above about ¾ power (0.76) and is at maximum error by about 0.84 (relative 1.1).

### Chip

**In data** (`shootingchip`):

| Power | 0.1 | 0.29 | 0.48 | 0.67 | 0.76 | 0.86 | 0.95 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| Distance (ft) | 25 | 33 | 54 | 87 | 100.5 | 120 | 140 | 150 |
| Peak height (ft) | 4 | 7 | 11.2 | 14.3 | 15 | 15.7 | 18 | 19 |

**Notes:**

- Speed is 11–27 close and 20–28 far; launch angle is 13° at 0.02, 27.5° at 0.38 and 33° at 0.92.
- Backspin (pitch): close range +27 → +52, far +20 → +5.5.
- There's no Shot Power speed penalty on chips.
- Chip Shot PlayStyle: `SA_Chip_MaxPowerAssistance` [0.2 | 0.3 | 0.4]. PS+ also halves the minimum ticks to contact, but the chip's base minimum is 0, so that does nothing. Its distance and apex curves are copies of the base curves.

### Trivela

**In data:** no pitch spin (0). Side spin `YawSpinVsPower` is 4 close and 8 far, scaled by `SHOT_YawSpinScalarVsAttribute` (attribute unnamed; Curve is most likely): 0 → 0.85, 80 → 1.0, 100 → 1.2. Speed and launch angle are the same as laced.

### Header

**In data** (header graphs in the kick assets):

| | Power 0.24 | 0.38 | 0.52 | 0.67 | 0.76 | 0.95 | 1.0 |
|---|---|---|---|---|---|---|---|
| Launch, no PS | 0° | 1° | 5° | 8° | 10° | about 15.5° | 17° |
| Launch, Precision Header PS | 0° | 2° | 5° | 7° | about 8° | 10° | 17° |
| Launch, PS+ | 0° | 2° | 5° | 7° | about 7.3° | 8° | 17° |
| Launch, low-driven header (all levels) | about −9° | about −15° | about −20.6° | about −21.4° | about −21.9° | −22.3° (reached at 0.84) | −22.3° |

- Header speed: no PS 16 → 20.3, PS 17 → 22, PS+ 18 → 24.
- `ATTR_BallTouchHeadSpeedModifierForPowerHeader` 1.1.
- Inferred: Precision Header keeps headers lower at high power (8–10° against about 15.5° at 0.95).

### Speed modifiers (In data)

| Modifier | Field | Values |
|---|---|---|
| Shot Power | `Normal_AttributeSpeedReductionGraph` | See [ATTRIBUTES.md](ATTRIBUTES.md#shot-power). Laced 2.29 at 50 → 0.49 at 99; power 4.5 → 1.57; finesse 0.9 → 0.01. |
| Shooting across your body | `SpeedScalarVsFaceAngle` | ×1 up to 110°, ×0.985 at 120°, ×0.85 at 135°, ×0.8 from 152°. |
| Fatigue | `FatigueSpeedReductionGraph` (x 0–1, most likely fatigue level, Inferred) | 0 up to 0.85, then up to −2.5 at 1.0 (not chips). |
| Slow contact | `lacespecific` › `AttributeEffectByContactSpeed` | The attribute effect is ×0.82 at contact speed 20 and ×1 from 23. Power shots: flat 1. |
| Power shot from standing | `PlayerSpeedShotSpeedScalar` | ×0.70 standing → ×1 once moving. |

Shot Power feeds only the speed penalty above. Launch angle and topspin come from the power-bar graphs, which no attribute scales. Two attribute hooks in the shot assets are a flat 1 in this build, so they do nothing: `SHOT_ErrorScalarLevelVsAttribute` (all 10 shooting assets) and `finessespecific` › `AttributeEffectByShotSpeed`.

### Flight physics (In data)

- Ball: radius 0.365 ft, mass 0.454.
- Air: density 1.2, viscosity 1.82, drag multiplier 15, angular damping 0.996, linear damping 0.9966.
- **Drag crisis:** `Airflow_DragCoeffCurve` is 0.30–0.425 at low x, falls to 0.155 at 2, then about 0.13–0.145. The Reynolds thresholds are 200,000 (sub-critical) and 650,000 (super-critical). Inferred: fast shots fly with low drag, slow balls with high drag, as in real football.
- **Magnus (spin curls and dips the ball):** `MagnusCoefficient` 0.4, `Airflow_MagnusScalarVsSpin` flat 1.495, no speed falloff. More topspin means proportionally more dip.
- **Seam force (the wobble):** `Airflow_SeamForceScalarVsSpin` 0 → 0.1, 2–6 → 1.0, 8 → 0.1, 9+ → 0. It only acts on low-spin balls.
  - If the spin values are in the same units as the shot pitch spin, a laced shot at 0.4 power (−5.6) is in the wobble zone and at 0.5+ (−7.7) it fades out.
  - That's **speculative**: the units aren't confirmed.

---

## Shot error

### Every difficulty term

Values are for the **driven** shot unless a row says otherwise. Each term's attribute reduction is in the next table. All **In data**; axis meanings are **Inferred** from names unless the field names them.

| Term | Field (`PASSSHOT_CONTEXTEFFECT_*`) | Curve | Other shot types |
|---|---|---|---|
| **Distance** (relative to range; what 1.0 means is Not found) | `RelativeDistanceDifficulty` | 0 → 0, 0.3 → 0.4, **0.5 → 1.0**, 1.0 → 2.24, 1.5 → 2.4 | Finesse 0.5 → 1.4, 1 → 2.4 (steeper). **Power** 0.5 → 0.95, then **capped at 1.6**. Trivela 0.4 → 0.5, **0.5 → 2.0** (cliff). Chip 0.44 → 0.54, 1 → 2.25. Header **starts at 0.5**, 0.3 → 1.4, 0.4 → 1.8. |
| **Kick angle** (body facing vs shot direction, degrees) | `KickAnglePower_DiffVsAngle` | 0–15° → 0.2, 88° → 0.5, **90° → 0.7**, 120° → 0.9, 150° → 1.05, 180° → 1.5 | **Finesse is best at about 40° (0.10)**, 0–28° → 0.18, 180° → 1.7. Power 0–15° → 0, 120° → 0.8, 180° → 1.5. Chip 0.35 at 0°. Header 0 up to 90°, 135° → 0.8. |
| Kick power / speed (x 0–2) | `KickAnglePower_DiffVsSpeed` | 1.4 → 0.6, 2 → 1.82 | Power shot 0.08 → 0.2, 2 → 1.06. Finesse 1.25 → 0.39, 2 → 1.52. |
| Your speed on the kick-angle term | `KickAnglePower_PlayerSpeed_Modifier` | standing ×0.95 → full sprint (0.5) ×1.28 | Finesse ×0.96 → ×1.12, header ×1.1. |
| **Your running speed** | `Momentum_PlayerMoveSpeed_Difficulty` | ≤ 0.15 → 0, 0.3 (jog) → 0.1, 0.4 → 0.2, 0.5 (sprint) → 0.36 | Same for all. Top sprint is 0.44–0.53 ([Sprint Speed](ATTRIBUTES.md#sprint-speed)). |
| **Pressure** | `Pressure_Difficulty` | pressure score 0.59 → 0.40, 0.79 → 0.60, 1 → 1.0 | Headers: 0.4 → 0.1, 0.8 → 0.7, 1 → 0.8, scored at the moment of contact. |
| Pressure by defender position | `PressureAngle_Difficulty` | in front ×1.30, beside ×1.17, at 110° ×1.0, behind ×0.90 | |
| Pressure radius | `Pressure_ScoreMax/MinDistVsComposure` | outer 8 ft at Composure 0 → 6 ft at 100; full pressure 2 → 1.5 ft | See [Composure](ATTRIBUTES.md#composure). Score vs distance: 1 → 0.92 at 15 % of the way out → 0.08 at 69 % → 0. |
| **Incoming ball angle** | `BallInAngleSpeed_AngleDiffScalar` | **0° → 0.2, 45° → 0.8, 90° → 1.0**, 145° → 1.05, 180° → 1.5 | Finesse, power, chip the same without the 145° point. Header 0° → 0.25, 90° → 0.5, 135° → 0.75. |
| **Incoming ball speed** (x 0–2) | `BallInAngleSpeed_DiffVsSpeed` | 1.0 → 0.4, 1.4 → 0.9, 2.0 → 2.4 | **Power shot much worse:** 0.4 → 1.11, 1.0 → 1.80. Finesse, chip straight line to 2.4. Header 1.5 → 0.5, 2 → 1.8. |
| **Ball height at contact** (ft) | `BallHeight_Difficulty` (and `_FirstTime`, same curve) | **≤ 0.7 → 0**, 2 → 0.2, 4 → 1.0, 5 → 1.8 | Finesse 0.7 → 0, 3 → 1.5, 4.5 → 2. Chip rises to a 0.8 cap. Bicycle 1 → 1.5, 2 → 0.5, **5–6 → 0.1**, 9 → 2. Header 0 → 0.71, **6 → 0**, 10 → 0.43. |
| Ball height on non-first-time shots | `BallHeight_NonFirstTimeBlendInVsDist` (x 0–60, most likely distance in ft) | 0 up to 46, 1 from 54 | Power, chip, header: 1 at every distance. |
| **Ball rising or dropping** (vertical speed) | `BallYVelocity_Difficulty` | 0 → 0, ±2 → 0.5, ±6 → 0.8, ±10 → 0.95, ±15 → 1 | Finesse, power, chip: ±2 → 0.33. **Header: a dropping ball is easy** (−2 → 0, −6 → 0.2, −15 → 0.6); a rising one is not. |
| **Just after a bounce** | `BallYVelocity_BallBounce_Difficulty`, `TimeSinceBallBounce_Min/Max` | **+1.5** for contacts 1–6 ticks after a bounce (Inferred) | All shots. |
| Incoming topspin / backspin | `BallPitchRotate_Difficulty` | ±20 → 0.25 | Finesse, power: ±11 → 0.1, ±16 → 0.4, ±20 → 1.0. Header ±20 → 0.1. |
| Incoming side spin | `BallRollRotate_Difficulty` | ±11 → 0.1, ±16 → 0.4, ±20 → 1.0 | All shots. |
| **Animation** | `Animation_*_Difficulty` | lace 0.1, finesse 0.2, clearance 0.25, sliding 0.5, scoop 0.75, bicycle 1.0 | Chip animation 0.5 (chip asset only). Finesse / power / header bicycle 0.35. |
| Fancy shots | `Animation_Fancy_DifficultyRate`, `_MaxDifficulty` | fancy score 0–100 → 0–0.6, capped [1 \| 0.7 \| 0] | Inferred: the cap is by Gamechanger level. |
| Outside of the foot | `Animation_OSF_Difficulty_Trivela_SA` | [0.2 \| 0.2 \| 0] | `OSF_WrongSideProbScalar` 0.5. |
| Forced swerve | `Animation_/Spin_ForcedSwerveDifficulty` | spline 0.65 → 1, 1 → 0.2 | |
| Aim (one of three aim modes; which is Not found) | `UserAction_Aim_Diff` [3] | modes 1–2: 0; mode 3: 0 → 0, 10 → 1 | Only from 18–23 ft out (`KickDistanceDiffScalar`) and only with a kick-to-net angle under 15–20° (`KickToNetAngleDiffScalar`). Off for chips and headers. |
| Vision | `Vision_Difficulty` | **0 always** | Vision does nothing for shots. |

### Attribute reductions (the share of each term you keep)

All are `*_Attribute_ReduceRate`, keyed by an unnamed "Attribute". Which shooting attribute feeds them is **Not found**. EA describes Finishing as inside the box, Long Shots as outside and Volleys as balls in the air. Full rating tables are in [ATTRIBUTES.md](ATTRIBUTES.md#finishing-long-shots-and-volleys-shot-accuracy).

| Reduction | At ≤ 40 | At 70 | At 90 | At 91 | At 99 | Shot types |
|---|---|---|---|---|---|---|
| General (`Attribute_ReduceRate`; most likely distance and pressure, which have none of their own, Inferred) | 1 | 0.80 | 0.667 | 0.660 | 0.607 | all |
| Kick angle | 1 | 0.80 | 0.667 | | 0.607 | finesse 0.75 at 70, 0.7 at 100; header 0.9 at 85, 0.75 at 100 |
| **Incoming ball** | 1 | 0.849 | **0.748** | **0.640** | 0.582 | driven, low driven, trivela, bicycle |
| Incoming ball | 1 | 0.75 | 0.717 | | 0.702 | finesse |
| Incoming ball | 1 | 0.85 | 0.75 | | 0.705 | power, chip, header |
| **Ball height, first time** | 1 | 0.75 | 0.583 | | 0.508 | driven, low driven, finesse, trivela, bicycle |
| Ball height, not first time | 1 | 0.90 | 0.833 | | 0.803 | same types |
| Ball height (power, chip, header) | 1 | 0.75 | 0.583 | | 0.508 | their first-time curve is empty; whether first-timers then get this ×0.5 or no reduction is Not found |
| Vertical speed / bounce | 1 | 0.75 | 0.583 | | 0.508 | finesse 0.7 at 100 |
| Your running speed | 1 | 0.85 | 0.75 | | 0.705 | finesse 0.75 at 70, 0.7 at 100 |
| Animation | 1 | 0.80 | 0.667 | | 0.607 | all |
| Balance (attribute Inferred: Balance) | 1 | 0.80 | 0.667 | | 0.607 | headers 0.3 at 100 |

**Note:** whether each reduction uses Finishing, Long Shots or Volleys depending on the situation is **Not found**. Whatever the attribute is, nothing happens at 40 or below.

### PlayStyle multipliers

**In data** ([3] arrays = none / PS / PS+). Details are in [PLAYSTYLES.md](PLAYSTYLES.md).

| PlayStyle | Effect on error | Other effects |
|---|---|---|
| Finesse Shot | total difficulty ×1 / **0.95 / 0.9**; kick angle ×1 / 0.975 / 0.95 | full spin at Curve 95 / 90 instead of 100 |
| Power Shot | ×1 / **0.9 / 0.8** | wind-up 40 / 36 / 34 ticks; animation ×1 / 0.9 / 0.75 |
| Chip Shot | ×1 / **0.5 / 0.25** | power assistance 0.2 / 0.3 / 0.4; PS+ minimum ticks ×0.5 |
| Precision Header | ×1 / 0.95 / 0.9 | faster, lower headers |
| Low Driven Shot | ×1 / **0.85 / 0.8** while relative power ≤ 1.0, then ×1 by 1.04 | animation ×1 / 0.9 / 0.8; no speed change |
| Acrobatic | ball height, bicycle animation and kick angle ×1 / 0.9 / 0.85 | |
| Gamechanger | fancy-shot cap 1 / 0.7 / 0, outside-foot difficulty 0.2 / 0.2 / 0 (Inferred link) | trivelas allowed (Community: EA) |
| Driven, trivela, bicycle | ×1 / 1 / 1 | |

### From difficulty to error

**Error cone** (`MaxYawAngleVsDiff`, degrees, **In data**):

| Total difficulty | 0.2 | 0.4 | 0.6 | 0.8 | 1.0 | 1.2 | 1.5 | 2.0 | 2.4 |
|---|---|---|---|---|---|---|---|---|---|
| Laced, low driven, finesse, trivela, chip, bicycle | 6 | 7.5 | 13.8 | 23.5 | 30 | 37 | 47.5 | 60 | 60 |
| **Power shot** | 6 | 6 | 6.7 | 8 | **10** | 14 | 20 | 40 | 60 |
| Header | 15 | 15 | 15.3 | 15.7 | 16 | 21.3 | 29.1 | 48.1 | 70 |

**Notes:**

- The floor is 6° (15° for headers) up to difficulty 0.3. The cone then triples between 0.5 and 1.0 for every shot except power.
- Most likely the cone is the maximum sideways error, with the actual error rolled inside it (**Inferred**).

**Miss bands** (`MissRateDistribution_*`, **In data**). Four miss axes: left-right direction, left-right side, upper-lower and over-under. Each has three difficulty thresholds and a density curve per band (x 0–1, unnamed):

| Shot | Thresholds (low / med / high) | Density at x = 1: low / med / high band (left-right direction) |
|---|---|---|
| Driven, trivela | 0.8 / 1.6 / 2.4 | 0.1 / 0.31 / 0.55 |
| Low driven | 0.8 / **1.3** / 2.4 | 0.10 / 0.16 / 0.57 |
| Finesse | **0.6** / 1.6 / 2.4 | 0.1 / 0.35 / 0.45 |
| Power | 0.8 / **1.0** / **2.2** | 0.1 / 0.19 / 0.38 |
| Chip | 0.8 / 1.6 / 2.4 | 0.1 / 0.3 (at 0.7) / 0.8 |
| Bicycle | 1 / 1.5 / 2 | **0.35** / 0.4 / 0.6 |
| Header | 0.8 / 1.6 / 2 | 0.1 / 0.25 (at 0.7) / 0.68 |

**Notes:**

- Low-driven shots barely miss high or low at medium difficulty: the upper-lower medium density tops out at 0.086, against 0.305 for driven.
- **Side bias** (`DifficultyScalar*`): all 1, except finesse under-hit ×1.4 and lower ×1.1, header upper ×1.2, and chip over-hit ×1.5.
- **Long misses go long (Inferred):** `OverUnderHit_ProbabilityVsDistance` is 0.5 up to 30 ft and 1.0 from 49 ft.
- `OverUnderHit_ProbabilityVsAngle` is 0.5 at 90° and 0.25 at 157°; `OverHit_DifficultyMult` is 1 up to 90°, 0.83 at 127° and 0.25 from 157°.
- `MissShiftRateTowardsAimingFromDifficulty`: 0 up to 0.4, 1 at 2.4. The direction and horizontal miss shifts are 0.

**Vertical error by power** (`ErrorMax/MinTargetYDeltaVsPower`, ft, **In data**; read as the most a shot can miss above / below its target, **Inferred**):

| Power | 0.3 | 0.4 | 0.5 | 0.6 | 0.65 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|---|
| Laced / finesse / trivela / chip, up | 2.0 | 2.1 | 2.7 | 5.0 | 6.8 | 8.6 | 10.9 | 12 | 12 |
| Same, down | 11.3 | 11.0 | 9.8 | 6.8 | 5.4 | 3.9 | 3.0 | 3.0 | 3.0 |
| Power shot, up | 1.6 | 2.1 | 2.9 | 4.4 | 5.4 | 6.3 | 8.1 | 9.7 | 11.3 |
| Power shot, down | 8.7 | 7.8 | 4.6 | 3.1 | 2.6 | 2.1 | 1.5 | 0.9 | 0.9 |

**Notes:**

- Low power misses low; high power misses high. For laced shots the window is balanced (about 6 ft each way) at **power 0.62–0.65**.
- Peak-height error (`ErrorMaxPeakYDeltaVsPower`, laced / trivela) grows from 1 at 0.3 to 20 at full power.

### Clamps: misses pulled back on target

`gp_kickerror_balltoucheffect` is used by every shot slot. The fields are **In data**; their meaning is **Inferred** from the names.

| Clamp | Attribute (unnamed) | Difficulty | Angle (°) | Distance (ft) |
|---|---|---|---|---|
| **Force in net** | 60 → 0, **70 → 0.915**, 90 → 0.95, 99 → 1 | full up to 1.0, half at 1.3 (low bound: half at 1.0, off at 1.3) | full up to 20, half at 30 | full up to 45, half at 55 (low bound: off at 55) |
| Avoid the keeper | 60 → 0, 70 → 0.5, 80 → 0.8, 90 → 0.95, 99 → 1 | full up to 0.5, half at 0.8 | same | same |
| Keep left / right preference | same as above | same | same | same |

So inside about 45 ft (14 m), within about 20° of centre, and with the attribute at 70+, the game most likely keeps your miss in the net (at total difficulty 1.0 or less) and away from the keeper (at 0.5 or less). From 55 ft (17 m) or wider than 30°, the low bounds are off. How the clamps are applied is **Not found**.

### Aim targets (In data, meaning Inferred)

- `TargetAngleVsAimInsidePost`: how far toward the post your aim takes the shot.
  - Laced, finesse, trivela: 0.9 → 0.82.
  - Power: 0.6 → 0.72, 0.81 → 0.83, 1 → 0.85.
  - Chip: 0.75 → 0.65.
- Aiming outside the post: laced stays at 0.82; power reaches 2.0 at full aim; chip 0.65.
- **Power shots aimed inside or just outside the post get ×0.85 error** (`ErrorScalarVsAimInsidePost_Min/MaxAssist` 0.85; outside 0.85 at 0.2 → 1 at 0.5). Other shots: ×1.
- Assisted aim: `AssistedNetHalfWidthRate` laced / power / trivela 3, finesse 4, chip 2; attribute reduce 0.5 → 1; context assist from 30–40 ft.
- The `MediumGoal`, `SmallGoal` and `NoGK` curves are most likely for small-sided modes (Inferred).

### Weak foot

**In data:** `gp_playerattribute_attributes` shooting multiplier 1★ 0.55, 2★ 0.65, 3★ 0.75, 4★ 0.85, 5★ 1.0. What it multiplies is **Not found** (see [ATTRIBUTES.md](ATTRIBUTES.md#weak-foot)). First-time finesse shots can come off the weak foot when locking the foot would be awkward.

---

## Every attribute that affects shooting

| Attribute | What it does to a shot | Best zone | Label |
|---|---|---|---|
| **Finishing / Long Shots / Volleys** | All error reductions above. Force-in-net, keeper-avoid and left/right clamps switch on at 60–70. | 41–99 linear; **91** for the incoming-ball jump; **70** for the clamps | curves In data, attribute split Not found |
| **Shot Power** | Takes speed off: laced −2.29 at 50 → −0.49 at 99; power −4.5 → −1.57 (steepest 97 → 99). Nothing else. | 67–99 (laced), 91–99 (power) | In data, attribute Inferred |
| **Curve** | Finesse side spin 0.2 → 1.0 (full at 100, or 95 / 90 with the PlayStyle); trivela spin 0.85 → 1.2. | 40–70 (finesse spin 0.4 → 0.85) | In data (finesse), Inferred (trivela) |
| **Composure** | Pressure radius: 8 ft → 6 ft outer, 2 → 1.5 ft full. Penalties: needle and zone. | linear on shots | In data |
| **Balance** | Balance reduction, ×0.6 at 100 (headers ×0.3). | linear | Inferred |
| **Heading Accuracy** | The header error asset (cone 15–70°, header reductions). | linear | Inferred |
| **Sprint Speed / Acceleration** | Only through your running speed: sprinting adds up to 0.36 difficulty and ×1.28 on the kick-angle term. | – | In data (terms) |
| **Weak Foot** | Shooting multiplier 0.55–1.0. | 4★ → 5★ (+0.15) | In data |
| **Skill Moves** | `skilMoveFirstTimeDefaultAddtionalError` 1.5 and `Skillmove_First_Time_Error` 0.5, for skill moves straight into a shot. | – | In data, meaning Inferred |
| Penalties | Penalty power and error mapping. | 75–99 | In data ([ATTRIBUTES.md](ATTRIBUTES.md#penalties)) |
| FK Accuracy | **Not found** (no accuracy curve). | – | |
| Vision, Positioning, Reactions | Nothing in the shot data. Positioning only drives AI runs. | – | In data (Vision = 0) |

Clubs perks that boost shooting (+5 for 3–6 seconds) are listed in [ATTRIBUTES.md](ATTRIBUTES.md#temporary-attribute-boosts-in-a-match). The `firsttimer` perk boosts Composure, Shot Power and Balance, not Finishing.

---

## First-time shots

### What is different in the data (In data)

| Field | First-time | After a touch |
|---|---|---|
| Incoming-ball term (`BallInAngleSpeed_*`) | applies (Inferred: only a first-time contact has an incoming ball) | – |
| Ball-height difficulty | same curve (`_FirstTime`); chips and headers have none | same curve, but blended in only from 46–54 ft for driven, low driven, finesse, trivela and bicycle |
| **Ball-height reduction** | **×0.5 at 100** | ×0.8 at 100 |
| Power shot wind-up | 40 ticks (`_FirstTime` = same) | 40 ticks |
| Low driven | allowed (`LowDriven_AllowOnFirstTime` True) | allowed |
| Air-ball aim scalars | ignored (`OnlyConsiderNonFirstTime` True; the scalars are flat 1 anyway) | used |
| Finesse foot lock | only when not awkward | always |
| AI keeper error | still on (`GKEnableFirstTimeErrorOnPredictedOrPerceivedTraj` True; off for chips) | on |
| Kick graphs (speed, angle, spin) | **identical**: no `_FirstTime` speed, elevation or pitch graph exists | identical |
| Animation | `Kicking_EnableFirstTimeRelaxedPoseMatching` True | |

**Notes:**

- `PASSPRECISION_LOB_FirstTimeDiffBonus` 0.6 is for lobbed passes only.
- `skilMoveFirstTimeDefaultAddtionalError` 1.5 applies to skill-move touches.

### The incoming pass: angle and speed

The incoming-ball term is the angle scalar times the speed difficulty (Inferred, from the field pair `AngleDiffScalar` + `DiffVsSpeed`).

| Pass speed (x 0–2) | 0° | 45° | 90° (square) | 145° | 180° |
|---|---|---|---|---|---|
| 1.0 | 0.08 | 0.32 | 0.40 | 0.42 | 0.60 |
| 1.4 | 0.18 | 0.72 | 0.90 | 0.95 | 1.35 |
| 2.0 | 0.48 | 1.92 | 2.40 | 2.52 | 3.60 |

Then × the incoming-ball reduction (0.748 at 90, **0.640 at 91**, 0.582 at 99).

**Notes:**

- **Pass speed matters as much as angle.** A hard pass (1.4) from 45° costs more (0.72) than a soft pass from square (0.40). Going from 1.0 to 1.4 more than doubles the term, and 2.0 makes it 6×.
- **Power shots off a pass are worst:** speed 1.0 already gives 1.80, 4.5× the laced value. This matches EA's FC 25 note "considerably reduced accuracy of first time Power Shots" (**Community**: EA).

**Which way is 0°? (Not found.)** The angle isn't defined in the data. There are two readings:

| Reading | 0° means | Ball from behind (through ball) | Cutback / ball from the goal side | Fits |
|---|---|---|---|---|
| **A. From where the ball came** | ball comes from where you're shooting | 180° → **1.5** (hardest) | about 30–60° → 0.6–0.87 (easy) | EA's FIFA 19 description: square balls and balls from behind are hardest for first-time finesse ([mein-mmo](https://mein-mmo.de/en/fifa-19-title-update-5-pc,296598/)) |
| B. Ball's direction of travel | ball travels the way you shoot | 0° → 0.2 (easiest) | about 120–150° → 1.03–1.11 | the plain angle between the ball's travel and the shot |

**Test it yourself.** In practice, take the same soft pass first time from in front (a lay-off) and from behind (a through ball). Under reading A the lay-off is far more accurate; under reading B the through ball is.

### The 90 → 91 jump

For **driven, low-driven, trivela and bicycle** shots, the incoming-ball reduction is 0.748 at 90 and 0.640 at 91, a 14 % cut in one point. No other curve in the shot data has a step. Finesse, power, chip and header shots don't have it.

### Ball height, bounces and volleys

- **Ground balls are free:** a ball at or below 0.7 ft at contact adds nothing.
- Knee height (2 ft) adds 0.2; at 4 ft it's 1.0.
- First-time shots keep half of that at 99; after a touch you keep 80 %.
- **Don't hit it just after it bounces.** A contact 1–6 ticks after a bounce adds 1.5 (Inferred from `BallBounce_Difficulty` + `TimeSinceBallBounce_Min/Max`). That's more than the worst kick angle. Hit it before the bounce, or let it rise and settle.
- A rising or dropping ball adds up to 1.0 (±6 vertical speed → 0.8).
- For **headers** a dropping ball is nearly free, and a ball at 6 ft is the best height.
- For **bicycle kicks** the best height is 5–6 ft (0.1).
- Power, chip and header shots have an **empty** first-time ball-height reduction curve. After a touch they get ×0.5 at 100; whether a first-timer gets the same or no reduction is **Not found**.

### Diagonal passes and topspin: the verdict

- **No field links the incoming pass direction to the shot's spin.** The kick graphs (speed, launch angle, pitch spin) take power and distance only. They have no first-time or incoming-angle input. Incoming spin only adds difficulty (`BallPitchRotate_Difficulty`).
- **Laced first-timers do get topspin, from power:** −7.7 at 0.5–0.6, −11.3 at 0.8, −14.3 at 0.9, at every distance. Magnus force turns that into dip.
- **What a diagonal pass can change is error.** Under reading A, a forward-diagonal pass at 45° costs ×0.8 against ×1.0 for a square pass, and 0° costs ×0.2. A cleaner strike flies truer, which may be what feels like extra whip.
- **Community:** EA's FIFA 19 TU5 note says the first-time incoming-angle error affects "accuracy, ball speed and ball spin" ([mein-mmo](https://mein-mmo.de/en/fifa-19-title-update-5-pc,296598/)). In FC 27 data, the error term has no spin or speed output; only the miss model and cone are visible. No FC 26/27 community test of first-time topspin was found.

### Why first-timers beat keepers

- **AI keepers (In data):** save difficulty is 49 % time-to-react. A reaction time of 14 ticks or less maxes that term; 28 ticks or more zeroes it (what the time is measured from is Inferred; see [Goalkeepers](#goalkeepers)). No touch means less set-up time.
- **AI keepers also re-position before a shot** (`newgk` reach-time thresholds, near-post bias). A first-timer removes the touch they'd use.
- **Human keepers:** the save-difficulty formula has no time term, but the human still has to react. The right-stick dive pre-set lasts 32 ticks (`SaveQuadrantTimerBeforeShot`), so a quick release makes it a guess.
- **Community:**
  - FC 26 needed two keeper fixes against first-timers: TU 1.2.0 "Reduced overcommitting to one side on far post first-time shots" ([FUTWIZ](https://www.futwiz.com/news/article/fc-26-title-update-full-notes-1-2-0/12658)), and the Holiday Update, which fixed GKs that "react poorly to first time shots" ([EA](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-holiday-update)).
  - SAGE FC (FC 26 Pro Clubs, opinion) says they work because keepers "don't have enough time to react" ([video](https://www.youtube.com/watch?v=geY_5a9oRjo)).

### The perfect first-time shot: checklist

Each line is a data term you can control (**In data** curves; the advice follows from them):

1. **Ask for a soft, ground pass.** Pass speed is the biggest incoming-ball cost (1.0 → 0.4, 1.4 → 0.9, 2.0 → 2.4). A ball at or below 0.7 ft adds no height difficulty.
2. **Take it before it bounces, or well after.** Avoid contacts 1–6 ticks after a bounce (+1.5).
3. **Face roughly where you're shooting.** Within 15° costs 0.2 for laced and 0 for power; 90° costs 0.7. For finesse, about 40° off your body is best (0.10).
4. **Don't sprint into it.** Standing or walking (≤ 0.15) costs 0; a jog (0.3) costs 0.1; a full sprint costs 0.36 and makes the kick-angle term ×1.28.
5. **Take it with space.** Defenders more than 6–8 ft away (Composure sets the exact radius) put no pressure on; a defender in front counts ×1.3.
6. **Get the pass from the right angle.** Under reading A that's in front of you or forward-diagonal (×0.2–0.8); a square pass is ×1.0. Test which reading holds.
7. **Have the attribute at 91+.** That's where the incoming-ball jump is, and 70+ turns the clamps on.
8. **Pick the shot type:**
   - **Laced or low driven** in the box.
   - Low driven only up to relative power 1.0: from 9 m that's about 0.76 of the bar. PS / PS+ cut its error ×0.85 / 0.8.
   - **Finesse** with the PlayStyle for curl around the keeper, at about 0.6 power for maximum topspin.
   - **Avoid power shots off a moving pass.** Their incoming-speed term is 4.5× worse, and the 40-tick wind-up wastes the first-time advantage.
9. **Set the power for height:**
   - Inside about 5.5 m (Near graph): 0.4 → 4°, 0.5 → 6°, 0.6 → 10°, 0.7 → 16°.
   - For a low shot keep it at about 0.5 or less, or use low driven. For the top corner, 0.6–0.7.
   - The vertical error window is balanced at 0.62–0.65.
10. **Total difficulty ≤ 0.3 keeps the cone at its 6° floor** for laced shots, and at or below 0.5 for power shots.
11. **Community (opinion):** preload about 3 bars of power before the ball arrives so the player goes straight into the shot, and use Precision shooting (SAGE FC, [video](https://www.youtube.com/watch?v=geY_5a9oRjo)). Auto shots inside the six-yard box are part of the Competitive preset (EA in-game settings text via [fifauteam](https://fifauteam.com/?p=337819)).

---

## The "perfect window": rise then dip

- **There's no timing window.** Timed finishing is gone (**Community**: EA), and no shot field takes input timing.
- **There is a power window for long shots.** From 66 ft (20 m) or more:
  - power 0.64–0.90 keeps the launch angle at **11.6–13.3°**;
  - speed stays at 27.4–28.5;
  - topspin grows from −8.4 to −14.3.
  - So in that band, adding power adds dip, not height. Magnus force scales with spin, which is why the ball rises and then drops.
- Past 0.96, launch jumps to 14.6° and then 18.75° at full power. Vertical error also grows: up to 12 ft high from 0.8.
- **Inside the box there's no plateau.** Launch angle rises 4–5° per 0.1 of power, so the same power that dips from 25 m flies over from 8 m.
- **Finesse dips most at about 0.6 power** (−9 topspin); above 0.7 topspin falls to −3.5.
- **Community:** NealGuides (FC 27, opinion) says "the more power you apply, the more elevation you're going to get", and that power shots from distance should "go up over the goalkeeper and then dip down" ([video](https://www.youtube.com/watch?v=He4H9XAXTqc)). That matches the Far graph.

---

## Lowest-error shot by scenario

Each recipe applies the data terms above (**In data** values, choices **Inferred**). "Attr" means the shooting attribute.

| Scenario | Best shot | Power | What to avoid | Keeper notes |
|---|---|---|---|---|
| **Cutback or lay-off, 6–12 m, first time** | Laced or low driven | 0.45–0.6 (launch 5–10°); low driven ≤ 0.76 | Hard passes, sprinting onto it, defender in front | AI keeper's time-to-react is maxed if the ball arrives within 14 ticks. Aim 8–12 ft from the keeper. |
| **Square ground cross, first time** | Laced; finesse only if the angle suits your foot | 0.5–0.6 | Fast crosses (term ×2+ above speed 1.4) | AI "far post first-time" over-commit was fixed in FC 26 (Community). |
| **Through ball from behind** | Laced after a touch if reading A holds (from behind = 1.5); first time if B holds | – | – | Test in practice first. |
| **Bouncing ball / volley** | Laced (first-time height reduction ×0.5) | 0.5–0.6 | 1–6 ticks after a bounce (+1.5); ball at 4–5 ft (1.0–1.8) | – |
| **1v1 after a touch, inside the box** | Laced or low driven | 0.5–0.65 | Shooting at full sprint (+0.36, ×1.28); low driven over relative power 1 | Player keepers score distance from keeper to placement (38 %): 5 ft = 0.44, 8 ft ≈ 0.92, 8.4 ft+ = 1.0. |
| **Keeper rushing out** | Chip (PS ×0.5, PS+ ×0.25) | Chip 0.29 = 33 ft carry, 7 ft peak; 0.48 = 54 ft, 11 ft peak | Chips from far (ball-height difficulty ×2 from 55 ft) | No AI trajectory error on chips, but a 120-tick recovery: chips beat position, not reflexes. |
| **Edge of box, 16–18 m** | Laced or finesse (PS) | 0.6–0.7 | Finesse from range (distance curve 2.4 at 1.0) | – |
| **Long range, 20 m+** | Power shot (cone 10° at difficulty 1.0, distance capped at 1.6), or laced at 0.64–0.9 | 0.64–0.9 | Standing power shot (×0.7 speed); power ≥ 0.96 (launch 18.8°) | Ball speed is 14 % of AI and 40 % of player save difficulty, so Shot Power matters most here. |
| **Header** | Header (Precision Header PS) | – | Ball at 0 or 10 ft (0.71 / 0.43); rising ball | Headers use the bicycle error asset for the keeper. |
| **Tight angle / near post** | Low driven | relative power ≤ 1 | – | The AI covers the near post within 40° and 20 ft, 6 ft off the line. EA called near-post low driven "stronger than other options" (Community). |

---

## Goalkeepers

### Save difficulty: AI keepers

**In data:** `gp_goalkeeper_savedifficulty`. The weights multiply down the tree, so the shares below are each term's weight × its parents' weights.

| Group (weight) | Term (weight) | Share of total | Curve |
|---|---|---|---|
| Scenario (0.7) › xGoT (1.0) | **Time to react** (0.7) | **0.49** | 0–14 ticks → 1.0, 20 → 0.8, 28 → 0 |
| | Distance from keeper to placement (0.2) | 0.14 | 0 ft → 0, 4 → 0.2, 8 → 0.8, 12 → 1.0 |
| | Kick placement (0.1) | 0.07 | Not found (no graph); `YDelta` −4 ft → 0.4, −1 to 2 → 0, 4 → 1.0 and `ZDelta` may belong here (Inferred) |
| Scenario › xG (0) | | 0 | |
| Ball (0.2) | **Speed** (0.7) | 0.14 | (normalised) 1.2 → 0, 1.5 → 0.4, 1.7 → 0.5, 1.85 → 1.0 |
| | Ball angle (0.2) | 0.04 | 0–50° → 0.2, 90° → 0 |
| | Spin (0.1) | 0.02 | 10 → 0.15, 20 → 0.5, 25 → 1.0 |
| | Kick type (0) | 0 | |
| Environment (0.1) | Pressure (0.6) | 0.06 | linear |
| | Obstacle / screen (0.2) | 0.02 | linear |
| | Wind (0.1), weather (0.1) | 0.01 each | linear |

Difficulty levels: **LOW above 0.2, MED above 0.4, HIGH above 0.6** (`GK_Save_Difficulty_Level_Threshold`).

### Save difficulty: player-controlled keepers

**In data:** `gp_goalkeeper_be_a_goalkeeper` has its own weights. Inferred: they apply when a human controls the keeper, as in Clubs.

| Group (weight) | Term (weight) | Share | Curve |
|---|---|---|---|
| Scenario (0.6) › xGoT (0.9) | **Distance from keeper to placement** (0.7) | **0.378** | 0 → 0, 5 ft → 0.44, 7.9 → 0.92, 8.4+ → 1.0 |
| | Kick placement (0.3) | 0.162 | `YDelta` ±3.5 ft → 0.4, `ZDelta` ±8 ft → 0.6 |
| | Time to react (0) | **0** | empty |
| Scenario › xG (0.1) | | 0.06 | |
| Ball (0.4) | **Speed** (1.0) | **0.40** | 0 → 0, 2 → 1.0 (spline) |
| Environment (0) | | 0 | |

**What this means for shooting at a human keeper (Inferred):**

- Shot speed (Shot Power) and placement 8+ ft from the keeper are the whole score.
- Spin, screens and pressure don't count.
- The level thresholds in this asset are empty curves; most likely the base 0.2 / 0.4 / 0.6 apply (Not found).

### What save difficulty does (In data, meaning Inferred)

**AI keeper launch errors by level** (`gkpp_errortrajectory*`, x = keeper attribute 0–1; which attribute is Not found):

| Shot (keeper asset) | Time error, LOW | Time error, MED | Time error, HIGH | Depth error |
|---|---|---|---|---|
| Laced, power, trivela, knuckle (default) | 0.5 at 30 → 0 at 70–80 | 1 at 30 → 0.5 at 80 → 0 at 100 | **min 2 at every rating** | MED 0.5–1 at 30 → 0 by 60; **HIGH 2.5 at 30 → 1 at 100** (+ range 1 → 0.5) |
| Finesse | 0.5 → 0 | min 2 | min 2 | MED 1 at 30 → 0.5 at 60 → 0 at 100; HIGH as default |
| Header, bicycle | 0 | 1 at 30 → 0 at 70 | 1 at 30 → 0 at 100 (+ min 0.5 → 0) | 0 |
| **Chip** | **errors off** (`GKEnable*ErrorOnPredictedOrPerceivedTraj` False) | | | |

**Notes:**

- A HIGH-difficulty laced, power or finesse shot always leaves even a 99 keeper about 2 ticks late and 1–1.5 ft out of depth (units Inferred: ticks and feet).
- **Error recovery** (all types):
  - first recovery corrects 35 % (rating 60) to 75 % (90) of the error after 20 (70) to 14 (95) ticks;
  - the rest is corrected after 42 (20) to 16 (100) ticks.
  - When covering a near-post shot, the first recovery takes 24 ticks at 70 down to 8 at 100.
- `GK_TrajectoryRecoveryTimeBeforeArrival`: 30 ticks default, 40 finesse, **120 chip**.
- Errors originate only from the keeper (`ShotErrorOriginAllowedOcurrenceWeights` [FromGk 1, OppositePost 0, PredictedTrajectory 0]).
- `GK_ShotBehaviorErrorProbabilities` [9] = two of nine behaviours at 1 (all 0 for chips); which behaviours is Not found.
- **Catching:** `GkCatchExclusionDifficultyThreshold` 0.2. Most likely no catch above save difficulty 0.2. Picking the right quadrant cuts catch difficulty by `GkCatchPerfectQuadrantSelectionDifficultyReductionFactor` 0.2.
- `newgk`: `GK_Save_Difficulty_Catch_Score` 0.7, `Parry_Close_Score` 0.63.

### Catch or parry

**In data:** `gkpp`.

- `GKCatchVsDeflectHandlingWeight` (Handling): 60 → 0.6, 80 → 0.7, 85 → 0.78, 90 → 0.85, 95 → 0.92, 99 → 0.97.
- Ball speed scores: easy catch below 0.55 (score 1.2); slow 0.6 close / 1.15 far (score 1); fast 1.15 close / 1.7 far (score 0); catch score 0.6. "Close" / "far" are 10 / 40 ticks.
- **A fast shot scores 0 toward a catch, so hard shots are parried almost whatever the Handling.**
- Community: "the gk deflection is very directly related to shot speed" (slider testers, [Operation Sports](https://forums.operationsports.com/forums/forum/soccer/ea-sports-fc-and-fifa/ea-sports-fifa-sliders/26940058-dr4zah-fc27-s-community-slider-set-discussion/page16), Authentic).
- Deflect direction: `GKDeflectControlWeight_ErrorDistMin` 0.54 → 0, 1 → 0.2; `_ErrorDistMax` 0.5 → 0.5, 1 → 1; `GKWarpDeflectClampAngle` 20°; tip-over: `GK_TipOver_CrossBarY_Ratio` 0.8, max angles 45°. EA's Competitive list: "All GK deflections try to get away from danger" (Community: EA).

### Reactions and animation speed (In data)

| Field | Values | Attribute |
|---|---|---|
| `GKLineOfSightDelayedReaction` (screened shots) | 60 → 12, 70 → 10, 80 → 6, 90 → 2 ticks | Reflexes (Inferred) |
| `AnimationPlaybackTimeRatioGK` | 1.4 up to 40, 1.25 at 60, 1.2 at 70, 1.15 at 80, 1.125 at 90, 1.1 at 100 | unnamed |
| `GKTicksForLaunchIndecision` | 5.9 ticks up to about 79, 3.9 at 89, 1.9 at 98 | unnamed |
| `GKTicksForLaunchInactive` | 4 | |
| `GK_Diving_CoverageModifier_PointGraph` | 0 up to 60, 0.2 at 70, 0.5 at 80, **0.9 at 90**, 1 at 100 | Diving |
| `GK_ErrorExclusionRangeVsAttribute` | 2.5 at 30, 3 at 70, 3.5 at 95 | Positioning |
| `GK_Read_Trajectory_Distance_Factor` | 0.4 at 6 ft, 0.2 at 18 ft | – |
| `GKDiveAtFeetYHeightThreshold` | 1.5 ft | – |
| `GKNerfChange*` | ball speed min 1 → 1.11 by 20; XZ distance 1.25 → 6; Y −3.75 to 20 | – |

### Positioning, near post and rushing (In data)

- **Near post:** the keeper covers it within 40° and 20 ft, standing 6 ft off the line (`GK_BasePos_ShouldCoverNearPost_*`).
  - Near-post bias by goal angle: 0 within ±15°, 0.2 just past 15°, 0.25 at 30°, 0.5 at 40°, 1.0 at 50°.
  - By ball angle: up to 2.5.
- `EnableGKCoverFarPost` False. `EnableGKRushChargeToCenter` False (EA removed Rush To Center from open play, Community: EA). `EnableGKRushChargeToContain` True (radius 6–60 ft, 30–150 ft from goal).
- **Auto rush** reach-time thresholds (`newgk`):
  - Normal and Sweeper: 88 up to 8, 80 at 12, 70 at 14.1, 40 at 16;
  - Conservative: 90 → 40 by 14.
  - Box margins: −3 ft (Normal and Sweeper), −6 (Conservative). Effort-only threshold 75 at 60 → 50 at 100.
- **Manual movement in open play:** max speed 0.05 (a sprinter is 0.44–0.53), intensity 0.8, cooldown 35 ticks, input timer 25. This matches EA's FC 26 Holiday Update nerf (Community: EA).
- The ML / RL keeper positioning feature is on, but disabled when the opponent is shooting, near goal, on set pieces and when very out of position (`MLGoalkeeper`).

### Player-keeper controls (In data, `be_a_goalkeeper`)

| Setting | Full assist | Partial assist | No assist / manual |
|---|---|---|---|
| Auto-save radius (ft) | 4.5 | 3.5 | 2 |
| Right-stick angle range, upper / lower (°) | 60 / 60 | 45 / 45 | 30 / 30 |
| Reflex coverage increase | 60 | 30 | 40 |
| Contact cage scalar | – | ×1.1 | **×1.3** |

- Dive pre-set lasts 32 ticks (`SaveQuadrantTimerBeforeShot`); leaning cooldown 32; immediate-save expiry 10.
- Cross coverage: catch ×1.2, deflect / punch ×1.8.
- "Chopped" (shortened) saves (x 0–40, axis not named): reflex contact ×2 at 30 → ×1 at 40; deflect contact ×1.5 → ×1; reflex animation ×0.8 → ×1.
- Mid-height quadrant shrinks with ball speed: ×1.035 at 0 → ×0.76 at 2.
- Community: EA FC 26 controls: flick the right stick to pre-set a dive "for a short period" (matches the 32-tick pre-set), Reaction Dive On Demand with R1 + right stick, and a dive indicator ([EA FC 26 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-gameplay-deep-dive)).
- Community: the FC 26 Holiday Update "greatly reduced movement speed and amount of ground covered when using Manual Goalkeeper Movement in open play" and removed Rush To Center from open play ([EA](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-holiday-update)). No FC 27 note reverses this. Which `be_a_goalkeeper` field holds the manual movement speed is **Not found**.

### Goalkeeper PlayStyles (In data, `gkpp_playstyle`; x axis unnamed, most likely the keeper's attribute)

| PlayStyle | PS curve (0 → 1) | PS+ curve (0 → 1) | Other |
|---|---|---|---|
| Footwork (low shots) | 0 → 0.63 | 0 → 1.0 | EA: "increased performance against low trajectory shots" |
| Far Reach | score 0.71, contact 0.71 | 1.0, 1.0 | dive box ×1.1 / ×1.3 |
| Deflector | angle control 0.72, power 0.68 | 1.0, 1.0 | |
| 1v1 Close Down (code name Rush Out) | error cut 0.71 over 0–12; accel +0.2 | 1.0 over 0–15; +0.35 | rush accel ×1.25 / ×1.5 |
| Cross Claimer (PunchClaimer) | about 0.70 on error, angle, contact, power, accel | about 1.0 | catch resend 50 / 60 ticks |

PS+ is about 1.4× the PS effect everywhere. Context boosts (Reflexes +20 / +40 and others) are in [PLAYSTYLES.md](PLAYSTYLES.md#gk-boosts).

### What beats keepers, by the data

1. **Time** against AI keepers: 49 % of save difficulty; max at 14 ticks or less.
2. **Ball speed** against human keepers (40 %) and for parries (a fast ball scores 0 toward a catch). Shot Power matters most here.
3. **Placement 8–12 ft from the keeper:** 14 % (AI) and 38 % (human).
4. **HIGH difficulty (over 0.6):** guaranteed AI launch error on laced, power, trivela and finesse shots.
5. **Chips:** no AI trajectory error, so they work on position (a rushing keeper), not on error.

---

## Set pieces (short)

- **Penalties:** power and error mapping by Penalties; Composure sets the needle. Both are in [ATTRIBUTES.md](ATTRIBUTES.md#penalties), with two more layers (power error and random aim error, each blended from a low-attribute to a high-attribute curve; both jump at a completely full bar) and the run-up angle limits.
- **Free kicks** (`gp_setplay_setplay`, [11] arrays; the index is most likely power in steps of 0.1, Inferred):
  - Power-shot FK speed 23 → 31, elevation 2 → 19°.
  - Finesse FK speed 21 → 28, elevation 8 → 22°.
  - Spin limits by setting.
  - Curve sets FK spin (50 → 11, 87 → 20, 100 → 30).
  - Dead Ball adds +0.15 / +0.2 curve, power and accuracy, and an 8 / 20 aim preview.
- Penalty finesse error by power bar (`SETPLAY_PK_ErrorPowerBarFinesse`, 11 steps): 0 for steps 0–1, 0.1 for 2–7, 0.2 at 8, 0.45 at 9, 0.75 at 10 (full).

---

## Competitive vs Authentic

- **Shots: no difference in data.** The Authentic database (`databases/simulation`) has no `gp_kickshot` asset and no shot error asset (only lob-pass and trap assets).
- **Keepers:** Authentic turns on `EnablePhysicalDeflectControl` and `UsePartialContactBodyPartMask` (both off in Competitive). That matches EA's "More physics-based GK rebounds" for Authentic (Community: EA).
- **Headers:** EA says Competitive has "Increased heading error relative to Authentic" (Community: EA, FC 26). No header asset differs, so that difference is in code or not in these files (**Not found**).
- Clubs is locked to Competitive (Community: EA).

---

## EA and community evidence

| Claim | Source | Type |
|---|---|---|
| Timed Finishing removed; double-tap = Low Driven | [EA FC 26 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-gameplay-deep-dive) | EA |
| Low Driven speed boost removed; "Shot velocity now scales purely based on core shooting Attributes and input power"; Finesse spin attribute-scaled | [EA FC 27 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive) | EA, matches data |
| "low driven shots, particularly towards the near post, can be stronger than other options" | [EA FC 27 Launch Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-gameplay-developer-launch-update) | EA |
| "Assessing the accuracy of specific shot types alongside goalkeeper positioning"; balance TU mid-November | [EA October Dev Notes](https://www.ea.com/en/games/ea-sports-fc/fc-27/news/fc27-october-gameplay-developer-notes) | EA |
| First-time shot keeper fixes (far post; "react poorly to first time shots") | [FUTWIZ TU 1.2.0](https://www.futwiz.com/news/article/fc-26-title-update-full-notes-1-2-0/12658), [EA Holiday Update](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-holiday-update) | EA (FC 26) |
| First-time incoming-angle error, worst at 90°, balls from behind penalised (FIFA 19) | [mein-mmo](https://mein-mmo.de/en/fifa-19-title-update-5-pc,296598/) | EA (old game) |
| "considerably reduced accuracy of first time Power Shots" (FC 25) | EA forum Live Tuning Update (403; search snippet) | EA (old game), matches data |
| Power shot trajectory and PS accuracy improved; chip accuracy increased | [EA FC 26 TU 1.5.0](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-title-update-1-5-0) | EA (FC 26) |
| GK PlayStyle descriptions (Footwork low shots, Far Reach long shots, 1v1 Close Down close shots) | [EA What are PlayStyles](https://www.ea.com/games/ea-sports-fc/fc-27/news/what-are-playstyles) | EA |
| First-timers beat human keepers on reaction time; preload about 3 bars; Precision shooting; build Shot Power 94–95+, Finishing 92+ | [SAGE FC](https://www.youtube.com/watch?v=geY_5a9oRjo) | Opinion (FC 26) |
| More power = more elevation; power shots rise then dip; near post effective; "Shot power is probably one of the most important stats this year" | [NealGuides](https://www.youtube.com/watch?v=He4H9XAXTqc) | Opinion (FC 27), matches data |
| "gk deflection is very directly related to shot speed"; low shots recorded as normal shots | [Operation Sports sliders thread](https://forums.operationsports.com/forums/forum/soccer/ea-sports-fc-and-fifa/ea-sports-fifa-sliders/26940058-dr4zah-fc27-s-community-slider-set-discussion/page16) | Community (Authentic), matches data |
| Shooting sliders: Regular, Finesse, Chip, Low Driven, Power, Header; no first-time slider; Auto Shots in the Competitive preset | EA settings text via [fifauteam](https://fifauteam.com/?p=337819) | EA via mirror |
| Low Driven PlayStyle text still says "faster ball travel" | [EA What are PlayStyles](https://www.ea.com/games/ea-sports-fc/fc-27/news/what-are-playstyles) | EA; **conflicts with the Deep Dive. The data sides with the Deep Dive**: every low-driven speed field is neutral ([PLAYSTYLES.md](PLAYSTYLES.md#low-driven-shot)) |
| Headers from crosses and corners need "greater precision", but clean contact is "more accurate than in FC 26" | [EA FC 27 Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive) | EA, no numbers |
| No FC 27 patch has changed shooting or keepers yet: TU 1.0.1, 1.0.4 and 1.1 have no balance changes | [EA TU 1.1](https://www.ea.com/games/ea-sports-fc/fc-27/news/update-v1-1-pitch-notes), [Operation Sports TU 1.0.4](https://www.operationsports.com/fc-27-patch-1-04-arrives-tomorrow-patch-notes/) | EA |
| Low drivens "less accurate when shooting" at very high power | [Destructoid TU 1.0.2](https://www.destructoid.com/fc-26-v1-0-2-title-update-1-patch-notes/) | EA (FC 26), matches the relative-power ramp (+2.4 by 1.1) |
| Low drivens beat keepers too easily in the FC 26 beta; EA showed faster keeper dive reactions before launch | [futfc.gg](https://futfc.gg/fc-26-low-driven-shots-getting-nerfed-before-early-access/) | EA via press (FC 26) |
| Keepers "position themselves slightly closer to the near post" on tight angles | [EA FC 25 Gameplay Refresh](https://ea.com/games/ea-sports-fc/fc-25/news/fc-25-pitch-notes-gameplay-refresh-update) | EA (FC 25), fits the near-post bias in `newgk` |
| First-time shots "less responsive than intended when the input was performed late" (fixed) | same | EA (FC 25). The game tracks when your input lands against the incoming ball, but no shot field rewards a timing window |
| Acrobatic shots right after a flick made less accurate, twice | [FUTWIZ TU 1.2.0](https://www.futwiz.com/news/article/fc-26-title-update-full-notes-1-2-0/12658), [EA TU 1.4.0](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-title-update-1-4-0) | EA (FC 26); fits `skilMoveFirstTimeDefaultAddtionalError` 1.5 |
| FC 26 gameplay mod changelog: "under pressure shot error based on attributes", "odd angle shots", "shooting whilst running at speed" | [evoweb (Paulv2k4)](https://evoweb.uk/threads/paul%E2%88%9A-paulv2k4-fc26-gameplay-mod-soon.103322/) | Modding community; names the same three terms as the data (pressure, kick angle, player speed) |
| Low driven to the near post is "extremely difficult for keepers to stop", 2–3 bars | [games.gg](https://games.gg/ea-sports-fc-27/guides/ea-fc-27-shooting-guide/) | Opinion (FC 27) |

No community test with a method was found for first-time topspin, diagonal passes, or save rates by shot type. Reddit and the EA forums couldn't be read directly (blocked / HTTP 403), so those were checked only through search snippets.

---

## Not found / open questions

- How the difficulty terms combine (sum or product), and what "relative distance" 1.0 is.
- Which attribute (Finishing, Long Shots or Volleys) feeds each reduction.
- Which way the incoming-ball angle is measured. Use the in-game test under [The incoming pass](#the-incoming-pass-angle-and-speed).
- How the five power-shot speed graphs combine.
- The tick rate, and the units of spin and of the normalised ball speeds.
- Which keeper attribute drives the error-trajectory curves.
- Live-service tuning: EA can change gameplay through title updates. These numbers are the files on disk on 2026-11-01, before the mid-November balance TU. No FC 27 update so far has changed shooting or keepers (Community: EA patch notes).

## Where the data lives

- Shot kick: `Fifa/Attribulator/Gameplay/groups/gp_kickshot/` (`shooting*`, `*specific`, `signatureabilityeffects`, `opengoal`).
- Shot error: `gp_kickerror/gp_kickerror_passshotcontexteffectshot*`, `gp_kickerror_balltoucheffect`.
- Keepers: `gp_goalkeeper/` (`savedifficulty`, `be_a_goalkeeper`, `gkpp*`, `newgk`, `goalkeeper`, `line_of_sight`, `deflect`, `MLGoalkeeper`).
- Physics: `gp_physics/` (`airflow`, `physics`, `soccerball`).
- Authentic overrides: `.../databases/simulation/groups/`.
- Slot → asset map: `Gameplay/gameplayattribdb`.
