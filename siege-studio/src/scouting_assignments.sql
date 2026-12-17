WITH side AS (
  SELECT p.match_id,p.team_slug,max(trim(p.team_formation)) shape,
         sum(p.position='CB') cb,sum(p.position='CDM') dm,
         sum(p.position='CB' AND p.position_idx IN (1,2,3)) cb3,
         sum(p.position='CB' AND p.position_idx IN (2,3)) cb4
    FROM player_matches p JOIN fixtures f USING(match_id)
   WHERE /* changed_fixtures */ f.is_forfeit=0 AND p.is_forfeit=0 AND f.status='complete'
     AND p.season=f.season AND f.season=(SELECT l.season FROM leagues l WHERE l.league_slug=f.league_slug)
     AND julianday(f.kickoff_utc)<julianday('now') AND p.vpg_user_id>0 AND
     ((p.team_slug=f.home_slug AND p.team_name=f.home_team) OR
      (p.team_slug=f.away_slug AND p.team_name=f.away_team))
   GROUP BY p.match_id,p.team_slug
   HAVING count(*)=11 AND count(DISTINCT p.vpg_user_id)=11
      AND count(DISTINCT p.position_idx)=11 AND sum(p.position_idx BETWEEN 1 AND 10)=10
      AND sum(p.position_idx IN (-1,0) AND p.position='GK')=1
      AND count(nullif(trim(p.team_formation),''))=11 AND count(DISTINCT trim(p.team_formation))=1
), qualified AS (
   SELECT p.match_id,p.vpg_user_id uid,coalesce(f.league_slug,'') slug,
    CASE WHEN p.position='CB' AND s.shape LIKE '3-%' AND s.cb3=3 AND s.cb=3
         THEN CASE p.position_idx WHEN 2 THEN 'CCB' ELSE 'WCB' END
         WHEN p.position='CB' AND s.cb=2 AND s.cb4=2 AND s.shape LIKE '4-%' THEN 'CB4'
         WHEN p.position='CDM' AND s.dm=1 THEN 'DM1'
         WHEN p.position='CDM' AND s.dm=2 THEN 'DM2'
         WHEN p.position IN ('LM','RM') AND s.shape LIKE '3-%' THEN 'WM3' END job
     FROM side s JOIN player_matches p USING(match_id,team_slug)
          JOIN fixtures f ON f.match_id=p.match_id
    WHERE p.is_forfeit=0 AND p.vpg_user_id>0
) INSERT INTO next_studio_assignments SELECT match_id,uid,slug,job FROM qualified
    WHERE job IS NOT NULL GROUP BY match_id,uid HAVING count(*)=1;
