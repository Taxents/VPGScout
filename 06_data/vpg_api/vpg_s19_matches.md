---
id: data-vpg-s19-matches
title: "Data dictionary: vpg_s19_matches.csv (Season 19 (FC 26))"
scope: fc27-clubs-11v11-competitive
topics: [data, vpg, matches]
game_version: "FC 26 (history)"
sources: [vpg-data]
confidence: high
updated: 2026-11-03
summary: >
  Columns, types, allowed values, source and known issues for vpg_s19_matches.csv. One row per completed league match. 552 rows. [VPG-DATA] Season 19 (FC 26).
related: [vpg-s20-analysis, data-vpg-s20-matches, data-vpg-s20-team-matches, data-vpg-s20-player-matches, data-vpg-s20-tables]
---

# vpg_s19_matches.csv

One row per completed league match.

- **Scope:** **FC 26 (Season 19), history only.** VPG Europe Cross-Play Esports Premier, full season (46 matchdays, 24 teams). Use only to compare with FC 27 and label every use "[FC 26]".
- **Rows:** 552
- **Pulled:** 2026-11-02T23:58:42Z (UTC). Season dates 2026-08-03 to 2026-09-10 (complete).
- **Source:** VPG public JSON API, the one virtualprogaming.com uses, read without logging in:
  - `api.virtualprogaming.com/public/leagues/<slug>/matches/?status=complete&season=19&limit=30&offset=N` (30 per page; ordering is unstable, so the script also queries `&match_day=N` to fill gaps)
  - `.../public/matches/<id>/` (formations, team ids, reported flags)
  - `.../public/matches/<id>/data/` (lineups, positions, player stats)
  - `.../public/leagues/<slug>/table/?season=19`
- **Raw pulls:** `08_data/raw/vpg_s19_<slug>.json`, already whitelisted (see raw/_manifest.json; raw/_dropped_keys.json lists the names of fields dropped).
- **Scripts (re-run to refresh):** `C:/Users/taxen/AppData/Local/Temp/vpg_vods/research_work/data/` -> `pull.py` (API to raw/), `build.py` (raw/ to CSV), `dictionaries.py` (these files), `analyze.py` (tables for VPG_S20_ANALYSIS.md). Run `python -I pull.py && python -I build.py && python dictionaries.py && python analyze.py`.
- **Personal data:** every API record is cut to a field whitelist in memory before writing. Kept: gamertag, VPG user id, club, position, match stats. Never written: emails, real names, avatars, contract ids. A regex scan of raw/ for email addresses found none.
- **Format:** UTF-8, comma-separated, header row. Empty cell = unknown / not applicable.

## Columns

| column | type | meaning / allowed values |
|---|---|---|
| `game` | str | "FC 27" (season 20) or "FC 26" (season 19) |
| `season` | int | VPG season number: 20 = FC 27, 19 = FC 26 |
| `community` | str | "VPG Europe Cross-Play" or "VPG United Kingdom" |
| `league` | str | VPG league name: Esports Premier, Elite Pro, Elite A, Elite B, UK Premier, UK Elite, UK Championship |
| `tier` | str | Our label = region-rank + league: EU-1 Esports Premier, EU-2 Elite Pro, EU-3 Elite A, EU-4 Elite B, UK-1 UK Premier, UK-2 UK Elite, UK-3 UK Championship |
| `tier_rank` | int | 1 = top division of that community |
| `league_slug` | str | VPG league slug (URL: virtualprogaming.com/league/<slug>) |
| `match_id` | int | VPG match id (page: virtualprogaming.com/match/<id>) |
| `matchday` | int | league matchday |
| `datetime_utc` | str | scheduled kick-off, ISO 8601 UTC |
| `date` | date | YYYY-MM-DD (UTC) |
| `home / away` | str | club names as VPG shows them |
| `home_slug / away_slug` | str | VPG team slugs (stable ids for joining) |
| `home_score / away_score` | int | official result (goals) |
| `score` | str | "home-away", e.g. "2-1" |
| `result` | str | H, D or A |
| `total_goals` | int | home_score + away_score |
| `home_formation / away_formation` | str | formation tag submitted by the team, exactly as VPG stores it (e.g. "3-1-4-2", "4-1-2-1-2 (2)"); empty = not submitted |
| `home_back_line / away_back_line` | int | back line: 3 or 4 (5 never occurs). From the lineup (3+ CB -> 3; 2 CB + LB/RB -> 4), falling back to the first digit of the formation tag when there is no lineup. Empty = unknown |
| `home_n_st / away_n_st` | int | strikers: count of ST/CF/LS/RS in the lineup (falls back to the last digit of the formation tag). Empty = unknown |
| `home_reported / away_reported` | bool | VPG flag: did that team report the result |
| `home_lineup_n / away_lineup_n` | int | players listed in the match data for that team (0 = no lineup; normally 11) |
| `home_players_with_stats / away_players_with_stats` | int | players with at least one non-zero stat |
| `home_goals_selfrep / away_goals_selfrep` | int | sum of player-level goals (self-reported); compare with the official score |
| `home_shots_selfrep / away_shots_selfrep` | int | sum of player shots; empty when no player has stats |
| `home_passes_selfrep / away_passes_selfrep` | int | sum of player passes made; empty when no player has stats |
| `home_tackles_selfrep / away_tackles_selfrep` | int | sum of player tackles made; empty when no player has stats |
| `motm_id` | int | VPG man-of-the-match id; empty in practice |
| `has_detail` | 0/1 | 1 = the match-detail endpoint answered |
| `likely_forfeit` | 0/1 | our flag: 3-0/0-3 where the losing side has no lineup and no formation (walkover/admin result). Exclude from performance stats |
| `one_side_no_lineup` | 0/1 | exactly one side has no lineup (includes forfeits; also played matches where one team never submitted data) |
| `url` | str | match page |

## Known issues

- **Self-reported player stats.** Player stats come from VPG's match data (submitted by the teams or imported; VPG does not document which). Coverage: S20 94.9% of player rows have a non-zero stat; player goals add up to 83% of official goals (S19: 81.7%). Undercount is uneven by league (UK Championship 67.7%, UK Premier 94.9%).
- **Always-zero fields dropped from the CSVs:** pass_accuracy, tackle_success, standing_tackles, sliding_tackles, interceptions, possession_won, dribble_success, save_success, yellow_card are 0 in every row of both seasons. They are kept in raw/ only.
- **No match-level team stats.** The API returns no possession, shots or xG per match. The *_selfrep columns are sums of player rows.
- **Wing-back labelling.** VPG stores wing-backs as LM/RM. Use position_group (WB vs WM) rather than position.
- **Formation tags are team-submitted** and sometimes wrong: four S20 "4-4-2" tags (DP ESPORT, SSC XFENRIR, Memories X, Noir X) list 3 CB and no fullback; in S19, BTD eSports (9) and DriFt Esports esp (7) "4-4-2" tags also list 3 CB. back_line uses the lineup when there is one; back_line_tag keeps the tag reading.
- **Forfeits.** likely_forfeit flags 3-0/0-3 results where the loser has no lineup and no formation (S20: 14 of 513; S19: 11 of 552). Other one-sided missing lineups (e.g. UK Championship STK Genesis 0-14 DNA) are real results with missing data.
- **Shared rosters.** Some organisations run sides in both the EU and UK communities (e.g. ACG Prolific, BTD eSports, MBK On The Bridle, Unity Noir); players can appear in both. Join on vpg_user_id.
- **UK tier names.** VPG United Kingdom has no "Elite A/B/C". Its tiers are UK Premier (slug English-Premier-CP), UK Elite (English-Championship-A), UK Championship (English-Championship-B), then UK League One A/B. Elite A/B/C are VPG Europe Cross-Play leagues. EU Elite C (slug Elite-C) was not pulled.
- S19 lineups are almost all back threes (3 lineup back fours in 1,069 played team-matches with a lineup). An earlier write-up (vpg_vods/notes/formations.md) quoted 2.2% back fours from a 409-match partial sample; on the full season the tag-based share is 1.7% and the lineup-based share is 0.3%.

## Confidence and gaps

- High confidence in results, fixtures, formations as submitted, and lineup positions: they are VPG's own records.
- Medium-low confidence in player stats: self-reported, incomplete (about 83% of goals attributed), no goal type, shot definition unclear.
- Formation tags describe the submitted lineup, not the shape actually played.
- Complete season; no gaps in fixtures (552/552 API count).
