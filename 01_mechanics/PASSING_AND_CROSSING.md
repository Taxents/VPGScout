---
id: passing-and-crossing
title: "FC 27 passing and crossing: pass types, error, speed, attributes and PlayStyles"
scope: fc27-clubs-11v11-competitive
topics: [passing, crossing, through-balls, cutbacks, pass-error, pass-speed, playstyles, attributes, tiki-taka, incisive-pass]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213; files read 2026-11-01, checked 2026-11-03). TU 1.2.0 (mid-Nov) not yet out"
sources: [game-files, ea-official, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  How every FC 27 pass type behaves in the game files: travel time, how attributes and PlayStyles speed it up,
  and which error terms (body angle, first-time angle, incoming speed, pressure, running speed, distance) make it
  miss. Includes the FC 27 changes EA announced (strict through-ball aim, manual dinks, crosses into space,
  Tiki Taka and Pinged Pass no longer helping the receiver). Shooting is covered in SHOOTING.md; this file is
  everything else you do with the ball at your feet before the shot.
related: [shooting, attributes, playstyles, first-touch-dribbling, set-piece-mechanics, chance-creation, fc27-gameplay-changes-fc26-to-fc27]
---

# FC 27 passing and crossing

Shooting, keepers and first-time *shots* are in [SHOOTING.md](SHOOTING.md) (see its "First-time shots" section). This file doesn't repeat them. Receiving the ball (trap error, First Touch) is in [FIRST_TOUCH_DRIBBLING.md](FIRST_TOUCH_DRIBBLING.md). What actually creates goals at VPG level is in [`04_tactics_team_play/CHANCE_CREATION.md`](../04_tactics_team_play/CHANCE_CREATION.md).

**Units and labels.** Distances are feet (ft; 10 ft ≈ 3 m). Times are game ticks; the tick rate isn't in the files, so compare ticks only with each other. Curves are linear between the points shown. "Attribute" on a curve is often unnamed in the file; which attribute feeds it is then **[GAME, attribute inferred]**, from the asset name and EA's attribute descriptions. All values are Competitive (Clubs is locked to Competitive).

Source assets (all under `Fifa/Attribulator/Gameplay/groups/`): `gp_kickpass_passing`, `gp_kickpass_cross`, `gp_kickpass_signatureabilityeffects`, `gp_kickpass_targetcalc_scoring_*`, `gp_kickpass_receiverselection_*`, `gp_kickpass_tuningtable_*`, `gp_kickpass_passing_precisionpass`, `gp_kickerror_passprecision`, `gp_kickerror_passshotcontexteffect<type>` (one per pass type).

---

## 1. Answer first

1. **Through balls now go exactly where you aim.** [EA GDD, 29 Jul 2026] "Passes now strictly follow your directional input". [GAME] the assisted through-ball target scoring (`targetcalc_scoring_through`, `..._through_lob`) has every passing-lane block weight set to 0 and a 40° aim window. The semi-assisted ground version (`..._through_ground_semiassist`) still weighs lanes (block scalars 3.5–4) with a 90° window. Which asset each controller setting uses is inferred from the names.
2. **Dinked passes are fully manual** [EA]. [GAME] every pass tuning table has `DinkPassAssistanceMode = DinkPassAssistance_Mode_Manual`.
3. **Crosses go into space, and aim and power decide where** [EA]. With humans on both sides that rewards a crosser who aims at a zone and a runner who times the run. In our VODs the crosses that score are low and driven across the six-yard box, not lofted (see CHANCE_CREATION).
4. **The biggest pass-error terms you control:** passing across or behind your body, first-time passes from a ball coming from behind you, hitting the ball hard, and passing while sprinting. The attribute cuts each by at most 40–75 % ([§4](#4-what-makes-a-pass-miss)).
5. **Pass speed comes mostly from the pass type**, then a little from the attribute and the PlayStyle. Driven ground passes are about 15 % quicker than normal ones at 30 m. A high passing attribute saves about 5–8 % (ground) or about 20 % (lobbed, at 30 m). Pinged Pass and Whipped Pass save at most a few percent at range ([§3](#3-what-makes-a-pass-fast)).
6. **Tiki Taka and Pinged Pass no longer help the receiver's first touch** [EA GDD]. The receiver's Ball Control and First Touch PlayStyle do that now ([FIRST_TOUCH_DRIBBLING.md](FIRST_TOUCH_DRIBBLING.md)).

---

## 2. Pass types

Controller names are EA's default (PlayStation) layout. The "asset" column is the error asset (`gp_kickerror_passshotcontexteffect<asset>`), each with its own PlayStyle scalar.

| Pass | Input | Error asset | PlayStyle scalar [none / PS / PS+] (lower = less error) | Most likely PlayStyle [GAME, pairing inferred] | FC 27 change [EA GDD] |
|---|---|---|---|---|---|
| Ground pass | X | `groundpass` | 1 / 1 / 1 | none | none |
| Driven ground pass | R1 + X | `groundpassdriven` | 1 / 0.85 / 0.65 | Pinged Pass | Pinged Pass lost its receiver trap help |
| Tiki-taka (quick first-time) ground pass | first-time X | `groundpasstikitaka` | 1 / 0.85 / 0.7 | Tiki Taka | lost animation boost and receiver trap help |
| Dinked ground pass | L1 + R1 + X | `groundpassdinked` | 1 / 0.75 / 0.5 | unclear | fully manual |
| Ground through ball | Triangle | `throughpass` | 1 / 0.9 / 0.75 | Incisive Pass | strict aim, no lane steering |
| Driven ground through | R1 + Triangle | `throughpassdriven` | 1 / 0.85 / 0.75 | Incisive Pass | strict aim |
| Dinked through | L1 + R1 + Triangle | `throughpassdinked` | 1 / 0.75 / 0.5 | unclear | fully manual |
| Lofted pass | Square | `lob` | 1 / 0.9 / 0.75 | Long Ball Pass | none |
| Driven lofted pass | R1 + Square | `lobdriven` | 1 / 0.9 / 0.75 | Long Ball Pass | none |
| Lofted through ball | L1 + Triangle | `lobthrough` | 1 / 0.95 / 0.85 | Long Ball or Incisive | strict aim |
| Driven lofted through | L1 + R1 + Triangle | `lobthroughdriven` | 1 / 0.95 / 0.85 | Long Ball or Incisive | strict aim |
| Cross, lofted | Square (wide) | `crosshigh` | 1 / 0.7 / 0.35 | Whipped Pass | into space; aim/power matter more |
| Cross, low (driven) | Square ×2 | `crosslow`, `crosslowdriven` | 1 / 0.9 / 0.8 | Whipped Pass | as above |
| Cross, ground | Square ×3 | `crossground` | 1 / 0.7 / 0.3 | Whipped Pass | as above |
| Precision pass (ground / lob) | R2-type modifier [ANALYSIS: name from asset] | `precisiongroundpass(lob)` | 1 / 1 / 1 | none | none |
| Headed pass / through / clearance | header | `header*` | 1 / 0.66 / 0.33 | unclear | none |

**Cutbacks** have no asset of their own. A cutback is a ground pass or a ground/low cross played backwards from near the byline, so it uses `groundpass` or `crossground`/`crosslow` with a large body angle (the passer faces the byline and plays back) [ANALYSIS]. That's why the body-angle rows in §4 matter for cutbacks.

**Incisive Pass (the PlayStyle) in numbers** [GAME, `signatureabilityeffects`, `gp_kickpass_passing`]: through and precision ground passes stay lower (max height ×0.25 / ×0.1), get ×2 / ×3 backspin so they hold up for the runner, +0.1 / +0.2 swerve, and +0.02 / +0.05 "attribute boost" (most likely +2 / +5 points on a 0–1 scale; unit not stated). Plus the through-pass error scalar above. Full PlayStyle tables are in [PLAYSTYLES.md](PLAYSTYLES.md#passing-ids-813); this file doesn't repeat them.

---

## 3. What makes a pass fast

**Answer:** pass type first, then distance, then the attribute blend, then the PlayStyle. Power on the bar mostly sets distance, not speed.

### 3.1 Travel time by pass type [GAME, `gp_kickpass_passing`, `gp_kickpass_cross`]

Ticks to cover the distance. Lower is faster.

| Pass type (curve) | 45 ft (14 m) | 100 ft (30 m) | 150 ft (46 m) |
|---|---|---|---|
| Ground pass, base (`TravelTimeGroundPass`) | 56 | 117 | 170 |
| Ground pass, high attribute (`...HighAtt`) | 52 | 111 | 165 |
| Driven ground, base (`TravelTimeGroundPassHard`) | 46 | 100 | 155 |
| Driven ground, high attribute (`...HardHighAtt`) | 42 | 92 | 150 |
| Ground through, manual into space (`TravelTimeManualGroundThroughToSpace`) | 55 | 94 | about 120 |
| Ground through, min / max leading (`TravelTimeGroundThroughMin/MaxLeading`) | 60 / 90 | 110 / 150 | about 151 / 195 |
| Lofted pass, base (`TravelTimeLob`) | about 78 | about 128 | about 175 |
| Lofted pass, max skill (`TravelTimeLob_MaxSkill`) | about 68 | about 102 | 150 |
| Driven lofted (`TravelTimeLobDriven`) | about 64 | about 106 | about 144 |
| Lofted through, regular (`TravelTimeLobThrough_Regular`) | about 89 | about 127 | 170 |
| Lofted through, hard / driven (`..._Hard`) | about 74 | about 111 | 150 |
| Lofted cross (`TravelTimeLoftedCrossVsDistance`) | about 90 | about 117 | 143 |
| Driven lofted cross (`TravelTimeLoftedCrossHardVsDistance`) | about 64 | about 90 | 118 |
| Low cross / low cross hard | 54 / 49 | 90 / 81 | 140 / 120 |
| Ground cross / ground cross hard | 50 / 37 | 87 / 70 | 115 / 100 |
| Early lofted / early low / early ground cross | about 51 / 42 / 49 | about 102 / 85 / 87 | 139 / 115 / 120 |

"About" = read between curve points.

**What this means [ANALYSIS]:**
- At 30 m a driven ground pass arrives about 15 % sooner than a normal one, and a hard ground cross about 40 % sooner than a lofted cross. Defenders have that much less time to step in.
- The lofted cross is the slowest delivery in the game: about 117 ticks at 30 m against 70 for a hard ground cross. Our VOD sample fits: lofted crosses produced 3 of 241 goals, ground/low crosses and cutbacks 41 (CHANCE_CREATION).

### 3.2 How the attribute speeds passes up [GAME]

- **Ground passes:** the file holds a low-attribute and a high-attribute travel-time curve, blended by `PASS_PlayerAttributeToLowToHighAttributeWeight`: weight 0 at attribute ≤ 50, 0.4 at 70, 1.0 at 100 (attribute unnamed; Short Passing **inferred**). So a 70 passer gets 40 % of the 5–8 % saving and a 99 passer all of it. Flat fields `PASS_SpeedReduceRateByAttr` 0.25 and `PASS_TravelTimeReduceRateByAttr` 0.15 also scale with the attribute (already in [ATTRIBUTES.md](ATTRIBUTES.md#short-passing)).
- **Lofted passes:** `TravelTimeLob_AttributeBlend` blends base → max-skill: 0 up to 50, 0.20 at 64, 0.57 at 79, 0.875 at 91, 1.0 at 100 (attribute unnamed; Long Passing **inferred**). At 30 m that's about 128 → 102 ticks, a **20 % faster** lofted pass for a 91+ passer. Most of the gain is between 64 and 91.
- **Lob difficulty by attribute** (`gp_kickerror_passprecision` › `LOB_AttributeToDiffMultiplier`): ×1 at ≤ 66, ×0.80 at 82, ×0.52 at 88, ×0.36 at 90, ×0.20 at 100. The 85 → 90 step is the best five points (already in [ATTRIBUTES.md](ATTRIBUTES.md#long-passing)).

### 3.3 How PlayStyles speed passes up [GAME, `signatureabilityeffects`]

Each moves part of the way from the normal travel time toward the driven one.

| PlayStyle | Field | PS | PS+ | Saving vs no PlayStyle [ESTIMATE: from §3.1 at the stated distance] |
|---|---|---|---|---|
| Pinged Pass | `SA_BulletPass_*_RateTowardDrivenPassTimeVsDistance` | 0.40 at 0 ft → 0.15 at 20 ft → 0.10 at 40 ft+ | 0.70 → 0.35 → 0.25 | 45 ft: PS about −2 %, PS+ about −4.5 %. Strongest on short passes |
| Long Ball Pass | `SA_Lob_RatioTowardDrivenLobThroughTravelTime` | 0.15 | 0.35 | lofted through at 30 m: PS about −2 %, PS+ about −4.5 % |
| Whipped Pass | `SA_Cross_RatioTowardDrivenLoftedCrossTravelTime` | 0.15 | 0.40 | lofted cross at 30 m: PS about −3.5 %, PS+ about −9 % |

**[ANALYSIS]** These are small. Pinged and Long Ball are mostly worth their **error** scalars (driven ground ×0.85 / ×0.65; lob ×0.9 / ×0.75), not their speed. Whipped Pass+ is the only one that changes delivery speed much, and its cross-error cut (×0.35 lofted, ×0.3 ground) is the largest pass-error cut in the game.

---

## 4. What makes a pass miss

**Answer:** pass error is built like shot error (difficulty terms → attribute reduction → PlayStyle scalar → error). The framework, clamps and miss distributions are described in [SHOOTING.md](SHOOTING.md#shot-error). Below are the **pass-specific** values, read per asset [GAME]. How the terms combine (sum or product) is in compiled code and **not found**.

### 4.1 Body angle: passing across or behind yourself (`KickAnglePower_DiffVsAngle`)

x = angle between where you face and where the pass goes.

| Pass type | 0–15° | 45° | 90° | 120° | 135° | 150° | 180° |
|---|---|---|---|---|---|---|---|
| Ground pass, driven, tiki-taka | 0 | about 0.14 | 0.35 | 0.5 | about 0.65 | 0.8 | 1.1 |
| Dinked ground pass | 0 | 0.4 | 0.65 | about 1.0 | about 1.1 | about 1.2 | 1.4 |
| Ground / driven / dinked through ball | 0 | about 0.23 | about 0.57 | 0.8 | 1.0 | 1.25 | **2.0** |
| Lofted through / driven lofted through | 0 (to 30°) | about 0.11 | 0.7 | about 1.4 | 1.8 | about 2.0 | **2.4** |
| Lofted / driven lofted pass, precision passes | 0 | about 0.23 | about 0.57 | 0.8 | about 0.9 | about 0.95 | 1.1 |
| Low / low driven cross | 0 (to 85°) | 0 | about 0.05 | about 0.5 | 0.75 | about 0.85 | 1.1 |
| Lofted / ground cross | 0 | about 0.23 | about 0.57 | 0.8 | about 0.9 | about 0.95 | 1.1 |
| Headed passes | 0.2 | about 0.4 | 0.6 | about 0.86 | about 1.0 | about 1.1 | 1.2 at 160°, 0.75 at 175° |

How much the attribute removes (`KickAnglePower_Attribute_ReduceRate`, share kept, x = attribute ÷ 100):

| Pass type | ≤ 40–50 | 75 | 85 | 90 | 100 |
|---|---|---|---|---|---|
| Ground through, precision ground | 1 | 0.9 | 0.75 | **0.45** | **0.25** |
| Driven ground through | 1 | 0.95 | 0.9 | 0.8 | 0.65 |
| Driven ground, tiki-taka | 1 | about 0.8 | about 0.65 | 0.6 | 0.4 |
| Lofted through (both) | 1 | 0.89 | 0.78 | 0.65 | 0.4 (at 99) |
| Lofted pass / driven lofted | 1 | about 0.8 | 0.7 | about 0.6 | 0.4 |
| Low crosses | 1 | about 0.85 | about 0.7 | about 0.55 | 0.39 |
| Dinked ground, headers, ground cross (own curve: 1 → 0.6); ground pass and lofted cross have no own curve (the general 1 → 0.6 one most likely applies, inferred) | 1 | about 0.77 | about 0.67 | about 0.63 | 0.6 |

**[ANALYSIS] What this means:**
- **A lofted through ball over your shoulder is the riskiest pass in the game:** difficulty 1.8 at 135° and 2.4 straight back, against 0.5 / 1.1 for a ground pass. Open your body before you play it.
- **Ground through balls from a high passer are forgiving:** 85 → 90 cuts the kept share from 0.75 to 0.45. That's the steepest step in any pass curve and a reason for CAMs and CMs to buy Long Passing (attribute inferred) to 90.
- **Cutbacks:** the low and driven-low cross assets ignore body angle up to 85°, so a low cross pulled back from the byline costs nothing extra until you're turned more than 85°. A ground pass played back costs 0.35 at 90° [ANALYSIS: cutting back with a low cross (Square ×2) from the byline is the cleaner input].

### 4.2 First-time passes: where the ball comes from (`BallInAngleSpeed_*`)

x = incoming-ball angle (degrees). Which way 0° points isn't stated; SHOOTING.md has the same open question for first-time shots ("reading A" vs "reading B"). The values:

| Pass type | 0° | 45° | 90° | 110–120° | 135° | 155° | 180° |
|---|---|---|---|---|---|---|---|
| Ground pass, tiki-taka | 0.2 | 0.5 | 0.7 | 1.0 | about 1.3 | about 1.5 | 1.8 |
| Through balls (all three ground types) | 0.2 | 0.8 | 1.0 | 1.0 | 1.25 | **2.5** | **3.0** |
| Everything else (lobs, crosses, driven ground, headers) | 0.2 | 0.8 | 1.0 | about 1.1 | about 1.25 | about 1.4 | 1.5 |

Incoming ball speed (`BallInAngleSpeed_DiffVsSpeed`, normalised 0–2): ground, driven and tiki-taka passes 0 → 0.5 at 1.0 → 2.4 at 2.0; most other types 0 → 2.4 straight; lofted throughs start at 0.7 (a first-time lofted through is never free).

Attribute reduction of the first-time term (share kept at 100): ground and tiki-taka **0.4**; driven ground 0.6; **through balls 0.84**; everything else 0.7.

**[ANALYSIS]** A first-time through ball is the one first-time pass the attribute barely helps (0.84 kept at 100) and it has the steepest angle curve (3.0). Under either reading of the angle, take a touch before a through ball when the ball comes from the bad side. First-time ground lay-offs, on the other hand, get the biggest attribute cut (0.4) and the gentlest curve. That fits the VOD data: the one-touch lay-off is the most common final ball (CHANCE_CREATION §2).

### 4.3 Other terms (same in nearly every pass asset)

| Term | Field | Values | Note |
|---|---|---|---|
| Kick power | `MODIFIER_KickPower` (x 2–22, most likely ball speed) | ×0.45 at 2, ×0.7 at 12, ×1.0 at 18.8, ×1.3 at 22 | Hitting a pass harder raises error by up to 30 % [attribute-free] |
| Pressure | `Pressure_Difficulty` (0–1 pressure score) | 0 → 0.40 at 0.59 → 0.60 at 0.79 → 1.0 | Composure sets the pressure radius (8 ft → 6 ft, [ATTRIBUTES.md](ATTRIBUTES.md#composure)). Lofted throughs have no pressure term; driven lofted throughs jump to 0.6 at the first touch of pressure. Headed through balls: up to 1.5 |
| Pressure angle | `PressureAngle_Difficulty` | ×1.30 from in front, ×1.17 at 90°, ×1.0 at 110°, ×0.90 from behind | |
| Running speed | `Momentum_PlayerMoveSpeed_Difficulty` (normalised speed) | 0 up to 0.15, 0.1 at 0.3, 0.2 at 0.4, 0.36 at 0.5 | Passing at full sprint adds error. Attribute keeps 0.7 at 100. Not present on dinked passes or headed throughs |
| Distance | `RelativeDistanceDifficulty` (distance ÷ the pass type's range) | ground: 1.16 at 0.45, 1.66 at 0.67, 2.4 at 1.5; lobs: 2.0 at 1.0; low crosses: straight 0 → 2.4 | Long passes are harder, steeply for ground passes |
| Ball height on first-timers | `BallHeight_Difficulty` (ft) | 0 to 0.4 ft, 0.30 at 1.6, 0.53 at 3.0, 0.70 at 4.1, 0.80 from 7.6 | First-time passes off a bouncing or dropping ball |
| General attribute reduction | `Attribute_ReduceRate` | 1 up to 40, linear to 0.6 at 100 (driven ground: 1 up to 60, 0.83 at 90, 0.68 at 100; low driven cross: 0.75 at 92, 0.67 at 100) | So the passing attribute removes at most 32–40 % of the summed difficulty |
| Animation | `Animation_*_Difficulty` | lace 0.1, finesse 0.2, clearance 0.25, sliding 0.5, scoop 0.75, bicycle 0.35, fancy up to 0.6 | Fancy (flair) pass animations add up to +0.6; Gamechanger caps this (PLAYSTYLES) |
| Corner contests | `UserAction_CornerBattleScalarUncontested` / `...FromScore` | ×0.8 when uncontested; up to ×1.5 when you lose the contest | Applies to headed passes too. See [SET_PIECE_MECHANICS.md](SET_PIECE_MECHANICS.md#3-corners) |

**Vision** feeds the pass-assist fan and which complex passes the game "sees" (0 below 60, 0.70 at 90; table in [ATTRIBUTES.md](ATTRIBUTES.md#vision)). In this build the Vision *difficulty* term is zero (`Vision_Difficulty` flat 0, `Vision_Attribute_ReduceRate` flat 1) [GAME]. So for a fully manual passer Vision does little except unlock PlayStyles [ANALYSIS].

---

## 5. Through balls in FC 27

**Answer:** aim where the runner will be. The assist no longer looks for an open lane; it scores targets by how close they are to your stick direction and your power [EA + GAME].

| Item | Value [GAME] | Asset |
|---|---|---|
| Passing-lane block weights (assisted through, assisted lobbed through) | all 0 | `targetcalc_scoring_through`, `..._through_lob` |
| Max angle from your aim considered | 40° near and far | same |
| Semi-assisted ground through: lane weights / max angle | 3.5–4 / 90° | `..._through_ground_semiassist` |
| Receiver score vs aim error | 10 at 0°, 8.6 at ±18–25°, 0 at 90° | `receiverselection_through` |
| Receiver score vs power error (pad power vs ideal) | 10 at 0, 9.75 at ±0.1, 6.7 at ±0.55, 0 at ±1 | same |
| Leading (how far ahead of the runner) vs receiver speed | ×0.7 standing, ×0.75 at 0.2, ×0.9 at 0.5 | `tuningtable_groundthrough` |
| Early first-time launch | disabled when several receivers are possible | `tuningtable_groundthrough` |
| Through-ball attribute effect (`PASS_ThroughAttributeEffect`) | 0 up to 60, 0.2 at 80, 0.46 at 90, 0.96 at 99 | `gp_kickpass_passing` (Long Passing **inferred**; table in ATTRIBUTES) |

**[ANALYSIS] What this means in 11v11 with humans:**
- A runner who bends the run toward the passer's stick line gets found. A runner who drifts away from where the passer is aiming doesn't, because the game no longer moves the ball to him. Our VOD final-pass profiles say the same: strikers who stay level and bend away on the CB's shoulder get found; static strikers between the CBs don't (CHANCE_CREATION §3).
- Semi-assisted users still get some lane help (if the asset mapping is right). That would favour semi over manual for through balls; it's untested.
- The receiver score falls fast with power error. Over-hitting into a rushing keeper is the commonest failed through ball in our VODs (CHANCE_CREATION §3.3).

---

## 6. Crossing in FC 27

**Answer:** EA made crosses go "into space more often rather than directly onto a specific player", with aim and power having "a much bigger impact" [EA GDD]. In the files, crosses keep a full assist mode with simplified receiver selection, but every assist mode now allows precision crosses [GAME].

| Item | Value [GAME, `gp_kickpass_cross`] |
|---|---|
| Assist cone, semi-assisted | 15–30° |
| Assist cone, full assist | 30–60° |
| Precision cross allowed | semi and full (`PrecisionCrossEnableFor*` True) |
| Simplified receiver selection | full assist only; penalties: offside 5, close to the keeper 21 → 0 over 21 ft |
| Cross penalty by distance outside the box (`CrossPenVsDistOutsideBox`) | 0 at the box line, 13 at 20 ft, 25 at 30 ft, 40 at 40 ft, 60 at 60 ft |
| Early-cross zone (`PitchZoneEarlyCrossDistFromSideLine`) | 24–42 ft in from the touchline |
| Cross distance vs power | linear, 0.75 of max at full power |
| Spin by Crossing (`PASS_CrossSpinRateVsAttribute`) | 0.10 at 50, 0.225 at 70, 0.45 at 80, 0.80 at 90, 1.0 at 95 (attribute inferred) |
| Spin (lofted / low / ground / early) | [2, −14] / [25.5, −3] / [22, 0] / [3, −14] |
| Lofted cross peak height, lowest vs highest attribute | 14 → 26 ft vs 12 → 20 ft (40 → 200 ft crosses): better crossers hit flatter |

**[ANALYSIS]**
- "Into space" means the ball goes to the aimed zone, so a runner who isn't there gets nothing. In our VOD set, the crosses that scored were low or ground balls across the six-yard box (41 goals), finished first time by a near-post runner in two-thirds of cases. High crosses produced 3.
- Whipped Pass+ is the crosser's PlayStyle: ×0.35 / ×0.3 error on lofted / ground crosses, ×1.2 spin, about 9 % faster lofted crosses.
- For the header side (clean contact rarer, more accurate when clean [EA GDD]) see [SHOOTING.md](SHOOTING.md) (Header) and [SET_PIECE_MECHANICS.md](SET_PIECE_MECHANICS.md).

---

## 7. Passing attributes and PlayStyles: what to buy [ANALYSIS]

| Role | Buy | Why (numbers above) |
|---|---|---|
| CAM / CM who plays the final ball | Long Passing (inferred) to 90; Short Passing 80+; Vision 75–80 for PlayStyle unlocks | Through-ball body-angle term 0.75 → 0.45 kept from 85 → 90; lob difficulty ×0.52 → ×0.36 from 88 → 90; Incisive Pass needs Vision 75, Long Pass 80, Curve 80 |
| Wide player / wing-back who crosses | Crossing 90+; Whipped Pass (+ if possible) | Cross spin 0.45 → 0.80 from 80 → 90; Whipped Pass+ ×0.3–0.35 cross error |
| Deep playmaker | Long Passing 90, Pinged Pass | Lob speed blend near full at 91; driven ground error ×0.65 with PS+ |
| Striker (link play) | Short Passing 75–80 | Lay-offs are first time from awkward angles; the ground-pass first-time term is cut most by the attribute (0.4 kept at 100) |

Unlock thresholds (on-disk table; live Clubs may differ): Incisive Vision 75 / Long Pass 80 / Curve 80; Pinged Long 85 / Short 80; Long Ball Vision 85 / Long 80; Tiki Taka Reactions 80 / Ball Control 80 / Short 75; Whipped Crossing 80 / Long 75 [GAME, PLAYSTYLES.md].

**Tiki Taka in FC 27:** it keeps a first-time ground-pass error cut (×0.85 / ×0.7; difficulty-reduction curve ×0.5 on easy passes to ×0.9 on hard ones) and lower pass height (×0.5 / ×0.1). EA removed its animation speed boost and its receiver trap-error help [EA GDD]. [GAME] no Tiki Taka animation field exists in this build, which matches. The receiver-side arrays `PlayStyleReceivingPass` (×0.9 / ×0.8) still exist in the trap assets. Whether they belong to First Touch, or are the removed Tiki Taka / Pinged effect left in the data but no longer applied, is **not found** (logged in `_meta/CONFLICTS.md`).

---

## Confidence and gaps

- **High:** the EA quotes (GDD, 29 Jul 2026) and the raw field values above (read from the TU 1.1.0 files).
- **Medium:** which attribute feeds each unnamed curve (Short Passing for ground, Long Passing for lobs and through balls, Crossing for crosses). These follow EA's descriptions, not a field.
- **Medium-low:** which controller assist setting uses which target-scoring asset; the semi-assisted lane-weighting finding depends on that.
- **Unknown:** how the difficulty terms combine; the tick rate; the incoming-angle reference direction; whether `PlayStyleReceivingPass` is live. Our VODs can't show pass error directly (no replays, high cameras).
- **Retest after TU 1.2.0:** EA's October notes say no passing changes are planned, but re-diff the `gp_kickpass` and `gp_kickerror` assets anyway.
