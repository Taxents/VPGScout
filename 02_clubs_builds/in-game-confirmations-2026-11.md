---
id: in-game-confirmations-2026-11
title: "Confirmed in game by the user (1-2 November 2026)"
scope: fc27-clubs-11v11-competitive
topics: [in-game-confirmations, build-rules, fatigue, acceleration-types, caps, masteries, first-time-shots, headers, power-bar]
game_version: "FC 27, TU 1.1.0 (Steam build 27.0.9287213), checked 2026-11-01; master doc updated 2026-11-02"
sources: [user, game-files]
confidence: high
updated: 2026-11-03
summary: >
  What the user checked in FC 27 Clubs on 1-2 Nov 2026: AP budget 1,419, boosts exceed the cap up to
  99, unlocks use bought values, edit-screen totals, masteries, replaced signature as silver,
  acceleration type from in-match values with a 182 cm limit, long-term fatigue hits your pro, plus
  three facts settled from game data on 2 Nov. Overrides older files.
related: [in-match-value-and-specialization-rule, acceleration-types, build-rules, key-facts-digest]
extracted_from: "90_master_docs/FC27_RESEARCH_FOR_AI.md"
---

# Confirmed in game (1-2 November 2026)

**Answer first.** These are the strongest facts in the collection about live Clubs: they come from the user's own in-game checks `[USER]` and override older files that disagree.

> **Source:** `90_master_docs/FC27_RESEARCH_FOR_AI.md` (id `master-fc27-research-for-ai`), section(s): CONFIRMED IN GAME. Extracted verbatim on 2026-11-03 by the librarian thread; only headings were demoted. `#anchor` links inside the extract point into the master doc. Legacy labels in this file: **In data** = `[GAME]`; **Community** = `[EA]` when the link is an EA page, otherwise `[COMMUNITY]` (and often not Clubs-specific, see `_meta/SCOPE_AUDIT.md`); **Inferred** = `[ANALYSIS]`; **In game** / **Confirmed in game** / **User** = `[USER]`; **Not found** = open gap.

## CONFIRMED IN GAME

The user checked these in FC 27 Clubs on 1–2 November 2026. They override anything earlier in this file that disagrees. The open questions that are left were dropped, because none of them changes a build here: live PlayStyle unlock thresholds, the Attacking Positioning requirement, Inventive, Footwork and silver Trickster.

### Build rules

| Question | Answer | Source |
|---|---|---|
| AP budget at level 55 | 1,419 AP. The user's Finisher prices at 1,407 with 12 AP left. | Confirmed in game |
| Pro Clubs HQ price bands, starts and caps | They match the game (for example Long Shots 60 → 91 = 194 AP). | Confirmed in game |
| Can boosts push a value past the archetype's cap? | Yes. The cap limits only the bought value: 95 bought + 4 from boosts = 99 in match. | Confirmed in game |
| In-match limit | 99. | Confirmed in game |
| Do boosts count toward PlayStyle unlocks? | No. Unlocks need the bought value. | Confirmed in game |
| What the edit screen shows | Attribute Totals OFF shows bought values. ON adds height/weight and masteries, but not facilities. | Confirmed in game |
| Facilities view | Lists your club's facility boosts. Facilities for AI teammates don't show there, but they still apply in match. | Confirmed in game |
| Masteries | Masteries from other archetypes add +1/+2 on most attributes, on top of the archetype's own +2/+2. Don't count them as buyable points. | Confirmed in game (that they come from other archetypes is Inferred) |
| Height/weight step table | Agility +6 at 164 cm matched the on-disk table. | Confirmed in game (partly) |
| Can a replaced signature go back in as silver? | Yes. The user's Finisher runs Finisher+ (Chip Shot+ in place of First Touch+) with silver First Touch. | Confirmed in game |

### Movement and fatigue

| Question | Answer | Source |
|---|---|---|
| Which values set the acceleration type? | In-match values. | Confirmed in game |
| Explosive height limit | 182 cm. The disk table says 183. | Confirmed in game |
| Do acceleration types matter? | Yes. Explosive is the meta. Avoid Lengthy; a build that can't be Explosive should be Controlled. | User, in game |
| Does your own pro get tired? | Yes. Long-term fatigue is back in FC 27 Clubs, so Stamina (and Relentless) matter. Earlier parts of this file assumed fatigue was off for your pro. | Confirmed in game |

### Shooting, defending and headers

| Question | Answer | Source |
|---|---|---|
| Which attribute feeds which shot? | The user's experience matches EA's descriptions, which this file follows: Finishing inside the box, Long Shots from range, Volleys for volleys. | User, in game |
| Best first-time pass angle | Through balls seem to hurt first-timers, which fits reading A under [The incoming pass](#the-incoming-pass-angle-and-speed). The user's guess is that about 90° is best, but they aren't sure; under reading A, 30–60° would be better still. | User, in game |
| Do Reactions help interceptions? | They don't seem to. Use Interceptions and the Intercept PlayStyle. | User, in game |
| Does Heading Accuracy help win headers? | A Reddit tester found it doesn't, which matches this file's reading, though the user calls that test flawed. To win headers, buy Jumping, Strength and height, and use Aerial Fortress. Heading Accuracy aims the header once you win it. | Community (Reddit), user |

### Settled from the game data (2 November 2026)

- **The power bar is linear.** The HUD's `PowerBarWidget` multiplies its power input by the bar's width (64), so the fill grows in a straight line with power (**In data**). With the 4 notches evenly spaced, each bar is 0.25 power: 2 bars = 0.5, 2½ = 0.625, 3 = 0.75 (**Inferred**: the notch texture couldn't be read). The widget also switches an effect on at 0.9 power.
- **"Contact speed" is most likely the strike's own speed.** `AttributeEffectByContactSpeed` runs from 0 to 30, the range of shot speeds, and a separate field names the incoming ball as "ball speed" (**Inferred**). Its ×0.82 at contact speed 20 only touches very soft shots, laced at about 0.3 power or less.
- **A fast incoming ball slows a close-range laced or trivela shot.** `SHOT_NearContactSpeedScalarVsBallSpeed` is ×1 up to an incoming ball speed of 1.06 and ×0.924 at 1.5. `SHOT_DistanceBlendRate_ContactSpeedScalar` applies it fully up to 24 ft and not at all from 64 ft (**In data**). That means a hard pass (1.4) costs about 6 % shot speed within 7 m, on top of its extra error. Finesse, chip and power shots don't have it. That this x axis is the incoming pass speed is **Inferred** from the field name and the 0–2 scale it shares with the incoming-ball error.

### Data gaps (for anyone continuing the research)

- **The code that combines the curves can't be read:** how difficulty terms add up, which attribute feeds an unnamed "Attribute" curve, and when the Competitive attacker boost set applies. See [Appendix A](#appendix-a--fc-27-player-attributes-what-the-game-executable-shows).
- **212 attribute-input fields** (tiers A and B) aren't named in the notes. They're listed in [Appendix B](#appendix-b--212-attribute-input-fields-the-notes-didnt-name-coverage-audit-lists) and are the best place to look for missing effects.
- **Live Clubs data comes from EA's servers.** The on-disk Clubs tables (costs, specializations) don't match live, so live numbers need a community source or in-game reading.

## Confidence and gaps

- **High** for the rows marked Confirmed in game `[USER]`. Rows marked "User, in game" are the user's judgement (for example "Explosive is the meta").
- The Heading Accuracy row cites a Reddit test the user considers flawed: treat it as `[COMMUNITY]` with low weight.
- The best first-time pass angle is still unsettled (user guess about 90 deg vs data reading A, 30-60 deg).
