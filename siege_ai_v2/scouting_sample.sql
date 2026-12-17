-- Match observations suitable for a time-ordered role comparison.
-- Keep unlinked rows in the source database and fixture search.
WITH included AS (
    SELECT p.match_id,p.season,p.vpg_user_id uid,trim(p.username) username,p.team_name club,
           p.team_slug,p.position,p.position_group,
           f.home_team,f.away_team,f.home_slug,f.away_slug,f.home_score,f.away_score,
           f.kickoff_utc,datetime(f.kickoff_utc) played,f.league_slug,
           CASE WHEN p.team_name=f.home_team THEN f.home_score ELSE f.away_score END gf,
           CASE WHEN p.team_name=f.home_team THEN f.away_score ELSE f.home_score END ga,
           p.match_rating,p.passes_made,p.tackles_made,p.shots,p.goals,p.assists,p.saves,
           p.clean_sheet,p.red_card,p.team_gf,p.team_ga,
           count(*) OVER(PARTITION BY p.match_id,p.vpg_user_id) identities
      FROM player_matches p JOIN fixtures f USING(match_id)
     WHERE /* changed_fixtures */ f.status='complete' AND f.is_forfeit=0 AND p.is_forfeit=0
       AND p.vpg_user_id>0 AND f.home_team<>f.away_team
       AND julianday(f.kickoff_utc)<julianday('now')
       AND f.home_score>=0 AND f.away_score>=0
), bound AS (
    SELECT i.*,
           CASE WHEN identities=1 AND username<>'' AND home_slug<>'' AND away_slug<>''
                  AND home_slug<>away_slug AND
                  ((club=home_team AND team_slug=home_slug) OR (club=away_team AND team_slug=away_slug))
                THEN 1 ELSE 0 END AS lineup_linked
      FROM included i
), fixture AS (
    SELECT match_id,
      max(CASE WHEN identities<>1 OR club NOT IN (home_team,away_team) THEN 1 ELSE 0 END) AS disputed,
      max(CASE WHEN gf<>team_gf OR ga<>team_ga THEN 1 ELSE 0 END) AS mismatch,
      count(*) FILTER(WHERE club=home_team) AS hn,
      count(*) FILTER(WHERE club=away_team) AS an,
      count(*) FILTER(WHERE position='GK' AND club=home_team) AS hkeepers,
      count(*) FILTER(WHERE position='GK' AND club=away_team) AS akeepers,
      sum(goals) FILTER(WHERE club=home_team) AS hg,
      sum(goals) FILTER(WHERE club=away_team) AS ag,
      sum(assists) FILTER(WHERE club=home_team) AS ha,
      sum(assists) FILTER(WHERE club=away_team) AS aa
    FROM included GROUP BY match_id
)
SELECT i.*,
       CASE WHEN i.position='GK' AND q.hn=11 AND q.an=11 AND q.hkeepers=1 AND q.akeepers=1
            AND i.red_card=0 AND i.saves IS NOT NULL AND i.team_ga=i.ga
            AND i.clean_sheet=(i.ga=0)
            AND (CASE WHEN i.club=i.home_team THEN q.ag ELSE q.hg END)=i.ga
            THEN i.ga END AS keeper_goals,
       CASE WHEN i.lineup_linked=0 OR q.disputed=1 OR q.hn>11 OR q.an>11 THEN 'lineup conflict'
            WHEN q.mismatch=1 OR max(coalesce(q.hg,0),coalesce(q.ha,0))>i.home_score+1
                              OR max(coalesce(q.ag,0),coalesce(q.aa,0))>i.away_score+1 THEN 'score conflict'
            WHEN i.match_rating IS NULL OR i.match_rating<=0 THEN 'unreported'
            WHEN i.match_rating>10 OR i.position IS NULL OR i.position='' THEN 'invalid'
            ELSE 'observed' END evidence
  FROM bound i JOIN fixture q USING(match_id)
 ORDER BY played,i.match_id,uid
