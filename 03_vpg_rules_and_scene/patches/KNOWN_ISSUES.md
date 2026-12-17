---
id: fc27-known-issues
title: FC 27 known issues, bugs and exploits relevant to competitive 11v11 Clubs
scope: fc27-clubs-11v11-competitive
topics: [bugs, exploits, known-issues, matchmaking, set-pieces, latency]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [ea-official, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  Bugs, exploits and balance outliers that can affect a competitive 11v11 Clubs match, with status as of
  2026-11-03. EA-acknowledged items come from the FC Tracker, patch notes and developer posts. Community
  reports are labelled and are Clubs-specific where possible. Fixed items are kept so you can tell old
  footage and old advice apart.
related: [fc27-title-updates-clubs, fc27-version-timeline, fc27-gameplay-changes-fc26-to-fc27]
---

# FC 27 known issues for 11v11 Clubs

## Answer first: open items that can touch a VPG match (2026-11-03)

| # | Issue | Status | Label |
|---|---|---|---|
| 1 | Low driven shots, especially to the near post, may be stronger than other shots; shot accuracy vs GK positioning under review | Investigating; **not** in TU 1.2.0 | [EA] |
| 2 | High defensive lines "can put too much pressure on the opposition" | Investigating | [EA] |
| 3 | Collisions between players of different sizes and physical attributes | Investigating | [EA] |
| 4 | Goals from kick-off | AI line fix in TU 1.2.0 (AI only) | [EA] |
| 5 | Referees giving the wrong outcome after some challenges | Investigating (since 30 Sep) | [EA] |
| 6 | 11v11 drop-in preferred position not applied; GKs placed outfield in Drop-In | Testing a fix (2 Oct); still reported | [EA] + [COMMUNITY] |
| 7 | Input delay / desync in 11v11 | No EA acknowledgement for FC 27 | [COMMUNITY] |
| 8 | Party stuck in queue; match timer rewinds after rejoining a Clubs League match; missing boots | Investigating, on the Tracker | [EA via tracker listing] |
| 9 | Goalkeeper free kick from own box (deep free-kick exploit) | Reportedly closed by Live Update #1 (~15 Oct); GK variant unconfirmed | [COMMUNITY] |

Organised VPG matches are private club-vs-club games, so Drop-In bugs (#6) matter only for practice [ANALYSIS].

---

## 1. Balance outliers EA has named (gameplay)

- [EA, 30 Sep, [Launch Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-gameplay-developer-launch-update)] "low driven shots, particularly towards the near post, can be stronger than other options." EA was "pretty happy" with the balance and is watching for outliers.
- [EA, 28 Oct, [October Dev Notes](https://www.ea.com/en/games/ea-sports-fc/fc-27/news/fc27-october-gameplay-developer-notes)] "Assessing the accuracy of specific shot types alongside goalkeeper positioning." Not scheduled for TU 1.2.0.
  - [ANALYSIS] This is the one to watch for a Finisher whose signature is Low Driven+. Any nerf would most likely land on low-driven accuracy or the keeper's near-post positioning.
  - [GAME] The on-disk `newgk` near-post bias and the low-driven error tables are documented in WR `SHOOTING.md`.
- [EA, 28 Oct] High lines too strong, and size/physicality collisions: both under investigation.
- [EA, 30 Sep] Interceptions by low-defence players "may be too effective". Monitoring.
- [EA, 30 Sep] Goals from kick-off: "some early movement in the data". The 1.2.0 fix makes the AI line hold higher after kick-off [EA]. In all-human 11v11 the defending side's humans set the line [ANALYSIS].
- [COMMUNITY, EA forum, Clubs, opinion] The 4-1-2-1-2(2) narrow formation "dominant" in 11v11 (search snippet of an EA forums thread, not verified). VPG formation data is in `04_tactics_team_play`; don't use this snippet as evidence.

## 2. Set-piece exploits

- **Deep free-kick / goalkeeper free-kick exploit.** [COMMUNITY: [Operation Sports](https://www.operationsports.com/new-ea-fc-27-glitch-allows-goalkeepers-to-score-from-their-box-and-it-might-actually-kill-ultimate-team/), [futevolution](https://www.futevolution.com/news/fc-27-free-kick-glitch-fix), [futfc.gg](https://futfc.gg/fc-title-update/)]
  - What it was: free kicks from deep, even a goalkeeper's free kick inside their own box, went straight into the opponent's goal while the keeper was out of position.
  - EA acknowledged it on 13 Oct. Third-party trackers say Live Update #1 (~15 Oct) closed it.
  - Reports came from FUT, not Clubs [COMMUNITY, not Clubs-specific]. In Clubs a human keeper takes the free kicks [ANALYSIS].
  - **Status for Clubs: probably fixed, not verified on an EA page.**
- **Corners rework (FC 27 feature, not a bug).** Free movement plus Avoidance (R1/RB) make corners a scripted weapon [EA GDD]. A community "corner trick" circulated on 16 Oct [COMMUNITY, not Clubs-specific: [Khel Now](https://khelnow.com/gaming/new-ea-fc-27-corner-trick-202610)]. No EA action.

## 3. Clubs and Grounds technical bugs

| Issue | First seen | Status (2026-11-03) | Source |
|---|---|---|---|
| High ping in League Matches | launch | Fixed TU 1.0.1 | [EA] (1.0.1 notes) |
| High ping in some cross-region Clubs matches | launch | "A fix has been deployed" (2 Oct) | [EA, [Grounds Launch Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-launch-update)] |
| Hot Join failures; matches partially resetting after a failed Hot Join | launch | Fixed 1.0.1 / 1.1.0 | [EA] |
| Grounds matchmaking unreliable | launch | Improved 1.0.3 | [EA] |
| Wrong Archetype Point costs | launch | Fixed by the AP re-price and reset (22 Oct) | [EA, [Archetypes Update](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc-27-the-grounds-developer-archetypes-update)] |
| Two active GKs in Clubs 11v11 Live Events | launch | Fixed 1.1.0 | [EA, [TU 1.1.0](https://www.ea.com/games/ea-sports-fc/fc-27/news/fc27-title-update-v1-1-0)] |
| 11v11 Live Event lobby stays active | launch | Fixed 1.1.0 | [EA] |
| Infinite loading joining a Clubs lobby (after declining cross-play) | launch | Fixed 1.1.0 | [EA] |
| Pro Camera rotating wrongly when the ball rolls past the byline | launch | Fixed 1.1.0 | [EA, [1.1 Pitch Notes](https://www.ea.com/games/ea-sports-fc/fc-27/news/update-v1-1-pitch-notes)] |
| Post-match rating blank, 0 at max level, or not shown below 6.0 | launch | Fixed 1.1.0 | [EA] |
| PC: mouse freezing when playing GK on mouse and keyboard | launch | Fixed 1.1.0 | [EA] |
| Custom controller presets not performing inputs | launch | Fixed 1.0.1; the Tracker later listed "certain inputs triggering incorrect in-game actions with custom controls" again | [EA, [@EASFCDirect tracker post](https://x.com/EASFCDirect/status/2101024992834335107)] |
| 11v11 drop-in preferred position not applied | launch | "Testing a potential fix" (2 Oct); not in the 1.1.0 notes | [EA] |
| GK selection ignored in Drop-In (placed outfield) | beta / launch | Open; user reports on PC and Xbox | [COMMUNITY: EA forums [1](https://forums.ea.com/idea/fc-27-bug-reports-en/pro-clubs-drop-in-11v11-goalkeeper-bug/13750667), [2](https://forums.ea.com/discussions/fc-27-technical-issues-en/fc-27-%E2%80%94-gk-selection-ignored-in-clubs-drop-in-on-xbox-series-x/13730607)] (403; seen through search snippets) |
| Party stuck in queue; match timer rewinds after rejoining a Clubs League match; missing boots | Oct | Investigating | [EA Tracker, via a search-result summary of the Steam/Tracker listing; not read directly] |
| League Milestone (Bronze/Silver/Gold) objectives broken; temporarily removed | Oct | Removed pending a fix | [EA via [poptopic](https://poptopic.com.au/entertainment/games/fc-27s-grounds-has-objective-problem-homework/)] |
| Menus in The Grounds slow or unresponsive | launch | "actively tracking" | [EA, 2 Oct] |
| Club owner left with no owner assigned | Oct | User report | [COMMUNITY: EA forums] |

## 4. Latency and input delay (11v11)

- [COMMUNITY, EA forums, FC 27] PS5 and PC users report a big input delay in 11v11 even on 15–30 ms connections ([PS5 thread](https://forums.ea.com/discussions/fc-27-technical-issues-en/in-game-input-delay-ps5/13802180); [Steam thread](https://steamcommunity.com/app/4080220/discussions/0/565920039095914176/)).
- [COMMUNITY, FC 26 history] Similar reports: a lock-up after kick-off or celebrations, worse with more humans on the pitch.
- [EA, FC 26] EA said input delay "is not strictly an internet-based issue".
- **No FC 27 EA acknowledgement or fix found.** [ANALYSIS] Treat any timing-sensitive finding (first-time windows, keeper reactions) from online footage as noisy.

## 5. Things that look like bugs but are design

- **AI teammates don't tackle** in Competitive [EA GDD]. This is intended and affects AI fill-ins only.
- **Crosses missing everyone** [EA GDD]: intended ("into space more often").
- **Through balls not "finding" the runner** [EA GDD]: intended; passes follow your stick strictly.
- **Fatigue late in matches** [EA 1.0.1]: intended since TU 1.0.1.
- **Low Driven PlayStyle text says "faster ball travel"** [EA PlayStyles page]: the text is out of date. The speed boost was removed [EA GDD; GAME].

## Confidence and gaps

- **High:** EA-acknowledged items and fixed items quoted from EA pages.
- **Medium:** the Tracker items. The FC Tracker page itself wasn't fetched; items come from EA posts and a summarised listing.
- **Low:** the Live Update #1 status of the free-kick exploit, and all forum reports (EA forums and Reddit return 403, so they were read only through search snippets).
- **Gaps:**
  - No Clubs-specific community exploit list from top VPG players was found, e.g. kick-off routines, corner routines or keeper-positioning abuse.
  - [ANALYSIS] The VOD study (`07_vod_analysis`) is the better source for those.
  - Add any patterns seen there with `[VOD n=…]`.
