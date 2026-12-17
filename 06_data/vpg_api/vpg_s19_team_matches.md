---
id: data-vpg-s19-team-matches
title: "Data dictionary: vpg_s19_team_matches.csv (Season 19 (FC 26))"
scope: fc27-clubs-11v11-competitive
topics: [data, vpg, team-matches]
game_version: "FC 26 (history)"
sources: [vpg-data]
confidence: high
updated: 2026-11-03
summary: >
  Columns, types, allowed values, source and known issues for vpg_s19_team_matches.csv. One row per team per completed match (2 rows per match). 1104 rows. [VPG-DATA] Season 19 (FC 26).
related: [vpg-s20-analysis, data-vpg-s20-matches, data-vpg-s20-team-matches, data-vpg-s20-player-matches, data-vpg-s20-tables]
---

# vpg_s19_team_matches.csv

One row per team per completed match (2 rows per match).

- **Scope:** **FC 26 (Season 19), history only.** VPG Europe Cross-Play Esports Premier, full season (46 matchdays, 24 teams). Use only to compare with FC 27 and label every use "[FC 26]".
- **Rows:** 1104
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
| `match_id, matchday, date` |  | as in matches |
| `team / team_slug` | str | the club this row describes |
| `opponent` | str | opposing club |
| `is_home` | 0/1 | 1 = listed as home (VPG fixture side; there is no crowd in Clubs) |
| `formation` | str | team-submitted formation tag (see matches) |
| `back_line` | int | back line: 3 or 4 (5 never occurs). From the lineup (3+ CB -> 3; 2 CB + LB/RB -> 4), falling back to the first digit of the formation tag when there is no lineup. Empty = unknown |
| `back_line_tag` | int | first digit of the formation tag only |
| `back_line_lineup` | int | back line from lineup positions only |
| `formation_tag_mismatch` | 0/1 | 1 = tag and lineup disagree (e.g. "4-4-2" tag with 3 CB in the lineup) |
| `n_st` | int | strikers: count of ST/CF/LS/RS in the lineup (falls back to the last digit of the formation tag). Empty = unknown |
| `n_cb_lineup / n_fb_lineup` | int | CB count and LB+RB count in the lineup |
| `opp_formation, opp_back_line, opp_n_st` |  | same, for the opponent |
| `gf / ga / gd` | int | official goals for / against / difference |
| `result` | str | W, D or L |
| `points` | int | 3 / 1 / 0 |
| `clean_sheet` | 0/1 | ga == 0 |
| `failed_to_score` | 0/1 | gf == 0 |
| `lineup_n` | int | players listed for this team |
| `players_with_stats` | int | players with any non-zero stat |
| `goals_selfrep` | int | sum of this team's player goals (self-reported) |
| `shots_selfrep` | int | sum of player shots; empty if no stats |
| `reported` | bool | VPG flag: this team reported the result |
| `likely_forfeit` | 0/1 | see matches |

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
