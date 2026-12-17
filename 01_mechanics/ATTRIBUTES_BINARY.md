---
id: attributes-binary-exe
title: "FC 27 player attributes: what the game executable shows"
scope: fc27-clubs-11v11-competitive
topics: [attributes, game-binary, playstyle-ids, code-names, methodology]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  Static analysis of FC27.exe (TU 1.1.0): attribute ID tables, PlayStyle enums and ID-to-code-name
  mapping, what can and cannot be read from the binary, and a coverage audit of attribute fields.
  Evidence files E1-E13 it cites stayed in the working folder and are not part of this collection.
related: [attributes, playstyles, attribute-input-fields-audit]
ingested_from: "WR/rea/ATTRIBUTES_BINARY.md"
label_scheme: legacy (In data / Inferred / Community / In game / Not found); see _meta/GLOSSARY.md
---

# FC 27 player attributes: what the game executable shows

Static analysis of `FC27.exe`, Steam build 27.0.9287213 (TU 1.1.0), on 2026-11-01. I read a copy only. The game was never launched and nothing ran against it.

Labels:

- **Verified in code**: shown by decompiled game code.
- **In data**: read directly from the bytes of the exe, or of a data file named in the claim.
- **Inferred**: a conclusion from evidence, with the reasoning given.
- **Unknown**: not established; the reason is given.

Evidence files are in [`evidence/`](evidence/). They are cited as **E1–E13**. Section 11 checks inputs from other sessions against the exe. Section 12 lists attribute-related game-data fields that the research notes don't yet name.

---

## 1. Bottom line

1. **No attribute can be verified in code.** Every executable section of the exe is ciphertext (section 2). The import and export names point to EA's online activation (OOA) wrapper and Denuvo Anti-Tamper. So the code can only be read after the running game decrypts it (Inferred, section 2 P8). The rules for this work forbid decrypting it, unpacking it, or reading the running game's memory, so none of that was attempted. **Result: 0 of 34 attributes are "Verified in code".** Each of the 34 sections below is marked **Unknown** for code, for this reason.
2. **What the exe's readable data does show (In data):**
   - Three separate tables list the 34 attributes in the same order. That confirms the attribute ID order (0 Acceleration … 33 GK Positioning) from the game binary itself. The internal name for Curve is **`Swerve`**.
   - The PlayStyle code-name list (`TieredTraits`). Joined by position to the squad DB's `playstyle_attribute_requirement` table, it gives a **PlayStyle ID → code name** mapping. `ATTRIBUTES.md` §13 said this mapping was missing. The join is **Inferred**, but all 36 rows fit (section 4).
   - A second PlayStyle name table lists the same PlayStyles, in the same order, under their newer names (`DEFENDING_BLOCK`, `BALL_CONTROL_RAPID`, `PHYSICAL_QUICK_STEP`, `GOAL_KEEPER_FOOTWORK` …). So the ID → PlayStyle labels come from the exe itself, without localisation (section 4, **E10**).
   - The PlayStyle tier enum `TraitTierLevel` is **`NONE, REGULAR, ICON`**. So PlayStyle+ is "ICON" in the exe too.
   - The attribulator field names (`PASSSHOT_CONTEXTEFFECT_*_Attribute_ReduceRate`, `ATTR_SprintSpeed`, `GK_Diving_CoverageModifier_PointGraph`, …) are present as plain strings. **Nothing readable points to them.** Only the encrypted code uses them, so they can't be linked to any formula (**E8**).
3. **Contradictions with `research/ATTRIBUTES.md`: none found.** The code can neither confirm nor contradict it. The readable exe data agrees with it everywhere it overlaps, and adds the PlayStyle ID mapping (section 7).

What this means for the user's "100 % sure" goal: with the binary encrypted and runtime analysis ruled out, static analysis can't go past what `ATTRIBUTES.md` already labels **In data**. Two things in `ATTRIBUTES.md` therefore stay unproven from code:

- which attribute feeds an unnamed curve, e.g. the shot `Attribute_ReduceRate`;
- how the curves combine.

Section 8 lists the ways forward that don't break the rules.

---

## 2. Why the code can't be read

| # | Observation | Evidence | Label |
|---|---|---|---|
| P1 | Target: 544,718,744 bytes, SHA-256 `A5A0147D…8166`, ProductVersion 27.0.9287213.0. | E1 | In data |
| P2 | All executable sections are at **8.0000 bits/byte**, measured over every byte: `.reloc` (146 MB), `.debug` (10 MB), `.tls` (9.7 MB), `.ecode` (301 MB). For comparison, the plaintext `.text` of `dbdata.dll` from the same folder is 6.32 (sampled). The only executable section with low entropy is `.ooa` (2 KB), which holds the entry point. REA `inspect_byte_entropy` agrees: high-entropy runs cover file offsets 0–157 MB and 235–537 MB. | E2, E9 | In data |
| P3 | The section names don't match their contents. `.reloc` holds code, the resource directory is in `.sbss`, the exception table is in `.sdata`, and there is no base-relocation directory. The entry point is in `.ooa`. | E2 | In data |
| P4 | The only static import is `Core/Activation64.dll`, ordinals 100 and 101. Together with the `.ooa` entry section, this name points to EA's online activation (OOA) wrapper; that reading is Inferred from the names. Exports include `GetDenuvoTicketLocation` and `GetDenuvoTimeTicketRequest`. The export directory names the module `FIFAGame.Main_Win64_retail_gprot_prot.exe`. | E3 | In data |
| P5 | `.pdata` is readable and lists 654,166 functions with valid, sorted ranges in `.reloc`, `.debug` and `.ecode`. The bytes at those addresses are **not** x64 code: | E4 | In data |
| | • the first byte is spread evenly (about 1/256 per value); | | |
| | • only 2.8 % look like a prologue (random bytes give about 2.7 % with these patterns); | | |
| | • 0 of 9 unwind PUSH_NONVOL records match the bytes. | | |
| | The plaintext control DLL from the same install scores 66.3 % prologues and 5 of 5 unwind matches. | | |
| P6 | `FC27_Trial.exe` and `FC27_Showcase.exe` have the same layout and are also ciphertext. There is no readable copy of the code in the install folder. | E2, E4 | In data |
| P7 | The plaintext sections are `.data` (40 MB, entropy 6.1), `.rdata`, `.rsrc`, `.text1`, `.xcode`, `.xdata` and `.trace`. All are non-executable. Some data sections (`.link`, `.didata`, `.tls$`, `.code`) are also at 8.0. | E2 | In data |
| P8 | **Conclusion:** the game code, gameplay included, is shipped encrypted and decrypted at run time. | P2–P6 | Inferred (the entropy, prologue and unwind tests all agree; the imports and exports name the DRM) |

**Why no Ghidra import was run.** Ghidra would only disassemble the ciphertext from P5: 654k junk functions from a 544 MB import that takes hours. That can't change P8. REA's offline PE readers cap input at 512 MiB; `inspect_pe_imports` rejected the file with "max_file_bytes … <= 536870912". So the PE tables were read with the small read-only Python scripts in `evidence/scripts/`. Section 9 explains how to run the Ghidra import anyway.

---

## 3. What the readable exe data contains

### 3.1 Attribute ID tables (In data)

Three tables in `.data` list the same 34 names in the same order (**E5**):

| Table | VA | Format |
|---|---|---|
| A | `0x1496c5950` | 34 × `char*`, CamelCase (`Acceleration`, `SprintSpeed`, …, `Swerve`, `Penalties`, `GKDiving` … `GKPositioning`) |
| B | `0x149df8010` | 34 × `char*`, UPPER_SNAKE (`ACCELERATION` … `CURVE` … `GK_POSITIONING`). Preceded by pass/shot error-reason and event enums. |
| C | `0x149dfbab0` | 34 × {32-bit name hash, `char*`}. The same layout as the script-binding enums `TieredTraits` and `TraitTierLevel`. |

- The order matches the SDK enum `PlayerAttribute` and the squad-DB attribute IDs. Cross-check: `attributeprefpositionformula` gives GK (position 0) attribute 7 = 11 %, 29 = 21 %, 31 = 5 %. That is Reactions, GKDiving and GKKicking in table A, as `ATTRIBUTES.md` §3 says.
- No readable structure points to tables A, B or C (**E8**). Only the encrypted code references them, so *which* code reads attributes stays **Unknown**.

### 3.2 PlayStyle enums (In data)

- **`TieredTraits`**, name array at `0x149da90d0`: `INVALID`, then 46 names. The first 36 are the PlayStyles, from `FINISHING_FINESSE_SHOT` to `GOAL_KEEPER_DEFLECTOR`. Then come `CPUAI_*` and `CAREER_*` traits. A second copy with name hashes sits at `0x1496e63e0`, right after the string "TieredTraits" (**E6b**).
- **`TraitTierLevel`** at `0x1496e6920`: `NONE`, `REGULAR`, `ICON`, right after the string "TraitTierLevel". A debug-text table at `0x149dac5b8` has `-------`, `REGULAR`, `ICON` (**E6b**).
- **Second PlayStyle name table** at `0x149dae560` (**E10**). It has no type-name string next to it, so its enum name is unknown. Layout:
  - `INVALID`, then 47 names;
  - the first 36 are the PlayStyles in `TieredTraits` order, under newer names: `SCORING_FINESSE_SHOT` … `SCORING_DEAD_BALL` … `SCORING_TRAILBLAZING`, `PASSING_INCISIVE_PASS`, `PASSING_PNGED_PASS` (sic), `DEFENDING_BLOCK`, `BALL_CONTROL_RAPID`, `PHYSICAL_QUICK_STEP`, `PHYSICAL_LONG_THROW`, `GOAL_KEEPER_FAR_THROW`, `GOAL_KEEPER_FOOTWORK`, `GOAL_KEEPER_CROSS_CLAIMER`, `GOAL_KEEPER_RUSH_OUT` …;
  - then the same `CPUAI_*` / `CAREER_*` entries as `TieredTraits`, plus one extra, `CAREER_RESERVE_2`.

  Nothing readable points to the table.
- **PhysicalTackle PlayStyle table** at `0x149c7beb0` (**E10**): `None`, then `jockey`/`jockey_plus`, `intercept`, `anticipate`, `slidetackle`, `aerialdef`, `firsttouch`, `pressproven`, `bruiser`, `enforcer`, each followed by its `_plus`. The upper-case `PHYSICALTACKLE_PLAYSTYLES_*` strings also exist (**E11**). Only the encrypted code uses them.
- **Unreferenced PlayStyle tag names** (**E10**):
  - lowercase `aerialmaster`, `powerheader`, `trapmaster`, `brickwall`, `slidetackler`, `intercepter`, `tacklevision`, `tikitaka`, `rushout`, `farreachsave`, `farthrow`, `crossclaimer`, `deflector`;
  - CamelCase `AerialDefense`, `PrecisionHeader`, `TrapMaster`, `BrickWall`, `SlideTackler` and others.

  They sit in a `.data` string pool among animation tags (`neuer`, `neymar`, `haaland`, `turnstyle1`, `fromground_*`). No readable pointer refers to them. The order of a string pool carries no meaning, so these strings tie no legacy name to an ID.

### 3.3 Other readable items related to attributes (In data; what uses them is Unknown)

All of these are in **E7**:

- **365 attribulator type names**, e.g.:
  - `AttribSchema_gp_kickerror_passshotcontexteffect`;
  - `AttribSchema_gp_playerattribute_attributes`;
  - `AttribSchema_gp_contextbaseattribmodifier_gksavewithfoot`;
  - `AttribGroupRuntime_gp_kickerror`.

  These are the EBX types that `ATTRIBUTES.md` reads.
- **Attribulator field-name strings**, e.g.:
  - `PASSSHOT_CONTEXTEFFECT_Attribute_ReduceRate`, `..._Vision_Attribute_ReduceRate`, `..._Pressure_ScoreMaxDistVsComposure`, `..._DifficultyScalarPlayStyle`;
  - `ATTR_SprintSpeed`, `GK_Diving_CoverageModifier_PointGraph`;
  - `AerialMaster_HeightBoost`, `PASS_ForceSwerve_SwerveAbilityPlayStyleBonusPassIntoSpace`.

  No readable structure points to them (**E8**). I didn't compare the full field list with the EBX dump. The one field I checked, `Vision_Attribute_ReduceRate`, is in the EBX `gp_kickerror_passshotcontexteffect*` assets.
- **24 Juego script functions** on this topic, e.g.:
  - `lxGetPlayerAttribute`, `lxGetPassShotInfo`, `lxWasLastPassShotEffort`;
  - `lxSetPassShotErrorPressureOverrideValues`, `lxEnablePassShotErrorPressureOverride`;
  - `lxClampShotPower`, `lxResetShotPowerClamp`.

  Scripts can read attributes and override shot-error pressure, but the implementations are encrypted.
- **Shot-flag names:** `ShotFlagType_TraitTrailblazing`, `ShotFlagType_TraitIconTrailblazing`.

---

## 4. PlayStyle ID → code name (Inferred, strong)

I joined each squad-DB `playstyle_attribute_requirement.playstyleid` to the k-th `TieredTraits` name after `INVALID` (**E6**).

**Why this is Inferred, not In data:** the array stores names only, without numeric values. The join is by position.

**Why it's strong:** every one of the 36 rows lists unlock attributes that fit the code name. Examples:

- 3 `FINISHING_FK_SPECIALIST` needs FK Accuracy;
- 4 `FINISHING_PRECISION_HEADER` needs Heading Accuracy and Jumping;
- 9 `PASSING_BULLET_PASSES` needs Long and Short Passing;
- 12 `PASSING_WHIPPED_CROSSES` needs Crossing;
- 16 `DEFENDING_INTERCEPTER` needs Interceptions;
- 18 `DEFENDING_SLIDE_TACKLER` needs Sliding Tackle;
- 19 `DEFENDING_AERIAL_DEFENSE` needs Jumping and Heading;
- 21 `BALL_CONTROL_SPEED_DRIBBLER` needs Acceleration, Sprint Speed and Dribbling;
- 30–35, the GK PlayStyles, need GK attributes.

**Second exe table (E10).** The same positions in the second PlayStyle name table give the newer names in the third column. Two separate tables in the exe list the PlayStyles in the same order. Both are matched to IDs by position, so this is still **Inferred**, but it no longer depends on localisation. Its names agree with the PlayStyle labels in the other session's data sweep, e.g. 15 Block, 21 Rapid, 25 Quick Step, 27 Long Throw, 31 Footwork. ID 7 is `TRAILBLAZING` in both tables. The exe has no string containing "Gamechanger" (**E11**).

| ID | `TieredTraits` code name | Second table name | Unlock requirements (DB, In data) |
|---|---|---|---|
| 0 | FINISHING_FINESSE_SHOT | SCORING_FINESSE_SHOT | Vision 80, Finishing 75, Curve 80 |
| 1 | FINISHING_CHIP_SHOT | SCORING_CHIP_SHOT | Reactions 75, Composure 80, Ball Control 80 |
| 2 | FINISHING_POWER_SHOT | SCORING_POWER_SHOT | Finishing 80, Shot Power 75, Long Shots 80 |
| 3 | FINISHING_FK_SPECIALIST | SCORING_DEAD_BALL | Crossing 80, FK Accuracy 75, Shot Power 80 |
| 4 | FINISHING_PRECISION_HEADER | SCORING_PRECISION_HEADER | Jumping 80, Aggression 80, Heading 75 |
| 5 | FINISHING_ACROBATIC | SCORING_ACROBATIC | Agility 80, Reactions 80, Volleys 75 |
| 6 | FINISHING_LOW_DRIVEN_SHOT | SCORING_LOW_DRIVEN_SHOT | Composure 80, Finishing 75, Shot Power 80 |
| 7 | FINISHING_TRAILBLAZING | SCORING_TRAILBLAZING | Composure 80, Finishing 75, Curve 80 |
| 8 | PASSING_PASS_INTO_SPACE | PASSING_INCISIVE_PASS | Vision 75, Long Passing 80, Curve 80 |
| 9 | PASSING_BULLET_PASSES | PASSING_PNGED_PASS (sic) | Long Passing 85, Short Passing 80 |
| 10 | PASSING_LOB_PASS_MASTER | PASSING_LONG_BALL_PASS | Vision 85, Long Passing 80 |
| 11 | PASSING_TIKI_TAKA_MASTER | PASSING_TIKI_TAKA | Reactions 80, Ball Control 80, Short Passing 75 |
| 12 | PASSING_WHIPPED_CROSSES | PASSING_WHIPPED_PASS | Crossing 80, Long Passing 75 |
| 13 | PASSING_INVENTIVE | PASSING_INVENTIVE | Composure 80, Long Passing 75, Curve 80 |
| 14 | DEFENDING_FAST_JOCKEY | DEFENDING_JOCKEY | Agility 75, Def. Awareness 80, Standing Tackle 80 |
| 15 | DEFENDING_BRICK_WALL | DEFENDING_BLOCK | Agility 80, Strength 75, Reactions 80 |
| 16 | DEFENDING_INTERCEPTER | DEFENDING_INTERCEPT | Aggression 80, Interceptions 80 |
| 17 | DEFENDING_TACKLE_VISION | DEFENDING_ANTICIPATE | Balance 80, Def. Awareness 75, Standing Tackle 80 |
| 18 | DEFENDING_SLIDE_TACKLER | DEFENDING_SLIDE_TACKLE | Aggression 80, Sliding Tackle 75 |
| 19 | DEFENDING_AERIAL_DEFENSE | DEFENDING_AERIAL_DEFENSE | Jumping 75, Heading 75 |
| 20 | BALL_CONTROL_TECHNICAL_DRIBBLER | BALL_CONTROL_TECHNICAL | Balance 80, Ball Control 75, Dribbling 80 |
| 21 | BALL_CONTROL_SPEED_DRIBBLER | BALL_CONTROL_RAPID | Acceleration 75, Sprint Speed 80, Dribbling 80 |
| 22 | BALL_CONTROL_TRAP_MASTER | BALL_CONTROL_FIRST_TOUCH | Composure 80, Ball Control 75 |
| 23 | BALL_CONTROL_TRICKSTER | BALL_CONTROL_TRICKSTER | Acceleration 80, Agility 75, Dribbling 80 |
| 24 | BALL_CONTROL_POSSESSION_HOLDER | BALL_CONTROL_PRESS_PROVEN | Strength 75, Composure 80, Ball Control 80 |
| 25 | PHYSICAL_EXPLOSIVE_SPRINT_BOOST | PHYSICAL_QUICK_STEP | Acceleration 75, Sprint Speed 80, Stamina 80 |
| 26 | PHYSICAL_RELENTLESS | PHYSICAL_RELENTLESS | Agility 80, Stamina 80 |
| 27 | PHYSICAL_THROW_IN_SPECIALIST | PHYSICAL_LONG_THROW | Strength 80, Vision 75 |
| 28 | PHYSICAL_BRUISER | PHYSICAL_BRUISER | Strength 75, Aggression 80, Def. Awareness 80 |
| 29 | PHYSICAL_ENFORCER | PHYSICAL_ENFORCER | Balance 80, Strength 75, Ball Control 80 |
| 30 | GOAL_KEEPER_LONG_THROWER | GOAL_KEEPER_FAR_THROW | Vision 75, Long Passing 75, GK Kicking 80 |
| 31 | GOAL_KEEPER_SAVE_WITH_FOOT | GOAL_KEEPER_FOOTWORK | Agility 80, Balance 80, GK Reflexes 75 |
| 32 | GOAL_KEEPER_COMES_FOR_CROSSES | GOAL_KEEPER_CROSS_CLAIMER | Jumping 80, Strength 80, GK Positioning 75 |
| 33 | GOAL_KEEPER_RUSHES_OUT_OF_GOAL | GOAL_KEEPER_RUSH_OUT | Acceleration 80, Agility 75, Aggression 80 |
| 34 | GOAL_KEEPER_FAR_REACH | GOAL_KEEPER_FAR_REACH | Agility 80, Reactions 80, GK Diving 75 |
| 35 | GOAL_KEEPER_DEFLECTOR | GOAL_KEEPER_DEFLECTOR | Strength 75, GK Diving 80, GK Reflexes 75 |

**How PlayStyles change what an attribute does:**

- **In code:** Unknown. The code is encrypted.
- **In data:** the PlayStyle tier scalars in `ATTRIBUTES.md` §10–§11 are EBX data. This work did not re-verify them.

---

## 5. Per-attribute sections

**Common to all 34 sections.** These are **Unknown**, reason **R1**: every function body in the exe is encrypted (section 2, E2–E4). No reader, formula or effect can be decompiled, and no readable structure points to the attribute tables or the attribulator field names (E8).

- **Code that reads it**
- **Formula / curve / clamps / interactions in code**
- **What it finally drives, in code**
- **How PlayStyles change it, in code**

So each section below lists only what *is* established:

- the exe's names for the attribute (**In data**, E5);
- where `ATTRIBUTES.md` has the data-side evidence (**In data** there; I did not re-check it);
- which PlayStyles need the attribute to unlock (requirement **In data** from the squad DB; PlayStyle names **Inferred**, section 4).

### 0 · Acceleration
- Exe names: `Acceleration` / `ACCELERATION` (A, B, C index 0). **In data.**
- Data side: `ATTRIBUTES.md` §4 (`ATTR_SprintAcceleration`, `ATTR_SprintAccelerationTblMinMax`) and §13 AcceleRATE.
- Unlock requirement for: 21 SPEED_DRIBBLER ≥75, 23 TRICKSTER ≥80, 25 EXPLOSIVE_SPRINT_BOOST ≥75, 33 GK_RUSHES_OUT_OF_GOAL ≥80.
- Code: **Unknown (R1).**

### 1 · Sprint Speed
- Exe names: `SprintSpeed` / `SPRINT_SPEED` (1). **In data.**
- The exe also has the field-name strings `ATTR_SprintSpeed`, `ATTR_SprintSpeedTblMinMax`, `ATTR_SprintSpeedTblMinMaxFaster`, `ATTR_SprintSpeedFatiguedTblMinMax` and `ATTR_SprintSpeedShortTermFatigueReduction` (E7, E8). `...Faster` and `...Fatigued...` are field names; what they do is **Unknown**.
- Data side: `ATTRIBUTES.md` §4.
- Unlock requirement for: 21 SPEED_DRIBBLER ≥80, 25 EXPLOSIVE_SPRINT_BOOST ≥80.
- Code: **Unknown (R1).**

### 2 · Agility
- Exe names: `Agility` / `AGILITY` (2). **In data.**
- Data side: `ATTRIBUTES.md` §6, §13.
- Unlock requirement for: 5 ACROBATIC ≥80, 14 FAST_JOCKEY ≥75, 15 BRICK_WALL ≥80, 23 TRICKSTER ≥75, 26 RELENTLESS ≥80, 31 GK_SAVE_WITH_FOOT ≥80, 33 GK_RUSHES_OUT ≥75, 34 GK_FAR_REACH ≥80.
- Code: **Unknown (R1).**

### 3 · Balance
- Exe names: `Balance` / `BALANCE` (3). **In data.**
- Data side: `ATTRIBUTES.md` §6 (`ATTR_BalanceRecoveryRate`, `PASSSHOT_CONTEXTEFFECT_Balance_Attribute_ReduceRate`). That field name is in the exe as a plain string, but nothing readable points to it.
- Unlock requirement for: 17 TACKLE_VISION ≥80, 20 TECHNICAL_DRIBBLER ≥80, 29 ENFORCER ≥80, 31 GK_SAVE_WITH_FOOT ≥80.
- Code: **Unknown (R1).**

### 4 · Jumping
- Exe names: `Jumping` / `JUMPING` (4). **In data.**
- Data side: `ATTRIBUTES.md` §9 (base effect Not visible; `AerialMaster_HeightBoost` is a field-name string in the exe).
- Unlock requirement for: 4 PRECISION_HEADER ≥80, 19 AERIAL_DEFENSE ≥75, 32 GK_COMES_FOR_CROSSES ≥80.
- Code: **Unknown (R1).**

### 5 · Stamina
- Exe names: `Stamina` / `STAMINA` (5). **In data.**
- Data side: `ATTRIBUTES.md` §9, §13.
- Unlock requirement for: 25 EXPLOSIVE_SPRINT_BOOST ≥80, 26 RELENTLESS ≥80.
- Code: **Unknown (R1).** That includes what `DisableFatigueOnControlledPlayer` disables.

### 6 · Strength
- Exe names: `Strength` / `STRENGTH` (6). **In data.**
- Data side: `ATTRIBUTES.md` §9.
- Unlock requirement for: 15 BRICK_WALL ≥75, 24 POSSESSION_HOLDER ≥75, 27 THROW_IN_SPECIALIST ≥80, 28 BRUISER ≥75, 29 ENFORCER ≥75, 32 GK_COMES_FOR_CROSSES ≥80, 35 GK_DEFLECTOR ≥75.
- Code: **Unknown (R1).**

### 7 · Reactions
- Exe names: `Reactions` / `REACTIONS` (7). **In data.**
- Data side: `ATTRIBUTES.md` §6, §12.6 (`ATTR_ReactionTimeRate`, `REACTION_*`).
- Unlock requirement for: 1 CHIP_SHOT ≥75, 5 ACROBATIC ≥80, 11 TIKI_TAKA ≥80, 15 BRICK_WALL ≥80, 34 GK_FAR_REACH ≥80.
- Code: **Unknown (R1).**

### 8 · Aggression
- Exe names: `Aggression` / `AGGRESSION` (8). **In data.**
- Data side: `ATTRIBUTES.md` §9 (Not visible).
- Unlock requirement for: 4 PRECISION_HEADER ≥80, 16 INTERCEPTER ≥80, 18 SLIDE_TACKLER ≥80, 28 BRUISER ≥80, 33 GK_RUSHES_OUT ≥80.
- Code: **Unknown (R1).**

### 9 · Composure
- Exe names: `Composure` / `COMPOSURE` (9). **In data.**
- The field-name string `PASSSHOT_CONTEXTEFFECT_Pressure_ScoreMaxDistVsComposure` is in the exe (E7). Nothing readable points to it (E8).
- Data side: `ATTRIBUTES.md` §6, §12.2.
- Unlock requirement for: 1 CHIP_SHOT ≥80, 6 LOW_DRIVEN_SHOT ≥80, 7 TRAILBLAZING ≥80, 13 INVENTIVE ≥80, 22 TRAP_MASTER ≥80, 24 POSSESSION_HOLDER ≥80.
- Code: **Unknown (R1).**

### 10 · Interceptions
- Exe names: `interceptions` (lowercase in table A) / `INTERCEPTIONS` (10). **In data.**
- Data side: `ATTRIBUTES.md` §8 (curve fields not named after the attribute).
- Unlock requirement for: 16 INTERCEPTER ≥80.
- Code: **Unknown (R1).**

### 11 · Positioning (attacking)
- Exe names: `Positioning` / `POSITIONING` (11). **In data.**
- Data side: `ATTRIBUTES.md` §5, §12.6 (`gp_positioning_attacking_attributes`; which attribute it uses is inferred there).
- Unlock requirement for: none.
- Code: **Unknown (R1).**

### 12 · Vision
- Exe names: `Vision` / `VISION` (12). **In data.**
- The field-name string `PASSSHOT_CONTEXTEFFECT_Vision_Attribute_ReduceRate` is in the exe. The EBX dump sets it in the base and Authentic `gp_kickerror_passshotcontexteffect*` assets: passes, crosses, headers and shots, e.g. `...lob`, `...groundpass`, `...shotdriven`. No research md file mentions it yet. Its values weren't read here, and its effect in code is **Unknown**. It's a lead for the data-side report.
- Data side: `ATTRIBUTES.md` §7.
- Unlock requirement for: 0 FINESSE_SHOT ≥80, 8 PASS_INTO_SPACE ≥75, 10 LOB_PASS_MASTER ≥85, 27 THROW_IN_SPECIALIST ≥75, 30 GK_LONG_THROWER ≥75.
- Code: **Unknown (R1).**

### 13 · Ball Control
- Exe names: `BallControl` / `BALL_CONTROL` (13). **In data.**
- Data side: `ATTRIBUTES.md` §6.
- Unlock requirement for: 1 CHIP_SHOT ≥80, 11 TIKI_TAKA ≥80, 20 TECHNICAL_DRIBBLER ≥75, 22 TRAP_MASTER ≥75, 24 POSSESSION_HOLDER ≥80, 29 ENFORCER ≥80.
- Code: **Unknown (R1).**

### 14 · Crossing
- Exe names: `Crossing` / `CROSSING` (14). **In data.**
- Data side: `ATTRIBUTES.md` §7 (Not visible).
- Unlock requirement for: 3 FK_SPECIALIST ≥80, 12 WHIPPED_CROSSES ≥80.
- Code: **Unknown (R1).**

### 15 · Dribbling
- Exe names: `Dribbling` / `DRIBBLING` (15). **In data.**
- Data side: `ATTRIBUTES.md` §6.
- Unlock requirement for: 20 TECHNICAL_DRIBBLER ≥80, 21 SPEED_DRIBBLER ≥80, 23 TRICKSTER ≥80.
- Code: **Unknown (R1).**

### 16 · Finishing
- Exe names: `Finishing` / `FINISHING` (16). **In data.**
- Data side: `ATTRIBUTES.md` §5, §12. Which attribute feeds the shot `*_Attribute_ReduceRate` curves stays **Unknown**: the field names say only "Attribute", and the code that picks one is encrypted.
- Unlock requirement for: 0 FINESSE_SHOT ≥75, 2 POWER_SHOT ≥80, 6 LOW_DRIVEN_SHOT ≥75, 7 TRAILBLAZING ≥75.
- Code: **Unknown (R1).**

### 17 · FK Accuracy
- Exe names: `FreeKickAccuracy` / `FREE_KICK_ACCURACY` (17). **In data.**
- Data side: `ATTRIBUTES.md` §7 (accuracy mapping not found).
- Unlock requirement for: 3 FK_SPECIALIST ≥75.
- Code: **Unknown (R1).**

### 18 · Heading Accuracy
- Exe names: `HeadingAccuracy` / `HEADING_ACCURACY` (18). **In data.**
- Data side: `ATTRIBUTES.md` §8.
- Unlock requirement for: 4 PRECISION_HEADER ≥75, 19 AERIAL_DEFENSE ≥75.
- Code: **Unknown (R1).**

### 19 · Long Passing
- Exe names: `LongPassing` / `LONG_PASSING` (19). **In data.**
- Data side: `ATTRIBUTES.md` §7.
- Unlock requirement for: 8 PASS_INTO_SPACE ≥80, 9 BULLET_PASSES ≥85, 10 LOB_PASS_MASTER ≥80, 12 WHIPPED_CROSSES ≥75, 13 INVENTIVE ≥75, 30 GK_LONG_THROWER ≥75.
- Code: **Unknown (R1).**

### 20 · Short Passing
- Exe names: `ShortPassing` / `SHORT_PASSING` (20). **In data.**
- The field-name strings `PASS_SpeedReduceRateByAttr` and `PASS_TravelTimeReduceRateByAttr` are in the exe.
- Data side: `ATTRIBUTES.md` §7.
- Unlock requirement for: 9 BULLET_PASSES ≥80, 11 TIKI_TAKA ≥75.
- Code: **Unknown (R1).**

### 21 · Defensive Awareness
- Exe names: `DefensiveAwareness` / `DEFENSIVE_AWARENESS` (21). **In data.**
- Data side: `ATTRIBUTES.md` §8.
- Unlock requirement for: 14 FAST_JOCKEY ≥80, 17 TACKLE_VISION ≥75, 28 BRUISER ≥80.
- Code: **Unknown (R1).**

### 22 · Shot Power
- Exe names: `ShotPower` / `SHOT_POWER` (22). **In data.**
- Data side: `ATTRIBUTES.md` §5, §12.3.
- Unlock requirement for: 2 POWER_SHOT ≥75, 3 FK_SPECIALIST ≥80, 6 LOW_DRIVEN_SHOT ≥80.
- Code: **Unknown (R1).**

### 23 · Long Shots
- Exe names: `LongShots` / `LONG_SHOTS` (23). **In data.**
- Data side: `ATTRIBUTES.md` §5. "Long Shots outside the box" comes from EA text there; the code is **Unknown**.
- Unlock requirement for: 2 POWER_SHOT ≥80.
- Code: **Unknown (R1).**

### 24 · Standing Tackle
- Exe names: `StandingTackle` / `STANDING_TACKLE` (24). **In data.**
- Data side: `ATTRIBUTES.md` §8.
- Unlock requirement for: 14 FAST_JOCKEY ≥80, 17 TACKLE_VISION ≥80.
- Code: **Unknown (R1).**

### 25 · Sliding Tackle
- Exe names: `SlidingTackle` / `SLIDING_TACKLE` (25). **In data.**
- Data side: `ATTRIBUTES.md` §8 (Not visible).
- Unlock requirement for: 18 SLIDE_TACKLER ≥75.
- Code: **Unknown (R1).**

### 26 · Volleys
- Exe names: `Volleys` / `VOLLEYS` (26). **In data.**
- Data side: `ATTRIBUTES.md` §5.
- Unlock requirement for: 5 ACROBATIC ≥75.
- Code: **Unknown (R1).**

### 27 · Curve
- Exe names: **`Swerve`** / `CURVE` (27). **In data.** Internally the attribute is "Swerve", which fits the field names `SwerveAbilityVsAttribute` and `PASS_ForceSwerve_*`.
- Data side: `ATTRIBUTES.md` §7, §12.4.
- Unlock requirement for: 0 FINESSE_SHOT ≥80, 7 TRAILBLAZING ≥80, 8 PASS_INTO_SPACE ≥80, 13 INVENTIVE ≥80.
- Code: **Unknown (R1).**

### 28 · Penalties
- Exe names: `Penalties` / `PENALTIES` (28). **In data.**
- Data side: `ATTRIBUTES.md` §5 (`gp_setplayshot_pk` mappings).
- Unlock requirement for: none.
- Code: **Unknown (R1).**

### 29 · GK Diving
- Exe names: `GKDiving` / `GK_DIVING` (29). **In data.**
- The field-name string `GK_Diving_CoverageModifier_PointGraph` is in the exe (E8: nothing readable points to it).
- Data side: `ATTRIBUTES.md` §10.
- Unlock requirement for: 34 GK_FAR_REACH ≥75, 35 GK_DEFLECTOR ≥80.
- Code: **Unknown (R1).**

### 30 · GK Handling
- Exe names: `GKHandling` / `GK_HANDLING` (30). **In data.**
- Data side: `ATTRIBUTES.md` §10.
- Unlock requirement for: none.
- Code: **Unknown (R1).**

### 31 · GK Kicking
- Exe names: `GKKicking` / `GK_KICKING` (31). **In data.**
- Data side: `ATTRIBUTES.md` §10 (Not visible).
- Unlock requirement for: 30 GK_LONG_THROWER ≥80.
- Code: **Unknown (R1).**

### 32 · GK Reflexes
- Exe names: `GKReflexes` / `GK_REFLEXES` (32). **In data.**
- Data side: `ATTRIBUTES.md` §10 (attribute inferred there).
- Unlock requirement for: 31 GK_SAVE_WITH_FOOT ≥75, 35 GK_DEFLECTOR ≥75.
- Code: **Unknown (R1).**

### 33 · GK Positioning
- Exe names: `GKPositioning` / `GK_POSITIONING` (33). **In data.**
- Data side: `ATTRIBUTES.md` §10 (partly in data).
- Unlock requirement for: 32 GK_COMES_FOR_CROSSES ≥75.
- Code: **Unknown (R1).**

---

## 6. Summary table

The "Code" column is **Unknown (R1)** for every row.

| ID | Exe name (table A) | Code | Data side in `ATTRIBUTES.md` | PlayStyle unlocks that need it (IDs, section 4) |
|---|---|---|---|---|
| 0 | Acceleration | Unknown (R1) | §4, §13 | 21, 23, 25, 33 |
| 1 | SprintSpeed | Unknown (R1) | §4 | 21, 25 |
| 2 | Agility | Unknown (R1) | §6, §13 | 5, 14, 15, 23, 26, 31, 33, 34 |
| 3 | Balance | Unknown (R1) | §6 | 17, 20, 29, 31 |
| 4 | Jumping | Unknown (R1) | §9 | 4, 19, 32 |
| 5 | Stamina | Unknown (R1) | §9, §13 | 25, 26 |
| 6 | Strength | Unknown (R1) | §9 | 15, 24, 27, 28, 29, 32, 35 |
| 7 | Reactions | Unknown (R1) | §6, §12.6 | 1, 5, 11, 15, 34 |
| 8 | Aggression | Unknown (R1) | §9 | 4, 16, 18, 28, 33 |
| 9 | Composure | Unknown (R1) | §6, §12.2 | 1, 6, 7, 13, 22, 24 |
| 10 | interceptions | Unknown (R1) | §8 | 16 |
| 11 | Positioning | Unknown (R1) | §5, §12.6 | none |
| 12 | Vision | Unknown (R1) | §7 | 0, 8, 10, 27, 30 |
| 13 | BallControl | Unknown (R1) | §6 | 1, 11, 20, 22, 24, 29 |
| 14 | Crossing | Unknown (R1) | §7 | 3, 12 |
| 15 | Dribbling | Unknown (R1) | §6 | 20, 21, 23 |
| 16 | Finishing | Unknown (R1) | §5, §12 | 0, 2, 6, 7 |
| 17 | FreeKickAccuracy | Unknown (R1) | §7 | 3 |
| 18 | HeadingAccuracy | Unknown (R1) | §8 | 4, 19 |
| 19 | LongPassing | Unknown (R1) | §7 | 8, 9, 10, 12, 13, 30 |
| 20 | ShortPassing | Unknown (R1) | §7 | 9, 11 |
| 21 | DefensiveAwareness | Unknown (R1) | §8 | 14, 17, 28 |
| 22 | ShotPower | Unknown (R1) | §5, §12.3 | 2, 3, 6 |
| 23 | LongShots | Unknown (R1) | §5 | 2 |
| 24 | StandingTackle | Unknown (R1) | §8 | 14, 17 |
| 25 | SlidingTackle | Unknown (R1) | §8 | 18 |
| 26 | Volleys | Unknown (R1) | §5 | 5 |
| 27 | Swerve (= Curve) | Unknown (R1) | §7, §12.4 | 0, 7, 8, 13 |
| 28 | Penalties | Unknown (R1) | §5 | none |
| 29 | GKDiving | Unknown (R1) | §10 | 34, 35 |
| 30 | GKHandling | Unknown (R1) | §10 | none |
| 31 | GKKicking | Unknown (R1) | §10 | 30 |
| 32 | GKReflexes | Unknown (R1) | §10 | 31, 35 |
| 33 | GKPositioning | Unknown (R1) | §10 | 32 |

---

## 7. Comparison with `research/ATTRIBUTES.md`

**From code:** no code is readable, so nothing in `ATTRIBUTES.md` can be confirmed or contradicted by code.

**From readable exe data: no contradictions.** Where the two overlap:

| `ATTRIBUTES.md` | Exe data | Result |
|---|---|---|
| Attribute ID order 0 Acceleration … 33 GK Positioning (from the SDK enum and squad DB) | Same order in three exe tables (E5) | **Agrees.** It's now confirmed from the game binary too. |
| §13: "IDs are not mapped to names and I haven't guessed them" | `TieredTraits` order fits all 36 requirement rows (section 4, E6) | **Gap filled (Inferred).** For example, ID 0 is FINESSE_SHOT, 2 POWER_SHOT, 5 ACROBATIC, 6 LOW_DRIVEN_SHOT, 7 TRAILBLAZING. |
| Tier arrays are [none, PlayStyle, PlayStyle+]; PlayStyle+ is "Icon" (SDK `PlayStyleLevel` NONE/STANDARD/ICON) | `TraitTierLevel` = NONE, REGULAR, ICON (E6b) | **Agrees.** Only the name of the middle tier differs: REGULAR vs STANDARD. |
| §11 Aerial: code name "AerialMaster" | Exe has `AerialMaster_*` field strings. Both PlayStyle tables call ID 19 `DEFENDING_AERIAL_DEFENSE` (Jumping and Heading). No string `AERIAL_MASTER` exists. A lowercase tag string `aerialmaster` exists, but nothing readable refers to it (E10, E11). | No conflict. That the `AerialMaster` fields belong to trait 19 is **Inferred**, not shown. |
| §10 `savewithfoot` → "most likely Footwork" | Enum `GOAL_KEEPER_SAVE_WITH_FOOT` (ID 31), schema `gp_contextbaseattribmodifier_gksavewithfoot`; the second exe table names ID 31 `GOAL_KEEPER_FOOTWORK` (E10) | **Agrees**, now from exe data, without localisation (by position, Inferred). |
| §11 Gamechanger via `TraitTrailblazing` shot flags | Both tables name ID 7 `TRAILBLAZING`; strings `ShotFlagType_TraitTrailblazing` / `TraitIconTrailblazing`; no string contains "Gamechanger" (E11) | **Agrees.** "Gamechanger" is not an exe name; the exe says Trailblazing. |
| §11 "Pass into space (name not confirmed)" | Enum `PASSING_PASS_INTO_SPACE` (ID 8); field `PASS_ForceSwerve_SwerveAbilityPlayStyleBonusPassIntoSpace` | Code name confirmed. |
| Curve | Internal name `Swerve` | **Agrees** with the `Swerve*` field names. |

---

## 8. What it would take to verify the code, and options within the rules

- **The code is only readable decrypted.** That means a memory image of the running game, or a decrypted dump. Both are excluded: no runtime instrumentation, no decryption, and EA anti-cheat is present. I didn't try either, and I don't recommend it.
- **If EA ever ships an unencrypted build,** the same entropy and prologue checks (`evidence/scripts/pe_sections.py`, `prologue_check.py`) will show it in seconds, and the code analysis could start then. Any such build would also need its own version check.
- **Measuring instead of reading code.** The Practice Arena script route (see `FINDINGS.md`) can read `lxGetPlayerAttribute` and shot facts. Controlled in-game tests with squad-DB attribute edits could measure how an attribute changes a result, e.g. shot error spread at Finishing 70 vs 90 with everything else fixed. This would be measurement, not code proof, and needs the user to run the game.

---

## 9. Method and how to reproduce

1. Copy the exe out of the install folder, then hash it: `Copy-Item … ; Get-FileHash -Algorithm SHA256` (E1).
2. REA 6.8.0 MCP `inspect_byte_entropy` on the copy, with `block_size` 65536 and `detail: summary`.
   - Evidence `ev_81ddc6fb…851fb`; summary view `ev_ba9f9b15…7c22`.
   - Exported to `evidence/09_rea_evidence_bundle.json`.
3. REA `inspect_pe_imports` was refused: the file is over its 512 MiB cap. The PE tables were read with `evidence/scripts/pe_sections.py`, `pe_probe.py` and `pe_imports_exports.py` (Python 3.14, `python -I`, read-only).
4. Code check: `prologue_check.py` and `func_hex.py` on `FC27.exe`, Trial and Showcase, with `Engine.Render.Core2.PlatformPcDx12.dll` as the plaintext control (E4).
5. Readable data:
   - `dump_strings.py` writes all NUL-terminated ASCII strings of 4+ characters from the plaintext sections (272,295 strings) and every aligned 8-byte pointer to them (179,812);
   - then `ptr_context.py`, `dump_qwords.py` and `find_refs.py` (E5–E8).
6. Join with the squad DB: `build_evidence.py` (E6, E7).
7. **Optional Ghidra import (not run).** Expect hours of CPU, many GB of RAM, and pseudocode of ciphertext:
   1. call REA `update_analysis_settings` with `ghidra.startup_timeout_ms` raised to, for example, 14,400,000;
   2. call `open_binary` on the copy.

   From the CLI: `npx -y rea-agents@6.8.0` with `GHIDRA_INSTALL_DIR` and `JAVA_HOME` set as in `~/.claude.json`, and `REA_GHIDRA_STARTUP_TIMEOUT_MS`.
8. Checks for section 11: `name_search.py` (substring search over the string dump, and string-pointer tables containing a keyword), `dump_qwords.py` and `find_refs.py` on the new tables, plus a file search of `research/attr/ebx` and the research md files for each field name (E10, E11).
9. Section 12: `audit_attr_fields.py <ebx root> <out> <notes…>`, then `extract_fields.py <ebx root> <out> <field names…>` for the values (E12, E13). Both are read-only and run with `python -I`.

## 10. Evidence index

| ID | File | Contents |
|---|---|---|
| E1 | `evidence/01_target_identity.txt` | Path, size, version, SHA-256 of FC27, Trial and Showcase |
| E2 | `evidence/02_sections_entropy.txt` | Section tables; sampled and full-section entropy for FC27, Trial, Showcase, `dbdata.dll`, `sysdll` |
| E3 | `evidence/03_imports_exports.txt` | Imports (`Core/Activation64.dll` ord 100/101), delay imports, non-ONNX exports (Denuvo ticket exports), module name |
| E4 | `evidence/04_pdata_prologue_check.txt` | `.pdata` stats, prologue and unwind test vs control, hex of sampled function starts |
| E5 | `evidence/05_attribute_name_tables.txt` | Attribute tables A, B and C, resolved |
| E6 | `evidence/06_playstyle_id_mapping.txt` | PlayStyle ID ↔ `TieredTraits` ↔ DB requirements |
| E6b | `evidence/06b_playstyle_enum_tables.txt` | `TieredTraits` (two copies), `TraitTierLevel`, debug tier-text table |
| E7 | `evidence/07_readable_strings_selected.txt` | Attribulator type names, script bindings, enum names, the field-name strings checked |
| E8 | `evidence/08_reference_search.txt` | Full-file search for references to the tables and field strings: none from plaintext |
| E9 | `evidence/09_rea_evidence_bundle.json` | REA Evidence bundle (entropy record and its summary view) |
| E10 | `evidence/10_playstyle_name_table_2.txt` | Second PlayStyle name table (`0x149dae560`), PhysicalTackle PlayStyle table (`0x149c7beb0`), the unreferenced PlayStyle tag-name string pool, reference search for both tables |
| E11 | `evidence/11_name_search_peer_inputs.txt` | Name searches for the field names in other sessions' inputs; which exe field names are set in the EBX dumps and mentioned in research md files |
| E12 | `evidence/12_attribute_field_coverage_audit.txt` | Coverage audit: every attribute-related EBX field (tiers A/B/C) not named in the five current notes, with its first value |
| E13 | `evidence/13_notable_field_values.txt` | Exact values (curves resolved) of the fields highlighted in section 12, Competitive and Authentic |
| — | `evidence/scripts/*.py` | All scripts used. Each reads the copied files only. |

---

## 11. Checks of inputs from other sessions (2026-11-01)

The parent session sent a PlayStyle data sweep and a list of questions that only the code can answer. Both were treated as data to check, not as fact.

### 11.1 PlayStyle data sweep (`playstyle_data.md`, in another session's scratchpad)

**ID → PlayStyle labels: agree.**
- For all 36 IDs, the PlayStyle named in the sweep is the one both exe tables give at that position (section 4, E6, E10).
- The unlock requirements in the sweep match E6 row for row. That's expected, because both read the same squad-DB table.

**Inferred field → PlayStyle links: none can be confirmed in code (R1).** What the readable exe data adds to each (E10, E11):

| Sweep link | Exe data | Result |
|---|---|---|
| `AerialMaster_*`, `protectball_Shield_EffectivenessLimitAerialMaster` → 19 | The field names exist. ID 19 is `AERIAL_DEFENSE` in both tables and `aerialdef` in the PhysicalTackle table. No string `AERIAL_MASTER` exists. The tag string `aerialmaster` is unreferenced. | Still **Inferred**. Nothing readable ties "AerialMaster" to ID 19. |
| `PlayerAttribs_GlobalDifficultyScalars_PlayStyleTrap_*` → 22 | The field names exist (Regular, Icon). ID 22 is `TRAP_MASTER` / `FIRST_TOUCH`. | Still **Inferred**. |
| `..._PlayStyleReceivingPass_*` → receiver's 22 or passer's PlayStyle | The field names exist. | **Unknown**: only the code decides whose PlayStyle is checked. |
| `SprintAccelerationBoost_*` → 25 | 25 field names exist. ID 25 is `EXPLOSIVE_SPRINT_BOOST` / `QUICK_STEP`. | Still **Inferred**. |
| `SprintAccelerationBoost_*_Jockey*` → 14 or 25 | The field names exist. | Owner **Unknown**: only the code decides which PlayStyle's tier is read. |
| `SETPLAY_BALL_AIM_SetplaySpecialist*` → 3 | 8 field names exist. ID 3 is `FK_SPECIALIST` / `DEAD_BALL`. Separate flags `ShotFlagType_TraitFkSpecialist`, `ShotFlagsThree_TraitFkSpecialist` and `PlayerBadgesType_FkSpecialist` exist. | Still **Inferred**. The names are close but not identical. |
| `Trap_DistanceModifierTrait/Icon` → 16 | The field names exist. ID 16 is `INTERCEPTER` / `INTERCEPT`. Separate flags `DEFENDER_TRAIT_INTERCEPTER`, `DEFENDER_TRAIT_ICON_INTERCEPTER` and `PassResultFlags_defender_trait(_icon)_intercepter` exist. | Still **Inferred**. |
| `BlockDistanceModifierTrait/Icon`, `BlockReflex*` → 15 | The field names exist. The exe's newer name for ID 15 is `DEFENDING_BLOCK`. | The sweep's display-name match now has an exe name behind it, but the field doesn't name the PlayStyle. **Inferred**. |

**PlayStyles with no tuning data (18 Slide Tackle, 7 Trailblazing, 13 Inventive).** The exe has names for each that only code uses. That supports the sweep's reading that their effect is in code (Inferred):
- 18: `SlideTackler`, `slidetackler`, `PHYSICALTACKLE_PLAYSTYLES_SLIDETACKLE(_PLUS)`;
- 7: `ShotFlagType_TraitTrailblazing` / `_TraitIconTrailblazing`, `ShotFlagsThree_TraitTrailblazing` / `_TraitIconTrailblazing`;
- 13: `TRAIT_INVENTIVE`, `TRAIT_ICON_INVENTIVE`.

What any of them does is **Unknown (R1)**.

### 11.2 Code-only questions (shooting; Reactions vs interceptions; headers)

Every question below asks how the code computes something. **All are Unknown (R1).** Where the exe's readable strings say anything, it's noted. A name missing from the exe doesn't mean the term is absent: the code can compute a term without a named field.

| Question | Readable exe data (E11) | Result |
|---|---|---|
| Shot error from incoming-ball angle or lateral velocity? | No string contains `IncomingBall`, `IncomingAngle`, `IncomingSpeed`, `IncomingVel` or `LateralVel`. | **Unknown (R1)** |
| First-time / one-touch difficulty? | First-time field names exist. They are set in the EBX dumps, but no research md mentions them: <br>• `SHOT_PowerVsMinTicksToContact_FirstTime` (10 files); <br>• `PASSSHOT_CONTEXTEFFECT_BallHeight_Difficulty_FirstTime` (40 files); <br>• `..._BallHeight_Attribute_ReduceRate_FirstTime` (40); <br>• `..._BallHeight_NonFirstTimeBlendInVsDist` (40); <br>• `SHOT_LowDriven_AllowOnFirstTime` (10); <br>• `SHOT_ErrorScalarVsAim_Airball_OnlyConsiderNonFirstTime` (10); <br>• `gp_kickerror_balltoucheffectskillmovesfirsttime` (2). <br>Flags `ShotFlagType_FirstTime` and `ShotFlags_FirstTime` exist. No string contains `OneTouch`. | First-time terms exist in data (**In data**). How the code applies them: **Unknown (R1)**. Lead for the data side. |
| Ball-contact energy transfer? | No string contains `EnergyTransfer`. The `BallRestitution*` and `EATech_Ball_Ground_Restitution` strings are ball-physics names. | **Unknown (R1)** |
| Does Low Driven still get a speed boost? | `SHOT_PlayStyleLowDriven_SpeedScalarVsPowerNear/Far` exist. Per the data sweep, all values are {(0,1)}. | No speed boost through those fields (**In data**, the sweep's reading). Whether the code adds one elsewhere: **Unknown (R1)**. |
| Power-to-elevation curve? | `SHOT_NearElevationGraph`, `SHOT_FarElevationGraph` and their `_LowDriven` versions exist. They are set in the 10 `gp_kickshot_shooting*` EBX files. No research md mentions them. | The curves are readable in data; lead for the data side. Whether x is input power: **Unknown (R1)**, because the name doesn't say. |
| "Shot velocity scales purely on core shooting attributes and input power" | Nothing readable. | **Unknown (R1)** |
| Which attribute feeds the `Block_*` / `Trap_*` curves in `gp_defense_blockintercept` (Reactions? Interceptions?) | The field names exist; no readable structure names the attribute. | **Unknown (R1)** |
| Which enum indexes the 9-entry `REACTION_SpeedEffectWeightByTouchType` / `REACTION_DistanceEffectUsageByTouchType`? Do intercept, block or trap touches use it? | Both field names exist; nothing readable ties them to an enum. I didn't match enums by member count, because an enum with the same size would be coincidence, not evidence. | **Unknown (R1)** |
| Is `REACTION_LooseballAttributeEffectMin = Max = 1` a no-op? | Both field names exist. | **Unknown (R1)**. It would be a no-op only if the code interpolates between Min and Max by attribute, and that formula can't be seen. |
| Who wins a two-player header (Heading Accuracy, Jumping, Strength, Reactions, height)? | 15 `TPH_*` field names (`TPH_FreeRoam_*`, two `TPH_INTERACTION_*`), `ShotFlagsTwo_TwoPlayerHeader`, `PassResultFlags_2p_header_occured` / `_opportunity`. None names an attribute. | **Unknown (R1)** |
| Which attribute is the "Attr" in `ATTR_BallTouchDifficultyToMissRate{Min,Max}For{Min,Max}Attr` / `ATTR_BallTouchHeightToMissRate*`, and does it apply to headers? | The field names exist; nothing readable names the attribute. | **Unknown (R1)** |
| Where is base jump height computed from Jumping? | No string contains `ATTR_Jump` or `JumpHeightVs`. The exe has `MaxJumpHeight`, `MaxStandJumpHeight`, `LaunchMaxJumpHeight`, `LaunchMaxStandJumpHeight` and `Goal_HeaderJumpHeight`. None of these is in the dumped EBX files or any research md. | **Unknown (R1)**. These names are a lead: they may belong to an asset type that wasn't dumped, or only to code. |

---

## 12. Coverage audit: attribute-related game-data fields the notes don't name (2026-11-01)

The user asked to make sure we know what every attribute does and what else affects things. The code can't answer that (section 1). The game data can show where the notes still have gaps. So I checked every top-level field in the EBX dumps (`research/attr/ebx`, 6,036 field names) against the five current notes: `ATTRIBUTES.md`, `ATTRIBUTE_COSTS.md`, `FINDINGS.md`, `PLAYSTYLES.md` and `SHOOTING.md` (**E12**, script `audit_attr_fields.py`).

**Caveats.**
- The check uses names only. A field counts as covered if a note contains its name, or a wildcard family like `` `SHOT_*_LowDriven` ``. A note that describes a field in words without naming it shows up as a gap.
- Another session was still writing the notes when I checked, so this is a snapshot.
- Which attribute a field reads is never stated unless its name says so. Where it does, the link is still only **Inferred** from the name.

**Counts.**

| Tier | Meaning | Fields | Not named in the notes |
|---|---|---|---|
| A | Names an attribute *and* says it takes an attribute (`Attribute`, `Attrib`, `ATTR_`, `Vs<Attr>`) | 73 | 49 |
| B | Says it takes an attribute but doesn't say which | 215 | 163 |
| C | Only contains an attribute word, which may be an action or physics word instead, e.g. "Acceleration" | 759 | 610 |

The full lists, with each field's first value, are in **E12**. The notable ones, with exact values from **E13** (all **In data**; interpretations are labelled):

| Area | Field(s) and asset | Values | Reading |
|---|---|---|---|
| **Player height → animation speed** | `ATTR_AnimationPlaybackTimeRatioScaleByHeight`, `...Dribbling`, `...Female`, `...DribblingFemale` (`gp_actor_movement`). Competitive and Authentic are identical. | Men: 1.000 up to x 5.6, 1.002 at 5.95, 1.007 at 6.3, 1.02 at 6.65, 1.05 at 7.0. Women: 1.002 at 5.25 (dribbling: 1.0), 1.007 at 5.4, 1.02 at 5.8, 1.05 at 7.0. | x is height in feet (**Inferred**: the range is 5.25–7, and the notes establish feet as the unit). In cm: ≤171 → ×1.000, 181 → ×1.002, 192 → ×1.007, 203 → ×1.02, 213 → ×1.05. A ratio above 1 means longer, i.e. slower, animations (**Inferred**: PlayStyle "PlaybackTimeRatio" boosts below 1 are the faster ones). Relevant to Clubs, where players choose their height. The notes cover height only at creation (`height_weight_impact`). |
| **Stamina, short-term (sprint) fatigue** | `ATTR_FatigueRateByStaminaForShortTerm` [11], `ATTR_shortTermFatigueRecoveryRateByStamina` (`gp_playerattribute_attributes`) | Rate: 1.45, 1.4, 1.3, 1.2, 1.12, 1.05, 0.95, 0.9, 0.85, 0.8, 0.75. Recovery: 1.02 at x 0, 1.32 at 0.51, 1.46 at 0.70, 1.55 at 0.91, 1.61 at 1.0. | Stamina also scales short-term tiring and recovery: the lowest band tires about 1.9× as fast as the highest, and the highest recovers about 1.6× as fast as the lowest. The indexing by Stamina (bands of 10, x = Stamina/100) is **Inferred** from the names. The notes cover only `ATTR_FatigueRateByStamina` and `ATTR_FatigueRecoverRate`. |
| **Feints vs defenders** | `FeintReactionTimeVsAttribute`, `FeintAngleScalarVsAttribute`, `FeintAnglePercentVsAttribute` (`gp_defense_feints`) | Reaction time 7.49 at x 0, 5.05 at 0.45, 1.99 at 0.59, 0.49 at 0.66, −0.70 at 0.76, −2 at 1.0. Angle scalar 1.5 up to x 0.10, 1.27 at 0.57, 1.0 from 0.91. Angle percent linear 0 → 1. | How a defender reacts to a dribbler's feint depends on an unnamed attribute. Whose attribute it is, dribbler's or defender's, is **Unknown**. "Feint" appears nowhere in the notes. |
| **Balance model** | 7 more `ATTR_Balance*` fields in `gp_kickerror_balance` | `ModifierBySpeed` 1.25, `ModifierByAngle` [9] = 0, 0.1, 0.15, 0.18, 0.19, 0.18, 0.15, 0.1, 0, `ModifierByAction` 0.1, `FinalModifier` 0.05, `RecoveryBaseRate` 0.03, `ActiveDribblerResistanceModifier` 1, `GoalieResistanceModifier` 0 | Balance is more than `ATTR_BalanceRecoveryRate`, the only field the notes name: speed, contact angle (peaking at the middle angle bin) and action type all modify it. How they combine: **Unknown (R1)**. |
| **AI marking** | `ZoneMarkingTightnessFor{Min,Max}Attrib`, `AttributeMappingDuringZoneMarking` (`gp_positioning_*`), plus about 10 `*AttributeThreshold` fields (`fbAlwaysMarkWinger…`, `lazyRunTracker…`, `trackRunWhenMarkedWell…`, …) | Zone mapping 0.8 at x 0, 0.9 at 0.1, rising to 1.0 at 1.0. Tightness for min attribute: 0.5 → 1 by x 0.4; for max: 0.5 → 1 by x 0.25. | These drive AI defenders' positioning. That the attribute is Defensive Awareness (old name "Marking") is **Inferred (weak)**. Whether it applies to a human-controlled Clubs player: **Unknown**. |
| **Time-wasting scales team attributes** | `TimewastingModifyAttributesEnabled`, `MinTimewastingLevelToApplyAttributeScaling`, `TimewastingTeamAttributeScalingDuringTimewasting`, `DefenderTeamAttributeScalingDuringTimewasting` (`gp_playerbehavior_timewasting`) | Enabled True; minimum level 1.4. Time-wasting team: spline (10.83, 1) → (34.91, 0). Defending team: (13, 1) → (34.95, 10). x range 0..40, unit unknown. | When a team wastes time, something scales both teams' attributes. Which attributes, how, and whether this applies in Clubs: **Unknown**. Time-wasting appears nowhere in the notes. |
| **Injury** | `Injury_PlayerAttributesMaximumReductionRate`, `ATTR_InjuryProbabilityModifierByFatigue` [11] (`gp_player_injury`) | 0.7; fatigue table 1, 1, 1, 1, 1, 1.01, 1.02, 1.04, 1.08, 1.12, 1.15 | Injuries can reduce attributes. Whether 0.7 means "down to 70 %" or "by up to 70 %" is **Unknown**. More fatigue raises injury chance by up to ×1.15 (bins **Inferred**). |
| **Penalties, extra error curves** | `SETPLAY_SHOT_PowerErrorMapping{Low,High}Attribute` + `...AttributeBlend`, `SETPLAY_SHOT_RandAimErrorMagnitudeMapping{Low,High}Attribute` + `...AttributeBlend` (`gp_setplayshot_pk`, `pkchip`, `pkfinesse`) | Power error low-attr curve: 1 at x 0, 0.84 at 0.41, 0.50 at 0.72, 0.2 at 0.99, 2 at 1.0. High-attr curve: 1.5, 0.023 at 0.10, 0.085 at 0.50, 0.36 at 0.82, 0.65 at 0.99, 2 at 1.0. Blend linear 0 → 1. Aim magnitude low-attr: 0 up to 0.2, 0.07 at 0.5, 0.13 at 0.98, 0.8 at 1.0. High-attr: 0.44 → 0.90. | A penalty blends a low-attribute curve with a high-attribute curve, by attribute. The notes name only `SETPLAY_SHOT_AttributePowerMapping` and `AttributeErrorMapping`. The x axis (probably input power), the attribute (probably Penalties) and why the high-attribute aim curve is larger are all **Unknown**. |
| **Free kicks** | `SETPLAY_FK_FinesseShotAttributeModifier` [3], `SETPLAY_FK_PowerShotAttributeModifier` [3] (`gp_setplay_setplay`) | [2, 50, 3] and [4, 50, 3] | Meaning **Unknown**. Possibly a {bonus, threshold, …} triple; nothing in data says. |
| **Passing fan** | `PASS_FanScalarVsAttribute` (`gp_kickpass_passing`), separate from `PASS_FanScalarVsVision`, which the notes do cover | x 0–100 (the attribute scale, explicitly): 0.35 at 40, 0.37 at 52, 0.41 at 62, 0.46 at 69, 0.56 at 75, 0.75 at 83, 0.82 at 90, 0.86 at 100 | A second pass-assist fan curve keyed on an unnamed attribute. Which attribute, and how it combines with the Vision curve: **Unknown**. |
| **GK difficulty** | `GK_Customization_Attribute_Additional_Value` (`gp_goalkeeper_cpu_difficulty`) | −0.2 at x 0, 0 at 0.5, +0.2 at 1.0 | A ±0.2 offset on an unnamed GK value, by a 0..1 setting (probably a difficulty or customisation slider, **Inferred**). |
| **Neutral hooks: no effect in this data** | `SHOT_ErrorScalarLevelVsAttribute` (all 10 shooting assets), `AttributeEffectByShotSpeed` (finesse), `dribblerReactionModiferByPlayerAttribute` | All flat 1 | These exist so EA can tune them later. In this build they change nothing. |

The full E12 lists cover much more, including tier-A Composure fields for penalties and gestures, `PASS_GKAttributeRemap_*`, `Ragdoll_ShieldMassBiasAttribFactor*`, `ATTR_SkillMovesTimeRatio*` and the pre-match `ATTR_GeneralConvertTbl` (0, 0.05 … 1 in 21 steps). They are worth going through with the notes' authors.
