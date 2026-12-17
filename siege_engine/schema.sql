-- Version 3 is additive. Current pointers switch only after all referenced
-- files are durable. A rejected candidate can never replace an active run.
CREATE TABLE IF NOT EXISTS studio_data_version(
    key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
INSERT OR IGNORE INTO studio_data_version VALUES('vpg_rev',0,CURRENT_TIMESTAMP);
INSERT OR IGNORE INTO studio_data_version VALUES('video_rev',0,CURRENT_TIMESTAMP);
INSERT OR IGNORE INTO studio_data_version VALUES('video_schema',3,CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS vpg_cooldown(id INTEGER PRIMARY KEY,retry_after REAL NOT NULL);
CREATE TABLE IF NOT EXISTS studio_club_ids(
    team_slug TEXT PRIMARY KEY COLLATE NOCASE,vpg_team_id INTEGER NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS vod_match_segments(
    source_key TEXT NOT NULL, match_id INTEGER NOT NULL, source_type TEXT NOT NULL
       CHECK(source_type IN ('local_file','twitch_vod')),
    location TEXT, source_sha TEXT NOT NULL, stream_index INTEGER NOT NULL,
    timebase_num INTEGER NOT NULL CHECK(timebase_num>0),
    timebase_den INTEGER NOT NULL CHECK(timebase_den>0),
    start_pts INTEGER NOT NULL, end_pts INTEGER NOT NULL CHECK(end_pts>start_pts),
    boundaries_json TEXT NOT NULL, hud_layout TEXT,
    camera_state TEXT NOT NULL CHECK(camera_state IN ('pending','eligible','uncertain','unsupported')),
    verified_score TEXT, indexed_utc TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(source_key,match_id,start_pts));
CREATE INDEX IF NOT EXISTS vod_segments_fixture ON vod_match_segments(match_id,camera_state);

CREATE TABLE IF NOT EXISTS match_video_runs(
    match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL CHECK(length(revision_sha)=64),
    source_key TEXT NOT NULL, source_type TEXT NOT NULL, source_revision TEXT NOT NULL,
    roster_sha TEXT NOT NULL, report_key TEXT NOT NULL, engine_version TEXT NOT NULL,
    league_slug TEXT NOT NULL, season TEXT NOT NULL, played TEXT NOT NULL,
    live_ticks INTEGER NOT NULL, supported_ticks INTEGER NOT NULL, direct_ticks INTEGER NOT NULL,
    max_gap_ticks INTEGER NOT NULL, timeline_path TEXT, timeline_sha TEXT,
    processing_sec REAL NOT NULL, status TEXT NOT NULL CHECK(status IN
        ('PUBLISHED','REVIEW','REJECTED_CAMERA','REJECTED_GATE','FAILED')),
    evidence_json TEXT NOT NULL, created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(match_id,revision_sha),
    CHECK(direct_ticks>=0 AND direct_ticks<=supported_ticks AND supported_ticks<=live_ticks));
CREATE TABLE IF NOT EXISTS video_active(
    match_id INTEGER PRIMARY KEY, revision_sha TEXT NOT NULL,
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE TRIGGER IF NOT EXISTS video_accept_insert BEFORE INSERT ON video_active
    WHEN NOT EXISTS(SELECT 1 FROM match_video_runs r WHERE r.match_id=NEW.match_id
                    AND r.revision_sha=NEW.revision_sha AND r.status='PUBLISHED')
    BEGIN SELECT RAISE(ABORT,'Video gate did not pass'); END;
CREATE TRIGGER IF NOT EXISTS video_accept_update BEFORE UPDATE ON video_active
    WHEN NOT EXISTS(SELECT 1 FROM match_video_runs r WHERE r.match_id=NEW.match_id
                    AND r.revision_sha=NEW.revision_sha AND r.status='PUBLISHED')
    BEGIN SELECT RAISE(ABORT,'Video gate did not pass'); END;
CREATE TABLE IF NOT EXISTS video_participants(
    match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL,
    vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0), side INTEGER CHECK(side IN (0,1)),
    role_code TEXT NOT NULL, job TEXT NOT NULL, named_ticks INTEGER NOT NULL,
    PRIMARY KEY(match_id,revision_sha,vpg_user_id),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE INDEX IF NOT EXISTS video_person ON video_participants(vpg_user_id,match_id,revision_sha);

-- One physical action per revision. Multiple roles in an action are distinct
-- credits. Withdrawing any credit leaves the underlying team action intact.
CREATE TABLE IF NOT EXISTS video_events(
    event_id TEXT PRIMARY KEY, match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL,
    tick_start INTEGER NOT NULL CHECK(tick_start>=0), tick_end INTEGER NOT NULL CHECK(tick_end>=tick_start),
    source_us INTEGER, clock_sec INTEGER, side INTEGER CHECK(side IN (0,1)),
    event_type TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT, data_json TEXT NOT NULL,
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE INDEX IF NOT EXISTS video_events_match ON video_events(match_id,revision_sha,tick_start);
CREATE TABLE IF NOT EXISTS video_credits(
    event_id TEXT NOT NULL REFERENCES video_events(event_id), vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0),
    duty TEXT NOT NULL, slot INTEGER NOT NULL CHECK(slot BETWEEN 0 AND 21),
    evidence_tier INTEGER NOT NULL CHECK(evidence_tier IN (1,2)),
    confidence REAL CHECK(confidence BETWEEN 0 AND 1), cue_tick INTEGER, cue TEXT,
    proof_json TEXT NOT NULL, withheld INTEGER NOT NULL CHECK(withheld IN (0,1)),
    PRIMARY KEY(event_id,vpg_user_id,duty));
CREATE INDEX IF NOT EXISTS video_credits_actor ON video_credits(vpg_user_id,withheld,event_id);
CREATE TABLE IF NOT EXISTS identity_holds(
    id INTEGER PRIMARY KEY,fixture INTEGER NOT NULL,uid INTEGER NOT NULL,
    report TEXT NOT NULL,revision TEXT NOT NULL,withheld INTEGER NOT NULL CHECK(withheld IN (0,1)),
    author TEXT NOT NULL,reason TEXT NOT NULL,previous INTEGER NOT NULL,
    created TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(fixture,uid,previous));
CREATE INDEX IF NOT EXISTS video_hold_person ON identity_holds(fixture,uid,id DESC);
CREATE VIEW IF NOT EXISTS video_suppressed AS
    SELECT fixture,uid FROM identity_holds h WHERE withheld=1 AND
        id=(SELECT max(id) FROM identity_holds x WHERE x.fixture=h.fixture AND x.uid=h.uid);
CREATE VIEW IF NOT EXISTS active_video_credits AS
    SELECT e.*,c.vpg_user_id,c.duty,c.slot,c.evidence_tier,c.confidence,c.cue_tick,c.cue,c.proof_json
        FROM video_events e JOIN video_active a USING(match_id,revision_sha)
        JOIN video_credits c USING(event_id)
        JOIN video_participants p USING(match_id,revision_sha,vpg_user_id)
        WHERE c.withheld=0 AND NOT EXISTS(SELECT 1 FROM video_suppressed h
            WHERE h.fixture=e.match_id AND h.uid=c.vpg_user_id);

-- Projections are rebuilt from active, unsuppressed evidence only. A season
-- and role are part of the key even when there is no league filter.
CREATE TABLE IF NOT EXISTS player_video_observations(
    vpg_user_id INTEGER NOT NULL, season TEXT NOT NULL, league_slug TEXT NOT NULL,
    role_code TEXT NOT NULL, matches_observed INTEGER NOT NULL,
    tier1_events INTEGER NOT NULL, tier2_events INTEGER NOT NULL, profile_json TEXT NOT NULL,
    updated_revision INTEGER NOT NULL,
    PRIMARY KEY(vpg_user_id,season,league_slug,role_code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS video_metric_values(
    vpg_user_id INTEGER NOT NULL, season TEXT NOT NULL, league_slug TEXT NOT NULL,
    role_code TEXT NOT NULL, metric TEXT NOT NULL, value REAL,
    successes INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
    unresolved INTEGER NOT NULL DEFAULT 0, matches INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(vpg_user_id,season,league_slug,role_code,metric)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS video_metric_search ON video_metric_values(season,league_slug,role_code,metric,value,vpg_user_id);
CREATE TABLE IF NOT EXISTS player_highlights(
    vpg_user_id INTEGER NOT NULL, priority INTEGER NOT NULL CHECK(priority BETWEEN 1 AND 3),
    event_id TEXT NOT NULL REFERENCES video_events(event_id), match_id INTEGER NOT NULL,
    category TEXT NOT NULL, detail_json TEXT NOT NULL,
    local_mp4_path TEXT, sha256 TEXT, bytes INTEGER CHECK(bytes>=0),
    PRIMARY KEY(vpg_user_id,priority), UNIQUE(vpg_user_id,event_id));
CREATE TABLE IF NOT EXISTS studio_video_jobs(
    id INTEGER PRIMARY KEY, match_id INTEGER NOT NULL, source_key TEXT NOT NULL,
    source_type TEXT NOT NULL, spec_json TEXT NOT NULL, state TEXT NOT NULL,
    token TEXT, expires_utc TEXT, progress INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT '', submitted_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS studio_video_job_active
    ON studio_video_jobs(match_id,source_key) WHERE state IN ('QUEUED','PROCESSING','PAUSED');
CREATE TABLE IF NOT EXISTS studio_analysis_attempts(
    id INTEGER PRIMARY KEY,revision TEXT,stage TEXT,started TEXT,status TEXT,
    free_before INTEGER,free_after INTEGER,elapsed REAL,reason TEXT);
CREATE TABLE IF NOT EXISTS studio_analysis_stages(
    job TEXT NOT NULL, stage TEXT NOT NULL, status TEXT NOT NULL,
    elapsed REAL, reason TEXT, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(job,stage));

CREATE TABLE IF NOT EXISTS report_jobs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,folder TEXT,revision TEXT NOT NULL,broadcast TEXT,
    state TEXT NOT NULL DEFAULT 'Queued',detail TEXT NOT NULL DEFAULT 'Waiting for the local worker',
    submitted TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS jobs_state ON report_jobs(state,id);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_source ON report_jobs(
    ifnull(folder,''),revision,ifnull(broadcast,'')) WHERE state IN ('Queued','Running','Paused');

-- Derived caches are keyed to the immutable event, never to the ranking.
-- A clip can follow its event through re-ranking and an undo.
CREATE TABLE IF NOT EXISTS video_clip_cache(
    event_id TEXT PRIMARY KEY REFERENCES video_events(event_id),
    local_mp4_path TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
    bytes INTEGER NOT NULL CHECK(bytes>0), created_utc TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS video_value_models(
    season TEXT PRIMARY KEY, summary_json TEXT NOT NULL, updated_revision INTEGER NOT NULL);
-- Event values are a replaceable projection, separate from the immutable
-- sensor and action record. Link people exclusively via active credits.
CREATE TABLE IF NOT EXISTS video_event_values(
    event_id TEXT PRIMARY KEY REFERENCES video_events(event_id),
    xg REAL CHECK(xg BETWEEN 0 AND 1), xa REAL CHECK(xa BETWEEN 0 AND 1),
    xt REAL, xt_created REAL CHECK(xt_created>=0), xt_conceded REAL CHECK(xt_conceded>=0),
    CHECK(xg IS NOT NULL OR xt IS NOT NULL),
    CHECK(xa IS NULL OR (xg IS NOT NULL AND xa=xg)),
    CHECK((xt IS NULL AND xt_created IS NULL AND xt_conceded IS NULL) OR
          (xt IS NOT NULL AND xt_created IS NOT NULL AND xt_conceded IS NOT NULL
           AND xt=xt_created-xt_conceded AND (xt_created=0 OR xt_conceded=0)))
) WITHOUT ROWID;
CREATE VIEW IF NOT EXISTS active_video_values AS
    SELECT c.event_id,c.match_id,c.revision_sha,c.vpg_user_id,c.duty,
           CASE WHEN c.duty='actor' THEN v.xg END xg,
           CASE WHEN c.duty='provider' THEN v.xa END xa,
           CASE WHEN c.duty='actor' THEN v.xt END xt,
           CASE WHEN c.duty='actor' THEN v.xt_created END xt_created,
           CASE WHEN c.duty='actor' THEN v.xt_conceded END xt_conceded
      FROM active_video_credits c JOIN video_event_values v USING(event_id)
     WHERE c.duty='actor' OR (c.duty='provider' AND v.xa IS NOT NULL);
CREATE INDEX IF NOT EXISTS video_credit_hold ON video_credits(vpg_user_id,event_id);
CREATE INDEX IF NOT EXISTS video_run_check ON match_video_runs(match_id,source_revision,roster_sha);

-- A playback-only improvement may never grant a credit or modify the event
-- record. It is bound to the exact original revision and expires with it.
CREATE TABLE IF NOT EXISTS video_replays(
    match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL, recipe TEXT NOT NULL,
    base_sha TEXT NOT NULL, track_key TEXT, timeline_sha TEXT,
    supported_ticks INTEGER NOT NULL, interruptions INTEGER NOT NULL, longest INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('ready','unchanged','unavailable')),
    elapsed REAL NOT NULL, created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(match_id,revision_sha),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha),
    CHECK((state='ready' AND length(track_key)=64 AND length(timeline_sha)=64)
        OR (state<>'ready' AND track_key IS NULL AND timeline_sha IS NULL)));

-- Version 4 additive intelligence tables (strictly additive; preserves all v3 tables & user data).
INSERT OR IGNORE INTO studio_data_version VALUES('vod_v4_schema',1,CURRENT_TIMESTAMP);

-- Verified cross-match Pro Clubs avatar-name -> vpg_user_id aliases (solves custom shirt names).
CREATE TABLE IF NOT EXISTS player_avatar_aliases(
    alias_key TEXT NOT NULL,
    vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0),
    club_slug TEXT NOT NULL DEFAULT '',
    season TEXT NOT NULL DEFAULT '',
    proof_type TEXT NOT NULL CHECK(proof_type IN ('lobby_ht_ft','vpg_stat_reconciled','cross_match_role','manual')),
    proof_match_id INTEGER NOT NULL DEFAULT 0,
    confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(user_confirmed IN (0,1)),
    revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)),
    created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(alias_key,vpg_user_id,club_slug,season));
CREATE INDEX IF NOT EXISTS idx_avatar_aliases_lookup ON player_avatar_aliases(alias_key,revoked,confidence DESC);
CREATE INDEX IF NOT EXISTS idx_avatar_aliases_uid ON player_avatar_aliases(vpg_user_id,revoked);

-- Native FC 27 non-live screen ground truth (pre-match lobby, HT/FT Match Facts, goal banners).
CREATE TABLE IF NOT EXISTS match_hud_facts(
    match_id INTEGER NOT NULL,
    screen_type TEXT NOT NULL CHECK(screen_type IN ('lobby','ht_facts','ft_facts','ht_ratings','ft_ratings','goal_banner','live_banner')),
    source_pts REAL NOT NULL,
    side INTEGER CHECK(side IS NULL OR side IN (0,1)),
    team_stats_json TEXT NOT NULL DEFAULT '{}',
    player_rows_json TEXT NOT NULL DEFAULT '[]',
    builds_json TEXT NOT NULL DEFAULT '[]',
    created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(match_id,screen_type,source_pts));

-- Interval-scoped valid minutes so partial/clean segments publish without lowering whole-match floors.
CREATE TABLE IF NOT EXISTS match_valid_intervals(
    match_id INTEGER NOT NULL,
    revision_sha TEXT NOT NULL,
    tick_start INTEGER NOT NULL CHECK(tick_start>=0),
    tick_end INTEGER NOT NULL CHECK(tick_end>tick_start),
    pts_start REAL NOT NULL,
    pts_end REAL NOT NULL,
    quality_tier TEXT NOT NULL CHECK(quality_tier IN ('FULL','PARTIAL','EXCLUDED')),
    excluded_reason TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(match_id,revision_sha,tick_start),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));

-- Per-match deep player tactical, off-ball, tempo, stamina & GK telemetry.
CREATE TABLE IF NOT EXISTS player_tactical_match(
    match_id INTEGER NOT NULL,
    revision_sha TEXT NOT NULL,
    vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0),
    role_code TEXT NOT NULL,
    observed_mins REAL NOT NULL DEFAULT 0,
    dwell_mean_s REAL,
    one_touch_pct REAL,
    decision_val REAL,
    exec_val REAL,
    obv_offball REAL,
    pinning_score REAL,
    lane_screen_score REAL,
    width_score REAL,
    stamina_drop_70 REAL,
    gk_metrics_json TEXT NOT NULL DEFAULT '{}',
    ps_activations_json TEXT NOT NULL DEFAULT '{}',
    withheld INTEGER NOT NULL DEFAULT 0 CHECK(withheld IN (0,1)),
    PRIMARY KEY(match_id,revision_sha,vpg_user_id),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE INDEX IF NOT EXISTS idx_player_tactical_uid ON player_tactical_match(vpg_user_id,withheld,role_code);

-- Symmetric both-teams tactical ledger per match.
CREATE TABLE IF NOT EXISTS team_match_tactics(
    match_id INTEGER NOT NULL,
    revision_sha TEXT NOT NULL,
    side INTEGER NOT NULL CHECK(side IN (0,1)),
    club_name TEXT NOT NULL DEFAULT '',
    observed_mins REAL NOT NULL DEFAULT 0,
    ip_shape TEXT NOT NULL DEFAULT '',
    oop_shape TEXT NOT NULL DEFAULT '',
    morph_532_pct REAL,
    line_height_m REAL,
    compact_v_m REAL,
    compact_h_m REAL,
    rest_def_avg REAL,
    rest_def_under4_pct REAL,
    ppda REAL,
    press_trigger_rate REAL,
    short_gk_loss_pct REAL,
    field_tilt REAL,
    tempo_s REAL,
    lateral_disp_shot_pct REAL,
    set_piece_json TEXT NOT NULL DEFAULT '{}',
    pass_network_json TEXT NOT NULL DEFAULT '{}',
    game_state_splits_json TEXT NOT NULL DEFAULT '{}',
    motifs_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY(match_id,revision_sha,side),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE INDEX IF NOT EXISTS idx_team_tactics_club ON team_match_tactics(club_name,match_id);

-- Multi-match aggregated club tactical profile & 1-page opponent scout brief.
CREATE TABLE IF NOT EXISTS club_tactical_profiles(
    club_name TEXT NOT NULL,
    season TEXT NOT NULL,
    league_slug TEXT NOT NULL,
    matches_observed INTEGER NOT NULL DEFAULT 0,
    core_continuity_pct REAL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    motifs_json TEXT NOT NULL DEFAULT '[]',
    opponent_brief_json TEXT NOT NULL DEFAULT '{}',
    updated_revision INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(club_name,season,league_slug));

-- Built-in active-learning training & 200-window blind validation ledger.
CREATE TABLE IF NOT EXISTS validation_windows(
    window_id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    tick_start INTEGER NOT NULL CHECK(tick_start>=0),
    tick_end INTEGER NOT NULL CHECK(tick_end>tick_start),
    task_type TEXT NOT NULL,
    split TEXT NOT NULL CHECK(split IN ('train','dev','blind_holdout')),
    model_pred_json TEXT NOT NULL DEFAULT '{}',
    human_label_json TEXT NOT NULL DEFAULT '{}',
    reviewer_id TEXT NOT NULL DEFAULT '',
    adjudicated INTEGER NOT NULL DEFAULT 0 CHECK(adjudicated IN (0,1)),
    created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_validation_split ON validation_windows(split,adjudicated,match_id);

-- Official EA Pro Clubs match telemetry (exact per-player passes, shots, tackles, saves, pos, rating)
-- matched to VPG fixtures for both NO_VOD coverage and 11v11 identity Sudoku constraints.
CREATE TABLE IF NOT EXISTS ea_match_player_stats(
    ea_match_id TEXT NOT NULL,
    vpg_match_id INTEGER NOT NULL DEFAULT 0,
    ea_club_id INTEGER NOT NULL DEFAULT 0,
    vpg_user_id INTEGER NOT NULL DEFAULT 0,
    ea_handle TEXT NOT NULL,
    ea_pos TEXT NOT NULL DEFAULT '',
    goals INTEGER NOT NULL DEFAULT 0,
    assists INTEGER NOT NULL DEFAULT 0,
    shots INTEGER NOT NULL DEFAULT 0,
    passes_made INTEGER NOT NULL DEFAULT 0,
    pass_attempts INTEGER NOT NULL DEFAULT 0,
    tackles_made INTEGER NOT NULL DEFAULT 0,
    tackle_attempts INTEGER NOT NULL DEFAULT 0,
    saves INTEGER NOT NULL DEFAULT 0,
    rating REAL NOT NULL DEFAULT 0.0,
    match_ts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(ea_match_id, ea_handle));
CREATE INDEX IF NOT EXISTS idx_ea_match_vpg ON ea_match_player_stats(vpg_match_id, vpg_user_id);
