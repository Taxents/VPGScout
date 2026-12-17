---
id: amps-consumables-progression
title: "AMPs, consumables and progression limits: what VPG bans and what's left"
scope: fc27-clubs-11v11-competitive
topics: [amps, consumables, axp, progression, masteries, skill-points, league-rules, clubs-mode]
game_version: "FC 27 game files from Steam build 27.0.9287213 (TU 1.1.0); web sources to 2026-11-03"
sources: [game-files, ea-official, community, user, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  Exactly what an AMP is in FC 27 Clubs (a match-limited consumable on one archetype: attribute
  boosts, and on Signature AMPs also PlayStyles, perks and an affinity bonus), how it differs from
  masteries, perks and facilities (which VPG doesn't ban), the other consumables (AXP items), and the
  progression limits (AXP caps, level cap, AP). Links to BUILD_RULES for what is already covered.
related: [build-rules, vpg-premier-rules, archetype-perks, club-facilities, attribute-costs, clubs-coverage-map]
---

# AMPs, consumables and progression limits

## Answer first

- **An AMP is a consumable you equip on one archetype.** It gives that archetype temporary benefits for a set number of matches, not a set time `[EA]` ([The Grounds Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-the-grounds-deep-dive)).
  - The game calls them "Amps": "Amps are temporary boosts you equip to tweak your Archetypes." (`TUT_TELSTAR_AMPS_1_DESC`) `[GAME]`.
  - "AMP" isn't an acronym anywhere in the game text. Dexerto spells it out as "Accelerated Match Performance" `[COMMUNITY]` ([Dexerto, 23 Sep 2026](https://www.dexerto.com/wikis/ea-fc-27/amps-tiers-archetype-affinity--how-to-get/)). Treat that expansion as unofficial.
- **What an AMP can give:** attribute boosts (all tiers), plus PlayStyles or PlayStyles+, a perk, and an archetype-affinity bonus on Signature tiers `[EA]` + `[COMMUNITY]`. The full slot and tier rules are already in `BUILD_RULES.md` §5: two Standard slots and one Signature slot; Tier 1–2 Standard and Tier 3–4 Signature; no PlayStyle+ at launch.
- **"Higher Rarity Amps grant stronger effects and/or longer duration."** (`TUT_TELSTAR_AMPS_EQUIP_2_DESC`) `[GAME]`. So a tier changes both the size and the number of matches.
- **AMPs are bought or earned.** They come from the store (Coins or FC Points), Objectives, live modes and bundles `[EA]` + `[COMMUNITY]`. The FC Points store text lists "AMPS and consumables" as Grounds content `[GAME]` (`FCAS_STORE_POINTS_*_DESC_FC27`). They can't be sold or traded `[COMMUNITY]` (games.gg).
- **Why leagues ban them** `[ANALYSIS]`: they are paid, temporary, and outside the 1,419 AP build. A club that buys AMPs every match plays with extra attributes, and possibly an extra PlayStyle and perk, that the opponent can't see on the build screen.
- **What a VPG AMP ban leaves you** `[USER]` + `[ANALYSIS]`: masteries, perks, facilities, height and weight. None of these is an AMP; masteries are confirmed not banned `[USER]`.

## AMPs vs the other boosts

| Source | Permanent? | Who gets it | Paid? | Typical size | Banned in VPG? | File |
|---|---|---|---|---|---|---|
| **AMP** | No: a set number of matches | the archetype it's equipped on | can be bought (Coins / FC Points) | "+1" examples; exact sizes unknown | **Yes** `[USER]` | this file; `BUILD_RULES.md` §5 |
| Mastery | Yes | every archetype you use | No (levelling) | +1 per milestone, +2/+2 per archetype | No `[USER]` | `BUILD_RULES.md` §4 |
| Perk | Yes (part of the archetype) | your archetype, triggered in match | No | +5 to 3 attributes for 3–6 s | No ban recorded | `ARCHETYPE_PERKS.md` |
| Facility | While the club keeps it on | every human player in the club | No (club budget) | +1 to +7 per card | No ban recorded | `CLUB_FACILITIES.md` |
| Height / weight | Yes | your pro | No | ±1 to ±4 per attribute | Height caps only | `01_game_mechanics/height-and-weight.md` |

## Rules from the game's own text

All `[GAME]`, loc `eng_us`.

| Text (key) | What it tells you |
|---|---|
| "Standard Amps in standard slots and Signature amps in the signature slot." (`TUT_TELSTAR_AMPS_EQUIP_1_DESC`) | Slot types are fixed |
| "Equipping Amps with Affinity towards Archetypes gives extra bonus boosts." (`TUT_TELSTAR_AMPS_EQUIP_3_DESC`) | The affinity bonus is real game logic, not only a community claim |
| "Amps are not supported in this game mode." (`TXT_AMPS_DISABLED`) | Some modes switch them off. Kickabouts are one example `[COMMUNITY]`. Whether Club Friendly lobbies (how VPG plays, see `CLUB_FACILITIES.md`) support them isn't stated. EA says all stadium matches do `[EA]` |
| "Deactivated Amp Detected" / "An Amp you have equipped was detected as disabled, it has been unequipped." (`TXT_EMBARGO_AMP_DETECTED_ARCHETYPE_PROMPT_*`) | EA can switch off a specific AMP remotely (an "embargo"), and the game then unequips it |
| "Via Amps" (`TXT_VIA_AMPS`), "Amp" boost tag (`TXT_AMP_BOOSTS`) | Attribute and PlayStyle views tag where a boost comes from. A league admin could check a player's AMP use from a screenshot of that view `[ANALYSIS]` |
| `AMP_ITEM_201200`–`201204` "Mentor Amp" | A "Mentor Amp" item line exists, probably tied to The Grounds mentors `[ANALYSIS]`. Its contents aren't in the installed files |

No AMP definitions (boost sizes, durations) are in the installed files `[GAME]`. They're server-side, like live AP costs (`ATTRIBUTE_COSTS.md`, "Read this first").

## Other consumables

| Consumable | What it does | Label |
|---|---|---|
| Instant AXP | Adds archetype XP to the **active** archetype | `[COMMUNITY]` games.gg |
| AXP multiplier (incl. Party AXP Multiplier) | Multiplies AXP for some matches. Equipping a new Party multiplier replaces the active one and loses its remaining matches | `[COMMUNITY]` games.gg |
| Archetype-group AXP | AXP for specific archetypes or groups ("any Midfield archetype"), with a per-item level cap such as 25 or 50 | `[EA]` Deep Dive |
| Reset items | **Not needed in FC 27.** Resets and single-attribute changes are free | `[EA]` |

- EA's 22 October reset compensation was 5,000 Club Coins and one 1.75× AXP multiplier for 6 matches `[EA]` ([Archetypes Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update)).
- None of these consumables changes a match. They only speed up levelling, so they don't affect competitive fairness once an archetype is level 55 `[ANALYSIS]`.

## Progression limits

| Limit | Value | Label |
|---|---|---|
| Archetype level cap | 55 | `[COMMUNITY]` + `[USER]` (`BUILD_RULES.md` §3) |
| AP at level 55 | 1,419 | `[USER]`, confirmed in game |
| Skill-point prices and per-archetype caps | tiers A–D, price by target value | `[COMMUNITY]` (`ATTRIBUTE_COSTS.md` Part A) |
| Hourly AXP limit | exists ("You have reached the hourly Archetype XP limit") | `[GAME]` `CLUBS_HOURLY_AXP_LIMIT_WARNING` |
| Weekly Skill Games AXP limit | exists | `[GAME]` `CLUBS_WEEKLY_SKILL_GAMES_AXP_LIMIT_WARNING` |
| Event entry requirements | "Equipped Archetype level %1d+", "%1s Archetype equipped", club reputation level or tier | `[GAME]` `TXT_CLUBS_ARCHETYPE_LEVEL_REQUIREMENT` and others |

**Why levelling other archetypes is worth it** `[ANALYSIS]`, building on `BUILD_RULES.md` §4: each archetype taken to 55 gives every build +2/+2 through masteries, which are not AMPs. Masteries are the only legal permanent boost beyond the 1,419 AP in an AMP-banned league. The hourly and Skill Games AXP limits mean you can't grind this fast in one session.

## Confidence and gaps

- **High:** what an AMP is, slots and tiers (EA plus the game's text), and the in-game rule strings.
- **Medium:** the store, trade and disconnect rules (community, consistent across three sites).
- **Gaps:**
  - exact AMP boost sizes and match counts per tier;
  - whether Club Friendly lobbies (VPG) count as a supported mode, which decides whether a banned AMP would even be active in a VPG match;
  - the hourly and weekly AXP limit values;
  - the list of Signature AMPs and their affinities;
  - VPG's exact AMP rule wording and how it is enforced (no rulebook ingested; see `vpg-premier-rules.md`).
