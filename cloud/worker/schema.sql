-- VPGScout Master Cloud DB Schema (Cloudflare D1 / SQLite)
-- STRICTLY PUBLIC OFFICIAL VPG MATCH & SCOUTING DATA ONLY.
-- Zero private user data (no shortlists, contracts, notes, local paths, or credentials).

CREATE TABLE IF NOT EXISTS verified_vpg_fixtures (
    match_id INTEGER PRIMARY KEY,
    home_team_id INTEGER NOT NULL,
    away_team_id INTEGER NOT NULL,
    home_score INTEGER NOT NULL,
    away_score INTEGER NOT NULL,
    is_complete INTEGER NOT NULL DEFAULT 1,
    is_forfeit INTEGER NOT NULL DEFAULT 0,
    participant_ids_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS master_matches (
    match_id INTEGER PRIMARY KEY,
    sync_seq INTEGER NOT NULL UNIQUE,
    engine_version TEXT NOT NULL,
    quality_score REAL NOT NULL,
    home_team_id INTEGER NOT NULL,
    away_team_id INTEGER NOT NULL,
    home_score INTEGER NOT NULL,
    away_score INTEGER NOT NULL,
    video_url TEXT,
    live_ticks INTEGER NOT NULL DEFAULT 0,
    clean_ratio REAL NOT NULL DEFAULT 0.0,
    attribution_ratio REAL NOT NULL DEFAULT 0.0,
    ea_verified INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL,
    contributor_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_master_matches_seq ON master_matches(sync_seq);

CREATE TABLE IF NOT EXISTS master_sync_counter (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    last_seq INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO master_sync_counter (id, last_seq) VALUES (1, 0);

CREATE TABLE IF NOT EXISTS master_player_aliases (
    vpg_user_id INTEGER NOT NULL,
    alias_text TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'ea_proclubs',
    confirmations INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (vpg_user_id, alias_text)
);

CREATE TABLE IF NOT EXISTS rate_limits (
    bucket_key TEXT PRIMARY KEY,
    window_start INTEGER NOT NULL,
    count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS banned_devices (
    hash TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cloud_upload_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    ip_hash TEXT NOT NULL,
    device_hash TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    quality_score REAL NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_match ON cloud_upload_audit(match_id, created_at);
