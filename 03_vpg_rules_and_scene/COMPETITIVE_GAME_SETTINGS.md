---
id: competitive-game-settings
title: "Game, lobby and connection settings for competitive FC 27 11v11 Clubs"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, match-settings, gameplay-type, half-length, cross-play, servers, latency, lobby, camera, vpg]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [game-files, ea-official, vpg-data, vod, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  What is fixed by EA and what is set by the league for a competitive FC 27 11v11 Clubs match: gameplay type (Competitive),
  half length (fixed; about 6 minutes per half from VOD clocks), cross-play rules in the Clubs lobby, server region and ping,
  and how latency shows up in play. League-specific rules (servers, 80-ping host rule, disconnections, live subs) are in
  RULEBOOKS.md and are only linked here, not repeated.
related: [rulebooks, vpg-premier-rules, controls-and-settings, leagues-and-tiers, fc27-known-issues]
---

# Competitive match settings for FC 27 11v11 Clubs

**Answer first.**

| Setting | What applies in a VPG match | Who sets it | Label |
|---|---|---|---|
| Gameplay type | **Competitive** (online modes use it; the Authentic type is offline) | EA, fixed | `[COMMUNITY]` + `[GAME]` |
| Half length | Fixed by EA for Clubs; **about 6 minutes** of real time per half | EA, fixed | `[VPG-DATA]` (no rule; RULEBOOKS) + `[ESTIMATE]` from VOD clocks |
| Online assistance limits | "Competitive master switch": Auto Shots, Assisted Headers, Contextual Dribbling, Auto Clearances, Auto Flair Pass off; Jockey Manual; manual headers in all Clubs modes | EA, fixed | `[COMMUNITY, not Clubs-specific]` |
| Shot, pass, cross assistance; camera; HUD | Player's choice; no VPG rule restricts them | Player | `[VPG-DATA]` (no rule found) |
| Cross-play | Both clubs' members must have matching cross-play settings to share a lobby | EA, per player | `[GAME]` |
| Server | League rule: European / British Isles / NA servers; host with 80+ ping must hand over (Europe) | League | `[VPG-DATA]`, see `RULEBOOKS.md` § 6 |
| Live subs, lobby size, disconnections, draw rule | League rules | League | `[VPG-DATA]`, see `RULEBOOKS.md` §§ 4, 5, 7 |
| Stadium | Spain bans stadiums that bug the co-op/keeper camera and very bright pitches | League | `[VPG-DATA]`, `RULEBOOKS.md` § 7 |

Already covered elsewhere and **not repeated here**: per-league server, ping, disconnection, live-sub, lobby-size, kit, draw and lateness rules (`RULEBOOKS.md`); height caps and PlayStyle bans (`vpg-premier-rules`, `RULEBOOKS.md`); controller and camera options (`01_game_mechanics/CONTROLS_AND_SETTINGS.md`).

---

## 1. Gameplay type: Competitive

- FC 27 has a **Gameplay Type** setting with **Competitive** ("The classic high-intensity FC experience"), Authentic and Custom `[GAME]` (`GAMEPLAY_SIMULATION_*`, `CM_SETTINGS_Gameplay_Simulation_Classic` = "Competitive" in `loc/eng_us.tsv`). Custom (sliders) is offline only `[ANALYSIS]`.
- Online modes, including Clubs, are locked to Competitive `[COMMUNITY]` (an FC 26 guide states it directly; FC 27 guides say Clubs and FUT use "Competitive Gameplay"). EA's FC 27 Deep Dive says its AI-defending changes "only apply to Competitive gameplay" `[EA]` (29 Jul 2026), and the game data matches (Authentic gives AI wider reach and auto-tackles) `[GAME]` (`defending-mechanics`).
- The whole research collection is built on Competitive gameplay values (`SHOOTING.md`, `ATTRIBUTES.md`) `[GAME]`.
- One Competitive flag, `DisableFatigueOnControlledPlayer` = True, does **not** stop long-term fatigue on your pro in 11v11 Clubs `[USER, confirmed in game]` (see `_meta/CONFLICTS.md`).
- The VPG broadcast overlay labels matches "11v11 COMPETITIVE" `[VOD]` (md2, VPG Esports Premier broadcast). That is VPG's match-type label; it supports, but doesn't prove, the gameplay type.

## 2. Half length and match clock

- **No VPG rulebook sets a half length**; it is EA's fixed Clubs setting `[VPG-DATA]` (`RULEBOOKS.md`, gaps).
- **About 6 minutes per half** `[ESTIMATE]`, from the in-game clock in our POV VODs:
  - sxntos notes: the clock runs "~7-8 game-seconds per real second" `[VOD]`. 45 min ÷ 7.5 = 6.0 min.
  - rsn (v1, second match, 1 frame every 20 s): game clock 0:00 at 1:02:00 and 42:17 at 1:08:40, so 42 game-minutes in 400 real seconds including dead-ball pauses `[VOD]`. With 6-minute halves the clock runs 7.5×, which gives about 50 minutes for 400 s of running play; the gap fits ~60 s of stoppages `[ESTIMATE]`.
  - Assumption: the clock stops at some dead balls (it visibly jumps less during stoppages in the rsn sheet).
- So a 90-minute league match lasts about 12 minutes of play plus stoppages, half-time and the draw-rule extra time `[ESTIMATE]`. One game-minute is about 8 real seconds `[ESTIMATE]`.
- Consequence `[ANALYSIS]`: the game's "minute" statistics (e.g. goals per minute band) compress real time ×7.5; a 3-second build-up in real time is about 22 game-seconds.

## 3. Assistance settings that online play forces

From one community page (fifauteam, undated) `[COMMUNITY, not Clubs-specific]`; not confirmed by EA text, so check in game:

| Setting | Forced value online ("Competitive master switch") |
|---|---|
| Contextual Dribbling | Off |
| Auto Clearances | Off |
| Auto Flair Pass | Off |
| Auto Shots | Off |
| Assisted Headers | Off (manual headers "mandatory" in all Clubs modes) |
| Jockey | Manual |
| Through Pass Assistance | Semi |
| Defending: Legacy | not available online |

- Everything else (shot, ground pass, lob, cross assistance; camera; HUD) is the player's choice `[COMMUNITY]`, and no VPG rulebook restricts it `[VPG-DATA]`.
- An EA support reply quoted on the EA forum says assisted shooting is allowed in FC Pro 27 competitions `[COMMUNITY, not Clubs-specific]` (snippet only).
- Timed Finishing is not available in FC 27 (removed in FC 26) `[EA, history]`; see `CONTROLS_AND_SETTINGS.md` § 1.2.

## 4. Cross-play in the Clubs lobby

From the game's own text (`loc/eng_us.tsv`) `[GAME]`:

- "You can't enter this lobby because your Cross-play settings don't match" (`TXT_CLUBS_CROSSPLAY_MISMATCH_POPUP`).
- "You are currently opted out of Cross-play, you will only see other opted-out players in your Clubs Lobby" (`TXT_CLUB_ROSTER_CROSSPLAY_WARNING`).
- Club friendlies with cross-play off can only find other cross-play-disabled clubs (`TXT_CLUB_FRIENDLIES_CROSSPLAY_DISABLED_DISCLAIMER`).
- Transfer requests from other platforms are hidden while you are opted out (`TXT_CLUBTRANSFERS_PLAYER_INBOX_OPT_IN_REQUIRED`).
- Changing the setting removes you from conflicting sessions or groups (`TXT_CROSSPLAY_SETTING_CHANGE_WARNING`).

Platform facts:
- FC 27 Clubs (The Grounds) is only on PS5, Xbox Series X|S, PC and Switch 2 `[EA]` (Gameplay Deep Dive and The Grounds Deep Dive, Jul–Aug 2026).
- PS5, Xbox Series X|S and PC share one cross-play pool; Switch 2 does not cross-play with them `[COMMUNITY, not Clubs-specific]` (fifauteam).
- VPG's main European league is the cross-play "Esports Premier" (league slug `Esports-Premier-PS5`, labelled "VPG Europe Cross-Play"), and the UK Premier slug is `English-Premier-CP` `[VPG-DATA]` (`07_vod_analysis` formations notes).

**Practical rule** `[ANALYSIS]`: in a cross-play league, every member of both clubs must have cross-play **on**, or someone is blocked from the lobby by the mismatch rule. Check before kick-off, because changing it mid-session kicks you out of groups.

## 5. Servers, region and latency

- League server and ping rules (EU servers, British Isles server for UK domestic, NA servers only, 80+ ping host hand-over, neutral server in the Balkans, French host in France, banned "speed-up lag goals") are in `RULEBOOKS.md` § 6 `[VPG-DATA]`.
- In-game: Clubs has a **Matchmaking Region** setting (`OSDK_CLUBS_SEARCH_REGION`, `TXT_ONLINE_CLUBS_SEARCH_SERVER_REGION`) `[GAME]`. 11v11 Clubs matches run on EA's "Online Team Play servers" (`OSDK_REBROADCASTER_BUSY`: "The Online Team Play servers are currently unavailable") `[GAME]`. The text shows the match is server-relayed, not peer-to-peer between the two captains `[ANALYSIS, medium]`.
- The HUD shows a connection indicator (top centre, e.g. "8", "13", "26" with bars in our POV frames) `[VOD]`; the game's text has a "Connection Indicators Only" option (`Icons_Only`) `[GAME]`. It is most likely the ping in ms `[ANALYSIS, medium]`. Values in top-level POV frames: 8–68 `[VOD n=8 frames]` (cashcup 8, neomz 13, rsn 19 and 24, wazza 26, sxntos 68).

### How latency affects play `[ANALYSIS]` (no measurement)

- Every input (shot, pass, tackle, jockey) reaches the server later. At 7.5× clock speed, 50 ms of extra latency is short in game time, but it is long relative to the reaction windows in the data (e.g. first-time shots and keeper reactions; see `SHOOTING.md`). High-ping players feel "delay" on first touches, jockey turns and keeper dives.
- In 11v11, 22 humans share one match, so the worst connection can affect the whole game (lag spikes, "speed-up" after freezes). That is why VPG rules move the host when ping is 80+ and void "speed-up lag goals" `[VPG-DATA]`.
- Lag during celebrations is common enough that VPG Italy tells teams to wait for play to stabilise before kicking off `[VPG-DATA]`.
- Practical checks before a match: wired connection; same region as the league server; captains compare the connection indicator in the lobby; record video (VPG requires proof for crash and lag claims) `[ANALYSIS]` + `[VPG-DATA]`.

## 6. Stadium, camera and visibility

- Every stadium has its own camera-override asset in the game files `[GAME]` (`gameplaycameras_<id>_cameraoverridesbrt`); modders report these clamp Height/Zoom `[COMMUNITY]` (`09_training/FINDINGS_practice_arena_mod.md`). This is the likely mechanism behind VPG Spain's ban on stadiums that bug the co-op/keeper camera `[ANALYSIS]`.
- The FUT Competitive Camera exists only in FUT stadiums `[GAME]`; it can't be used in Clubs `[ANALYSIS]`.
- Brightness: VPG Spain also bans pitches with excessive brightness `[VPG-DATA]`. Players can offset some of this with the Brightness and Contrast accessibility settings `[GAME]`.
- Camera choice is the player's; what top players use is in `CONTROLS_AND_SETTINGS.md` § 5.4 (all 8 checked POVs: high, wide side-on camera) `[VOD]`.

## 7. Pre-match checklist for captains `[ANALYSIS]`

1. Correct league server or region (`RULEBOOKS.md` § 6); host's ping under 80 (Europe).
2. Everyone's cross-play setting matches the league (on for cross-play leagues).
3. Live subs off; 11 players including a human GK (`RULEBOOKS.md` § 7).
4. Stadium not on the league's banned list (Spain).
5. Heights requested and recorded in cm before half-time where required (`RULEBOOKS.md` § 1).
6. Recording running for proof of disconnects or lag.

---

## Confidence and gaps

- **High:** cross-play lobby rules (game text); that Clubs uses the Clubs 11v11 camera slot and Competitive gameplay values; league rules (via `RULEBOOKS.md`).
- **Medium:** the forced "master switch" values (one non-Clubs community source); half length ≈ 6 min (two VOD clock reads, not an in-game menu); the HUD number being ping.
- **Low:** the server architecture beyond the "Online Team Play servers" string.
- **Gaps:**
  - The exact half-length value shown in the Clubs lobby or match settings (a one-screen in-game check).
  - Whether EA locks Through Pass to Semi in Clubs.
  - EA's server locations and tick rate for Clubs; no official source found.
  - No data on how ping changes match outcomes in VPG.
  - Cross-play setting for UK Premier ("CP" slug suggests cross-play; not stated in an ingested rule).

Sources (web, accessed 2026-11-03): [EA FC 27 Gameplay Deep Dive, 29 Jul 2026](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive); [EA FC 27 The Grounds Deep Dive, 4 Aug 2026](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-the-grounds-deep-dive); [fifauteam FC 27 controller settings](https://fifauteam.com/fc-27-controller-settings/) and [FC 27 cross-play](https://fifauteam.com/fc-27-crossplay/) (undated); [EA forum thread on assisted shooting](https://forums.ea.com/discussions/fc-27-general-discussion-en/is-competitive-assisted-shooting-allowed-in-fc-pro-27-competitions/13680001) (snippet only).
