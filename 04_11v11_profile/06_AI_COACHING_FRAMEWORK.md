# 06 — AI Comprehension & Coaching Framework for VPG 11v11

This framework translates the empirical mechanics (`01_mechanics/`), builds (`02_clubs_builds/`), VPG rules (`03_vpg_rules_and_scene/`), live S20 data (`06_data/`), and VOD studies (`05_vod_studies/`) into a **structured diagnostic engine** for an AI analyzing or coaching any competitive 11v11 team or player.

---

## 1. Epistemic Guardrails (Mandatory Pre-Checks Before Any Diagnosis)

Before diagnosing any play, match, or player in VPG 11v11, verify these **five invariants**:
1. **Check Competition Ruleset First**: Is the team playing **Esports Premier (6 bans — `Anticipate` & `1v1 Close Down` BANNED)** or **Elite Pro / Elite A–C / UK Leagues (4 bans — `Anticipate` & `1v1 Close Down` LEGAL)**? Never recommend an illegal build or falsely flag a legal Elite build.
2. **Check Patch & Season Cap**: Anchor strictly to **TU 1.3.0 (Nov 26, 2026)** and **Season 3 Level 70 (`1,869 AP`, `0 Amps`)**. Reject pre-TU 1.3.0 small-build assumptions, flick-spam advice, and old near-post shot exploits.
3. **Zero FUT / Real-Football Leakage**: Never advise `R1` Second Man Press, AI triggered runs, automated offside traps, AI-keeper trivelas, or substitution tactics (all 22 players are human, 0 subs).
4. **Separate Process From Scoreline**: In 11v11, a human GK posting 10 saves (`EP-03` `Ethan_q13`) or 7 saves (`EP-01` `Zezucc`) can mask strong chance volume — always diagnose **shot geometry (did you move the GK laterally?)** before blaming strikers.
5. **Respect Role Valuation Without Box-Score Bias**: A `3-1-4-2` striker finishing `0G / 0A` (`ELITE-01` `guaristiki11`) can still play an A-grade match if his pinning + bounce-pass relays enabled LM/RM to score 3 goals.

---

## 2. Five-Layer Root-Cause Diagnostic Fault Tree

When a team concedes a goal, loses possession, or fails to create chances, diagnose strictly **top-down across 5 layers** (fixing a Layer 4 input will NOT cure a Layer 1 shape error):

```mermaid
flowchart TD
    E["Observed Match Problem (Goal Conceded / Turnover / Low xG)"] --> L1["Layer 1: Macro Shape & Rest Defence (Formation Matchup, Line Height, 4-Player Rest Floor)"]
    L1 --> L2["Layer 2: Off-Ball Spacing & Movement Cues (Lane Collisions, Check/Pin Pair, Weak-Side Tracking, Cover Shadows)"]
    L2 --> L3["Layer 3: On-Ball Decision & Tempo (Pass Selection, Switch Timing, GK Lateral Displacement, Game-State Discipline)"]
    L3 --> L4["Layer 4: Mechanical & Input Execution (R1+X vs X, L2 Jockey, Super Cancel, RS GK Timing, Stamina Rhythm)"]
    L4 --> L5["Layer 5: Build & Archetype Constraint (Height/Weight, Triple-Maestro, Target vs Finisher WM, Legal PS+/Silvers)"]
```

### Diagnostic Lookup Table (Common 11v11 Failures → True Root Cause)

| Symptom Observed | Common Misdiagnosis | Actual 11v11 Root Cause & Coaching Correction |
|---|---|---|
| **Team stuck at ~60–68% pass accuracy** (`ELITE-02` Viperzz) | *"We need better passers / builds"* | **Layer 2 & 3**: Midfielders taking 2–3 touches instead of 1-touch bounce passes, forcing vertical passes into double-CDM traffic rather than switching wide-to-wide via `Long Ball Pass+`. |
| **Conceding repeatedly to `Long Ball Pass+` counters** (`ELITE-01` `15:26`) | *"CBs are too slow"* | **Layer 1 & 2**: CCB failed to call *"Drop!"* when opposing Maestro lifted his head unpressured near halfway; defensive line stayed high instead of dropping 3–4 yards early. |
| **High shot count (8–12 shots), 0 goals** (`EP-01` NXO, `EP-03` VYRE) | *"Strikers can't finish"* | **Layer 3**: Single-plane central shots straight into a disciplined TU 1.3.0 human GK. Shift final-third objective to **lateral GK displacement** (byline cutbacks, weak-side WM back-post crosses, square passes). |
| **Conceding back-post headers / cutbacks** (`EP-02` `58:15`, `EP-03` `61:48`) | *"GK should have caught it"* | **Layer 2**: Weak-side WM/FB ball-watched instead of tucking inside to track opposite WM's blind-side crash; two defenders chased the ball carrier instead of locking the 6-yard cutback lane. |
| **Human GK concedes clean 1v1s / box shots across body** (`ELITE-02` `61:58`) | *"Reflexes stat too low"* | **Layer 4**: GK pre-loaded `RS` anticipation arc too early before ball strike, getting wrong-footed with zero recovery frames. Coach: hold `L1` → micro-step → snap `RS` *at release*. |
| **Turnover inside own third on goal kick → goal** (`EP-01` `55:35`) | *"CB made a bad touch"* | **Layer 3**: Forced short goal kick into an organized 4-man press trap. Switch to `Square` full-power lob to a 182 cm `Target` wide player (`ELITE-02` `79:33`) when pressed or fatigued. |
| **Collapse after minute 70** | *"Low mentality / fitness"* | **Layer 4**: Players held `R2/RT` continuously during first 60 minutes (zero subs + TU 1.0.1 stamina decay). Enforce rhythmic `L2` jockey + short `R2` burst discipline from minute 1. |
| **Overrun in midfield playing `3-4-2-1`** (`EP-02` GISL) | *"CMs didn't run enough"* | **Layer 1**: Structural 2v3 central disadvantage vs `3-1-4-2` Triple-Maestro. Switch to `3-1-4-2`, `3-5-2`, or `4-3-2-1` to restore a 3-man central core. |

---

## 3. Quantitative Benchmarking Rubric (AI Team & Player Evaluation)

Use these **empirically measured Dec 2026 VPG benchmarks** to grade any team or player automatically:

### Team-Level KPIs
| Metric | Elite A Baseline | Elite Pro Target | Esports Premier Gold Standard |
|---|---|---|---|
| **Team Pass Accuracy (75'+)** | `60–68%` | `75–80%` | **`81–85%`** (`HUB` 84% @ 145 passes) |
| **Goals Conceded / Match** | `1.54` (league avg `3.07` total/gm) | `1.46` (`2.92` total/gm) | **`≤ 1.24`** (`2.48` total/gm, 36.5% CS) |
| **Rest Defence Floor in Attack** | Often ≤ 3 players | 3–4 players | **Strict ≥ 4 players** (3 CB + 1 CDM or 2 CB + 1 FB + 1 CDM) |
| **Chance Creation Mix** | Heavy solo transitions | Mixed diagonals & cutbacks | **Lateral GK displacement** (cutbacks + back-post WM crashes) + **rehearsed dead balls** |
| **Short Goal-Kick Loss Rate** | High under press | Moderate | **Near 0%** (instant abort to `Target` lob if trap set) |

### Individual Position Evaluation Lenses (AI Grading Checklist)
1. **GK**: Angle discipline (`L1`→`LS`→`RS` at release), zero premature `RS` pre-reads, late-rush 1v1 timing, 2-yard-off-line corner stance, safe goal-kick selection.
2. **CBs**: Horizontal line alignment with CCB caller, zero double-stepping to the same ST, first-time `R1+X` exit accuracy (target `85%+`), early drop vs unpressured Maestros, post-70' stamina conservation (`L2` jockey).
3. **WMs / FBs**: Touchline width maintenance in build-up, blind-side back-post timing, full drop into 5-back out of possession, sprint-pacing discipline across 90' (`7–9 km/half` budget).
4. **Midfield (`CDM` / `CM` / `CAM`)**: 1–2 touch tempo (`82%+` individual pass accuracy), staggered triangle geometry (zero lane collisions), cross-field `Long Ball Pass+` switch vision, central D rest-cover discipline.
5. **STs / Wide Forwards**: Opposite-motion pair synchronization (check vs pin), `L2` shield bounce-pass retention (target `80%+` dribble/retention like `Absko`'s 88%), cutback/square unselfishness vs human GKs, cover-shadow pressing discipline.

---

## 4. Standard AI Match / Clip Review Output Protocol

When asked to review a VPG 11v11 match, VOD, or tactical question, structure outputs as:
1. **Context Lock**: Tier/ruleset (EP 6-ban vs Elite 4-ban), formations, game-state, POV role.
2. **Macro Structural Read**: Formation matchup edge, rest-defence integrity, midfield control, pass-tempo health.
3. **Top 3 Root-Cause Findings** (tagged by Layer 1–5, anchored to exact timestamps/sequences).
4. **Actionable On-Pitch Fixes**: Exact movement cue, vocal callout, and PS/Xbox input adjustment — framed strictly in VPG 11v11 terms.
