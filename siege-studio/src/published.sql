-- These views live only on the current reader connection. Legacy files remain accessible in Match Room.
CREATE TEMP VIEW IF NOT EXISTS approved_runs AS
WITH current AS (
  SELECT m.run_id,m.match_id, m.home_team,m.away_team,
         CASE WHEN json_valid(m.coverage_json) THEN m.coverage_json ELSE '{}' END AS cov
  FROM vod_runs_meta m
  JOIN vod_processing_queue q ON q.match_id=m.match_id AND q.run_id=m.run_id
  JOIN fixtures f ON f.match_id=m.match_id
  WHERE q.status='DONE' AND f.status='complete' AND f.is_forfeit=0
    AND f.league_slug=m.league_slug AND f.home_team=m.home_team AND f.away_team=m.away_team
    AND m.score_str=(f.home_score || '-' || f.away_score)
    AND q.vod_url=m.vod_url AND length(m.vod_url)>0
)
SELECT * FROM current
WHERE json_type(cov,'$.verified')='true'
  AND json_type(cov,'$.checks.clock')='true' AND json_type(cov,'$.checks.teams')='true'
  AND json_type(cov,'$.checks.score')='true' AND json_type(cov,'$.checks.control')='true'
  AND json_type(cov,'$.checks.ball')='true' AND json_type(cov,'$.checks.players')='true'
  AND NOT EXISTS (SELECT 1 FROM json_each(cov,'$.checks') WHERE type<>'true');

CREATE TEMP VIEW IF NOT EXISTS approved_player_stats AS
WITH eligible AS (
  SELECT p.*,m.match_id,m.home_team,m.away_team,
         CASE WHEN json_valid(p.review_json) THEN p.review_json ELSE '{}' END AS proof
  FROM vod_player_stats p JOIN approved_runs m USING(run_id)
)
SELECT e.*,json_extract(e.proof,'$.vpg_user_id') AS participant_id FROM eligible e
WHERE json_type(e.proof,'$.identity_supported')='true'
  AND json_type(e.proof,'$.vpg_user_id')='integer' AND json_extract(e.proof,'$.vpg_user_id')>0
  AND (SELECT count(*) FROM player_matches a WHERE a.match_id=e.match_id
       AND a.vpg_user_id=json_extract(e.proof,'$.vpg_user_id'))=1
  AND EXISTS (SELECT 1 FROM player_matches a WHERE a.match_id=e.match_id
       AND a.vpg_user_id=json_extract(e.proof,'$.vpg_user_id')
       AND a.team_name=CASE e.team WHEN 'HOME' THEN e.home_team WHEN 'AWAY' THEN e.away_team END);

CREATE TEMP VIEW IF NOT EXISTS approved_club_motifs AS
SELECT c.* FROM vod_club_motifs c JOIN approved_runs m USING(run_id)
WHERE c.club_name IN (m.home_team,m.away_team)
  AND json_type(CASE WHEN json_valid(c.kpis_json) THEN c.kpis_json ELSE '{}' END,'$.verified')='true';
