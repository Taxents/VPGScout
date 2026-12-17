-- Installed once per schema version. Compute all replacements on a read snapshot.
-- Keep an exact receipt for each match used in the index. Other pages can
-- use the raw archive but cannot accidentally widen a scouting sample.
CREATE TABLE IF NOT EXISTS studio_fixture_health(
    match_id INTEGER PRIMARY KEY, reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS studio_appearance_index(
    match_id INTEGER NOT NULL, uid INTEGER NOT NULL, name TEXT NOT NULL,
    role TEXT NOT NULL, basis TEXT NOT NULL,
    PRIMARY KEY (uid, match_id, name)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS studio_source_role ON studio_appearance_index(role,basis,uid);
DROP VIEW IF EXISTS studio_reported_matches;
CREATE VIEW studio_reported_matches AS
    SELECT p.*, a.role AS studio_role, a.basis AS studio_basis,
           CASE WHEN a.basis='linked fixtures' THEN datetime(f.kickoff_utc)
                ELSE datetime(p.match_date) END AS verified_kickoff
      FROM studio_appearance_index a
      JOIN player_matches p ON p.match_id=a.match_id AND p.vpg_user_id=a.uid
                           AND trim(p.username)=a.name
      LEFT JOIN fixtures f ON f.match_id=p.match_id
     WHERE p.is_forfeit=0 AND p.match_rating>0 AND p.match_rating<=10
       AND (a.basis='archive' AND f.match_id IS NULL OR a.basis='linked fixtures'
           AND f.status='complete' AND f.is_forfeit=0 AND julianday(f.kickoff_utc)<julianday('now'));
CREATE TABLE IF NOT EXISTS studio_role_rows(
    username TEXT NOT NULL, primary_pos TEXT NOT NULL, total_apps INTEGER NOT NULL,
    avg_rating REAL NOT NULL, vpg_index REAL NOT NULL, fm_stars REAL NOT NULL,
    consistency_20 INTEGER NOT NULL, tier_verdict TEXT NOT NULL, playstyle_tag TEXT NOT NULL,
    manager_bio TEXT NOT NULL, pros_json TEXT NOT NULL, cons_json TEXT NOT NULL,
    stats_summary_json TEXT NOT NULL, secondary_positions TEXT NOT NULL,
    uid INTEGER NOT NULL, passes REAL, tackles REAL, shots REAL, goals REAL, assists REAL, saves REAL, clean_sheet_pct REAL,
    PRIMARY KEY(primary_pos,username)
);

CREATE INDEX IF NOT EXISTS studio_role_order_v3 ON studio_role_rows(primary_pos,vpg_index DESC,username COLLATE NOCASE);
CREATE UNIQUE INDEX IF NOT EXISTS studio_role_identity_v3 ON studio_role_rows(uid,primary_pos);
-- Empty on a legacy library. The v3 migration supplies the live projection.
CREATE VIEW IF NOT EXISTS studio_video_apps AS
    SELECT NULL AS uid,NULL AS slug,NULL AS role,0 AS apps WHERE 0;
DROP VIEW IF EXISTS studio_role_cards;
CREATE VIEW studio_role_cards AS
    SELECT p.username,p.display_name,p.nationality,p.current_club,p.current_club_slug,
           p.current_league_slug,p.current_league_name,r.primary_pos,r.secondary_positions,
           r.total_apps,coalesce((SELECT apps FROM studio_video_apps v WHERE v.uid=r.uid
               AND v.slug='' AND v.role=r.primary_pos),0) AS vod_apps,r.avg_rating,r.vpg_index,r.fm_stars,r.consistency_20,
           CASE WHEN r.total_apps>=4 THEN r.vpg_index-60 ELSE 0 END AS hidden_gem_delta,
           CASE WHEN r.total_apps>=12 THEN 'Medium' ELSE 'Low' END AS confidence_tier,
           r.tier_verdict,r.playstyle_tag,r.manager_bio,
           json_set(p.pillars_json,'$.output',r.vpg_index,'$.consistency',r.consistency_20*5.0) AS pillars_json,
           r.pros_json,r.cons_json,p.clubs_history_json,
           json_insert(r.stats_summary_json,
               '$.season',json_extract(p.stats_summary_json,'$.season'),
               '$.roles',json_extract(p.stats_summary_json,'$.roles')) AS stats_summary_json,
           p.leagues_history_json
      FROM studio_role_rows r JOIN player_ratings p ON p.username=r.username;
CREATE INDEX IF NOT EXISTS studio_player_order ON player_ratings(vpg_index DESC,username COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS studio_player_handle ON player_ratings(lower(username));
CREATE INDEX IF NOT EXISTS studio_match_account ON player_matches(vpg_user_id,match_id);
CREATE INDEX IF NOT EXISTS studio_match_handle ON player_matches(username COLLATE NOCASE,vpg_user_id);
CREATE INDEX IF NOT EXISTS studio_match_club ON player_matches(team_name COLLATE NOCASE,match_id);
-- Duties require a complete, unambiguous team sheet. WCB deliberately
-- does not guess which side a generic CB occupied.
CREATE TABLE IF NOT EXISTS studio_assignments(
    match_id INTEGER,uid INTEGER,league_slug TEXT NOT NULL,job TEXT NOT NULL,
    PRIMARY KEY(uid,match_id)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS studio_job_index ON studio_assignments(job,uid,league_slug);
