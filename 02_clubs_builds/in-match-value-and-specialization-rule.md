---
id: in-match-value-and-specialization-rule
title: "How the in-match attribute value is built, and the specialization rule"
scope: fc27-clubs-11v11-competitive
topics: [in-match-value, boosts, caps, masteries, facilities, specializations, signature-playstyles, source-priority]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [user, community, analysis]
confidence: high
updated: 2026-11-03
summary: >
  In match = bought value + masteries + height/weight + facilities (+ AMPs if allowed), up to 99;
  the archetype cap limits only the bought value; PlayStyle unlocks and specializations check bought
  values. A specialization's PlayStyle+ replaces one of the two signature PlayStyle+ (no extra
  slot). All confirmed in game by the user.
related: [build-rules, in-game-confirmations-2026-11, attribute-costs, key-facts-digest]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# In-match value and the specialization rule

**Answer first.**
- **In match = bought + masteries + height/weight change + facilities (+ AMPs if allowed), up to 99.** The archetype cap limits only the bought value: 95 bought + 4 from boosts plays at 99 `[USER]` (confirmed in game 2026-11-02).
- **PlayStyle unlocks and specialization requirements use bought values**; boosts do not count `[USER]`.
- **A specialization's PlayStyle+ replaces one of your two signature PlayStyle+ (your choice); it does not add a slot.** At level 55 every archetype has exactly 2 PlayStyle+ and 4 silver PlayStyles `[USER]`, `[COMMUNITY]` (Pro Clubs HQ). The replaced signature can go back in a custom slot as silver `[USER]`.
- In VPG Premier, AMPs are banned (master doc league table, `[USER]` earlier statement); masteries are not AMPs and still count.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): READ ME FIRST › Which source wins; READ ME FIRST › How your in-match value is built; READ ME FIRST › The specialization rule; Part 5 › 9. How your in-match value is built. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

## Which source wins

- **How attributes and PlayStyles work** (curves, multipliers, thresholds): In game > In data > Community > Inferred.
- **Live Clubs rules** (AP prices, tiers, starting values, caps, specializations, level rewards): these come from EA's servers, not the installed files. The on-disk tables don't match live Clubs ([Part 4](#read-this-first-two-different-cost-systems)). So: In game > Community (EA's own posts, then Pro Clubs HQ) > In data > Inferred.
- Treat **Inferred** and **Not found** claims as such when you pass them on. Don't upgrade them to fact.

## How your in-match value is built (Inferred)

> **In match = bought value + masteries + height/weight change + facilities (+ AMPs, if allowed), up to 99.** The archetype's cap limits only the bought value (**Confirmed in game**).

- Everything the gameplay curves read is the in-match value. The Finishing 90 → 91 jump, for example, should apply whether the 91 comes from AP or a boost.
- **PlayStyle unlocks and specialization requirements are met on bought values.** They're checked on the edit-attributes screen. Boosts don't count toward them (**Confirmed in game**).
- **Boosts go past the archetype's cap,** up to 99: Acceleration 95 bought plus +4 from boosts plays at 99 (**Confirmed in game**).
- **The facilities view** lists your club's facility boosts. Facilities for AI teammates don't show there, but they still apply in match (**Confirmed in game**).

## The specialization rule

**A specialization's PlayStyle+ replaces one of your two signature PlayStyle+, and you choose which one. It does not add a PlayStyle+ slot** (**In game**; **Community**: Pro Clubs HQ, "can take the place of either Signature").

- At level 55 every archetype has exactly **2 PlayStyle+** and **4 silver** PlayStyles, with or without a specialization.
- The specialization also gives its own **perk**, on top of the two signature perks from levels 10 and 45.
- Older notes said a specialization adds a third PlayStyle+. **That is wrong.**
- Octopus (Shot Stopper, Deflector+) and Runner (Target, Enforcer+) carry the archetype's own second signature. At level 55 that's already PlayStyle+, so they only add a perk.

## In-match value in the build rules (Part 5 › 9)


**Inferred**, from the rules above:

> In match = bought value + masteries + height/weight change + facilities + AMPs (if allowed), up to 99. The archetype's cap limits only the bought value (**Confirmed in game**).

- Everything the shot, movement and dribble curves read is the in-match value. The Finishing 90 → 91 jump, for example, should apply whether the 91 comes from AP or a boost (**Inferred**).
- PlayStyle unlocks and specializations are checked on the edit screen, so meet them with what you buy.
- The order the game adds them in is **Not found**. It only matters at the 99 cap.

## Confidence and gaps

- **High:** every headline rule was checked in game by the user on 1-2 Nov 2026.
- **Gap:** the order in which boosts are added only matters at the 99 limit and is unknown.
- **Conflict logged:** the older `FC27_CLUBS_RESEARCH.md` says a specialization adds a PlayStyle+; that is wrong. See `_meta/CONFLICTS.md`.
