---
id: set-piece-mechanics
title: "FC 27 set-piece mechanics: corners, free kicks and penalties"
scope: fc27-clubs-11v11-competitive
topics: [set-pieces, corners, free-kicks, penalties, composure, dead-ball, headers, goalkeepers]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213; files read 2026-11-01, checked 2026-11-03)"
sources: [game-files, ea-official, community, vod, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  How corners, free kicks and penalties work in FC 27, from EA's notes and the game files: the reworked corner
  (camera to the box, no auto-positioning, Avoidance on R1/RB, a contest score on headers), corner delivery
  physics, direct and crossed free kicks (what Curve, Shot Power and timing do), and penalties (composure ring,
  power-bar error by penalty type, run-up). What wins set pieces at VPG level is in
  04_tactics_team_play/SET_PIECES_COMPETITIVE.md.
related: [passing-and-crossing, shooting, attributes, playstyles, set-pieces-competitive, fc27-gameplay-changes-fc26-to-fc27, fc27-title-updates-clubs]
---

# FC 27 set-piece mechanics

Assets (under `Fifa/Attribulator/Gameplay/groups/`): `gp_setplay_cornerkick`, `gp_setplay_shortcorner`, `gp_kickpass_cornerkick`, `gp_setplay_ballaim_{corner,fkshot,fklob,init_*}`, `gp_setplay_setplay`, `gp_setplayshot_{fk,pk,pkchip,pkfinesse}`, `gp_setplaycomposure_pk`, `gp_setplayaim_pk`, `gp_setplay_penaltykick`, `gp_setplay_settings`, `gp_setplay_timeout_*`, `gp_ballhandler_settings`, `gp_kickerror_passshotcontexteffect*`, `gp_goalkeeper_goalkeeper`. Units: ft and ticks, as in [PASSING_AND_CROSSING.md](PASSING_AND_CROSSING.md).

## 1. Answer first

1. **Corners are now a manual contest.** After you pick a delivery area "the camera will shift towards the box"; you can move, switch, make runs, shield, and hold R1/RB for Avoidance. Contestants "will no longer automatically move into the best position"; "It's up to you to time the run, attack the space, and make first contact manually." Short corners are exempt [EA GDD, 29 Jul 2026].
2. **The files add a contest score to every header and shot from a corner:** ×0.8 difficulty when you're uncontested, up to ×1.5 when you lose the contest [GAME]. Inputs pressed up to 80 ticks early still count at a corner (2 ticks normally) [GAME], so you can pre-press the header or shot.
3. **Corner delivery error rises steeply with power:** target error 0.10–0.15 up to 60 % power, 0.25 at 70 %, 0.5 at 80 %, full from 90 % [GAME]. Driven corners need power, so they carry the most error.
4. **Direct free kicks: Shot Power and Curve do most of the work in the files.** Shot Power (attribute inferred) scales FK speed ×1.0 at 50 → ×1.46 at 95; Curve sets side spin 11 at 50 → 20 at 87 → 30 at 100. A good strike timing adds speed and dip [GAME]. A "deep free kick exploit" was reportedly closed by Live Update #1 (about 15 Oct) [COMMUNITY, not on an EA page].
5. **Penalties: never fill the bar.** A full bar sets the composure score to 0 (maximum error). Normal and finesse penalties are cheap up to about 70 % of the bar; chipped penalties get expensive from 40–50 % [GAME]. Composure 80 → 90 slows the needle 9 → 6 and widens the ideal zone 0.047 → 0.08 ([ATTRIBUTES.md](ATTRIBUTES.md#composure)).
6. **Keepers:** VPG keepers are human [USER]. The files give a keeper no move cooldown on penalties or corners [GAME]. In our VODs, 18 of 19 penalties were scored and the notes record the keeper going early on 12 ([SET_PIECES_COMPETITIVE.md](../04_tactics_team_play/SET_PIECES_COMPETITIVE.md#4-penalties)).

---

## 2. What EA changed for FC 27 set pieces

| Item | FC 27 | Source |
|---|---|---|
| Corners: camera, control, positioning, Avoidance, shielding | See §1.1. Avoidance "makes any attacker or defender you control more evasive, letting them move through crowds without being blocked" | [EA GDD](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive) |
| Why | "Previously, players had fewer ways to influence direct deliveries, which meant many opted to take corners short instead." | EA GDD |
| Headers from crosses and corners | Clean contact is harder ("greater precision"); when clean, "more accurate than in FC 26"; attackers "may need to stretch, dive, adjust their run" | EA GDD |
| Crosses (incl. crossed free kicks) | "delivered into space more often"; aim and power have "a much bigger impact" | EA GDD |
| Free kicks, penalties | **Not mentioned** in the GDD | EA GDD |
| Deep free-kick exploit (direct FKs from deep, incl. a team's own box, keeper out of position) | Closed by Live Update #1, about 15 Oct 2026, server-side | [COMMUNITY: futfc.gg, soccergaming]; see [TITLE_UPDATES.md](../10_patches_and_versions/TITLE_UPDATES.md) |
| Practice | A free-kick training option in the Practice Arena | [COMMUNITY: fifplay, not Clubs-specific] |

The penalty system in FC 27 is the composure-ring system from FC 24 onwards: the Composure attribute sets how fast the needle moves and how big the ideal zone is [GAME, fields below; COMMUNITY for the FC 24–26 history].

---

## 3. Corners

### 3.1 The corner contest [GAME]

| Item | Value | Field / asset | What it means [ANALYSIS] |
|---|---|---|---|
| Receiver control before the cross | 3 s | `gp_setplay_cornerkick` › `CornerBattle_ReceiverControlSecondsBeforeCross` | Most likely the free-movement window EA describes |
| Action state to touch | 60 ticks | `CornerBattle_ActionStateTicksToTouch` | |
| Input buffer at corners | 80 ticks (normal play: 2) | `gp_ballhandler_settings` › `InputTriggeredFromHistoryTimeThresholdCornerBattle` | A header/shot press up to 80 ticks before contact still fires. Pre-press as the ball is in the air |
| Uncontested header / shot from a corner | difficulty ×0.8 | `UserAction_CornerBattleScalarUncontested` (6 of 8 slots; 2 slots ×1) in every pass and shot error asset incl. `shotheader` | Getting free in the box is worth a 20 % error cut |
| Contested: difficulty vs contest score | ×1.5 at score −1 → ×1.0 at 0 | `UserAction_CornerBattleScalarFromScore` | Losing the jostle makes the header up to 50 % harder. Winning it gives nothing above ×1 |
| AI zonal marking update | every 100 ticks at attribute 0 → 90 at 0.3 → 16 at 0.89 → 8 at 1.0; attribute weight 0.6; ignore a zone after 60 ticks | `CornerKick_ZoneMarking*` | AI defenders only (AI fill-ins). Humans mark themselves |
| Short corner | partner within 55 ft and 45°, target 5 ft | `gp_setplay_shortcorner` | |
| Corner timeout | 20 s (25 s with a taker change) | `gp_setplay_timeout_cornerkick` | |
| Keeper manual move at corners | cooldown 0, input timer −1 (no limit found) | `gp_goalkeeper_goalkeeper` › `GKManualMove*Corner` | A human keeper can reposition freely before the delivery |
| Corner aim box | not randomised (`RandomizeCornerAimBoxAutoTarget` False); no aim-area override | `gp_setplay_settings`, `gp_setplay_cornerkick` | |

The contest score's inputs (position, Strength, Jumping, Avoidance) are in code, **not found**. For who wins headers in general: Jumping, Strength and height, plus Aerial Fortress; Heading Accuracy aims the header once won ([master doc "Confirmed in game"](../90_master_docs/FC27_RESEARCH_FOR_AI.md), [USER + COMMUNITY]).

### 3.2 Corner delivery [GAME]

Two assets hold corner delivery data; which one FC 27's delivery-area system uses is **not found** (both are listed).

`gp_kickpass_cornerkick` (by power, 0–1):

| Power | 0–0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9–1.0 |
|---|---|---|---|---|---|---|---|---|---|
| Trajectory | loopy | loopy 0.75 / normal 0.25 | 0.5 / 0.5 | 0.25 / 0.75 | normal | normal 0.75 / driven 0.25 | 0.5 / 0.5 | 0.25 / 0.75 | driven |
| Target error (`TargetErrorPower`) | 0.01–0.10 | 0.10 | 0.11 | 0.12 | 0.13 | 0.15 | **0.25** | **0.50** | **1.0** |
| Pitch spin | 6 | 4 | 4 | 1 | 0 | −1 | −2 | −3 | −5 |
| Travel time, normal / driven / loopy (ticks) | 73 / 67 / 79 | about 83 / 79 / 89 | | | about 99 / 96 / 103 | | | | 125 / 125 / 128 |

Other fields: distance 74–132 ft; max target error X 4.5 + 5 by power, Z 7 + 3 by power; curve error up to 5; under-hit travel-time error up to 15 ticks, over-hit −4; in-swing roll spin 15, out-swing 12.5.

`gp_setplay_ballaim_corner` (the aim-reticle system; x = attribute ÷ 100 or power, as named):

| Effect | Values |
|---|---|
| Side (yaw) spin vs Curve (inferred) | 15 at 52, 19 at 92, 23.5 at 100 |
| Top (pitch) spin vs Curve | 9.9 at 52, 11.8 at 90, 14.3 at 100 |
| Speed vs power | 0.5 at 0 → 0.8 at 0.62 → 0.95 at 0.84 → 1.0 at 0.99 → 1.1 at full |
| Speed vs power attribute (Shot Power or Crossing, unnamed) | 1.70 at 35, 1.77 at 82, 2.0 at 99 |
| Elevation error scale vs accuracy attribute (unnamed; Crossing **inferred**) | ×1 up to 64, ×0.90 at 85, ×0.68 at 97, ×0.32 at 100 |
| Full-power elevation floor | 25° only at 100 % power |
| Dead Ball PS / PS+ | curve +0.15 / +0.2, power +0.1 / +0.15, accuracy +0.1 / +0.15, aim preview 6.5 → 10 / 20 |
| Starting reticle | 0.3 horizontal, 0.3 vertical (`init_ck`) |

**[ANALYSIS]** Both assets say the same thing: below about 60 % power a corner is accurate; above 70 % the error rises fast. A driven near-post corner (the delivery that scores most in our VODs) needs a taker with Crossing 85+ or Dead Ball.

Delivery options seen on the corner HUD in VODs: "inside foot curled" (in-swinger), "ALTO" (high), "CORTO" (short), "PICADO" (lofted), "INTERIOR Y CON EFECTO" (inside foot with curl) [VOD: md3, sb9, ukB, trf, trf3, nayshor].

---

## 4. Free kicks

### 4.1 Direct free kicks [GAME, `gp_setplay_ballaim_fkshot`, `gp_setplay_setplay`, `gp_setplayshot_fk`]

| Effect | Values | Note |
|---|---|---|
| Side spin vs Curve | 11 at 50, 20 at 87, 30 at 100 | Curve is the free-kick attribute in the files. Already in ATTRIBUTES |
| Top spin vs Curve | 9.8 at 50, 14.3 at 88, 20 at 100 | |
| **Speed vs power attribute** (Shot Power **inferred**) | ×1.0 at 50, ×1.15 at 75, **×1.46 at 95**, ×1.5 at 99 | The biggest attribute lever on direct FKs |
| Speed vs bar power | 0.95 at 0 → 1.1 at 0.62 → 1.25 at 0.85 → 1.35 at 0.95 → 1.45 at full | |
| Timing: speed adjustment | −0.5 at timing 0.25, 0 at 0.35–0.7, +0.2 at 0.8 | A well-timed strike is faster |
| Timing: top-spin (dip) adjustment | 0 up to 0.6, +0.5 at 0.77, +1 at 0.9, +1.5 at 1.0 | A well-timed strike dips more |
| Timing: elevation adjustment | −20° at 0, −3° at 0.2, 0 from 0.3 | A badly timed strike is hit low (into the wall) |
| Timing window | score from 6 to 90 ticks (`SETPLAY_SHOT_Min/MaxTimingScoreTime`) | |
| Elevation error scale vs accuracy attribute (unnamed; FK Accuracy **inferred**) | ×1 up to 64, ×0.90 at 85, ×0.68 at 97, **×0 at 100** | Best candidate so far for what FK Accuracy does; ATTRIBUTES.md lists FK Accuracy's curve as not found. Logged in CONFLICTS as a new reading |
| Power-shot FK speed / elevation by power step (11 steps) | 23 → 31 / 2° → 19° | |
| Finesse FK speed / elevation | 21 → 28 / 8° → 22° | |
| Power-shot / finesse spin max | 12 → 60 / 20 → 60 by setting | |
| Dead Ball PS / PS+ | curve, power, accuracy +0.15 / +0.2; aim preview 6.5 → 8 / 20 | |
| Max launch elevation | 40° | |
| Attribute modifiers | `SETPLAY_FK_FinesseShotAttributeModifier` [2, 50, 3], `...PowerShotAttributeModifier` [4, 50, 3] | Meaning **not found** |
| CPU taker with Dead Ball | error ×0.75 close, ×0.5 far | AI takers only |

### 4.2 Crossed free kicks [GAME, `gp_setplay_ballaim_fklob`, `gp_setplay_setplay`]

- Speed vs power attribute: 1.17 at 35 → 1.37 at 64 → 1.59 at 82 → 1.8 at 99; speed vs bar 0.6 → 0.9 at 0.8 → 1.3 at full.
- Side spin vs Curve 12.6 → 16.1 → 19.4; elevation-error scale the same as corners (×0.32 at 100).
- No timing adjustments on crossed free kicks (all flat 0).
- Lob travel time 65–140 ticks (low 50–153, high 85–209).

### 4.3 The wall [GAME, `gp_setplay_setplay`]

- `SETPLAY_FK_BAPRemoveFromWallChance` 0.5, `MaxNumBAPPlayersRemovedFromWall` 2, `BAPDefenderMoveUpPos` 4. "BAP" is most likely "Be A Pro", the player-controlled pro (**inferred**): up to 2 human pros may be dropped from the wall, 50 % chance each.
- Wall jump height mapping flat 1. Quick free kicks enabled (`DisableQuickFreeKicks` False).
- What human wall players can do (jump, charge) is in code, **not found**.

---

## 5. Penalties [GAME]

### 5.1 The composure ring (`gp_setplaycomposure_pk`, `gp_setplay_setplay`)

| Effect | Values | Note |
|---|---|---|
| Max needle speed vs Composure | 12 at 0, 11 at 65, 10 at 75, 9 at 80, 7.5 at 85, **6 at 90**, 5 at 100 | 80 → 90 is the big step |
| Ideal-zone size vs Composure | 0.01 at 0, 0.02 at 50, 0.04 at 70, 0.05 at 85, **0.08 at 90**, 0.1 at 100 | |
| Needle speed vs match intensity | 0.10 → 0.15 | Most likely faster in high-pressure moments (shootouts, late); **inferred** |
| Timing → composure score, poor vs good attribute | poor: 0.16 at raw 0.41, 0.50 at 0.81; good: 0.53 at raw 0.27, 0.89 at 0.63, blended linearly by attribute | A high-Composure taker turns the same timing into a better score |
| Composure score → error | 10 at 0, 9 at 0.35, 5 at 0.7, 0 at 1.0 | |
| **Full bar → composure score** | 1 up to 99.9 % of the bar, **0 at 100 %** | A full bar throws away the composure timing |
| Sweet-spot size (11 steps) | 0.05 → 0.35 | |

### 5.2 Power bar and error by penalty type (`gp_setplay_setplay`, 11 steps; index most likely bar power 0, 0.1 … 1.0, **inferred**)

| Bar | 0 | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Normal (`ErrorPowerBarNormal`) | 0.1 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.4 | **0.9** | **1** |
| Finesse (`ErrorPowerBarFinesse`) | 0 | 0 | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 0.2 | 0.45 | 0.75 |
| Chip (`ErrorPowerBarChip`) | 0.1 | 0.1 | 0.1 | 0.1 | 0.2 | 0.4 | 0.75 | 0.9 | 1 | 1 | 1 |
| Generic power-bar error (`ErrorPowerBar`) | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1 | 1 | 1 | 1 | 1 |
| Stutter error (`ErrorStutter`) | 1 | 1 | 1 | 1 | 1 | 1 | 0.75 | 0.5 | 0.25 | 0 | 0 |

- Shot speed vs bar (`gp_setplayshot_pk` › `PowerSpeedMapping`): 0.45 at 0, 0.6 at 0.35, 1.0 at full (max 1.8 units).
- Penalties attribute: power 0.65 → 1.0 and error ×1 → ×0.70 (table in [ATTRIBUTES.md](ATTRIBUTES.md#penalties)), plus low/high-attribute power and aim curves that jump at a full bar.
- Run-up (`gp_setplay_penaltykick`, attribute unnamed): inside angle 45° → 90° and outside 5° → 30° from attribute 70 to 100; angle scale falls with power (1.0 at 0 → 0.35 at 0.65 → 0.25 at full).
- Aim clamps: post and crossbar buffers −3 (the reticle can aim inside the frame's edge), ground buffer 1 (`gp_setplayaim_pk`).
- Assist ratios (aim help by controller setting): full assist ×1.15 inside, ×1.2 outside; semi / manual "no assist" ×0.85 (flat across attributes).

**[ANALYSIS] How to take one:**
- Normal or finesse: about 50–70 % of the bar, timed in the ideal zone. Finesse is the most forgiving type in the table (0.1 error up to 0.7).
- Chip only below about 40 % of the bar.
- Never a full bar: maximum error and composure score 0.
- Composure 90 is worth buying for a designated taker (needle 9 → 6 from 80 → 90).

### 5.3 Keepers on penalties

- Human keepers: no manual-move cooldown on penalties (`GKManualMoveCooldownTimerPK` 0), input timer −1; save-coverage margin 1 (`GK_PK_SaveCoverageSideCenterMargin`) [GAME]. How a human keeper's dive is timed is in code.
- The `SETPLAY_PK_AI_*` fields (corner chance, chip chance, on-target chance by difficulty, "elite" takers ≥ 85 on target 80 %, hit post 20 %) are **AI takers only** [GAME]. They don't apply to a human taker in VPG.

---

## 6. Throw-ins (short)

Long Throw adds throw distance (PLAYSTYLES). Throw-in travel time 42–80 ticks (long throw 50–140), distance 5–20 ft (long 10–40 ft) [GAME, `gp_kickpass_passing`]. Throw-ins produced no goals in our VOD set [VOD n=241].

---

## Confidence and gaps

- **High:** EA's corner and header text (GDD); the raw field values.
- **Medium:** which attribute each unnamed set-piece curve uses (Curve, Shot Power, Crossing, FK Accuracy, Composure, Penalties); that the 11-step penalty arrays are indexed by bar power.
- **Low:** the deep free-kick exploit fix (community only); the "BAP" wall reading.
- **Unknown:** which of the two corner assets FC 27's delivery-area system uses; how the corner contest score is calculated; human keeper dive timing on penalties; whether Clubs changes any set-piece value server-side.
