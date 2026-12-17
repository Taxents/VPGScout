---
id: controls-and-settings
title: "Controller, camera and HUD settings for a human 11v11 Clubs player (FC 27)"
scope: fc27-clubs-11v11-competitive
topics: [controls, settings, shot-assistance, precision-shooting, pass-assistance, cross-assistance, timed-finishing, sprint, defending-settings, camera, co-op-camera, hud, power-bar, accessibility]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03); game files read from the installed PC build (loc/eng_us.tsv, gameplay attribulator, Broadcasting/Cameras)"
sources: [game-files, ea-official, vod, community, analysis, user]
confidence: medium
updated: 2026-11-03
summary: >
  Which controller, camera and HUD settings matter for a human outfield pro (and a human keeper) in FC 27 11v11 Clubs,
  what each option does according to the game's own text and data, which ones are forced by the online Competitive rules,
  and what camera top VPG players actually use (all 8 POV streams checked frame by frame use a high, wide side-on camera; none uses the behind-the-player Pro camera).
  Key game-file finding: the in-game description of the middle shot-assistance option ("partially assisted; aiming at the goal results in more accurate shots and faster ball speeds") matches the `_semi` (Precision) kick-asset data exactly.
related: [shooting, passing-and-crossing, defending-mechanics, gk-mechanics, competitive-game-settings, rulebooks, practice-arena-mod-findings, finisher-build-user]
---

# Controller, camera and HUD settings for 11v11 Clubs (FC 27)

**Answer first.**

| Question | Short answer | Label |
|---|---|---|
| Best shot assistance? | **Precision** (the middle option). It gives ×0.85 shot error when you aim inside the posts and slightly faster finesse and low/mid-power laced shots. It lets you miss wide if you aim outside the post. Manual has no such bonus; Assisted always aims at the goal | `[GAME]` + `[ANALYSIS]` |
| Timed finishing? | **Not a live mechanic.** EA removed it in FC 26; double-tap shoot is now Low Driven. Old FC 25 strings for it remain in the FC 27 text files, but no FC 27 shot data reads input timing | `[EA]` (FC 26, history) + `[GAME]` |
| Which settings does Clubs force? | The online "Competitive" settings: Auto Shots, Assisted Headers, Contextual Dribbling, Auto Clearances and Auto Flair Pass off; Jockey Manual; through pass at most Semi; manual headers in all Clubs modes | `[COMMUNITY, not Clubs-specific]` (fifauteam), not confirmed by EA text |
| Do switching settings matter? | **No.** A Clubs pro is locked to one player; Auto Switching, Next Player Switching and Right Stick Switching never fire for you | `[ANALYSIS]`, same as `defending-mechanics` |
| Which camera? | Set the **Clubs 11v11 Camera** slot (a separate slot from the online/offline 11v11 cameras). Every top-level POV we checked uses a high, wide side-on camera (Co-op or Tele Broadcast style, high Height, low Zoom). None uses the Pro camera | `[GAME]` + `[VOD n=8 streams]` |
| Keeper? | The keeper has its own **Be-A-Goalkeeper Camera** slot and **Save Assistance** (Manual / Semi / Assisted). Save Assistance "only impacts user-controlled Goalkeeper" | `[GAME]` |

Your own settings are `[USER]`: you play the **Alternate** button layout (from the Skill Games+ mod work, where the shoot button had to be auto-detected).

---

## 1. Shooting settings

### 1.1 Shot Assistance: the three options and what they do

The game's text has three descriptions for Shot Assistance (`ShotAssistanceDescr1–3`, `loc/eng_us.tsv`) `[GAME]`:

| Option (menu name) | In-game description (paraphrased) | Data behind it |
|---|---|---|
| **Manual** (`Descr1`) | The direction you aim is the direction the shot travels | Normal kick assets, with the aim-error terms in full |
| **Precision** (`Descr2`) | Shot direction is partially assisted. **Aiming at the goal gives more accurate shots and faster ball speeds** | The `_semi` copies of the laced, finesse, chip and trivela kick assets (`gp_kickshot_shooting*_semi`) |
| **Assisted** (`Descr3`) | Shot direction is assisted so the player always aims towards the goal | Normal kick assets plus full aim assist |

- The menu name "Precision" is confirmed by the game's own text: the Shooting Visuals option says it applies "when 'Precision' has been selected as the Shot Assistance type" (`PrecisionShotVisualsDescr`) `[GAME]`. There is no "Semi" label for shooting in the text files; "Semi" is the internal name (`_semi` assets) `[GAME]`.
- **New cross-check.** The `Descr2` promise ("aiming at the goal results in more accurate shots and faster ball speeds") is exactly what the `_semi` data does: ×0.85 error when aimed inside the post, +0.5 m/s on finesse at every power, +0.5 to +1.7 on the laced "contact/min" graphs at low-mid power `[GAME]`. That turns the earlier "the `_semi` assets are Precision" from Inferred into well supported `[ANALYSIS]`. Full numbers: `SHOOTING.md` § "Precision shooting (the `_semi` assets)". They are not repeated here.
- **Precision's downside:** the aim cone can go far outside the post (target angle up to 1.80 at full aim instead of a fixed 0.82), so a bad aim misses wide `[GAME]` (`SHOOTING.md`).
- **Shooting Visuals** (on/off): with Precision selected, draws a small aim-direction indicator under your player `[GAME]` (`PrecisionShotVisualsDescr`). Useful while learning; some players turn it off for a cleaner screen `[ANALYSIS]`.
- Top community advice for a Clubs striker is Precision `[COMMUNITY]` (SAGE FC, FC 26 video, cited in `SHOOTING.md`); general FC 27 guides split between Precision and Assisted `[COMMUNITY, not Clubs-specific]` (Dot Esports, Red Bull).
- **Is Assisted allowed in competition?** An EA forum thread (FC 27, "Is competitive assisted shooting allowed in FC Pro 27 competitions") quotes an EA support reply that it is allowed `[COMMUNITY, not Clubs-specific]`; the page refused our fetch (HTTP 403), so this is from the search snippet only. No VPG rulebook restricts assistance settings (`RULEBOOKS.md`, "Confidence and gaps") `[VPG-DATA]`.

**Recommendation for the user (Finisher)** `[ANALYSIS]`: Precision, Shooting Visuals on while practising. The ×0.85 error bonus inside the frame stacks with what the Finisher build already buys.

### 1.2 Timed finishing

- EA removed Timed Finishing in FC 26 and gave double-tap shoot to the Low Driven shot `[EA]` (FC 26 Gameplay Deep Dive, history).
- FC 27's text still has the FC 25-era strings: `ShotTimingMechanic` "Timed Finishing", its description (double-tap; "perfectly timed taps always increase a shot's accuracy and power"), and the training option "Show the Timed Finishing Bar Indicator" (`TR_OP_SHOT_TIMING_DESC`) `[GAME]`. Leftover strings do not prove the option is in the menu.
- No FC 27 shot asset has a timing field `[GAME]` (`SHOOTING.md`: "There's no timing window").
- FC 27's Gameplay Deep Dive (29 Jul 2026) doesn't mention timed finishing `[EA]`. fifauteam lists it only in an FC 26 vs FC 27 comparison with no options `[COMMUNITY, not Clubs-specific]`.
- **Conclusion:** treat timed finishing as gone in all FC 27 online play, including Clubs `[ANALYSIS]`. The prompt's "off in competitive" is consistent with this. Whether a dead menu toggle still appears is unknown (gap; a 10-second in-game check settles it).
- The free-kick timing bar is a different mechanic and still exists (`IWL_FK_Instruction_3`: press shoot "when the indicator is in the green zone") `[GAME]`.

### 1.3 Other shooting-related options

| Option | Values | What it does | For Clubs |
|---|---|---|---|
| Auto Shots | On / Off | Automatic shots in some situations | Off under the Competitive master switch `[COMMUNITY, not Clubs-specific]` |
| Assisted Headers / Header Assistance | On / Off | Directional help on headers | Manual headers are mandatory in all Clubs modes `[COMMUNITY, not Clubs-specific]` (fifauteam) |
| Power Shot Zoom (`CamSuperShot`) | On / Off | Dynamic camera move on Power Shots | Personal; guides disagree `[COMMUNITY, not Clubs-specific]` |
| User Power Bar speed (`GcPowerBarUser`) | slider | "How quickly/slowly the power bar fills up when you request any type of pass or shot" `[GAME]` | **Offline/custom sliders only**; the data allows ×0.5 to ×2 (`PowerBarSpeedModMin/Max`, `gp_customization`) `[GAME]`. Online Clubs uses the fixed Competitive value `[ANALYSIS]` |

---

## 2. Passing, crossing and through-ball settings

Option sets from the game's descriptions (`loc/eng_us.tsv`) `[GAME]`. The mechanics behind them (lane weights, assist cones) are in `PASSING_AND_CROSSING.md` and not repeated.

| Setting (menu name) | Options found in the text | Manual | Middle option | Assisted |
|---|---|---|---|---|
| **Ground Pass Assistance** | 3 (`PassAssistanceDescr1–3`) | Direction = your aim; power = hold time | Partially assisted; "depend more on where you aim" when avoiding opponents | Direction and power assisted into the receiver's path, avoiding opponents |
| **Through Pass Assistance** | 3 (`Descr1`, `_Semi_DESC`, `Descr3`) | Direction = aim, power = hold | "Direction will be less assisted… pass power will still be partially assisted" | Direction and power assisted |
| **Lobbed (Lofted) Through Assistance** | at least Semi + Assisted (`LoftedThroughPassAssistanceDescr_Semi_DESC`) | – | "Partially assisted and depend more on where you point and how much you hold" | – |
| **Lob Pass Assistance** | 3 (`LobPassAssistanceDescr1–3`) | Direction = aim; power = hold | Partially assisted | Played towards a teammate |
| **Cross Assistance** | 3 (`CrossAssistanceDescr1–3`) | Direction = aim; power = hold | Partially assisted | Assisted into the receiver's path "when you aim into the box" |
| Precision Pass Sensitivity | Normal / High | High = aim follows the stick angle exactly: more responsive, harder to aim precisely | | |
| Precision Pass Visuals | On / Off | Shows the precision aim and receiver indicator | | |
| Pass Receiver Lock | Late / Animation Start / Power Up | When the receiver gets locked | | |
| Auto Flair Pass | On / Off | | Off under the Competitive switch `[COMMUNITY]` | |

- fifauteam says Lob Pass has only Assisted/Manual `[COMMUNITY, not Clubs-specific]`; the game text has a partially assisted description too (`LobPassAssistanceDescr2`) `[GAME]`. Logged in `_meta/CONFLICTS.md`.
- **Semi vs full passing in the data** `[GAME]` (`gp_kickpass_flexiblesemi` vs `..._flexiblefull`): Semi has `PASS_FlexibleAssistStrengthAim` 0.90 (full 0.75), `…RangeScaleAim` 0.35 (full 1.0), `…StrengthPower` 0.85 (full 0.95), `…RangeScalePower` 0.75 (full 0.40), and a wider range curve (3 → 7.65 at x = 10 → 38, vs full 2 → 6.1). What "strength" and "range" mean is **Not found**; the pattern fits "Semi corrects less of your aim but over a narrower window" `[ANALYSIS]`.
- FC 27 change: assisted ground and lobbed through passes no longer steer into open lanes; they follow your stick `[EA]` (Gameplay Deep Dive, 29 Jul 2026). Dinked passes are fully manual `[EA]`, `[GAME]`.
- The Competitive switch sets Through Pass Assistance to Semi `[COMMUNITY, not Clubs-specific]` (fifauteam). Unverified for Clubs; check in game.
- **Clubs advice** `[ANALYSIS]`: in a 10-human side, a through ball must hit a run your teammate chose, not one the AI picked. Semi or Manual through balls let you lead the runner into space instead of to his feet. Ground passes on Assisted or Semi are the common choice; there is no Clubs-specific data comparing them (gap).

---

## 3. Movement and sprint

| Setting | Values | What it does | Note |
|---|---|---|---|
| **Analog Sprint** | On / Off | "The further you hold [sprint], the faster the player will run" `[GAME]` (`AnalogSprint_Descr_On`) | General guides recommend Off `[COMMUNITY, not Clubs-specific]` (allthings.how, Dot Esports): with Off, a light trigger press is a full sprint |
| Trigger Effect / Trigger Resistance | On / Off | PS5 adaptive-trigger resistance `[GAME]` | Guides recommend Off `[COMMUNITY, not Clubs-specific]`; with resistance on, a half-pressed sprint is easy |
| Contextual Dribbling | On / Off | Assisted dribble behaviour | Off under the Competitive switch `[COMMUNITY]` |
| Simplified Skill Moves | On / Off | One-input skill moves | Allowed; no VPG rule `[VPG-DATA]` |
| Trigger Player Run / Trigger Curved Runs | inputs | Send an AI teammate on a run | Only affects AI fill-ins in Clubs `[ANALYSIS]` |

- `gp_customization` has `DribbleSprintSpeedUpFactor` 0.94 and `DribbleSprintSpeedDownFactor` 1.18 `[GAME]`; what they modify is **Not found**.
- No "sprint toggle" or "auto sprint" option exists in the text files for 11v11 `[GAME]` (searched `AutoSprint`, `HoldToSprint`, `SprintAssist`: no hits).

---

## 4. Defending settings (for a human pro and a human keeper)

| Setting | Values | Clubs relevance |
|---|---|---|
| Defending (type) | Advanced / Tactical / Legacy | Legacy not available online `[COMMUNITY, not Clubs-specific]` (fifauteam) |
| Jockey | Assisted / Manual | Manual under the Competitive switch `[COMMUNITY]`. FC 27 made manual jockey faster `[EA]` (see `defending-mechanics` § 2) |
| Pass Block Assistance | On / Off | Automatic block and interception attempts. Recommended On by general guides `[COMMUNITY, not Clubs-specific]` |
| Clearance Assistance | Classic / Directional | Directional uses your stick, power still assisted `[COMMUNITY]` |
| Auto Clearances | On / Off | Off under the Competitive switch `[COMMUNITY]` |
| Professional Fouls | On / Off | On-demand foul on [L2/LT]+[pass] `[GAME]` (`ProfessionalFoulsDescr_Manual`) |
| Teammate Contain | input | Calls an **AI** helper; does nothing with 10 humans `[ANALYSIS]` (`defending-mechanics`) |
| Auto Switching, Auto Switching Move Assistance, Next Player Switching (Classic / Closest to Ball / Goal Side), Right Stick Switching, Reaction Time Calibration, Player Lock | various | **Not used by a Clubs pro**: you are locked to one player `[ANALYSIS]`. The switching weights exist in `gp_team_switching` (e.g. `SWITCHING_ScoreWeightPosition` 60, `..GoalSide` 15) `[GAME]` but only matter in non-Clubs modes |
| **Save Assistance** (keeper) | Manual / Semi / Assisted | Manual: only reflex saves are automatic. Semi: balls close to the body are saved automatically. Assisted: close balls saved, and "autosave will always make the attempt towards the ball". "Only impacts user-controlled Goalkeeper" `[GAME]` (`SaveAssistanceDescr1–3`) |
| Be-A-Goalkeeper Save UI | On / Off | Shows your dive-direction indicator `[GAME]` |

Defending mechanics behind these options: `DEFENDING_MECHANICS.md` and `06_goalkeeping/GK_MECHANICS.md`.

---

## 5. Cameras

### 5.1 Camera slots: which one Clubs uses

The camera menu has separate slots per match type `[GAME]` (`loc/eng_us.tsv`):

| Slot (menu name) | In-game description |
|---|---|
| **Clubs 11v11 Camera** (`CamOTP`) | "the camera used for all online Clubs & Drop-In 11v11 matches, when locked to an outfield player" |
| Be-A-Goalkeeper Camera | "used for all matches when you are playing as a goalkeeper" |
| Online 11v11 Camera | online 11v11 "This does not include Clubs matches" |
| Single Player / Offline / Multiplayer / Player Career 11v11 | other modes |
| Rush Camera, The Grounds Rush/Street cameras | 5v5 and small-sided, out of scope |
| FUT Competitive Camera | "exclusive to Football Ultimate Team"; only in FUT stadiums; elsewhere it falls back |

- So **setting the Online 11v11 camera does nothing in Clubs**; you must set the Clubs 11v11 slot `[GAME]`.
- Practice and offline modes use other slots, which is why the user's Practice Arena mod reverted to the default camera (`09_training/FINDINGS_practice_arena_mod.md`) `[GAME]`. The Skill Games+ mod forces the **CO-OP** camera (`CameraType` "CO-OP") so practice matches the match camera `[USER]`.

### 5.2 Camera types

Menu names come from `FIFACam_*` loc keys; internal names from the camera collection `Broadcasting/Cameras/GameplayCameras` (57 entries) `[GAME]`. Which types the Clubs slot offers is not in the text files; fifplay lists the same set as single player (Broadcast, Tele, Tele Broadcast, Co-op, Classic, Dynamic, End to End, Tactical, Pro, EA SPORTS GameCam) `[COMMUNITY, not Clubs-specific]`.

| Menu name | Internal / loc key | What it is | Height/Zoom sliders apply? |
|---|---|---|---|
| **Co-op** | `FIFACam_Coop`, camera `CO-OP` | High, wide, side-on; built for several locked players on one team | Yes |
| **Tele Broadcast** | `FIFACam_Tele_Broadcast`, `TeleBroad Pos` | Side-on TV view, follows the ball | Yes |
| Tele | `FIFACam_Tele`, `Tele Pos` | Closer TV view | Yes |
| Broadcast | `FIFACam_Broadcast`, `Broadcast Pos` | Low TV view | Yes |
| EA SPORTS GameCam | `FIFACam_Bcast_Gameplay` | | Yes |
| Classic | `FIFACam_Default15` | Older default | Yes |
| Dynamic / Dynamic V2 | `FIFACam_Dynamic`, `Dynamic_v2` | Moves with play | Height/Zoom yes; Box zoom, tracking delay and far-side focus **no** |
| End to End | `FIFACam_EndToEnd`, `End to End Pos` | Behind-goal axis | Same exclusions as Dynamic |
| Tactical / **Tactical Focus** | `FIFACam_FC_HyperCam(_Pro)`, `FC_HyperCam` | High tactical view; "Focus" adds player-centred zoom | Yes |
| Competitive / **Competitive Focus** | `fc_competitive_cam(_pro)`, `FC_Competitive_Cam` | FUT-stadium camera | FUT stadiums only |
| **Pro** | `FIFACam_BeThePro`, `New Be A Pro` | Behind your own player | **No**: uses Pro Camera Zoom, Speed and Swing instead |

- **"Focus" variants**: "dynamic zooming behaviour attached to your player, such as when Sprinting or performing Skill Moves" `[GAME]` (`CamOTPDescr`). Any zoom change while sprinting moves your view at the worst moment for reading a pass; avoid them for competitive play `[ANALYSIS]`.
- The camera collection stores viewpoint grids (lens angles, positions); the slider behaviour (Height, Zoom) is in code, not data `[GAME]`, so default heights per camera are **Not found**.
- Every stadium has its own camera-override asset (`gameplaycameras_<id>_cameraoverridesbrt`); modders report these clamp Height/Zoom `[GAME]` + `[COMMUNITY]` (`FINDINGS_practice_arena_mod.md`). This fits VPG Spain banning stadiums that "bug the co-op/keeper camera" `[VPG-DATA]` (`RULEBOOKS.md` § 7).

### 5.3 Custom camera settings

Turn on **Camera Settings** / **Custom Camera Settings** to edit them `[GAME]` (`CamZoomHeightEnableDescr`, `CamCustomParamsEnableDescr`).

| Setting (menu name) | Range | Game description `[GAME]` | Not for |
|---|---|---|---|
| Height | 0–20 `[COMMUNITY]` | Height of the in-game camera | Pro |
| Zoom | 0–20 `[COMMUNITY]` | Zoom of the in-game camera | Pro |
| Penalty Area Zoom (box zoom) | 0–10 `[COMMUNITY]` | Zoom when the ball is inside the attacking penalty area | Pro, Dynamic, End to End |
| Far Side Focus | 0–10 | How much the camera moves towards the ball near the far touchline | Pro, Dynamic, End to End |
| Ball Tracking Speed (`CamTrackingDelay`) | 0–10 | Delay when following the ball | Pro, Dynamic, End to End |
| Pro Camera Zoom / Speed / Swing | 0–20 | Pro camera only | all others |
| Camera Pan Speed | Default / Slow / Fast | Hold a button + right stick to pan the **Pro** camera | all others |
| Camera Shake Visuals | On / Off | Shake after goals | – |
| POV Camera Scenes | On / Off | First-person views in stoppages and highlights | – |
| Power Shot Zoom | On / Off | Camera move on Power Shots | – |

### 5.4 What top competitive players use

**Answer:** a high, wide, side-on camera that shows roughly half the pitch length and the full width, with the ball, not the player, in the middle. None of the POVs uses the Pro camera `[VOD n=8 POV streams, frames checked 2026-11-03]`.

| VOD tag (notes in `07_vod_analysis/notes/`) | Player's position | Camera in the frames | Radar shown |
|---|---|---|---|
| eichstaett (EIC Selim) | CAM | High side-on; yaws towards the goal near the box | No |
| cashcup (G Unit CB) | CB | High side-on; near-box yaw | Yes |
| harry (HarryN___) | ST | High side-on, very wide | No |
| sxntos (R. Santos) | ST | High side-on; near-box yaw | No |
| neomz (K. Kaidow) | CB/DM | High side-on, full width, far touchline visible | No |
| wazza (Windmar) | – | High side-on | No |
| r4p2 (THEWALL) | CB | High side-on | No |
| rsn (xBlxey, local 360p copy) | ST | High side-on, full width | Yes (one of two frames) |

- Our VOD notes describe the same camera in about 20 more VODs as "high, wide co-op/tele-broadcast" `[VOD]`. Three notes (rsn, r4p2, wazza) call it a "player-lock/Pro" camera; the frames show it is the same high side-on camera **locked to the player**, not the behind-the-player Pro camera `[VOD]`. Logged in `_meta/CONFLICTS.md`.
- Whether it is **Co-op or Tele Broadcast** cannot be told reliably from frames; both pan with the ball at high Height `[VOD, low confidence]`. The strong yaw towards the goal near the box in three frames is more typical of Co-op `[ANALYSIS, low confidence]`.
- General FC 27 guides agree: Co-op (or Tele Broadcast) with **Height 20, Zoom 0** (Zoom 2–4 on big TVs), Camera Shake off `[COMMUNITY, not Clubs-specific]` (Dot Esports, Destructoid, Noobfeed, allthings.how, all 2026). A FIFA-era Clubs player profile used Co-op, Height 15, Zoom 3 `[COMMUNITY, history]` (pro11.net).
- **Why** `[ANALYSIS]`: in 11v11 Clubs you control one player and must read 21 others. A high, wide camera shows your teammates' runs, the opposition back line and the space behind it, so you can time runs and see the pass coming. The Pro camera shows your player's surroundings well but hides runs behind you and the far side. The cost of the high camera is small figures: our VOD notes say the shooting foot and shot type are often unreadable from these cameras `[VOD]`.
- For a striker, set **Penalty Area Zoom** low or 0 so the camera doesn't zoom in just as you shoot and hide the keeper's position `[ANALYSIS]`.

---

## 6. HUD, indicators and accessibility

| Setting (menu name) | What it does `[GAME]` | Use for Clubs `[ANALYSIS]` |
|---|---|---|
| **Player Name Bar** (`NIBState`) | ENABLED: power bar inside the Player Name Bar. DISABLED: power bar shown **above the player's head** under the name/number. ENABLED + OVERHEAD INFO: as Enabled plus name/number overhead | **Disabled** or Enabled + Overhead puts the power bar where your eyes are, on the player, not in a screen corner. Useful for preloading ~3 bars on first-time shots (`SHOOTING.md`) |
| Overhead Player Info (`IPI`) | Name or number above the head (needs the name bar Disabled or Enabled + Overhead) | Gamertag/number helps call passes |
| ID Indicator (`ownonlinegamertag`) | Your ID on / off / faded above your player online | On |
| Player Indicator Size, **Large Player Indicators** | Bigger overhead indicator | Helps you find your pro on a high camera |
| Player Indicator Colours | Custom colours; in online locked-to-player matches (Clubs, Rush) colours are assigned by slot | Pick a colour that contrasts with both kits |
| Player Indicator Fade | Indicator fades with stamina loss | On gives a stamina read on your own pro (long-term fatigue is on in 11v11 `[USER]`) |
| PlayStyles Player Name Bar (user / opponent), PlayStyles+ Overhead Indicators | How much PlayStyles info is shown | Opponent PlayStyle+ overhead info helps judge a duel |
| Footedness Icons / Skill Moves Rating | Strong foot, weak-foot and skill stars under the name bar | Opponent weak foot when defending |
| **Radar** | On/off; 2D or 3D; location, orientation, colours | Shows runs off screen; 2 of 8 POVs had it on |
| Precision Pass Visuals, Shooting Visuals | Aim indicators | See §§ 1–2 |
| Teammate Contain Indicator, Next Player Switch Indicator | Switching/contain icons | Irrelevant for a locked pro |
| Colour Blindness (Protanopia, Deuteranopia, Tritanopia; intensity; themes), Brightness, Contrast | Accessibility | Brightness/contrast also matter on bright stadiums (VPG Spain bans "excessively bright" pitches `[VPG-DATA]`) |
| Speech-to-Text, Text-to-Speech | Chat accessibility in online modes that support chat | – |
| Remap triggers / right stick | Menu navigation only (right-stick remap) | – |
| Opposition Shot Bar Sped Up, Shot Bar Speed | Strings found, context not found | Unknown (likely a non-Clubs mode) |

- The power bar fills linearly: the HUD's `PowerBarWidget` draws fill = power × 64 px, with 4 evenly spaced notches, so each notch is 0.25 power `[GAME]` (`dump4/Broadcasting/indicators/...PowerBarWidget`; see `SHOOTING.md`). The base fill rate is in code, not data `[GAME]`.

---

## 7. A starting setup for the user (striker, VPG) `[ANALYSIS]`

Not measured; built from the facts above.

1. Shot Assistance **Precision**; Shooting Visuals on while practising; Auto Shots off.
2. Ground pass Assisted or Semi; Through pass **Semi**; Cross Semi; Lob pass Semi; Precision Pass Sensitivity Normal.
3. Analog Sprint **Off**; Trigger Effect **Off**.
4. Clubs 11v11 Camera: **Co-op**, Height 20, Zoom 0–4 (screen size), Penalty Area Zoom 0, Power Shot Zoom off, Camera Shake off. Not a "Focus" variant. Set the same in Be-A-Goalkeeper if you ever keep.
5. Player Name Bar **Disabled** (power bar over your head) or Enabled + Overhead Info; Large Player Indicators on; Player Indicator Fade on; Radar on (2D) if it doesn't block the view.
6. Use the same camera in Skill Games+ (CO-OP), so practice and matches look the same.

---

## Confidence and gaps

- **High:** option names and descriptions (read from the game's own text); camera slots; the Precision description matching the `_semi` data; the power-bar placement options; that top POVs use a high side-on camera and not the Pro camera (8 streams checked by frame, ~20 more by notes).
- **Medium:** that online Clubs forces the "Competitive master switch" values (one community source, not Clubs-specific); camera ranges (community).
- **Low:** Co-op vs Tele Broadcast for any given POV; whether a dead Timed Finishing toggle still appears in the menu.
- **Gaps:**
  - In-game check needed: the exact option lists in the FC 27 Clubs settings menu (Lob Pass with or without Semi; which cameras the Clubs slot offers; whether Through Pass is locked to Semi).
  - Default Height/Zoom per camera are in code, not in the data dumps.
  - No data compares assistance settings in Clubs 11v11 outcomes; VPG does not publish players' settings.
  - What `PASS_FlexibleAssist*` "strength" and "range" mean exactly.
  - Settings of named top players: none publicly stated for FC 27 that we found.

Sources (web, accessed 2026-11-03): [EA FC 27 Gameplay Deep Dive, 29 Jul 2026](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive); [fifauteam FC 27 controller settings](https://fifauteam.com/fc-27-controller-settings/) (undated); [fifplay FC 27 camera](https://www.fifplay.com/fc-27-camera/) (undated); [Dot Esports](https://dotesports.com/ea-sports-fc/guides/best-ea-fc-27-camera-controller-settings), [Destructoid](https://www.destructoid.com/best-camera-and-controller-settings-in-fc-27/), [Noobfeed](https://www.noobfeed.com/articles/fc-27-camera-gameplay-settings), [allthings.how](https://allthings.how/fc-27-best-camera-and-controller-settings-for-competitive-play/) (search snippets; general FC 27, not Clubs-specific); [EA forum thread on assisted shooting](https://forums.ea.com/discussions/fc-27-general-discussion-en/is-competitive-assisted-shooting-allowed-in-fc-pro-27-competitions/13680001) (snippet only, 403); [pro11.net](https://www.pro11.net/?p=7488) (FIFA era).
