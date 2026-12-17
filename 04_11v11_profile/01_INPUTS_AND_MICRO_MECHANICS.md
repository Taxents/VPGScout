# 01 — Complete FC 27 11v11 Inputs & Micro-Mechanics Catalog

Every input below is grounded in **FC 27 TU 1.3.0 game-engine mechanics** (`01_mechanics/`) and cross-verified directly against **two live DualSense controller overlays** recorded in competitive VPG matches on Dec 3, 2026 (`ELITE-01` ST POV `guaristiki11` and `ELITE-02` Human GK POV `NUFC_CHARLIE`).

> **Notation Convention**: Controls are listed as **`PlayStation / Xbox`** (`Classic` layout; `Alternate` swaps `Square/X` Shoot and `Circle/B` Cross/Lob). Structured machine-readable version lives in [06_data/structured/input_catalog.json](file:///c:/Users/taxen/Documents/FC%2027%20RESEARCH/06_data/structured/input_catalog.json).

---

## 1. Movement, Ball Control & Dribbling (Post-TU 1.3.0)

| Technique | PS / Xbox Input | Exact 11v11 Purpose & Mechanical Reality | Coaching Cue / Common Error |
|---|---|---|---|
| **Left-Stick (LS) Dribbling** | `LS` (no sprint) | Core ball manipulation; **buffed for 180–187 cm builds in TU 1.3.0**. Keeps shortest touch interval for instant pass/shot cancellation. | **Error**: Holding `R2/RT` during reception causes heavy knock-on touches into pressing Maestros. |
| **Sprint Burst (Tap, Never Hold)** | Short `R2 / RT` bursts (0.5–2.0s) | Verified on `guaristiki11` live overlay: top 11v11 players **pulse `R2/RT`** to explode past a marker or into a seam, then immediately release. | Holding `R2/RT` continuously drains stamina below 50% by 70' (no subs!) and destroys turning radius. |
| **Agile / Strafe Dribbling** | `L1 + LS` / `LB + LS` | Tight face-up micro-turns in congested midfield/box pockets. Opens passing lanes without surrendering ball security. | Use before firing `R1+X` bounce passes out of a 2v1 press trap. |
| **Controlled Sprint (`Technical+`)** | `R1 + LS` / `RB + LS` | Higher-speed curved dribbling with tight touch cadence (`ELITE-01` `71:54` triggers `Quick Escape`). Ideal for half-space ball carriers (`Magician`, `Maestro`, `Finisher`). | Do not run straight into a 90+ PHY `Boss` CB; curve diagonally around his jockey hip. |
| **Shielding / Post-Up** | Hold `L2 / LT` | **Massively stronger post-TU 1.3.0** (smaller defenders cannot cheaply bump taller/heavier players from behind). Essential for 182 cm `Finisher` ST (`Absko` 88% dribble rate in EP-02) and `Target` WMs. | Hold `L2` as the ball arrives back-to-goal to absorb the CB's lunge, then release into a 1-touch layoff. |
| **Knock-On / Heavy Touch** | `R2 + RS flick` / `RT + RS flick` | Only usable in **open grass behind a high line** (`95–98 PAC` wide runners). | **Nerfed in TU 1.3.0** for sequential spam — never use in tight corridors. |
| **First-Touch Cushion (`First Touch+`)** | Release `R2`, light `LS` directional exit | Prevents ball bounce on driven `R1+X` / `Pinged Pass+` receptions. `First Touch+` on `Finisher` ST/WM turns hot vertical balls into instant shooting stances. | Aim `LS` away from the CB's stepping shoulder *before* the ball reaches your feet. |
| **Fake Shot / Pass Stop** | `Circle→X` or `Square→X` / `B→A` or `X→A` | Freezes over-committing defenders or human GKs rushing out; `Scoop Turn` variant (`4★+ SM`) creates instant diagonal angle inside the box. | One crisp fake beats a lunging CB; chaining 3 skills gets tackled by the cover CB in 11v11. |
| **High-Value 11v11 Skill Moves** | `RS` flicks (`Ball Roll`: hold `RS` 90°; `Elastico`: `5★`; `Heel-to-Heel`; `Stepover`: `RS` Fwd→Side + `R2` exit) | In 11v11, skill moves are **angle-creation tools**, not 1v4 FUT dribble chains. **Ball Roll** shifts the pass/shot lane 1 yard around a blocking CB or sets up a GK wrong-foot. | **Post-TU 1.3.0**: Abandon right-stick flick-up spam (slower exit speed + weaker chains). |

---

## 2. Passing & Crossing (The 11v11 Engine)

| Pass Type | PS / Xbox Input | Speed / Trajectory & PlayStyle Synergy | Primary 11v11 Tactical Use |
|---|---|---|---|
| **Standard Ground Pass** | `X / A` | Clean, controlled 1-touch bounce passes inside 10–15 yards. | ST→CM wall passes, safe CB↔GK circulation, close box cutbacks. |
| **Driven Ground Pass** | `R1 + X` / `RB + A` | **#1 passing input in competitive 11v11**. Amplified massively by **`Pinged Pass+`** (on Triple-Maestro midfielders). Zips past human interceptors before they can close the lane. | CB vertical exits into Maestro feet (EP-01), midfield line-breaks into ST (EP-02/03), hard 6-yard cutbacks. |
| **Standard Through Ball** | `Triangle / Y` | Leads a human runner into open space (`Semi` assist recommended in settings). | Threading wide half-space runners (`ELITE-01` `34:41`). Requires reading the **human runner's stride**, not waiting for AI cues. |
| **Lofted Through Ball** | `L1 + Triangle` / `LB + Y` | High-arc ball over a stepping defensive line. Supercharged by **`Long Ball Pass+`** (Maestro signature). | **Punishing high lines on transition** (`ELITE-01` `15:26` CDM→LM goal) and diagonal wing-to-wing switches. |
| **Threaded / Precision Ground Pass** | `R1 + Triangle` / `RB + Y` | Faster, flatter through-ball splitting tight CB/FB seams. | Slipping a diagonal runner through a compact 5-3-2 mid-block. |
| **Double-Tap Ground / Through Pass** | Double-tap `X/A` or `Triangle/Y` | Slight knee-height hop that clears sliding tackles and low manual jockey legs. | Tight central layoffs and near-post cutbacks across sliding CBs. |
| **Lob Pass / Cross-Field Switch** | `Square / X` (3–3.8 bars) | Full-width switch from flank to flank (`Long Ball Pass+` eliminates float time). | Stretching `3-4-2-1` / `5-3-2` blocks horizontally (`EP-02`) and GK long goal kicks to `Target` WMs (`ELITE-02`). |
| **Whipped / Far-Post Cross** | `Square / X` (or `R1+Square` driven low cross) | **Signature Season 3 weapon**: deep far-post cross from `Target`/`Finisher` LM to opposite `Target` RM crashing the back post (`EP-02` `58:15`). | Deliver *before* the weak-side defender recovers into the 6-yard box; aim far post away from the human GK's catch radius. |
| **Pass / Shot Cancel (Super Cancel)** | `L2 + R2` / `LT + RT` | Cancels queued pass/shot animations and unlocks free manual off-ball running (`Super Cancel` breaks sticky rails on loose balls & aerials). | **Mandatory elite 11v11 skill**: cancel telegraphed passes when a human defender steps into the lane; use off-ball to fight for 50/50 headers. |

---

## 3. Finishing & Shooting vs. Human Goalkeepers (Post-TU 1.3.0)

> **TU 1.3.0 Reality**: Near-post and extreme-angle shooting was heavily nerfed while human GK angle-holding was buffed. **NEVER evaluate a shot by FUT logic — evaluate by human GK displacement & `RS` pre-read state.**

| Finish Type | PS / Xbox Input | Optimal 11v11 Situation | Why It Beats Human GKs |
|---|---|---|---|
| **Across-Body Driven / Low Driven** | `Circle / B` (2–2.8 bars; tap/low-charge or `Low Driven+` on `Finisher`) | Diagonal half-space entry (`EP-03` `14:05`, `ELITE-01` `34:41`). | Fastest time-to-corner; punishes GKs who stay central or pre-lean near post. |
| **First-Time Cutback Sweep** | Early `Circle / B` before ball arrives | Lateral 6-yard cutback or square pass (`EP-01` `55:35`, `EP-03` `61:48`, `ELITE-01` `30:31`). | **Highest-xG finish in 11v11**: lateral ball travel breaks GK `L1` positioning and leaves zero time to set an `RS` anticipation dive. |
| **Finesse Shot (`Finesse Shot+`)** | `R1 + Circle` / `RB + B` | Inside-foot edge-of-box or far-post curler (`Magician` STs like `guaristiki11`). | High bend around recovering CBs; **only effective if GK is slightly off-angle or late moving** (predictable far-post finesses get caught by `RS` pre-reads). |
| **Wrong-Foot Delay / Near-Post Bait** | Pause 0.2s or Ball Roll → shoot opposite GK weight shift | 1v1 or box-edge face-up vs aggressive pre-reading human GK (`ELITE-02` `61:58`). | Forces human GK to commit their yellow-green **`RS` anticipation arc** early, leaving the opposite corner 100% open. |
| **Back-Post Header / Volley** | `Circle / B` (manual timing on far-post cross) | Twin `Target` wingback overload (`EP-02` `58:15`). | Attacks the blind side of both CBs and GK; 182 cm / 94 PHY `Target` wins the aerial duel cleanly. |
| **Chip Shot** | `L1 + Circle` / `LB + B` | Only when human GK holds `Triangle/Y` (Rush) early from >8 yards out. | Punishes over-eager GK rushing; avoid if GK uses late-rush smother (`EP-01` `45:06`). |
| **Power Shot** | `L1 + R1 + Circle` / `LB + RB + B` | Rare in 11v11 (long wind-up gets blocked by human CBs; turn `Power Shot Zoom OFF` in settings as seen in `EP-01`). | Only viable with completely uncontested space at 22+ yards. |

---

## 4. Defending & Out-of-Possession Inputs (All-Human 11v11)

| Defensive Action | PS / Xbox Input | Exact 11v11 Execution & Physics | Critical Warning |
|---|---|---|---|
| **Manual Jockey** | Hold `L2 / LT` + `LS` | **Primary defensive input for every outfield role**. Locks defensive stance, improves manual interception radius, and lets you mirror attacker cuts. | Verified on `EP-01` (CB) & `ELITE-01` (ST): hold `L2` to screen passing lanes even when pressing high. |
| **Speed Jockey** | Hold `L2 + R2` / `LT + RT` + `LS` | Fast lateral recovery while keeping defensive posture to stay hips-square with 95+ Pace runners. | Release `R2` the instant the attacker slows down, or you will overrun the cutback. |
| **Standing Tackle** | `Circle / B` (Classic) | Manual lunge win. Post-TU 1.3.0, **side-barge penalties in the box were reduced**, making clean hip-to-hip tackles safer when timed right. | Never spam `Circle` from behind — miss-timed lunges freeze you for 0.8s while the attacker breaks clean. |
| **Shoulder Challenge / Seal-Out** | `X / A` (Advanced Defending) | Uses Physical/Strength (`Boss` CB 90–95 PHY) to shoulder attackers off the ball side-by-side. | **TU 1.3.0**: Ineffective from *behind* against taller/heavier players (`Target`/`Finisher`). Must get level hip-to-hip first. |
| **Slide Tackle** | `Square / X` | Emergency last-ditch lane block or touchline recovery (`Slide Tackle+` available via `Boss` specialization). | Use primarily to block **cutback passing lanes** across the 6-yard box or desperate breakaway denials. |
| **Super Cancel (Off-Ball Defense)** | `L2 + R2` / `LT + RT` | Breaks game lock-on when chasing a lofted `Long Ball Pass+` diagonal or fighting a `Target` player for aerial position. | Crucial for CBs defending back-post crosses (`EP-02` `58:15`). |
| **Clearance (Emergency)** | `Circle / B` or `Square / X` (defensive third) | Instant no-touch clearance during 6-yard corner scrambles (`EP-02` `70:23` conceded due to failed clean clearance). | Do NOT press `X/A` pass inside a packed 6-yard box under corner pressure. |

---

## 5. Human Goalkeeper Controls (Be-A-GK — Verified Live on HUD in ELITE-02)

Captured verbatim from `NUFC_CHARLIE`'s live FC 27 TU 1.3.0 Be-A-GK HUD + DualSense overlay:

### Open-Play Be-A-GK Bindings
| Action | PS / Xbox Input | Optimal Competitive 11v11 Technique |
|---|---|---|
| **Auto Position** | Hold `L1 / LB` | Hold during midfield/flank circulation to stay glued to the mathematical bisector arc. **Release `L1` inside 25 yards** to micro-step manually with `LS` and avoid getting frozen by cutbacks. |
| **Dive Direction / Anticipation Pre-Set** | `RS` (flick or hold quadrant) | Holding/aiming `RS` displays the **yellow-green anticipation arc** around the GK's feet. **Best practice**: snap `RS` into the shot quadrant *at ball strike* (`ELITE-02` `38:39`, `79:58`). Avoid early pre-loading unless point-blank (`61:58` conceded directly to an early low-left pre-load). |
| **Reaction Save Modifier** | `R1 / RB` | Modifies close-range reflex/foot saves (`Footwork+` / `Deflector+` synergy). |
| **Sprint** | `R2 / RT` | Rapid lateral repositioning across the 6-yard box on switches or cutbacks. |
| **Rush** | Hold `Triangle / Y` | Sprint directly at breakaway attacker or loose ball. **Elite cue (`EP-01` `45:06`)**: delay rush until the striker takes a heavy setup touch — early rushing gets chipped or squared past. |
| **Grab Ball / Catch** | `X / A` | Clean claim on crosses and loose balls in the 6-yard box (`Cross Claimer` silver). |
| **Punch** | `Square / X` | High-reliability aerial clearance during crowded in-swinging corners. |
| **Toggle Overlay** | `R3` | Toggles on-screen control legend. |

### Set-Piece GK Bindings (Verified On-Screen)
- **Defensive Corners**: `LS` = Move GK (step **~2 yards off the line, front-center of 6-yard box** as in `ELITE-02` `77:14` to deter near-post Avoidance headers) | `L2/LT` = Shielding | `L1/LB` = Avoidance | switches to live Dive/Grab/Punch HUD on kick.
- **Goal Kicks**: `L1/LB` = Push Team Upfield | `R1/RB` = Call Team Short | `X/A` = Ground Pass | `Square/X` = Lob Pass (use full-power `Square` to a `Target` wide player under high press / late fatigue to prevent short-kick turnovers like `EP-01` `55:35`).

---

## 6. Set-Piece Outfield Inputs (Corners & Free Kicks)

- **Attacking Corner Delivery (Verified Live in `ELITE-01`)**:
  1. Select **`Inside of Foot Curled`** (`RS` slightly low-outer for whipped dip into the 6-yard box).
  2. Aim arc onto the **front-center 6-yard line** with `LS` (or far post if human GK rushes aggressively).
  3. Charge **`~3.2–3.5 bars` of `Square / X`**.
- **Attacking Corner Box Runners (`EP-01` `31:13`)**:
  - Use **`L1 / LB` (Avoidance)** to slip around body-blocking defenders into the near-6-yard pocket, combined with **`L2+R2` Super Cancel** to attack the drop zone aggressively.
- **Direct Free Kicks (`EP-01` `75:35`)**:
  - Aim over the outer-edge of the wall with **`LS`**, apply **inside-foot curl** with **`RS`**, and punish human GKs who pre-cheat toward the far post by bending back over the wall into the near top corner.

---

## 7. Competitive Settings Baseline (Observed in `EP-01`)
- **Preset**: `Competitive` (mandatory online).
- **Camera**: `Co-op` (e.g., `Height 1, Zoom 20` or `Height 20, Zoom 0` depending on role) or `Tele Broadcast` for outfielders; **`Pro` (Be-A-GK)** for human GKs.
- **Power Shot Zoom**: `OFF` (prevents camera disorientation in 11v11).
- **Through Pass Assistance**: `Semi` (balances leading human runners with trajectory accuracy).
- **Save UI / Trainer**: `Save UI ON` for GK; clean pitch radar at bottom-center with high-contrast kit colors.
