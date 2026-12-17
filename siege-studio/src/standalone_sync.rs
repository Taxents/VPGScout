//! Standalone pure-Rust SQLite bootstrapper + VPG Public API & Cloud Master DB sync.
//! Ensures fresh VPGScoutSetup.exe installs work 100% out of the box with zero Python required.

use crate::db::{norm_pos_group, open_conn};
use rusqlite::{params, OptionalExtension};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::sync::Semaphore;
use tokio::task::JoinSet;

const VPG_PUBLIC_API: &str = "https://api.virtualprogaming.com/public/";
const CLOUD_MASTER_URL: &str = "https://vpgscout-cloud.taxents.workers.dev";
const UA: &str = concat!("VPGScout/", env!("CARGO_PKG_VERSION"));

const HTTP_CONCURRENCY: usize = 32;
const BOARD_FRESH_HOURS: i64 = 24;
const STANDINGS_FRESH_HOURS: i64 = 2;
const FIXTURE_FRESH_HOURS: i64 = 24;
const LINEUP_FULL_SYNC_BATCH: usize = 600;
const LINEUP_BACKGROUND_BATCH: usize = 150;
const SYNC_REQUEST_BUDGET: usize = 8000;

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
    ("top_scorer", ""),
    ("top_assist", ""),
    ("top_gk", "GK"),
    ("top_cb", "CB"),
    ("top_fb", "FB"),
    ("top_cdm", "CDM"),
    ("top_cam", "CAM"),
    ("top_wingers", "WM"),
    ("top_strikers", "ST"),
];

const BOARD_METRICS: &[&str] = &[
    "goals", "assists", "tackles_made", "passes_made", "interceptions", "saves",
    "clean_sheet", "red_card", "shots", "possession_won", "standing_tackles",
    "sliding_tackles", "yellow_card", "save_success", "pass_accuracy",
    "dribble_success", "tackle_success",
];

const LINEUP_STATS: &[&str] = &[
    "goals", "assists", "shots", "passes_made", "tackles_made", "interceptions",
    "possession_won", "saves", "clean_sheet", "red_card",
];

fn now_iso() -> String {
    chrono::Utc::now().to_rfc3339()
}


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
        );
        CREATE TABLE IF NOT EXISTS studio_fixture_sync(
            slug TEXT,season TEXT,status TEXT,total INTEGER,head TEXT,checked TEXT,
            PRIMARY KEY(slug,season,status));
        CREATE TABLE IF NOT EXISTS studio_standings_sync(
            slug TEXT, season TEXT, checked TEXT, PRIMARY KEY(slug, season)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS lineup_checks(
            match_id INTEGER PRIMARY KEY, checked_utc TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS lineup_health(
            match_id INTEGER PRIMARY KEY, state TEXT NOT NULL, home_rows INTEGER,away_rows INTEGER,
            checked_utc TEXT NOT NULL, detail TEXT NOT NULL);",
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
    j_opt_i64(v, keys).unwrap_or(0)
}

fn j_opt_i64(v: &Value, keys: &[&str]) -> Option<i64> {
    for k in keys {
        if let Some(n) = v.get(*k) {
            if n.is_null() {
                continue;
            }
            if let Some(i) = n.as_i64() {
                return Some(i);
            }
            if let Some(f) = n.as_f64() {
                return Some(f.round() as i64);
            }
            if let Some(s) = n.as_str().and_then(|s| s.trim().parse::<f64>().ok()) {
                return Some(s.round() as i64);
            }
        }
    }
    None
}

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

/// VPG wraps list endpoints as `{"data": [...], "count": N}`; tolerate bare arrays too.
fn rows_of(raw: &Value) -> Option<&Vec<Value>> {
    raw.as_array()
        .or_else(|| raw["data"].as_array())
        .or_else(|| raw["results"].as_array())
}

fn canonical_name(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()
}

fn clean_text(s: &str) -> String {
    s.trim().chars().filter(|c| !c.is_control()).take(220).collect()
}

#[derive(Clone)]
struct Fetcher {
    client: reqwest::Client,
    sem: Arc<Semaphore>,
    cooldown: Arc<Mutex<Option<Instant>>>,
    requests: Arc<AtomicUsize>,
    failures: Arc<AtomicUsize>,
    max_requests: usize,
}

impl Fetcher {
    async fn wait_cooldown(&self) {
        loop {
            let until = *self.cooldown.lock().unwrap();
            match until {
                Some(t) if t > Instant::now() => {
                    tokio::time::sleep(t - Instant::now()).await;
                }
                _ => break,
            }
        }
    }

    fn note_failure(&self) {
        let n = self.failures.fetch_add(1, Ordering::Relaxed) + 1;
        if n >= 8 {
            let until = Instant::now() + Duration::from_secs(30);
            let mut cd = self.cooldown.lock().unwrap();
            if cd.map_or(true, |t| t < until) {
                *cd = Some(until);
            }
        }
    }

    async fn get_json(&self, url: &str) -> Option<Value> {
        if self
            .requests
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
                if n < self.max_requests { Some(n + 1) } else { None }
            })
            .is_err()
        {
            return None;
        }
        for attempt in 0..3u64 {
            self.wait_cooldown().await;
            let permit = self.sem.acquire().await.ok()?;
            let response = self
                .client
                .get(url)
                .header("Accept", "application/json")
                .send()
                .await;
            drop(permit);
            match response {
                Ok(resp) if resp.status().is_success() => {
                    match resp.json::<Value>().await {
                        Ok(value) => {
                            self.failures.store(0, Ordering::Relaxed);
                            return Some(value);
                        }
                        Err(_) => self.note_failure(),
                    }
                }
                Ok(resp) if matches!(resp.status().as_u16(), 429 | 503) => {
                    let retry = resp
                        .headers()
                        .get("retry-after")
                        .and_then(|v| v.to_str().ok())
                        .and_then(|s| s.trim().parse::<u64>().ok())
                        .map(Duration::from_secs)
                        .unwrap_or_else(|| Duration::from_millis(500 * (attempt + 1)));
                    let until = Instant::now() + retry;
                    let mut cd = self.cooldown.lock().unwrap();
                    if cd.map_or(true, |t| t < until) {
                        *cd = Some(until);
                    }
                }
                _ => {
                    self.note_failure();
                    if attempt < 2 {
                        tokio::time::sleep(Duration::from_millis(250 * (attempt + 1))).await;
                    }
                }
            }
        }
        None
    }
}

fn make_fetcher() -> Result<Fetcher, String> {
    let client = reqwest::Client::builder()
        .user_agent(UA)
        .timeout(Duration::from_secs(18))
        .pool_max_idle_per_host(HTTP_CONCURRENCY)
        .build()
        .map_err(|e| e.to_string())?;
    let max_requests = std::env::var("VPG_SYNC_MAX_REQUESTS")
        .ok()
        .and_then(|v| v.parse::<usize>().ok())
        .filter(|n| *n >= 200)
        .unwrap_or(SYNC_REQUEST_BUDGET);
    Ok(Fetcher {
        client,
        sem: Arc::new(Semaphore::new(HTTP_CONCURRENCY)),
        cooldown: Arc::new(Mutex::new(None)),
        requests: Arc::new(AtomicUsize::new(0)),
        failures: Arc::new(AtomicUsize::new(0)),
        max_requests,
    })
}

fn apply_standings(db_path: &Path, slug: &str, season: &str, raw: &Value, now: &str) -> Result<usize, String> {
    let rows = rows_of(raw).ok_or_else(|| "Missing standings table".to_string())?;
    if rows.len() < 2 {
        return Err("Incomplete standings table".into());
    }
    struct Row {
        position: i64,
        name: String,
        slug: String,
        abbr: String,
        logo_id: String,
        played: i64,
        wins: i64,
        draws: i64,
        losses: i64,
        gf: i64,
        ga: i64,
        gd: i64,
        points: i64,
    }
    let mut parsed = Vec::with_capacity(rows.len());
    let mut seen = HashSet::new();
    for (idx, item) in rows.iter().enumerate() {
        if !item.is_object() {
            return Err("Invalid standings team".into());
        }
        let team_obj = item.get("team").filter(|t| t.is_object()).unwrap_or(item);
        let name = clean_text(&{
            let n = j_str(team_obj, &["team_name", "name", "club_name"]);
            if n.is_empty() { j_str(item, &["team_name", "name"]) } else { n }
        });
        let slug = clean_text(&{
            let s = j_str(team_obj, &["team_slug", "slug"]);
            if s.is_empty() {
                let s2 = j_str(item, &["team_slug", "slug"]);
                if s2.is_empty() { name.clone() } else { s2 }
            } else {
                s
            }
        });
        if name.is_empty() || slug.is_empty() || !seen.insert(slug.to_lowercase()) {
            return Err("Repeated or unknown standings team".into());
        }
        let played = j_i64(item, &["played", "matches_played", "games"]);
        let wins = j_i64(item, &["wins", "won", "w"]);
        let draws = j_i64(item, &["draws", "drawn", "d"]);
        let losses = j_i64(item, &["losses", "lost", "l"]);
        let gf = j_i64(item, &["score_for", "goals_for", "gf"]);
        let ga = j_i64(item, &["score_against", "goals_against", "ga"]);
        let gd = {
            let v = j_i64(item, &["goal_diff", "goal_difference", "gd"]);
            if v != 0 { v } else { gf - ga }
        };
        let points = j_i64(item, &["points", "pts"]);
        if played < 0 || wins < 0 || draws < 0 || losses < 0 || wins + draws + losses != played {
            return Err("Inconsistent standings counts".into());
        }
        let position = {
            let p = j_i64(item, &["position", "rank"]);
            if p > 0 { p } else { (idx + 1) as i64 }
        };
        let abbr = clean_text(&j_str(team_obj, &["team_abbr", "abbr", "short_name", "team_abbr"]));
        let logo_id = {
            let v = clean_text(&j_str(team_obj, &["team_logo", "logo_id", "logo"]));
            if v.is_empty() { clean_text(&j_str(item, &["team_logo", "logo_id", "logo"])) } else { v }
        };
        parsed.push(Row { position, name, slug, abbr, logo_id, played, wins, draws, losses, gf, ga, gd, points });
    }
    let weight: f64 = open_conn(db_path)
        .ok()
        .and_then(|c| {
            c.query_row(
                "SELECT COALESCE(tier_weight, 0.75) FROM leagues WHERE league_slug=?1",
                params![slug],
                |r| r.get(0),
            )
            .ok()
        })
        .unwrap_or(0.75);
    let elo = 1150.0 + 550.0 * weight;
    let mut conn = open_conn(db_path).map_err(|e| e.to_string())?;
    let tx = conn.transaction().map_err(|e| e.to_string())?;
    let old: HashSet<String> = {
        let mut st = tx
            .prepare("SELECT team_slug FROM league_tables WHERE league_slug=?1 AND season=?2")
            .map_err(|e| e.to_string())?;
        let items: HashSet<String> = st.query_map(params![slug, season], |r| r.get::<_, String>(0))
            .map_err(|e| e.to_string())?
            .filter_map(Result::ok)
            .collect();
        items
    };
    let new_slugs: HashSet<String> = parsed.iter().map(|r| r.slug.to_lowercase()).collect();
    for old_slug in old.iter().filter(|s| !new_slugs.contains(&s.to_lowercase())) {
        let _ = tx.execute(
            "DELETE FROM league_tables WHERE league_slug=?1 AND season=?2 AND team_slug=?3",
            params![slug, season, old_slug],
        );
    }
    for r in &parsed {
        tx.execute(
            "INSERT INTO league_tables
             (league_slug, season, position, team_name, team_slug, team_abbr,
              played, wins, draws, losses, goals_for, goals_against, goal_diff, points, elo_rating)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15)
             ON CONFLICT(league_slug,season,team_slug) DO UPDATE SET
               team_name=excluded.team_name, team_abbr=excluded.team_abbr,
               position=excluded.position, played=excluded.played, wins=excluded.wins,
               draws=excluded.draws, losses=excluded.losses,
               goals_for=excluded.goals_for, goals_against=excluded.goals_against,
               goal_diff=excluded.goal_diff, points=excluded.points",
            params![slug, season, r.position, r.name, r.slug, r.abbr, r.played, r.wins,
                    r.draws, r.losses, r.gf, r.ga, r.gd, r.points, elo],
        )
        .map_err(|e| e.to_string())?;
        tx.execute(
            "INSERT INTO clubs (team_slug, team_name, team_abbr, current_league_slug, elo_rating, last_synced_utc, logo_id)
             VALUES (?1,?2,?3,?4,?5,?6,?7)
             ON CONFLICT(team_slug) DO UPDATE SET
               team_name=excluded.team_name,
               team_abbr=COALESCE(NULLIF(excluded.team_abbr,''), clubs.team_abbr),
               current_league_slug=COALESCE(NULLIF(clubs.current_league_slug,''), excluded.current_league_slug),
               last_synced_utc=excluded.last_synced_utc,
               logo_id=COALESCE(NULLIF(excluded.logo_id,''), clubs.logo_id)",
            params![r.slug, r.name, r.abbr, slug, elo, now, r.logo_id],
        )
        .map_err(|e| e.to_string())?;
    }
    tx.execute(
        "INSERT OR REPLACE INTO studio_standings_sync (slug, season, checked) VALUES (?1,?2,?3)",
        params![slug, season, now],
    )
    .map_err(|e| e.to_string())?;
    tx.execute(
        "UPDATE leagues SET last_synced_utc=?1 WHERE league_slug=?2",
        params![now, slug],
    )
    .map_err(|e| e.to_string())?;
    tx.commit().map_err(|e| e.to_string())?;
    Ok(parsed.len())
}

struct BoardFetch {
    slug: String,
    season: String,
    category: String,
    pos_group: String,
    entries: Vec<Value>,
    expected: usize,
}

fn board_key(entry: &Value) -> (String, String) {
    let username = clean_text(&j_str(entry, &["username", "name"])).to_lowercase();
    let team = {
        let ts = clean_text(&j_str(entry, &["team_slug"]));
        if ts.is_empty() {
            clean_text(&j_str(entry, &["team_name", "team", "club_name"])).to_lowercase()
        } else {
            ts.to_lowercase()
        }
    };
    (username, team)
}

fn board_points(entry: &Value) -> f64 {
    entry
        .get("points")
        .or_else(|| entry.get("score"))
        .and_then(|v| v.as_f64().or_else(|| v.as_str().and_then(|s| s.trim().parse::<f64>().ok())))
        .unwrap_or(0.0)
}

async fn fetch_board(f: Fetcher, slug: String, season: String, category: String, pos_group: String) -> Result<BoardFetch, (String, String, String, String)> {
    let fail = |msg: String| (slug.clone(), season.clone(), category.clone(), msg);
    let enc = urlencoding::encode(&slug);
    let mut ordered: Vec<u64> = Vec::new();
    let mut seen: HashSet<(String, String)> = HashSet::new();
    let mut groups: HashMap<u64, Vec<Value>> = HashMap::new();
    let mut counts: HashMap<u64, usize> = HashMap::new();
    let mut starts: HashMap<u64, usize> = HashMap::new();
    let mut score_order: Vec<u64> = Vec::new();
    let mut visited: HashSet<usize> = HashSet::new();
    let mut expected: Option<usize> = None;
    let mut offset = 0usize;

    let mut add_initial = |arr: &[Value], ordered: &mut Vec<u64>, seen: &mut HashSet<(String, String)>,
                           groups: &mut HashMap<u64, Vec<Value>>, counts: &mut HashMap<u64, usize>,
                           starts: &mut HashMap<u64, usize>, score_order: &mut Vec<u64>| {
        for entry in arr {
            if !entry.is_object() {
                continue;
            }
            let username = clean_text(&j_str(entry, &["username", "name"]));
            if username.is_empty() {
                continue;
            }
            let pts = board_points(entry);
            let bits = pts.to_bits();
            let pos = ordered.len();
            if !starts.contains_key(&bits) {
                starts.insert(bits, pos);
                score_order.push(bits);
            }
            ordered.push(bits);
            *counts.entry(bits).or_insert(0) += 1;
            let key = board_key(entry);
            if seen.insert(key) {
                groups.entry(bits).or_default().push(entry.clone());
            }
        }
    };

    loop {
        let url = format!(
            "{VPG_PUBLIC_API}leagues/{enc}/leaderboard/?leaderboard={category}&limit=30&offset={offset}"
        );
        let raw = f.get_json(&url).await.ok_or_else(|| fail(format!("Unavailable leaderboard at offset {offset}")))?;
        if !raw.is_object() {
            return Err(fail("Invalid leaderboard response".into()));
        }
        let arr = raw.get("data").and_then(Value::as_array).ok_or_else(|| fail("Unavailable leaderboard".into()))?;
        let count = raw.get("count").and_then(Value::as_u64).ok_or_else(|| fail("Missing leaderboard count".into()))? as usize;
        if count > 100_000 {
            return Err(fail("Leaderboard count out of range".into()));
        }
        match expected {
            None => expected = Some(count),
            Some(c) if c != count => return Err(fail("Leaderboard changed during request".into())),
            _ => {}
        }
        let size = expected.unwrap_or(0);
        if arr.is_empty() {
            if offset < size {
                return Err(fail("Incomplete leaderboard".into()));
            }
            break;
        }
        if offset + arr.len() > size {
            return Err(fail("Incomplete leaderboard".into()));
        }
        if !visited.insert(offset) {
            return Err(fail("Repeated leaderboard page".into()));
        }
        add_initial(arr, &mut ordered, &mut seen, &mut groups, &mut counts, &mut starts, &mut score_order);
        offset += arr.len();
        if offset >= size {
            break;
        }
    }
    let size = expected.unwrap_or(ordered.len());

    // Repair rows hidden by unstable ordering inside a points tie.
    for bits in score_order.clone() {
        let count = *counts.get(&bits).unwrap_or(&0);
        let low = *starts.get(&bits).unwrap_or(&0);
        let have = groups.get(&bits).map_or(0, Vec::len);
        if have >= count {
            continue;
        }
        let mut offsets: Vec<usize> = Vec::new();
        if count <= 30 {
            let raw = low as i64 + (count as i64 - 30) / 2;
            offsets.push(raw.max(0) as usize);
        } else if !(bits == 0.0_f64.to_bits() && count > 100) {
            let mut p = low;
            while p < low + count {
                offsets.push(p);
                p += 23;
            }
        }
        for off in offsets {
            if groups.get(&bits).map_or(0, Vec::len) >= count {
                break;
            }
            let clamped = off.min(size.saturating_sub(30));
            if !visited.insert(clamped) {
                continue;
            }
            let url = format!(
                "{VPG_PUBLIC_API}leagues/{enc}/leaderboard/?leaderboard={category}&limit=30&offset={clamped}"
            );
            let Some(raw) = f.get_json(&url).await else { continue };
            let Some(arr) = raw.get("data").and_then(Value::as_array) else { continue };
            if raw.get("count").and_then(Value::as_u64).map(|n| n as usize) != Some(size) {
                return Err(fail("Leaderboard changed during repair".into()));
            }
            for entry in arr {
                if !entry.is_object() {
                    continue;
                }
                let username = clean_text(&j_str(entry, &["username", "name"]));
                if username.is_empty() {
                    continue;
                }
                let ebits = board_points(entry).to_bits();
                let key = board_key(entry);
                if seen.insert(key) {
                    groups.entry(ebits).or_default().push(entry.clone());
                }
            }
        }
    }
    let mut entries = Vec::new();
    for bits in score_order {
        if let Some(group) = groups.remove(&bits) {
            entries.extend(group);
        }
    }
    Ok(BoardFetch { slug, season, category, pos_group, entries, expected: size })
}

fn apply_board(db_path: &Path, b: &BoardFetch, now: &str) -> Result<usize, String> {
    let mut rows = Vec::new();
    let mut seen = HashSet::new();
    for entry in &b.entries {
        if !entry.is_object() {
            continue;
        }
        let username = clean_text(&j_str(entry, &["username", "name"]));
        if username.is_empty() {
            continue;
        }
        let team_name = clean_text(&j_str(entry, &["team_name", "team", "club_name"]));
        let team_slug = {
            let s = clean_text(&j_str(entry, &["team_slug"]));
            if s.is_empty() { team_name.clone() } else { s }
        };
        let key = (username.to_lowercase(), team_slug.to_lowercase());
        if !seen.insert(key) {
            continue;
        }
        let nat = clean_text(&j_str(entry, &["user_nationality", "nationality"])).to_uppercase();
        let gp = j_i64(entry, &["matches_played", "played"]).max(0);
        let points = j_f64(entry, &["points", "score"]);
        let rating_sum = entry
            .get("match_rating")
            .and_then(|v| v.as_f64().or_else(|| v.as_str().and_then(|s| s.trim().parse::<f64>().ok())))
            .filter(|t| *t >= 0.0 && *t <= 10.0 * gp as f64 + 0.00001);
        let avg_rating = match rating_sum {
            Some(t) if gp > 0 => t / gp as f64,
            _ => 0.0,
        };
        let mut metrics = Map::new();
        for k in BOARD_METRICS {
            if let Some(n) = entry.get(*k).filter(|n| n.is_number()) {
                metrics.insert((*k).to_string(), n.clone());
            }
        }
        let saved = rows.len() as i64 + 1;
        metrics.insert("_rank".into(), json!(saved));
        rows.push((saved, username, nat, team_name, team_slug, gp, points, rating_sum, avg_rating, Value::Object(metrics).to_string()));
    }
    let previous: Option<i64> = open_conn(db_path)
        .ok()
        .and_then(|c| {
            c.query_row(
                "SELECT size FROM studio_board_snapshots WHERE league_slug=?1 AND season=?2 AND category=?3",
                params![b.slug, b.season, b.category],
                |r| r.get(0),
            )
            .ok()
        });
    if rows.is_empty() && previous.unwrap_or(0) > 0 {
        return Err("Empty refresh of a populated table".into());
    }
    if b.expected != rows.len() && previous.unwrap_or(0) > rows.len() as i64 {
        return Err("A less complete refresh cannot replace a larger table".into());
    }
    let mut conn = open_conn(db_path).map_err(|e| e.to_string())?;
    let tx = conn.transaction().map_err(|e| e.to_string())?;
    for table in ["studio_board_rows", "vpg_leaderboards", "studio_board_attempts"] {
        let _ = tx.execute(
            &format!("DELETE FROM {table} WHERE league_slug=?1 AND season=?2 AND category=?3"),
            params![b.slug, b.season, b.category],
        );
    }
    for (saved, username, nat, team_name, team_slug, gp, points, rating_sum, avg_rating, metrics) in &rows {
        tx.execute(
            "INSERT OR REPLACE INTO studio_board_rows
             (league_slug, season, category, rank_pos, username, team_slug, team_name,
              nationality, matches_played, points, rating_sum, metrics)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12)",
            params![b.slug, b.season, b.category, saved, username, team_slug, team_name,
                    nat, gp, points, rating_sum, metrics],
        )
        .map_err(|e| e.to_string())?;
        let m: Value = serde_json::from_str(metrics).unwrap_or(Value::Null);
        tx.execute(
            "INSERT OR REPLACE INTO vpg_leaderboards
             (league_slug, season, category, rank_pos, username, nationality,
              team_name, team_slug, position_group, points, matches_played, avg_rating,
              goals, assists, tackles_made, passes_made, interceptions, saves,
              clean_sheet, red_card, updated_utc)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21)",
            params![b.slug, b.season, b.category, saved, username, nat, team_name, team_slug,
                    b.pos_group, points, gp, avg_rating,
                    j_i64(&m, &["goals"]), j_i64(&m, &["assists"]),
                    j_i64(&m, &["tackles_made"]), j_i64(&m, &["passes_made"]),
                    j_i64(&m, &["interceptions"]), j_i64(&m, &["saves"]),
                    j_i64(&m, &["clean_sheet"]), j_i64(&m, &["red_card"]), now],
        )
        .map_err(|e| e.to_string())?;
        tx.execute(
            "INSERT INTO player_meta (username, nationality, declared_pos, active_club,
                                      active_club_slug, hydrated_utc)
             VALUES (?1,?2,?3,?4,?5,?6)
             ON CONFLICT(username) DO UPDATE SET
               nationality=COALESCE(NULLIF(excluded.nationality,''), player_meta.nationality),
               declared_pos=COALESCE(NULLIF(excluded.declared_pos,''), player_meta.declared_pos),
               active_club=COALESCE(NULLIF(excluded.active_club,''), player_meta.active_club),
               active_club_slug=COALESCE(NULLIF(excluded.active_club_slug,''), player_meta.active_club_slug)",
            params![username, nat, b.pos_group, team_name, team_slug, now],
        )
        .map_err(|e| e.to_string())?;
    }
    tx.execute(
        "INSERT OR REPLACE INTO studio_board_snapshots (league_slug, season, category, observed, size)
         VALUES (?1,?2,?3,?4,?5)",
        params![b.slug, b.season, b.category, now, rows.len() as i64],
    )
    .map_err(|e| e.to_string())?;
    tx.execute(
        "INSERT OR REPLACE INTO studio_board_coverage (league_slug, season, category, expected, observed)
         VALUES (?1,?2,?3,?4,?5)",
        params![b.slug, b.season, b.category, b.expected as i64, rows.len() as i64],
    )
    .map_err(|e| e.to_string())?;
    tx.commit().map_err(|e| e.to_string())?;
    Ok(rows.len())
}

fn record_board_failure(db_path: &Path, slug: &str, season: &str, category: &str, now: &str, problem: &str) {
    if let Ok(conn) = open_conn(db_path) {
        let _ = conn.execute(
            "INSERT OR REPLACE INTO studio_board_attempts
             (league_slug, season, category, started, retry_after, problem) VALUES (?1,?2,?3,?4,?5,?6)",
            params![
                slug,
                season,
                category,
                now,
                (chrono::Utc::now() + chrono::Duration::minutes(30)).to_rfc3339(),
                problem.chars().take(180).collect::<String>()
            ],
        );
    }
}

fn fixture_kickoff(m: &Value) -> String {
    j_str(m, &["datetime", "kickoff", "kickoff_utc"])
}

fn head_marker(batch: &[Value]) -> String {
    let mut rows: Vec<String> = batch
        .iter()
        .map(|m| {
            let admin = m.get("is_forfeit").and_then(Value::as_bool).unwrap_or(false)
                || m.get("forfeit").and_then(Value::as_bool).unwrap_or(false);
            format!(
                "{}|{}|{}|{}|{}|{}|{}|{}",
                j_i64(m, &["id", "match_id"]),
                fixture_kickoff(m),
                j_str(m, &["home_name", "home_team"]),
                j_str(m, &["away_name", "away_team"]),
                j_opt_i64(m, &["home_score"]).unwrap_or(-1),
                j_opt_i64(m, &["away_score"]).unwrap_or(-1),
                j_opt_i64(m, &["match_day"]).unwrap_or(-1),
                admin
            )
        })
        .collect();
    rows.sort();
    rows.join("\n")
}

struct FixtureFetch {
    slug: String,
    season: String,
    status: String,
    rows: Vec<Value>,
    total: Option<i64>,
    head: String,
    full: bool,
}

fn marker_is_fresh(checked: &str) -> bool {
    chrono::DateTime::parse_from_rfc3339(checked)
        .map(|dt| {
            chrono::Utc::now().signed_duration_since(dt.with_timezone(&chrono::Utc))
                < chrono::Duration::hours(FIXTURE_FRESH_HOURS)
        })
        .unwrap_or(false)
}

async fn fetch_fixtures(
    f: Fetcher,
    slug: String,
    season: String,
    status: String,
    stored: Option<(Option<i64>, String, String)>,
    force: bool,
) -> Result<FixtureFetch, (String, String, String, String)> {
    let fail = |msg: String| (slug.clone(), season.clone(), status.clone(), msg);
    let enc = urlencoding::encode(&slug);
    const LIMIT: usize = 30;
    let mut offset = 0usize;
    let mut seen: HashSet<i64> = HashSet::new();
    let mut rows: Vec<Value> = Vec::new();
    let mut expected: Option<i64> = None;
    let mut head = String::new();
    let mut full = true;
    loop {
        let url = format!(
            "{VPG_PUBLIC_API}leagues/{enc}/matches/?status={status}&limit={LIMIT}&offset={offset}"
        );
        let raw = f.get_json(&url).await.ok_or_else(|| fail(format!("VPG unavailable for {slug} at offset {offset}")))?;
        let batch = raw
            .as_array()
            .or_else(|| raw["data"].as_array())
            .or_else(|| raw["results"].as_array())
            .ok_or_else(|| fail(format!("Invalid fixture page for {slug}")))?;
        let total = if raw.is_array() {
            None
        } else {
            raw.get("count").and_then(Value::as_u64).map(|n| n as i64)
        };
        if batch.iter().any(|m| !m.is_object() || j_i64(m, &["id", "match_id"]) <= 0) {
            return Err(fail(format!("Invalid fixture page for {slug}")));
        }
        if offset == 0 {
            expected = total;
            head = head_marker(batch);
        }
        if total != expected || total.is_some_and(|t| offset as i64 + batch.len() as i64 > t) {
            return Err(fail(format!("Fixture list changed while checking {slug}")));
        }
        if batch.is_empty() {
            if let Some(t) = total {
                if seen.len() as i64 != t {
                    return Err(fail(format!("Incomplete fixture list for {slug} ({} / {t})", seen.len())));
                }
            }
            break;
        }
        let last = match total {
            Some(t) => offset as i64 + batch.len() as i64 >= t,
            None => batch.len() < LIMIT,
        };
        let take = if !last && !fixture_kickoff(batch.last().unwrap()).is_empty() {
            let last_kick = fixture_kickoff(batch.last().unwrap());
            let mut boundary = batch.len() - 1;
            while boundary > 0 && fixture_kickoff(&batch[boundary - 1]) == last_kick {
                boundary -= 1;
            }
            if boundary > 0 { boundary } else { batch.len() }
        } else {
            batch.len()
        };
        for m in batch.iter().take(take) {
            let mid = j_i64(m, &["id", "match_id"]);
            if seen.insert(mid) {
                rows.push(m.clone());
            }
        }
        if offset == 0 && !last && !force {
            if let Some((Some(old_total), old_head, old_checked)) = &stored {
                let same_head = *old_total == total.unwrap_or(-1) && *old_head == head;
                if same_head && marker_is_fresh(old_checked) {
                    full = false;
                    break;
                }
            }
        }
        offset += take;
        if last {
            if let Some(t) = expected {
                if seen.len() as i64 != t {
                    return Err(fail(format!("Incomplete fixture list for {slug}")));
                }
            }
            break;
        }
    }
    Ok(FixtureFetch { slug, season, status, rows, total: expected, head, full })
}

fn is_admin_fixture(m: &Value, home: &str, away: &str) -> bool {
    if m.get("is_forfeit").and_then(Value::as_bool).unwrap_or(false)
        || m.get("forfeit").and_then(Value::as_bool).unwrap_or(false)
    {
        return true;
    }
    let hg = j_opt_i64(m, &["home_score"]);
    let ag = j_opt_i64(m, &["away_score"]);
    let default_score = matches!((hg, ag), (Some(3), Some(0)) | (Some(0), Some(3)) | (Some(0), Some(0)) | (None, None));
    let marker = format!("{} {}", home, away).to_lowercase();
    default_score && (marker.contains("fold") || marker.contains("bye"))
}

fn apply_fixtures(
    db_path: &Path,
    fetch: &FixtureFetch,
    clubs: &HashMap<String, String>,
) -> Result<(usize, HashSet<i64>), String> {
    let mut conn = open_conn(db_path).map_err(|e| e.to_string())?;
    let tx = conn.transaction().map_err(|e| e.to_string())?;
    let mut found = HashSet::new();
    let mut saved = 0usize;
    for m in &fetch.rows {
        let mid = j_i64(m, &["id", "match_id"]);
        if mid <= 0 {
            continue;
        }
        let home = clean_text(&j_str(m, &["home_name", "home_team"]));
        let away = clean_text(&j_str(m, &["away_name", "away_team"]));
        let ko = fixture_kickoff(m);
        if home.is_empty() || away.is_empty() || ko.is_empty() {
            continue;
        }
        found.insert(mid);
        if let Ok(Some((existing_league, existing_season))) = tx
            .query_row(
                "SELECT league_slug, season FROM fixtures WHERE match_id=?1",
                params![mid],
                |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)),
            )
            .optional()
        {
            if existing_league != fetch.slug || existing_season != fetch.season {
                continue;
            }
        }
        let home_slug = {
            let provided = clean_text(&j_str(m, &["home_slug", "home_team_slug"]));
            if provided.is_empty() {
                clubs.get(&canonical_name(&home)).cloned().unwrap_or_else(|| home.clone())
            } else {
                provided
            }
        };
        let away_slug = {
            let provided = clean_text(&j_str(m, &["away_slug", "away_team_slug"]));
            if provided.is_empty() {
                clubs.get(&canonical_name(&away)).cloned().unwrap_or_else(|| away.clone())
            } else {
                provided
            }
        };
        let admin = is_admin_fixture(m, &home, &away) as i64;
        let matchday = j_opt_i64(m, &["match_day"]);
        let home_score = j_opt_i64(m, &["home_score"]);
        let away_score = j_opt_i64(m, &["away_score"]);
        tx.execute(
            "INSERT INTO fixtures(match_id,league_slug,season,matchday,kickoff_utc,status,
                home_team,home_slug,away_team,away_slug,home_score,away_score,is_forfeit,data_synced)
             VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,0)
             ON CONFLICT(match_id) DO UPDATE SET
               data_synced=CASE WHEN fixtures.home_score IS NOT excluded.home_score OR
                 fixtures.away_score IS NOT excluded.away_score OR fixtures.status!=excluded.status OR
                 fixtures.home_team!=excluded.home_team OR fixtures.away_team!=excluded.away_team
                 THEN 0 ELSE fixtures.data_synced END,
               status=excluded.status, kickoff_utc=excluded.kickoff_utc,
               matchday=COALESCE(excluded.matchday,fixtures.matchday),
               home_team=excluded.home_team, away_team=excluded.away_team,
               home_score=excluded.home_score, away_score=excluded.away_score,
               is_forfeit=excluded.is_forfeit,
               home_slug=CASE WHEN fixtures.home_team!=excluded.home_team THEN excluded.home_slug ELSE fixtures.home_slug END,
               away_slug=CASE WHEN fixtures.away_team!=excluded.away_team THEN excluded.away_slug ELSE fixtures.away_slug END",
            params![mid, fetch.slug, fetch.season, matchday, ko, fetch.status,
                    home, home_slug, away, away_slug, home_score, away_score, admin],
        )
        .map_err(|e| e.to_string())?;
        saved += 1;
    }
    if fetch.full {
        tx.execute(
            "INSERT OR REPLACE INTO studio_fixture_sync VALUES(?1,?2,?3,?4,?5,?6)",
            params![fetch.slug, fetch.season, fetch.status, fetch.total, fetch.head, now_iso()],
        )
        .map_err(|e| e.to_string())?;
    }
    tx.commit().map_err(|e| e.to_string())?;
    Ok((saved, found))
}

struct LineupFetch {
    mid: i64,
    meta: Option<Value>,
    data: Option<Value>,
}

async fn fetch_lineup(f: Fetcher, mid: i64) -> LineupFetch {
    let meta_url = format!("{VPG_PUBLIC_API}matches/{mid}/");
    let data_url = format!("{VPG_PUBLIC_API}matches/{mid}/data/");
    let meta = f.get_json(&meta_url).await;
    let data = if meta.is_some() {
        f.get_json(&data_url).await
    } else {
        None
    };
    LineupFetch { mid, meta, data }
}

fn lineup_players(data: &Value) -> Option<Vec<Value>> {
    if let Some(arr) = data.as_array() {
        return Some(arr.clone());
    }
    if let Some(obj) = data.as_object() {
        let arr = ["data", "players", "results"]
            .iter()
            .find_map(|k| obj.get(*k).and_then(Value::as_array))?;
        if obj.get("next").is_some_and(|v| !v.is_null())
            || obj.get("previous").is_some_and(|v| !v.is_null())
        {
            return None;
        }
        if let Some(count) = obj.get("count").and_then(Value::as_u64) {
            if count as usize != arr.len() {
                return None;
            }
        }
        return Some(arr.clone());
    }
    None
}

#[derive(Clone)]
struct LineupFixture {
    league: String,
    season: String,
    kickoff: String,
    home: String,
    home_slug: String,
    away: String,
    away_slug: String,
    home_score: Option<i64>,
    away_score: Option<i64>,
}

fn apply_lineup(db_path: &Path, item: &LineupFetch, now: &str) {
    let Ok(mut conn) = open_conn(db_path) else { return };
    let Ok(fixture) = conn.query_row(
        "SELECT league_slug, season, kickoff_utc, home_team, home_slug, away_team, away_slug,
                home_score, away_score FROM fixtures WHERE match_id=?1",
        params![item.mid],
        |r| {
            Ok(LineupFixture {
                league: r.get(0)?,
                season: r.get(1)?,
                kickoff: r.get(2)?,
                home: r.get(3)?,
                home_slug: r.get(4)?,
                away: r.get(5)?,
                away_slug: r.get(6)?,
                home_score: r.get(7)?,
                away_score: r.get(8)?,
            })
        },
    ) else {
        return;
    };
    let mut state = "unavailable";
    let mut detail = "no data";
    let mut home_rows: Option<i64> = None;
    let mut away_rows: Option<i64> = None;
    let mut parsed_rows: Vec<(String, i64, String, String, String, String, String, String, String, i64, i64, String, String, i64, String, Option<f64>, [Option<i64>; 10])> = Vec::new();
    let mut home_slug = fixture.home_slug.clone();
    let mut away_slug = fixture.away_slug.clone();
    let mut home_formation = String::new();
    let mut away_formation = String::new();

    if let (Some(meta), Some(data_raw)) = (&item.meta, &item.data) {
        if !meta.is_object() || meta.get("id").and_then(Value::as_i64) != Some(item.mid) {
            detail = "fixture conflict";
        } else if meta.get("forfeit").and_then(Value::as_bool).unwrap_or(false)
            || meta.get("is_forfeit").and_then(Value::as_bool).unwrap_or(false)
            || matches!(meta.get("status").and_then(Value::as_str), Some("void") | Some("cancelled"))
        {
            state = "administrative";
            detail = "administrative";
        } else if meta.get("status").and_then(Value::as_str) != Some("complete")
            || meta.get("home_score").and_then(Value::as_i64) != fixture.home_score
            || meta.get("away_score").and_then(Value::as_i64) != fixture.away_score
            || fixture.home_score.is_none()
            || fixture.away_score.is_none()
        {
            state = "revision_conflict";
            detail = "revision conflict";
        } else if let Some(players) = lineup_players(data_raw) {
            if players.is_empty() {
                state = "empty";
                detail = "empty";
            } else {
                let home_id = meta.get("home_id").and_then(Value::as_i64);
                let away_id = meta.get("away_id").and_then(Value::as_i64);
                let mut clubs: HashMap<i64, (String, String, i64, i64, String, String)> = HashMap::new();
                let home_meta_name = clean_text(&j_str(meta, &["home_name", "home_team"]));
                let away_meta_name = clean_text(&j_str(meta, &["away_name", "away_team"]));
                let home_meta_slug = clean_text(&j_str(meta, &["home_slug"]));
                let away_meta_slug = clean_text(&j_str(meta, &["away_slug"]));
                if canonical_name(&home_meta_name) != canonical_name(&fixture.home)
                    && !(!home_meta_slug.is_empty() && canonical_name(&home_meta_slug) == canonical_name(&fixture.home_slug))
                {
                    detail = "fixture conflict";
                } else if canonical_name(&away_meta_name) != canonical_name(&fixture.away)
                    && !(!away_meta_slug.is_empty() && canonical_name(&away_meta_slug) == canonical_name(&fixture.away_slug))
                {
                    detail = "fixture conflict";
                } else if home_id.is_none() || away_id.is_none() || home_id == away_id {
                    detail = "fixture conflict";
                } else {
                    let hid = home_id.unwrap_or(0);
                    let aid = away_id.unwrap_or(0);
                    let hg = fixture.home_score.unwrap_or(0);
                    let ag = fixture.away_score.unwrap_or(0);
                    let hf = clean_text(&j_str(meta, &["home_formation"]));
                    let af = clean_text(&j_str(meta, &["away_formation"]));
                    home_slug = if !home_meta_slug.is_empty() { home_meta_slug } else { home_slug };
                    away_slug = if !away_meta_slug.is_empty() { away_meta_slug } else { away_slug };
                    home_formation = hf.clone();
                    away_formation = af.clone();
                    clubs.insert(hid, (fixture.home.clone(), home_slug.clone(), hg, ag, fixture.away.clone(), hf));
                    clubs.insert(aid, (fixture.away.clone(), away_slug.clone(), ag, hg, fixture.home.clone(), af));
                    let mut uids = HashSet::new();
                    let mut handles = HashSet::new();
                    let mut invalid = false;
                    let mut ids_ok = true;
                    for p in &players {
                        if !p.is_object() || p.get("match_id").and_then(|v| v.as_i64().or_else(|| v.as_str().and_then(|s| s.parse().ok()))) != Some(item.mid) {
                            ids_ok = false;
                            break;
                        }
                        let username = clean_text(&j_str(p, &["username"]));
                        let uid = p.get("user_id").and_then(Value::as_i64).unwrap_or(0);
                        if uid <= 0 || username.is_empty() || !uids.insert(uid) || !handles.insert(username.to_lowercase()) {
                            ids_ok = false;
                            break;
                        }
                        let team_id = p.get("team_id").and_then(Value::as_i64).unwrap_or(0);
                        let team = clubs.get(&team_id).or_else(|| {
                            let reported = canonical_name(&j_str(p, &["team_name"]));
                            if reported.is_empty() {
                                None
                            } else if reported == canonical_name(&fixture.home) {
                                home_id.and_then(|id| clubs.get(&id))
                            } else if reported == canonical_name(&fixture.away) {
                                away_id.and_then(|id| clubs.get(&id))
                            } else {
                                None
                            }
                        });
                        let Some(team) = team else {
                            ids_ok = false;
                            break;
                        };
                        let pos = clean_text(&j_str(p, &["position"]));
                        let idx = j_opt_i64(p, &["position_idx"]).unwrap_or(-1);
                        let raw_rating = p.get("match_rating");
                        let rating: Option<f64> = match raw_rating {
                            None | Some(Value::Null) => None,
                            Some(Value::String(s)) if s.trim().is_empty() => None,
                            Some(Value::Number(n)) => n.as_f64(),
                            Some(Value::String(s)) => s.trim().parse::<f64>().ok(),
                            _ => None,
                        };
                        if raw_rating.is_some_and(|v| !v.is_null() && !(v.is_string() && v.as_str().unwrap_or("").trim().is_empty()))
                            && rating.is_none()
                        {
                            invalid = true;
                            break;
                        }
                        if let Some(r) = rating {
                            if !r.is_finite() || !(0.0..=10.0).contains(&r) {
                                invalid = true;
                                break;
                            }
                        }
                        let mut stats = [None; 10];
                        for (i, k) in LINEUP_STATS.iter().enumerate() {
                            let raw = p.get(*k);
                            stats[i] = match raw {
                                None | Some(Value::Null) => None,
                                Some(Value::String(s)) if s.trim().is_empty() => None,
                                Some(Value::Bool(b)) if *k == "clean_sheet" || *k == "red_card" => Some(*b as i64),
                                Some(Value::Number(n)) => n.as_i64().or_else(|| n.as_f64().filter(|f| f.fract() == 0.0).map(|f| f as i64)),
                                Some(Value::String(s)) => s.trim().parse::<i64>().ok(),
                                _ => None,
                            };
                        }
                        if pos.is_empty() || invalid {
                            // Position and known counters are required by the verified appearance model.
                            if pos.is_empty() { invalid = true; break; }
                        }
                        parsed_rows.push((
                            username,
                            uid,
                            fixture.season.clone(),
                            fixture.league.clone(),
                            fixture.kickoff.chars().take(10).collect(),
                            team.0.clone(),
                            team.1.clone(),
                            team.4.clone(),
                            team.5.clone(),
                            team.2,
                            team.3,
                            if team.2 > team.3 { "W".into() } else if team.2 < team.3 { "L".into() } else { "D".into() },
                            pos.clone(),
                            idx,
                            norm_pos_group(&pos).to_string(),
                            rating,
                            stats,
                        ));
                    }
                    if invalid {
                        state = "invalid_data";
                        detail = "invalid data";
                    } else if !ids_ok {
                        state = "identity_conflict";
                        detail = "identity conflict";
                    } else {
                        let home_count = parsed_rows.iter().filter(|r| r.5 == fixture.home).count() as i64;
                        let away_count = parsed_rows.iter().filter(|r| r.5 == fixture.away).count() as i64;
                        home_rows = Some(home_count);
                        away_rows = Some(away_count);
                        if home_count > 11 || away_count > 11 {
                            state = "extra_appearances";
                            detail = "extra appearances";
                            parsed_rows.clear();
                        } else if home_count == 11 && away_count == 11 {
                            state = "complete";
                            detail = "stored";
                        } else {
                            state = "partial";
                            detail = "partial";
                        }
                    }
                }
            }
        } else {
            detail = "unavailable";
        }
    }

    let Ok(tx) = conn.transaction() else { return };
    if state == "complete" {
        let _ = tx.execute("DELETE FROM player_matches WHERE match_id=?1", params![item.mid]);
    }
    if state == "complete" || state == "partial" {
        for r in &parsed_rows {
            let _ = tx.execute(
                "INSERT OR REPLACE INTO player_matches(
                    match_id,username,vpg_user_id,season,league_slug,match_date,team_name,team_slug,opponent,
                    team_formation,team_gf,team_ga,team_result,position,position_idx,position_group,match_rating,
                    goals,assists,shots,passes_made,tackles_made,interceptions,possession_won,saves,clean_sheet,
                    red_card,is_forfeit)
                 VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,
                        ?18,?19,?20,?21,?22,?23,?24,?25,?26,?27,0)",
                params![
                    item.mid, r.0, r.1, r.2, r.3, r.4, r.5, r.6, r.7, r.8, r.9, r.10, r.11,
                    r.12, r.13, r.14, r.15,
                    r.16[0], r.16[1], r.16[2], r.16[3], r.16[4], r.16[5], r.16[6], r.16[7],
                    r.16[8], r.16[9]
                ],
            );
            let _ = tx.execute(
                "INSERT INTO player_meta(username,vpg_user_id) VALUES(?1,?2)
                 ON CONFLICT(username) DO UPDATE SET
                   vpg_user_id=CASE WHEN excluded.vpg_user_id>0 THEN excluded.vpg_user_id ELSE player_meta.vpg_user_id END",
                params![r.0, r.1],
            );
        }
        let _ = tx.execute(
            "UPDATE fixtures SET home_slug=?1, away_slug=?2, home_formation=?3, away_formation=?4,
                data_synced=CASE WHEN ?5 THEN 1 ELSE data_synced END WHERE match_id=?6",
            params![home_slug, away_slug, home_formation, away_formation, state == "complete", item.mid],
        );
        let _ = tx.execute(
            "UPDATE vod_processing_queue SET home_slug=?1, away_slug=?2 WHERE match_id=?3",
            params![home_slug, away_slug, item.mid],
        );
    } else if state == "administrative" {
        let _ = tx.execute("UPDATE fixtures SET is_forfeit=1 WHERE match_id=?1", params![item.mid]);
    }
    let _ = tx.execute(
        "INSERT OR REPLACE INTO lineup_health(match_id,state,home_rows,away_rows,checked_utc,detail)
         VALUES(?1,?2,?3,?4,?5,?6)",
        params![item.mid, state, home_rows, away_rows, now, detail],
    );
    let _ = tx.execute(
        "INSERT OR REPLACE INTO lineup_checks(match_id,checked_utc) VALUES(?1,?2)",
        params![item.mid, now],
    );
    let _ = tx.commit();
}

fn semver(s: &str) -> Option<(u32, u32, u32)> {
    let mut it = s.trim().split('.');
    let a = it.next()?.parse().ok()?;
    let b = it.next()?.parse().ok()?;
    let c = it.next()?.parse().ok()?;
    if it.next().is_some() { None } else { Some((a, b, c)) }
}

fn quality_score(payload: &Value) -> f64 {
    let clean = j_f64(payload, &["clean_ratio"]).clamp(0.0, 1.0);
    let attr = j_f64(payload, &["attribution_ratio"]).clamp(0.0, 1.0);
    let ticks = (j_i64(payload, &["live_ticks"]).max(0) as f64 / 4000.0).min(1.0);
    let ea = if payload.get("ea_verified").and_then(Value::as_bool).unwrap_or(false) { 0.10 } else { 0.0 };
    ((clean * 0.35 + attr * 0.35 + ticks * 0.20 + ea) * 10000.0).round() / 10000.0
}

fn apply_cloud_item(tx: &rusqlite::Transaction, item: &Value) -> bool {
    let mid = j_i64(item, &["match_id"]);
    let seq = j_i64(item, &["sync_seq"]);
    let payload = item.get("payload").cloned().unwrap_or(Value::Null);
    if mid <= 0 || !payload.is_object() {
        return false;
    }
    let Some(ver) = semver(&{
        let v = j_str(item, &["engine_version"]);
        if v.is_empty() { j_str(&payload, &["engine_version"]) } else { v }
    }) else {
        return false;
    };
    let ver_str = format!("{}.{}.{}", ver.0, ver.1, ver.2);
    let quality = quality_score(&payload);
    if let Ok(Some((old_ver, old_qual))) = tx
        .query_row(
            "SELECT engine_version, quality_score FROM cloud_master_matches WHERE match_id=?1",
            params![mid],
            |r| Ok((r.get::<_, String>(0)?, r.get::<_, f64>(1)?)),
        )
        .optional()
    {
        if let Some(old) = semver(&old_ver) {
            if ver < old || (ver == old && quality <= old_qual + 0.01) {
                return false;
            }
        }
    }
    let mut payload_text = payload.to_string();
    if let Some(o) = payload.as_object() {
        let mut clean = o.clone();
        clean.insert("match_id".into(), json!(mid));
        clean.insert("engine_version".into(), json!(ver_str));
        clean.insert("device_id".into(), Value::Null);
        if let Some(dev) = clean.get("device_id") {
            if dev.is_null() { clean.remove("device_id"); }
        }
        payload_text = Value::Object(clean).to_string();
    }
    let _ = tx.execute(
        "INSERT OR REPLACE INTO cloud_master_matches
         (match_id, sync_seq, engine_version, quality_score,
          home_team_id, away_team_id, home_score, away_score,
          video_url, live_ticks, clean_ratio, attribution_ratio,
          ea_verified, payload_json, updated_utc)
         VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,CURRENT_TIMESTAMP)",
        params![
            mid, seq, ver_str, quality,
            j_i64(&payload, &["home_team_id"]),
            j_i64(&payload, &["away_team_id"]),
            j_i64(&payload, &["home_score"]),
            j_i64(&payload, &["away_score"]),
            payload.get("video_url").and_then(Value::as_str),
            j_i64(&payload, &["live_ticks"]),
            j_f64(&payload, &["clean_ratio"]),
            j_f64(&payload, &["attribution_ratio"]),
            if payload.get("ea_verified").and_then(Value::as_bool).unwrap_or(false) { 1 } else { 0 },
            payload_text,
        ],
    );
    if let Some(arr) = payload.get("ea_stats").and_then(Value::as_array) {
        for e in arr {
            let ea_mid = j_str(e, &["ea_match_id"]);
            let pro = j_str(e, &["pro_name"]);
            let uid = j_i64(e, &["vpg_user_id"]);
            if ea_mid.is_empty() || pro.is_empty() || uid <= 0 {
                continue;
            }
            let _ = tx.execute(
                "INSERT OR REPLACE INTO ea_match_player_stats
                 (ea_match_id, vpg_match_id, ea_club_id, vpg_user_id, ea_handle, ea_pos,
                  goals, assists, shots, passes_made, pass_attempts,
                  tackles_made, tackle_attempts, saves, rating, match_ts)
                 VALUES (?1,?2,0,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,0)",
                params![
                    ea_mid, mid, uid, pro,
                    j_str(e, &["position"]),
                    j_i64(e, &["goals"]), j_i64(e, &["assists"]), j_i64(e, &["shots"]),
                    j_i64(e, &["passes_made"]), j_i64(e, &["passes_attempted"]),
                    j_i64(e, &["tackles_made"]), j_i64(e, &["tackles_attempted"]),
                    j_i64(e, &["saves"]), j_f64(e, &["rating"]),
                ],
            );
        }
    }
    if let Some(arr) = payload.get("aliases").and_then(Value::as_array) {
        for a in arr {
            let txt = clean_text(&j_str(a, &["alias_text"]));
            let uid = j_i64(a, &["vpg_user_id"]);
            if txt.is_empty() || uid <= 0 {
                continue;
            }
            let _ = tx.execute(
                "INSERT OR IGNORE INTO player_avatar_aliases
                 (alias_key, vpg_user_id, club_slug, season, proof_type,
                  proof_match_id, confidence, user_confirmed, revoked)
                 VALUES (?1,?2,'','','vpg_stat_reconciled',?3,0.90,0,0)",
                params![txt, uid, mid],
            );
        }
    }
    true
}

async fn sync_cloud(f: Fetcher, db_path: &Path) -> usize {
    let mut applied = 0usize;
    let mut since_seq: i64 = open_conn(db_path)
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
    for _ in 0..50 {
        let cloud_url = format!("{CLOUD_MASTER_URL}/v1/sync?since_seq={since_seq}&limit=200");
        let Some(raw) = f.get_json(&cloud_url).await else { break };
        let Some(arr) = raw.get("matches").and_then(Value::as_array) else { break };
        if arr.is_empty() {
            break;
        }
        let Some(mut conn) = open_conn(db_path).ok() else { break };
        let Ok(tx) = conn.transaction() else { break };
        let mut max_seq = since_seq;
        for item in arr {
            let seq = j_i64(item, &["sync_seq"]);
            if seq > max_seq {
                max_seq = seq;
            }
            if apply_cloud_item(&tx, item) {
                applied += 1;
            }
        }
        if max_seq > since_seq {
            let _ = tx.execute(
                "UPDATE studio_data_version SET val=?1, updated_utc=CURRENT_TIMESTAMP WHERE key='cloud_sync_seq'",
                params![max_seq],
            );
        }
        if tx.commit().is_err() {
            break;
        }
        if max_seq <= since_seq {
            break;
        }
        since_seq = max_seq;
        if arr.len() < 200 {
            break;
        }
    }
    applied
}

/// Pure-Rust sync of tracked VPG leagues (standings, player leaderboards, full fixtures,
/// recent lineups) plus Cloudflare D1 master DB sync. Zero Python dependency.
pub fn sync_vpg_and_cloud(db_path: &Path) -> Result<Value, String> {
    sync_vpg_and_cloud_with(db_path, false)
}

pub fn sync_vpg_and_cloud_force(db_path: &Path, force: bool) -> Result<Value, String> {
    sync_vpg_and_cloud_with(db_path, force)
}

fn sync_vpg_and_cloud_with(db_path: &Path, force: bool) -> Result<Value, String> {
    ensure_db_initialized(db_path)?;
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;

    rt.block_on(async {
        let fetcher = make_fetcher()?;
        let started = Instant::now();
        let now = now_iso();

        // Pull verified cloud matches first so shared data is never delayed by league scans.
        let cloud_applied = sync_cloud(fetcher.clone(), db_path).await;

        let tracked: Vec<(String, String, f64)> = {
            let conn = open_conn(db_path).map_err(|e| e.to_string())?;
            let mut st = conn
                .prepare(
                    "SELECT league_slug, COALESCE(NULLIF(season,''),'S20'), COALESCE(tier_weight,0.75)
                     FROM leagues WHERE sync_mode IN ('full_vod','stats_only')
                     ORDER BY tier_rank ASC, league_slug ASC",
                )
                .map_err(|e| e.to_string())?;
            let rows = st
                .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, f64>(2)?)))
                .map_err(|e| e.to_string())?
                .flatten()
                .collect();
            rows
        };

        // 1. League standings (skip fresh unless forced).
        let standings_due: Vec<(String, String)> = if force {
            tracked.iter().map(|(s, se, _)| (s.clone(), se.clone())).collect()
        } else {
            let fresh: HashSet<(String, String)> = open_conn(db_path)
                .ok()
                .map(|c| {
                    c.prepare(
                        "SELECT slug, season FROM studio_standings_sync
                         WHERE julianday(checked) > julianday('now', ?1)",
                    )
                    .ok()
                    .and_then(|mut st| {
                        st.query_map(params![format!("-{} hours", STANDINGS_FRESH_HOURS)], |r| {
                            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
                        })
                        .ok()
                        .map(|rows| rows.flatten().collect())
                    })
                    .unwrap_or_default()
                })
                .unwrap_or_default();
            tracked
                .iter()
                .map(|(s, se, _)| (s.clone(), se.clone()))
                .filter(|k| !fresh.contains(k))
                .collect()
        };
        let mut standings_tables = 0usize;
        let mut standings_errors: Vec<String> = Vec::new();
        if !standings_due.is_empty() {
            let mut set = JoinSet::new();
            for (slug, season) in standings_due {
                let f = fetcher.clone();
                set.spawn(async move {
                    let enc = urlencoding::encode(&slug);
                    let url = format!("{VPG_PUBLIC_API}leagues/{enc}/table/");
                    let raw = f.get_json(&url).await;
                    (slug, season, raw)
                });
            }
            while let Some(joined) = set.join_next().await {
                let Ok((slug, season, raw)) = joined else { continue };
                match raw {
                    Some(raw) => match apply_standings(db_path, &slug, &season, &raw, &now) {
                        Ok(_) => standings_tables += 1,
                        Err(e) => standings_errors.push(format!("{slug}: {e}")),
                    },
                    None => standings_errors.push(format!("{slug} table unavailable")),
                }
            }
        }

        // 2. Player leaderboards (full, all categories; skip fresh tables unless forced).
        let snapshots_fresh: HashSet<(String, String, String)> = open_conn(db_path)
            .ok()
            .map(|c| {
                c.prepare(
                    "SELECT league_slug, season, category FROM studio_board_snapshots
                     WHERE julianday(observed) > julianday('now', ?1)",
                )
                .ok()
                .and_then(|mut st| {
                    st.query_map(params![format!("-{} hours", BOARD_FRESH_HOURS)], |r| {
                        Ok((
                            r.get::<_, String>(0)?,
                            r.get::<_, String>(1)?,
                            r.get::<_, String>(2)?,
                        ))
                    })
                    .ok()
                    .map(|rows| rows.flatten().collect())
                })
                .unwrap_or_default()
            })
            .unwrap_or_default();
        let attempts_blocked: HashSet<(String, String, String)> = open_conn(db_path)
            .ok()
            .map(|c| {
                c.prepare(
                    "SELECT league_slug, season, category FROM studio_board_attempts
                     WHERE julianday(retry_after) > julianday('now')",
                )
                .ok()
                .and_then(|mut st| {
                    st.query_map([], |r| {
                        Ok((
                            r.get::<_, String>(0)?,
                            r.get::<_, String>(1)?,
                            r.get::<_, String>(2)?,
                        ))
                    })
                    .ok()
                    .map(|rows| rows.flatten().collect())
                })
                .unwrap_or_default()
            })
            .unwrap_or_default();
        let mut boards_tables = 0usize;
        let mut boards_deferred = 0usize;
        let mut board_tasks = Vec::new();
        for (slug, season, _) in &tracked {
            for (cat, pos_group) in BOARD_CATEGORIES {
                let key = (slug.clone(), season.clone(), cat.to_string());
                if !force && (snapshots_fresh.contains(&key) || attempts_blocked.contains(&key)) {
                    boards_deferred += 1;
                    continue;
                }
                board_tasks.push((slug.clone(), season.clone(), cat.to_string(), pos_group.to_string()));
            }
        }
        if !board_tasks.is_empty() {
            let mut set = JoinSet::new();
            for (slug, season, cat, pos) in board_tasks {
                let f = fetcher.clone();
                set.spawn(async move {
                    match fetch_board(f.clone(), slug.clone(), season.clone(), cat.clone(), pos.clone()).await {
                        Ok(v) => Ok(v),
                        Err((s, se, c, msg)) if msg.contains("changed") => {
                            tokio::time::sleep(Duration::from_millis(350)).await;
                            fetch_board(f, s, se, c, pos).await
                        }
                        Err(e) => Err(e),
                    }
                });
            }
            while let Some(joined) = set.join_next().await {
                match joined {
                    Ok(Ok(result)) => match apply_board(db_path, &result, &now) {
                        Ok(_) => boards_tables += 1,
                        Err(e) => {
                            record_board_failure(db_path, &result.slug, &result.season, &result.category, &now, &e);
                            standings_errors.push(format!("{} {}: {e}", result.slug, result.category));
                        }
                    },
                    Ok(Err((slug, season, cat, msg))) => {
                        record_board_failure(db_path, &slug, &season, &cat, &now, &msg);
                        standings_errors.push(msg);
                    }
                    Err(_) => {}
                }
            }
        }

        // 3. Fixtures: full count-verified list per league/status with head-check fast path.
        let stored_markers: HashMap<(String, String, String), (Option<i64>, String, String)> = open_conn(db_path)
            .ok()
            .map(|c| {
                c.prepare("SELECT slug, season, status, total, COALESCE(head,''), COALESCE(checked,'') FROM studio_fixture_sync")
                    .ok()
                    .and_then(|mut st| {
                        st.query_map([], |r| {
                            Ok((
                                (r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?),
                                (r.get::<_, Option<i64>>(3)?, r.get::<_, String>(4)?, r.get::<_, String>(5)?),
                            ))
                        })
                        .ok()
                        .map(|rows| rows.flatten().collect())
                    })
                    .unwrap_or_default()
            })
            .unwrap_or_default();
        let mut fixture_tasks = Vec::new();
        for (slug, season, _) in &tracked {
            for status in ["complete", "scheduled"] {
                let key = (slug.clone(), season.clone(), status.to_string());
                fixture_tasks.push((
                    slug.clone(),
                    season.clone(),
                    status.to_string(),
                    stored_markers.get(&key).cloned(),
                ));
            }
        }
        let mut fixtures_saved = 0usize;
        let mut fixture_errors: Vec<String> = Vec::new();
        if !fixture_tasks.is_empty() {
            let mut set = JoinSet::new();
            for (slug, season, status, marker) in fixture_tasks {
                let f = fetcher.clone();
                set.spawn(async move { fetch_fixtures(f, slug, season, status, marker, force).await });
            }
            let mut by_league: HashMap<String, Vec<FixtureFetch>> = HashMap::new();
            while let Some(joined) = set.join_next().await {
                match joined {
                    Ok(Ok(fetch)) => by_league.entry(fetch.slug.clone()).or_default().push(fetch),
                    Ok(Err((slug, _, _, msg))) => fixture_errors.push(format!("{slug}: {msg}")),
                    Err(_) => {}
                }
            }
            let clubs: HashMap<String, String> = open_conn(db_path)
                .ok()
                .map(|c| {
                    c.prepare("SELECT team_name, team_slug FROM clubs")
                        .ok()
                        .and_then(|mut st| {
                            st.query_map([], |r| {
                                Ok((canonical_name(&r.get::<_, String>(0)?), r.get::<_, String>(1)?))
                            })
                            .ok()
                            .map(|rows| rows.flatten().collect())
                        })
                        .unwrap_or_default()
                })
                .unwrap_or_default();
            for (slug, fetches) in by_league {
                let mut found_all = HashSet::new();
                let mut expected_sum = 0i64;
                let mut counts_ok = 0usize;
                let mut leagues_season: Option<String> = None;
                for fetch in &fetches {
                    leagues_season = Some(fetch.season.clone());
                    let full = fetch.full;
                    let total = fetch.total.unwrap_or(-1);
                    match apply_fixtures(db_path, fetch, &clubs) {
                        Ok((n, found)) => {
                            fixtures_saved += n;
                            found_all.extend(found);
                            if full && total >= 0 {
                                expected_sum += total;
                                counts_ok += 1;
                            }
                        }
                        Err(e) => fixture_errors.push(format!("{slug}: {e}")),
                    }
                }
                if counts_ok == 2 && expected_sum == found_all.len() as i64 && !found_all.is_empty() {
                    if let (Ok(mut conn), Some(season)) = (open_conn(db_path), leagues_season) {
                        if let Ok(tx) = conn.transaction() {
                            if let Ok(mut st) = tx.prepare(
                                "SELECT match_id FROM fixtures WHERE league_slug=?1 AND season=?2 AND status='scheduled'",
                            ) {
                                let stale: Vec<i64> = st
                                    .query_map(params![slug, season], |r| r.get::<_, i64>(0))
                                    .ok()
                                    .map(|rows| rows.flatten().filter(|mid| !found_all.contains(mid)).collect())
                                    .unwrap_or_default();
                                drop(st);
                                for mid in stale {
                                    let _ = tx.execute(
                                        "UPDATE fixtures SET status='unlisted' WHERE match_id=?1 AND status='scheduled'",
                                        params![mid],
                                    );
                                }
                            }
                            let _ = tx.commit();
                        }
                    }
                }
            }
        }

        // 4. Backfill official per-match player data like siege.best, in bounded batches.
        let lineups_saved = run_lineup_batch(
            &fetcher,
            db_path,
            if force { 4000 } else { LINEUP_FULL_SYNC_BATCH },
        )
        .await;

        // The cloud pull ran before the league sync.
        if let Ok(conn) = open_conn(db_path) {
            let _ = conn.execute(
                "UPDATE studio_data_version SET val=val+1, updated_utc=CURRENT_TIMESTAMP WHERE key='vpg_rev'",
                [],
            );
        }

        Ok(json!({
            "standings": { "tables": standings_tables, "errors": standings_errors },
            "lineups": fixtures_saved,
            "boards": { "tables": boards_tables, "deferred": boards_deferred },
            "lineup_rows": lineups_saved,
            "cloud_applied": cloud_applied,
            "fixture_errors": fixture_errors,
            "elapsed_ms": started.elapsed().as_millis(),
            "errors": []
        }))
    })
}

/// Pull only newly verified cloud matches. Used by the periodic background sync.
pub fn sync_cloud_only(db_path: &Path) -> Result<usize, String> {
    ensure_db_initialized(db_path)?;
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;
    rt.block_on(async {
        let fetcher = make_fetcher()?;
        let applied = sync_cloud(fetcher, db_path).await;
        if applied > 0 {
            if let Ok(conn) = open_conn(db_path) {
                let _ = conn.execute(
                    "UPDATE studio_data_version SET val=val+1, updated_utc=CURRENT_TIMESTAMP WHERE key='vpg_rev'",
                    [],
                );
            }
        }
        Ok(applied)
    })
}

/// Background step: pull cloud updates and backfill official match/player rows.
pub fn background_sync(db_path: &Path, lineup_limit: Option<usize>) -> Result<(usize, usize), String> {
    ensure_db_initialized(db_path)?;
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;
    rt.block_on(async {
        let fetcher = make_fetcher()?;
        let cloud_applied = sync_cloud(fetcher.clone(), db_path).await;
        let lineup_rows = run_lineup_batch(
            &fetcher,
            db_path,
            lineup_limit.unwrap_or(LINEUP_BACKGROUND_BATCH),
        )
        .await;
        if cloud_applied > 0 || lineup_rows > 0 {
            if let Ok(conn) = open_conn(db_path) {
                let _ = conn.execute(
                    "UPDATE studio_data_version SET val=val+1, updated_utc=CURRENT_TIMESTAMP WHERE key='vpg_rev'",
                    [],
                );
            }
        }
        Ok((cloud_applied, lineup_rows))
    })
}

async fn run_lineup_batch(fetcher: &Fetcher, db_path: &Path, limit: usize) -> usize {
    if limit == 0 {
        return 0;
    }
    let pending: Vec<i64> = open_conn(db_path)
        .ok()
        .map(|c| {
            c.prepare(
                "SELECT f.match_id FROM fixtures f JOIN leagues l USING(league_slug)
                 LEFT JOIN lineup_checks c USING(match_id)
                 WHERE f.status='complete' AND f.is_forfeit=0
                   AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
                   AND f.season=l.season AND l.sync_mode IN ('full_vod','stats_only')
                   AND julianday(f.kickoff_utc)<=julianday('now')
                   AND (SELECT COUNT(*) FROM player_matches p WHERE p.match_id=f.match_id) <> 22
                   AND (c.checked_utc IS NULL OR julianday(c.checked_utc)<=julianday('now','-1 day'))
                 ORDER BY (lower(f.home_team)='siege' OR lower(f.away_team)='siege') DESC,
                   CASE WHEN c.checked_utc IS NULL THEN 0 ELSE 1 END,
                   f.kickoff_utc DESC, f.match_id DESC LIMIT ?1",
            )
            .ok()
            .and_then(|mut st| {
                st.query_map(params![limit as i64], |r| r.get::<_, i64>(0))
                    .ok()
                    .map(|rows| rows.flatten().collect())
            })
            .unwrap_or_default()
        })
        .unwrap_or_default();
    if pending.is_empty() {
        return 0;
    }
    let mut saved = 0usize;
    let mut set = JoinSet::new();
    for mid in pending {
        let f = fetcher.clone();
        set.spawn(async move { fetch_lineup(f, mid).await });
    }
    let now_lineups = now_iso();
    while let Some(joined) = set.join_next().await {
        if let Ok(item) = joined {
            let before: i64 = open_conn(db_path)
                .ok()
                .and_then(|c| {
                    c.query_row(
                        "SELECT COUNT(*) FROM player_matches WHERE match_id=?1",
                        params![item.mid],
                        |r| r.get(0),
                    )
                    .ok()
                })
                .unwrap_or(0);
            apply_lineup(db_path, &item, &now_lineups);
            let after: i64 = open_conn(db_path)
                .ok()
                .and_then(|c| {
                    c.query_row(
                        "SELECT COUNT(*) FROM player_matches WHERE match_id=?1",
                        params![item.mid],
                        |r| r.get(0),
                    )
                    .ok()
                })
                .unwrap_or(before);
            if after > before {
                saved += (after - before) as usize;
            }
        }
    }
    saved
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

    #[test]
    fn board_categories_match_the_native_ranking_model() {
        let names: Vec<&str> = BOARD_CATEGORIES.iter().map(|c| c.0).collect();
        assert_eq!(names.len(), 10);
        assert!(names.contains(&"top_scorer"));
        assert!(names.contains(&"top_assist"));
        assert!(names.contains(&"top_wingers"));
        assert!(names.contains(&"top_strikers"));
    }
}

