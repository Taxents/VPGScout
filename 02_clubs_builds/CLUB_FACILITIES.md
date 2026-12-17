---
id: club-facilities
title: "Club facilities: how they work, budget, limits, and the card catalogue in the game files"
scope: fc27-clubs-11v11-competitive
topics: [facilities, club-budget, reputation, attribute-boosts, playstyles, ai-teammates, clubs-mode]
game_version: "FC 27 game files from Steam build 27.0.9287213 (TU 1.1.0); web sources to 2026-11-03"
sources: [game-files, ea-official, community, user, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  What club facilities do in FC 27 11v11 Clubs: club-wide attribute boosts, PlayStyles and PlayStyle+
  for human players (player facilities) or AI teammates (AI facilities), bought from a budget that
  grows with club reputation and is never spent. Includes the 34-card, 3-tier catalogue in the game
  files with costs and boosts, and evidence that live Clubs uses a different, larger catalogue.
related: [build-rules, in-match-value-and-specialization-rule, in-game-confirmations-2026-11, vpg-premier-rules, archetype-perks, clubs-coverage-map]
---

# Club facilities

## Answer first

- **What they are.** Facility cards are club-wide boosts that the club manager switches on `[GAME]` (loc `TUT_CLUBS_FACILITIES_*`).
  - **Player facilities** give "attribute boosts, Playstyles and Playstyles+ for all human controlled players".
  - **AI facilities** boost AI teammates only, sorted by position group: attackers, midfielders, defenders and goalkeepers (loc `CLUB_FACILITY_AI_FILTER_*`).
- **Where they apply:** League, Playoff and Friendly matches `[GAME]` (loc `TUT_CLUB_FACILITIES_1_DESC`).
  - **VPG league and cash-cup games are played as Club Friendly lobbies.** The lobby or pause menu reads "CLUB FRIENDLY", "Friendly Match" or "Freundschaftsspiel" in our VOD notes `[VOD n=15+]` (`07_vod_analysis/notes`: sb9, cashcup, digital, ukA–C, nayshor and others). Facilities therefore apply in VPG matches `[GAME]` + `[ANALYSIS]`.
  - Whether facilities apply in EA's own cups and live tournaments isn't stated.
- **Budget.** Player and AI cards share one budget, and the budget grows with club reputation `[GAME]` + `[COMMUNITY]`.
  - "Facility Budget is never lost", so a club can try combinations freely `[GAME]` (loc `TUT_CLUBS_FACILITIES_2_DESC`).
  - The budget is set by **reputation level 1–10**, earned through fans from Club Milestones. Values seen: 1.9 M at level 7, 2.1 M at 8, 2.3 M at 9, 2.5 M at 10 (50 million fans) `[COMMUNITY]` ([dtgre, Sep 2026](https://www.dtgre.com/2026/09/ea-fc-27-club-milestones-fans-reputation-guide.html)).
  - FC 26 had 1 M at level 1 and 1.5 M at level 5 `[FC 26]` ([ProLeague](https://proleague.de/en/news/ea-sports-fc-26-clubs-facility-guide-en)).
- **How facilities stack with your build** (all `[USER]`, confirmed in game, already in `in-game-confirmations-2026-11.md`):
  - they add to the in-match value;
  - they can take an attribute past the archetype cap, up to 99;
  - they don't count toward PlayStyle unlocks or specialization requirements;
  - they aren't included in the edit screen's "Attribute Totals".
- **The cards in the game files don't match live Clubs.** The squad DB holds 34 player cards with three tiers each (table below). The loc holds 78 card names, including AI cards and cards not in the DB. The user's club set includes **Acceleration +9 and Reactions +3**, and no combination of the on-disk cards can produce either (see [Live vs on-disk](#live-vs-on-disk)). So live cards and values most likely come from EA's servers, as AP costs do `[ANALYSIS]`.

## Rules from the game's own text

All `[GAME]`, loc strings in `eng_us`. These are text, not tuning values.

| Rule | In-game text (key) |
|---|---|
| Who it affects | "Facility Cards offer attribute boosts, Playstyles and Playstyles+ for all human controlled players in League, Playoffs and Friendlies matches." (`TUT_CLUBS_FACILITIES_1_DESC`) |
| Who sets them | "Club Managers can allocate the Club Facility Budget to activate Facility Cards." (`TUT_CLUBS_FACILITIES_2_DESC`) |
| Budget not spent | "Facility Budget is never lost so experiment with different combinations." (same key) |
| Budget growth | "Higher Club Budgets are unlocked by earning fans and leveling up to higher reputation levels" (`TUT_CLUBS_FACILITIES_3_DESC`) |
| Card actions | Buy, Sell, Refund, Upgrade, Downgrade, with a purchase cost and an upgrade cost (`TXT_CLUBS_FACILITIES_*`) |
| Two cost lines | "Player Facilities Cost" and "AI Facilities Cost" (`TXT_CLUBS_PLAYER_FACILITIES_COST`, `TXT_CLUBS_AI_FACILITIES_COST`) |
| PlayStyles from facilities | "Equipped because your club has a Facility equipped." and "Duplicate of Club Facility PlayStyle" (`TXT_PLAYSTYLES_EQUIPPED_VIA_CLUB`, `TXT_DUPLICATE_OF_CLUB_FACILITY`) |
| Card groups | Club Staff, Coaches, Equipment, Training Grounds (`CLUB_FACILITY_FILTER_0–3`) |
| Reputation tiers | Hometown Hero, Up and Coming, Well Known, World Renowned (`PROCLUBS_REPUTATION_TIER_*`) |
| Reputation also sets | the "AI Squad Rating" (`CLUBS_REPUTATION_AI_RATING_LABEL`) |

**What follows for a build** `[ANALYSIS]`:

- A PlayStyle the club already gives through a facility is flagged as a duplicate in your custom slots. Don't spend a silver slot on it; use the slot for a different PlayStyle.
- A facility PlayStyle reaches every human player, so a facility PlayStyle+ is a PlayStyle+ outside the 2 PlayStyle+ limit of a build (`in-match-value-and-specialization-rule.md`). Whether a facility PlayStyle+ also counts toward any league PlayStyle ban is a league question. Check it against `03_competitive_scene/vpg-premier-rules.md`, since several VPG-banned PlayStyles (Block, Anticipate, Intercept, Bruiser) appear on cards.

## The card catalogue in the game files

**Source:** squad DB tables `clubcustomization_facilitycards` (card, tier, cost, group) and `clubcustomization_cardeffects` (effect type 1 = attribute, 2 = PlayStyle; impact 2 = PlayStyle+), with names from loc `CLUBS_FACILITY_CARD_NAME_<n>` `[GAME]`. The PlayStyle IDs were checked against the squad DB's `signature_playstyles`, which gives every archetype's known signatures correctly.

**Treat this as the on-disk catalogue, not the live one** (see [Live vs on-disk](#live-vs-on-disk)). It's still the best guide to how cards are structured:

- two attributes per card;
- tiers at roughly +2, +5 and +5 (or +7) with a PlayStyle;
- costs of 0.1 to 1.5 M per tier.

| # | Card | Group | Tier 1: cost, boosts | Tier 2 | Tier 3 | Tier 3 PlayStyle |
|---|---|---|---|---|---|---|
| 0 | Equipment Manager | Club Staff | 0.2 M: Jumping +1, Stamina +2 | 0.5 M: Jumping +2, Stamina +5 | 0.8 M: Jumping +3, Stamina +5 | Quick Step |
| 1 | Head Groundskeeper | Club Staff | 0.2 M: Balance +2, Ball Control +2 | 0.5 M: Balance +5, Ball Control +5 | 0.8 M: Balance +5, Ball Control +5 | Rapid |
| 2 | Performance Analyst | Club Staff | 0.2 M: Vision +2, Short Passing +2 | 0.5 M: Vision +5, Short Passing +5 | 0.8 M: Vision +5, Short Passing +5 | Incisive Pass |
| 3 | Scout | Club Staff | 0.1 M: Att. Positioning +2, Def. Awareness +2 | 0.4 M: Att. Positioning +5, Def. Awareness +5 | 0.7 M: Att. Positioning +7, Def. Awareness +7 | – |
| 4 | Sports Psychologist | Club Staff | 0.1 M: Aggression +2, Composure +2 | 0.4 M: Aggression +5, Composure +5 | 0.7 M: Aggression +5, Composure +5 | Long Ball Pass |
| 5 | Sports Scientist | Club Staff | 0.2 M: Acceleration +2, Reactions +2 | 0.5 M: Acceleration +5, Reactions +5 | 0.8 M: Acceleration +5, Reactions +5 | First Touch |
| 6 | Att. Tactical Coach | Coaches | 0.1 M: Att. Positioning +2, Vision +2 | 0.4 M: Att. Positioning +5, Vision +5 | 0.7 M: Att. Positioning +5, Vision +5 | Acrobatic |
| 7 | Def. Tactical Coach | Coaches | 0.1 M: Interceptions +2, Def. Awareness +2 | 0.4 M: Interceptions +5, Def. Awareness +5 | 0.7 M: Interceptions +5, Def. Awareness +5 | Inventive |
| 8 | Fitness Coach | Coaches | 0.2 M: Jumping +2, Stamina +2 | 0.5 M: Jumping +5, Stamina +5 | 0.8 M: Jumping +5, Stamina +5 | Trickster |
| 9 | GK Coach | Coaches | 0.1 M: GK Diving +2, GK Positioning +2 | 0.4 M: GK Diving +5, GK Positioning +5 | 0.7 M: GK Diving +5, GK Positioning +5 | – |
| 10 | Passing Coach | Coaches | 0.2 M: Long Passing +2, Short Passing +2 | 0.5 M: Long Passing +5, Short Passing +5 | 0.8 M: Long Passing +5, Short Passing +5 | Low Driven Shot |
| 11 | Shooting Coach | Coaches | 0.3 M: Finishing +2, Long Shots +2 | 0.6 M: Finishing +5, Long Shots +5 | 0.9 M: Finishing +5, Long Shots +5 | Chip Shot+ |
| 12 | Tackling Coach | Coaches | 0.3 M: Standing Tackle +2, Sliding Tackle +2 | 0.6 M: Standing Tackle +5, Sliding Tackle +5 | 0.9 M: Standing Tackle +5, Sliding Tackle +5 | Jockey+ |
| 13 | Technical Coach | Coaches | 0.3 M: Ball Control +2, Dribbling +2 | 0.6 M: Ball Control +5, Dribbling +5 | 0.9 M: Ball Control +5, Dribbling +5 | Intercept |
| 14 | Agility Poles | Equipment | 0.3 M: Agility +2, Dribbling +2 | 0.6 M: Agility +5, Dribbling +5 | 0.9 M: Agility +5, Dribbling +5 | Technical |
| 15 | Ball Cannons | Equipment | 0.1 M: GK Handling +2, GK Reflexes +2 | 0.4 M: GK Handling +5, GK Reflexes +5 | 0.7 M: GK Handling +5, GK Reflexes +5 | – |
| 16 | Finishing Net | Equipment | 0.3 M: Finishing +2, Curve +2 | 0.6 M: Finishing +5, Curve +5 | 0.9 M: Finishing +5, Curve +5 | Finesse Shot |
| 17 | Football Tennis Net | Equipment | 0.1 M: Heading Acc. +2, Volleys +2 | 0.4 M: Heading Acc. +5, Volleys +5 | 0.7 M: Heading Acc. +5, Volleys +5 | Long Throw |
| 18 | GPS Vests | Equipment | 0.2 M: Stamina +2, Att. Positioning +2 | 0.5 M: Stamina +5, Att. Positioning +5 | 0.8 M: Stamina +7, Att. Positioning +7 | – |
| 19 | Mini Goals | Equipment | 0.3 M: Finishing +2, Short Passing +2 | 0.6 M: Finishing +5, Short Passing +5 | 0.9 M: Finishing +5, Short Passing +5 | Press Proven |
| 20 | Rebounders | Equipment | 0.1 M: Reactions +2, Volleys +2 | 0.4 M: Reactions +5, Volleys +5 | 0.7 M: Reactions +5, Volleys +5 | Slide Tackle |
| 21 | Set Piece Mannequins | Equipment | 0.2 M: FK Accuracy +2, Penalties +2 | 0.5 M: FK Accuracy +5, Penalties +5 | 0.8 M: FK Accuracy +5, Penalties +5 | Dead Ball |
| 22 | Speed Parachute | Equipment | 0.3 M: Acceleration +1, Sprint Speed +1 | 0.6 M: Acceleration +2, Sprint Speed +2 | 0.9 M: Acceleration +3, Sprint Speed +3 | – |
| 23 | Compression Boots | Equipment | 0.2 M: Strength +2, Shot Power +2 | 0.5 M: Strength +5, Shot Power +5 | 0.8 M: Strength +5, Shot Power +5 | Power Shot |
| 24 | Running Track | Training Grounds | 0.3 M: Sprint Speed +1, Stamina +1 | 0.6 M: Sprint Speed +2, Stamina +3 | 0.9 M: Sprint Speed +3, Stamina +5 | Anticipate |
| 25 | Training Pitch | Training Grounds | 0.2 M: Crossing +2, Long Passing +2 | 0.5 M: Crossing +5, Long Passing +5 | 0.8 M: Crossing +5, Long Passing +5 | Pinged Pass |
| 26 | Weight Room | Training Grounds | 0.2 M: Jumping +2, Strength +2 | 0.5 M: Jumping +5, Strength +5 | 0.8 M: Jumping +5, Strength +5 | Block |
| 27 | Yoga Instructor | Training Grounds | 0.2 M: Agility +2, Balance +2 | 0.5 M: Agility +5, Balance +5 | 0.8 M: Agility +5, Balance +5 | Aerial Fortress |
| 28 | VR Room | Training Grounds | 0.2 M: Finishing +2, Short Passing +3 | 0.5 M: Finishing +4, Short Passing +5 | 1.1 M: Finishing +4, Short Passing +5 | Bruiser |
| 29 | Passing Drill | Coaches | 0.2 M: Interceptions +3, Long Passing +2 | 0.5 M: Interceptions +5, Long Passing +5 | 1.1 M: Interceptions +5, Long Passing +5 | Whipped Pass |
| 30 | Low Driven Drill | Equipment | 0.2 M: Balance +2, Vision +3 | 0.5 M: Balance +5, Vision +5 | 1.1 M: Balance +5, Vision +5 | Gamechanger |
| 31 | Strength Drill | Coaches | 0.3 M: Strength +2, Standing Tackle +2 | 0.6 M: Strength +4, Standing Tackle +4 | 1.3 M: Strength +4, Standing Tackle +4 | Tiki Taka+ |
| 32 | Agility Drill | Club Staff | 0.3 M: Agility +2, Ball Control +2 | 0.6 M: Agility +3, Ball Control +4 | 1.3 M: Agility +3, Ball Control +4 | Technical+ |
| 33 | Quick Finishing Drill | Equipment | 0.3 M: Sprint Speed +2, Finishing +2 | 0.6 M: Sprint Speed +3, Finishing +3 | 1.5 M: Sprint Speed +3, Finishing +3 | Power Shot+ |

**Reading the table** `[GAME]` + `[ANALYSIS]`:

- **Cost is the tier's price.** Whether upgrading to a tier costs that tier's full price or only the difference isn't in the data.
- **Tier 3 mostly adds a PlayStyle on top of tier 2's attributes.** Five cards add only attributes at tier 3: Scout, GPS Vests, Speed Parachute, GK Coach and Ball Cannons.
- **Five cards give a PlayStyle+, and no other card on disk does:**
  - Shooting Coach (Chip Shot+);
  - Tackling Coach (Jockey+);
  - Strength Drill (Tiki Taka+);
  - Agility Drill (Technical+);
  - Quick Finishing Drill (Power Shot+, 1.5 M).
- **Pace is scarce and dear.** On disk, Acceleration comes only from Sports Scientist (+2 / +5) and Speed Parachute (+1 / +2 / +3). The most Acceleration on-disk cards can give is +8.
- **FC 26 descriptions differ.** ProLeague's FC 26 guide pairs several of these cards with other PlayStyles: Performance Analyst with Tiki Taka, VR Room with Long Throw+, Passing Drill with Intercept `[FC 26]`. So the PlayStyle on each card changes between games, and maybe between live updates.

## Live vs on-disk

| Check | On-disk catalogue | Live (user's club, `[USER]`) | Verdict `[ANALYSIS]` |
|---|---|---|---|
| Acceleration | max +8 (+5 Sports Scientist, +3 Speed Parachute) | **+9** | Can't be built from on-disk cards |
| Reactions | only +2 or +5 (Sports Scientist, Rebounders) | **+3** | Can't be built from on-disk cards |
| Interceptions, Jumping, Volleys, Def. Awareness, Balance, Strength | values available on disk | +5, +4, +2, +2, +2, +2 | Possible, but not a strong test |
| Card names | 34 player cards (IDs 0–33) | loc has 78 names (IDs 0–77) | IDs 34–77 aren't in the DB tables |

- **The loc names that aren't on disk (IDs 34–77)** include `[GAME]`:
  - AI cards: AI Speed Parachute, AI Tactical Analyst, AI GPS Tracking System, AI Tackling Coach, AI Trigger Drill, AI Head Groundskeeper, AI Footwork Specialist, AI Defensive Tactical Coach, AI Technical Coach, AI Finishing Net, AI Scout;
  - new player-side names: Player Training, Goalkeeping Coach, Training Dummies, Reaction Balls, Ball Tracking Drill, Trampoline, Pressure Clearance Drill, Reaction Lights, Smart Pitch, Cones & Markers, High-Performance Gym, Attacking Tactics Coach, Biomechanics Expert, Cognitive Trainer, Assistant Conditioning Coach, Weighted Headbands, Assistant Passing Coach, Shadow Marking Drill, Heat Maps, Cone Drills, Assistant High-Performance Coach, Passing Arcs & Gates, Balance Discs, Assistant Video Analyst, Weighted Vest, Sprint Track, Assistant Yoga Instructor, Assistant Physiotherapist, Aerial Heading Drill, Elite Conditioning Coach.
- **Where the live +9 Acceleration and +3 Reactions probably come from:** one or more of those cards, for example Sprint Track, Biomechanics Expert, Reaction Lights or Reaction Balls `[ANALYSIS]`. Their values aren't in the installed files.
- **To get the live catalogue:** read the in-game Facilities screen. A screenshot of each card's tiers is enough to rebuild this table for live Clubs.

## What this means for a VPG club

All `[ANALYSIS]`:

- **Facilities are a club decision, not a league ban** in any rule ingested so far (`vpg-premier-rules.md` §3). Every opponent is likely at reputation 10 with a 2.5 M budget, so facilities are probably close to equal between top sides. Check this against VOD or opponents' facility screens.
- **Build around your club's set.** Players should subtract their club's facility row from their in-match targets, as `BUILD_RULES.md` §11 does. A club that changes its facility set changes every player's ideal build.
- **Pace cards are worth more than their number suggests:**
  - Acceleration is linear, up to 99 (`01_game_mechanics/ATTRIBUTES.md`, Acceleration).
  - The Explosive acceleration type reads in-match values (`acceleration-types.md`). Acceleration from facilities therefore helps meet Explosive's Acceleration ≥ 80. Agility from a facility also raises Agility − Strength, the other Explosive gate.
- **AI cards matter only when AI fill-ins play.** VPG keepers are always human `[USER]`, so AI GK cards are wasted in VPG matches. AI outfield cards help only if a slot is filled by AI.

## Confidence and gaps

- **High:** the rules quoted from in-game text, and the on-disk catalogue as data.
- **Medium:** the budget per reputation level (one community source for FC 27).
- **Low:** anything about live card values. The on-disk table is shown only because nothing better is available offline.
- **Gaps:**
  - the live card list, tiers and costs;
  - the exact budget at levels 1–6;
  - whether tier costs add up or replace each other;
  - whether facilities apply in EA cups and live tournaments (VPG uses Friendly lobbies, which are covered);
  - whether a facility PlayStyle counts toward PlayStyle unlocks (most likely not, like attribute boosts);
  - whether two cards that boost the same attribute stack fully (the user's +9 Acceleration suggests they do);
  - how many cards can be active at once, beyond the budget limit.
