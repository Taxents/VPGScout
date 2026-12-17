---
id: glossary
title: "Glossary: in-game names, aliases and abbreviations for FC 27 11v11 Clubs"
scope: fc27-clubs-11v11-competitive
topics: [meta, glossary, playstyles, attributes, archetypes, specializations, positions, shot-types, pass-types, menu-terms, vpg-terms, abbreviations, labels]
game_version: "FC 27, TU 1.1.0 (in-game strings from the installed loc table, read 2026-11-03)"
sources: [game-files, community, user, analysis]
confidence: high
updated: 2026-11-03
summary: >
  Exact in-game names (from the game's English loc strings), aliases, code names and one-line meanings
  for every PlayStyle, attribute, archetype, specialization, position, player role, shot type, pass
  type, Clubs menu term, VPG term and abbreviation used in this collection, plus the claim-label
  legend (new and legacy). Use it to normalise names before searching the collection.
related: [conventions, playstyles, attributes, build-rules, vpg-premier-rules, scope-audit]
---

# Glossary

**How to use.** Search the collection by the **in-game name** in the first column; the aliases column lists other spellings used in files, guides and the game data. In-game names were checked against the installed English loc table (`loc/eng_us.tsv`, read only, `[GAME]`). Meanings are one line. The detail lives in the topic files named in each section.

## 1. Claim labels

| Label | Meaning | Legacy label in ingested files |
|---|---|---|
| `[GAME]` | Read from FC 27 game files or the binary | **In data**; "Verified in code" (`ATTRIBUTES_BINARY.md`) |
| `[EA]` | Official EA text: pitch notes, title-update notes, in-game text | **Community** with an ea.com link (the old files lumped EA posts under "Community") |
| `[VPG-DATA]` | VPG public API match data | "VPG data" (`VPG_FORMATIONS_back4_vs_352.md`) |
| `[VOD n=…]` | Our own review of top-level footage | (none in the ingested files) |
| `[COMMUNITY]` | Guide, creator or forum clearly about 11v11 Clubs | **Community** with a non-EA link. Many of these are **not** Clubs-specific; see `SCOPE_AUDIT.md` |
| `[COMMUNITY, not Clubs-specific]` | General FC 27 or FUT source; no weight | (unlabelled in old files) |
| `[ANALYSIS]` | Our reasoning | **Inferred**; "Analysis"; "assumption" |
| `[ESTIMATE]` | Number derived with stated assumptions | "estimate" |
| `[USER]` | Stated or checked in game by the user | **In game**, **Confirmed in game**, "User, in game", "your report" |
| (gap) | Not known | **Not found**, **Unknown** |

## 2. Clubs modes and menu terms

| In-game name | Aliases | Meaning |
|---|---|---|
| Clubs | Pro Clubs, FC Clubs | The online mode where each human controls one created pro. 11v11 league play happens here |
| The Grounds | Telstar (code name) | FC 27's hub that contains Clubs, Rush and Kickabouts |
| Rush | 5v5, Clubs Rush, "in-world Rush" | Small-sided mode. **Out of scope** |
| Kickabout | Kickabouts | Casual matches. **Out of scope** |
| Drop-in | drop-ins | Matchmade casual Clubs. **Out of scope** |
| Archetype | class | One of 13 player templates. Each sets signature PlayStyles, attribute tiers, starting values, caps and body ranges. Each archetype levels on its own |
| Archetypes (menu) | Player Management › Archetypes | Where you choose the archetype, buy attributes, slot PlayStyles and pick a specialization |
| Signature PlayStyles | signatures | The archetype's two fixed PlayStyles. They become PlayStyle+ at levels 20 and 55 `[COMMUNITY]` |
| Specializations | specs, "spec" | Optional upgrade. Three per archetype, each needing three attributes at 90/90/92 (bought). Its PlayStyle+ **replaces** one signature PlayStyle+ and adds a perk `[USER]` |
| PlayStyles | traits (old FIFA name; code `Trait`) | Special abilities that change animations and multipliers. Silver in custom slots |
| PlayStyle+ | PS+, gold, "Icon" (code name), plus | The stronger tier. At level 55 every pro has exactly two |
| Empty PlayStyle Slot | custom slot, silver slot | Four custom (silver) slots by level 55, opening at levels 5, 15, 40 and 55 |
| Masteries | progression boosts | Permanent +1s from levelling archetypes (levels 10, 30, 55). They count on **every** archetype |
| AMP | AMPs, Archetype AMP item | Consumable attribute or PlayStyle boost for a set number of matches. **Banned in VPG Premier** `[USER]` |
| Club Facilities | facilities; Player Facilities tab; AI Facilities tab | Club upgrades that add attributes (and some PlayStyles) in match. Player facilities apply to humans, AI facilities to AI teammates |
| Perks | signature perks, specialization perk | Short in-match +5 boosts to three attributes (3-6 s), unlocked at levels 10 and 45 and by a specialization |
| Attribute Points | AP | The currency for buying attribute points and weak-foot or skill-move stars. 1,419 AP at level 55 `[USER]` |
| Archetype XP | AXP | Levels an archetype |
| Archetype Level Cap | level cap | 55 in FC 27 Clubs `[USER]`, `[COMMUNITY]` |
| Attribute Totals: ON / OFF | totals toggle | On the edit screen. OFF shows bought values; ON adds height/weight and masteries but not facilities `[USER]` |
| Reset | respec | Resetting attributes refunds AP. Free in FC 27 `[EA]`. It may unequip PlayStyles and the specialization |
| Acceleration Type | AcceleRATE, accel type, run type | Explosive, Controlled or Lengthy. Set from in-match values `[USER]`. See `acceleration-types` |
| Body | height and weight screen | Height and weight, which change attributes when you enter a match. See `height-and-weight` |
| Competitive (gameplay) | Competitive settings | Gameplay setting the research assumes for Clubs league play (Competitive vs Authentic) |
| Authentic (gameplay) | simulation | The other gameplay setting. Same shot data; different keeper deflection physics `[GAME]` |
| Precision Shooting | precision shot, "semi" assets | Optional shooting mode with ×0.85 error when aiming inside the post `[GAME]` |
| Timed Finishing | timed shot, double-tap finishing | Removed (FC 26). FC 27 has no shot-timing field; double-tap is now the Low Driven input `[EA]`, `[GAME]` |
| Player Roles | roles, Role / Focus | Tactical roles (e.g. Poacher, Advanced Forward). They govern **AI-controlled** players only |
| Tactics | Club Tactics, Custom Tactics, Mentality | Team instructions. In an all-human team they only affect AI fill-ins and the formation labels |
| Reputation | Club Reputation | Club level. In FC 26 it set the facility budget `[COMMUNITY, FC 26]` |
| Long-term fatigue | fatigue, stamina drain | Back in 11v11 Clubs in FC 27, and it hits your own pro `[USER]` |

## 3. Attributes (34 + weak foot and skill moves)

Abbreviations are the game's own three-letter archetype codes (`txt_archetype_attribute_abbr_*`). "Short label" is the game's compact label. Details: `01_game_mechanics/ATTRIBUTES.md`.

| ID | In-game name | Abbr | Short label / aliases | One-line meaning (FC 27 data) |
|---|---|---|---|---|
| 0 | Acceleration | ACC | Accel, pace (with SPD) | How fast you reach top speed. Linear value per point from 60 to 100 |
| 1 | Sprint Speed | SPD | Sprint, pace | Top speed. Best per point from 85 to 90, weak past 95 |
| 2 | Agility | AGI | | Turning and combo moves. Dribble stumbles gated at 75. Feeds the Explosive check |
| 3 | Balance | BAL | | Staying upright in contact and on turns |
| 4 | Jumping | JMP | | Jump height for headers and aerial duels |
| 5 | Stamina | STA | | Fatigue rate (×1.0 to ×0.765 from 80 to 99). Matters, because long-term fatigue hits your pro |
| 6 | Strength | STR | | Shoulder duels and shielding. Must be 10 below Agility for Explosive |
| 7 | Reactions | REA | | Reaction rate on loose balls and rebounds. Linear |
| 8 | Aggression | AGG | | Challenge intent. Mainly a PlayStyle unlock requirement |
| 9 | Composure | COM | | Pressure radius on shots and passes; penalty needle speed |
| 10 | Interceptions | INT | | Reaction time on blocks and traps (up to 95) |
| 11 | Att. Position | POS | Positioning, Attacking Positioning, Att. Positioning | Drives AI runs only; does nothing for a human-controlled pro |
| 12 | Vision | VIS | | Which complex passes the pass assist sees. No effect on shots |
| 13 | Ball Control | BAC | BC | Trap error from 65 up |
| 14 | Crossing | CRO | | Cross spin and accuracy |
| 15 | Dribbling | DRI | | Close control at speed |
| 16 | Finishing | FIN | | Shot error inside the box. Linear above 40, with a **step at 90 → 91** on first-timers |
| 17 | FK Accuracy | FKA | FK Acc., Free Kick Accuracy | Free-kick accuracy |
| 18 | Heading Accuracy | HEA | Heading Acc., Heading | Header aim cone. It does not win the header |
| 19 | Long Passing | LPA | Long Pass | Lob and long-pass accuracy (best 85-90) |
| 20 | Short Passing | SPA | Short Pass | Ground-pass accuracy |
| 21 | Defensive Awareness | DFA | Def. Aware, Def. Awareness, Marking (old) | Jockey reaction and defensive positioning |
| 22 | Shot Power | SHO | SP | Ball speed only. Each point above 67 counts 2.5× |
| 23 | Long Shots | LSH | LS | Shot error from outside the box (same curve as Finishing) |
| 24 | Standing Tackle | STT | Stand Tackle | Tackle animation speed and success |
| 25 | Sliding Tackle | SLT | Slide Tackle | Slide tackle success |
| 26 | Volleys | VOL | | Shot error on balls in the air (same curve as Finishing) |
| 27 | Curve | CRV | Swerve (code) | Pass swerve and finesse spin. **No effect on laced or power shots** |
| 28 | Penalties | PEN | | Penalty accuracy |
| 29 | GK Diving | GKD | | Dive coverage |
| 30 | GK Handling | GKH | | Catch vs parry |
| 31 | GK Kicking | GKK | | Goal-kick and kick distance |
| 32 | GK Reflexes | GKR | | Late-sight delay (2-tick floor at 90) |
| 33 | GK Positioning | GKP | GK Pos. | Keeper positioning |
| – | Weak Foot | WF | weak foot stars, ★ | Off-foot accuracy. 4★ → 5★ is the big shooting step (×0.85 → ×1.0) |
| – | Skill Moves | SM | skill stars | Which skill moves you can do |
| – | GK 1-On-1 | | | A game label for a keeper rating seen in the loc table. No Clubs attribute uses it |

## 4. Archetypes (13)

Signatures: the first becomes PlayStyle+ at level 20, the second at level 55 `[COMMUNITY]` (Pro Clubs HQ). The in-game category is shown in brackets.

| In-game name | Category | Signatures | One-line meaning |
|---|---|---|---|
| Shot Stopper | Goalkeeper | Far Reach, Deflector | Shot-stopping keeper. **Far Reach is banned in VPG** |
| Sweeper Keeper | Goalkeeper | Footwork, Cross Claimer | Ball-playing keeper for a high line |
| Progressor | Defender | Long Ball Pass, Anticipate | Ball-playing centre-back. **Anticipate banned in VPG** |
| Boss | Defender | Bruiser, Aerial Fortress | Physical stopper centre-back. **Bruiser banned in VPG** |
| Marauder | Defender | Quick Step, Whipped Pass | Fast attacking full-back or wing-back |
| Disruptor | Midfielder | Jockey, Relentless | Pressing and ball-winning holding midfielder |
| Recycler | Midfielder | Intercept, Press Proven | Box-to-box passer. **Intercept banned in VPG** |
| Maestro | Midfielder | Pinged Pass, Long Ball Pass | Deep playmaker |
| Creator | Midfielder | Incisive Pass, Inventive | Number 10 or creative midfielder |
| Spark | Forward | Trickster, Rapid | Explosive winger |
| Magician | Forward | Technical, Finesse Shot | Dribbling and finesse forward |
| Finisher | Forward | Low Driven Shot, First Touch | Penalty-box striker. **The user's archetype** |
| Target | Forward | Precision Header, Enforcer | Hold-up and aerial striker |

## 5. Specializations (39)

Game names from `txt_specialization_1..39` `[GAME]`. PlayStyle+, perk and needs are from Pro Clubs HQ `[COMMUNITY]`; the full table with AP costs is in `02_clubs_mode/BUILD_RULES.md` § 1. Some menu strings write "Shot stopper+" and "Sweeper keeper+" in lower case.

| Archetype | Specialization → PlayStyle+ (perk) |
|---|---|
| Shot Stopper | Shot Stopper+ → Cross Claimer+ (Quick Recovery); Octopus → Deflector+ (Anticipator); Spider → 1v1 Close Down+ (Boxer) **[banned in VPG]** |
| Sweeper Keeper | Sweeper Keeper+ → Far Throw+ (Box Defender); Launcher → Long Ball Pass+ (Distance Assister); Extra → Press Proven+ (El Loco) |
| Progressor | Progressor+ → Jockey+ (Wall Bounce); Pioneer → Pinged Pass+ (Unexpected Forward); Janitor → Quick Step+ (Last Player Back) |
| Boss | Boss+ → Slide Tackle+ (Physical Tackle Specialist); Capitano → Block+ (Sweeper) **[banned]**; Enforcer → Press Proven+ (Old School) |
| Disruptor | Disruptor+ → Intercept+ (Wide Recovery) **[banned]**; Destroyer → Slide Tackle+ (Give and GOOO); Anchor → Bruiser+ (Workhorse) **[banned]** |
| Marauder | Marauder+ → Slide Tackle+ (On the Move); Athlete → Bruiser+ (Wide Recovery) **[banned]**; Speedster → Rapid+ (Wing Burner) |
| Recycler | Recycler+ → Pinged Pass+ (Hard and Fast); Thief → Anticipate+ (Quick Fix) **[banned]**; Driver → Enforcer+ (Heart) |
| Maestro | Heartbeat → Relentless+ (Foot in and Run); Crasher → First Touch+ (Raider); Maestro+ → Technical+ (Give and GOOO) |
| Creator | Creator+ → Whipped Pass+ (Assistant); Architect → Dead Ball+ (Air Mail); Sniper → Power Shot+ (Stunning Shooter) |
| Spark | Joker → Whipped Pass+ (Selfless); Spark+ → Quick Step+ (Twinkle Toes); Ace → Chip Shot+ (Stunning Shooter) |
| Magician | Magician+ → First Touch+ (One, Two); Invader → Incisive Pass+ (Silver Platter); Hotshot → Power Shot+ (Cut and Shoot) |
| Finisher | **Finisher+ → Chip Shot+ (6th Sense)**; Hunter → Gamechanger+ (First Time Finisher); Presser → Relentless+ (Turnover Finisher) |
| Target | Target+ → Acrobatic+ (Line Breaker); Runner → Enforcer+ (High Speed Shooter); Roamer → Incisive Pass+ (Blind Passer) |

Note: "Enforcer" is both a Target signature PlayStyle and the name of a Boss specialization.

## 6. PlayStyles (36)

ID and code names are `[GAME]` (`PLAYSTYLES.md`). Meanings paraphrase the in-game descriptions `[GAME]` plus the data effect where it is known. **VPG-banned** = in the VPG Premier ban list `[USER]`.

| ID | In-game name | Aliases / code names | One-line meaning |
|---|---|---|---|
| 0 | Finesse Shot | Finesse, FS | Finesse shots get more curve and accuracy (difficulty ×0.95 / ×0.9 PS+) |
| 1 | Chip Shot | Chip | Faster, more accurate chips. Error ×0.5 silver, ×0.25 PS+: the biggest shot multiplier |
| 2 | Power Shot | PowerShot, supershot | Faster wind-up and more speed on power shots |
| 3 | Dead Ball | FK Specialist, SetplaySpecialist | Set pieces with more speed, curve and accuracy, plus a longer preview line |
| 4 | Precision Header | PowerHeader (code), Power Header (old name) | More header power and accuracy, plus precision header animations |
| 5 | Acrobatic | Acro | More accurate volleys and access to acrobatic volley animations |
| 6 | Low Driven Shot | LD, LowDriven, "LD+" when gold | More accurate, quicker low driven shots (error ×0.85 / ×0.8). Finisher signature |
| 7 | Gamechanger | Trailblazing (code); replaced Trivela and Flair | Unlocks trivela shots and improves fancy shots |
| 8 | Incisive Pass | IntoSpace, PassIntoSpace | More accurate through passes, more swerve, faster precision passes |
| 9 | Pinged Pass | BulletPass | Faster ground passes and more accurate driven passes (×0.85 / ×0.65) |
| 10 | Long Ball Pass | Lob, LobPassMaster | Faster, more accurate lobs and lofted through passes |
| 11 | Tiki Taka | TikiTaka | More accurate first-time and short ground passes |
| 12 | Whipped Pass | Cross, WhippedCrosses | Faster, more curved, more accurate crosses |
| 13 | Inventive | Inventive Pass (signature-slot name) | Lofted and fancy pass accuracy and outside-foot passes. **No effect found in the data** |
| 14 | Jockey | FastJockey | Faster sprint-jockey and jockey-to-sprint transition |
| 15 | Block | BrickWall | More reach on blocks. **VPG-banned** |
| 16 | Intercept | Intercepter | More reach on interceptions (×1.05 / ×1.1). **VPG-banned** |
| 17 | Anticipate | TackleVision | Better standing tackles that keep the ball at your feet. **VPG-banned** |
| 18 | Slide Tackle | SlideTackler | Slide tackles that stop the ball at your feet; PS+ adds coverage |
| 19 | Aerial Fortress | AerialMaster, Aerial (old) | Higher jumps and more aerial presence (+0.25 / +0.5 height) |
| 20 | Technical | TechnicalDribbler | Faster controlled sprint and tighter wide turns while dribbling |
| 21 | Rapid | SpeedDribbler | Faster sprint dribbling with fewer knock-on errors |
| 22 | First Touch | TrapMaster, FT | Less trap error and a quicker move into the dribble (trap ×0.8 / ×0.66). Finisher signature |
| 23 | Trickster | Trickster | Unique skill moves. PS+ adds more agile strafe dribbling |
| 24 | Press Proven | PossessionHolder | Tighter jog dribbling and better shielding |
| 25 | Quick Step | SprintAccelerationBoost, ExplosiveSprintBoost, QS | Faster acceleration in explosive sprint (burst ×1.7 / ×1.8) |
| 26 | Relentless | Relentless | Faster stamina regeneration. Also longer AI contain and press (AI-only part) |
| 27 | Long Throw | ThrowInSpecialist | Longer throw-ins |
| 28 | Bruiser | Bruiser | More strength in physical tackles. **VPG-banned** |
| 29 | Enforcer | Enforcer | More strength when shield-dribbling |
| 30 | Far Throw | GKFarThrow, LongThrower | Longer keeper throws |
| 31 | Footwork | SaveWithFoot | Foot-save animations; better against low shots |
| 32 | Cross Claimer | PunchClaimer, ComesForCrosses | Stronger punches and claims on crosses |
| 33 | **1v1 Close Down** | **Rush Out** (signature name and code `RushOut`), RushesOutOfGoal | Faster rushes, reflex and anticipation saves, better reads of close shots. **VPG-banned (as "Rush Out")** |
| 34 | Far Reach | FarReach | Long-distance dive animations; better against long shots (dive box ×1.1 / ×1.3). **VPG-banned** |
| 35 | Deflector | Deflector | Deflection animations and more speed on the ball out |

Leftover strings with no FC 27 PlayStyle ID: Flair, Trivela (both merged into Gamechanger), Power Header, Aerial, Quick Reflexes and Sure Hands (keepers) `[GAME]`, `[EA]` (FC 26 history).

## 7. Positions

The game's position abbreviations `[GAME]` (`SoccerFormationPosition_*`). VPG lineups record wing-backs as LM/RM `[VPG-DATA]`.

| Abbr | In-game full name | Aliases | Meaning |
|---|---|---|---|
| GK | Goalkeeper | keeper | Always a human in VPG `[USER]`. Height cap 192 cm |
| CB, LCB, RCB | Centre-Back | centre-half, CH | Height cap 187 cm in VPG `[USER]` |
| SW | Sweeper | | Not used in Clubs formations |
| LB, RB | Full Back | FB, fullback | Wide defender in a back four |
| LWB, RWB | Wingback | WB, wing-back | Wide player in a back three. **VPG records these as LM/RM** |
| CDM, LDM, RDM | Defensive Midfielder | DM, "6", holding mid | Midfielder in front of the defence |
| CM, LCM, RCM | Central Midfielder | "8" | Central midfielder |
| LM, RM | Wide Midfielder | WM | Wide midfielder. In VPG back-three lineups this is the wing-back |
| CAM, LAM, RAM | Attacking Midfielder | AM, "10" | Behind the striker(s) |
| LW, RW | Winger (Wide Midfielder/Forward) | W | Wide forward |
| CF, LF, RF | Centre Forward | | Withdrawn striker |
| ST, LS, RS | Striker | "9", forward | Striker. LS/RS = the two strikers in a front two |

**Player roles** (Tactics › Player Roles; AI-controlled players only) `[GAME]`: Goalkeeper, Sweeper Keeper, Ball-Playing Keeper, Fullback, Falseback, Wingback, Attacking Wingback, Inverted Wingback, Wide Back, Defender, Stopper, Ball-Playing Defender, Centre-Half, Holding, Deep-Lying Playmaker, Box-to-Box, Box Crasher, Playmaker, Half-Winger, Winger, Wide Playmaker, Wide Midfielder, Wide Half, False Winger, Inside Forward, Shadow Striker, Classic 10, Target Forward, False 9, Poacher, Advanced Forward, Roaming Striker.

## 8. Shot types

Details: `01_game_mechanics/SHOOTING.md`.

| Name | Aliases | Meaning |
|---|---|---|
| Laced shot | driven shot, normal shot, standard shot (`laces`) | The default shot (O / B). Topspin only, no side spin, so it dips but never bends |
| Finesse shot | placed shot, curler, R1 shot | Side-spin shot. Curve and the Finesse Shot PlayStyle matter |
| Power shot | power, "R1+L1" | Wind-up shot with the tightest error cone and a 40-tick wind-up. Bad first time |
| Low driven shot | LD, low driven, double-tap | Low, hard shot (double-tap shoot) |
| Chip shot | chip, dink | Lofted over the keeper |
| Trivela | outside of the foot | Outside-foot shot; needs Gamechanger, otherwise it becomes laced |
| Header | | Headed shot. Heading Accuracy aims it |
| Volley | half-volley | First-time shot on a ball in the air (Volleys attribute) |
| Acrobatic / bicycle / scissor | overhead kick | Acrobatic volley animations (Acrobatic PlayStyle) |
| First-time shot | first-timer, one-touch finish, FT shot | Shot without a touch. It pays an extra incoming-ball error term, and Finishing 91+ cuts that term |
| Precision shot | precision shooting, semi | Shot under Precision Shooting (×0.85 error inside the post) |
| Penalty | pen | Composure sets the needle speed |

## 9. Pass and cross types

| Name | Aliases | Meaning |
|---|---|---|
| Ground Pass | short pass, X / A | Standard pass |
| Driven Ground Pass | driven pass, pinged pass | Hard ground pass (Pinged Pass helps) |
| Through Ball | through pass, ground through | Pass into space (Incisive Pass helps) |
| Lobbed / Lofted Through Pass | lofted through, lobbed through ball | Over-the-top through pass (Long Ball Pass helps) |
| Lob Pass | lob, long ball, lofted pass | Lofted pass (Long Ball Pass, Long Passing) |
| Driven Lob | driven lofted pass | Flatter, faster lob |
| Cross | lofted cross | Standard cross (Whipped Pass, Crossing) |
| Early Cross | | Cross before reaching the byline |
| Driven Cross | whipped cross | Low, hard cross |
| Ground Cross | low cross, cutback (when pulled back) | Cross along the ground |
| Swerve pass | curved pass | Pass with added curve (Incisive Pass adds curve) |
| Precision pass | precision passing | Assisted-power pass mode (Incisive Pass makes it faster) |
| Lay-off / cutback | layoff | Pass back towards the shooter. The best first-time angle in data reading A |

## 10. VPG and competitive-scene terms

| Term | Meaning |
|---|---|
| VPG | Virtual Pro Gaming, the main competitive league platform for 11v11 Clubs |
| Esports Premier (EP) | VPG Europe cross-play top division (`Esports-Premier-PS5`), 26 teams in Season 20 |
| UK Premier | VPG United Kingdom top division (`English-Premier-CP`), 18 teams |
| Elite Pro, Elite A/B/C | VPG tiers below the Premier divisions. Still in scope as top-level play |
| English Championship A/B | VPG UK second tier. Check the tier before using it as top-level evidence |
| Season 19 / Season 20 (S19, S20) | VPG seasons. S19 = FC 26 (Aug-Sep 2026), S20 = FC 27 (from 26 Oct 2026) |
| md | Matchday |
| Team-match | One team's side of one match (two per match) |
| Cash cup | Prize tournament between top sides. In scope |
| Zewonka League 1 | A league of the same standard as VPG Premier (per `CONVENTIONS.md`) |
| Scrim | Practice match between clubs |
| Self-reported stats | VPG player stats entered by the clubs. Goals by position are only an estimate |
| Height caps | VPG Premier: GK 192, CB 187, others 182 cm `[USER]` |
| Banned PlayStyles | VPG Premier: Far Reach, Rush Out (1v1 Close Down), Bruiser, Block, Anticipate, Intercept `[USER]` |

## 11. Abbreviations

| Abbr | Means |
|---|---|
| AP | Attribute Points |
| AXP | Archetype XP |
| AMP | Archetype consumable boost (banned in VPG Premier) |
| PS | Silver PlayStyle |
| PS+ | PlayStyle+ (gold; code name "Icon") |
| LD / LD+ | Low Driven Shot / Low Driven Shot+ |
| FT / FT+ | First Touch (PlayStyle). Also "first-time" in shot context: check which |
| QS | Quick Step |
| Acro | Acrobatic |
| Chip+ | Chip Shot+ |
| Finisher+ | The Finisher's Chip Shot+ specialization |
| TU | Title Update (e.g. TU 1.1.0, the version as of 2026-11-03) |
| OVR | Overall rating (weighted by position; display only) |
| WF / SM | Weak foot / Skill moves (star ratings) |
| GK, CB, FB, WB, CDM, CM, CAM, LM/RM, W, ST, CF | Positions (see section 7) |
| AI | AI-controlled teammate, AI fill-in or AI keeper (none in VPG) |
| CPU | Same as AI in game-data field names (`CPUAI_*`) |
| GKPP | Goalkeeper PlayStyle asset prefix (`gkpp_*`) |
| PCHQ | Pro Clubs HQ (proclubshq.com), source of live archetype prices and specializations |
| EP | VPG Esports Premier |
| H2H | Head to head |
| GF / GA | Goals for / goals against |
| VOD | Video of a match (our footage study) |
| ft, ticks | Feet (game distance unit) and simulation ticks (game time unit) in the data files |
| WR | The working research folder the collection was ingested from (see `_meta/CHANGELOG.md`) |

## Confidence and gaps

- **High** for in-game names: each was matched to a string in the installed English loc table. **Medium** for meanings: they are short paraphrases. Check the topic file before relying on numbers.
- Specialization PlayStyle+ and perk names come from Pro Clubs HQ (`[COMMUNITY]`), not from the loc table; the specialization names themselves are `[GAME]`.
- Shot and pass control inputs (button names) are not standardised in this glossary and differ by controller and settings.
- The VPG tier list may be incomplete; the competitive-scene thread owns that topic.
