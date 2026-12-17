---
id: clubs-positions-roles-keepers-lobby
title: "Clubs positions, roles, keeper slot (human or AI) and lobby settings"
scope: fc27-clubs-11v11-competitive
topics: [positions, roles, position-familiarity, ovr, goalkeepers, ai-keeper, lobby, settings, kits, clubs-mode]
game_version: "FC 27 game files from Steam build 27.0.9287213 (TU 1.1.0); VOD notes to 2026-11-03"
sources: [game-files, ea-official, vod, community, user, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  How positions work for a human pro in FC 27 11v11 Clubs: you pick a lobby slot, archetypes are not
  locked to positions in league play, OVR is recomputed for the slot, and the slot carries a role
  that the captain sets. Role familiarity is a career-mode system with no Clubs equivalent found. Also
  covers the human or CPU keeper slot and its matchmaking setting, event rules that ban keeper
  archetypes, and the lobby and kit settings that the game text shows.
related: [ovr-weights-by-position, in-match-attribute-modifiers, club-facilities, vpg-premier-rules, shooting, clubs-coverage-map]
---

# Positions, roles, keepers and lobby settings

## Answer first

- **You pick a slot in the lobby**, and your archetype can play it. Our VOD notes show forward archetypes at wide midfield, and archetypes from several groups in a range of slots `[VOD n=5: sb9, ukB, eichstaett, neomz, trf]`:
  - Finisher at RS (sb9), at LM and RM as "Winger" (sb9), and at RM as "Inside Forward" (ukB);
  - Creator at CAM and at LS (ukB);
  - Maestro at CAM (eichstaett, sb9);
  - Boss at LCB (neomz).

  No position lock for Clubs was found in the game text or in EA posts. The hard archetype position locks that players complain about are in **Player Career**, not Clubs `[COMMUNITY, not Clubs-specific]` ([EA forum](https://forums.ea.com/discussions/fc-27-feedback-en/player-career-replace-hard-position-locks-with-recommendations/13778066)).
- **Your OVR is recalculated for the slot.** The same Creator showed 84 OVR at CAM and 83 at LS `[VOD n=1, ukB]`, which fits the position weights in `01_game_mechanics/ovr-weights-by-position.md` `[GAME]`. OVR is a display number. Your attributes don't change when you change slot, except possibly through the Competitive position boosts below (unconfirmed).
- **Each slot carries a role,** for example Advanced Forward, Inside Forward, Winger, Playmaker or "Motor" (German UI) `[VOD]`. Only the captain can change roles, and only for players on the pitch `[GAME]` (loc `TXT_CLUBS_LOBBY_ASSIGNMENTS_NONCAPTAIN`, `..._NOTONPITCH`).
  - Roles set off-the-ball positioning, so for a human pro they matter only when the AI moves your player `[ANALYSIS]`.
  - The roles table is `cm_role_synergies` / `IQ_ROLE_*` `[GAME]`.
- **There is no role or position familiarity for a Clubs pro** in anything found. Familiarity ("Role+", "Role++", "up to 3 Roles with Role+ Familiarity") appears only in career-mode text (loc `CM_Development_*`) `[GAME]`. The out-of-position warning ("Role and Focus are simplified") is written for squad players `[GAME]` (loc `IQ_ROLE_BASIC_WARN`). It most likely affects AI fill-ins placed out of position, not your pro `[ANALYSIS]`.
- **The keeper slot is human or CPU.**
  - Lobby option "Find GK:" — "When enabled, the game will try to find a goalkeeper to fill your team." (`CLUBS_AI_GOALKEEPER`, `_DESC`) `[GAME]`.
  - Matchmaking option: "Only match with a club that matches your Keeper slot as Human/CPU controlled." (`TXT_CLUB_GK_HELP`) `[GAME]`.
  - **VPG keepers are always human** `[USER]`. For shot data, use the player-controlled keeper model (40 % ball speed, 38 % distance from the keeper, 0 % time-to-react), not the AI-keeper one (`01_game_mechanics/SHOOTING.md`, Save difficulty).

## Positions and the Competitive position boosts

The game files hold four Competitive "position boost" sets (`PreMatch/pm_attributeboosts_*`, `BoostMultiplier` 1) `[GAME]`. `in-match-attribute-modifiers.md` lists the attacker set only. All four:

| Attribute | Attacker | Midfielder | Defender | Goalkeeper |
|---|---|---|---|---|
| Acceleration | +8 | +8 | +8 | +8 |
| Sprint Speed | +8 | +8 | +8 | +8 |
| Agility | +6 | +6 | +6 | – |
| Balance | +6 | +6 | +6 | – |
| Reactions | +6 | +6 | +6 | +4 |
| Ball Control | +8 | +6 | +6 | +8 |
| Dribbling | +8 | +8 | – | – |
| Finishing | +8 | – | – | – |
| Volleys | +8 | – | – | – |
| Long Shots | +8 | +6 | – | – |
| Shot Power | +8 | – | – | – |
| Att. Positioning | +8 | +8 | – | – |
| Vision | – | +6 | +4 | – |
| Crossing | – | +6 | – | – |
| Short Passing | – | +8 | +4 | +8 |
| Long Passing | – | +8 | +4 | +8 |
| Def. Awareness | – | – | +8 | – |
| Standing Tackle | – | – | +8 | – |
| Sliding Tackle | – | – | +8 | – |
| Interceptions | – | – | +8 | – |
| Aggression | – | – | +6 | – |
| GK Diving, Handling, Kicking, Reflexes, Positioning | – | – | – | +4 each |

- **Whether these run in Clubs is Not found** `[ANALYSIS]`. They are the best match for EA's line that Competitive attributes "are adjusted based on player position".
- **If they do run:**
  - the boost probably follows the **slot** you play, not the archetype;
  - a Finisher at RM would then get the midfielder set: no Finishing, Volleys or Shot Power boost;
  - every outfield set gives the same +8 pace, so pace wouldn't depend on the slot.
- **How to check:** compare the in-match attribute view of one pro in an ST slot and a CM slot (same build, same facilities). A difference of +8 Finishing would confirm it.

## Roles seen in top-level lobbies

All `[VOD]` (notes in `07_vod_analysis/notes`). UI language as shown.

| Player (club) | Slot | Role | Archetype | Note |
|---|---|---|---|---|
| oSB9 (Noir Nexo) | RS | Advanced Forward | Finisher | 82 OVR |
| Noir Nexo wide players | LM / RM | Winger | Finisher | wide midfielders, not wing-backs |
| xSB9 | CAM (and once LS) | Playmaker (LS: Advanced Forward) | Creator | 84 OVR at CAM, 83 at LS |
| Mav3rick_Live | RM | Inside Forward | Finisher | 78–79 OVR |
| EIC Selim | ZOM (CAM) | Motor | Maestro | German UI |
| SANTOS (sxntos) | ST | Avançada | – | Portuguese UI; 182 cm, Explosive |
| XxEtOo94xX | DI (left ST) | Delantero móvil | Ilusionista (Magician) | Spanish UI |

**What this shows** `[ANALYSIS]`: top clubs use forward archetypes, mostly Finisher, in wide-midfield slots. Read this with the formation file (`04_tactics_team_play/VPG_FORMATIONS_back4_vs_352.md`). The role name is a lobby label and has no attribute effect that we found.

## Keepers: human vs AI

| Question | Answer | Label |
|---|---|---|
| Can a club play with an AI keeper? | Yes. "Find GK" fills the slot, and matchmaking can require the opponent's keeper slot to match yours (human or CPU) | `[GAME]` loc |
| Do VPG matches use AI keepers? | No, always human | `[USER]` |
| Which save model applies? | Player-controlled keeper (`gp_goalkeeper` player-keeper asset); see `SHOOTING.md` | `[GAME]` |
| Are there AI-only keeper boosts? | Yes: AI GK facility cards ("For AI Goalkeepers") and `GK_Customization_Attribute_Additional_Value` (CPU keeper difficulty, ±0.2) | `[GAME]` |
| Can events ban keeper archetypes? | Yes: "Goalkeeper Archetypes cannot be equipped in this event" and "Goalkeepers: Not Allowed" (live-event rules) | `[GAME]` loc |
| Is the 5v5 keeper AI? | Yes, in Rush ("an AI goalkeeper"). Out of scope; listed only to avoid confusion | `[GAME]` loc |

Training note: the user's offline practice uses an AI keeper, which doesn't behave like a VPG human keeper. See `07_vod_analysis` keeper notes and `09_training`.

## Lobby, match and kit settings found in the game text

All `[GAME]` loc strings. These are settings that exist; their competitive effect is `[ANALYSIS]`.

| Setting (key) | What it does | Why it matters |
|---|---|---|
| Select Preferred Position (`CLUBS_POSITION_PANEL_TITLE`), 'Any' Position (`TXT_CLUB_ANY_SETTING`) | your default slot preference | Bug reports say slots can stay locked after matches until the lobby is rebuilt `[COMMUNITY, EA forum]`. EA was testing a fix for 11v11 drop-in preferred positions not applying (2 Oct) `[EA]` |
| Find GK (`CLUBS_AI_GOALKEEPER`) | fill the keeper slot with a found player | off for a full VPG side |
| Keeper slot matching (`TXT_CLUB_GK_HELP`) | match only clubs with the same human/CPU keeper choice | |
| Require Club Manager in Lobby (`CLUBS_MANAGER_SEARCH_ONLY`) | only search when a manager is present | managers set facilities and tactics |
| Club Quality Matching (`TXT_CLUBOVR_LABEL`) | matchmaking by club quality | not used for arranged VPG fixtures, which are Friendly lobbies |
| Cross-play (`TXT_CLUB_ROSTER_CROSSPLAY_WARNING` and others) | opted-out players see only opted-out players | VPG cross-play leagues need it on `[VOD]` ("Challenge Cross-play Enabled lobbies") |
| Formation save, Tactics (`TXT_CLUBS_LOBBY_FORMATION_SAVE_*`) | captain saves the formation | |
| Goalkeeper kit (`TXT_CLUBS_CUSTOM_GK_KIT_*`), club kits (`clubcustomization_kit` table) | cosmetic | no gameplay effect found |
| Archetype XP limits (`CLUBS_HOURLY_AXP_LIMIT_WARNING`, `CLUBS_WEEKLY_SKILL_GAMES_AXP_LIMIT_WARNING`) | hourly AXP cap, and a weekly cap on Skill Games AXP | progression only; see `AMPS_CONSUMABLES_PROGRESSION.md` |

Controller and assistance settings (pass, shot and header assistance, auto-switching) are global game settings, not Clubs ones. They're out of scope for this file.

## Confidence and gaps

- **High:** the lobby and keeper settings exist (loc text), and VPG uses human keepers.
- **Medium:** archetypes aren't position-locked in Clubs leagues (VOD only, n=5, no official statement), and the OVR recalculation (one example).
- **Low:** what the Competitive position boost sets do in Clubs.
- **Gaps:**
  - an in-game test of the position boosts (ST slot vs CM slot);
  - whether any role setting changes how your human pro's AI positions you when you're not in control (for example after a switch or at kick-off);
  - whether VPG rules restrict archetype by position;
  - whether the shown OVR feeds matchmaking (Club Quality Matching) or is display only.
