-- Candidate broadcasts only. Match identity still requires the source clock,
-- two clubs, complete lineup and final score checked by scouting_intake.
WITH selected AS MATERIALIZED (
  SELECT f.match_id,f.home_slug,f.away_slug,f.home_team,f.away_team,
         julianday(f.kickoff_utc) AS clock
  FROM fixtures f
  WHERE f.match_id IN (SELECT value FROM json_each(?1))
    AND f.status='complete' AND f.is_forfeit=0 AND julianday(f.kickoff_utc)<julianday('now')
    AND f.home_team<>f.away_team
), ready AS MATERIALIZED (
  SELECT f.*
  FROM selected f JOIN player_matches p USING(match_id)
  WHERE p.is_forfeit=0
  GROUP BY f.match_id
  HAVING count(DISTINCT p.vpg_user_id)=22 AND count(*)=22 AND min(p.vpg_user_id)>0
    AND sum(p.team_name=f.home_team)=11 AND sum(p.team_name=f.away_team)=11
), channels AS MATERIALIZED (
  SELECT t.entity_type AS kind,t.entity_key AS account,t.club_name AS club,
         v.login,CAST(json_extract(j.value,'$.id') AS TEXT) AS vod,
         julianday(json_extract(j.value,'$.createdAt')) AS started,
         CAST(json_extract(j.value,'$.lengthSeconds') AS INTEGER) AS duration
  FROM twitch_channels t JOIN vod_catalogue v ON v.login=t.twitch_login COLLATE NOCASE
  JOIN json_each(CASE WHEN json_valid(v.payload) THEN v.payload ELSE '[]' END) j
  WHERE t.entity_type IN ('CLUB','PLAYER_ID')
    AND j.type='object' AND json_extract(j.value,'$.game.name')='EA Sports FC 27'
    AND coalesce(julianday(t.sub_only_until_utc),0)<julianday('now')
), broadcasts AS MATERIALIZED (
  SELECT * FROM channels s
  WHERE length(s.vod) BETWEEN 1 AND 16 AND s.vod NOT GLOB '*[^0-9]*'
    AND s.duration>=480 AND CAST(s.vod AS INTEGER)>0 AND started IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM vod_restricted r WHERE r.vod_id=s.vod
                     AND julianday(r.until_utc)>julianday('now'))
), pairs AS MATERIALIZED (
  SELECT f.match_id,f.home_team AS home,f.away_team AS away,s.vod,s.duration,s.login,
         CAST(round((f.clock-s.started)*86400) AS INTEGER) AS offset_s,s.kind
  FROM broadcasts s JOIN ready f ON
    ((s.kind='CLUB' AND ((s.account=f.home_slug COLLATE NOCASE AND s.club=f.home_team)
       OR (s.account=f.away_slug COLLATE NOCASE AND s.club=f.away_team)))
    OR (s.kind='PLAYER_ID' AND EXISTS (
      SELECT 1 FROM player_matches p WHERE p.match_id=f.match_id AND p.is_forfeit=0
       AND p.vpg_user_id=CAST(s.account AS INTEGER) AND CAST(p.vpg_user_id AS TEXT)=s.account
       AND p.team_name=s.club AND p.team_name IN (f.home_team,f.away_team))))
  WHERE offset_s BETWEEN -1800 AND s.duration-300
)
SELECT f.match_id,f.home_team AS home,f.away_team AS away,s.vod,s.duration,s.login,
       s.offset_s,min(s.kind) AS kind
FROM ready f LEFT JOIN pairs s USING(match_id)
GROUP BY f.match_id,s.vod,s.duration,s.login,s.offset_s
ORDER BY f.match_id,kind,s.vod
