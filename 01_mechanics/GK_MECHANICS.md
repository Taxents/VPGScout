---
id: gk-mechanics
title: Human goalkeeper mechanics in FC 27 Clubs (controls, save model, attributes, PlayStyles, VPG rules)
scope: fc27-clubs-11v11-competitive
topics: [goalkeeping, keepers, save-difficulty, gk-controls, gk-attributes, gk-playstyles, height, vpg-rules]
game_version: "FC 27, TU 1.3.0 live (game-file curves from TU 1.1.0 + TU 1.3.0 near-post angle tuning)"
sources: [game-files, ea-official, vpg-data, analysis]
confidence: high
updated: 2026-12-07
summary: >
  How a human-controlled goalkeeper works in FC 27 11v11 VPG Clubs: player-keeper save difficulty
  (40% ball speed, 38% distance, 16% placement, 0% reaction-time weight), Be-A-Goalkeeper controls
  and assist settings, catch-vs-parry thresholds, GK attribute curves, PlayStyles, VPG bans and
  192 cm cap, plus TU 1.3.0 near-post starting angle buff.
related: [shooting, playstyles, attributes, rulebooks]
---

# Human goalkeeper mechanics in FC 27 Clubs

**Answer first.**
- In FC 27 a human keeper's save difficulty is scored by a separate asset (`gp_goalkeeper_be_a_goalkeeper`). In it, **ball speed is about 40 %** and **distance from the keeper to where the ball ends up is about 38 %**; kick placement is about 16 % and reaction time, screens and pressure are weighted **0** [GAME]. Being a step away from the ball's path and having it arrive fast is what makes a save hard; for the AI keeper, reaction time dominates instead (49 %) [GAME].
- Hard shots are parried, not caught, almost regardless of GK Handling [GAME].
- GK Diving does nothing until 60 and pays off most between 70 and 90; GK Reflexes is capped in effect at 90 [GAME].
- **VPG rules:** Far Reach is banned in every tier from Elite C / UK Elite upward; Rush Out (the game calls it **1v1 Close Down**) is banned only in **Esports Premier** [VPG-DATA rules post]. Keepers are capped at **192 cm** in all paid VPG leagues [VPG-DATA rules post].
- **TU 1.3.0 (26 Nov 2026) update:** Goalkeepers now take stronger starting angles and react more reliably to near-post threats, while extreme-angle shots have slightly increased error `[EA]`. The FC 26 manual-movement nerf remains in the FC 27 data `[GAME]`.

Labels follow `_meta/CONVENTIONS.md`. Game-file numbers come from the read-only dumps described in the working research folder (`SHOOTING.md`, `ATTRIBUTES.md`, `PLAYSTYLES.md`); asset names are given so they can be checked. Curve x-axes that the data does not name are marked Inferred.

---

## 1. Save difficulty: player-controlled keepers vs AI keepers

### 1.1 Player keeper (`gp_goalkeeper_be_a_goalkeeper`) [GAME]

| Group (weight) | Term (weight) | Share of total | Curve |
|---|---|---|---|
| Scenario (0.6) › xGoT (0.9) | **Distance from keeper to placement** (0.7) | **0.378** | 0 ft → 0, 5 ft (1.5 m) → 0.44, 7.9 ft (2.4 m) → 0.92, 8.4 ft+ (2.6 m+) → 1.0 |
| | Kick placement (0.3) | 0.162 | `YDelta` ±3.5 ft → 0.4, `ZDelta` ±8 ft → 0.6 |
| | Time to react (0) | **0** | empty curve |
| Scenario › xG (0.1) | | 0.06 | |
| Ball (0.4) | **Speed** (1.0) | **0.40** | 0 → 0, 2 → 1.0 (spline, normalised speed) |
| Environment (0) | pressure, screen, wind | **0** | |

- That this asset applies when a human controls the keeper (as in Clubs) is **Inferred** from its name; it is the only GK save asset with "be_a_goalkeeper" in it [ANALYSIS].
- The difficulty thresholds in this asset are empty curves; the base LOW > 0.2, MED > 0.4, HIGH > 0.6 most likely apply [GAME, Inferred].
- **What it means:** the save rating stops rising once the ball lands about **2.6 m (8.4 ft)** from the keeper. Beyond that only speed adds difficulty [GAME].
- **What it does not mean:** the asset scores difficulty; it does not model the human's eyes or thumbs. In our footage screened shots and shots that make the keeper move score far more often than the asset's zero weights suggest (see `HOW_HUMAN_KEEPERS_GET_BEATEN.md`) [VOD + ANALYSIS].

### 1.2 AI keeper, for comparison (`gp_goalkeeper_savedifficulty`) [GAME]

| Term | Share | Note |
|---|---|---|
| Time to react | **0.49** | 0–14 ticks → 1.0, 20 → 0.8, 28 → 0 |
| Distance from keeper to placement | 0.14 | 12 ft → 1.0 |
| Ball speed | 0.14 | |
| Kick placement | 0.07 | |
| Ball angle, spin, pressure, screen, weather | 0.15 combined | screen only 0.02 |

Relevance in VPG: the AI only keeps goal when the human keeper disconnects or pauses, and VPG punishes pausing to let the AI save ("AI goalkeeper pause abuse") [VPG-DATA rules post]. The AI model matters for training against AI keepers, not for matches [ANALYSIS].

### 1.3 What save difficulty does to the keeper [GAME]

- **AI launch errors** (`gkpp_errortrajectory*`): at HIGH difficulty, laced, power, trivela, knuckle and finesse shots leave even a 99-rated AI keeper about 2 ticks late and 1–1.5 ft out of depth. **Chips have trajectory errors switched off** for the AI. These are AI-only errors; whether any of them touch a human keeper's dive is **Not found** [GAME].
- **Catch exclusion:** `GkCatchExclusionDifficultyThreshold` 0.2, so most likely no catch above save difficulty 0.2. Picking the right quadrant cuts catch difficulty by a factor 0.2 (`GkCatchPerfectQuadrantSelectionDifficultyReductionFactor`) [GAME; meaning Inferred].

---

## 2. Controls and assists for a human keeper

### 2.1 Actions the game names [GAME, `loc/eng_us` strings]

| In-game control name | What it is | Notes |
|---|---|---|
| Goalkeeper Control / Move Goalkeeper | manual positioning | open-play speed nerfed (2.3) |
| Movement Along the Line / Move Along Line | lateral line movement | |
| Slow Movement Facing Ball | slow shuffle, square to the ball | the "set" position before a shot [ANALYSIS] |
| Autopositioning | hand positioning back to the game | |
| Rush | come off the line toward the ball | auto-rush thresholds in 2.4 are AI logic |
| Charge / Punch, GK Charge | come for a cross / punch it | |
| Punch / Reaction Save | punch, or a reflex save | |
| Dive; Dive At Feet | normal dive; smother at feet | `GKDiveAtFeetYHeightThreshold` 1.5 ft [GAME] |
| Reaction Dive On Demand | on-demand reflex dive | EA FC 26: R1 + right stick [EA, FC 26] |
| Anticipation Save | pre-set a dive direction | right-stick flick pre-sets a dive "for a short period" [EA, FC 26]; the pre-set lasts **32 ticks** (`SaveQuadrantTimerBeforeShot`) [GAME] |
| Fake Early Dive to the Left / Right | feint an early dive | |
| Grab Ball, Pick Up Ball, Drop Ball, Throw | handling and distribution | |
| Jockey, Sprint | movement | |
| Be-A-Goalkeeper Save UI | optional on-screen dive-direction indicator | camera setting [GAME] |

Exact button mapping per platform is not in the files we read and is not repeated here (**Not found** for FC 27; FC 26 mapping in EA's FC 26 Gameplay Deep Dive [EA, FC 26]).

### 2.2 Assist settings (`be_a_goalkeeper`) [GAME]

| Setting | Full assist | Partial assist | No assist / manual |
|---|---|---|---|
| Auto-save radius (ft) | 4.5 | 3.5 | 2 |
| Right-stick dive angle range, upper / lower (°) | 60 / 60 | 45 / 45 | 30 / 30 |
| Reflex coverage increase | 60 | 30 | 40 |
| Contact cage scalar | – | ×1.1 | **×1.3** |

- Other settings: leaning cooldown 32 ticks; immediate-save expiry 10 ticks; cross coverage catch ×1.2, deflect/punch ×1.8; the mid-height save quadrant shrinks with ball speed (×1.035 at 0 → ×0.76 at speed 2) [GAME].
- Which assist level VPG keepers use is **not known**; VPG rules do not regulate it [VPG-DATA rules post, absence].
- **Reading:** manual (no assist) trades a smaller auto-save radius for a 30 % larger contact cage, and so it rewards a keeper who is already in the right place [ANALYSIS].

### 2.3 Manual movement (positioning, narrowing the angle) [GAME + EA FC 26]

- Manual GK movement in open play: max speed **0.05** (an outfield sprinter is 0.44–0.53), intensity 0.8, cooldown 35 ticks, input timer 25 [GAME]. This matches the **FC 26 Holiday Update**, which "greatly reduced movement speed and amount of ground covered when using Manual Goalkeeper Movement in open play" [EA, FC 26 Holiday Update pitch notes, https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-holiday-update].
- **Consequence:** a human keeper cannot sprint across the goal by hand in open play. Big repositioning has to happen early, while the ball is far away, or through Rush / Charge [ANALYSIS].
- `EnableGKRushChargeToCenter` False: Rush To Center was removed from open play (still on set pieces) [GAME + EA FC 26].
- `EnableGKCoverFarPost` False (the AI base position never cheats to the far post) [GAME]. A "GK Cover Far Post" control string exists, most likely the set-piece option [GAME, Inferred].
- The ML / RL positioning model (`MLGoalkeeper`) is on, but off when the opponent is shooting, near goal, on set pieces or very out of position [GAME]. It drives the AI / autopositioning, not a manual human [ANALYSIS].

### 2.4 Rushing out and closing down [GAME]

- `EnableGKRushChargeToContain` True (radius 6–60 ft, 30–150 ft from goal).
- **Auto-rush** reach-time thresholds (`newgk`) for Normal and Sweeper behaviour: 88 up to 8, 80 at 12, 70 at 14.1, 40 at 16; Conservative 90 → 40 by 14. These are AI or autopositioning decisions [GAME; scope Inferred].
- The 1v1 Close Down PlayStyle multiplies a human keeper's rush acceleration ×1.25 (PS) / ×1.5 (PS+) (`RushOut{,Plus}AccelMultiplier`) [GAME]. Banned in Esports Premier (section 5).

### 2.5 Dives, catches and parries [GAME]

- **Dive coverage** comes from GK Diving (table in 3.1).
- **Catch or parry** (`gkpp`): Handling sets a catch weight (3.1), but ball speed is scored too: easy-catch speed below 0.55; "fast" threshold 1.15 close / 1.7 far, and **a fast shot scores 0 toward a catch**. So hard shots are parried whatever the Handling [GAME].
- **Parry direction:** `GKDeflectControlWeight_*` error-distance curves, 20° warp clamp, tip-over at 0.8 of crossbar height, max angle 45° [GAME]. EA's Competitive notes say keeper deflections "try to get away from danger" [EA, cited in SHOOTING.md]. Authentic turns on physics-based deflections (`EnablePhysicalDeflectControl`); Competitive does not [GAME]. Which gameplay type VPG lobbies use is not stated in the rules post we read; the collection's shooting research assumes Competitive [ANALYSIS].
- **Screened shots (reflex delay):** `GKLineOfSightDelayedReaction` 12 ticks at ≤ 60 → 2 ticks at 90 (attribute Inferred: GK Reflexes) [GAME]. Whether this applies to a human-controlled dive is **Not found**; the human sees the screen on his own screen anyway [ANALYSIS].
- **Launch indecision:** `GKTicksForLaunchIndecision` 5.9 ticks up to about 79 → 3.9 at 89 → 1.9 at 98 (attribute unnamed) [GAME].

### 2.6 Crosses and claims [GAME]

- Cross catch / punch command resend window: 30 / 40 ticks with no PlayStyle, 50 / 60 with Cross Claimer, 60 / 80 with Cross Claimer+ (`ResendCross*CommandTickCount*`). That is how long a late input still counts [GAME].
- Cross coverage multipliers in `be_a_goalkeeper`: catch ×1.2, deflect / punch ×1.8 [GAME].
- Set-piece rule context: VPG bans blocking the keeper on goal kicks and knocking players over on set pieces [VPG-DATA rules post]. EA FC 27 reworked corners so contestants "no longer automatically move into the best position" (as cited in the collection's formation notes) [EA, via formations notes].

### 2.7 Distribution [GAME]

- **Throws:** throw distance 40 / 45 / 50 and standing throw 35 / 37.5 / 40 for no PS / Far Throw / Far Throw+; Far Throw also moves the throw toward the faster driven-throw travel time (ratio 0 / 0.33 / 0.66) [GAME].
- **Passing remap:** `PASS_GKAttributeRemap_{ShortPass,LongPass}` raise a keeper's passing value (short 0.5 → 0.65, 0.7 → 0.91; long 0.5 → 0.55, 0.7 → 0.83). Which keeper attribute feeds it is **Not found** [GAME].
- **GK Kicking:** its own goal-kick curve is **Not found**; it is 5 % of GK OVR and gates Far Throw (80) [GAME].
- VPG footage: two lower-league goals came from keepers playing short in their own box under a two-man press (`wazza`, excluded from conclusions as lower league) [VOD, lower league, no weight]. No top-level goal in our coded sample came from a keeper error in possession (0 of 134) [VOD n=134].

---

## 3. GK attributes [GAME]

GK OVR weights: GK Diving, Handling, Reflexes and Positioning 21 % each, Reactions 11 %, GK Kicking 5 % (`attributeprefpositionformula`, confirmed in the exe) [GAME].

### 3.1 Rating curves

| Attribute | What the data keys to it | Curve | Sweet spot |
|---|---|---|---|
| **GK Diving** | dive coverage (`GK_Diving_CoverageModifier_PointGraph`) | ≤ 60: 0 · 65: 0.10 · 70: 0.20 · 75: 0.35 · 80: 0.50 · 85: 0.70 · **90: 0.90** · 95: 0.95 · 99: 0.99 | 70–90 |
| **GK Handling** | catch-vs-deflect weight | ≤ 60: 0.60 · 70: 0.65 · 80: 0.70 · 85: 0.78 · 90: 0.85 · 95: 0.92 · 99: 0.97 | 80–95 (fast shots are parried anyway) |
| **GK Reflexes** | late-sight delay on screened shots (Inferred) | ≤ 60: 12 ticks · 70: 10 · 75: 8 · 80: 6 · 85: 4 · **90+: 2** | to 90, nothing after |
| **GK Positioning** | only `GK_ErrorExclusionRangeVsAttribute` 2.5 / 3 / 3.5 (30 / 70 / 95) | most positioning logic is not attribute-keyed | low value for a manual keeper [ANALYSIS] |
| **GK Kicking** | not found (goal-kick distance) | – | Far Throw gate (80) |
| Reactions | 11 % of GK OVR; GK PlayStyle boosts add +5 / +15 | – | – |

Unnamed curves that could be Reflexes or Diving: save animation time ratio 1.4 (≤ 40) → 1.2 (70) → 1.1 (100); launch indecision (2.5) [GAME].

### 3.2 Height and weight changes to GK attributes [GAME, `height_weight_impact`]

| Change from archetype default | GK Diving | GK Handling | GK Reflexes | Also |
|---|---|---|---|---|
| Taller | + | − | + | Sprint, Jumping, Strength + ; Accel, Agility, Balance − |
| Lighter | + | − | + | Accel, Sprint, Agility + ; Balance, Jumping, Strength − |

Step sizes: 1–4 cm away from default = 1 point, 5–8 = 2, 9–12 = 3, 13–14 = 4; weight 1–8 kg = 1, 9–16 = 2, 17–20 = 3. Whether live Clubs uses this on-disk table is **Not found**; the create screen shows the real result [GAME].

---

## 4. GK PlayStyles that exist in FC 27 [GAME]

Six GK PlayStyles, IDs 30–35. In-game names from `loc/eng_us`; code names from the exe.

| ID | In-game name (code name) | Unlock (on disk) | Data effect, PS / PS+ | Signature of |
|---|---|---|---|---|
| 30 | **Far Throw** (`GOAL_KEEPER_LONG_THROWER`) | Vision 75, Long Pass 75, GK Kicking 80 | throw 45 / 50 (base 40); driven-throw ratio 0.33 / 0.66 | – |
| 31 | **Footwork** (`GOAL_KEEPER_SAVE_WITH_FOOT`) | Agility 80, Balance 80, GK Reflexes 75 | curve 0 → 0.63 / 0 → 1.0 (low-shot saves; EA text: better against low trajectory shots); foot-save boost Reflexes and Reactions +5 / +15 | Sweeper Keeper (1) |
| 32 | **Cross Claimer** (`GOAL_KEEPER_COMES_FOR_CROSSES`, `PunchClaimer`) | Jumping 80, Strength 80, GK Pos 75 | contact, angle, punch power, error, cross acceleration ≈ 0.70 / ≈ 1.0; command resend 50 / 60 and 60 / 80 ticks; boost GK Pos, Reflexes, Diving, Reactions, Handling +5 / +15 | Sweeper Keeper (2) |
| 33 | **1v1 Close Down** (`GOAL_KEEPER_RUSHES_OUT_OF_GOAL`, `RushOut`) | Accel 80, Agility 75, Aggression 80 | rush error reduction 0.71 / 1.0; accel boost +0.2 / +0.35; human-keeper rush accel ×1.25 / ×1.5; boost GK Pos +5 / +15, Accel and Sprint +25 / +50; EA text: better reads of close shots | – (Spider specialization gives PS+) |
| 34 | **Far Reach** (`GOAL_KEEPER_FAR_REACH`) | Agility 80, Reactions 80, GK Diving 75 | save score 0.71 / 1.0; contact 0.71 / 1.0; human dive-box ×1.1 / **×1.3**; boost +5 / +15 to five GK attributes | Shot Stopper (1) |
| 35 | **Deflector** (`GOAL_KEEPER_DEFLECTOR`) | Strength 75, GK Diving 80, GK Reflexes 75 | parry angle control 0.72 / 1.0; parry power up; EA text: parries to safer areas | Shot Stopper (2) |

- Quick Reflexes (FC 25 and earlier) is gone; only a leftover boost asset remains (`gkquickreflexes`) [GAME].
- Unlock thresholds and signatures above are the on-disk squad DB. For Clubs costs and specializations, the on-disk data did **not** match live Clubs, so treat unlocks as on-disk values [GAME; caveat from PLAYSTYLES.md].
- Clubs **specializations** for keepers (live, Pro Clubs HQ): Shot Stopper → Shot stopper+ (Cross Claimer+), Octopus (Deflector+), Spider (1v1 Close Down+); Sweeper Keeper → Sweeper keeper+ (Far Throw+), Launcher (Long Ball Pass+), Extra (Press Proven+). A specialization PS+ **replaces** one signature PS+, it does not add one [COMMUNITY: Pro Clubs HQ; USER confirmed]. Details and requirements in `GK_BUILDS_COMPETITIVE.md`.

---

## 5. What VPG bans, and why it matters for keepers [VPG-DATA rules post]

Source: VPG Europe Rules post (slug `VPG-Europe-Rules-NEW`), section 12 "Player heights & PlayStyle restrictions – FC27", read through the VPG public API by the competitive-scene thread, 2026-11-03.

| Tier | Banned PlayStyles (silver and gold) | GK-relevant |
|---|---|---|
| **Esports Premier** | Far Reach, **Rush Out**, Bruiser, Block, Anticipate, Intercept | Far Reach, Rush Out (= 1v1 Close Down) |
| **Elite Pro, Elite A, B, C, UK Premier, UK Elite** | Far Reach, Bruiser, Block, Intercept | Far Reach only; **Rush Out is allowed** |
| Championship and below, UK Championship and below | none | – |
| Heights, all paid leagues | GK 192 cm (6'4"), CB 187 cm, others 182 cm | GK cap |

- **Naming:** VPG says "Rush Out"; FC 27 shows it as **1v1 Close Down**. Same PlayStyle, ID 33 [GAME loc + exe names; ANALYSIS].
- **Conflict note:** the collection's conventions list Rush Out among "VPG Premier" bans. That is right for Esports Premier, but UK Premier keepers may legally use 1v1 Close Down. Logged in `_meta/CONFLICTS.md`.
- Other VPG communities: VPG World Cup bans Far Reach, Bruiser, Block; VPG Balkan Premier bans Far Reach, Bruiser, Block, Intercept "for all outfield and goalkeeper builds"; VPG Spain bans Far Reach (Largo Alcance), Bruiser, Block, Intercept. All of them cap GK height at 192 cm [VPG-DATA rules posts, same pull].
- **What the bans remove** [GAME + ANALYSIS]:
  - Far Reach+ would add ×1.3 to a human keeper's dive box and save score up to 1.0. Without it, a placed shot 2.5 m+ away from a set keeper is harder to reach. That is exactly the shot the save model rewards.
  - 1v1 Close Down+ would add ×1.5 rush acceleration and +50 Accel / Sprint while rushing. Without it (Esports Premier), a keeper sprinting out to a runner arrives later. In our footage keepers still rush, and rushing is the biggest single route to goals against them (see `HOW_HUMAN_KEEPERS_GET_BEATEN.md`).
  - Signature problem: **Far Reach is the Shot Stopper's first signature.** See `GK_BUILDS_COMPETITIVE.md` §2 for what that means for archetype choice.
- Rule-enforcement detail: heights and perks must be recorded on request (before half-time); using a banned PlayStyle can mean a default loss [VPG-DATA rules post].

---

## 6. The 192 cm cap and its effects

| Archetype | Height default (range) | Weight default (range) | Effect of the 192 cm cap |
|---|---|---|---|
| Shot Stopper | 188 (179–197) cm | 90 (80–100) kg | Can go +4 cm over default; taller = Diving and Reflexes up, Handling down (1 step) |
| Sweeper Keeper | **192** (184–200) cm | 90 (80–100) kg | Cap = default: no height change possible upward; loses the 193–200 cm range |

[GAME `cm_min_max_attributes`; ranges match Pro Clubs HQ [COMMUNITY]]

- **Attribute effect at 192 cm, 80 kg** (the master build's choice) [GAME table, as computed in the master research doc]:
  - Shot Stopper: Diving +3, Reflexes +3, Handling −3; Accel +1, Sprint +3, Agility +1, Balance −3, Jumping −1, Strength −1.
  - Sweeper Keeper: Diving +2, Reflexes +2, Handling −2; Accel, Sprint, Agility +2; Balance, Jumping, Strength −2 (all from the weight).
- **Animation cost:** height slows every animation slightly: ×1.007 at 192 cm vs ×1.000 at ≤ 170 cm (men's curve; `ATTR_AnimationPlaybackTimeRatioScaleByHeight`). That is about 0.7 % slower, small [GAME].
- **Reach:** a direct height-to-dive-reach curve was **not found** in the files read. Taller most likely means a bigger body and reach in the physics rig, but this is unmeasured [ANALYSIS].
- **Against outfielders:** the cap leaves the keeper the tallest player on the pitch (CBs 187 cm, others 182 cm), so on crosses and corners he has a reach and height edge over every attacker [ANALYSIS from the rule].
- **Practical result:** every top VPG keeper sits at or near 192 cm (one lobby card read: OGM's MENTX, 192 cm, 90 OVR, in a weaker match) [VOD n=1]. Choosing less than 192 cm only makes sense to buy agility (Shot Stopper) and has not been seen [ANALYSIS].

---

## 7. What changed from FC 26 (history, labelled)

| Area | FC 26 | FC 27 | Source |
|---|---|---|---|
| Manual GK movement speed | cut hard by the FC 26 Holiday Update | the cut values are in the FC 27 data (max speed 0.05) | [EA, FC 26] + [GAME] |
| Rush To Center | removed from open play in FC 26 Holiday Update | `EnableGKRushChargeToCenter` False | [EA, FC 26] + [GAME] |
| First-time shots vs keepers | FC 26 TU 1.2.0 "reduced overcommitting to one side on far post first-time shots"; Holiday Update fixed keepers that "react poorly to first time shots" | no FC 27 note yet | [EA / FUTWIZ, FC 26] |
| Dive pre-set, Reaction Dive On Demand, dive indicator | introduced or described in the FC 26 Deep Dive | same controls in FC 27 strings; pre-set 32 ticks | [EA, FC 26] + [GAME] |
| GK PlayStyles | Quick Reflexes removed in FC 26 | still absent; Rush Out shown as "1v1 Close Down" | [GAME] |
| FC 27 balance patches | – | TU 1.0.1, 1.0.4 and 1.1 had no gameplay balance changes; TU 1.2 due mid-November; EA is "assessing ... goalkeeper positioning" | [EA, October Dev Notes, https://www.ea.com/en/games/ea-sports-fc/fc-27/news/fc27-october-gameplay-developer-notes, 2026-10-28] |
| FC 27 Gameplay Deep Dive (July) | – | no goalkeeper section found; focus on defending | [EA, https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive] |

Community complaints (EA forums, FC 26 Clubs) that manual keepers were "too OP" led to the Holiday nerf; they are FC 26 opinion and carry no weight here [COMMUNITY, FC 26].

---

## Confidence and gaps

- **High:** the save-difficulty weights, attribute curves, PlayStyle effect values and VPG rule text are read directly from files or the rules post.
- **Medium:** that `be_a_goalkeeper` is the asset used for human keepers in Clubs (strongly implied by its name, not proven in code); x-axes of several curves.
- **Unknown:**
  - which keeper behaviour (Normal / Sweeper / Conservative) or assist level human VPG keepers use;
  - whether AI launch-error assets affect a human dive at all;
  - the GK Kicking curve; a height-to-reach curve;
  - what live Clubs uses for PlayStyle unlocks (on-disk values may differ);
  - what TU 1.2 (mid-November) will change in "goalkeeper positioning". Re-check this file after TU 1.2.
- **Conflicts logged:** Rush Out ban scope (Esports Premier only, not all "Premier" tiers); the master doc's recommended Shot Stopper build uses Far Reach+, which VPG bans (see `GK_BUILDS_COMPETITIVE.md`).
