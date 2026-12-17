---
id: defending-mechanics
title: Defending mechanics in FC 27 (human-controlled defenders, Competitive gameplay)
scope: fc27-clubs-11v11-competitive
topics: [defending, jockey, tackling, shoulder-challenge, blocks, interceptions, headers, playstyles, attributes, ai-teammates]
game_version: "FC 27, game files on disk read 2026-11-01 (before TU 1.2.0); EA notes to 2026-10-28"
sources: [game-files, ea-official, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  What each defending action (jockey, standing and slide tackle, shoulder/physical play, blocks,
  interceptions, aerial duels) does in FC 27 Competitive gameplay, with the numbers in the game files,
  what the defending attributes and PlayStyles change, what the VPG PlayStyle bans (Bruiser, Block,
  Anticipate, Intercept) remove, and which FC 27 changes apply only to AI teammates rather than humans.
related: [team-defending, how-goals-are-conceded, defender-builds, attributes, playstyles]
---

# Defending mechanics in FC 27

## 0. Short answer

- **In FC 27 Competitive, defending is a human job.** EA cut AI defenders back: they "no longer automatically tackle a nearby dribbler", and their interception reach is lower than a manual defender's ([EA] Gameplay Deep Dive, 2026-07-29). The game files agree:
  - `Tackle_AutoTackle_RestrictedToUser = True` in Competitive and `False` in Authentic [GAME `gp_defense_tackling`].
  - The intercept reach of a user-controlled player is 3.5 / 5.25 / 6 ft at x = 0 / 0.8 / 1. An AI player's is 2 / 2.25 / 2.5 ft. So at 80 a human reaches about 2.3× as far [GAME `gp_defense_blockintercept`, `Trap_DistanceUser` vs `Trap_DistanceAi`; that x is the Interceptions attribute ÷ 100 is Inferred].
- **In Clubs every outfielder you play with is a human-controlled player**, so the manual-defender numbers apply to all 10 outfielders. The AI-only changes (contain distance, AI reach, AI marking) only matter for AI fill-ins after a disconnect [ANALYSIS].
- **The attributes that change human defending in data:**
  - **Def. Awareness:** jockey reaction 11 → 8 ticks.
  - **Standing Tackle:** stand-tackle animation 1.4× → 0.9×.
  - **Interceptions** (Inferred): block reaction 12 → 2 ticks; trap/intercept reaction 20 → 9 ticks; intercept reach.
  - **Strength:** every contact rule compares your Strength with your opponent's.
  - **Heading / Jumping:** header animation speed and the aerial PlayStyle.
- **The VPG bans remove four of the six defending PlayStyles.**
  - Block: block distance ×1.15 / 1.3, faster reflex blocks.
  - Intercept: intercept reach ×1.05 / 1.1.
  - Anticipate: tackle "vision" ×1.2 / 1.5.
  - Bruiser: contact mass bias and shoulder strength.
  - **What's left:** Jockey (+3 % / +5 % jockey speed), Slide Tackle (no user-side effect found in data) and Aerial Fortress (higher jump).
  - **Consequence:** in VPG, defender quality comes mostly from raw attributes and positioning [ANALYSIS].

Labels follow `_meta/CONVENTIONS.md`.
- **"x"** is the curve's input, 0–1. When the field doesn't name the attribute, mapping it to one is Inferred.
- **Units:** distances are in feet (the game's own unit; see WR `ATTRIBUTES.md`). Times are in simulation ticks. Their length in seconds is Not found.
- Raw dumps are local-only (WR `attr/ebx/.../groups/gp_defense/*`). Only derived values are given here.

---

## 1. Human vs AI: what FC 27 changed, and for whom

| Change | Applies to | Source | In the data |
|---|---|---|---|
| AI defenders no longer auto-tackle a nearby dribbler. They "rely more on their positioning" until you take control. | AI teammates (and AI fill-ins) | [EA] Deep Dive 2026-07-29 | `Tackle_AutoTackle_RestrictedToUser` True (Competitive), False (Authentic) [GAME] |
| AI defenders can still win loose balls within reach, or a dribbler who runs into them | AI | [EA] | – |
| AI interception reach reduced. A manual defender "will be able to reach further" | AI vs human | [EA] | `Trap_DistanceAi` 2 / 2.25 / 2.5 ft (Competitive); Authentic 2.5 / 4.25 / 5. `Trap_DistanceUser` 3.5 / 5.25 / 6 in both [GAME] |
| Manual jockey speed increased vs FC 26 | **Human** | [EA] | Jockey speed 0.32–0.35 Competitive vs 0.20–0.24 Authentic [GAME] (FC 26 values not on disk) |
| Range of manually triggered stand tackles increased vs FC 26 | **Human** | [EA] | No FC 26 baseline on disk |
| Teammate contain marks from "slightly longer distance". Pressing a dribbler properly needs you to switch and defend manually | AI teammate called by contain | [EA] | `gp_positioning_contain` (§8) [GAME] |
| Jockey: sprint acceleration up for players without the PlayStyle; the exit-sprint boost for Jockey PS / PS+ reduced | **Human** | [EA] | `SprintAccelerationBoost_Scalar_Jockey` 1.2 / 1.3 / 1.4 (§2) [GAME] |
| High Interceptions without the PlayStyle: more reach and better chance to keep the ball after an interception | **Human** | [EA] | Reach curve keyed by x (§5) [GAME] |
| Through passes no longer steer to open lanes, giving manual defenders "a fair chance to read the play" | Passing (helps human readers) | [EA] | – |
| Corner "Avoidance": the player you control can hold R1/RB in the delivery window to move through crowds "without getting blocked" | **Attackers at corners** | [EA] | – (see §7) |
| Clean headers from crosses and corners are less frequent and need "greater precision" | Both | [EA] | – |
| Successful tackles up, and manual defenders "intercepting slightly more often", since launch | Observed by EA | [EA] October Developer Notes 2026-10-28 | – |
| TU 1.2.0 (mid-November): AI fullbacks hold the line more; the defensive line sits higher after kick-off; auto-switching fixes after slides, headed passes and missed shots | AI positioning and switching | [EA] 2026-10-28 | Not in the on-disk files yet |

Sources:
- [EA] Gameplay Deep Dive, 2026-07-29: https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive
- [EA] October Gameplay Developer Notes, 2026-10-28: https://www.ea.com/en/games/ea-sports-fc/fc-27/news/fc27-october-gameplay-developer-notes
- EA says the Deep Dive's AI-defending changes are for **Competitive** gameplay. The files match: the Authentic database (`databases/simulation/...`) gives AI a wider reach and allows auto-tackles.

**What matters in an all-human VPG side** [ANALYSIS]:
- Auto-switching does not exist for a Clubs pro.
- "Teammate contain" has no AI teammate to call when all 10 outfielders are human.
- So the AI rows matter only after a disconnect, when an AI fill-in takes a slot.

---

## 2. Jockey

| Field (`gp_defense_jockey`, Competitive) | x = 0.6 | x = 1.0 | Notes |
|---|---|---|---|
| `Jockey_SpeedNormal` (no PlayStyle) | 0.32 | 0.35 | [GAME] |
| `Jockey_SpeedTrait` (Jockey) | 0.33 | 0.36 | +3 % [GAME] |
| `Jockey_SpeedIcon` (Jockey+) | 0.34 | 0.365 | +5 % [GAME] |
| `Jockey_SpeedJog` | 0.28 flat | | Authentic 0.18 [GAME] |

**Jockey reaction** (`Jockey_ReactionTime`, ticks, lower is better; x = Def. Awareness ÷ 100 per WR `ATTRIBUTES.md`, Inferred) [GAME]:

| Def. Awareness | ≤ 50 | 60 | 70 | 80 | 85 | 90 | 95 | 99 |
|---|---|---|---|---|---|---|---|---|
| Ticks | 11.0 | 10.85 | 10.5 | 10.0 | 9.6 | 9.25 | 8.6 | 8.1 |

- **Best value per point:** 80 → 99 (10 → 8.1 ticks). Below 50 it's flat.
- `Jockey_ReactionTimeModifier` rises from 1.3 (x 0) to 1.7 (x 1). What it multiplies is Not found.

**Burst out of a jockey** (`gp_actor_movement`) [GAME]:
- `SprintAccelerationBoost_Scalar_Jockey`: 1.2 none / 1.3 PS / 1.4 PS+.
- Duration 6 / 6 / 8.
- Cooldown 60 / 60 / 30.
- WR `PLAYSTYLES.md` filed this under Quick Step and said it could be Jockey's. EA's note that the Jockey PlayStyle's "sprint acceleration boost when exiting Jockey is reduced" makes **Jockey** the more likely owner [ANALYSIS, Inferred].
- Whether these values are the reduced post-launch ones is Not found.

**Fast-jockey steering** (no level split) [GAME]:
- Future-player time 30, ball look-ahead 12.
- Face-to-ball clamp 90°, face-to-move clamp 45°.

**Step-in** (`gp_defense_stepin`) [GAME]: a step-in can trigger up to **12 ticks after you release the jockey trigger**. Opponent-to-ball distance in the future: 11 ft. Max run-out angle: 120°. This is the "release and step across" window.

---

## 3. Standing tackle, auto-tackle and slide tackle

### 3.1 Standing tackle

**Animation time** (`gp_actor_movement` › `AnimationPlaybackTimeRatioStandTackling`, an 11-step array over rating 0–100; lower is faster; Standing Tackle Inferred from the field name) [GAME]:

| Rating | ≤ 30 | 40 | 50 | 60 | 70 | 80 | 90 | 100 |
|---|---|---|---|---|---|---|---|---|
| Time × | 1.6 | 1.5 | 1.4 | 1.3 | 1.1 | 1.05 | 0.95 | 0.9 |

- **The biggest jump is 60 → 70** (1.3 → 1.1). 80 → 90 is a further −0.1.
- [EA] FC 26 Deep Dive (history): below 71 you get only basic tackle animations. That fits the 60 → 70 jump [FC 26, labelled history].

**Tackle curves** (`gp_defense_tackling`, x unnamed, most likely the tackler's Standing Tackle ÷ 100, Inferred) [GAME]:

| Field | Values | Reading |
|---|---|---|
| `Tackle_StandTicksToLookAhead` | 0 (x ≤ 0.2) → 2 (0.3) → +2 per 0.1 → 16 (1.0) | How far ahead a stand tackle predicts the ball |
| `Tackle_StandForceTackleTicks` | Same shape, 0 → 16 | Forced-tackle window |
| `Tackle_StandLaunchEffortTicks` | 0 → 10 (from 0.8) | |
| `Tackle_StandEffortTicksToExit` | 26 (x 0) → 16 (x 1) | Recovery after a stand tackle (most likely) |
| `Tackle_BallOut_Stand_MaxAngle` | 120° (0.3) → 220° (0.8) → 300° (0.99) | The angle the won ball can be sent out over widens with rating |
| `Tackle_OpponentFootAvoidance_AlwaysEnableAttrThreshold_StandTackle` | 0.8 | Foot avoidance always on from 80. Most likely fewer fouls from clipping the dribbler's feet |
| `Tackle_BlockMinimumContactTimeVsAttribute` | 10 (x 0) → 0 (x 1) | |
| `Tackle_InstantEffortMinDistance` / `Max` | 5 / 11.5 ft | Range for an "instant" tackle effort |
| `Tackle_FromBehindAngle` | 65° | Beyond this angle it counts as from behind |
| `Tackle_BallProtectedAdj` | 0.5; 0.75 against an Enforcer | A shielding Enforcer is harder to dispossess |
| `Tackle_VisionModifierTrait` / `Icon` | ×1.2 / ×1.5 | **Anticipate** (banned in VPG) |

### 3.2 Auto-tackle (bump tackles)

- `Tackle_AutoTackle_RestrictedToUser` True (Competitive) [GAME]. Auto-tackles are kept for the **user-controlled** player only. That matches EA's line that AI teammates no longer auto-tackle.
- `Tackle_AutoTackle_Reach`: 3 ft (x 0) → 4 ft (x 1).
- Look-ahead: 0 → 8 ticks.
- `Tackle_EnableAutoOnPhysical` True: an auto-tackle can come out of physical contact.
- `Tackle_AutoTackle_PossessionSustainedTicks` 60, `...PossessionDisabledTicks` 30 [GAME].

### 3.3 Slide tackle (x unnamed, Sliding Tackle Inferred) [GAME]

| Field | Values |
|---|---|
| `Tackle_SlideTicksToLookAhead` | 30 (x ≤ 0.3) → +5 per 0.1 → 60 (0.9) |
| `Tackle_SlideForceTackleTicks` | 0 → 2 (0.3) → 4 (0.5–0.7) → 6 (0.8) → 10 (0.9) → 12 (0.95) |
| `Tackle_SlideLaunchEffortTicks` | 0 → 2 (0.3–0.7) → 4 (0.8–0.9) → 6 (0.95) |
| `Tackle_BallOut_Slide_MaxAngle` | 100° (0.25) → 180° (0.6) → 260° (1.0) |
| `Tackle_HardEffortTicksToExit` | 38 (x 0) → 28 (x 1), most likely the get-up time after a hard tackle |
| `Tackle_OpponentFootAvoidance_AlwaysEnableAttrThreshold_SlideTackle` | 0.8 (foot avoidance always on from 80, as for stand tackles) |
| `Tackle_SlideFacingThreshold` | 70° |

- **Slide Tackle PlayStyle:** the only field is the CPU-AI `TraitDivesTacklesSlideTackleProbability` [GAME, WR `PLAYSTYLES.md`]. No user-side Slide Tackle / Slide Tackle+ value was found. If it does something for humans, it's in code (Not found).
- **The step that pays most** for slides is 80 → 90: force-tackle ticks 6 → 10 and look-ahead 55 → 60 [GAME, Inferred mapping].

---

## 4. Shoulder challenges, contact and strength

Almost every contact rule reads the **difference** between the two players' Strength, not your raw value. The x axis is the strength difference on a −1…1 scale, −0.4 to +0.4 in most curves (Inferred from the field names) [GAME].

| System (asset) | What the data says |
|---|---|
| Shoulder challenge targeting (`gp_defense_physical`) | Charge target distance 5 ft (min 3, max 10). Behind the dribbler: max 3 ft and 50°. Lateral offset 0.275 (0.325 for **Bruiser**). Max rotation 140° |
| Physical assistance (`Physical_AssistanceTicks`) | 0 (x ≤ 0.2) → 6 (0.5) → 10 (0.8) → 12 (≥ 0.9). Attribute unnamed |
| Size vs aggression (`Physical_SizeAggresionDisadvantage`) | 0.15. Meaning Not found |
| Professional foul | Pull after 10 ticks, trip after 6 |
| Barge bounce (`gp_defense_bounce`) | `Bounce_StrengthDiffScale` 0.76 when you're much weaker (−0.7) → 0.55 when equal → 0.2 when you're much stronger (+0.5). Barge force ×2 |
| Jostle push-off (`gp_defense_jostlePushOff`) | Strength factor 1.3 (−0.4) → 0.7 (+0.4). Push-off delay 0.5 → 4.5 by x |
| Shirt pull / push-pull (`gp_defense_pushpull`) | Intensity scale 0.7 when 0.4 weaker → 1.0 → 1.3 when 0.2+ stronger. Fall threshold 0.85, high intensity 0.85 |
| Player collision (`gp_collision_playercollision`) | `PushStrengthModifier` 1.7 (low x) → 0.55 (x 1). `TensionStrengthModifier` 1.2 → 0.8. Most likely a stronger player gets pushed less (Inferred) |
| Seal-out (`gp_defense_sealout`) | Window: up to 4 ft lateral and 1.5–8 ft forward (6 ft lateral and 0–12 ft forward when tackling) |
| Shielding vs tackles | Enforcer: tackle ball-protected adjustment 0.75 (base 0.5) and shoulder strength +5 / +15 |

**Bruiser (banned in VPG) adds** [GAME, WR `PLAYSTYLES.md`]:
- seal-out body mass bias +0.25 / +0.5;
- the opponent's shoulder-challenge strength boost value 5 / 10;
- a wider shoulder offset.

**Enforcer (allowed) adds:**
- contact mass bias +0.25 / +0.5;
- shoulder-challenge strength +5 / +15.

So in VPG **Enforcer is the only legal contact PlayStyle**, and it's a ball-carrier PlayStyle [ANALYSIS].

---

## 5. Interceptions and blocks

**Reach and reaction** (`gp_defense_blockintercept`; x unnamed. WR `ATTRIBUTES.md` maps these to Interceptions; `rea/ATTRIBUTES_BINARY.md` says the code can't confirm whether it is Interceptions or Reactions; Inferred) [GAME]:

| Field | x = 0 | 0.6 | 0.8 | 0.9 | 0.95 | 1.0 |
|---|---|---|---|---|---|---|
| `Trap_DistanceUser` (intercept reach, ft) | 3.5 | – | 5.25 | – | – | 6.0 |
| `Trap_DistanceAi` (AI reach, ft) | 2.0 | – | 2.25 | – | – | 2.5 |
| `Trap_ReactionTimeToAnimation` (ticks) | 20 | 20 | 13.7 | 10.6 | 9 | 9 |
| `Block_ReactionTimeToAnimation` (ticks) | 12 | 5.7 | 3.6 | 2.5 | 2 | 2 |
| `BlockDistanceUserUrgentAuto` (ft) | 3.5 | – | 5.0 | – | – | 6.5 |
| `BlockDistanceUserUrgentManual` (ft) | 6 | – | 7 | – | – | 7 |
| `BlockDistanceUserUrgentManualSlide` (ft) | 8 | – | 8.5 | – | – | 9 |
| `BlockDistanceNonUrgent` (ft) | 3 | 4 | 5.2 | 6.6 | – | 7 |
| `BlockDistanceAiUrgent` (ft) | 2.35 | – | 3 | – | – | 3.25 |

Rows with a dash interpolate linearly. The 0.6 / 0.9 / 0.95 values come from the curve points.

**Reading the table:**
- **Trap / intercept reaction is flat until 60 and only improves from 60 to 95.** Each point from 80 to 95 is worth about 0.31 ticks.
- **Block reaction hits its floor of 2 ticks at 95.**
- With the facility's +5 Interceptions (if your league allows it, §10 of WR `BUILD_RULES.md`), buying 90 reaches the floor [ANALYSIS].
- **A manual block (holding the block input) reaches 6–7 ft.** That's 0.5–2.5 ft more than an urgent auto-block at the same rating. A sliding block reaches 8–9 ft [GAME; that "manual" means the user input is Inferred from the field names].

**Other block constants** [GAME]:
- Goal-line block range 18 ft.
- `Block_TackleDeferDistance` 8.
- Forced-block minimum distance from the opponent: 9 ft (x ≤ 0.5) → 6 ft (x 1).
- `ClearanceMinReactionTime` 30 ticks; 10 on the goal line (Authentic 20).
- Competitive keeps the goal-line full-yaw deflection and the "fallback blocks". Authentic disables both.

**What the banned PlayStyles did here:**
- **Block:** block distance ×1.15 / ×1.3; reflex-block distance 4 → 4.25 / 4.75; reflex-block reaction 17 → 15 / 11 ticks.
- **Intercept:** `Trap_DistanceModifier` ×1.05 / ×1.1. At x = 1 that's 6 → 6.3 / 6.6 ft.

---

## 6. Aerial duels and headers

| Item | Value | Source |
|---|---|---|
| Header animation (`AnimationPlaybackTimeRatioHeading`, rating 0–100) | 1.2 (≤ 40), 1.19 (50), 1.16 (60), 1.08 (70), **1.0 (80)**, 0.9 (90), 0.8 (100) | [GAME]; attribute unnamed (Heading Acc. or Jumping, Inferred) |
| Header power vs strength difference (`HeaderVelocityCompBasedOnStrengthDiff`) | 0.3 when you're ≥ 0.4 weaker, 0.5 at −0.2, 0.75 at −0.1, 1.0 when equal or stronger | [GAME] |
| Two-player header strength deltas | strong +20, weak −30 | [GAME `gp_twoplayerheader`] |
| Aerial Fortress (allowed) | jump height +0.25 / +0.5 (unit unstated; if feet, 7.6 / 15 cm); shield difficulty −0.25 / −0.5; PS+ aerial attribute +0.05; loser-touch advantage 15 | [GAME, WR `PLAYSTYLES.md`] |
| Header error by difficulty | cone 15° (easy) → 70° (difficulty 2.4); best at a 6 ft ball height | [GAME, WR `ATTRIBUTES.md`] |
| Base jump from Jumping | Not found in data | WR `rea/ATTRIBUTES_BINARY.md` |
| Height and animation speed | ×1.002 at 181 cm, ×1.007 at 192 cm; about ×1.005 at the 187 cm CB cap (interpolated) | [GAME, ESTIMATE: linear interpolation] |
| FC 27 change | clean headers rarer from crosses and corners, but more accurate when clean | [EA] Deep Dive |

- **Heading animation:** above 80 each 10 points is worth −0.1. Below 70 it hardly moves [GAME, Inferred mapping].
- **In headers, a weaker player loses up to 70 % of header velocity.** So Strength matters on contested crosses, not just Jumping [GAME, ANALYSIS].

---

## 7. Corners and crosses (defending side)

- **[EA]:** corner contestants "no longer automatically move into the best position" (quoted in our `formations.md` research, FC 27 Deep Dive). The attacking side's controlled player can use **Avoidance** (hold R1/RB in the delivery window) to move through crowds without being blocked.
- **[ANALYSIS]:** man-markers who body-block a runner are worth less than in FC 26, because the runner can pass through. Zonal bodies on the first-contact zones, plus someone attacking the ball, matter more. The VOD evidence agrees: most corner goals against VPG sides come from the second phase, not the first contact ([HOW_GOALS_ARE_CONCEDED.md](../04_tactics_team_play/HOW_GOALS_ARE_CONCEDED.md)).
- `FKGoalLineDefenderInterceptRestricted` True. There's a goal-line defender move assist on free kicks (15 ticks to touch) [GAME]. Effect Not found.

---

## 8. AI-only defending systems (relevant to AI fill-ins only)

All [GAME]. They govern players the AI moves, not a human's pro.

| System | Values |
|---|---|
| Contain (`gp_positioning_contain`) | Contain time 3 (low work rate) / 4.5 (high), then a penalty (cooldown) of 15–25. Relentless 6 / 7.5 and penalty 10–15; Relentless+ 9 / 10.5 and 0–5. Marking distance 6.5 against a top-rated dribbler vs 9 against a low-rated one. `containLocksNextSwitchPlayer` False |
| Partial team press | 4 / 6 (Relentless 7 / 9, Relentless+ 10 / 12), penalty 7–15 |
| AI defender reaction (`defenderReactionTimeLegendary`) | 40 ticks (Def. Aw. 50) → 24 (80) → 16 (90) → 6.9 (99) [WR `ATTRIBUTES.md`] |
| AI step-up (`gp_positioning_defender_stepup`) | Steps up to a receiver 15–30 ft from goal; marking speed 0 → 0.43 by x |
| AI interception reach | 2 / 2.25 / 2.5 ft (Competitive) |

- In an 11-human VPG lobby these only run for an AI fill-in [ANALYSIS].
- **Relentless matters for humans only through fatigue recovery:** +0.05 / +0.10 short-term recovery [GAME, WR `PLAYSTYLES.md`].

---

## 9. Feints and reading the dribbler

`gp_defense_feints` (x unnamed; whether it's the defender's or the dribbler's attribute is Not found) [GAME]:

- `FeintReactionTimeVsAttribute`:
  - 7.5 at x 0;
  - 4.0 at 0.53;
  - 2.0 at 0.59;
  - 0.5 at 0.66;
  - −0.7 at 0.76;
  - −2 at 1.0.

  It is negative above about 0.72.
- `FeintAngleScalarVsAttribute`: 1.5 (≤ 0.1) → 1.06 (0.8) → 1.0 (≥ 0.9).
- Never fooled below a 30° feint, always fooled above 110°.

[ANALYSIS] If x is the defender's attribute (most likely Def. Awareness or Reactions), a defender above about 72 reads a feint early (negative reaction time), and a low-rated defender is fooled for up to 7.5 ticks. Unconfirmed.

---

## 10. Defending attributes: what each does, in numbers

| Attribute | Proven human-side effect | Where it pays | Label |
|---|---|---|---|
| Def. Awareness | Jockey reaction 11 → 8 ticks. Unlocks Jockey (80); Anticipate (75) and Bruiser (80) are banned in VPG | 80 → 99 | [GAME] reaction; unlocks [GAME squad DB] |
| Standing Tackle | Stand-tackle animation 1.4 → 0.9; foot avoidance from 80; tackle look-ahead and forced window (Inferred) | 60 → 70 most, then 80 → 90 | [GAME] |
| Sliding Tackle | Slide look-ahead 30 → 60 ticks; forced ticks 6 → 10 at 80 → 90; ball-out angle (Inferred) | 80 → 95 | [GAME], mapping Inferred |
| Interceptions | Intercept reach 3.5 → 6 ft; block reaction 12 → 2 ticks (floor at 95); trap reaction flat to 60 | 80 → 95 | [GAME], mapping Inferred |
| Heading Acc. | Header error cone; header animation (Inferred) | 80+ | [GAME] |
| Jumping | Base jump Not found; Aerial Fortress unlock (75) | – | [GAME] |
| Strength | Every contact, header-power and push-pull rule by strength difference | Relative to the attackers you face | [GAME] |
| Aggression | Not found for users (only a CPU tactic field). Unlock: Slide Tackle 80; Intercept and Bruiser are banned | Unlocks only | [GAME] |
| Reactions | Not found for defending directly; a candidate for the block / trap curves | – | [GAME] |
| Sprint / Acceleration | Recovery runs. Jockey burst ×1.2–1.4 | See WR `ATTRIBUTES.md` | [GAME] |
| Stamina | Long-term fatigue is back in 11v11 [USER]; fatigue rate 1.0 (80) → 0.765 (99) | 80 → 99 | [GAME] |

OVR weights (CB):
- Standing Tackle 17 %;
- Def. Awareness 14 %;
- Interceptions 13 %;
- Heading 10 %, Sliding Tackle 10 %, Strength 10 %;
- Aggression 7 %;
- Reactions 5 %, Short Pass 5 %;
- Ball Control 4 %;
- Jumping 3 %;
- Sprint 2 %.

These weights only set OVR [GAME squad DB, WR `ATTRIBUTES.md`].

---

## 11. Defending PlayStyles and the VPG bans

| PlayStyle | Unlock (on disk) | Effect (none / PS / PS+) | VPG |
|---|---|---|---|
| Jockey | Agility 75, Def. Aw. 80, Stand Tackle 80 | Jockey speed 0.35 / 0.36 / 0.365 at x 1; exit burst 1.2 / 1.3 / 1.4 (Inferred owner) | **Allowed** |
| Block | Agility 80, Strength 75, Reactions 80 | Block distance ×1 / 1.15 / 1.3; reflex block 4 / 4.25 / 4.75 ft and 17 / 15 / 11 ticks | **Banned** |
| Intercept | Aggression 80, Interceptions 80 | Intercept reach ×1 / 1.05 / 1.1 | **Banned** |
| Anticipate | Balance 80, Def. Aw. 75, Stand Tackle 80 | Tackle vision ×1 / 1.2 / 1.5 | **Banned** |
| Slide Tackle | Aggression 80, Slide Tackle 75 | No user-side field found (CPU AI only) | **Allowed** |
| Aerial Fortress | Jumping 75, Heading 75 | Jump +0.25 / +0.5; aerial shielding | **Allowed** |
| Bruiser | Strength 75, Aggression 80, Def. Aw. 80 | Seal-out mass +0.25 / +0.5; shoulder strength 5 / 10; wider shoulder | **Banned** |
| Enforcer (physical) | Balance 80, Strength 75, Ball Control 80 | Contact mass +0.25 / +0.5; shoulder strength +5 / +15 | Allowed |
| Quick Step (physical) | Accel 75, Sprint 80, Stamina 80 | Burst on foot 1.6 / 1.7 / 1.8; jockey row possibly this PlayStyle's | Allowed |
| Relentless | Agility 80, Stamina 80 | Fatigue recovery +0.05 / +0.10; AI contain longer | Allowed |

Unlock thresholds are the on-disk squad DB. Whether live Clubs uses them is Not found (WR `PLAYSTYLES.md`). The banned list is from `_meta/CONVENTIONS.md` [USER].

**Which tier bans what.** Per another thread's reading of the VPG Europe Rules s.12 [VPG-DATA, logged in `_meta/CONFLICTS.md`, see `03_competitive_scene/vpg-premier-rules.md`]:
- **Esports Premier** bans all six.
- **Elite Pro, Elite A–C, UK Premier and UK Elite** ban only Far Reach, Bruiser, Block and Intercept. **Anticipate (and 1v1 Close Down) are legal there.**
- So the UK Premier sides in our VODs (ACG/TBE, R4P, G Unit) may legally use Anticipate.

**What the bans remove, in practice** [ANALYSIS from the numbers above]:
1. **Block:**
   - about 1 ft of block reach at 80 (urgent auto 5 → 5.75 / 6.5 ft);
   - reflex blocks 2–6 ticks faster.
   - So shots and cutbacks through a crowded box get through more often than in leagues with Block.
2. **Intercept:** 0.26–0.6 ft of reach. That's small; the base curve matters far more (3.5 → 6 ft across the rating range).
3. **Anticipate:** up to 1.5× tackle vision. The largest multiplier of the four, but its meaning is Not found.
4. **Bruiser:** the seal-out and shoulder edge. Shoulder battles now come down to the raw Strength difference, height/weight (taller and heavier → more Strength) and the attacker's Enforcer.
5. **Archetype signatures:**
   - Boss's Bruiser+ signature and Progressor's Anticipate+ signature can't be used. Recycler's Intercept signature can't either.
   - Specializations whose PlayStyle+ is banned (Capitano → Block+, Disruptor+ → Intercept+, Thief → Anticipate+, Athlete → Bruiser+) are useless in VPG. See [DEFENDER_BUILDS.md](../02_clubs_mode/DEFENDER_BUILDS.md).
6. **Keepers:** Far Reach and Rush Out are also banned [USER]. Keepers are human; see `06_goalkeeping/`.

---

## 12. Practical rules that follow from the data [ANALYSIS]

1. **Jockey, then release and step in.** The step-in window is 12 ticks after releasing jockey. Def. Awareness cuts jockey reaction; Standing Tackle sets how fast the tackle comes out (60 → 70 is the big gain).
2. **Hold the block input in the box.** Manual block reach (6–7 ft) beats auto-block reach (3.5–6.5 ft). With Block banned, this is the main way to cover a shooting lane.
3. **Don't slide in the box against a dribbler.** The get-up time after a hard tackle is 28–38 ticks. In the VODs, defenders on the ground fed second balls ([HOW_GOALS_ARE_CONCEDED.md](../04_tactics_team_play/HOW_GOALS_ARE_CONCEDED.md)).
4. **Contact duels are relative.** A 90-Strength CB against a 70-Strength striker is a +0.2 difference: push-pull intensity ×1.3, header power full. Against a Target or Enforcer striker the edge disappears.
5. **Interceptions to 95 in match** (block reaction floor) is the clearest attribute breakpoint for a defender.

---

## Confidence and gaps

- **Attribute ↔ curve mapping:** most defending curves don't name their attribute. The Interceptions / Def. Awareness / Standing / Sliding Tackle mappings come from asset and field names (Inferred). The exe is encrypted (WR `rea/ATTRIBUTES_BINARY.md`), so code can't confirm it.
- **Tick length in seconds:** Not found.
- **Live vs disk:** values are the 2026-11-01 files. TU 1.2.0 (mid-November) changes AI positioning and switching. EA hasn't said whether it touches user defending. Recheck after it.
- **Slide Tackle PlayStyle:** no user effect found. If it does something, it's in code.
- **Jockey vs Quick Step** ownership of the jockey burst is Inferred from EA wording.
- **Unlock thresholds:** whether live Clubs uses the on-disk thresholds is Not found.
- **The feint curve's owner** (defender or dribbler) is Not found.
- **Known disagreement:** WR `BUILD_RULES.md` §10 says "PlayStyles: No bans", while `_meta/CONVENTIONS.md` lists six banned PlayStyles. This file follows CONVENTIONS. Logged in `_meta/CONFLICTS.md`.
