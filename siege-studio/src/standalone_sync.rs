//! Standalone pure-Rust SQLite bootstrapper + VPG Public API & Cloud Master DB sync.
//! Ensures fresh VPGScoutSetup.exe installs work 100% out of the box with zero Python required.

use crate::db::open_conn;
use rusqlite::params;
use serde_json::{json, Value};
use std::path::Path;
use std::time::Duration;

const VPG_PUBLIC_API: &str = "https://api.virtualprogaming.com/public/";
const CLOUD_MASTER_URL: &str = "https://vpgscout-cloud.taxents.workers.dev";
const UA: &str = concat!("VPGScout/", env!("CARGO_PKG_VERSION"));

const DEFAULT_LEAGUES: &[(&str, &str, &str, i32, f64, &str)] = &[
    ("Esports-Premier-PS5", "EU Esports Premier", "S20", 1, 1.00, "stats_only"),
    ("Elite-Pro", "EU Elite Pro", "S20", 2, 0.94, "stats_only"),
    ("Elite-A", "EU Elite A", "S20", 3, 0.88, "stats_only"),
    ("Elite-B", "EU Elite B", "S20", 3, 0.88, "stats_only"),
    ("Elite-C", "EU Elite C", "S20", 3, 0.88, "stats_only"),
    ("English-Premier-CP", "UK Premier", "S20", 3, 0.88, "stats_only"),
    ("English-Championship-A", "UK Elite", "S20", 4, 0.82, "stats_only"),
    ("Championship-A", "EU Championship A", "S20", 5, 0.76, "full_vod"),
    ("Championship-B", "EU Championship B", "S20", 5, 0.76, "full_vod"),
    ("English-Championship-B", "UK Championship", "S20", 6, 0.72, "full_vod"),
];

const BOARD_CATEGORIES: &[(&str, &str)] = &[
    ("highest_rated", ""),
    ("top_strikers", "ST"),
    ("top_wingers", "WM"),
    ("top_cam", "CAM"),
    ("top_cdm", "CDM"),
    ("top_fb", "FB"),
    ("top_cb", "CB"),
    ("top_gk", "GK"),
];

/// Idempotently initialize a fresh SQLite database and seed default tracked VPG leagues.
/// Safe on existing databases (`CREATE TABLE IF NOT EXISTS` + `INSERT OR IGNORE`).
pub fn ensure_db_initialized(db_path: &Path) -> Result<(), String> {
    if let Some(parent) = db_path.parent() {
        std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let conn = open_conn(db_path).map_err(|e| e.to_string())?;
    // Full structural parity with a migrated library (structure only, never data).
    conn.execute_batch(include_str!("schema_template.sql"))
        .map_err(|e| format!("schema template: {e}"))?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS studio_data_version(
            key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
        INSERT OR IGNORE INTO studio_data_version VALUES('vpg_rev',0,CURRENT_TIMESTAMP);
        INSERT OR IGNORE INTO studio_data_version VALUES('cloud_sync_seq',0,CURRENT_TIMESTAMP);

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
            hydrated_utc TEXT,
            image_id TEXT DEFAULT '',
            medals_json TEXT DEFAULT ''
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
            last_synced_utc TEXT,
            logo_id TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS shortlists (
            username TEXT PRIMARY KEY,
            status TEXT DEFAULT 'Priority',
            target_role TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            added_utc TEXT
        );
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
        CREATE TABLE IF NOT EXISTS studio_board_snapshots(
            league_slug TEXT, season TEXT, category TEXT, observed TEXT NOT NULL,
            size INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS studio_board_rows(
            league_slug TEXT, season TEXT, category TEXT, rank_pos INTEGER,
            username TEXT NOT NULL, team_slug TEXT NOT NULL, team_name TEXT NOT NULL,
            nationality TEXT NOT NULL, matches_played INTEGER NOT NULL,
            points REAL NOT NULL, rating_sum REAL, metrics TEXT NOT NULL,
            PRIMARY KEY(league_slug,season,category,rank_pos)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS studio_board_handle
            ON studio_board_rows(lower(username),season,league_slug);
        CREATE TABLE IF NOT EXISTS studio_board_coverage(
            league_slug TEXT, season TEXT, category TEXT, expected INTEGER NOT NULL,
            observed INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS studio_board_attempts(
            league_slug TEXT, season TEXT, category TEXT, started TEXT NOT NULL,
            retry_after TEXT NOT NULL, problem TEXT NOT NULL,
            PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS match_windows(
            match_id INTEGER, vod_id TEXT, start_s INTEGER NOT NULL, end_s INTEGER NOT NULL,
            home_tag TEXT, away_tag TEXT, score TEXT, evidence TEXT, PRIMARY KEY(match_id,vod_id));
        CREATE TABLE IF NOT EXISTS vod_processing_queue (
            match_id INTEGER PRIMARY KEY,
            league_slug TEXT DEFAULT '',
            season TEXT DEFAULT 'S20',
            home_team TEXT DEFAULT '',
            away_team TEXT DEFAULT '',
            score TEXT DEFAULT '',
            status TEXT DEFAULT 'PENDING',
            priority INTEGER DEFAULT 0,
            detail TEXT DEFAULT '',
            run_id TEXT DEFAULT '',
            updated_utc TEXT
        );
        CREATE TABLE IF NOT EXISTS cloud_master_matches(
            match_id INTEGER PRIMARY KEY,
            sync_seq INTEGER NOT NULL,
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
            updated_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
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
            PRIMARY KEY(ea_match_id, ea_handle)
        );
        CREATE TABLE IF NOT EXISTS player_avatar_aliases(
            alias_key TEXT NOT NULL,
            vpg_user_id INTEGER NOT NULL CHECK(vpg_user_id>0),
            club_slug TEXT NOT NULL DEFAULT '',
            season TEXT NOT NULL DEFAULT '',
            proof_type TEXT NOT NULL DEFAULT 'vpg_stat_reconciled',
            proof_match_id INTEGER NOT NULL DEFAULT 0,
            confidence REAL NOT NULL DEFAULT 0.9,
            user_confirmed INTEGER NOT NULL DEFAULT 0,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(alias_key,vpg_user_id,club_slug,season)
        );",
    )
    .map_err(|e| e.to_string())?;

    for (slug, name, season, rank, weight, mode) in DEFAULT_LEAGUES {
        let _ = conn.execute(
            "INSERT OR IGNORE INTO leagues (league_slug, name, season, tier_rank, tier_weight, sync_mode)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
            params![slug, name, season, rank, weight, mode],
        );
    }
    Ok(())
}

fn j_str(v: &Value, keys: &[&str]) -> String {
    for k in keys {
        if let Some(s) = v.get(*k).and_then(Value::as_str) {
            let t = s.trim();
            if !t.is_empty() {
                return t.to_string();
            }
        }
    }
    String::new()
}

fn j_i64(v: &Value, keys: &[&str]) -> i64 {
    for k in keys {
        if let Some(n) = v.get(*k) {
            if let Some(i) = n.as_i64() {
                return i;
            }
            if let Some(f) = n.as_f64() {
                return f.round() as i64;
            }
            if let Some(s) = n.as_str().and_then(|s| s.trim().parse::<f64>().ok()) {
                return s.round() as i64;
            }
        }
    }
    0
}

/// VPG wraps list endpoints as `{"data": [...], "count": N}`; tolerate bare arrays too.
fn rows_of(raw: &Value) -> Option<&Vec<Value>> {
    raw.as_array()
        .or_else(|| raw["data"].as_array())
        .or_else(|| raw["results"].as_array())
}

async fn get_json(client: &reqwest::Client, url: &str) -> Option<Value> {
    let resp = client.get(url).header("Accept", "application/json").send().await.ok()?;
    if !resp.status().is_success() {
        return None;
    }
    resp.json::<Value>().await.ok()
}

const BOARD_METRICS: &[&str] = &[
    "goals", "assists", "tackles_made", "passes_made", "interceptions", "saves",
    "clean_sheet", "red_card", "shots", "possession_won", "standing_tackles",
    "sliding_tackles", "yellow_card", "save_success", "pass_accuracy",
    "dribble_success", "tackle_success",
];
const MAX_BOARD_PAGES: usize = 20;

fn j_f64(v: &Value, keys: &[&str]) -> f64 {
    for k in keys {
        if let Some(n) = v.get(*k) {
            if let Some(f) = n.as_f64() {
                return f;
            }
            if let Some(s) = n.as_str().and_then(|s| s.trim().parse::<f64>().ok()) {
                return s;
            }
        }
    }
    0.0
}

/// Pure-Rust sync of tracked VPG leagues (standings, player leaderboards, recent fixtures)
/// plus Cloudflare D1 master DB sync. Zero Python dependency!
pub fn sync_vpg_and_cloud(db_path: &Path) -> Result<Value, String> {
    ensure_db_initialized(db_path)?;
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;

    rt.block_on(async {
        let client = reqwest::Client::builder()
            .user_agent(UA)
            .timeout(Duration::from_secs(18))
            .build()
            .map_err(|e| e.to_string())?;

        let tracked: Vec<(String, String)> = {
            let conn = open_conn(db_path).map_err(|e| e.to_string())?;
            let mut st = conn
                .prepare(
                    "SELECT league_slug, COALESCE(NULLIF(season,''),'S20')
                     FROM leagues WHERE sync_mode IN ('full_vod','stats_only')
                     ORDER BY tier_rank ASC, league_slug ASC",
                )
                .map_err(|e| e.to_string())?;
            let rows = st
                .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
                .map_err(|e| e.to_string())?
                .flatten()
                .collect();
            rows
        };

        let now = chrono::Utc::now().to_rfc3339();
        let mut standings_tables = 0usize;
        let mut board_tables = 0usize;
        let mut fixtures_saved = 0usize;
        let mut errors: Vec<String> = Vec::new();

        for (slug, season) in &tracked {
            let enc = urlencoding::encode(slug);

            // 1. League Standings
            let table_url = format!("{VPG_PUBLIC_API}leagues/{enc}/table/");
            if let Ok(resp) = client.get(&table_url).header("Accept", "application/json").send().await {
                if resp.status().is_success() {
                    if let Ok(raw) = resp.json::<Value>().await {
                        let rows = raw
                            .as_array()
                            .or_else(|| raw["results"].as_array())
                            .or_else(|| raw["table"].as_array());
                        if let Some(arr) = rows {
                            if let Ok(mut conn) = open_conn(db_path) {
                                if let Ok(tx) = conn.transaction() {
                                    for (idx, r) in arr.iter().enumerate() {
                                        let team_obj = r.get("team").unwrap_or(r);
                                        let team_name = j_str(team_obj, &["name", "team_name"]);
                                        let team_slug = {
                                            let s = j_str(team_obj, &["slug", "team_slug"]);
                                            if s.is_empty() { team_name.clone() } else { s }
                                        };
                                        if team_name.is_empty() || team_slug.is_empty() {
                                            continue;
                                        }
                                        let pos = {
                                            let p = j_i64(r, &["position", "rank"]);
                                            if p > 0 { p } else { (idx + 1) as i64 }
                                        };
                                        let abbr = j_str(team_obj, &["abbr", "short_name", "team_abbr"]);
                                        let logo_id = j_str(team_obj, &["logo", "logo_id", "image_id"]);
                                        let played = j_i64(r, &["played", "matches_played", "games"]);
                                        let wins = j_i64(r, &["wins", "won", "w"]);
                                        let draws = j_i64(r, &["draws", "drawn", "d"]);
                                        let losses = j_i64(r, &["losses", "lost", "l"]);
                                        let gf = j_i64(r, &["goals_for", "gf"]);
                                        let ga = j_i64(r, &["goals_against", "ga"]);
                                        let gd = j_i64(r, &["goal_diff", "goal_difference", "gd"]);
                                        let pts = j_i64(r, &["points", "pts"]);

                                        let _ = tx.execute(
                                            "INSERT OR REPLACE INTO league_tables
                                             (league_slug, season, position, team_name, team_slug, team_abbr,
                                              played, wins, draws, losses, goals_for, goals_against, goal_diff, points)
                                             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14)",
                                            params![slug, season, pos, team_name, team_slug, abbr, played, wins, draws, losses, gf, ga, gd, pts],
                                        );
                                        let _ = tx.execute(
                                            "INSERT INTO clubs (team_slug, team_name, team_abbr, current_league_slug, last_synced_utc, logo_id)
                                             VALUES (?1,?2,?3,?4,?5,?6)
                                             ON CONFLICT(team_slug) DO UPDATE SET
                                               team_name=excluded.team_name,
                                               current_league_slug=excluded.current_league_slug,
                                               last_synced_utc=excluded.last_synced_utc,
                                               logo_id=COALESCE(NULLIF(excluded.logo_id,''), clubs.logo_id)",
                                            params![team_slug, team_name, abbr, slug, now, logo_id],
                                        );
                                    }
                                    let _ = tx.execute(
                                        "UPDATE leagues SET last_synced_utc=?1 WHERE league_slug=?2",
                                        params![now, slug],
                                    );
                                    if tx.commit().is_ok() {
                                        standings_tables += 1;
                                    }
                                }
                            }
                        }
                    }
                } else {
                    errors.push(format!("{slug} table HTTP {}", resp.status()));
                }
            }

            // 2. Player leaderboards: paged (30/page), populates Scouting + Rankings.
            for (cat, pos_group) in BOARD_CATEGORIES {
                let mut entries: Vec<Value> = Vec::new();
                let mut expected = 0usize;
                for page in 0..MAX_BOARD_PAGES {
                    let url = format!(
                        "{VPG_PUBLIC_API}leagues/{enc}/leaderboard/?leaderboard={cat}&limit=30&offset={}",
                        page * 30
                    );
                    let Some(raw) = get_json(&client, &url).await else { break };
                    let Some(arr) = rows_of(&raw) else { break };
                    expected = raw["count"].as_u64().unwrap_or(0) as usize;
                    if arr.is_empty() {
                        break;
                    }
                    entries.extend(arr.iter().cloned());
                    if entries.len() >= expected {
                        break;
                    }
                }
                if entries.is_empty() {
                    continue;
                }
                let Ok(mut conn) = open_conn(db_path) else { continue };
                let Ok(tx) = conn.transaction() else { continue };
                let _ = tx.execute(
                    "DELETE FROM studio_board_rows WHERE league_slug=?1 AND season=?2 AND category=?3",
                    params![slug, season, cat],
                );
                let _ = tx.execute(
                    "DELETE FROM vpg_leaderboards WHERE league_slug=?1 AND season=?2 AND category=?3",
                    params![slug, season, cat],
                );
                let mut saved = 0i64;
                let mut seen = std::collections::HashSet::new();
                for entry in &entries {
                    let username = j_str(entry, &["username", "name"]);
                    if username.is_empty() || !seen.insert(username.to_lowercase()) {
                        continue;
                    }
                    saved += 1;
                    let team_name = j_str(entry, &["team_name", "team"]);
                    let team_slug = {
                        let s = j_str(entry, &["team_slug"]);
                        if s.is_empty() { team_name.clone() } else { s }
                    };
                    let nat = j_str(entry, &["user_nationality", "nationality"]).to_uppercase();
                    let gp = j_i64(entry, &["matches_played", "played"]);
                    let points = j_f64(entry, &["points", "score"]);
                    let rating_sum = entry
                        .get("match_rating")
                        .and_then(Value::as_f64)
                        .filter(|t| *t >= 0.0 && *t <= 10.0 * gp as f64 + 0.00001);
                    let avg_rating = match rating_sum {
                        Some(t) if gp > 0 => t / gp as f64,
                        _ => 0.0,
                    };
                    let mut metrics = serde_json::Map::new();
                    for k in BOARD_METRICS {
                        if let Some(n) = entry.get(*k).filter(|n| n.is_number()) {
                            metrics.insert((*k).to_string(), n.clone());
                        }
                    }
                    let _ = tx.execute(
                        "INSERT OR REPLACE INTO studio_board_rows
                         (league_slug, season, category, rank_pos, username, team_slug, team_name,
                          nationality, matches_played, points, rating_sum, metrics)
                         VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12)",
                        params![slug, season, cat, saved, username, team_slug, team_name, nat, gp,
                                points, rating_sum, Value::Object(metrics).to_string()],
                    );
                    let _ = tx.execute(
                        "INSERT OR REPLACE INTO vpg_leaderboards
                         (league_slug, season, category, rank_pos, username, nationality,
                          team_name, team_slug, position_group, points, matches_played, avg_rating,
                          goals, assists, tackles_made, passes_made, interceptions, saves,
                          clean_sheet, red_card, updated_utc)
                         VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21)",
                        params![slug, season, cat, saved, username, nat, team_name, team_slug,
                                pos_group, points, gp, avg_rating,
                                j_i64(entry, &["goals"]), j_i64(entry, &["assists"]),
                                j_i64(entry, &["tackles_made"]), j_i64(entry, &["passes_made"]),
                                j_i64(entry, &["interceptions"]), j_i64(entry, &["saves"]),
                                j_i64(entry, &["clean_sheet"]), j_i64(entry, &["red_card"]), now],
                    );
                    let avatar = j_str(entry, &["user_avatar"]);
                    let _ = tx.execute(
                        "INSERT INTO player_meta (username, nationality, declared_pos, active_club,
                                                  active_club_slug, image_id, hydrated_utc)
                         VALUES (?1,?2,?3,?4,?5,?6,?7)
                         ON CONFLICT(username) DO UPDATE SET
                           nationality=COALESCE(NULLIF(excluded.nationality,''), player_meta.nationality),
                           declared_pos=COALESCE(NULLIF(excluded.declared_pos,''), player_meta.declared_pos),
                           active_club=COALESCE(NULLIF(excluded.active_club,''), player_meta.active_club),
                           active_club_slug=COALESCE(NULLIF(excluded.active_club_slug,''), player_meta.active_club_slug),
                           image_id=COALESCE(NULLIF(excluded.image_id,''), player_meta.image_id)",
                        params![username, nat, pos_group, team_name, team_slug, avatar, now],
                    );
                }
                let _ = tx.execute(
                    "INSERT OR REPLACE INTO studio_board_snapshots (league_slug, season, category, observed, size)
                     VALUES (?1,?2,?3,?4,?5)",
                    params![slug, season, cat, now, saved],
                );
                let _ = tx.execute(
                    "INSERT OR REPLACE INTO studio_board_coverage (league_slug, season, category, expected, observed)
                     VALUES (?1,?2,?3,?4,?5)",
                    params![slug, season, cat, expected as i64, saved],
                );
                if tx.commit().is_ok() {
                    board_tables += 1;
                }
            }

            // 3. Completed fixtures (VPG shape: id, datetime, home_name/away_name, scores).
            let fix_url = format!("{VPG_PUBLIC_API}leagues/{enc}/matches/?status=complete&limit=30&offset=0");
            if let Some(raw) = get_json(&client, &fix_url).await {
                if let Some(arr) = rows_of(&raw) {
                    if let Ok(mut conn) = open_conn(db_path) {
                        if let Ok(tx) = conn.transaction() {
                            for m in arr {
                                let mid = j_i64(m, &["id", "match_id"]);
                                let home = j_str(m, &["home_name", "home_team"]);
                                let away = j_str(m, &["away_name", "away_team"]);
                                if mid <= 0 || home.is_empty() || away.is_empty() {
                                    continue;
                                }
                                let slug_of = |name: &str| -> String {
                                    tx.query_row(
                                        "SELECT team_slug FROM league_tables WHERE league_slug=?1 AND season=?2
                                         AND lower(team_name)=lower(?3) LIMIT 1",
                                        params![slug, season, name],
                                        |r| r.get::<_, String>(0),
                                    )
                                    .unwrap_or_else(|_| name.to_string())
                                };
                                let (hs, as_) = (slug_of(&home), slug_of(&away));
                                let _ = tx.execute(
                                    "INSERT INTO fixtures (match_id, league_slug, season, matchday, kickoff_utc, status,
                                        home_team, home_slug, away_team, away_slug, home_score, away_score)
                                     VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12)
                                     ON CONFLICT(match_id) DO UPDATE SET
                                       status=excluded.status, home_score=excluded.home_score,
                                       away_score=excluded.away_score, kickoff_utc=excluded.kickoff_utc",
                                    params![mid, slug, season, j_i64(m, &["match_day"]),
                                            j_str(m, &["datetime", "kickoff_utc"]),
                                            j_str(m, &["status"]), home, hs, away, as_,
                                            j_i64(m, &["home_score"]), j_i64(m, &["away_score"])],
                                );
                                fixtures_saved += 1;
                            }
                            let _ = tx.commit();
                        }
                    }
                }
            }
        }

        // 4. Sync verified matches from VPGScout Cloud Master DB (Cloudflare D1)
        let mut cloud_applied = 0usize;
        let since_seq: i64 = open_conn(db_path)
            .ok()
            .and_then(|c| {
                c.query_row(
                    "SELECT val FROM studio_data_version WHERE key='cloud_sync_seq'",
                    [],
                    |r| r.get(0),
                )
                .ok()
            })
            .unwrap_or(0);
        let cloud_url = format!("{CLOUD_MASTER_URL}/v1/sync?since_seq={since_seq}&limit=100");
        if let Ok(resp) = client.get(&cloud_url).header("Accept", "application/json").send().await {
            if resp.status().is_success() {
                if let Ok(raw) = resp.json::<Value>().await {
                    if let Some(arr) = raw["matches"].as_array() {
                        if let Ok(mut conn) = open_conn(db_path) {
                            if let Ok(tx) = conn.transaction() {
                                let mut max_seq = since_seq;
                                for item in arr {
                                    let mid = j_i64(item, &["match_id"]);
                                    let seq = j_i64(item, &["sync_seq"]);
                                    if seq > max_seq {
                                        max_seq = seq;
                                    }
                                    let ver = j_str(item, &["engine_version"]);
                                    let qual = j_f64(item, &["quality_score"]);
                                    let p = item.get("payload").unwrap_or(&Value::Null);
                                    if mid <= 0 || ver.is_empty() || !p.is_object() {
                                        continue;
                                    }
                                    let _ = tx.execute(
                                        "INSERT OR REPLACE INTO cloud_master_matches
                                         (match_id, sync_seq, engine_version, quality_score,
                                          home_team_id, away_team_id, home_score, away_score,
                                          video_url, live_ticks, clean_ratio, attribution_ratio,
                                          ea_verified, payload_json, updated_utc)
                                         VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,CURRENT_TIMESTAMP)",
                                        params![
                                            mid,
                                            seq,
                                            ver,
                                            qual,
                                            j_i64(p, &["home_team_id"]),
                                            j_i64(p, &["away_team_id"]),
                                            j_i64(p, &["home_score"]),
                                            j_i64(p, &["away_score"]),
                                            p.get("video_url").and_then(Value::as_str),
                                            j_i64(p, &["live_ticks"]),
                                            j_f64(p, &["clean_ratio"]),
                                            j_f64(p, &["attribution_ratio"]),
                                            if p.get("ea_verified").and_then(Value::as_bool).unwrap_or(false) { 1 } else { 0 },
                                            p.to_string(),
                                        ],
                                    );
                                    cloud_applied += 1;
                                }
                                if max_seq > since_seq {
                                    let _ = tx.execute(
                                        "UPDATE studio_data_version SET val=?1, updated_utc=CURRENT_TIMESTAMP WHERE key='cloud_sync_seq'",
                                        params![max_seq],
                                    );
                                }
                                let _ = tx.commit();
                            }
                        }
                    }
                }
            }
        }

        if let Ok(conn) = open_conn(db_path) {
            let _ = conn.execute(
                "UPDATE studio_data_version SET val=val+1, updated_utc=CURRENT_TIMESTAMP WHERE key='vpg_rev'",
                [],
            );
        }

        Ok(json!({
            "standings": { "tables": standings_tables, "errors": errors },
            "lineups": fixtures_saved,
            "boards": { "tables": board_tables },
            "cloud_applied": cloud_applied,
            "errors": []
        }))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fresh_db_bootstraps_and_seeds_leagues() {
        let dir = std::env::temp_dir().join(format!("vpgscout-bootstrap-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let db = dir.join("data").join("vpg_intelligence.sqlite");
        ensure_db_initialized(&db).unwrap();
        let conn = open_conn(&db).unwrap();
        let leagues: i64 = conn
            .query_row("SELECT COUNT(*) FROM leagues", [], |r| r.get(0))
            .unwrap();
        assert_eq!(leagues, DEFAULT_LEAGUES.len() as i64);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
