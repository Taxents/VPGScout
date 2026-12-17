---
id: playstyles
title: "FC 27 PlayStyles: exactly what each one does"
scope: fc27-clubs-11v11-competitive
topics: [playstyles, playstyle-plus, unlock-requirements, goalkeeping, shooting, passing, defending]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, ea-official, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  All 36 PlayStyles from game data: silver vs PlayStyle+ multipliers, unlock requirements, CPU-only
  fields, GK boosts and code names. Answers 'what does PlayStyle X actually change'. Note VPG
  Premier bans Far Reach, Rush Out (1v1 Close Down), Bruiser, Block, Anticipate and Intercept.
related: [attributes, shooting, build-rules, vpg-premier-rules, glossary]
ingested_from: "WR/PLAYSTYLES.md"
label_scheme: legacy (In data / Inferred / Community / In game / Not found); see _meta/GLOSSARY.md
---

# FC 27 PlayStyles: exactly what each one does

For **11v11 Pro Clubs, Competitive gameplay**, from the installed FC 27 PC game data (read-only), 2026-11-01. Authentic differences are side notes.

Companion files: [ATTRIBUTES.md](ATTRIBUTES.md), [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md), [SHOOTING.md](SHOOTING.md).

## How to read this

**Three-value arrays.** Most PlayStyle fields are three values: **[no PlayStyle | PlayStyle | PlayStyle+]**.

- The editor SDK enum `PlayStyleLevel` is `NONE, STANDARD, ICON`. "Icon" is the code name for PlayStyle+.
- Single fields come in pairs with `Trait` / `Regular` (PlayStyle) and `Icon` (PlayStyle+) in the name.
- The first value is what **every player without the PlayStyle** gets. That matters: for example, everyone has some chip power assistance.

**Labels.**

| Label | Meaning |
|---|---|
| **In data** | Read from the game files. |
| **Inferred** | The numbers are in data, but linking them to this PlayStyle relies on a code name or asset name. |
| **Not found** | No tuning found. The logic, if any, is in compiled code. |
| **Community** | An outside source, cited. |

**Names.** The ID-to-name list comes from the game's string keys (`txt_playstyle_descr_0` … `_35`). I used those keys only as labels, not as evidence of what the PlayStyle does. The unlock requirements confirm the order: for example, ID 2 needs Finishing, Shot Power and Long Shots, which is Power Shot.

**Code names.** Many PlayStyles keep old code names in the data (for example, Press Proven is `PossessionHolder`). Where the code name and the game name differ, I matched them by what the fields do. That match is **Inferred**.

**Multipliers.** A "difficulty ×0.9" means the shot or pass difficulty is multiplied by 0.9 before it turns into error (see [SHOOTING.md](SHOOTING.md)). Lower is better.

---

## All 36 PlayStyles at a glance

The unlock column is the attribute thresholds in the squad DB (`playstyle_attribute_requirement`, **In data**). Whether Clubs reads this table or server values is **Not found**. The signature column shows which archetype gets it as a signature PlayStyle, with unlock order 1 or 2 (`signature_playstyles`, **In data**).

| ID | PlayStyle | Code name(s) in data | Unlock requirement | Signature for |
|---|---|---|---|---|
| 0 | Finesse Shot | Finesse | Vision 80, Finishing 75, Curve 80 | Magician (2) |
| 1 | Chip Shot | Chip | Reactions 75, Composure 80, Ball Control 80 | |
| 2 | Power Shot | PowerShot | Finishing 80, Shot Power 75, Long Shots 80 | (disabled archetype 14) |
| 3 | Dead Ball | SetplaySpecialist, FKSpecialist | Crossing 80, FK Acc. 75, Shot Power 80 | |
| 4 | Precision Header | PowerHeader | Jumping 80, Aggression 80, Heading 75 | Target (1) |
| 5 | Acrobatic | Acrobatic | Agility 80, Reactions 80, Volleys 75 | |
| 6 | Low Driven Shot | LowDriven | Composure 80, Finishing 75, Shot Power 80 | Finisher (1) |
| 7 | Gamechanger | Trailblazing | Composure 80, Finishing 75, Curve 80 | |
| 8 | Incisive Pass | IntoSpace, PassIntoSpace | Vision 75, Long Pass 80, Curve 80 | Creator (1) |
| 9 | Pinged Pass | BulletPass | Long Pass 85, Short Pass 80 | Maestro (1) |
| 10 | Long Ball Pass | Lob | Vision 85, Long Pass 80 | Progressor (1), Maestro (2) |
| 11 | Tiki Taka | TikiTaka | Reactions 80, Ball Control 80, Short Pass 75 | |
| 12 | Whipped Pass | Cross | Crossing 80, Long Pass 75 | Marauder (2) |
| 13 | Inventive | (none found) | Composure 80, Long Pass 75, Curve 80 | Creator (2) |
| 14 | Jockey | FastJockey, Jockey_*Trait | Agility 75, Def. Aw. 80, Stand Tackle 80 | Disruptor (1) |
| 15 | Block | Block*Trait (BrickWall) | Agility 80, Strength 75, Reactions 80 | (disabled archetype 15) |
| 16 | Intercept | Trap_DistanceModifier* | Aggression 80, Interceptions 80 | Recycler (1) |
| 17 | Anticipate | Tackle_VisionModifier* | Balance 80, Def. Aw. 75, Stand Tackle 80 | Progressor (2) |
| 18 | Slide Tackle | (CPU AI only) | Aggression 80, Slide Tackle 75 | |
| 19 | Aerial Fortress | AerialMaster, Aerial | Jumping 75, Heading 75 | Boss (2) |
| 20 | Technical | TechnicalDribbler | Balance 80, Ball Control 75, Dribbling 80 | Magician (1) |
| 21 | Rapid | SpeedDribbler | Accel 75, Sprint 80, Dribbling 80 | Spark (2) |
| 22 | First Touch | PlayStyleTrap (TrapMaster) | Composure 80, Ball Control 75 | Finisher (2) |
| 23 | Trickster | Trickster | Accel 80, Agility 75, Dribbling 80 | Spark (1) |
| 24 | Press Proven | PossessionHolder | Strength 75, Composure 80, Ball Control 80 | Recycler (2) |
| 25 | Quick Step | SprintAccelerationBoost | Accel 75, Sprint 80, Stamina 80 | Marauder (1) |
| 26 | Relentless | Relentless | Agility 80, Stamina 80 | Disruptor (2) |
| 27 | Long Throw | LongThrow (ThrowInSpecialist) | Strength 80, Vision 75 | |
| 28 | Bruiser | Bruiser | Strength 75, Aggression 80, Def. Aw. 80 | Boss (1) |
| 29 | Enforcer | Enforcer | Balance 80, Strength 75, Ball Control 80 | Target (2) |
| 30 | Far Throw | GKFarThrow, LongThrower | Vision 75, Long Pass 75, GK Kicking 80 | |
| 31 | Footwork | Footwork, SaveWithFoot | Agility 80, Balance 80, GK Reflexes 75 | Sweeper Keeper (1) |
| 32 | Cross Claimer | PunchClaimer, ComesForCrosses | Jumping 80, Strength 80, GK Positioning 75 | Sweeper Keeper (2) |
| 33 | Rush Out | RushOut, RushesOutOfGoal | Accel 80, Agility 75, Aggression 80 | |
| 34 | Far Reach | FarReach | Agility 80, Reactions 80, GK Diving 75 | Shot Stopper (1) |
| 35 | Deflector | Deflector | Strength 75, GK Diving 80, GK Reflexes 75 | Shot Stopper (2) |

**Warning:** for costs, specializations and starting values, this same squad DB turned out **not** to match live Clubs ([ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md)). Live Clubs seems to get those from EA's servers. Treat the unlock thresholds and signature list as what's on disk, possibly not what live Clubs uses. Live Clubs specializations unlock extra PlayStyle+ (for example, Finisher+ → Chip Shot+), per Pro Clubs HQ.

**Signature notes:**

- Archetypes 14 (signatures Power Shot / First Touch) and 15 (Technical / Block) exist in the DB but are disabled.
- When the signatures unlock is **Not found** in the table. The Clubs level curve only marks signature *perk* unlocks, at levels 10 and 25 ([ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md)).
- **Community** (EA, FC 26 Title Update 1.3.0): in FC 26 Clubs, the signature PlayStyle upgraded to PlayStyle+ at level 75. No FC 27 statement found.

**Removed in FC 26 and still absent in FC 27** (**Community**: EA FC 26 Deep Dive):

- Power Header became Precision Header; the code name is still `PowerHeader`.
- Aerial was folded into Aerial Fortress; the code name is still `AerialMaster`.
- Trivela and Flair were folded into Gamechanger.
- Quick Reflexes (GK) has a leftover boost asset but no ID.

---

## Shooting (IDs 0–7)

### Finesse Shot

**What it does:** finesse (curled) shots are more accurate and reach full spin at a lower Curve rating.

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Finesse shot difficulty × | 1 | 0.95 | 0.90 | `gp_kickerror_passshotcontexteffectshotfinesse` › `DifficultyScalarPlayStyle` |
| Same, finesse + low-driven modifier | 1 | 0.95 | 0.90 | `...shotfinesselowdriven` |
| Kick-angle difficulty × | 1 | 0.975 | 0.95 | `gp_kickshot_signatureabilityeffects` › `SA_Finesse_KickAngleDifficultyScalar` |
| Animation speed / animation difficulty | 1 | 1 | 1 | `PS_FinesseShot_AnimPlaybackScale`, `SA_Finesse_AnimationDifficultyScalar` (no effect) |

**Spin vs Curve rating** (`finessespecific` › `SHOT_YawSpinScalarVsAttribute`, 1.0 = full spin):

| Tier | At 0 | 0.40 reached at | 0.85 reached at | 1.0 reached at |
|---|---|---|---|---|
| None | 0.20 | 40 | 70 | 100 |
| PS | 0.22 | 35 | 65 | 95 |
| PS+ | 0.24 | 30 | 60 | 90 |

In plain terms, for spin the PlayStyle is worth about +5 Curve and PS+ about +10.

**CPU AI** (only when the AI controls the player): finesse-shot chance 0.8 with the PlayStyle vs 0.5 without (`cpuaiballhandler` › `TraitFinesseShotProbability` / `FinesseShotProbability`).

**Community:** EA's FC 27 Deep Dive says Finesse Shot was made more attribute-dependent. No numbers were given; the attribute-keyed spin curves fit.

### Chip Shot

**What it does:** by far the biggest accuracy multiplier of any shooting PlayStyle, plus more power assistance.

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Chip difficulty × | 1 | **0.5** | **0.25** | `...shotchip` › `DifficultyScalarPlayStyle` |
| Max power assistance | 0.2 | 0.3 | 0.4 | `SA_Chip_MaxPowerAssistance` |
| Min ticks to contact × | 1 | 1 | 0.5 | `gp_kickshot_shootingchip` › `SHOT_MinTicksToContactTraitScalar` (no effect, see notes) |
| Kick-angle difficulty × | 1 | 1 | 1 | `SA_Chip_KickAngleDifficultyScalar` (no effect) |
| Chip distance and apex height vs power | base | same | same | `SHOT_ChipDistanceVsPower_Trait{Regular,Icon}`, `SHOT_ChipPeakHeightVsPower_Trait*` (no effect) |

**Notes:**

- PS+ halves the minimum ticks to contact, but the chip's base minimum is 0 (`SHOT_PowerVsMinTicksToContact` and `_FirstTime` are flat 0 in both chip assets). Half of 0 is 0, so this does nothing.
- The PlayStyle copies of the chip distance curve (25 → 150 over power 0.1–1) and apex curve (4 → 19) are identical to the base curves. Chip Shot doesn't change how far or how high a chip goes.
- What "power assistance" assists is **Not found**. Most likely it nudges your power toward the right amount for the distance.
- **Community** (EA, FC 26 TU 1.5.0): chip accuracy increased. **Community** (EA FC 27 Deep Dive): chip velocity depends on shooting attributes.

### Power Shot

**What it does:** power shots are more accurate and wind up faster.

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Power shot difficulty × | 1 | 0.9 | 0.8 | `...shotpowershot` › `DifficultyScalarPlayStyle` (also `...shotpowershotlowdriven`) |
| Windup animation speed × | 1 | 0.9 | 0.75 | `PS_PowerShot_AnimPlaybackScale` |
| Min ticks to contact × | 1 | 0.9 | 0.85 | `gp_kickshot_powershot` › `SHOT_MinTicksToContactTraitScalar` |

**Notes:**

- The base minimum is 40 ticks to contact, first-time too (`powershot` › `MinTicksToContact`). With the scalar that becomes 40 → 36 → 34.
- "Anim playback scale" below 1 most likely means a shorter animation. The field name suggests that but doesn't prove it.
- **Community** (EA, FC 26 TU 1.5.0): power shot accuracy with PS / PS+ increased.

### Dead Ball

**What it does:** better curve, power and accuracy on free kicks and corners, and a longer aim-preview line.

**In data** (`gp_setplay_ballaim_{corner,fklob,fkshot}` › `SETPLAY_BALL_AIM_SetplaySpecialist*`):

| Set piece | Curve boost (PS / PS+) | Power boost | Accuracy boost | Aim-preview length |
|---|---|---|---|---|
| Corner | 0.15 / 0.2 | 0.1 / 0.15 | 0.1 / 0.15 | 10 / 20 |
| Free-kick cross (lob) | 0.15 / 0.2 | 0.15 / 0.2 | 0.15 / 0.2 | 8 / 10 |
| Free-kick shot | 0.15 / 0.2 | 0.15 / 0.2 | 0.15 / 0.2 | 8 / 20 |

**Notes:**

- CPU-only: `SETPLAY_FK_ErrorShotModifier_{Close,Far}Range_FKSpecialistCpu` is ×0.75 close and ×0.5 far, for AI-taken free kicks.
- What the +0.15 is added to isn't named. The fields are boosts on a 0–1 scale.
- Without the PlayStyle the aim-preview length is 6.5 (`SETPLAY_BALL_AIM_TrajectoryPreviewLength`), so PS+ triples it on corners and direct free kicks. The unit isn't stated.
- The `gp_setplay_ballaim_init_*` assets have no specialist fields.

### Precision Header

**What it does:** more accurate, faster and (at high power) lower headed shots.

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Header shot difficulty × | 1 | 0.95 | 0.90 | `...shotheader` › `DifficultyScalarPlayStyle` (also `...shotheaderlowdriven`; the `shotheaderchip` slot uses `shotheader`) |
| Header speed vs power | 16 → 20.3 | 17 → 22 | 18 → 24 | `SHOT_Header_SpeedGraphFromTraitLevel` |
| Header launch angle vs power | 0 → 17° | 0 → 17° | 0 → 17° | `SHOT_Header_ElevationGraphFromTraitLevel` (shape differs, below) |
| Head speed modifier | | 1.1 | | `gp_kickerror_balltouch` › `ATTR_BallTouchHeadSpeedModifierForPowerHeader` (one value, no level split) |

The curves' x axis is unnamed (0–1). SHOOTING.md reads it as shot power; it could also be an attribute.

**Header speed curve detail:**

- None: 16 up to 0.29, 17 at 0.38, 19.6 at 0.45, then 20.3 at full.
- PS: 17 / 18 / 20 → 22.
- PS+: 18 / 19 / 21 → 24.

**Header launch angle detail (degrees):**

| x | 0.24 | 0.38 | 0.43 | 0.52 | 0.67 | 0.76 | 0.95 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| None | 0 | 1 | 1.5 | 5 | 8 | 10 | about 15.5 | 17 |
| PS | 0 | 2 | 3 | 5 | 7 | about 8.0 | 10 | 17 |
| PS+ | 0 | 2 | 3 | 5 | 7 | about 7.3 | 8 | 17 |

**Notes:**

- PS+ heads about 18 % faster at full power than no PlayStyle.
- Precision Header lifts weak headers slightly (2–3° instead of 1–1.5°) and keeps strong headers much lower (8–10° at 0.95 against 15.5°). All three reach 17° only at the very top.
- The speed and launch curves differ by level only in the laced, power and trivela shot assets (and the generic `gp_kickshot_shooting`). In the finesse and chip assets the three copies are identical. The low-driven header launch curve (`..._LowDriven`) is the same for all levels.
- Headed passes, through balls and clearances have their own difficulty scalar [1 | 0.66 | 0.33] (see [Passing](#passing-ids-813)). Whether that belongs to Precision Header or Aerial Fortress is **Not found**.
- **Community:** EA's FC 27 Deep Dive says the gap between Precision Header and no PlayStyle was reduced. No numbers were given.

### Acrobatic

**What it does:** easier volleys and bicycle kicks on high or awkward balls.

**In data** (`signatureabilityeffects`):

| Effect | None | PS | PS+ |
|---|---|---|---|
| Ball-height difficulty × (`SA_Acrobatic_BallHeightDifficultyScalar`) | 1 | 0.9 | 0.85 |
| Bicycle animation difficulty × | 1 | 0.9 | 0.85 |
| Kick-angle difficulty × | 1 | 0.9 | 0.85 |

**Notes:**

- The bicycle shot asset itself has `DifficultyScalarPlayStyle` [1 | 1 | 1]. All of Acrobatic's effect comes through these three fields.
- Ball height is the biggest first-time-shot difficulty for high balls ([SHOOTING.md](SHOOTING.md)), so this is a first-time volley PlayStyle.

### Low Driven Shot

**What it does:** low driven shots (the double-tap modifier) are more accurate and quicker. **It no longer adds speed in FC 27.**

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Error × vs relative power | 1 | 0.85 | 0.80 | `SHOT_PlayStyleLowDriven_ErrorScalarVsRelativePower` in every shot asset (laced, finesse, power, trivela, generic); flat 1 in the chip assets |
| Animation speed × | 1 | 0.9 | 0.8 | `PS_LowDriven_AnimPlaybackScale` |
| Shot speed | flat 1 | flat 1 | flat 1 | `SHOT_PlayStyleLowDriven_SpeedScalarVsPowerNear` and all `*_PlayStyleLowDriven_Adjust` speed graphs = 0 |

**Notes:**

- The error bonus (×0.85 / ×0.8) applies **up to relative power 1.0** and fades to ×1 at 1.04 or above. Overhitting (relative power > 1) loses it. Relative power runs 0–2; how it's computed is **Not found**.
- `shotlowdriven` › `DifficultyScalarPlayStyle` is [1 | 1 | 1]. The accuracy gain comes only from the error scalar above.
- `LowDriven_AllowOnFirstTime` True: works on first-time shots.
- The attrib DB has three ball-touch physics slots for PlayStyle low-driven shots (`gp_physics_touchcontactsshot{,insidefootleft,insidefootright}_playstylelowdriven`). All three point to the generic shot-touch assets, so the PlayStyle has no physics of its own.
- Low driven shots have elevation 0 and a relative-power error ramp (1 → 0, 1.1 → +2.4). Details are in [SHOOTING.md](SHOOTING.md).
- **Community:** EA's FC 27 Deep Dive says "Shot velocity now scales purely based on core shooting Attributes and input power", and PS / PS+ still give accuracy. The data matches.

### Gamechanger

**What it does:** trivela (outside-of-the-foot) shots and passes and flair ("fancy") animations get easier. FC 26 merged the old Trivela and Flair PlayStyles into Gamechanger (**Community**: EA FC 26 Deep Dive).

**In data** (present in every pass and shot error asset, so it applies to passes too):

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Max difficulty of fancy / flair animations | 1 | 0.7 | **0** | `PASSSHOT_CONTEXTEFFECT_Animation_Fancy_MaxDifficulty` |
| Outside-foot (trivela) animation difficulty | 0.2 | 0.2 | **0** | `PASSSHOT_CONTEXTEFFECT_Animation_OSF_Difficulty_Trivela_SA` |

**Notes:**

- PS+ makes flair and trivela animations add no animation difficulty at all.
- The trivela shot asset's own `DifficultyScalarPlayStyle` is [1 | 1 | 1].
- Linking these two fields to Gamechanger is **Inferred**: they're the trivela and flair fields, and Gamechanger replaced those PlayStyles. The data has no field named Gamechanger or Trailblazing, only shot flags `TraitTrailblazing` / `TraitIconTrailblazing` in the SDK.
- **Community** (EA FC 26 Deep Dive): trivela shots are locked to Gamechanger.

---

## Passing (IDs 8–13)

Every pass type has its own `DifficultyScalarPlayStyle` [3] in `gp_kickerror_passshotcontexteffect<type>`. The asset name tells you the pass type, not which PlayStyle applies. Pairing each asset with a PlayStyle is **Inferred**.

| Pass asset | None | PS | PS+ | Most likely PlayStyle |
|---|---|---|---|---|
| `crossground` | 1 | 0.7 | 0.3 | Whipped Pass |
| `crosshigh` | 1 | 0.7 | 0.35 | Whipped Pass |
| `crosslow`, `crosslowdriven` | 1 | 0.9 | 0.8 | Whipped Pass |
| `groundpassdriven` | 1 | 0.85 | 0.65 | Pinged Pass |
| `groundpasstikitaka` | 1 | 0.85 | 0.7 | Tiki Taka |
| `groundpassdinked`, `throughpassdinked` | 1 | 0.75 | 0.5 | not clear |
| `throughpass` | 1 | 0.9 | 0.75 | Incisive Pass |
| `throughpassdriven` | 1 | 0.85 | 0.75 | Incisive Pass |
| `lob`, `lobdriven`, `lobscoop`, `lobclearance` | 1 | 0.9 | 0.75 | Long Ball Pass |
| `lobthrough`, `lobthroughdriven` | 1 | 0.95 | 0.85 | Long Ball or Incisive |
| `header`, `headerthrough`, `headerclearance` (headed passes) | 1 | 0.66 | 0.33 | not clear (Aerial Fortress or Precision Header) |
| `groundpass`, `precisiongroundpass(lob)` | 1 | 1 | 1 | none |

### Incisive Pass

**What it does:** through balls stay on the ground, swerve more and get extra backspin to hold up for the runner.

**In data** (`signatureabilityeffects`, `gp_kickpass_passing`):

| Effect | None | PS | PS+ |
|---|---|---|---|
| Max height of through / precision ground passes × (`SA_IntoSpace_MaxThroughAndPrecisionGroundPassHeightScalar`) | 1 | 0.25 | 0.1 |
| Attribute boost (`SA_IntoSpace_AttributeBoost`) | 0 | +0.02 | +0.05 |
| Backspin × (`SA_IntoSpace_BackSpinScalar`) | 1 | 2 | 3 |
| Swerve bonus (`PASS_ForceSwerve_SwerveAbilityPlayStyleBonusPassIntoSpace`) | 0 | +0.1 | +0.2 |

The +0.02 / +0.05 "attribute boost" is most likely added to the pass attribute on a 0–1 scale, i.e. +2 / +5 points. The unit isn't stated.

### Pinged Pass

**What it does:** ground passes travel faster, closer to a driven pass.

**In data:** `SA_BulletPass_{Regular,Icon}_RateTowardDrivenPassTimeVsDistance` (distance in feet → share of the way to driven-pass travel time):

| Distance | PS | PS+ |
|---|---|---|
| 0 ft | 0.40 | 0.70 |
| 20 ft | 0.15 | 0.35 |
| 40 ft+ | 0.10 | 0.25 |

The effect is strongest on short passes. Driven ground-pass difficulty also scales [1 | 0.85 | 0.65] (table above).

### Long Ball Pass

**What it does:** lobbed through balls travel faster, and lobbed passes are more accurate.

**In data:**

- `SA_Lob_RatioTowardDrivenLobThroughTravelTime` [0 | 0.15 | 0.35].
- `SA_Lob_AttributeBoost` [0 | 0.02 | 0.05].
- `SA_Lob_KickAngleDifficultyScalar` [1 | 1 | 1] (no effect).
- Lob difficulty [1 | 0.9 | 0.75] (table above).

### Tiki Taka

**What it does:** first-time and quick ground passes are easier and stay lower.

**In data:**

- `SA_TikiTaka_DifficultyReductionScalar` (x 0–2, most likely difficulty): 0.2 → 0.5, 0.4 → 0.65, 0.6 → 0.75, 1 → 0.9.
- `SA_TikiTaka_MaxGroundPassHeightScalar` [1 | 0.5 | 0.1].
- Tiki-taka ground-pass difficulty [1 | 0.85 | 0.7].

**Notes:** the reduction curve's x axis is unnamed. If it's pass difficulty, easy passes get the biggest cut (×0.5) and hard passes the smallest (×0.9).

### Whipped Pass

**What it does:** crosses have more spin, travel faster, and are more accurate.

**In data:**

- `SA_Cross_SpinScalar` [1 | 1.1 | 1.2].
- `SA_Cross_AttributeBoost` [0 | 0.02 | 0.05].
- `SA_Cross_RatioTowardDrivenLoftedCrossTravelTime` [0 | 0.15 | 0.4].
- Cross difficulty: ground ×0.7 / 0.3, high ×0.7 / 0.35, low ×0.9 / 0.8 (table above).

### Inventive

**What it does:** **Not found** as its own field.

The flair-pass field `PASS_FancyPassRateWithTrait` is 0. The fancy-animation difficulty cap (see Gamechanger) applies to passes too and may be shared. No field links it to Inventive.

---

## Defending (IDs 14–19)

### Jockey

**What it does:** faster jockeying movement.

**In data** (`gp_defense_jockey`, x = most likely the attribute ÷ 100, unnamed):

| Jockey speed | At 60 | At 100 |
|---|---|---|
| None (`Jockey_SpeedNormal`) | 0.32 | 0.35 |
| PS (`Jockey_SpeedTrait`) | 0.33 | 0.36 |
| PS+ (`Jockey_SpeedIcon`) | 0.34 | 0.365 |
| Jog jockey (`Jockey_SpeedJog`) | 0.28 flat | |

**Notes:**

- The gain is small: about +3 % (PS) and +5 % (PS+).
- `FastJockey_*` settings: future-player time 30, z-distance 9, face-to-ball clamp 90°, face-to-move clamp 45°, ball look-ahead 12, toggling threshold 176. They have no level split. Whether these are PlayStyle-only is **Not found**.
- The sprint burst while jockeying (`SprintAccelerationBoost_Scalar_Jockey` 1.2 / 1.3 / 1.4, listed under [Quick Step](#quick-step)) uses the generic `RegularTrait` / `IconTrait` suffixes. The data can't tell whether that check is Jockey or Quick Step.
- **Authentic** is much slower for everyone: none 0.20 → 0.24, PS 0.22 → 0.25, PS+ 0.23 → 0.26, jog 0.18.

### Block

**What it does:** you block from further away and react faster.

**In data** (`gp_defense_blockintercept`):

| Effect | None | PS | PS+ |
|---|---|---|---|
| Block distance × (`BlockDistanceModifier*`) | 1 | 1.15 | 1.3 |
| Reflex-block distance (`BlockReflexDistance*`) | 4 | 4.25 | 4.75 |
| Reflex-block reaction ticks (`BlockReflexTicks*`, lower = faster) | 17 | 15 | 11 |

The block-distance multiplier most likely scales these base block reaches (x = most likely an attribute ÷ 100; units most likely ft):

| Base curve | At 0 | At 80 | At 100 |
|---|---|---|---|
| `BlockDistanceUserUrgentAuto` | 3.5 | 5 | 6.5 |
| `BlockDistanceUserUrgentManual` | 6 | 7 | 7 |
| `BlockDistanceUserUrgentManualSlide` | 8 | 8.5 | 9 |
| `BlockDistanceNonUrgent` | 3 | 5.2 | 7 |
| `BlockDistanceAiUrgent` | 2.35 | 3 | 3.25 |

Which of these the multiplier applies to is **Not found**.

### Intercept

**What it does:** you reach passes from further away.

**In data:** `Trap_DistanceModifierTrait` 1.05 (PS), `Trap_DistanceModifierIcon` 1.1 (PS+).

**Notes:**

- Two base reaches sit in the same asset: `Trap_DistanceUser` (you control the player) 0 → 3.5, 0.8 → 5.25, 1 → 6, and `Trap_DistanceAi` 0 → 2, 0.8 → 2.25, 1 → 2.5. Which one the modifier multiplies is **Not found**; most likely both.
- Authentic makes the AI reach much larger: 2.5 / 4.25 / 5. The user reach is unchanged.
- Both PS values are small multipliers: at 100, ×1.1 turns a 6 ft user reach into 6.6 ft.
- The link to Intercept is **Inferred**: these sit in the block/intercept asset, and Block and First Touch have their own fields.

### Anticipate

**What it does:** tackles "see" the ball further.

**In data:** `gp_defense_tackling` › `Tackle_VisionModifierTrait` ×1.2, `Tackle_VisionModifierIcon` ×1.5.

What "vision" covers in a tackle is **Not found**. Most likely it's the range or angle the tackle searches for the ball.

### Slide Tackle

**What it does:** **Not found** for user-controlled players.

The only field is CPU AI: `TraitDivesTacklesSlideTackleProbability` 1. The slide curves in `gp_defense_tackling` have no PlayStyle variant.

### Aerial Fortress

**What it does:** jump higher, win headers and shield on aerial balls.

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Jump height boost | +0.25 | +0.5 | `gp_playerattribute_traits` › `AerialMaster_HeightBoost` / `_Icon_` |
| Shield difficulty reduction | 0.25 | 0.5 | `AerialMaster_ShieldDifficultyReduction` |
| Shield effectiveness limit | 100 | 200 | `gp_protectball_dribbling` › `protectball_Shield_EffectivenessLimitAerialMaster{,Icon}` |
| Aerial attribute boost | 0 | +0.05 | `SA_Aerial_AttributeBoost` [0 \| 0 \| 0.05] |
| Two-player header: touch advantage when the other player loses | 15 | | `gp_twoplayerheader` › `TPH_INTERACTION_Master_Aerial_Loser_TouchAdvantage` |

**Notes:** the height boost unit isn't stated. If it's feet, +0.25 ft is 7.6 cm and +0.5 ft is 15 cm.

---

## Ball control (IDs 20–24)

### Technical

**What it does:** a faster jog dribble, a wider first-touch range, and a faster controlled sprint.

**In data** (`gp_actor_movement`):

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Jog-dribble animation time × | 0.97 | 0.94 | `DribbleJogAnimPlaybackTimeRatioTechnicalDribbler*Boost` |
| Trap ball-target angle range | +5° | +10° | `DribbleTrapBallTargetAngleRangeTechnicalDribbler*Boost` |
| Trap ball-target time range | 0 | 0 | (no effect) |
| Controlled sprint speed | +0.05 | +0.075 | `DribbleControlledSprintSpeedTechnicalDribbler*Boost` |

**Notes:**

- The base controlled-sprint speed (`DribbleControlledSprintSpeed`) is 0.38 at x 0.5, 0.40 at 0.6 and 0.44 at 1.0, so +0.05 / +0.075 is about +12 % / +18 %. This is the controlled sprint (the "slow sprint" dribble), not the normal sprint.
- The base touch-target angle range (`DribbleTrapBallTargetAngleRangeInAssist`) is 45° at every rating, so PS gives 50° and PS+ 55°.
- **Authentic** keeps the boosts but raises the base controlled-sprint speed to 0.40 / 0.45 / 0.46 / 0.50 (x 0.5 / 0.6 / 0.8 / 1.0).

### Rapid

**What it does:** a quicker sprint-dribble animation, and a sprint-dribble slowdown value moved the same way a higher rating moves it. It does **not** add sprint speed; the +0.05 / +0.075 speed boost belongs to [Technical](#technical).

**In data** (`gp_actor_movement`):

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Sprint-dribble slowdown rate | **+0.03** | **+0.05** | `DribbleSprintSlowdownRateSpeedDribbler*Boost` |
| Sprint-dribble animation time × | 0.97 | 0.94 | `DribbleSprintAnimPlaybackTimeRatioSpeedDribbler*Boost` |
| Slowdown start rate | 0 | 0 | (no effect) |

**Notes:**

- The base `DribbleSprintSlowdownRate` is a 21-entry array rising from 0.35 to 0.83. 21 entries most likely means one per 5 rating points (0, 5, … 100); which attribute is **Not found**.
- So a higher rating gives a higher rate, and Rapid adds to it in the same direction. In the middle of the array, +0.03 / +0.05 is about 1.5 / 2.5 steps, i.e. roughly the rate of a player 7 / 12 points higher (**Inferred**).
- Whether a higher rate means less speed lost per touch or a faster recovery is **Not found**. Either way it's the direction better dribblers get.
- **Authentic** sets both slowdown arrays to a flat 1 for everyone and slows sprint-dribble touches (ball target time slow / fast 35 / 50 → 60 / 60, controlled sprint 35 → 52).
- CPU AI: `TraitSpeedDribblerSprintSafetyForStart` 0.9 / `ForStop` 0.7.

### First Touch

**What it does:** easier first touches.

**In data** (`gp_kickerror_trapcontexteffect`, `...flick` and `...intercept`; 8 identical entries each):

| Effect | PS | PS+ |
|---|---|---|
| Trap difficulty × (`PlayStyleTrap`) | 0.8 | 0.66 |
| Receiving-pass difficulty × (`PlayStyleReceivingPass`) | 0.9 | 0.8 |

**Notes:**

- The `ReceivingPass` arrays sit beside the trap arrays. That they also belong to First Touch is **Inferred**; no other PlayStyle name is on them. They could also key off the passer's PlayStyle; the data doesn't say whose.
- What the 8 entries index is **Not found** (most likely trap type). All 8 are equal anyway.
- **Authentic** keeps the multipliers but makes the base traps harder: pressure difficulty tops out at 1.25 instead of 0.8, the ball-out angle penalty starts at 60° instead of 90°, the relative-speed penalty starts at 0.5 instead of 1, and wet weather adds a 0.2 chance of extra difficulty (0 in Competitive).

### Trickster

**What it does:** a faster strafe dribble, PS+ only.

**In data:** `DribbleStrafeAnimPlaybackTimeRatioTricksterBoost` 1 (PS, no effect) and `...TricksterIconBoost` 0.8 (PS+, 20 % faster).

Nothing else named Trickster was found. Skill-move effects (`skillMoveTraitRegular` / `None` splines) aren't labelled Trickster.

### Press Proven

**What it does:** stronger shielding and quicker first touches when jogging.

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Shield animation time × | 0.9 | 0.8 | `DribbleShieldAnimPlaybackTimeRatioPossessionHolder*Boost` |
| Controlled-jog trap target time | 18 | 16 | `DribbleTrapControlledJogBallTargetTimePossessionHolder{,Icon}` |
| Shield strength-difference bonus | +0.2 | +0.5 | `protectball_Shield_StrengthDiffPossessionHolder*Boost` |
| Shield effectiveness limit | 80 | 220 | `protectball_Shield_EffectivenessLimitPossessionHolder{,Icon}` |

**Notes:**

- The nearest base value is the jog-dribble ball target time `DribbleJogBallTargetTime` 20, so Press Proven keeps the ball 2–4 ticks closer (**Inferred**: the field names differ slightly).
- The shield effectiveness base curve is 100 / 200 / 300 at x 0.5 / 0.7 / 0.9. The PS value 80 is below that, so how 80 / 220 combine with it (add, cap or replace) is **Not found**.
- **Authentic:** trap target time 40 / 35 (base jog 20 → 34), so Authentic touches are much slower.

---

## Physical (IDs 25–29)

### Quick Step

**What it does:** a stronger, longer acceleration burst on foot, when dribbling and when jockeying.

**In data** (`gp_actor_movement` › `SprintAccelerationBoost_*`):

| Effect | No suffix | PS (`RegularTrait`) | PS+ (`IconTrait`) |
|---|---|---|---|
| Burst × on foot (`Scalar_Loco`) | 1.6 | 1.7 | 1.8 |
| Burst × dribbling (`Scalar_Dribble`) | 2.0 | 2.1 | 2.2 |
| Burst × jockeying (`Scalar_Jockey`) | 1.2 | 1.3 | 1.4 |
| Duration | 8 | 8 | 10 |
| Cooldown (`Downtime`) | 30 | 30 | 30 |
| Blend-out | 16 | 16 | 16 |
| Angle margin | | 5° | 10° |
| Jockey duration / cooldown / blend-out | 6 / 60 / 20 | 6 / 60 / 20 | 8 / 30 / 16 |

**Notes:**

- Dribble trigger: stick input above 15 (`RelPadInput_ValidThreshold`), cut off at 20.
- Linking `SprintAccelerationBoost_*` to Quick Step is **Inferred**: the code name is `ExplosiveSprintBoost`, and the unlock attributes are Acceleration and Sprint Speed. The jockey row could belong to [Jockey](#jockey) instead.
- The "no suffix" value (1.6) may be what everyone gets, or just the default. That's **Not found**.
- Duration and cooldown units aren't stated.
- **Authentic** raises the burst a lot: loco 4 / 4.2 / 4.4 and dribble 3 / 3.2 / 3.4.

### Relentless

**What it does:** recover fatigue faster, and when the AI controls you, keep pressing longer.

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Short-term fatigue recovery bonus | 0 | +0.05 | +0.10 | `gp_playerattribute_traits` › `Relentless_{,Icon_}ShortTermFatigueRecoveryBonus` |
| Recovery amounts [7] | [0, 0.125, 0.1, 0.05, 0, 0, 0] | [0, 0.2, 0.15, 0.1, 0, 0, 0] | [0, 0.3, 0.2, 0.15, 0, 0, 0] | `ATTR_FatigueRecoverAmount{,RelentlessRegular,RelentlessIcon}` |
| AI contain time, low / high work rate | 3 / 4.5 | 6 / 7.5 | 9 / 10.5 | `gp_positioning_contain` › `contain*Time_Relentless*` |
| AI contain penalty time, min / max | 15 / 25 | 10 / 15 | 0 / 5 | `containMin/MaxPenaltyTime_Relentless*` |
| AI team-press time, low / high work rate | 4 / 6 | 7 / 9 | 10 / 12 | `gp_positioning_partialteampress` › `partialTeamPress*_Relentless*` |
| AI team-press penalty, min / max | 7 / 15 | 4 / 10 | 0 / 5 | |

**Notes:**

- PS+ more than doubles the first recovery step (0.125 → 0.3) and triples the third (0.05 → 0.15).
- What the 7 array slots index is **Not found**. Most likely they're fatigue or match phases.
- The contain and press rows only matter when the AI is moving the player (AI teammates, or you when not controlling). They're longer pressing spells with shorter rests.
- **Authentic** doesn't change these, but it changes the fatigue around them: long-term fatigue speed 0.95 → 0.85, and fatigue is no longer switched off for the player you control (`DisableFatigueOnControlledPlayer` True in Competitive, False in Authentic).

### Long Throw

**What it does:** longer throw-ins.

**In data:** only `cpuaithrowin` › `TraitLongThrowThrowinMaxDistance` 100 (vs `ThrowinMaxDistance` 80), the AI's throw-in target distance.

**Possibly related** (**Inferred**, weak): `gp_kickpass_passing` has a separate "long" throw-in variant. It isn't split by PlayStyle level, so it may just be the normal long-throw input.

| Field | Normal throw-in | Long throw-in |
|---|---|---|
| Distance min / max (`PASS_MinMaxDistanceThrowin{,Long}`) | 5 / 20 | 10 / 40 |
| Receiver search min / max (`PASS_MinMaxSearchDistanceThrowin{,Long}`) | 6 / 80 | 30 / 105 |
| Travel time min / max (`PASS_TravelTimeThrowIn{,Long}`) | 42 / 80 | 50 / 140 |

No none / PS / PS+ throw-in field was found for user throws (**Not found**). The SDK has "giant throw-in" miss and save flags, so the effect is most likely in code.

### Bruiser

**What it does:** you win more shoulder-to-shoulder battles, and your opponent's shoulder challenges are weaker against you.

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Body-contact mass bias, seal-out | 0.25 | 0.5 | `gp_physics_ragdoll` › `Ragdoll_BodyContactMassBiasWhenBruiser*ForSealOut` |
| Body-contact mass bias, shoulder | 0 | 0 | `...ForShoulder` (no effect) |
| Opponent's shoulder-challenge strength boost | 5 | 10 | `Stumble_SeparationShoulderChallengeOpponentBruiser{,Plus}StrengthBoost` |
| Shoulder lateral offset | 0.325 (base 0.275) | | `gp_defense_physical` › `Physical_Shoulder_LateralOffsetBruiser` |
| Shoulder animation coverage | 2 | | `Physical_Shoulder_BruiserAnimationCoverage` |

**Notes:**

- The "opponent strength boost" most likely counts as +5 / +10 Strength in a shoulder challenge when the other player is a Bruiser. The field name says "Opponent", but not whose side gets the points.
- The shoulder offset and coverage fields have one value, not a PS / PS+ pair.
- `Physical_TraitNextNaturalSearch` 0.5 and `Physical_IconNextNaturalSearch` 0.25 sit in the same asset with no PlayStyle name. They could be Bruiser or Enforcer (**Inferred**, weak), and what "next natural search" does is **Not found**.
- **Authentic** doesn't change these fields; it only turns on "authentic" stumble reactions (`Stumble_Fall_EnableAuthenticReactions`).

### Enforcer

**What it does:** you're harder to knock off the ball, and your shoulder challenges hit harder.

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Contact mass bias | 0.25 | 0.5 | `Ragdoll_ContactMassBiasWhenEnforcer{Trait,Icon}` |
| Shoulder-challenge strength boost | +5 | +15 | `Stumble_SeparationShoulderChallengeEnforcer{,Plus}StrengthBoost` |
| Ball-protected tackle adjustment | 0.75 (base 0.5) | | `gp_defense_tackling` › `Tackle_BallProtectedAdjEnforcer` (one value, no PS+ split) |

---

## Goalkeeping (IDs 30–35)

The keeper PlayStyles work in three ways:

1. curves in `gp_goalkeeper_gkpp_playstyle`;
2. settings in `be_a_goalkeeper` (player-controlled keeper);
3. temporary attribute boosts (next section).

The `gkpp_playstyle` curves have an unnamed x axis from 0 to 1. Most likely it's the relevant GK attribute ÷ 100, or how strongly the situation matches.

### Far Throw

**In data:**

| Effect | None | PS | PS+ | Field |
|---|---|---|---|---|
| Throw distance | 40 | 45 | 50 | `gp_kickpass_goalkeeper` › `PASS_Goalkeeper_Throw_Distance` |
| Standing throw distance | 35 | 37.5 | 40 | `PASS_Goalkeeper_StandingThrow_Throw_Distance` |
| Ratio toward driven-throw travel time | 0 | 0.33 | 0.66 | `SA_GKFarThrow_RatioTowardGKDrivenThrowTravelTime` |

Plus the `gklongthrower` attribute boost (next section).

### Footwork

**In data:** `GKPlaystyleFootwork` 0 → 0.63 (PS), `GKPlaystylePlusFootwork` 0 → 1 (PS+).

What the curve drives is **Not found**. Most likely it's the chance or quality of a foot save. There's also the `gksavewithfoot` boost.

### Cross Claimer

**In data** (`GKPlaystylePunchClaimer*` and `...Plus*`, values at x = 1):

| Effect | PS | PS+ |
|---|---|---|
| Contact bonus | 0.70 | 1.0 |
| Angle modifier | 0.70 | 0.996 |
| Deflection (punch) power boost | 0.695 | 0.994 |
| Error reduction | 0.707 | 0.996 |
| Cross acceleration boost | 0.703 | 1.0 |

Player-controlled keeper: the resend window for a cross catch / punch command is 30 / 40 ticks without the PlayStyle, 50 / 60 (PS) and 60 / 80 (PS+) (`be_a_goalkeeper` › `ResendCross*CommandTickCount{,PlaystyleRegular,PlaystylePlus}`). That's a longer window for your input to still count. Linking these and the `PunchClaimer` curves to Cross Claimer is **Inferred** from "cross" and "claimer" in the names.

### 1v1 Close Down (Rush Out)

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Rush error reduction | 0 → 0.707 over x 0–12 | 0 → 1 over x 0–15 | `GKPlaystyle{,Plus}RushOutErrorReduction` |
| Acceleration boost | 0 → 0.2 | 0 → 0.35 | `GKPlaystyle{,Plus}RushOutAccelerationBoost` |
| Player keeper acceleration × | 1.25 | 1.5 | `be_a_goalkeeper` › `RushOut{,Plus}AccelMultiplier` |

The error-reduction x axis runs 0–12 and 0–15, so it isn't the attribute. Most likely it's distance or time.

### Far Reach

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Save score bonus | 0 → 0.71 | 0 → 0.996 | `GKPlaystyle{,Plus}FarReachScoreBonus` |
| Contact bonus | 0 → 0.705 | 0 → 1 | `GKPlaystyle{,Plus}FarReachContactBonus` |
| Player keeper dive-box size × | 1.1 | 1.3 | `be_a_goalkeeper` › `FarReach{,Plus}ExtendedBoxMultiplier` |

### Deflector

**In data:**

| Effect | PS | PS+ | Field |
|---|---|---|---|
| Deflection angle control | 0 → 0.724 | 0 → 1 | `GKPlaystyle{,Plus}DeflectorAngleControl` |
| Deflection power increase | 0.58 → 0.54, 1 → 0.68 | 0.64 → 0.67, 0.99 → 1 | `GKPlaystyle{,Plus}DeflectorPowerIncrease` |

Most likely this means parries go wide of danger, with more control over direction. **Authentic** turns on physical deflect control for everyone (`EnablePhysicalDeflectControl` True vs False in Competitive).

### GK boosts

**In data** (`gp_contextbaseattribmodifiers`): temporary attribute boosts while the matching situation is active. Values are PS / PS+.

| Context asset | PlayStyle | Boosts |
|---|---|---|
| `gkfarreach` | Far Reach | GK Pos, Reflexes, Diving, Reactions, Handling +5 / +15 |
| `gkcomesforcrosses` | Cross Claimer | GK Pos, Reflexes, Diving, Reactions, Handling +5 / +15 |
| `gklongthrower` | Far Throw | GK Pos, Reflexes, Diving, Reactions, Handling +5 / +15 |
| `gkrushesoutofgoal` | Rush Out | GK Pos +5 / +15; Accel and Sprint +25 / +50 |
| `gksavewithfoot` | Footwork | Reflexes and Reactions +5 / +15; Sprint, Handling, GK Pos, Accel, Diving +5 / +10 |
| `gkquickreflexes` | none in FC 27 (old Quick Reflexes) | Reflexes +20 / +40; Reactions +5 / +15 |

Deflector has no context-boost asset. What triggers each context is **Not found**. Two assets carry a trigger setting: `gkcomesforcrosses` has `ActivationTime` 10 and `gksavewithfoot` has `ActivationRange` 200; their units aren't stated.

---

## Other PlayStyle-related data

- **Injury:** `ATTR_InjuryProbabilityModifierByTraits` 1.5. Some traits raise injury chance ×1.5; which ones isn't named.
- **Skill-move splines:** `skillMoveTraitRegular` vs `skillMoveTraitNone`:
  - at 0.2: 0.15 vs 0.10;
  - at 0.8: 0.75 vs 0.70;
  - at 0.99: 0.95 vs 0.90.

  Which trait "Regular" refers to is **Not found**.
- **Fancy-score ranges:** flair player [20, 85] vs not [0, 50], trait score 0.5 (`gp_kickcommon_fancyscore`). These are old Flair-trait leftovers.
- **Pass height at PS+:** `PASS_PlayerAttributeToHighAttributeRateForPassHeightSAIconLevel` 0.4 → 0.8, 0.8 → 1. It isn't named to a PlayStyle.
- **CPU AI traits** (`cpuaiballhandler`): playmaker, one-time passer, long-shot taker, early or late crosser and so on. They only change AI decisions.
- **Code names in the game exe** (from another session's read of the exe's strings, [rea/ATTRIBUTES_BINARY.md](rea/ATTRIBUTES_BINARY.md) §4; matched to IDs by position, so **Inferred**, strong). The exe holds two name tables in the same order as the IDs in this file. The old `TieredTraits` table uses FIFA-era names (FINISHING_FK_SPECIALIST, DEFENDING_BRICK_WALL, BALL_CONTROL_SPEED_DRIBBLER, PHYSICAL_EXPLOSIVE_SPRINT_BOOST…). The second table uses the current names: SCORING_* for IDs 0–7 (ID 7 is SCORING_TRAILBLAZING in both), then PASSING_INCISIVE_PASS (8), PASSING_PNGED_PASS (9, sic), PASSING_LONG_BALL_PASS (10), DEFENDING_JOCKEY (14), DEFENDING_BLOCK (15), DEFENDING_INTERCEPT (16), DEFENDING_ANTICIPATE (17), BALL_CONTROL_TECHNICAL (20), BALL_CONTROL_RAPID (21), BALL_CONTROL_FIRST_TOUCH (22), BALL_CONTROL_PRESS_PROVEN (24), PHYSICAL_QUICK_STEP (25), PHYSICAL_LONG_THROW (27), GOAL_KEEPER_FAR_THROW (30), GOAL_KEEPER_FOOTWORK (31), GOAL_KEEPER_CROSS_CLAIMER (32) and GOAL_KEEPER_RUSH_OUT (33). Each of these matches the heading used in this file, which confirms the ID order without localisation. Two IDs have different names: 7 is Gamechanger here (EA's FC 26 name for the merged Trivela and Flair PlayStyle) but only TRAILBLAZING in the exe, which has no "Gamechanger" string; 19 is Aerial Fortress here and AERIAL_DEFENSE in both exe tables.

## Authentic vs Competitive, PlayStyle fields only

| Field | Competitive | Authentic |
|---|---|---|
| Quick Step burst, loco (none / PS / PS+) | 1.6 / 1.7 / 1.8 | 4 / 4.2 / 4.4 |
| Quick Step burst, dribble | 2 / 2.1 / 2.2 | 3 / 3.2 / 3.4 |
| Jockey speed at 100 (none / PS / PS+) | 0.35 / 0.36 / 0.365 | 0.24 / 0.25 / 0.26 |
| Jog jockey speed (everyone) | 0.28 | 0.18 |
| Press Proven trap time (PS / PS+) | 18 / 16 | 40 / 35 |

**Base values Authentic changes under unchanged PlayStyle values:**

| PlayStyle affected | Field | Competitive | Authentic |
|---|---|---|---|
| Intercept | `Trap_DistanceAi` at 0 / 0.8 / 1 | 2 / 2.25 / 2.5 | 2.5 / 4.25 / 5 |
| Technical | `DribbleControlledSprintSpeed` at 1 | 0.44 | 0.50 |
| Rapid | `DribbleSprintSlowdownRate`, `...StartRate` | 0.35 → 0.83 by step | flat 1 |
| Press Proven | `DribbleJogBallTargetTime`; `ATTR_DribbleJogSpeed` | 20; 0.23 | 34; 0.20 |
| First Touch | trap pressure, ball-out angle, relative-speed and wet-weather difficulty | | all harder |
| Long Ball Pass | over-hit difficulty: lob, lob scoop / lob through / driven lob through / lob clearance | 1.5 / 1.65 / 1.25 / 0 | all 1 |
| Relentless | long-term fatigue speed; fatigue on the controlled player | 0.95; off | 0.85; on |
| Bruiser, Enforcer | authentic stumble reactions | off | on |
| Deflector | `EnablePhysicalDeflectControl`, `UsePartialContactBodyPartMask` | off | on |

Not changed in Authentic: both `signatureabilityeffects` assets, `gkpp_playstyle`, the GK context boosts, every shot asset, every shot / cross / ground-pass PlayStyle scalar, Block, Anticipate, the ragdoll and shielding PlayStyle fields, and the Dead Ball boosts. So no shooting PlayStyle value differs between the two.

The small-sided modes (1v1 to 3v3, kickabouts and the skill-game modes) override some pass / shot error assets and tackling. None of that applies to 11v11.
