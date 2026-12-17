---
id: first-touch-dribbling
title: "FC 27 first touch, dribbling and skill moves (First Touch, Technical, Quick Step, Rapid, Press Proven)"
scope: fc27-clubs-11v11-competitive
topics: [first-touch, trapping, ball-control, dribbling, off-balance-dribbling, skill-moves, playstyles, quick-step, rapid, technical, press-proven, first-touch-playstyle]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213; files read 2026-11-01, checked 2026-11-03)"
sources: [game-files, ea-official, vod, user, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  What decides whether a first touch is clean (incoming pass speed, pressure, turning the ball away, Ball
  Control, the First Touch PlayStyle), how dribbling speed, off-balance dribbling ("stumble dribble") and the
  ball-control PlayStyles work in the FC 27 files, what EA changed (Quick Step, Rapid and Technical nerfed or
  narrowed; Tiki Taka and Pinged Pass no longer help the receiver), and which of it matters in human 11v11 at
  VPG level, with VOD counts.
related: [passing-and-crossing, attributes, playstyles, acceleration-types, shooting, chance-creation]
---

# First touch, dribbling and skill moves

Attribute tables already in [ATTRIBUTES.md](ATTRIBUTES.md) (Ball Control, Dribbling, Agility, Balance) and PlayStyle tables in [PLAYSTYLES.md](PLAYSTYLES.md) (Technical, Rapid, First Touch, Trickster, Press Proven, Quick Step) are linked, not copied, except where a number is needed to make a point. Acceleration types are in [acceleration-types.md](acceleration-types.md).

## 1. Answer first

1. **A first touch goes wrong mainly because the pass is too fast for you, you're pressed, or you touch it away from where it came from.** Ball Control (up to ×0.8 at 99) and First Touch (×0.8 / ×0.66) scale *all* of that [GAME].
2. **Since FC 27 the passer's PlayStyle doesn't help your touch** (Tiki Taka and Pinged Pass lost their receiver trap help) [EA GDD]. Receiving is the receiver's job: Ball Control and First Touch.
3. **In VPG goals, the scorer usually touches the ball once or not at all**: 39 % first time, 35 % one touch then shot, 22 % two or more touches (open play, n = 197) [VOD]. Extra touches are the commonest way a good through ball turns into a save (§5).
4. **Off-balance dribbling is new and attribute-gated**: the average of Agility, Balance and Dribbling sets how far a shoulder bump knocks your dribble off line, 12° at ≤ 50 down to 2.25° at 90 and 1° at 99 [GAME]. EA: dribblers with enough of those three "can ride challenges and maintain control" [EA GDD].
5. **Quick Step and Rapid were nerfed, Technical's PS vs PS+ gap narrowed** [EA GDD]. Quick Step still multiplies the burst ×1.7 / ×1.8 on foot and ×2.1 / ×2.2 dribbling (none ×1.6 / ×2.0) [GAME]. Explosive acceleration is the meta [USER].
6. **Dribbling goals are real but a minority**: 33 of 241 VOD goals (14 %) had no final pass, the scorer carried it in [VOD]. Skill moves were seen in build-up only a few times.

---

## 2. First touch (trapping) [GAME]

Source: `gp_kickerror_trapcontexteffect` (normal traps), `...flick`, `...intercept`. Each has 8 entries that are most likely trap types; the values below are the same across them unless stated.

### 2.1 What makes a touch hard

| Term | Field | Values | What it means [ANALYSIS] |
|---|---|---|---|
| Incoming speed vs ideal | `BallIn_RelativeSpeedDifficulty` | 0 up to 1.0, **0.8 at 1.45**, **1.8 at 1.8** | A pass up to "ideal" speed is free; a hard pass gets expensive fast. Ask for driven passes only if you have the touch for them |
| Pressure | `Pressure_Difficulty` | 0 → 0.8 at full pressure; ×1 from in front down to ×0.5 from behind (`..._PressureAngle`) | A defender in front of you hurts twice as much as one behind |
| Turning the ball away | `BallOut_AngleDifficulty` | 0 up to 90°, 0.9 at 160°, 1.0 at 180° | Touches up to 90° off the ball's line are free; a full turn on the first touch is costly |
| Perception | `Perception_Difficulty` | 1.8 at 0, 1.3 at 0.5, 0.75 at 0.83, 0 at 1.0 | Most likely how well you could see the ball coming (x unnamed); a ball from your blind side is hard |
| Stretch | `PlayerAction_StretchDifficulty` | 0 up to 0.9, 0.1 at 0.95, 0.25 at 1.0 | Reaching for a ball at the edge of your range |
| Repeated flick touches | `FlickTouchConsecutiveCount` | ×1 first, ×1.25 second, ×2 third | Keep-ups and repeated flicks get harder fast |
| Shield / jockey while receiving | `UserAction_GlobalDifficultyScalars_JockeyShield` | ×1 → ×0.75 (x 0–30) | Shielding into the touch makes it easier |
| Wet weather | `Weather_WetDifficultyProbability` | 0 in Competitive | No weather penalty in Clubs |

### 2.2 What reduces it

| Source | Multiplier on trap difficulty | Field |
|---|---|---|
| Ball Control (attribute inferred) | ×1 at ≤ 65, ×0.95 at 80, ×0.90 at 90, ×0.80 at 100 | `PlayerAttribs_GlobalDifficultyScalars` |
| First Touch PlayStyle | ×0.8 PS / ×0.66 PS+ | `..._PlayStyleTrap_LevelRegular/Icon` |
| `PlayStyleReceivingPass` | ×0.9 / ×0.8 | `..._PlayStyleReceivingPass_*`. Owner **not found**: First Touch, or the Tiki Taka / Pinged receiver effect EA says it removed. See CONFLICTS |
| Technical | first-touch target angle range 45° → 50° / 55° | `DribbleTrapBallTargetAngleRangeTechnicalDribbler*` (wider choice of where the touch goes) |
| Press Proven | jogging trap ball-target time 20 → 18 / 16 ticks | `DribbleTrapControlledJogBallTargetTime*` (the ball stays 2–4 ticks closer) |

**[ESTIMATE]** If the multipliers stack as products (the code isn't readable): a 90 Ball Control player with First Touch+ traps at ×0.90 × 0.66 ≈ ×0.59 of base difficulty; with silver First Touch ×0.72; with none ×0.90. So First Touch+ is worth roughly 10× the last 10 points of Ball Control.

The miss model after difficulty is the shared one (`DistributionClamping_MaxYawErrorAngleVsDiff`: max yaw error 0° at difficulty 0, 15° at 1.0, 30° at 1.8, 45° at 2.4) [GAME]. A hard touch can go up to 45° off line.

---

## 3. Dribbling

### 3.1 Speed and touches (attribute)

Dribbling (attribute inferred) speeds up dribble animations 0.95 → 0.744, turns 1.0 → 0.879 and skill moves 1.0 → 0.824 from 50 to 99. Touch errors fall by about a quarter to a third for a top dribbler. Tables: [ATTRIBUTES.md › Dribbling](ATTRIBUTES.md#dribbling).

Controlled jog speed is 0.23 (Authentic 0.20); controlled sprint 0.38 at 50 → 0.44 at 100 [GAME, `gp_actor_movement`].

### 3.2 Off-balance dribbling ("stumble dribble") [GAME + EA]

EA: "the world's best dribblers can now ride challenges and maintain control under pressure", "Driven by Balance, Agility and Dribbling", the player "looks like they are stumbling, but you will still have control" [EA GDD]. On PS5 / Series / PC / Switch 2 only, which covers all Clubs platforms.

In `gp_actor_movement`:

| Item | Value |
|---|---|
| Attribute mix | Agility, Balance, Dribbling ⅓ each (`StumbleDribble_Deflection_*_Weight`) |
| Gate | `StumbleDribble_AttributeGate_Threshold` 75 (from [ATTRIBUTES.md](ATTRIBUTES.md#agility); most likely the mix must reach 75 to stay in control) |
| Max knock-off angle, contact within 15° (zone A) | 12° at mix ≤ 50, 10° at 70, 8.5° at 75, **6° at 80, 3.75° at 85, 2.25° at 90**, 1.2° at 95, 1° at 99 |
| Zone B (15–40°) / zone C (40–135°) | ×1.875 / ×3.75 the zone A angle |
| Lost-control lock-out | no new move for 10–20 ticks after an unbalanced touch; recovery 12 ticks |

**[ANALYSIS]** Contact from the side (zone C) knocks you nearly 4× further off line than contact from behind. At a mix of 90 a side-on shoulder still deflects you about 8.4°; at 80 about 22°. For a dribbler the 80 → 90 band of the Agility/Balance/Dribbling average is where riding challenges starts to work. Defenders: shoulder from the side, not behind.

### 3.3 Ball-control PlayStyles: what they do, and the FC 27 change

| PlayStyle | What it does [GAME] | FC 27 change [EA GDD] | Who should want it in VPG 11v11 [ANALYSIS] |
|---|---|---|---|
| **First Touch** | Trap difficulty ×0.8 / ×0.66 (all trap types) | Not mentioned | Strikers and CAMs who receive hard passes under pressure. Finisher signature |
| **Technical** | Jog-dribble animations ×0.97 / ×0.94; first-touch target angle +5° / +10°; controlled sprint +0.05 / +0.075 (about +12 % / +18 % on 0.40–0.44) | "Reduced the performance gap between PlayStyle and PlayStyle+" | Carriers in tight areas (CAM, inside forwards). Magician signature |
| **Rapid** | Sprint-dribble animations ×0.97 / ×0.94; sprint-dribble slowdown rate +0.03 / +0.05 (about +7 / +12 rating points' worth) | "Slightly reduced the speed boost to dribbling animations"; non-PS unchanged | Wide carriers who run with the ball over distance. Spark signature |
| **Quick Step** | Burst multiplier on foot 1.6 → 1.7 / 1.8, dribbling 2.0 → 2.1 / 2.2, jockeying 1.2 → 1.3 / 1.4; duration 8 / 8 / 10, cooldown 30 | "Reduced the speed boost applied during dribbling and accelerating"; "more importance to the Acceleration attribute" | Still the strongest burst PlayStyle; the gap to no-PS is +6 % / +12 % on foot. FC 26 values aren't in our files, so the size of the nerf is unknown |
| **Press Proven** | Shield animations ×0.9 / ×0.8; shield strength-difference bonus +0.2 / +0.5; shield limit 80 / 220; jog trap 2–4 ticks closer | Not mentioned | Strikers who hold up with their back to goal; CMs receiving in traffic. Recycler signature |
| **Trickster** | PS+ only: strafe-dribble animations ×0.8 (silver does nothing found) | Not mentioned | Skill-move users only; low value in 11v11 [VOD: skill moves rarely seen] |

Full field lists and Authentic differences: [PLAYSTYLES.md › Ball control](PLAYSTYLES.md#ball-control-ids-2024) and [Quick Step](PLAYSTYLES.md#quick-step).

### 3.4 Skill moves [GAME]

| Item | Value | Field |
|---|---|---|
| Skill-move star multiplier (0★ to 5★) | 0.88, 0.91, 0.94, 0.97, 1.00, 1.03 | `skillMoveStarAttributeModTbl` |
| Skill-move time at 5★ with max attribute | ×0.8 | `ATTR_SkillMovesTimeRatioForMaxAttrib5Star` |
| Error on a touch out of a skill move / straight into a first time | 0.25 / 0.5 | `gp_skillmoves` › `Skillmove_Error`, `First_Time_Error` |
| Shot straight out of a skill move (first time) | +1.5 error | `skilMoveFirstTimeDefaultAddtionalError` (see SHOOTING.md) |
| Accessible input delay | 4 ticks | `Skillmove_Accessible_Input_Delay_Ticks` |

**[ANALYSIS]** Skill moves carry error on the next touch and a large penalty on a shot straight out of them. Take a normal touch between a skill move and a shot.

---

## 4. Height, weight and dribbling

Taller players animate slightly slower (×1.007 at 192 cm, ×1.02 at 203 cm) and lose Agility and Balance at creation [GAME, [height-and-weight.md](height-and-weight.md)]. VPG Premier caps outfielders at 182 cm and CBs at 187 cm [USER, CONVENTIONS], so under the cap the animation cost is ≤ 0.2 %. The stumble-dribble mix (Agility, Balance) is where a short, light build gains.

---

## 5. What matters in competitive 11v11 [VOD + ANALYSIS]

Evidence: 241 unique goals from 25 VOD notes (scope and tiers: [CHANCE_CREATION.md](../04_tactics_team_play/CHANCE_CREATION.md#0-sample-and-tiers)).

| Finding | n | Tag |
|---|---|---|
| Scorer's touches, open-play goals | first time 77 (39 %), one touch then shot 68 (35 %), 2+ touches or carry 43 (22 %), unclear 9; n = 197 | [VOD n=197] |
| Through-ball goals: touches | one touch 21, first time 7, 2+ touches 11 (mostly rounding the keeper), other 3; n = 42 | [VOD n=42] |
| Goals with no final pass (carry into the box) | 33 of 241 (14 %); 30 of the 33 with 2+ touches; 9 of 29 in confirmed league matches | [VOD n=241] |
| Chances lost to "one touch too many" or a heavy first touch against a rushing keeper or a recovering CB | gunit1 (save record: "one touch too many, smothered by a rushing keeper"), md1 m1 (blocked after one touch too many), md4 06_loud_02613 (extra touches after a through ball, smothered), eichstaett m2/05 (heavy first touch, CB recovered) | [VOD n=4 chance records] |
| Skill-move pop-ups seen in a goal build-up ("MENUDA HABILIDAD", "BONNE TECHNIQUE", "GREAT SKILL") | 4 (trf m4, trf3 m2, harry 21, ukA loud 0:43) | [VOD] |
| Off-balance dribbling seen | ukA v1 HADJI carried 35 m with a defender on his shoulder; neomz b: 35 m carry shoulder to shoulder | [VOD n=2; low confidence on what the animation was] |

**What this means for builds and coaching [ANALYSIS]:**
- **Strikers:** the first touch has to set up the shot at once. First Touch is a signature for Finisher, and Ball Control past 90 only cuts trap difficulty from ×0.90 to ×0.80. Silver First Touch (×0.8) beats ten more Ball Control points.
- **Channel runners on through balls:** the touch most often used is one touch into stride, then a shot (21 of 42). Rounding the keeper with 2+ touches worked against rushers (nayshor rfc2/01), but extra touches against a closing keeper or a recovering CB were saved, smothered or blocked in 4 chance records (table above).
- **Carriers (CAM, inside forwards, wing-backs):** dribble goals came from carries into a collapsing block at the D (neomz, ukA, md3). The stumble-dribble mix of 85–90 is the useful target; Technical and Quick Step suit this role; Trickster doesn't.
- **Hold-up / link strikers:** Press Proven is the only PlayStyle that helps shielding (strength-difference bonus +0.5 at PS+). Second strikers who drop and turn (trf3 XxEtOo94, harry) set up a large share of their team's goals (CHANCE_CREATION §3).

---

## Confidence and gaps

- **High:** field values, the EA quotes, the VOD counts as recorded in the notes.
- **Medium:** which attribute drives each unnamed curve (Ball Control for traps, Dribbling for dribble timing); the zone meaning of the stumble-dribble angles (contact angle is inferred from the field names).
- **Low:** VOD reads of touches and dribble animations. Cameras are high, replays are skipped, and the notes' "receive" field is a 1–5 fps read.
- **Unknown:** FC 26 values for Quick Step, Rapid and Technical (so the nerf can't be sized); whether `PlayStyleReceivingPass` is live; how the trap multipliers combine; whether live Clubs uses the on-disk PlayStyle thresholds.
