-- Auto-generated VPGScout schema template (structure only, no data).
PRAGMA foreign_keys=OFF;
CREATE TABLE IF NOT EXISTS leagues (
                    league_slug TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    community TEXT DEFAULT '',
                    tier TEXT DEFAULT '',
                    tier_rank INTEGER DEFAULT 5,
                    tier_weight REAL DEFAULT 0.75,
                    season TEXT DEFAULT 'S20',
                    sync_mode TEXT DEFAULT 'stats_only',
                    last_synced_utc TEXT
                );
CREATE TABLE IF NOT EXISTS league_tables (
                    league_slug TEXT NOT NULL,
                    season TEXT NOT NULL DEFAULT 'S20',
                    position INTEGER,
                    team_name TEXT NOT NULL,
                    team_slug TEXT NOT NULL,
                    team_abbr TEXT DEFAULT '',
                    played INTEGER DEFAULT 0,
                    wins INTEGER DEFAULT 0,
                    draws INTEGER DEFAULT 0,
                    losses INTEGER DEFAULT 0,
                    goals_for INTEGER DEFAULT 0,
                    goals_against INTEGER DEFAULT 0,
                    goal_diff INTEGER DEFAULT 0,
                    points INTEGER DEFAULT 0,
                    elo_rating REAL DEFAULT 1500.0,
                    PRIMARY KEY (league_slug, season, team_slug)
                );
CREATE TABLE IF NOT EXISTS clubs (
                    team_slug TEXT PRIMARY KEY,
                    team_name TEXT NOT NULL,
                    team_abbr TEXT DEFAULT '',
                    current_league_slug TEXT DEFAULT '',
                    elo_rating REAL DEFAULT 1500.0,
                    primary_twitch TEXT DEFAULT '',
                    streams_json TEXT DEFAULT '[]',
                    is_tracked INTEGER DEFAULT 0,
                    last_synced_utc TEXT
                , logo_id TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS fixtures (
                    match_id INTEGER PRIMARY KEY,
                    league_slug TEXT NOT NULL,
                    season TEXT DEFAULT 'S20',
                    matchday INTEGER,
                    kickoff_utc TEXT DEFAULT '',
                    status TEXT DEFAULT 'complete',
                    home_team TEXT NOT NULL,
                    home_slug TEXT DEFAULT '',
                    away_team TEXT NOT NULL,
                    away_slug TEXT DEFAULT '',
                    home_score INTEGER,
                    away_score INTEGER,
                    home_formation TEXT DEFAULT '',
                    away_formation TEXT DEFAULT '',
                    is_forfeit INTEGER DEFAULT 0,
                    data_synced INTEGER DEFAULT 0
                );
CREATE TABLE IF NOT EXISTS vpg_leaderboards (
                    league_slug TEXT NOT NULL,
                    season TEXT NOT NULL DEFAULT 'S20',
                    category TEXT NOT NULL,
                    rank_pos INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    nationality TEXT DEFAULT '',
                    team_name TEXT DEFAULT '',
                    team_slug TEXT DEFAULT '',
                    position_group TEXT DEFAULT '',
                    points REAL DEFAULT 0,
                    matches_played INTEGER DEFAULT 0,
                    avg_rating REAL DEFAULT 0,
                    goals INTEGER DEFAULT 0,
                    assists INTEGER DEFAULT 0,
                    tackles_made INTEGER DEFAULT 0,
                    passes_made INTEGER DEFAULT 0,
                    interceptions INTEGER DEFAULT 0,
                    saves INTEGER DEFAULT 0,
                    clean_sheet INTEGER DEFAULT 0,
                    red_card INTEGER DEFAULT 0,
                    updated_utc TEXT,
                    PRIMARY KEY (league_slug, season, category, username)
                );
CREATE TABLE IF NOT EXISTS player_matches (
                    match_id INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    vpg_user_id INTEGER DEFAULT 0,
                    season TEXT DEFAULT 'S20',
                    league_slug TEXT DEFAULT '',
                    match_date TEXT DEFAULT '',
                    team_name TEXT DEFAULT '',
                    team_slug TEXT DEFAULT '',
                    opponent TEXT DEFAULT '',
                    team_formation TEXT DEFAULT '',
                    team_gf INTEGER DEFAULT 0,
                    team_ga INTEGER DEFAULT 0,
                    team_result TEXT DEFAULT '',
                    position TEXT DEFAULT '',
                    position_idx INTEGER DEFAULT -1,
                    position_group TEXT DEFAULT 'CM',
                    match_rating REAL DEFAULT 0.0,
                    goals INTEGER DEFAULT 0,
                    assists INTEGER DEFAULT 0,
                    shots INTEGER DEFAULT 0,
                    passes_made INTEGER DEFAULT 0,
                    tackles_made INTEGER DEFAULT 0,
                    interceptions INTEGER DEFAULT 0,
                    possession_won INTEGER DEFAULT 0,
                    saves INTEGER DEFAULT 0,
                    clean_sheet INTEGER DEFAULT 0,
                    red_card INTEGER DEFAULT 0,
                    is_forfeit INTEGER DEFAULT 0,
                    PRIMARY KEY (match_id, username)
                );
CREATE TABLE IF NOT EXISTS vod_runs (
                    run_id TEXT PRIMARY KEY,
                    match_id INTEGER,
                    league_slug TEXT DEFAULT '',
                    home_team TEXT DEFAULT '',
                    away_team TEXT DEFAULT '',
                    twitch_vod_id TEXT DEFAULT '',
                    twitch_channel TEXT DEFAULT '',
                    start_s REAL DEFAULT 0,
                    duration_s REAL DEFAULT 0,
                    tracks_fps REAL DEFAULT 30.0,
                    video_path TEXT DEFAULT '',
                    analyzed_utc TEXT
                );
CREATE TABLE IF NOT EXISTS vod_player_stats (
                    run_id TEXT NOT NULL,
                    player_key TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    team_side TEXT NOT NULL,
                    team_name TEXT DEFAULT '',
                    role_slot TEXT DEFAULT '',
                    position_group TEXT DEFAULT 'CM',
                    minutes_played REAL DEFAULT 0,
                    touches INTEGER DEFAULT 0,
                    passes_att INTEGER DEFAULT 0,
                    passes_cmp INTEGER DEFAULT 0,
                    prog_passes INTEGER DEFAULT 0,
                    precision_passes INTEGER DEFAULT 0,
                    first_time_actions INTEGER DEFAULT 0,
                    shots INTEGER DEFAULT 0,
                    xg REAL DEFAULT 0.0,
                    xt_added REAL DEFAULT 0.0,
                    clearances INTEGER DEFAULT 0,
                    interceptions INTEGER DEFAULT 0,
                    possessions_won INTEGER DEFAULT 0,
                    possessions_lost INTEGER DEFAULT 0,
                    turnovers_own_half INTEGER DEFAULT 0,
                    avg_x_m REAL DEFAULT 52.5,
                    avg_y_m REAL DEFAULT 34.0,
                    in_poss_x_m REAL DEFAULT 52.5,
                    out_poss_x_m REAL DEFAULT 52.5,
                    dist_km REAL DEFAULT 0.0,
                    heatmap_json TEXT DEFAULT '[]',
                    updated_utc TEXT, line_breaking_passes INTEGER DEFAULT 0, key_passes INTEGER DEFAULT 0, xt REAL DEFAULT 0.0, vaep REAL DEFAULT 0.0, offball_runs INTEGER DEFAULT 0, press_resistance_pct REAL, playstyle_json TEXT DEFAULT '{}', team TEXT DEFAULT 'HOME', passes INTEGER DEFAULT 0, goals INTEGER DEFAULT 0, saves INTEGER DEFAULT 0, role_label TEXT DEFAULT '', review_json TEXT,
                    PRIMARY KEY (run_id, player_key)
                );
CREATE TABLE IF NOT EXISTS player_ratings (
                    username TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    nationality TEXT DEFAULT '',
                    current_club TEXT DEFAULT '',
                    current_club_slug TEXT DEFAULT '',
                    current_league_slug TEXT DEFAULT '',
                    current_league_name TEXT DEFAULT '',
                    primary_pos TEXT DEFAULT 'CM',
                    secondary_positions TEXT DEFAULT '[]',
                    total_apps INTEGER DEFAULT 0,
                    vod_apps INTEGER DEFAULT 0,
                    avg_rating REAL DEFAULT 0.0,
                    vpg_index REAL DEFAULT 50.0,
                    fm_stars REAL DEFAULT 2.5,
                    consistency_20 INTEGER DEFAULT 10,
                    hidden_gem_delta REAL DEFAULT 0.0,
                    confidence_tier TEXT DEFAULT 'Low',
                    tier_verdict TEXT DEFAULT '',
                    playstyle_tag TEXT DEFAULT '',
                    manager_bio TEXT DEFAULT '',
                    pillars_json TEXT DEFAULT '{}',
                    pros_json TEXT DEFAULT '[]',
                    cons_json TEXT DEFAULT '[]',
                    clubs_history_json TEXT DEFAULT '[]',
                    leagues_history_json TEXT DEFAULT '[]',
                    stats_summary_json TEXT DEFAULT '{}',
                    vod_summary_json TEXT DEFAULT '{}',
                    updated_utc TEXT
                );
CREATE TABLE IF NOT EXISTS shortlists (
                    username TEXT PRIMARY KEY,
                    status TEXT DEFAULT 'Priority',
                    target_role TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    added_utc TEXT
                );
CREATE TABLE IF NOT EXISTS player_meta (
                    username TEXT PRIMARY KEY,
                    vpg_user_id INTEGER DEFAULT 0,
                    nationality TEXT DEFAULT '',
                    declared_pos TEXT DEFAULT '',
                    date_joined TEXT DEFAULT '',
                    twitch_login TEXT DEFAULT '',
                    active_club TEXT DEFAULT '',
                    active_club_slug TEXT DEFAULT '',
                    seasons_json TEXT DEFAULT '[]',
                    hydrated_utc TEXT
                , image_id TEXT DEFAULT '', medals_json TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS squad_plans (
                plan_key TEXT PRIMARY KEY,
                formation TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                updated_utc TEXT
            );
CREATE TABLE IF NOT EXISTS club_contracts (
            team_slug TEXT NOT NULL,
            team_name TEXT NOT NULL,
            username TEXT NOT NULL,
            status TEXT NOT NULL,
            position TEXT DEFAULT '',
            nationality TEXT DEFAULT '',
            avatar_id TEXT DEFAULT '',
            updated_utc TEXT,
            PRIMARY KEY (team_slug, username)
        );
CREATE TABLE IF NOT EXISTS vod_club_motifs (
                run_id TEXT NOT NULL,
                club_name TEXT NOT NULL,
                motifs_json TEXT NOT NULL,
                kpis_json TEXT NOT NULL,
                updated_utc TEXT,
                PRIMARY KEY (run_id, club_name)
            );
CREATE TABLE IF NOT EXISTS league_tracking_settings (
            league_slug TEXT PRIMARY KEY,
            detail_level TEXT NOT NULL DEFAULT 'stats_only',
            club_scope TEXT NOT NULL DEFAULT 'all',
            backfill_days INTEGER NOT NULL DEFAULT 7,
            keep_vod_frames INTEGER NOT NULL DEFAULT 0,
            updated_utc TEXT DEFAULT ''
        );
CREATE TABLE IF NOT EXISTS vod_processing_queue (
            match_id INTEGER PRIMARY KEY,
            league_slug TEXT NOT NULL DEFAULT '',
            home_team TEXT NOT NULL DEFAULT '',
            away_team TEXT NOT NULL DEFAULT '',
            home_slug TEXT NOT NULL DEFAULT '',
            away_slug TEXT NOT NULL DEFAULT '',
            score_str TEXT NOT NULL DEFAULT '',
            kickoff_utc TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'QUEUED',
            priority INTEGER NOT NULL DEFAULT 50,
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_id TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            seek_offset_s INTEGER DEFAULT 0,
            stream_mode TEXT DEFAULT '',
            run_id TEXT DEFAULT '',
            progress_pct INTEGER DEFAULT 0,
            stage_msg TEXT DEFAULT '',
            error_msg TEXT DEFAULT '',
            updated_utc TEXT DEFAULT ''
        );
CREATE TABLE IF NOT EXISTS twitch_channels (
            entity_type TEXT NOT NULL,
            entity_key TEXT NOT NULL,
            twitch_login TEXT NOT NULL,
            club_name TEXT DEFAULT '',
            vod_hits INTEGER NOT NULL DEFAULT 0,
            vod_misses INTEGER NOT NULL DEFAULT 0,
            sub_only_until_utc TEXT DEFAULT '',
            updated_utc TEXT DEFAULT '',
            PRIMARY KEY (entity_type, entity_key, twitch_login)
        );
CREATE TABLE IF NOT EXISTS vod_runs_meta (
            run_id TEXT PRIMARY KEY,
            match_id INTEGER,
            league_slug TEXT DEFAULT '',
            home_team TEXT DEFAULT '',
            away_team TEXT DEFAULT '',
            score_str TEXT DEFAULT '',
            kickoff_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            home_xg REAL DEFAULT 0.0,
            away_xg REAL DEFAULT 0.0,
            home_vaep REAL DEFAULT 0.0,
            away_vaep REAL DEFAULT 0.0,
            home_ppda REAL DEFAULT 0.0,
            away_ppda REAL DEFAULT 0.0,
            tactical_brief TEXT DEFAULT '',
            has_frames INTEGER DEFAULT 1,
            created_utc TEXT DEFAULT ''
        , coverage_json TEXT);
CREATE TABLE IF NOT EXISTS vod_catalogue (
        login TEXT PRIMARY KEY, fetched TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stream_checks (
        slug TEXT PRIMARY KEY, fetched TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lineup_checks(
        match_id INTEGER PRIMARY KEY, checked_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lineup_health(
        match_id INTEGER PRIMARY KEY, state TEXT NOT NULL, home_rows INTEGER,away_rows INTEGER,
        checked_utc TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS match_windows(
        match_id INTEGER, vod_id TEXT, start_s INTEGER NOT NULL, end_s INTEGER NOT NULL,
        home_tag TEXT, away_tag TEXT, score TEXT, evidence TEXT, PRIMARY KEY(match_id,vod_id));
CREATE TABLE IF NOT EXISTS studio_migrations(
        name TEXT PRIMARY KEY, version INTEGER NOT NULL, applied_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS studio_aliases(
        vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0), handle TEXT NOT NULL,
        team_slug TEXT NOT NULL, first_seen TEXT, last_seen TEXT, origin TEXT NOT NULL,
        PRIMARY KEY(vpg_user_id,handle,team_slug,origin));
CREATE TABLE IF NOT EXISTS studio_references(
        kind TEXT NOT NULL, owner TEXT NOT NULL, slot TEXT NOT NULL, original_name TEXT NOT NULL,
        vpg_user_id INTEGER CHECK(vpg_user_id>0), state TEXT NOT NULL,
        PRIMARY KEY(kind,owner,slot));
CREATE TABLE IF NOT EXISTS lineup_revisions(
        match_id INTEGER NOT NULL, fingerprint TEXT NOT NULL, observed_utc TEXT NOT NULL,
        home_id INTEGER, away_id INTEGER, home_reported INTEGER, away_reported INTEGER,
        status TEXT NOT NULL, evidence_json TEXT NOT NULL, PRIMARY KEY(match_id,fingerprint));
CREATE TABLE IF NOT EXISTS studio_club_ids(
            team_slug TEXT PRIMARY KEY COLLATE NOCASE,vpg_team_id INTEGER NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS lineup_placeholders(
        match_id INTEGER,username TEXT,original_json TEXT NOT NULL,linked_id INTEGER NOT NULL,
        observed_utc TEXT NOT NULL,PRIMARY KEY(match_id,username));
CREATE TABLE IF NOT EXISTS lineup_team_repairs(
        match_id INTEGER, vpg_user_id INTEGER, original TEXT, replacement TEXT, observed_utc TEXT,
        PRIMARY KEY(match_id,vpg_user_id,observed_utc));
CREATE TABLE IF NOT EXISTS vod_gaming_handles(
        vpg_user_id INTEGER PRIMARY KEY, username TEXT NOT NULL,
        xbox TEXT, psn TEXT, origin TEXT, checked_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vod_job_leases(
        match_id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE,
        claimed_utc TEXT NOT NULL, expires_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vod_screens(
        match_id INTEGER PRIMARY KEY, vod_id TEXT NOT NULL, start_s REAL NOT NULL,
        score TEXT NOT NULL, token TEXT NOT NULL, created_utc TEXT NOT NULL, summary TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vod_dispatch_usage(
        token TEXT PRIMARY KEY,match_id INTEGER NOT NULL,league_slug TEXT NOT NULL,
        tier TEXT NOT NULL,started TEXT NOT NULL,finished TEXT,seconds REAL);
CREATE TABLE IF NOT EXISTS vod_camera_chunks(
        match_id INTEGER, first_frame INTEGER, fingerprint TEXT NOT NULL,
        checksum TEXT NOT NULL, payload BLOB NOT NULL, saved_utc TEXT NOT NULL,
        PRIMARY KEY(match_id,first_frame));
CREATE TABLE IF NOT EXISTS vod_source_history(
        match_id INTEGER NOT NULL, vod_id TEXT NOT NULL, kickoff_utc TEXT NOT NULL,
        score TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
        channel TEXT NOT NULL, offset_s INTEGER NOT NULL, state TEXT NOT NULL,
        checked_utc TEXT NOT NULL, run_id TEXT,
        PRIMARY KEY(match_id,vod_id,kickoff_utc,score,home,away,offset_s));
CREATE TABLE IF NOT EXISTS vod_restricted(vod_id TEXT PRIMARY KEY,until_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vpg_cooldown(id INTEGER PRIMARY KEY,retry_after REAL NOT NULL);
CREATE TABLE IF NOT EXISTS player_stream_checks(
        vpg_user_id INTEGER PRIMARY KEY, twitch_login TEXT, fetched TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vod_worker_owners(
        match_id INTEGER PRIMARY KEY, token TEXT NOT NULL, lock_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS studio_fixture_health(
    match_id INTEGER PRIMARY KEY, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS studio_appearance_index(
    match_id INTEGER NOT NULL, uid INTEGER NOT NULL, name TEXT NOT NULL,
    role TEXT NOT NULL, basis TEXT NOT NULL,
    PRIMARY KEY (uid, match_id, name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS "studio_role_rows_pre_v3"(
    username TEXT NOT NULL, primary_pos TEXT NOT NULL, total_apps INTEGER NOT NULL,
    avg_rating REAL NOT NULL, vpg_index REAL NOT NULL, fm_stars REAL NOT NULL,
    consistency_20 INTEGER NOT NULL, tier_verdict TEXT NOT NULL, playstyle_tag TEXT NOT NULL,
    manager_bio TEXT NOT NULL, pros_json TEXT NOT NULL, cons_json TEXT NOT NULL,
    stats_summary_json TEXT NOT NULL, secondary_positions TEXT NOT NULL,
    uid INTEGER NOT NULL, passes REAL, tackles REAL, shots REAL, goals REAL, assists REAL, saves REAL, clean_sheet_pct REAL,
    PRIMARY KEY(primary_pos,username)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_index_stamp(
        id INTEGER PRIMARY KEY,digest TEXT NOT NULL,cards INTEGER NOT NULL,
        roles INTEGER NOT NULL,appearances INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS studio_data_version(
    key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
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
CREATE TABLE IF NOT EXISTS video_participants(
    match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL,
    vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0), side INTEGER CHECK(side IN (0,1)),
    role_code TEXT NOT NULL, job TEXT NOT NULL, named_ticks INTEGER NOT NULL,
    PRIMARY KEY(match_id,revision_sha,vpg_user_id),
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE TABLE IF NOT EXISTS video_events(
    event_id TEXT PRIMARY KEY, match_id INTEGER NOT NULL, revision_sha TEXT NOT NULL,
    tick_start INTEGER NOT NULL CHECK(tick_start>=0), tick_end INTEGER NOT NULL CHECK(tick_end>=tick_start),
    source_us INTEGER, clock_sec INTEGER, side INTEGER CHECK(side IN (0,1)),
    event_type TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT, data_json TEXT NOT NULL,
    FOREIGN KEY(match_id,revision_sha) REFERENCES match_video_runs(match_id,revision_sha));
CREATE TABLE IF NOT EXISTS video_credits(
    event_id TEXT NOT NULL REFERENCES video_events(event_id), vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0),
    duty TEXT NOT NULL, slot INTEGER NOT NULL CHECK(slot BETWEEN 0 AND 21),
    evidence_tier INTEGER NOT NULL CHECK(evidence_tier IN (1,2)),
    confidence REAL CHECK(confidence BETWEEN 0 AND 1), cue_tick INTEGER, cue TEXT,
    proof_json TEXT NOT NULL, withheld INTEGER NOT NULL CHECK(withheld IN (0,1)),
    PRIMARY KEY(event_id,vpg_user_id,duty));
CREATE TABLE IF NOT EXISTS identity_holds(
    id INTEGER PRIMARY KEY,fixture INTEGER NOT NULL,uid INTEGER NOT NULL,
    report TEXT NOT NULL,revision TEXT NOT NULL,withheld INTEGER NOT NULL CHECK(withheld IN (0,1)),
    author TEXT NOT NULL,reason TEXT NOT NULL,previous INTEGER NOT NULL,
    created TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(fixture,uid,previous));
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
CREATE TABLE IF NOT EXISTS video_clip_cache(
    event_id TEXT PRIMARY KEY REFERENCES video_events(event_id),
    local_mp4_path TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
    bytes INTEGER NOT NULL CHECK(bytes>0), created_utc TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS video_value_models(
    season TEXT PRIMARY KEY, summary_json TEXT NOT NULL, updated_revision INTEGER NOT NULL);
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
CREATE TABLE IF NOT EXISTS studio_media_retries(
    kind TEXT NOT NULL, item TEXT NOT NULL, attempts INTEGER NOT NULL,
    reason TEXT NOT NULL, retry_utc INTEGER NOT NULL,
    PRIMARY KEY(kind,item)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_rating_schema(model TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS studio_role_rows(
    username TEXT NOT NULL, primary_pos TEXT NOT NULL, total_apps INTEGER NOT NULL,
    avg_rating REAL NOT NULL, vpg_index REAL NOT NULL, fm_stars REAL NOT NULL,
    consistency_20 INTEGER NOT NULL, tier_verdict TEXT NOT NULL, playstyle_tag TEXT NOT NULL,
    manager_bio TEXT NOT NULL, pros_json TEXT NOT NULL, cons_json TEXT NOT NULL,
    stats_summary_json TEXT NOT NULL, secondary_positions TEXT NOT NULL,
    uid INTEGER NOT NULL, passes REAL, tackles REAL, shots REAL, goals REAL, assists REAL, saves REAL, clean_sheet_pct REAL,
    PRIMARY KEY(primary_pos,username)
);
CREATE TABLE IF NOT EXISTS studio_assignments(
    match_id INTEGER,uid INTEGER,league_slug TEXT NOT NULL,job TEXT NOT NULL,
    PRIMARY KEY(uid,match_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_league_rows(
    handle TEXT NOT NULL, slug TEXT NOT NULL, selected TEXT NOT NULL,
    role TEXT NOT NULL, secondary TEXT NOT NULL, games INTEGER NOT NULL,
    avg REAL NOT NULL, rating REAL NOT NULL, stars REAL NOT NULL, consistency INTEGER NOT NULL,
    level TEXT NOT NULL, style TEXT NOT NULL, pros TEXT NOT NULL, cons TEXT NOT NULL,
    stats TEXT NOT NULL, league_name TEXT NOT NULL, uid INTEGER,
    PRIMARY KEY(slug,selected,handle)
);
CREATE TABLE IF NOT EXISTS studio_index_shape(
        id INTEGER PRIMARY KEY,samples INTEGER NOT NULL,fixtures INTEGER NOT NULL,
        jobs INTEGER NOT NULL,health INTEGER NOT NULL,leagues INTEGER NOT NULL,
        appearances INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS studio_changed_fixtures(mid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS studio_sample_fixtures(mid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS studio_sample_cache(
        uid INTEGER,match_id INTEGER,username TEXT,position TEXT,evidence TEXT,season TEXT,
        lineup_linked INTEGER,league_slug TEXT,match_rating REAL,passes_made,tackles_made,
        shots,goals,assists,saves,clean_sheet,keeper_goals,red_card,club TEXT,team_slug TEXT,played TEXT);
CREATE TABLE IF NOT EXISTS studio_squad_session (
            id INTEGER PRIMARY KEY CHECK(id=1), plan_key TEXT NOT NULL, slot TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS studio_saved_searches(
        label TEXT PRIMARY KEY COLLATE NOCASE, definition TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scouting_source_checks(
        match_id INTEGER NOT NULL, vod TEXT NOT NULL, signature TEXT NOT NULL,
        result TEXT NOT NULL, reason TEXT NOT NULL, attempts INTEGER NOT NULL,
        updated TEXT NOT NULL, due TEXT NOT NULL, PRIMARY KEY(match_id,vod));
CREATE TABLE IF NOT EXISTS scouting_exclusions(
        match_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS studio_fixture_sync(
        slug TEXT,season TEXT,status TEXT,total INTEGER,head TEXT,checked TEXT,
        PRIMARY KEY(slug,season,status));
CREATE TABLE IF NOT EXISTS studio_standings_sync(
        slug TEXT, season TEXT, checked TEXT, PRIMARY KEY(slug, season)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_board_snapshots(
        league_slug TEXT, season TEXT, category TEXT, observed TEXT NOT NULL,
        size INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_board_rows(
        league_slug TEXT, season TEXT, category TEXT, rank_pos INTEGER,
        username TEXT NOT NULL, team_slug TEXT NOT NULL, team_name TEXT NOT NULL,
        nationality TEXT NOT NULL, matches_played INTEGER NOT NULL,
        points REAL NOT NULL, rating_sum REAL, metrics TEXT NOT NULL,
        PRIMARY KEY(league_slug,season,category,rank_pos)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_board_coverage(
        league_slug TEXT, season TEXT, category TEXT, expected INTEGER NOT NULL,
        observed INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS studio_board_attempts(
        league_slug TEXT, season TEXT, category TEXT, started TEXT NOT NULL,
        retry_after TEXT NOT NULL, problem TEXT NOT NULL,
        PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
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
CREATE INDEX IF NOT EXISTS idx_fixtures_league ON fixtures(league_slug, kickoff_utc DESC);
CREATE INDEX IF NOT EXISTS idx_fixtures_teams ON fixtures(home_slug, away_slug);
CREATE INDEX IF NOT EXISTS idx_lb_user ON vpg_leaderboards(LOWER(username));
CREATE INDEX IF NOT EXISTS idx_pm_user ON player_matches(LOWER(username));
CREATE INDEX IF NOT EXISTS idx_pm_league ON player_matches(league_slug, position_group);
CREATE INDEX IF NOT EXISTS idx_vps_player ON vod_player_stats(LOWER(player_key));
CREATE INDEX IF NOT EXISTS idx_vps_team ON vod_player_stats(LOWER(team_name));
CREATE INDEX IF NOT EXISTS idx_pr_idx ON player_ratings(vpg_index DESC);
CREATE INDEX IF NOT EXISTS idx_pr_pos ON player_ratings(primary_pos, vpg_index DESC);
CREATE INDEX IF NOT EXISTS idx_pr_league ON player_ratings(current_league_slug, vpg_index DESC);
CREATE INDEX IF NOT EXISTS queue_ready ON vod_processing_queue(status,next_retry_utc,priority);
CREATE INDEX IF NOT EXISTS studio_alias_handle ON studio_aliases(handle COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS studio_match_uid ON player_matches(vpg_user_id,match_date);
CREATE INDEX IF NOT EXISTS studio_match_handle ON player_matches(username COLLATE NOCASE,vpg_user_id);
CREATE INDEX IF NOT EXISTS vod_dispatch_recent ON vod_dispatch_usage(finished);
CREATE INDEX IF NOT EXISTS studio_source_role ON studio_appearance_index(role,basis,uid);
CREATE INDEX IF NOT EXISTS studio_role_order ON "studio_role_rows_pre_v3"(primary_pos,vpg_index DESC,username COLLATE NOCASE);
CREATE UNIQUE INDEX IF NOT EXISTS studio_role_identity ON "studio_role_rows_pre_v3"(uid,primary_pos);
CREATE INDEX IF NOT EXISTS studio_player_order ON player_ratings(vpg_index DESC,username COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS studio_player_handle ON player_ratings(lower(username));
CREATE INDEX IF NOT EXISTS studio_match_account ON player_matches(vpg_user_id,match_id);
CREATE INDEX IF NOT EXISTS studio_match_club ON player_matches(team_name COLLATE NOCASE,match_id);
CREATE INDEX IF NOT EXISTS vod_segments_fixture ON vod_match_segments(match_id,camera_state);
CREATE INDEX IF NOT EXISTS video_person ON video_participants(vpg_user_id,match_id,revision_sha);
CREATE INDEX IF NOT EXISTS video_events_match ON video_events(match_id,revision_sha,tick_start);
CREATE INDEX IF NOT EXISTS video_credits_actor ON video_credits(vpg_user_id,withheld,event_id);
CREATE INDEX IF NOT EXISTS video_hold_person ON identity_holds(fixture,uid,id DESC);
CREATE INDEX IF NOT EXISTS video_metric_search ON video_metric_values(season,league_slug,role_code,metric,value,vpg_user_id);
CREATE UNIQUE INDEX IF NOT EXISTS studio_video_job_active
    ON studio_video_jobs(match_id,source_key) WHERE state IN ('QUEUED','PROCESSING','PAUSED');
CREATE INDEX IF NOT EXISTS jobs_state ON report_jobs(state,id);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_source ON report_jobs(
    ifnull(folder,''),revision,ifnull(broadcast,'')) WHERE state IN ('Queued','Running','Paused');
CREATE INDEX IF NOT EXISTS video_credit_hold ON video_credits(vpg_user_id,event_id);
CREATE INDEX IF NOT EXISTS video_run_check ON match_video_runs(match_id,source_revision,roster_sha);
CREATE INDEX IF NOT EXISTS studio_role_order_v3 ON studio_role_rows(primary_pos,vpg_index DESC,username COLLATE NOCASE);
CREATE UNIQUE INDEX IF NOT EXISTS studio_role_identity_v3 ON studio_role_rows(uid,primary_pos);
CREATE INDEX IF NOT EXISTS studio_job_index ON studio_assignments(job,uid,league_slug);
CREATE INDEX IF NOT EXISTS studio_league_rank_v3 ON studio_league_rows(slug,selected,rating DESC);
CREATE INDEX IF NOT EXISTS studio_league_uid_v3 ON studio_league_rows(slug,selected,uid);
CREATE INDEX IF NOT EXISTS studio_sample_fixture ON studio_sample_cache(match_id);
CREATE INDEX IF NOT EXISTS studio_sample_chronological ON studio_sample_cache(played,match_id,uid);
CREATE INDEX IF NOT EXISTS studio_board_handle
                 ON studio_board_rows(lower(username),season,league_slug);
CREATE INDEX IF NOT EXISTS idx_avatar_aliases_lookup ON player_avatar_aliases(alias_key,revoked,confidence DESC);
CREATE INDEX IF NOT EXISTS idx_avatar_aliases_uid ON player_avatar_aliases(vpg_user_id,revoked);
CREATE INDEX IF NOT EXISTS idx_player_tactical_uid ON player_tactical_match(vpg_user_id,withheld,role_code);
CREATE INDEX IF NOT EXISTS idx_team_tactics_club ON team_match_tactics(club_name,match_id);
CREATE INDEX IF NOT EXISTS idx_validation_split ON validation_windows(split,adjudicated,match_id);
CREATE INDEX IF NOT EXISTS idx_ea_match_vpg ON ea_match_player_stats(vpg_match_id, vpg_user_id);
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
CREATE VIEW IF NOT EXISTS active_video_values AS
    SELECT c.event_id,c.match_id,c.revision_sha,c.vpg_user_id,c.duty,
           CASE WHEN c.duty='actor' THEN v.xg END xg,
           CASE WHEN c.duty='provider' THEN v.xa END xa,
           CASE WHEN c.duty='actor' THEN v.xt END xt,
           CASE WHEN c.duty='actor' THEN v.xt_created END xt_created,
           CASE WHEN c.duty='actor' THEN v.xt_conceded END xt_conceded
      FROM active_video_credits c JOIN video_event_values v USING(event_id)
     WHERE c.duty='actor' OR (c.duty='provider' AND v.xa IS NOT NULL);
CREATE VIEW IF NOT EXISTS studio_video_apps AS
            SELECT vpg_user_id uid,league_slug slug,role_code role,matches_observed apps
            FROM player_video_observations WHERE season=(
              SELECT season FROM leagues WHERE season<>'' GROUP BY season
              ORDER BY count(*) DESC,cast(substr(season,2) AS integer) DESC LIMIT 1);
CREATE VIEW IF NOT EXISTS studio_reported_matches AS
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
CREATE VIEW IF NOT EXISTS studio_role_cards AS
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
CREATE VIEW IF NOT EXISTS studio_scoped_cards AS
   SELECT p.username,p.display_name,p.nationality,p.current_club,p.current_club_slug,
     r.slug AS current_league_slug,r.league_name AS current_league_name,
     r.role AS primary_pos,r.secondary AS secondary_positions,r.games AS total_apps,
     coalesce((SELECT apps FROM studio_video_apps v WHERE v.uid=r.uid AND v.slug=r.slug AND v.role=r.selected),0)
       AS vod_apps,r.avg AS avg_rating,r.rating AS vpg_index,r.stars AS fm_stars,r.consistency AS consistency_20,
     CASE WHEN r.games>=4 AND r.rating>0 THEN r.rating-60 ELSE 0 END AS hidden_gem_delta,
     CASE WHEN r.games>=12 THEN 'Medium' ELSE 'Low' END AS confidence_tier,
     r.level AS tier_verdict,r.style AS playstyle_tag,'' AS manager_bio,
     json_object('output',r.rating,'consistency',r.consistency*5) AS pillars_json,
     r.pros AS pros_json,r.cons AS cons_json,p.clubs_history_json,
     CASE WHEN r.selected='ALL' THEN r.stats ELSE json_insert(r.stats,
        '$.season',json_extract(l.stats,'$.season'),'$.roles',json_extract(l.stats,'$.roles'))
        END AS stats_summary_json,
     json_array(r.slug) AS leagues_history_json, r.selected AS selection
   FROM studio_league_rows r JOIN player_ratings p ON lower(p.username)=r.handle
   JOIN studio_league_rows l ON l.slug=r.slug AND l.selected='ALL' AND l.handle=r.handle;
CREATE TRIGGER IF NOT EXISTS vod_revoke_job
        AFTER UPDATE OF status ON vod_processing_queue
        WHEN old.status='PROCESSING' AND new.status!='PROCESSING'
        BEGIN DELETE FROM vod_job_leases WHERE match_id=old.match_id; END;
CREATE TRIGGER IF NOT EXISTS vod_remove_job
        AFTER DELETE ON vod_processing_queue
        BEGIN DELETE FROM vod_job_leases WHERE match_id=old.match_id; END;
CREATE TRIGGER IF NOT EXISTS vod_finish_usage AFTER DELETE ON vod_job_leases
        BEGIN
        UPDATE vod_dispatch_usage SET finished=datetime('now'),seconds=max(.1,86400*(
          min(julianday('now'),coalesce(julianday(old.expires_utc,'-45 minutes','+1 second'),julianday('now')))
          -julianday(started))) WHERE token=old.token AND finished IS NULL;
        END;
CREATE TRIGGER IF NOT EXISTS vod_worker_release AFTER DELETE ON vod_job_leases
        BEGIN DELETE FROM vod_worker_owners WHERE match_id=old.match_id AND token=old.token; END;
CREATE TRIGGER IF NOT EXISTS video_accept_insert BEFORE INSERT ON video_active
    WHEN NOT EXISTS(SELECT 1 FROM match_video_runs r WHERE r.match_id=NEW.match_id
                    AND r.revision_sha=NEW.revision_sha AND r.status='PUBLISHED')
    BEGIN SELECT RAISE(ABORT,'Video gate did not pass'); END;
CREATE TRIGGER IF NOT EXISTS video_accept_update BEFORE UPDATE ON video_active
    WHEN NOT EXISTS(SELECT 1 FROM match_video_runs r WHERE r.match_id=NEW.match_id
                    AND r.revision_sha=NEW.revision_sha AND r.status='PUBLISHED')
    BEGIN SELECT RAISE(ABORT,'Video gate did not pass'); END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_matches_INSERT AFTER INSERT ON player_matches
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT NEW.match_id
                        WHERE NEW.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=NEW.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_matches_DELETE AFTER DELETE ON player_matches
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT OLD.match_id
                        WHERE OLD.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=OLD.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_matches_UPDATE AFTER UPDATE ON player_matches WHEN OLD.match_id IS NOT NEW.match_id OR OLD.vpg_user_id IS NOT NEW.vpg_user_id OR OLD.username IS NOT NEW.username OR OLD.season IS NOT NEW.season OR OLD.league_slug IS NOT NEW.league_slug OR OLD.team_name IS NOT NEW.team_name OR OLD.team_slug IS NOT NEW.team_slug OR OLD.position_idx IS NOT NEW.position_idx OR OLD.team_formation IS NOT NEW.team_formation OR OLD.position IS NOT NEW.position OR OLD.position_group IS NOT NEW.position_group OR OLD.match_rating IS NOT NEW.match_rating OR OLD.passes_made IS NOT NEW.passes_made OR OLD.tackles_made IS NOT NEW.tackles_made OR OLD.shots IS NOT NEW.shots OR OLD.goals IS NOT NEW.goals OR OLD.assists IS NOT NEW.assists OR OLD.saves IS NOT NEW.saves OR OLD.clean_sheet IS NOT NEW.clean_sheet OR OLD.red_card IS NOT NEW.red_card OR OLD.team_gf IS NOT NEW.team_gf OR OLD.team_ga IS NOT NEW.team_ga OR OLD.is_forfeit IS NOT NEW.is_forfeit OR OLD.match_date IS NOT NEW.match_date
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT OLD.match_id
                        WHERE OLD.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=OLD.match_id); INSERT INTO studio_changed_fixtures(mid) SELECT NEW.match_id
                        WHERE NEW.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=NEW.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_fixtures_INSERT AFTER INSERT ON fixtures
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT NEW.match_id
                        WHERE NEW.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=NEW.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_fixtures_DELETE AFTER DELETE ON fixtures
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT OLD.match_id
                        WHERE OLD.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=OLD.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_fixtures_UPDATE AFTER UPDATE ON fixtures WHEN OLD.match_id IS NOT NEW.match_id OR OLD.season IS NOT NEW.season OR OLD.league_slug IS NOT NEW.league_slug OR OLD.kickoff_utc IS NOT NEW.kickoff_utc OR OLD.status IS NOT NEW.status OR OLD.home_team IS NOT NEW.home_team OR OLD.home_slug IS NOT NEW.home_slug OR OLD.away_team IS NOT NEW.away_team OR OLD.away_slug IS NOT NEW.away_slug OR OLD.home_score IS NOT NEW.home_score OR OLD.away_score IS NOT NEW.away_score OR OLD.is_forfeit IS NOT NEW.is_forfeit
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT OLD.match_id
                        WHERE OLD.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=OLD.match_id); INSERT INTO studio_changed_fixtures(mid) SELECT NEW.match_id
                        WHERE NEW.match_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=NEW.match_id);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_meta_INSERT AFTER INSERT ON player_meta
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_meta_DELETE AFTER DELETE ON player_meta
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_player_meta_UPDATE AFTER UPDATE ON player_meta WHEN OLD.username IS NOT NEW.username OR OLD.vpg_user_id IS NOT NEW.vpg_user_id OR OLD.nationality IS NOT NEW.nationality OR OLD.declared_pos IS NOT NEW.declared_pos OR OLD.active_club IS NOT NEW.active_club OR OLD.active_club_slug IS NOT NEW.active_club_slug
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_leagues_INSERT AFTER INSERT ON leagues
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT -1
                        WHERE -1 IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=-1);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_leagues_DELETE AFTER DELETE ON leagues
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT -1
                        WHERE -1 IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=-1);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_leagues_UPDATE AFTER UPDATE ON leagues WHEN OLD.season IS NOT NEW.season OR OLD.league_slug IS NOT NEW.league_slug
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev'; INSERT INTO studio_changed_fixtures(mid) SELECT -1
                        WHERE -1 IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=-1); INSERT INTO studio_changed_fixtures(mid) SELECT -1
                        WHERE -1 IS NOT NULL AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=-1);  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_clubs_INSERT AFTER INSERT ON clubs
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_clubs_DELETE AFTER DELETE ON clubs
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_clubs_UPDATE AFTER UPDATE ON clubs WHEN OLD.team_slug IS NOT NEW.team_slug OR OLD.team_name IS NOT NEW.team_name OR OLD.current_league_slug IS NOT NEW.current_league_slug
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_league_tables_INSERT AFTER INSERT ON league_tables
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_league_tables_DELETE AFTER DELETE ON league_tables
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_league_tables_UPDATE AFTER UPDATE ON league_tables WHEN OLD.season IS NOT NEW.season OR OLD.league_slug IS NOT NEW.league_slug OR OLD.team_name IS NOT NEW.team_name OR OLD.team_slug IS NOT NEW.team_slug OR OLD.played IS NOT NEW.played
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_vpg_leaderboards_INSERT AFTER INSERT ON vpg_leaderboards
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_vpg_leaderboards_DELETE AFTER DELETE ON vpg_leaderboards
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_vpg_leaderboards_UPDATE AFTER UPDATE ON vpg_leaderboards WHEN OLD.season IS NOT NEW.season OR OLD.league_slug IS NOT NEW.league_slug OR OLD.category IS NOT NEW.category OR OLD.username IS NOT NEW.username OR OLD.nationality IS NOT NEW.nationality OR OLD.team_name IS NOT NEW.team_name OR OLD.team_slug IS NOT NEW.team_slug OR OLD.position_group IS NOT NEW.position_group OR OLD.rank_pos IS NOT NEW.rank_pos OR OLD.points IS NOT NEW.points OR OLD.matches_played IS NOT NEW.matches_played OR OLD.avg_rating IS NOT NEW.avg_rating OR OLD.goals IS NOT NEW.goals OR OLD.assists IS NOT NEW.assists OR OLD.tackles_made IS NOT NEW.tackles_made OR OLD.passes_made IS NOT NEW.passes_made OR OLD.saves IS NOT NEW.saves OR OLD.clean_sheet IS NOT NEW.clean_sheet OR OLD.red_card IS NOT NEW.red_card
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_rows_INSERT AFTER INSERT ON studio_board_rows
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_rows_DELETE AFTER DELETE ON studio_board_rows
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_rows_UPDATE AFTER UPDATE ON studio_board_rows WHEN OLD.league_slug IS NOT NEW.league_slug OR OLD.season IS NOT NEW.season OR OLD.category IS NOT NEW.category OR OLD.rank_pos IS NOT NEW.rank_pos OR OLD.username IS NOT NEW.username OR OLD.team_slug IS NOT NEW.team_slug OR OLD.team_name IS NOT NEW.team_name OR OLD.nationality IS NOT NEW.nationality OR OLD.matches_played IS NOT NEW.matches_played OR OLD.points IS NOT NEW.points OR OLD.rating_sum IS NOT NEW.rating_sum OR OLD.metrics IS NOT NEW.metrics
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_snapshots_INSERT AFTER INSERT ON studio_board_snapshots
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_snapshots_DELETE AFTER DELETE ON studio_board_snapshots
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_board_snapshots_UPDATE AFTER UPDATE ON studio_board_snapshots WHEN OLD.league_slug IS NOT NEW.league_slug OR OLD.season IS NOT NEW.season OR OLD.category IS NOT NEW.category
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_aliases_INSERT AFTER INSERT ON studio_aliases
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_aliases_DELETE AFTER DELETE ON studio_aliases
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
CREATE TRIGGER IF NOT EXISTS studio_dirty_studio_aliases_UPDATE AFTER UPDATE ON studio_aliases WHEN OLD.handle IS NOT NEW.handle OR OLD.vpg_user_id IS NOT NEW.vpg_user_id
                BEGIN UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP
                    WHERE key='vpg_rev';  END;
