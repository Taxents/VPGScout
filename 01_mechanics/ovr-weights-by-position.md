---
id: ovr-weights-by-position
title: "OVR weights per position (squad DB formula)"
scope: fc27-clubs-11v11-competitive
topics: [ovr, positions, attributes, rating-formula]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [game-files]
confidence: medium
updated: 2026-11-03
summary: >
  The share of each attribute in a player's overall rating (OVR) per position, from the squad DB
  table attributeprefpositionformula. Useful for reading OVR numbers; OVR itself does not drive
  gameplay.
related: [attributes, glossary]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# OVR weights per position

**Answer first.** OVR is a weighted sum of attributes, with weights per position `[GAME]` (squad DB `attributeprefpositionformula`). A striker's OVR is mostly Finishing (18 %), Positioning (13 %), Heading, Shot Power and Ball Control (10 % each). OVR is a display number: gameplay curves read the individual attributes, so do not build to OVR `[ANALYSIS]`.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): Part 2 › OVR weights per position. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

## OVR weights per position (% of OVR, squad DB `attributeprefpositionformula`)

| Attribute | ST | CF | W | M | CAM | CM | CDM | CB | FB | WB | GK |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Finishing | 18 | 11 | 10 | 6 | 7 | 2 | | | | | |
| Positioning | 13 | 13 | 9 | 8 | 9 | 6 | | | | | |
| Heading | 10 | 2 | | | | | | 10 | 4 | | |
| Shot Power | 10 | 5 | | | | | | | | | |
| Ball Control | 10 | 15 | 14 | 13 | 15 | 14 | 10 | 4 | 7 | 8 | |
| Reactions | 8 | 9 | 7 | 7 | 7 | 8 | 7 | 5 | 8 | 8 | 11 |
| Dribbling | 7 | 14 | 16 | 15 | 13 | 7 | | | | 4 | |
| Short Passing | 5 | 9 | 9 | 11 | 16 | 17 | 14 | 5 | 7 | 10 | |
| Strength | 5 | | | | | | 4 | 10 | | | |
| Sprint Speed | 5 | 5 | 6 | 6 | 3 | | | 2 | 7 | 6 | |
| Acceleration | 4 | 5 | 7 | 7 | 4 | | | | 5 | 4 | |
| Long Shots | 3 | 4 | 4 | | 5 | 4 | | | | | |
| Volleys | 2 | | | | | | | | | | |
| Vision | | 8 | 6 | 7 | 14 | 13 | 4 | | | | |
| Crossing | | | 9 | 10 | | | | | 9 | 12 | |
| Agility | | | 3 | | 3 | | | | | | |
| Long Passing | | | | 5 | 4 | 13 | 10 | | | | |
| Stamina | | | | 5 | | 6 | 6 | | 8 | 10 | |
| Interceptions | | | | | | 5 | 14 | 13 | 12 | 12 | |
| Def. Awareness | | | | | | | 9 | 14 | 8 | 7 | |
| Standing Tackle | | | | | | 5 | 12 | 17 | 11 | 8 | |
| Sliding Tackle | | | | | | | 5 | 10 | 14 | 11 | |
| Aggression | | | | | | | 5 | 7 | | | |
| Jumping | | | | | | | | 3 | | | |
| GK Div / Han / Ref / Pos | | | | | | | | | | | 21 each |
| GK Kicking | | | | | | | | | | | 5 |

**Notes:**

- Never in any OVR: Composure, Balance, Curve, FK Accuracy and Penalties.
- Checked against the shipped players: ST, W, CAM, CM and CB match exactly for 97–99 % of players. GK and CDM come out +1 and full-backs +2, from a constant not in this table.

**Face stats** (fit exactly to 19,230 shipped players):

| Face stat | Formula |
|---|---|
| PAC | 0.45 Accel + 0.55 Sprint |
| SHO | 0.45 Fin + 0.20 LS + 0.20 SP + 0.05 Pos + 0.05 Vol + 0.05 Pen |
| PAS | 0.35 Short + 0.20 Vis + 0.20 Cross + 0.15 Long + 0.05 Curve + 0.05 FK |
| DRI | 0.45 Drib + 0.30 BC + 0.10 Agi + 0.05 Bal + 0.05 Reac + 0.05 Comp |
| DEF | 0.30 DefAw + 0.30 Stand + 0.20 Int + 0.10 Head + 0.10 Slide |
| PHY | 0.50 Str + 0.25 Stam + 0.20 Aggr + 0.05 Jump |

## Confidence and gaps

- **Medium:** read from the installed squad DB `[GAME]`; whether the Clubs pro card uses exactly this table is not confirmed.
- The positions are generic groups (ST, CF, W, M, CAM, CM, CDM, CB, FB, WB, GK), not Clubs archetypes.
