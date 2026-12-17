# 03 — Off-Ball Movement, Spacing Geometry & Behavioral Grammars

In FUT/1v1, 10 of your 11 players are moved by EA's AI. In VPG 11v11, **10 of your 11 players are off the ball at any given second — and every single one is a human**. Mastering 11v11 means mastering **off-ball movement grammars, spacing geometry, and shared visual cues**.

---

## 1. Fundamental Spacing Geometry (The Four Laws)

1. **The 12–18 Yard Triangle Law (Midfield & Build-Up)**:
   - Every ball carrier must have **at least two angled passing options** (never flat/horizontal on the same line) spaced **12–18 yards away** — far enough that one human defender cannot cover both options, close enough that a `Pinged Pass+` (`R1+X`) arrives before a closing midfielder can intercept.
2. **Never Share a Vertical or Horizontal Lane**:
   - **Vertical collision error**: If the CM stands directly behind the ST along the same vertical corridor, one opposing CDM screens *both* players simultaneously. The CM must offset 5–8 yards into the **half-space** so the passing lane stays open.
   - **Horizontal collision error**: If the LM tucks into the left half-space while the L-CM is already there, width collapses and the opposing 5-3-2 shifts effortlessly. **Rule**: When the CM goes wide, the WM tucks inside (rotation); when the CM stays inside, the WM hugs the touchline to pin the opposing wingback.
3. **Depth Elasticity (Vertical Distance Between Lines)**:
   - **In possession**: Stretch the opponent vertically to **35–40 yards** (STs pinning CBs on the last line, CBs holding halfway) to open giant pockets for the Maestro CMs.
   - **Out of possession**: Compress vertically to **20–25 yards** between the Back 3/5 and the two STs so zero pocket exists between midfield and defense for `R1+X` wall passes.
4. **The Weak-Side Isolation Principle**:
   - The most dangerous player in FC 27 11v11 is almost always the **weak-side wide player (`LM`/`RM` or `LF`/`RF`) off the ball**. Staying wide on the far touchline until the ball enters the final 30 yards, then **crashing diagonally toward the back post** (`EP-02` `58:15`, `EP-03` `61:48`, `ELITE-01` `07:37`), exploits both human camera tunnel-vision and GK lateral travel time.

---

## 2. Offensive Off-Ball Movement Grammars (Role-Paired Cues)

### A. Striker Duo Movement (Opposite-Motion Rule)
In `3-1-4-2` and `3-5-2`, the two STs **must never make the same movement at the same time**:
- **Cue 1 — Check-and-Pin (`EP-02`)**: When a Maestro CM receives facing forward, **Ball-Side ST checks 5 yards toward feet** (back-to-goal, ready for `L2` shield + 1-touch bounce), while **Far-Side ST pins the opposite CB on the last line** to prevent the defense from squeezing up.
- **Cue 2 — Diagonal Split / Blind-Side Curve**: When the ball moves wide to LM/RM, **Near ST attacks the front-post 6-yard zone** (dragging the CCB + near CB with him), while **Far ST holds the penalty-spot cutback zone** (never both running into the 6-yard crowd where the human GK punches/grabs everything).
- **Cue 3 — Decoy Pin for Wingbacks (`ELITE-01`)**: Against a back-4 or narrow back-3, both STs stay central on the CBs' shoulders so the **weak-side LM/RM has an uncontested diagonal corridor** behind the fullback/outside CB.

### B. Midfield Third-Man & Bounce-Pass Grammar
- **Up-Back-Through (The Universal Press-Breaker)**:
  1. **Up**: CB or CDM plays driven `R1+X` vertically into checking ST or advanced CM.
  2. **Back**: Receiver plays 1-touch `X` layoff to a **third midfielder arriving facing forward** (never the original passer if pressed).
  3. **Through**: The facing third-man Maestro immediately fires **`Long Ball Pass+` (`L1+Triangle`)** or **`Square` switch** to the weak-side wide runner who started sprinting on pass #1!
- **Rest-Position Discipline (CDM vs CMs)**:
  - In `3-1-4-2`, **only ONE Maestro CM joins the box edge** on any attack; the other CM holds the top-of-D recycle zone while the **CDM stays strictly central behind the ball** to kill counter-attacks and recycle clearances.

### C. Wide Midfielder / Wingback Timing Grammar (`LM` / `RM`)
- **Timing the Back-Post Crash**: Start wide at the corner of the 18-yard box while the opposite flank has the ball; **trigger your `R2` sprint the exact instant the crosser's body opens onto his crossing foot** (`EP-02` `58:15`). Starting too early gets you marked or offside; starting too late leaves you watching the cross clear the back post.
- **Cutback Delivery vs Cross Decision**:
  - If the opposing GK is glued to the line and your opposite WM is a **182 cm `Target` (`94 PHY`)** isolated 1v1 at the far post → **whipped far-post cross (`Square`)**.
  - If the opposing CBs dropped deep onto the 6-yard line and opened the penalty-spot seam → **hard ground cutback (`X` / `R1+X`)** across the box (`EP-03` `61:48`).

---

## 3. Defensive Movement Grammars & Line Cohesion

### A. Back-Line Step-Up & Drop-Off Rules (Zero AI Offside Trap)
- **The CCB Calls the Line**: In Back 3 (`3-1-4-2`/`3-5-2`), the **Center CB (`CCB`)** owns line height; in Back 4 (`4-3-2-1`), one designated CB owns the call. Wide CBs/FBs MUST align their heels with the caller — a single lagging wide CB plays every diagonal runner onside.
- **Universal Drop Trigger ("Head Up = Drop")**: Whenever an opposing **Maestro CDM/CM lifts his head unpressured with the ball near halfway**, the entire back line drops **3–4 yards early** before the `Long Ball Pass+` is even kicked (`ELITE-01` `15:26` shows what happens when a line stays high).
- **Universal Squeeze Trigger ("Back-Pass / Heavy Touch = Push")**: The instant the opponent passes backward toward their CBs/GK or takes an uncontrolled touch facing their own goal, the entire 10-man block steps up **5–8 yards together** to shrink the pitch.

### B. Passing-Lane Screening & Cover Shadows (Post-TU 1.3.0)
- **TU 1.3.0 Impact**: Low-Defense attackers no longer get magnet interceptions 3 yards off the line.
- **Correct Pressing Angle**: Approach the opposing CB on a **curved arc** that keeps the opposing CDM directly behind your back (**cover shadow**), forcing the CB wide to the touchline where your WM + CM snap a 2v1 trap.
- **Box-Edge Defensive Priority (Never Chase the Ball Carrier to the Byline with Two Defenders)**:
  - One wide defender (`WM`/`FB` or outside CB) stays hip-to-hip with the ball carrier (`L2` jockey) to block the cut-inside shot.
  - The **nearest CB + CDM strictly mark the 6-yard cutback lane and penalty-spot runner** — because **43% of watched VPG goals came from cutbacks and back-post arrivals**, NOT acute-angle byline shots!

### C. Human GK Movement & Psychological Positioning Grammar
- **Default Loop (`ELITE-02`)**: Hold `L1` (Auto Position) during build-up → release `L1` inside 25 yards → make tiny `LS` micro-steps to own the near-post-to-center bisector → **react with `RS` at ball strike** (do NOT advertise an early yellow-green pre-read arc unless facing a point-blank 1v1).
- **Corner Discipline**: Position **2 yards off the line, front-center of the 6-yard box** (`ELITE-02` `77:14`) — close enough to punch/claim near-6-yard Avoidance deliveries, not so far out that far-post loops sail over your head.

---

## 4. Communication & Radar Scan Loop (The Hidden Skill Gap)

Top Esports Premier players run a continuous **2-second visual + vocal loop**:
1. **Before ball arrives**: Glance at the **bottom radar** (identify weak-side WM isolation, opposing line height, and pressing triggers).
2. **Short, actionable callouts ONLY** (2–3 words max — no clutter):
   - *"Man on!"* / *"Turn!"* (receiver's blind-side pressure state)
   - *"Bounce!"* (calling for instant 1-touch layoff into third-man Maestro)
   - *"Switch far!"* (weak-side WM flagging open `Long Ball Pass+` lane off-screen)
   - *"Drop! Drop!"* (CCB calling early depth against unpressured Maestro)
   - *"Hold line / Step!"* (synchronized back-line squeeze)
   - *"Keeper's!"* / *"Away!"* (human GK claiming or rejecting a corner/cross so CBs don't collide with him)
