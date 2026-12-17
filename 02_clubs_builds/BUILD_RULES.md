---
id: build-rules
title: "FC 27 Clubs build rules: the reference for making a build"
scope: fc27-clubs-11v11-competitive
topics: [build-rules, specializations, signature-playstyles, masteries, amps, facilities, height-weight, acceleration-types, archetypes]
game_version: "FC 27, TU 1.3.0 / Season 3 Level 70 cap (as of 2026-12-07)"
sources: [ea-official, community, game-files, user, vod]
confidence: high
updated: 2026-12-07
summary: >
  Complete rules of the FC 27 Clubs build system: specializations (all 39), 2 PlayStyle+ / 4 silver slots,
  Level 70 / 1,869 AP cap (Season 3, 3 Dec 2026), upgraded cross-archetype masteries, AMPs (banned in VPG),
  facilities, height and weight steps, acceleration types, and VPG league constraints.
related: [attribute-costs, in-match-value-and-specialization-rule, rulebooks, acceleration-types, height-and-weight]
---

# FC 27 Clubs build rules: the reference for making a build

For **11v11 Pro Clubs** (FC 27 "Clubs", inside The Grounds), as of 2026-11-01. This page lists the rules of the build system: what you can combine, what stacks, and what each limit is. What each attribute point does is in [ATTRIBUTES.md](ATTRIBUTES.md); prices are in [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md); PlayStyles are in [PLAYSTYLES.md](PLAYSTYLES.md).

**Labels:** **In data** = read from the game's files. **Inferred** = my reading of data or sources. **Community** = EA posts and community sites, linked. **Not found** = no source. **In game** = what you reported seeing in game.

- The live build rules come from EA's servers, not the installed files ([ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md#read-this-first-two-different-cost-systems)), so most of this page is **Community**.
- Several rules are only stated in EA's **FC 26** Clubs Deep Dive. They're marked "(FC 26)". Clubs kept the same archetype system in FC 27, but EA hasn't restated those rules for FC 27.

**Sources:**

- EA: [FC 27 The Grounds Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-the-grounds-deep-dive), [FC 27 Developer Archetypes Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update) (19 Oct 2026), [FC 26 Clubs Deep Dive](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-clubs-deep-dive).
- Community: [Pro Clubs HQ Finisher page](https://proclubshq.com/blog/pro-clubs-finisher-stats/), [games.gg](https://games.gg/ea-sports-fc-27/guides/clubs-archetypes-axp-masteries-amps/), [RealSport101](https://realsport101.com/article/fc-27-the-grounds-amps-consumables-permanent-masteries-explained), [Dexerto AMPs](https://www.dexerto.com/wikis/ea-fc-27/amps-tiers-archetype-affinity--how-to-get/), [Dexerto archetypes](https://www.dexerto.com/wikis/ea-fc-27/all-archetypes-explained/), [FIFPlay archetypes](https://www.fifplay.com/fc-27-the-grounds-archetypes/), [ProLeague FC 26 facility guide](https://proleague.de/en/news/ea-sports-fc-26-clubs-facility-guide-en).

---

## The rules at a glance

| # | Rule | Label |
|---|---|---|
| 1 | **Only one specialization can be equipped at a time.** | Community: EA (FC 26) |
| 2 | Each archetype has three specializations. Each needs three attributes at 90 / 90 / 92 and carries one PlayStyle+. | Community: Pro Clubs HQ |
| 3 | **A specialization's PlayStyle+ replaces one of your two signature PlayStyle+ (you choose which). It doesn't add a slot:** you always have 2 PlayStyle+ and 4 silver PlayStyles at level 55. | **In game** (your report); Community: Pro Clubs HQ ("can take the place of either Signature") |
| 4 | An equipped specialization also adds a perk, on top of the two signature perks from levelling (levels 10 and 45). | Community: EA (FC 26), Pro Clubs HQ |
| 5 | Signature PlayStyles come with the archetype and upgrade to PlayStyle+ at levels 20 and 55. | Community: EA (FC 26), Pro Clubs HQ |
| 6 | PlayStyles in the customizable slots stay silver. They never upgrade to PlayStyle+. Slots open at levels 5, 15, 40 and 55, so four at level 55. | Community: EA (FC 26), Pro Clubs HQ; the four are what you see in game |
| 7 | Every PlayStyle has attribute unlock requirements, the same for every archetype. Only the AP cost of meeting them differs. | Community: EA (FC 26); the on-disk table is **In data** |
| 8 | All 13 archetypes are unlocked from the start, and each one levels on its own. | Community: EA (FC 27) |
| 9 | Resets are free. You can also change single attributes without a full reset. | Community: EA (FC 27) |
| 10 | **Level cap 70, giving 1,869 AP** (raised from Level 55 / 1,419 AP in Season 3 on 3 Dec 2026: +25 AP/level, +50 AP at 60/65/70). Still 2 PlayStyle+ and 4 silver slots. | Season 3 `[EA + COMMUNITY + VOD]` |
| 11 | Every attribute has a price tier (A–D) and a cap per archetype. The price of a point depends on the value you raise it to. | Community: Pro Clubs HQ |
| 12 | **Masteries:** permanent cross-archetype boosts at levels 10, 30, and 55 (Season 3 buffed L30 from +1 to +2 and added +1 at L55). Count on **every** archetype you use. | `[EA + COMMUNITY]` |
| 13 | **AMPs:** up to three consumables at once (two Standard, one Signature), each for a set number of matches. They can't push a stat past its maximum. | Community: EA (FC 27), games.gg |
| 14 | **Facilities:** club upgrades that add attributes (and some PlayStyles) to every human player in the club's matches. | Community: ProLeague (FC 26) |
| 15 | Height and weight move a few attributes. The change applies when you enter a match; the archetype's base values don't change. | Community: EA (FC 26); step sizes **In data** |
| 16 | Explosive acceleration needs Accel ≥ 80, Agility ≥ 65, Agility at least 10 above Strength, and height ≤ 183 cm (on disk). Pro Clubs HQ says ≤ 182 cm; Lengthy needs ≥ 183 cm and Strength at least 4 above Agility. | **In data**; Community: Pro Clubs HQ |
| 17 | Your league can add its own rules (height caps, AMP bans, PlayStyle bans, set facilities). | Your league |

---

## 1. Specializations

- **Only one at a time** (**Community**: EA FC 26: "Only one Specialization can be equipped at a time"). You choose which one in the archetype screen once its attributes are met.
- **What it gives:**
  - **one PlayStyle+ that replaces one of your two signature PlayStyle+.** You choose which signature it replaces. **It does not add a PlayStyle+ slot:** at level 55 you always have exactly **2 PlayStyle+** (two signatures, or one signature and the specialization's) and **4 silver** custom PlayStyles (**In game**, your report; **Community**: Pro Clubs HQ on every archetype page: the one you equip "can take the place of either Signature");
  - **a perk** (the specialization's own), on top of the two signature perks you unlock at levels 10 and 45 (**Community**: EA FC 26, Pro Clubs HQ).
- **Earlier versions of this file said the specialization adds an extra PlayStyle+ on top of the signatures. That was wrong.** Any build that lists three PlayStyle+ is wrong too.
- **Two specializations add only a perk at level 55.** Octopus (Shot Stopper) carries Deflector+ and Runner (Target) carries Enforcer+, which are those archetypes' own second signatures. Pro Clubs HQ: "made PlayStyle+ at any level". So below level 55 they upgrade the signature early; at level 55, where it's already PlayStyle+, all you get is the perk (**Inferred** from that wording).
- **The replaced signature as silver:** whether you can put the replaced signature back in a custom slot as a silver PlayStyle is **Not found** (most likely yes, like any PlayStyle whose unlocks you meet; **Inferred**, check in game).
- **Is it worth it?** You pay the requirements (about 300–620 AP from a fresh archetype) to swap one PlayStyle+ for another. It's worth it only when the new PlayStyle+ does more for your role than the signature it replaces *and* more than the attributes that AP would buy. See the builds in [FINISHER_BUILD.md](FINISHER_BUILD.md).
- **Requirements:** three attributes. The table below is from Pro Clubs HQ (**Community**). The requirement is checked on the edit-attributes screen, so most likely on your bought values, not on in-match boosts (**Inferred**).
- **EA removed Attacking Positioning as a requirement** on 22 October 2026 (**Community**: EA). Pro Clubs HQ still lists Hunter, Joker, Invader and Runner with Att. Position 90, so those lines may be out of date.

**All 39 specializations** (**Community**: Pro Clubs HQ archetype pages, updated 26–28 Oct 2026; "AP from fresh" is the cost of the three requirements on a new archetype):

| Archetype | Signatures (PlayStyle+ at level) | Specialization | PlayStyle+ | Perk | Needs (bought) | AP from fresh (Pro Clubs HQ) |
|---|---|---|---|---|---|---|
| Shot Stopper | Far Reach (20) · Deflector (55) | Shot stopper+ | Cross Claimer+ | Quick Recovery | Jumping 90, GK Handling 92, GK Pos. 90 | 455 |
|  |  | Octopus | Deflector+ | Anticipator | Strength 90, GK Diving 92, GK Pos. 90 | 503 |
|  |  | Spider | 1v1 Close Down+ | Boxer | Acceleration 90, Agility 90, GK Reflexes 92 | 559 |
| Sweeper Keeper | Footwork (20) · Cross Claimer (55) | Sweeper keeper+ | Far Throw+ | Box Defender | Vision 90, GK Diving 92, GK Kicking 90 | 380 |
|  |  | Launcher | Long Ball Pass+ | Distance Assister | Long Pass 90, GK Kicking 92, GK Reflexes 90 | 428 |
|  |  | Extra | Press Proven+ | El Loco | GK Pos. 92, Short Pass 90, Composure 90 | 559 |
| Progressor | Long Ball Pass (20) · Anticipate (55) | Progressor+ | Jockey+ | Wall Bounce | Long Pass 90, Def. Aware 90, Stand Tackle 92 | 401 |
|  |  | Pioneer | Pinged Pass+ | Unexpected Forward | Dribbling 92, Long Pass 90, Short Pass 90 | 543 |
|  |  | Janitor | Quick Step+ | Last Player Back | Acceleration 92, Sprint Speed 90, Slide Tackle 90 | 575 |
| Boss | Bruiser (20) · Aerial Fortress (55) | Boss+ | Slide Tackle+ | Physical Tackle Specialist | Strength 90, Aggression 90, Slide Tackle 92 | 316 |
|  |  | Capitano | Block+ | Sweeper | Def. Aware 92, Reactions 90, Agility 90 | 519 |
|  |  | Enforcer | Press Proven+ | Old School | Composure 92, Vision 90, Ball Control 90 | 548 |
| Marauder | Quick Step (20) · Whipped Pass (55) | Marauder+ | Slide Tackle+ | On the Move | Sprint Speed 92, Aggression 90, Slide Tackle 90 | 353 |
|  |  | Athlete | Bruiser+ | Wide Recovery | Strength 92, Aggression 90, Def. Aware 90 | 462 |
|  |  | Speedster | Rapid+ | Wing Burner | Dribbling 90, Sprint Speed 92, Acceleration 90 | 545 |
| Disruptor | Jockey (20) · Relentless (55) | Disruptor+ | Intercept+ | Wide Recovery | Balance 90, Reactions 90, Interceptions 92 | 454 |
|  |  | Destroyer | Slide Tackle+ | Give and GOOO | Sprint Speed 90, Strength 92, Slide Tackle 90 | 497 |
|  |  | Anchor | Bruiser+ | Workhorse | Ball Control 90, Dribbling 90, Short Pass 92 | 618 |
| Recycler | Intercept (20) · Press Proven (55) | Recycler+ | Pinged Pass+ | Hard and Fast | Strength 90, Long Pass 90, Short Pass 92 | 412 |
|  |  | Thief | Anticipate+ | Quick Fix | Interceptions 90, Def. Aware 90, Stand Tackle 92 | 438 |
|  |  | Driver | Enforcer+ | Heart | Sprint Speed 90, Balance 92, Strength 90 | 470 |
| Maestro | Pinged Pass (20) · Long Ball Pass (55) | Heartbeat | Relentless+ | Foot in and Run | Agility 92, Stamina 90, Aggression 90 | 397 |
|  |  | Crasher | First Touch+ | Raider | Finishing 90, Ball Control 90, Composure 92 | 485 |
|  |  | Maestro+ | Technical+ | Give and GOOO | Balance 90, Vision 92, Dribbling 90 | 544 |
| Creator | Incisive Pass (20) · Inventive (55) | Creator+ | Whipped Pass+ | Assistant | Vision 92, Crossing 90, Long Pass 90 | 372 |
|  |  | Architect | Dead Ball+ | Air Mail | Crossing 92, FK Acc. 90, Shot Power 90 | 394 |
|  |  | Sniper | Power Shot+ | Stunning Shooter | Finishing 90, Shot Power 92, Long Shots 90 | 509 |
| Spark | Trickster (20) · Rapid (55) | Joker | Whipped Pass+ | Selfless | Att. Position 90, Crossing 92, Long Pass 90 | 397 |
|  |  | Spark+ | Quick Step+ | Twinkle Toes | Agility 92, Sprint Speed 90, Acceleration 90 | 465 |
|  |  | Ace | Chip Shot+ | Stunning Shooter | Reactions 90, Ball Control 90, Finishing 92 | 495 |
| Magician | Technical (20) · Finesse Shot (55) | Magician+ | First Touch+ | One, Two | Acceleration 90, Composure 90, Ball Control 92 | 386 |
|  |  | Invader | Incisive Pass+ | Silver Platter | Att. Position 90, Vision 90, Long Pass 92 | 419 |
|  |  | Hotshot | Power Shot+ | Cut and Shoot | Finishing 90, Shot Power 92, Long Shots 90 | 525 |
| Finisher | Low Driven Shot (20) · First Touch (55) | Finisher+ | Chip Shot+ | 6th Sense | Ball Control 90, Composure 92, Reactions 90 | 308 |
|  |  | Hunter | Gamechanger+ | First Time Finisher | Att. Position 90, Finishing 90, Curve 92 | 330 |
|  |  | Presser | Relentless+ | Turnover Finisher | Agility 90, Stamina 92, Aggression 90 | 457 |
| Target | Precision Header (20) · Enforcer (55) | Target+ | Acrobatic+ | Line Breaker | Agility 90, Jumping 92, Volleys 90 | 392 |
|  |  | Runner | Enforcer+ | High Speed Shooter | Sprint Speed 92, Strength 90, Att. Position 90 | 437 |
|  |  | Roamer | Incisive Pass+ | Blind Passer | Vision 90, Long Pass 90, Short Pass 92 | 573 |

The installed game files have their own specialization table, which doesn't match live Clubs ([ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md#read-this-first-two-different-cost-systems)).

---

## 2. PlayStyles

**Where a PlayStyle can come from:**

| Source | Silver or PlayStyle+ | Notes |
|---|---|---|
| Archetype signatures | PlayStyle+ at levels 20 and 55 | Two, fixed per archetype (**Community**: EA FC 26, Pro Clubs HQ). A specialization can take the place of one of them. Finisher: Low Driven Shot and First Touch (on disk, **In data**; matches what you have in game). |
| Specialization | PlayStyle+ | One, from the one specialization you equip. It **replaces** one of the two signature PlayStyle+ (your choice); it doesn't add a slot. |
| Customizable slots | Silver only | Four at level 55 on every archetype (levels 5, 15, 40, 55). Any PlayStyle whose unlock requirements you meet. |
| Facilities | Silver, some PlayStyle+ | Club-wide. Some facility cards give a PlayStyle+ no archetype can get, such as Long Throw+ (**Community**: ProLeague, FC 26). |
| Signature AMPs (Tier 3–4) | Silver (Tier 3), PlayStyle+ (Tier 4) | No PlayStyle+ from AMPs at launch (**Community**: games.gg). |

**Rules:**

- **Unlock requirements are the same for every archetype** (**Community**: EA FC 26). The on-disk table is in [PLAYSTYLES.md](PLAYSTYLES.md#all-36-playstyles-at-a-glance) (**In data**). Whether live Clubs uses those exact numbers is **Not found**.
- The requirements are checked on the edit-attributes screen, so meet them with bought values. Whether height, weight or facility boosts count is **Not found**.
- A PlayStyle you already get as PlayStyle+ (signature or specialization) gains nothing from a silver copy in a custom slot. Don't double up.
- What each PlayStyle does, silver against PlayStyle+, is in [PLAYSTYLES.md](PLAYSTYLES.md).

---

## 3. AP, levels, prices and caps

- **Budget:** 1,419 AP at level 55 (**Community**: Pro Clubs HQ). Dexerto says level 75 and another guide says 962 AP at level 40; EA only says levels and AP didn't change in the 22 October reset.
- **Prices:** four tiers per archetype. The price of each point depends on the value you raise it to: from 1 AP (≤ 60) up to 35–50 AP for the 99th point. Full table: [ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md#cost-of-one-point-by-tier-and-target-value).
- **Caps:** each archetype has its own cap per attribute. A Finisher stops at Standing Tackle 75, Sliding Tackle 75, Interceptions 85 and Def. Awareness 85 (**Community**: Pro Clubs HQ).
- **Weak foot and skill moves** cost AP per star, different per archetype. Finisher: weak foot 3★ → 5★ 85 AP (35 + 50), skill moves 3★ → 5★ 40 AP (15 + 25) (**Community**: Pro Clubs HQ).
- **Resets are free**, so a build can be changed between matches (**Community**: EA FC 27). In a league lobby, go back to the bench, then Player Management › Archetypes (**Community**: games.gg).
- **Archetype XP:** each archetype levels on its own. Instant-AXP items go to the active archetype, and some AXP items stop working past their own level cap (**Community**: EA FC 27, games.gg).

---

## 4. Masteries (permanent, count on every archetype)

Level an archetype to 10, 30 and 55 and every archetype you use gets these, forever (**Community**: EA FC 27 for level 10; FIFPlay for level 30; Pro Clubs HQ for all three). So levelling other archetypes is free attribute points for your main one. Each archetype's total is +2 to each of its two attributes.

| Archetype | Level 10 | Level 30 | Level 55 | Total |
|---|---|---|---|---|
| Shot Stopper | +1 GK Pos., +1 GK Reflexes | +1 GK Reflexes | +1 GK Pos. | GK Pos. +2, GK Reflexes +2 |
| Sweeper Keeper | +1 GK Handling, +1 GK Diving | +1 GK Diving | +1 GK Handling | GK Handling +2, GK Diving +2 |
| Progressor | +1 Long Pass, +1 Stand Tackle | +1 Stand Tackle | +1 Long Pass | Long Pass +2, Stand Tackle +2 |
| Boss | +1 Aggression, +1 Strength | +1 Strength | +1 Aggression | Aggression +2, Strength +2 |
| Marauder | +1 Slide Tackle, +1 Sprint Speed | +1 Sprint Speed | +1 Slide Tackle | Slide Tackle +2, Sprint Speed +2 |
| Disruptor | +1 Stamina, +1 Interceptions | +1 Interceptions | +1 Stamina | Stamina +2, Interceptions +2 |
| Recycler | +1 Def. Aware, +1 Short Pass | +1 Short Pass | +1 Def. Aware | Def. Aware +2, Short Pass +2 |
| Maestro | +1 Reactions, +1 Ball Control | +1 Ball Control | +1 Reactions | Reactions +2, Ball Control +2 |
| Creator | +1 FK Acc., +1 Vision | +1 Vision | +1 FK Acc. | FK Acc. +2, Vision +2 |
| Spark | +1 Crossing, +1 Dribbling | +1 Dribbling | +1 Crossing | Crossing +2, Dribbling +2 |
| Magician | +1 Curve, +1 Acceleration | +1 Acceleration | +1 Curve | Curve +2, Acceleration +2 |
| Finisher | +1 Composure, +1 Finishing | +1 Finishing | +1 Composure | Composure +2, Finishing +2 |
| Target | +1 Balance, +1 Jumping | +1 Jumping | +1 Balance | Balance +2, Jumping +2 |

For a striker, the ones worth levelling are Magician (Acceleration +2), Marauder (Sprint +2), Finisher (Finishing +2, Composure +2), Maestro (Reactions +2, Ball Control +2) and Spark (Dribbling +2). The builds count only the archetype's own masteries (its own level 55); masteries from levelling other archetypes come on top. Whether the edit screen shows mastery points in the attribute value, and whether they count for unlocks and specializations, is **Not found**: compare your starting values with the build's "Start" column to see.

---

## 5. AMPs (consumables)

| Rule | Detail | Label |
|---|---|---|
| Slots | Up to three per archetype: two Standard and one Signature | Community: EA FC 27 |
| Tiers | Standard: Tier 1 (attribute boosts), Tier 2 (bigger boosts). Signature: Tier 3 (boosts + PlayStyles + perks), Tier 4 (boosts + PlayStyles+ + perks) | Community: EA FC 27 |
| Duration | A set number of eligible matches, not a timer. Leaving a match on purpose uses a charge; an opponent quitting doesn't. Unequipping keeps the remaining uses | Community: Dexerto, games.gg |
| Where | All stadium matches and in-world Rush. Disabled in Kickabouts (no use spent) | Community: EA FC 27, Dexerto |
| Cap | An AMP can't push a stat past its maximum; a partly wasted boost still uses a match | Community: games.gg |
| Affinity | Some AMPs add an extra bonus when equipped on their matching archetype | Community: Dexerto |
| At launch | AMPs don't give PlayStyle+ | Community: games.gg |

Exact boost sizes per tier are **Not found** (examples given are +1s). Many leagues ban AMPs; if yours does, leave all three slots empty and don't count them.

---

## 6. Facilities

- **Player facilities** add attributes and some PlayStyles to the club's **human** players. **AI facilities** add attributes to the AI teammates only, by position group (GK, defence, midfield, attack). Both share one budget (**Community**: EA FC 26, ProLeague).
- They apply in League, Playoff and Friendly matches (**Community**: ProLeague, FC 26).
- The budget grows with the club's reputation level: 1 million at level 1, 1.5 million at level 5, 2.5 million at level 10 (**Community**: ProLeague, FC 26). Switching cards on doesn't spend the budget, so clubs can try combinations.
- **Not found:** whether facility boosts can go past 99 or past an archetype cap, whether they count for PlayStyle unlocks or specializations, and whether FC 27 changed any of this. A player report on EA's forum called FC 26 facilities an exploit that pushed stats beyond normal limits; it's a bug report, not a rule.
- **How to use them in a build (Inferred):** they're in-match boosts. Subtract each boost from your in-match target to get the value to buy, but meet PlayStyle and specialization requirements with bought values.

---

## 7. Height and weight

- Each archetype has its own height and weight range. A Finisher's is 164–190 cm and 70–90 kg, default 177 cm / 80 kg (**In data**, on-disk create-a-player table; whether live Clubs uses the same range is **Not found**).
- The change applies **when you enter a match**; the archetype's base values don't change (**Community**: EA FC 26). Treat it like a facility boost: it changes what you play with, not what the edit screen checks.
- Step sizes (**In data**, `height_weight_impact`): height 1–4 cm from default = 1 point, 5–8 = 2, 9–12 = 3, 13–14 = 4; weight 1–8 kg = 1, 9–16 = 2, 17–20 = 3.

| Change | Accel | Sprint | Agility | Balance | Jumping | Strength |
|---|---|---|---|---|---|---|
| Shorter | + | − | + | + | − | − |
| Lighter | + | + | + | − | − | − |

- **Finisher at 164 cm (5'5") and 70 kg (the minimum):** Accel +6, Agility +6, Balance +2, Sprint −2, Jumping −6, Strength −6.
- At 165 cm the height step is 3, not 4: Accel and Agility +5, Balance +1, Sprint −1, Jumping and Strength −5. Weight 70 or 71 kg gives the same 2-point step.
- Above 170 cm every animation gets slightly slower: ×1.002 at 181 cm, ×1.007 at 192 cm (**In data**, see [ATTRIBUTES.md](ATTRIBUTES.md#height-and-weight)).

---

## 8. Acceleration type

Confirmed in game `[USER]` and game data (`pm_playerattribute_accelcurvetype` stores 6.0 ft = 182.88 cm):
- **Explosive:** height ≤ 182 cm (men; ≤ 164 cm women), Acceleration ≥ 80, Agility ≥ 65, Agility − Strength ≥ 10, evaluated on **in-match values**.
- **Lengthy:** height ≥ 185 cm (`6.06 ft` on disk; Pro Clubs HQ cites ≥ 183 cm), Strength ≥ 65, Acceleration ≥ 40, Strength − Agility ≥ 4.
- **Controlled:** everything else.

---

## 9. How your in-match value is built

Confirmed in game `[USER]`:

> **In match = bought value + masteries + height/weight change + facilities (+ AMPs where allowed), capped at 99.**

- The archetype cap limits **only** the bought value; boosts push past the archetype cap up to 99.
- PlayStyle unlocks and specializations check **bought values** on the edit screen.

---

## 10. VPG League Rules (Season 20 — FC 27)

See `03_vpg_rules_and_scene/RULEBOOKS.md` for full tier-by-tier rules:

| Rule | Setting |
|---|---|
| Height caps | GK ≤ 192 cm; CB ≤ 187 cm (plus 1 CDM ≤ 187 cm in a back four); all other outfielders ≤ 182 cm |
| AMPs | **Banned** in all paid VPG leagues (Masteries & Club Facilities remain allowed) |
| Live substitutions | **Off** (must be disabled in lobby; long-term fatigue applies all 90 minutes) |
| PlayStyle bans — Esports Premier (6) | **Far Reach, 1v1 Close Down (Rush Out), Bruiser, Block, Anticipate, Intercept** (silver & PS+) |
| PlayStyle bans — Elite Pro, Elite A–C, UK Premier/Elite (4) | **Far Reach, Bruiser, Block, Intercept** (`1v1 Close Down` and `Anticipate` allowed) |
| PlayStyle bans — Championship & below | None (height caps & AMP ban only) |

---

## 11. Checklist for an optimal build

1. **Pick the archetype** for its signature PlayStyle+, prices and caps.
2. **Pick one specialization** (or none) and note its three requirements. Its PlayStyle+ replaces one of your two signature PlayStyle+ (you choose which), so you still end with two PlayStyle+.
3. **Pick the custom PlayStyles** and note their unlock requirements.
4. **Set height and weight.** Write down the in-match change.
5. **Write in-match targets** from the breakpoints ([FINISHER_BUILD.md](FINISHER_BUILD.md#every-breakpoint-and-meta-jump-in-the-data)).
6. **Subtract** height/weight, facilities and masteries from each target. That's what to buy, unless a PlayStyle or specialization needs more.
7. **Price it** with the tier table and your archetype's tiers ([ATTRIBUTE_COSTS.md](ATTRIBUTE_COSTS.md#tier-starting-value-and-cap-for-every-attribute--archetype)). Include weak foot and skill moves.
8. **Check Explosive** on both bought and in-match values.
9. **Check league rules:** height cap, AMP ban, PlayStyle bans.
