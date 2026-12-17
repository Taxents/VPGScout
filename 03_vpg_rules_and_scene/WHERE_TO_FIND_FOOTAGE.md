---
id: where-to-find-footage
title: "Where to find FC 27 11v11 top-level footage: channels, VOD rules, regional VOD list, pitfalls"
scope: fc27-clubs-11v11-competitive
topics: [competitive-scene, footage, vods, twitch, youtube, broadcasts, scouting-method]
game_version: "FC 27, TU 1.1.0 (as of 2026-11-03)"
sources: [vpg-data, vod, community, analysis]
confidence: medium
updated: 2026-11-03
summary: >
  How and where to get top-level FC 27 11v11 match footage: official casts, player and team Twitch POVs, YouTube re-uploads and highlight series.
  Covers how to find a club's streamers through the VPG API, how to verify a VOD is FC 27 11v11 (not GOALS 5v5) and which competition it is, and how long VODs survive under league rules.
  Includes the verified regional VOD list (Spain, Germany, Italy, France, Portugal, Türkiye) and pointers to the earlier scout lists.
related: [club-directory, leagues-and-tiers, other-competitions, rulebooks]
---

# Where to find footage (FC 27, 11v11, top level)

**Answer first.**
- Almost all top-level FC 27 footage is **Twitch VODs from players' or teams' own streams**. VPG national rules make streaming mandatory: Italy, Spain, France and Germany require a stream of every match; Europe requires managers to stream.
- **Official VPG casts** exist but are few, and some are **GOALS 5v5 mislabelled as Clubs**. vpgesports 2915078362 ("Competitive 11v11 Clubs, Match Day 3, FC27") is GOALS 5v5 `[VOD]`.
- **YouTube** has almost no top-level FC 27 VPG uploads. The exceptions:
  - player re-uploads: RSN/xBlxey, MCA/RookhooTV, Ryvl/ZahaZLG, Balkan ProClubs;
  - Pro Clubs Weekly's Clubs Leagues highlights.
- **VODs expire.** Twitch keeps archives 7–60 days depending on the account, and league rules only require 3 days (France), 7 days (Germany) or 2 weeks after the season (Spain). Download or review within a week `[ANALYSIS]`.

## 1. Official and broadcast channels

| Channel | Language | What | Pitfalls |
|---|---|---|---|
| twitch.tv/**vpgesports** | EN | VPG Esports Premier casts ("Competitive 11v11 Clubs, Match Day N"); caster sirpigasus | **MD3 2915078362 is GOALS 5v5.** Check frames before reviewing. Also hosts PlayGoals 5v5 |
| twitch.tv/**vpg_spain** | ES | "PARTIDAZO VPG" feature matches (GMK Villarreal–LYOKFOX, 29 Oct), "VPG PREMIER" cast, Kickoff Cup finals | "GOALS TOURNAMENT" VODs are 5v5. Caster cam on many frames |
| twitch.tv/**sirpigasus** | EN | English cast of the **Zewonka League** ("CASTING THE BEST") | Mixed with off-topic streams |
| twitch.tv/**zewonka** | FR | Zewonka League organiser; plays CDM for Mercier; "multiplex" nights | MW4 streams between league nights |
| YouTube **Pro Clubs Weekly** | EN | Clubs Leagues Elite Division highlights (16–18 min), full cast MD1–MD6 | Not VPG. Its "VPG …" highlight uploads are all FC 26 |
| YouTube **BALKAN PROCLUBS** | Balkan | Dinamo eSport matchday streams (Balkan + EPS) | Its "6S Premier" is 6v6 |
| twitch.tv/**esportsmagazine** (Hellas eSports) | GR | Hellas eSports team stream (Balkan Premier 2nd) | Not checked |

There are no official VPG Italy, France, Germany or Portugal Twitch channels to be found. The handles vpgitaly, vpgfrance, vpggermany, vpgportugal, vpg_italy, vpg_france and similar had no archives on 2026-11-03.

## 2. How to find a club's streamers (method that works) `[VPG-DATA]`

1. Table: `GET https://api.virtualprogaming.com/public/leagues/<slug>/table/`. Slugs are in LEAGUES_AND_TIERS.
2. Team streams: `GET /public/teams/<team_slug>/streams/` returns links the club registered.
3. Players: `GET /public/teams/<team_slug>/contracts/` gives VPG usernames and positions. Then `GET /public/users/<username>/` and read **only** `twitch` and `youtube`. The endpoint also returns emails and real names: **never store them**.
4. List archives:
   ```
   yt-dlp --no-update --flat-playlist --playlist-end 12 --print "%(id)s|%(title)s|%(duration)s" "https://www.twitch.tv/<ch>/videos?filter=archives&sort=time"
   ```
5. Verify: `yt-dlp -g -f "worst[height>=360]/worst" https://www.twitch.tv/videos/<id>`, then `ffmpeg -ss <30% and 65%> -i <url> -frames:v 1`. Read the HUD scoreboard abbreviations and match them to `/leagues/<slug>/matches/?status=complete`. Each result carries `datetime`, scores and an `id`. Then `/matches/<id>/` gives `home_formation`/`away_formation`.
6. Yields `[VPG-DATA]`:
   - 124 new channels gave 18 usable VODs (deep scout);
   - 363 channels gave 102 with archives (elite2);
   - 133 national-league channels gave about 25 with archives and 15 verified (this thread).

**Verification pitfalls** `[VOD]`:
- In-game abbreviations ≠ VPG abbreviations. Examples: Espartanos is "ESP" in game vs "ECF" on VPG; Ceuta Guardians "CG"; Kayserispor "KSP".
- One stream can mix Premier, national league, PLG/VPL and Zewonka games. Match each half to a fixture by clock time:
  - Europe slots 20:45/21:15 UTC;
  - UK 20:00/20:25;
  - Italy 21:40; France 20:20/21:40; Spain 22:00/22:20; Portugal 21:45/22:15; Germany 20:00/20:25 UTC.
- Drawn games end with a **staged extra-time own goal** (VPG stats rule). Not real play.
- Thumbnails are often the club-friendly lobby. That proves 11v11 FC 27 Clubs but not the competition.
- Subscriber-only archives can't be fetched without login: Pulgish, unitybluefin, ShisuiShiki, deankal20, xBlxey (Twitch). Don't sign in.

## 3. Best sources by need `[ANALYSIS]`

| Need | Best public sources |
|---|---|
| Esports Premier striker POV | harryn___ (VYRE Heritage ST), sxntos_797 (OesteGaming ST), kek_kapodi (Casa Pia ST, Finisher), xkanela_ (GMK Villarreal ST), absko9 (DP, ST in lobby) |
| Elite Pro striker POV | izmirboy35 (Inter Pingu, 1st), guaristiki11 (TRANSFORMERS), iskuuuu (New Diamonds) |
| Premier team shape (defence/midfield) | ANlMAL_ (ACG Prolific CB), FazingZ (DIGITAL CB), nayshor (Famalicão CAM), xSB9 (Noir Nexo CAM), Fonartis (ACG PCS) |
| National top flights | `scout/regions.md` (below) |
| A **female Finisher ST** at Ligue 1 / Elite C level (closest match to the user's build) | **ers_912_** (FCVB eSport, "Finisseuse" archetype in lobby) |
| Casts with replays | Pro Clubs Weekly (Clubs Leagues). vpgesports (Premier; check it isn't GOALS) |
| Zewonka League (Premier-level clubs) | ANlMAL_ "ACG Prolific Zewonka", guaristiki11, legacyelevenfc, zewonka, sirpigasus |

## 4. Regional VOD list (verified 2026-11-03; full table in `C:/Users/taxen/AppData/Local/Temp/vpg_vods/scout/regions.md`) `[VOD n=15 frame-checked]`

| # | Region | VOD | Club / POV | Match (VPG id) | Date | Conf. |
|---|---|---|---|---|---|---|
| 1 | Spain | https://www.twitch.tv/videos/2917857153 | GMK Villarreal, **ST** | ELEVEN WIZARDS 1-3 GMK, Superliga B (1669476) + PLG/Premier | 11-02 | high / comp. med-high |
| 2 | Spain | https://www.twitch.tv/videos/2914263349 | Las Palmas Unity, CAM | CADIZ 0-1 LAS PALMAS, Superliga B (1669459) | 10-29 | high |
| 3 | Spain | https://www.twitch.tv/videos/2917910299 | Ceuta Guardians, **ST** | Superliga A night + a PLG game | 11-02 | med-high |
| 4 | Spain | https://www.twitch.tv/videos/2917913242 | Espartanos CF (Superliga A 1st), LM | ESP 3-1 "BNO" (competition unconfirmed) | 11-02 | medium |
| 5 | Germany | https://www.twitch.tv/videos/2917776803 | Club Sheriff, **ST** | TSV Buchbach 1-3 Club Sheriff, Liga 1 (1670482) + vs LFC Braunschweig | 11-02 | high |
| 6 | Italy | https://www.twitch.tv/videos/2917912357 | HELIOS, CB | HELIOS vs CALIONS JB IT4, Serie A | 11-02 | high |
| 7 | Italy | https://www.twitch.tv/videos/2917912204 | SCUDERIA, CDM | IIP WB X MST 0-3 SCUDERIA, Serie A (1674436) | 11-02 | high |
| 8 | Italy | https://www.twitch.tv/videos/2914289999 | WOLFREAL, CDM | IGP FURIAROJA 1-2 WOLFREAL, Serie A (1674429) | 10-29 | high |
| 9 | Italy v Portugal | https://www.twitch.tv/videos/2914250178 | WOLFREAL | GTZ 3-3 WOLFREAL, Elite B (1655698) | 10-29 | high |
| 10 | France | https://www.twitch.tv/videos/2917836968 | OLV Serenity, **ST** | OLV 1-2 TeamACG, Ligue 1 (1629524) | 11-02 | high |
| 11 | France | https://www.twitch.tv/videos/2914284891 | FCVB, **ST (Finisher)** | PFC FEARLESS 2-0 FCVB, Ligue 1 | 10-29 | high |
| 12 | France v Italy | https://www.twitch.tv/videos/2914248042 | FCVB, **ST (Finisher)** | HUSTLE 1-2 FCVB, Elite C (1656324) | 10-29 | high |
| 13 | Portugal | https://www.twitch.tv/videos/2912499623 | GD Chaves, LM | GD Chaves 2-2 AAC, Liga 1 PT (1674118) | 10-27 | high |
| 14 | Portugal | https://www.twitch.tv/videos/2912475136 | For Glory, RM | Famalicão 6-0 For Glory (1674119) + For Glory vs FC BSK | 10-27 | high |
| 15 | Türkiye | https://www.twitch.tv/videos/2916958072 | Gaziantep FK (1. Lig 1st), CM | Kayserispor vs Gaziantep | 11-01 | high / comp. med-high |

**Not found:** a public FC 27 VOD of an international (nations) competition; none has been held on VPG for FC 27 yet. Also no European Pro Series HT VOD from these regional clubs. The TRANSFORMERS–GUINEA PINK EPS game is inside trf3's 10-29 VOD (already covered).

## 5. Earlier scout lists (don't redo)

All in `C:/Users/taxen/AppData/Local/Temp/vpg_vods/scout/`:
- `vpg_premier.md`: Esports Premier.
- `uk_premier.md`: UK Premier.
- `elite.md`: Elite Pro, Zewonka, cash cups.
- `elite2.md`: Elite Pro/A/B/C and UK Elite, 16 VODs.
- `deep.md`: more Premier/UK clubs, 18 VODs.
- `youtube_cash.md`: YouTube and cash cups.
- `regions.md`: this thread.
- Raw helper data is in the same folder (`*_work/`).

## Confidence and gaps

- **Medium-high** for the listed VODs: two frames each, matched to VPG fixtures where possible. **Medium** for the source rankings, which are analysis.
- **Gaps:**
  - National-league archives older than ~3 weeks were not listed.
  - Belgium, Netherlands, Swiss and Balkan player channels were not harvested; only Dinamo (YouTube) and Hellas are known.
  - VOD retention per channel is unknown.
  - Official national casts in Italy/France/Germany may exist under names not tried.
