---
id: attribute-input-fields-audit
title: "Attribute-input fields not yet explained (coverage audit, 212 fields)"
scope: fc27-clubs-11v11-competitive
topics: [attributes, game-data, coverage-audit, research-gaps]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files]
confidence: low
updated: 2026-11-03
summary: >
  List of 212 game-data fields whose names say they take an attribute as input but that no research
  note explains yet (49 name the attribute, 163 do not). The best starting point for finding missing
  attribute effects.
related: [attributes, attributes-binary-exe]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# Attribute-input fields not yet explained

**Answer first.** 212 tuning fields take an attribute as input but are not explained anywhere in this collection yet. Tier A (49) names the attribute; tier B (163) does not. Matching is by field name only, so which attribute a tier B field reads is unknown `[GAME]` names, `[ANALYSIS]` matching.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): Appendix B · 212 attribute-input fields the notes didn't name. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

## Appendix B · 212 attribute-input fields the notes didn't name (coverage audit lists)

These are the tier A and tier B fields from the coverage audit in [Appendix A §12](#12-coverage-audit-attribute-related-game-data-fields-the-notes-dont-name-2026-11-01): every top-level field in the game-data dumps whose **name** says it takes an attribute, and that no research note named when the audit ran (2026-11-01, a snapshot).

- **Tier A** (49 fields): the name gives an attribute *and* says it's an attribute input.
- **Tier B** (163 fields): the name says it's an attribute input but doesn't say which attribute.
- Tier C (610 fields that only contain an attribute word, often a movement or physics word) isn't listed here.
- **The match is by name only.** Which attribute a field reads is never stated unless its name says so, and even then it's only **Inferred**.
- **First value** is the field's value in the first file that sets it, as dumped: decimal commas, `FloatCurve` points as (x, y). Long values are cut with …. Exact values for the notable ones are in Appendix A §12.
- **Named in** says whether a part of this file names the field now. Some parts were finished after the audit ran.
- **Asset** is the game-data asset (`gp_*`, `perks_*`, …), with the number of files that set the field in brackets.

| Tier | Field | Attribute in name | Asset (files) | First value | Named in |
|---|---|---|---|---|---|
| A | `ATTR_DribbleJogAcceleration` | Acceleration | `gp_actor_movement` (2) | 0,005 | **no** |
| A | `ATTR_DribbleWalkAcceleration` | Acceleration | `gp_actor_movement` (2) | 0,005 | **no** |
| A | `ATTR_JogAcceleration` | Acceleration | `gp_actor_movement` (2) | 0,005 | **no** |
| A | `ATTR_WalkAcceleration` | Acceleration | `gp_actor_movement` (2) | 0,005 | **no** |
| A | `ATTR_BalanceActiveDribblerResistanceModifier` | Balance | `gp_kickerror_balance` (1) | 1 | **no** |
| A | `ATTR_BalanceFinalModifier` | Balance | `gp_kickerror_balance` (1) | 0,05 | **no** |
| A | `ATTR_BalanceGoalieResistanceModifier` | Balance | `gp_kickerror_balance` (1) | 0 | **no** |
| A | `ATTR_BalanceModifierByAction` | Balance | `gp_kickerror_balance` (1) | 0,1 | **no** |
| A | `ATTR_BalanceModifierByAngle` | Balance | `gp_kickerror_balance` (1) | [9]; [0] 0; [1] 0,1; [2] 0,15; [3] 0,18; [4] 0,19 | **no** |
| A | `ATTR_BalanceModifierBySpeed` | Balance | `gp_kickerror_balance` (1) | 1,25 | **no** |
| A | `ATTR_BalanceRecoveryBaseRate` | Balance | `gp_kickerror_balance` (1) | 0,03 | Part 2 |
| A | `ATTR_MissStandTrapUnBalanceModifyMax` | Balance | `gp_kickerror_balltouch` (1) | 1,5 | **no** |
| A | `ATTR_MissStandTrapUnBalanceModifyMin` | Balance | `gp_kickerror_balltouch` (1) | 0,8 | **no** |
| A | `ComposureAttributeThreshold` | Composure | `gp_gestures_goal_appeal` (2) | 0 | **no** |
| A | `EVAL_PressureMaxDistVsComposure` | Composure | `gp_evaluation_evaluation` (1) | -> FloatCurve #6 | Part 2 |
| A | `EVAL_PressureMinDistVsComposure` | Composure | `gp_evaluation_evaluation` (1) | -> FloatCurve #12 | Part 2 |
| A | `SETPLAY_COMPOSURE_ComposureAttributeComposureScoreBlendMapping` | Composure | `gp_setplaycomposure_pk` (1) | -> FloatCurve #6 | **no** |
| A | `SETPLAY_COMPOSURE_ComposureAttributeIdealZoneSizeMapping` | Composure | `gp_setplaycomposure_pk` (1) | -> FloatCurve #4 | **no** |
| A | `SETPLAY_COMPOSURE_ComposureAttributeMaxNeedleSpeedMapping` | Composure | `gp_setplaycomposure_pk` (1) | -> FloatCurve #3 | **no** |
| A | `SETPLAY_COMPOSURE_RawComposureGoodAttributeComposureScoreMapping` | Composure | `gp_setplaycomposure_pk` (1) | -> FloatCurve #2 | **no** |
| A | `SETPLAY_COMPOSURE_RawComposurePoorAttributeComposureScoreMapping` | Composure | `gp_setplaycomposure_pk` (1) | -> FloatCurve #5 | **no** |
| A | `SETPLAY_PK_AI_Composure_EliteAttributeThreshold` | Composure | `gp_setplay_setplay` (1) | 0,85 | **no** |
| A | `PASS_ForceSwerve_SwerveAbilityVsAttribute` | Curve | `gp_kickpass_passing` (1) | -> FloatCurve #25 | **no** |
| A | `PASS_ForceSwerve_SwerveAmountVsSwerveAbility` | Curve | `gp_kickpass_passing` (1) | -> FloatCurve #112 | **no** |
| A | `SETPLAY_BALL_AIM_CurveAttributePitchSpinMapping` | Curve | `gp_setplay_ballaim_corner` (3) | -> FloatCurve #1 | **no** |
| A | `SETPLAY_BALL_AIM_CurveAttributeYawSpinMapping` | Curve | `gp_setplay_ballaim_corner` (3) | -> FloatCurve #6 | **no** |
| A | `AttributeMappingDuringZoneMarking` | DefensiveAwareness | `gp_positioning_zonal_defense` (2) | -> FloatCurve #181 | Part 2, Appendix A |
| A | `CornerKick_ZoneMarkingAttributeWeight` | DefensiveAwareness | `gp_setplay_cornerkick` (1) | 0,6 | **no** |
| A | `MinDefensiveAwarenessAttribute` | DefensiveAwareness | `gp_gestures_hands_behind` (1) | 0,5 | Part 2 |
| A | `ZoneMarkingTightnessForMaxAttrib` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | -> FloatCurve #1 | **no** |
| A | `ZoneMarkingTightnessForMinAttrib` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | -> FloatCurve #23 | **no** |
| A | `distanceBonusByMarkingAlready` | DefensiveAwareness | `gp_positioning_defender_stepup` (2) | 5 | **no** |
| A | `highUrgencyForCloseMarkingDistAttributeThreshold` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | 0,969 | **no** |
| A | `markingInOffenseAttributeThreshold` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | 0,969 | **no** |
| A | `smartMarkingAngleWhileChasingAttributeThreshold` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | 0,989 | **no** |
| A | `tighterOppositeSideFBMarkingAttributeThreshold` | DefensiveAwareness | `gp_positioning_defending_attributes` (1) | 0,969 | **no** |
| A | `ATTR_AnimationPlaybackTimeRatioScaleByHeightDribbling` | Dribbling | `gp_actor_movement` (2) | -> FloatCurve #15 | **no** |
| A | `ATTR_AnimationPlaybackTimeRatioScaleByHeightDribblingFemale` | Dribbling | `gp_actor_movement` (2) | -> FloatCurve #9 | **no** |
| A | `ScalarFor_IncreasedDribbleTouchInterval_FromDribblingAttribute` | Dribbling | `gp_customization_customization` (1) | -> FloatCurve #3 | **no** |
| A | `ScalarFor_ReducedDribbleTouchInterval_FromDribblingAttribute` | Dribbling | `gp_customization_customization` (1) | -> FloatCurve #1 | **no** |
| A | `ATTR_DribbleMinTouchInterruptPenalty` | Penalties | `gp_actor_movement` (2) | 2 | **no** |
| A | `ATTR_DribbleMinTouchStretchPenalty` | Penalties | `gp_actor_movement` (2) | 2 | **no** |
| A | `CPUAI_MarkerReactionMinMarkingAttribForPrediction` | Reactions,DefensiveAwareness | `gp_cpuai_cpuaimarker` (1) | -> FloatCurve #6 | **no** |
| A | `FeintReactionTimeVsAttribute` | Reactions | `gp_defense_feints` (1) | -> FloatCurve #4 | Part 2, Appendix A |
| A | `dribblerReactionModiferByPlayerAttribute` | Reactions | `gp_playerbehavior_dribblerreaction` (1) | -> FloatCurve #1 | Part 2, Appendix A |
| A | `ATTR_SprintSpeedFatiguedTblMinMax` | SprintSpeed | `gp_actor_movement` (2) | [2]; [0] 0,33; [1] 0,375 | Part 2, Appendix A |
| A | `ATTR_SprintSpeedTblMinMaxFaster` | SprintSpeed | `gp_actor_movement` (2) | [2]; [0] 0,42; [1] 0,52 | Appendix A |
| A | `ATTR_FatigueRateByStaminaForShortTerm` | Stamina | `gp_playerattribute_attributes` (2) | [11]; [0] 1,45; [1] 1,4; [2] 1,3; [3] 1,2; [4] 1,12 | Part 2, Appendix A |
| A | `ATTR_shortTermFatigueRecoveryRateByStamina` | Stamina | `gp_playerattribute_attributes` (2) | -> FloatCurve #6 | Part 2, Appendix A |
| B | `ATTR_AnimationPlaybackTimeRatioScaleByHeight` | – | `gp_actor_movement` (2) | -> FloatCurve #5 | Part 2, Appendix A |
| B | `ATTR_AnimationPlaybackTimeRatioScaleByHeightFemale` | – | `gp_actor_movement` (2) | -> FloatCurve #1 | **no** |
| B | `ATTR_BallTouchHeightToMissRateMax` | – | `gp_kickerror_balltouch` (1) | [11]; [0] 0; [1] 0,005; [2] 0,012; [3] 0,0225; [4] 0,0535 | **no** |
| B | `ATTR_BallTouchHeightToMissRateMin` | – | `gp_kickerror_balltouch` (1) | [11]; [0] 0,05; [1] 0,116; [2] 0,192; [3] 0,273; [4] 0,3305 | **no** |
| B | `ATTR_BallTouchMissRandomCoefficient` | – | `gp_kickerror_balltouch` (1) | 0,2 | **no** |
| B | `ATTR_DribbleJogSpeed` | – | `gp_actor_movement` (2) | 0,2 | Part 3 |
| B | `ATTR_DribbleJogSpeedFaster` | – | `gp_actor_movement` (2) | 0,2 | **no** |
| B | `ATTR_DribbleJogSpeedModifier` | – | `gp_actor_movement` (2) | [11]; [0] 0; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `ATTR_DribbleMinTouchTime` | – | `gp_actor_movement` (2) | -> FloatCurve #4 | **no** |
| B | `ATTR_DribbleSprintTouchSlowdownSpeed` | – | `gp_actor_movement` (2) | [11]; [0] 0,025; [1] 0,0245; [2] 0,0238; [3] 0,023; [4] 0,0223 | **no** |
| B | `ATTR_DribbleWalkSpeed` | – | `gp_actor_movement` (2) | 0,2 | **no** |
| B | `ATTR_FallHitVeryStrongThreshold` | – | `gp_kickerror_balance` (1) | 0,5 | **no** |
| B | `ATTR_FatigueEffectPointTbl` | – | `gp_playerattribute_attributes` (2) | [36]; [0] 1; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `ATTR_FatigueEffectTbl` | – | `gp_playerattribute_attributes` (2) | [11]; [0] 0; [1] 0; [2] 0; [3] 0,025; [4] 0,06 | Part 2 |
| B | `ATTR_FatigueLongTermAffectOnShort` | – | `gp_playerattribute_attributes` (2) | -> FloatCurve #3 | **no** |
| B | `ATTR_FatigueModifier` | – | `gp_playerattribute_attributes` (2) | -> FloatCurve #7 | **no** |
| B | `ATTR_GeneralConvertTbl` | – | `pm_playerattribute_attributes` (1) | [21]; [0] 0; [1] 0,05; [2] 0,1; [3] 0,15; [4] 0,2 | Part 2, Appendix A |
| B | `ATTR_InjuryProbabilityModifierByAngle` | – | `gp_player_injury` (2) | [9]; [0] 1,2; [1] 0,7; [2] 0,5; [3] 0,32; [4] 0,3 | **no** |
| B | `ATTR_InjuryProbabilityModifierByFatigue` | – | `gp_player_injury` (2) | [11]; [0] 1; [1] 1; [2] 1; [3] 1; [4] 1 | Part 2, Appendix A |
| B | `ATTR_JogSpeedFaster` | – | `gp_actor_movement` (2) | 0,25 | **no** |
| B | `ATTR_LightInjuryRecoverTime` | – | `gp_playerattribute_attributes` (2) | 5 | **no** |
| B | `ATTR_LongTermFatigueIncreaseRate` | – | `gp_playerattribute_attributes` (2) | -> FloatCurve #2 | **no** |
| B | `ATTR_MissStandTrapBallBounceModifyMax` | – | `gp_kickerror_balltouch` (1) | 1,2 | **no** |
| B | `ATTR_MissStandTrapBallBounceModifyMin` | – | `gp_kickerror_balltouch` (1) | 0,8 | **no** |
| B | `ATTR_MissStandTrapMaxSpeedForMaxAttr` | – | `gp_kickerror_balltouch` (1) | 27,5 | **no** |
| B | `ATTR_MissStandTrapMaxSpeedForMinAttr` | – | `gp_kickerror_balltouch` (1) | 20 | **no** |
| B | `ATTR_MissStandTrapMinSpeedForMaxAttr` | – | `gp_kickerror_balltouch` (1) | 12 | **no** |
| B | `ATTR_MissStandTrapMinSpeedForMinAttr` | – | `gp_kickerror_balltouch` (1) | 10 | **no** |
| B | `ATTR_MissStandTrapPerceptionModifyMax` | – | `gp_kickerror_balltouch` (1) | 1 | **no** |
| B | `ATTR_MissStandTrapPerceptionModifyMin` | – | `gp_kickerror_balltouch` (1) | 2 | **no** |
| B | `ATTR_MissStandTrapPressureModifyMax` | – | `gp_kickerror_balltouch` (1) | 0 | **no** |
| B | `ATTR_MissStandTrapPressureModifyMin` | – | `gp_kickerror_balltouch` (1) | -0,5 | **no** |
| B | `ATTR_ShortTermFatigueIncreaseRate` | – | `gp_playerattribute_attributes` (2) | -> FloatCurve #5 | **no** |
| B | `ATTR_ShortTermFatigueSlowdownRate` | – | `gp_playerattribute_attributes` (2) | 0,25 | **no** |
| B | `ATTR_ShortTermFatigueSlowdownThreshold` | – | `gp_playerattribute_attributes` (2) | 0,84 | Part 2 |
| B | `ATTR_SkillMovesTimeRatioForDribble` | – | `gp_actor_movement` (2) | [11]; [0] 1,005; [1] 1,004; [2] 1,003; [3] 1,002; [4] 1,001 | **no** |
| B | `ATTR_SkillMovesTimeRatioForLowSkillAnim` | – | `gp_actor_movement` (2) | [11]; [0] 1; [1] 1; [2] 1; [3] 1; [4] 1 | **no** |
| B | `ATTR_SkillMovesTimeRatioForMaxAttrib5StarLowSkillAnim` | – | `gp_actor_movement` (2) | 0,92 | **no** |
| B | `ATTR_StumbleHitMediumLightThreshold` | – | `gp_kickerror_balance` (1) | 0,15 | **no** |
| B | `ATTR_StumbleHitMediumStrongThreshold` | – | `gp_kickerror_balance` (1) | 0,35 | **no** |
| B | `ATTR_StumbleHitMediumThreshold` | – | `gp_kickerror_balance` (1) | 0,27 | **no** |
| B | `ATTR_StumbleHitStrongThreshold` | – | `gp_kickerror_balance` (1) | 0,5 | **no** |
| B | `ATTR_StumbleHitVeryStrongThreshold` | – | `gp_kickerror_balance` (1) | 0,68 | **no** |
| B | `ATTR_TurnIntensityClampForRun` | – | `gp_actor_movement` (2) | [11]; [0] 0,6; [1] 0,65; [2] 0,7; [3] 0,75; [4] 0,8 | **no** |
| B | `ATTR_TurnTimeRatioForDribble` | – | `gp_actor_movement` (2) | [11]; [0] 1,05; [1] 1,03; [2] 1,02; [3] 1,015; [4] 1,01 | **no** |
| B | `ATTR_WalkSpeed` | – | `gp_actor_movement` (2) | 0,1 | **no** |
| B | `ATTR_WeakFootAbilityPassingTbl` | – | `gp_playerattribute_attributes` (2) | [6]; [0] 0,85; [1] 0,85; [2] 0,85; [3] 0,85; [4] 0,9 | **no** |
| B | `ATTR_WeakFootAbilityShootingTbl` | – | `gp_playerattribute_attributes` (2) | [6]; [0] 0,55; [1] 0,55; [2] 0,65; [3] 0,75; [4] 0,85 | **no** |
| B | `ATTR_WeakFootAbilityTbl` | – | `gp_playerattribute_attributes` (2) | [6]; [0] 0,6; [1] 0,6; [2] 0,7; [3] 0,8; [4] 0,9 | **no** |
| B | `AttribDBRuntimeData` | – | `gameplayattribdb` (3) | [15]; [0] -> AttribDBRuntime_gameplayattribdb #346; [1] -> AttribDBRuntime_gameplayattribdb #614; [2] -> At… | **no** |
| B | `AttribDBs` | – | `gameplayattribdbbundle` (1) | [3]; [0] -> ext Fifa/Attribulator/Gameplay/gameplayattribdb; [1] -> ext Fifa/Attribulator/PreMatch/prematch… | **no** |
| B | `AttributeEffectByShotSpeed` | – | `gp_kickshot_finessespecific` (1) | -> FloatCurve #4 | Part 1, Part 2, Appendix A |
| B | `AttributeThresholdForCreateSeperationRun` | – | `gp_positioning_attacking_general` (1) | 0,849 | **no** |
| B | `DRIBBLE_ERROR_LowAttributeHighDifficulty` | – | `gp_kickerror_dribblemissrate` (5) | -> FloatCurve #4 | **no** |
| B | `DRIBBLE_ERROR_LowAttributeLowDifficulty` | – | `gp_kickerror_dribblemissrate` (5) | -> FloatCurve #5 | **no** |
| B | `DRIBBLE_ERROR_PerfectAttributeHighDifficulty` | – | `gp_kickerror_dribblemissrate` (5) | -> FloatCurve #1 | **no** |
| B | `DRIBBLE_ERROR_PerfectAttributeLowDifficulty` | – | `gp_kickerror_dribblemissrate` (5) | -> FloatCurve #8 | **no** |
| B | `DefenderTeamAttributeScalingDuringTimewasting` | – | `gp_playerbehavior_timewasting` (1) | -> FloatCurve #7 | Appendix A |
| B | `DribbleFootStepBranchDelayTimeAttribBase` | – | `gp_actor_movement` (2) | 0,6 | **no** |
| B | `ERROR_SkillMove_Attribute_Random_Range` | – | `gp_kickerror_balltoucheffectskillmoves` (3) | -> FloatCurve #1 | **no** |
| B | `ERROR_SkillMove_Attribute_Range_Remap` | – | `gp_kickerror_balltoucheffectskillmoves` (3) | -> FloatCurve #2 | **no** |
| B | `FANCYSCORE_ScorePassingAttribute` | – | `gp_kickcommon_fancyscore` (1) | -> FloatCurve #7 | **no** |
| B | `FeintAnglePercentVsAttribute` | – | `gp_defense_feints` (1) | -> FloatCurve #2 | Appendix A |
| B | `FeintAngleScalarVsAttribute` | – | `gp_defense_feints` (1) | -> FloatCurve #3 | Part 2, Appendix A |
| B | `GKAvoidClampRateVsAttribute` | – | `gp_kickerror_balltoucheffect` (1) | -> FloatCurve #2 | **no** |
| B | `GK_Customization_Attribute_Additional_Value` | – | `gp_goalkeeper_cpu_difficulty` (1) | -> FloatCurve #1 | Part 2, Appendix A |
| B | `Injury_PlayerAttributesMaximumReductionRate` | – | `gp_player_injury` (2) | 0,7 | Part 2, Appendix A |
| B | `MinTimewastingLevelToApplyAttributeScaling` | – | `gp_playerbehavior_timewasting` (1) | 1,4 | Appendix A |
| B | `OffsideAvoidRunHighAttributeValue` | – | `gp_positioning_attacker_common` (1) | 0,9 | **no** |
| B | `OffsideAvoidRunLowAttributeValue` | – | `gp_positioning_attacker_common` (1) | 0,3 | **no** |
| B | `OffsideAvoidRunMoveBackDistanceForHigherAttributeValue` | – | `gp_positioning_attacker_common` (1) | 2 | **no** |
| B | `OffsideAvoidRunMoveBackDistanceForLowerAttributeValue` | – | `gp_positioning_attacker_common` (1) | 6 | **no** |
| B | `OffsideAvoidRunMoveBackDistanceWithSlowDownForHigherAttributeValue` | – | `gp_positioning_attacker_common` (1) | -2 | **no** |
| B | `OffsideAvoidRunMoveBackDistanceWithSlowDownForLowerAttributeValue` | – | `gp_positioning_attacker_common` (1) | 2 | **no** |
| B | `OffsideAvoidRunPeelingRunStartPossessorAwarenessForHigherAttributeValue` | – | `gp_positioning_attacker_common` (1) | 0,48 | **no** |
| B | `OffsideAvoidRunPeelingRunStartPossessorAwarenessForLowerAttributeValue` | – | `gp_positioning_attacker_common` (1) | 1 | **no** |
| B | `PASSPRECISION_LOB_AttributeToDiffMultiplier` | – | `gp_kickerror_passprecision_kickabout_bucketball` (3) | -> FloatCurve #16 | **no** |
| B | `PASSPRECISION_LOB_DistanceToAttributeEffectOnDiff` | – | `gp_kickerror_passprecision_kickabout_bucketball` (3) | -> FloatCurve #18 | **no** |
| B | `PASSPRECISION_LOB_KickAngleToAttributeEffectOnDiff` | – | `gp_kickerror_passprecision_kickabout_bucketball` (3) | -> FloatCurve #7 | **no** |
| B | `PASS_FanOpennessScalarVsAttribute` | – | `gp_kickpass_passing` (1) | -> FloatCurve #76 | Part 2 |
| B | `PASS_FanScalarVsAttribute` | – | `gp_kickpass_passing` (1) | -> FloatCurve #9 | Part 2, Appendix A |
| B | `PASS_GKAttributeRemap_LongPass` | – | `gp_kickpass_passing` (1) | -> FloatCurve #108 | **no** |
| B | `PASS_GKAttributeRemap_ShortPass` | – | `gp_kickpass_passing` (1) | -> FloatCurve #63 | **no** |
| B | `PASS_PlayerAttributeToHighAttributeRateForPassHeightOld` | – | `gp_kickpass_passing` (1) | -> FloatCurve #20 | **no** |
| B | `PASS_PlayerAttributeToHighAttributeRateForPassHeightSARegularLevel` | – | `gp_kickpass_passing` (1) | -> FloatCurve #40 | **no** |
| B | `PASS_PlayerAttributeToLowToHighAttributeWeight` | – | `gp_kickpass_passing` (1) | -> FloatCurve #52 | **no** |
| B | `PASS_TUNING_PeakHeightForHighestAttribute` | – | `gp_kickpass_tuningtable_clearance` (10) | -> FloatCurve #4 | **no** |
| B | `PASS_TUNING_PeakHeightForLowestAttribute` | – | `gp_kickpass_tuningtable_clearance` (10) | -> FloatCurve #3 | **no** |
| B | `PASS_TravelTimeLob_AttributeBlend` | – | `gp_kickpass_passing` (1) | -> FloatCurve #2 | **no** |
| B | `PerkAttributeIds` | – | `perks_player_airmail` (65) | [5]; [0] PLAYER_ATTRIBUTE_CURVE; [1] PLAYER_ATTRIBUTE_LONG_PASSING; [2] PLAYER_ATTRIBUTE_CROSSING; [3] PLAY… | **no** |
| B | `PerkAttributeValues` | – | `perks_player_airmail` (65) | [5]; [0] 5; [1] 5; [2] 5; [3] 0; [4] 0 | **no** |
| B | `PerkAttributeValuesTierFour` | – | `perks_player_airmail` (65) | [5]; [0] 0; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `PerkAttributeValuesTierOne` | – | `perks_player_airmail` (65) | [5]; [0] 0; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `PerkAttributeValuesTierThree` | – | `perks_player_airmail` (65) | [5]; [0] 0; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `PerkAttributeValuesTierTwo` | – | `perks_player_airmail` (65) | [5]; [0] 0; [1] 0; [2] 0; [3] 0; [4] 0 | **no** |
| B | `PlayerAttribs_GlobalDifficultyScalars_PlayStyleReceivingPass_LevelIcon` | – | `gp_kickerror_trapcontexteffect` (6) | [8]; [0] 0,8; [1] 0,8; [2] 0,8; [3] 0,8; [4] 0,8 | **no** |
| B | `PlayerAttribs_GlobalDifficultyScalars_PlayStyleReceivingPass_LevelRegular` | – | `gp_kickerror_trapcontexteffect` (6) | [8]; [0] 0,9; [1] 0,9; [2] 0,9; [3] 0,9; [4] 0,9 | **no** |
| B | `PlayerAttribs_GlobalDifficultyScalars_PlayStyleTrap_LevelIcon` | – | `gp_kickerror_trapcontexteffect` (6) | [8]; [0] 0,66; [1] 0,66; [2] 0,66; [3] 0,66; [4] 0,66 | **no** |
| B | `PlayerAttribs_GlobalDifficultyScalars_PlayStyleTrap_LevelRegular` | – | `gp_kickerror_trapcontexteffect` (6) | [8]; [0] 0,8; [1] 0,8; [2] 0,8; [3] 0,8; [4] 0,8 | **no** |
| B | `PrefLeftRightClampRateVsAttribute` | – | `gp_kickerror_balltoucheffect` (1) | -> FloatCurve #10 | **no** |
| B | `PressTacticsTightnessForMaxAttrib` | – | `gp_positioning_defending_attributes` (1) | -> FloatCurve #19 | **no** |
| B | `PressTacticsTightnessForMinAttrib` | – | `gp_positioning_defending_attributes` (1) | -> FloatCurve #14 | **no** |
| B | `Ragdoll_ShieldMassBiasAttribFactorMax` | – | `gp_physics_ragdoll` (2) | 0,3 | **no** |
| B | `Ragdoll_ShieldMassBiasAttribFactorMin` | – | `gp_physics_ragdoll` (2) | -0,4 | Part 2 |
| B | `SETPLAY_BALL_AIM_PowerAttributeSpeedMapping` | – | `gp_setplay_ballaim_corner` (3) | -> FloatCurve #4 | **no** |
| B | `SETPLAY_FK_FinesseShotAttributeModifier` | – | `gp_setplay_setplay` (1) | [3]; [0] 2; [1] 50; [2] 3 | Part 2, Appendix A |
| B | `SETPLAY_FK_PowerShotAttributeModifier` | – | `gp_setplay_setplay` (1) | [3]; [0] 4; [1] 50; [2] 3 | Part 2, Appendix A |
| B | `SETPLAY_PK_AI_AttribulatorTuningValuesEnabled` | – | `gp_setplay_setplay` (1) | True | **no** |
| B | `SETPLAY_PK_RunUp_AngleScaleBonusFromAttribute` | – | `gp_setplay_penaltykick` (1) | -> FloatCurve #5 | **no** |
| B | `SETPLAY_PK_RunUp_InsideAngleFromAttribute` | – | `gp_setplay_penaltykick` (1) | -> FloatCurve #7 | **no** |
| B | `SETPLAY_PK_RunUp_OutsideAngleFromAttribute` | – | `gp_setplay_penaltykick` (1) | -> FloatCurve #12 | **no** |
| B | `SETPLAY_SHOT_PowerErrorMappingAttributeBlend` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #3 | **no** |
| B | `SETPLAY_SHOT_PowerErrorMappingHighAttribute` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #6 | **no** |
| B | `SETPLAY_SHOT_PowerErrorMappingLowAttribute` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #9 | **no** |
| B | `SETPLAY_SHOT_RandAimErrorMagnitudeMappingAttributeBlend` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #2 | **no** |
| B | `SETPLAY_SHOT_RandAimErrorMagnitudeMappingHighAttribute` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #10 | **no** |
| B | `SETPLAY_SHOT_RandAimErrorMagnitudeMappingLowAttribute` | – | `gp_setplayshot_pk` (3) | -> FloatCurve #4 | **no** |
| B | `SHOT_ErrorScalarLevelVsAttribute` | – | `gp_kickshot_shooting` (10) | -> FloatCurve #17 | Part 1, Part 2, Appendix A |
| B | `StumbleDribble_AttributeGate_Enabled_Override` | – | `gp_actor_movement` (2) | -1 | **no** |
| B | `StumbleDribble_Deflection_AttributeBlend_Override` | – | `gp_actor_movement` (2) | 0,99 | **no** |
| B | `StumbleDribble_Deflection_ZoneA_MaxByAttribute_Degrees` | – | `gp_actor_movement` (2) | -> FloatCurve #3 | **no** |
| B | `StumbleDribble_Deflection_ZoneB_MaxByAttribute_Multiplier` | – | `gp_actor_movement` (2) | -> FloatCurve #2 | **no** |
| B | `StumbleDribble_Deflection_ZoneC_MaxByAttribute_Multiplier` | – | `gp_actor_movement` (2) | -> FloatCurve #8 | **no** |
| B | `Tackle_FromBehindvsPlayerAttribute` | – | `gp_defense_tackling` (2) | -> FloatCurve #1 | **no** |
| B | `TeamPressTightnessForMaxAttrib` | – | `gp_positioning_defending_attributes` (1) | -> FloatCurve #45 | **no** |
| B | `TeamPressTightnessForMinAttrib` | – | `gp_positioning_defending_attributes` (1) | -> FloatCurve #37 | **no** |
| B | `TimewastingModifyAttributesEnabled` | – | `gp_playerbehavior_timewasting` (1) | True | Part 2, Appendix A |
| B | `TimewastingTeamAttributeScalingDuringTimewasting` | – | `gp_playerbehavior_timewasting` (1) | -> FloatCurve #8 | Appendix A |
| B | `VOLTA_DRIBBLE_ATTRIBUTE_RESCALE_RANGE` | – | `gp_volta_scoringsystem` (1) | [2]; [0] 0,6; [1] 1 | **no** |
| B | `checkOtherDefenderTaskForFormPosAdjustAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,989 | **no** |
| B | `chipShotDecisionAttributeScoreDinkType` | – | `gp_cpuai_shotdecision` (1) | -> FloatCurve #33 | **no** |
| B | `chipShotDecisionAttributeScoreLongDrivenType` | – | `gp_cpuai_shotdecision` (1) | -> FloatCurve #22 | **no** |
| B | `chipShotDecisionAttributeScoreOverGkType` | – | `gp_cpuai_shotdecision` (1) | -> FloatCurve #24 | **no** |
| B | `dribbleUpdateFrequencyMinCapByAttribute` | – | `gp_cpuai_dribbledecision` (1) | -> FloatCurve #4 | **no** |
| B | `dribblerMaintainMomentumTimeWithoutPadForAttribute` | – | `gp_playerbehavior_dribblerreaction` (1) | -> FloatCurve #2 | **no** |
| B | `fbAlwaysMarkWingerAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,95 | Part 2 |
| B | `gp_contextbaseattribmodifier_gkcomesforcrosses` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gkcomes… | **no** |
| B | `gp_contextbaseattribmodifier_gkfarreach` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gkfarre… | **no** |
| B | `gp_contextbaseattribmodifier_gklongthrower` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gklongt… | **no** |
| B | `gp_contextbaseattribmodifier_gkquickreflexes` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gkquick… | **no** |
| B | `gp_contextbaseattribmodifier_gkrushesoutofgoal` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gkrushe… | **no** |
| B | `gp_contextbaseattribmodifier_gksavewithfoot` | – | `gameplayattribdb` (1) | -> ext Fifa/Attribulator/Gameplay/groups/gp_contextbaseattribmodifiers/gp_contextbaseattribmodifier_gksavew… | Appendix A |
| B | `lazyRunTrackerAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,5 | Part 2 |
| B | `neverCheckDfIsFreeToPassRunnerAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,7 | **no** |
| B | `pm_attributeboosts_attacker` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_attacker_runtime | **no** |
| B | `pm_attributeboosts_attackingmidfielder` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_midfielder_runtime | **no** |
| B | `pm_attributeboosts_centerback` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_defender_runtime | **no** |
| B | `pm_attributeboosts_centralmidfielder` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_midfielder_runtime | **no** |
| B | `pm_attributeboosts_defender` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_defender_runtime | **no** |
| B | `pm_attributeboosts_defendingmidfielder` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_defender_runtime | **no** |
| B | `pm_attributeboosts_forward` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_attacker_runtime | **no** |
| B | `pm_attributeboosts_fullback` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_defender_runtime | **no** |
| B | `pm_attributeboosts_goalie` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_goalie_runtime | **no** |
| B | `pm_attributeboosts_midfielder` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_midfielder_runtime | **no** |
| B | `pm_attributeboosts_overrides` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_overrides_runtime | **no** |
| B | `pm_attributeboosts_player` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_player_runtime | **no** |
| B | `pm_attributeboosts_sidemidfielder` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_midfielder_runtime | **no** |
| B | `pm_attributeboosts_winger` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_attributeboosts/pm_attributeboosts_attacker_runtime | **no** |
| B | `pm_playerattribute_attributes` | – | `prematchattribdb` (1) | -> ext Fifa/Attribulator/PreMatch/groups/pm_playerattribute/pm_playerattribute_attributes_runtime | **no** |
| B | `readingTimeWeightByAttribute` | – | `gp_playerbehavior_readingtrajectory` (1) | -> FloatCurve #1 | Part 2 |
| B | `smartAttackerFutureProjAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,989 | **no** |
| B | `trackRunWhenMarkedWellAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,88 | Part 2 |
| B | `wingerAlwaysMarkFbAttributeThreshold` | – | `gp_positioning_defending_attributes` (1) | 0,55 | **no** |

## Confidence and gaps

- Field names and first values are `[GAME]` (game-data dumps, which are not copied into this collection).
- Many fields are AI-only positioning or CPU decision fields; they matter only for AI fill-ins.
- "Named in" reflects the master doc as of 2026-11-02 and is not updated when new topic files explain a field.
