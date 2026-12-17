---
id: fc27-gameplay-changes-fc26-to-fc27
title: What changed from FC 26 to FC 27 for 11v11 Clubs (gameplay and Clubs systems)
scope: fc27-clubs-11v11-competitive
topics: [shooting, keepers, passing, crossing, defending, fatigue, playstyles, archetypes, progression, clubs-rules]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03); launch tuning unchanged since release"
sources: [ea-official, game-files, community, analysis, user]
confidence: medium
updated: 2026-11-03
summary: >
  Every FC 26 → FC 27 change EA announced in the pre-release Gameplay Deep Dive (29 Jul 2026) and The Grounds &
  Clubs Deep Dive (4 Aug 2026), plus later EA posts. Grouped by shooting, keepers, passing and crossing,
  defending (split into AI-only and human-relevant), stamina, PlayStyles, archetypes and progression, and Clubs
  rules. Each item is marked for whether it matters when all 11 players are human (VPG).
related: [fc27-version-timeline, fc27-title-updates-clubs, fc27-known-issues]
---

# FC 26 → FC 27: what changed for 11v11 Clubs

Main sources:
- [EA Gameplay Deep Dive, 29 Jul 2026](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-gameplay-deep-dive), called "GDD" below.
- [EA The Grounds & Clubs Deep Dive, 4 Aug 2026](https://www.ea.com/games/ea-sports-fc/fc-27/news/pitch-notes-fc27-the-grounds-deep-dive), called "CDD" below.

The GDD's sections are Defending, Corner Kicks and Crossing, Attacking Spatial Awareness and Creative Runs, Passing Updates, Off-Balance Dribbling, and PlayStyles and Attributes. **It has no goalkeeper, stamina, free-kick or penalty section** [EA].

"Human?" column: **Yes** = it changes what a human-controlled pro does; **AI** = AI teammates or fill-ins only; **Both**.

## Answer first: the eight changes that matter most in all-human 11v11

1. **AI defenders no longer auto-tackle in Competitive** (Clubs is Competitive). For humans, manual jockey is faster and manual stand-tackle range is longer. Defending is now a human skill [EA GDD].
2. **The Low Driven shot speed boost is gone.** Shot speed comes from shooting attributes and input power only. Low Driven / Low Driven+ keep an accuracy boost [EA GDD; GAME: all `PlayStyleLowDriven_Speed*` = 1].
3. **Crosses go "into space more often"**, and aim and power matter more. Clean headers are rarer but "more accurate than in FC 26" when they connect [EA GDD].
4. **Through passes follow your stick strictly** (no steering to open lanes). Dinked passes are fully manual [EA GDD].
5. **Corners were reworked**: the camera shifts to the box, you get free movement, there's no auto-positioning, and Avoidance is on R1/RB [EA GDD].
6. **Long-term fatigue is back in Clubs** (FC 26 used a sprint meter that fully refilled). It was reintroduced by TU 1.0.1 [EA]. It applies to your controlled pro [USER].
7. **Quick Step and Rapid were nerfed** (Acceleration matters more). **Technical, Finesse and Precision Header narrowed the gap between PS and PS+.** **Tiki Taka and Pinged Pass lost their receiver trap-error reduction** [EA GDD].
8. **Clubs moved into The Grounds.** All archetypes unlocked, free resets and per-attribute edits, account-wide Masteries, Amps, Leagues and Playoffs back, and AP re-priced on 22 Oct [EA CDD; EA Archetypes Update].

---

## 1. Shooting

| Change [EA GDD unless noted] | Human? | Data check / notes |
|---|---|---|
| "Removed the shot speed boost previously applied to low-driven shots." "Shot velocity now scales purely based on core shooting Attributes and input power." Low Driven / Low Driven+ still give an accuracy boost | Yes | [GAME] every `PlayStyleLowDriven_Speed*` graph is flat 1; the error cut remains (WR `SHOOTING.md`, `PLAYSTYLES.md`). [EA] the [What are PlayStyles](https://www.ea.com/games/ea-sports-fc/fc-27/news/what-are-playstyles) page still says "faster ball travel"; the data sides with the GDD |
| Finesse Shot: spin, animation speed and off-angle effectiveness scale more with attributes. The gap between base, Finesse Shot and Finesse Shot+ is narrower | Yes | [GAME] finesse side spin is keyed to Curve (full at 100, 95 with PS, 90 with PS+) |
| Headers from crosses and corners: clean contact is harder, but "headers are more accurate than in FC 26" when made | Yes | No numbers |
| Power, chip, first-time, volley and trivela shots | n/a | **Not mentioned in the GDD.** FC 26 rules carry over: Timed Finishing removed in FC 26 and double-tap = Low Driven; trivela needs Gamechanger [EA, FC 26 Deep Dive, labelled history] |
| Post-launch: "low driven shots, particularly towards the near post, can be stronger than other options"; EA "pretty happy with the current balance between shooting and goalkeeping" | Yes | [EA, 30 Sep, [Launch Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-gameplay-developer-launch-update)] |
| Post-launch: fewer shots but higher conversion; "assessing the accuracy of specific shot types alongside goalkeeper positioning" | Yes | [EA, 28 Oct, [October Dev Notes](https://www.ea.com/en/games/ea-sports-fc/fc-27/news/fc27-october-gameplay-developer-notes)]. No change yet. Data is all-mode, not Clubs |

## 2. Keepers

- **Answer: EA announced no keeper change for FC 27.** The GDD has no goalkeeper section, and no title update has touched keeper behaviour [EA].
- [EA] Keepers come up only as "shooting and goalkeeping" balance (30 Sep) and the GK-positioning investigation (28 Oct). A human-keeper fix in TU 1.1.0 was PC-only: the mouse froze when playing as GK on mouse and keyboard [EA, [TU 1.1.0](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc27-title-update-v1-1-0)].
- [FC 26, labelled history] FC 26 needed keeper fixes against first-time shots in its TU 1.2.0 and Holiday Update (see WR `SHOOTING.md`). Whether FC 27 launched with those fixes is not stated by EA.
- [GAME] The actual FC 27 keeper model (dive pre-set window, near-post bias, error curves) is in WR `SHOOTING.md` and belongs in `06_goalkeeping/`.
- [COMMUNITY, EA forums, not verified] Users say "Pro GKs really need some balancing".
- Archetype pricing: Shot Stopper GK Reflexes got cheaper and GK Positioning dearer; Sweeper Keeper the reverse on GK Positioning [EA, Archetypes Update]. See [TITLE_UPDATES.md](TITLE_UPDATES.md#the-grounds-developer-archetypes-update-19-oct-live-by-22-oct-0200-pt).

## 3. Passing and crossing

| Change [EA GDD] | Human? | Note for 11v11 [ANALYSIS] |
|---|---|---|
| **Crossing rework:** "Crosses will now be delivered into space more often." Aim and power have more effect, so a cross can miss everyone | Yes | A crosser's aim and the runner's timing decide headers. A tall static CB target gains less; see VOD notes `formations.md` §2.6 |
| Through passes (ground and lobbed) no longer steer "toward open lanes away from your aim"; "Passes now strictly follow your directional input" | Yes | Fewer assisted through balls; precision passers gain. For the striker: runs must be on the passer's actual line |
| Dinked passes (ground and through): "a fully manual system" | Yes | Only fully manual users get value |
| Pinged Pass PlayStyle: receiver trap-error reduction removed; now delivery only | Yes | The receiver's First Touch / Ball Control matters more |
| Tiki Taka: animation speed boost and receiver trap-error reduction removed | Yes | Nerf |
| Attacking spatial awareness, curved runs, pass-and-follow runs, a limit on manually triggered run distance, and creative runs | AI | AI teammates' runs only. Irrelevant with 10 humans except for fill-ins |
| Post-launch: pass completion up, feedback split; no passing change planned | n/a | [EA, Oct Dev Notes] |
| Post-launch: interceptions by "players using items with lower defensive attributes may be too effective" | Both | [EA, Launch Update] FUT wording ("items"), but the passing-lane read is shared code |

## 4. Defending: AI-only vs human

**Answer:** in Competitive (and so in Clubs), FC 27 moved ball-winning from the AI to the human. AI defenders keep shape, and humans got faster jockey and longer tackles [EA GDD].

| Change [EA GDD] | Applies to | Human? |
|---|---|---|
| AI defenders no longer try to win the ball automatically when a dribbler gets close; they support "through positioning". They can still win loose balls, or the ball when a dribbler runs into them. **Competitive only** | AI defenders (fill-ins, and teammates while you control someone else; in Clubs every human is fixed, so only AI fill-ins) | AI |
| AI defensive reach for interceptions reduced; manually controlled defenders reach further | Both | Both: human interceptors gain against AI |
| "Increased jockey speed compared to FC 26" for manually controlled defenders | Humans | Yes |
| Longer range for manually triggered standing tackles | Humans | Yes |
| Teammate Contain marks from "a slightly longer distance than before" | AI teammate called in | AI (no teammate contain in Clubs, where each human controls one pro) [ANALYSIS] |
| Jockey PlayStyle: non-PlayStyle players get faster jockey sprint acceleration; PS/PS+ lose some of the sprint boost when exiting Jockey | Humans | Yes. The Jockey PlayStyle gap shrinks |
| Intercept PlayStyle: non-PlayStyle players with high Interceptions get more reach and keep possession more | Humans | Yes. VPG Premier bans Intercept [USER rule in CONVENTIONS] |
| Off-balance dribbling: with enough Balance, Agility and Dribbling, a dribbler keeps control after "a collision, bump, or shoulder challenge" | Ball carrier | Yes. Shoulder-barge defending is weaker against agile builds |

Post-launch [EA]:
- Successful tackles rose as players adapted (28 Oct).
- Fullbacks dropping too early is the biggest feedback item, and TU 1.2.0 fixes it. That is AI positioning [ANALYSIS: matters only for AI fill-ins].
- High lines "can put too much pressure on the opposition": investigating.

[COMMUNITY, EA forum, Clubs-specific, opinion] The 1v1 defensive buffs carry into 11v11 and make manual 11v11 "ping-pong"; the poster asks for separate Clubs tuning ([thread](https://forums.ea.com/discussions/fc-27-feedback-en/fc-27-clubs-defensive-buffs/13753451), 403, seen through search snippets only).

## 5. Stamina and long-term fatigue in Clubs

| | FC 26 Clubs (history) | FC 27 Clubs |
|---|---|---|
| Model | A sprint meter that refilled whenever you stopped sprinting, so it was effectively "unlimited stamina" [COMMUNITY: [Operation Sports, 22 Sep 2026](https://www.operationsports.com/ea-fc-27-is-removing-unlimited-stamina-from-clubs-and-it-might-radically-change-the-meta/)] | Launched the same way. Long-term fatigue was reintroduced in TU 1.0.1 [EA] |
| EA wording | n/a | "In The Grounds 11v11 matches, increased the impact of fatigue on long-term player stamina" (1.0.1) [EA]. Reason: "infinite stamina could disproportionately benefit Clubs with more players" [EA, [2 Oct](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-launch-update)] |
| Controlled pro | n/a | Gets long-term fatigue [USER, confirmed in game]. On disk, the Competitive flag `DisableFatigueOnControlledPlayer` is True; the server or Clubs path evidently overrides it [GAME + ANALYSIS] |
| Stat effect | n/a | [GAME] Stamina 80 → 99 tires about 23.5 % slower long-term; sprint tiring 0.85 → 0.755 (WR `FC27_RESEARCH_FOR_AI.md`, Stamina) |
| Relentless PlayStyle | n/a | More recovery. Disruptor signature [GAME] |

Tactical knock-on (wing-backs fade, back fours more viable): VOD notes `formations.md` §2.5 [ANALYSIS]. Not repeated here.

## 6. PlayStyles and PlayStyle+

From the GDD unless noted [EA]:

| PlayStyle | FC 27 change | Who cares in VPG |
|---|---|---|
| Low Driven Shot | Speed boost removed; accuracy boost kept | Finisher signature (ST) |
| Finesse Shot | Attribute-scaled; smaller PS vs PS+ gap | Magician |
| Precision Header | Accuracy boost rebalanced; smaller PS vs PS+ gap | Target |
| Technical | Smaller PS vs PS+ gap | Magician |
| Rapid | Dribbling animation speed boost slightly reduced for PS and PS+ | Spark |
| Quick Step | Speed boost while dribbling and accelerating reduced for PS and PS+; "more importance to the Acceleration attribute" | Marauder; everyone's silver pick |
| Pinged Pass | Receiver trap-error reduction removed | Maestro, Recycler spec |
| Tiki Taka | Animation boost and trap-error reduction removed | Midfielders |
| Jockey | Exit sprint boost reduced for PS/PS+; non-PS jockey acceleration raised | Disruptor |
| Intercept | Non-PS high-Interceptions players get more reach | Recycler (banned in VPG Premier [USER]) |

Clubs-specific PlayStyle rules:
- [USER, confirmed in game] At level 55 every archetype has 2 PS+ and 4 silver. A Specialization's PS+ **replaces** one signature PS+ and adds no slot.
- [EA CDD] Signature Amps (tiers 3–4) can add PlayStyles or PlayStyles+ and Perks for a set number of matches. Up to 3 Amps can be equipped (2 Standard plus 1 Signature). The user's league bans AMPs [USER].
- [FC 26 history, EA TU 1.3.0] The signature PS upgraded to PS+ at level 75. No FC 27 statement found.
- 36 PlayStyles in total; Gamechanger replaced Trivela and Flair in FC 26 [EA / GAME, WR `PLAYSTYLES.md`].

## 7. Archetypes and progression

| Item | FC 26 (history) | FC 27 | Source |
|---|---|---|---|
| Archetype unlocks | One free; the other 12 cost Coins, FC Points or unlock items | **All archetypes unlocked by default** | [EA CDD]; FC 26 detail [COMMUNITY: [fcclub.gg](https://fcclub.gg/en/fc-27)] |
| Respec | Cost coins or a reset consumable | **Free.** You can also fine-tune single attributes from the world menu, Clubhouse or a Clubs/Rush lobby | [EA CDD] |
| Masteries | Per-archetype progression | **Account-wide permanent boosts** from milestones (e.g. Finisher level 10 gives +1 Finishing and +1 Composure on every archetype) | [EA CDD] |
| Amps | none | 4 tiers. Standard Amps (1–2) give attributes; Signature Amps (3–4) give PS / PS+ and Perks; they expire after a set number of matches | [EA CDD] |
| Consumables | n/a | Archetype-targeted AXP items with per-item level caps, "within the global maximum level cap" | [EA CDD] |
| AP pricing | n/a | Re-priced for all 13 archetypes on 22 Oct; AP reset; Attacking Positioning no longer needed for Specializations | [EA, [Archetypes Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update)] |
| Budget | n/a | 1,419 AP at level 55 | [USER, in game 2026-11-01] |
| Max archetype level | n/a | Level 75 per a guide. EA hasn't stated the global cap | [COMMUNITY: [Dexerto](https://www.dexerto.com/wikis/ea-fc-27/how-to-level-up-archetypes/)], unverified |

Full prices, tiers and caps: WR `ATTRIBUTE_COSTS.md` and `BUILD_RULES.md` (later `02_clubs_mode/`).

## 8. Clubs rules and structure

- [EA CDD] Clubs now lives inside **The Grounds**. You enter it through the Clubhouse. "including the return of Leagues and Playoffs".
- [EA] Platforms: PS5, Xbox Series X|S, PC and Switch 2 only. PS4, Xbox One and the original Switch have no Clubs.
- [EA CDD] New **Clubs Live Tournaments**: 11v11 events with set rounds, rewards and House Rules (Mystery Ball, King of the Hill, No Rules, Headers and Volleys, Survival, Long Range). These are novelty formats, not competitive rules [ANALYSIS].
- [EA CDD] Club Milestones (Bronze, Silver, Gold), weekly and seasonal objectives, and Elite Objectives for Elite Division clubs.
- [EA TU 1.1.0] Cross-play exists in Clubs; one fix concerns declining cross-play.
- [GAME / COMMUNITY: EA] Clubs matches use **Competitive** gameplay settings. Authentic-only changes, such as the 1.0.1 jockey slider, never reach Clubs.
- [USER] Competition rules (heights, PlayStyle bans, AMP bans) are set by the league, not the game. See `03_competitive_scene/`.

## Confidence and gaps

- **High:** the GDD and CDD items (quoted from EA), the stamina history, and the Archetypes update.
- **Medium:**
  - FC 26 baselines from community sources (fcclub.gg, Operation Sports).
  - The "Human?" column, which is [ANALYSIS] from EA's wording. EA doesn't say which changes apply to Clubs specifically, beyond "Competitive".
- **Gaps:**
  - No EA statement on FC 27 keeper changes, free kicks, penalties, power, chip or first-time shots, so FC 26 behaviour is assumed unless the game data shows otherwise.
  - No numbers for any GDD change except what WR found in the files.
  - The global level cap, AXP rates, and whether the signature PS+ still needs a level.
  - The forum threads (403) were seen only through search snippets.
