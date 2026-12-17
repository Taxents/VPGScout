//! VPG public data is written by the per-library worker. The UI only reads
//! SQLite and keeps a local image cache. An unavailable worker is never a
//! reason to write through the compatibility adapter.
use crate::db::open_conn;
use rusqlite::params;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::time::Duration;

#[path = "vpg_legacy.rs"]
mod legacy;

fn pre_migration(db: &Path) -> bool {
    use rusqlite::{Connection, OpenFlags};
    let Ok(c) = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return false;
    };
    let exists = |name| {
        c.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name=?1)", [name], |r| {
            r.get::<_, bool>(0)
        })
    };
    if exists("player_meta") != Ok(true) || exists("match_video_runs") != Ok(false) {
        return false;
    }
    match exists("studio_data_version") {
        Ok(false) => true,
        Ok(true) => c
            .query_row(
                "SELECT NOT EXISTS(SELECT 1 FROM studio_data_version
                     WHERE key='video_schema')",
                [],
                |r| r.get(0),
            )
            .unwrap_or(false),
        Err(_) => false,
    }
}

fn use_legacy(db: &Path) -> bool {
    pre_migration(db) || !crate::worker_ipc::runtime_available()
}

async fn provider<T: serde::de::DeserializeOwned>(db: &Path, params: Value) -> Result<T, String> {
    let path = db.to_owned();
    let result = tokio::task::spawn_blocking(move || crate::worker_ipc::call(&path, "vpg", params))
        .await
        .map_err(|e| e.to_string())??;
    serde_json::from_value(result).map_err(|e| e.to_string())
}

pub const VPG_IMG_CDN: &str = "https://virtualprogaming.com/cdn-cgi/imagedelivery/cl8ocWLdmZDs72LEaQYaYw/";

fn client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) SiegeStudio/1.0")
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|e| e.to_string())
}

pub fn cache_dir() -> PathBuf {
    let base = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));
    let d = base.join("cache");
    let _ = std::fs::create_dir_all(d.join("avatars"));
    let _ = std::fs::create_dir_all(d.join("logos"));
    let _ = std::fs::create_dir_all(d.join("flags"));
    let _ = std::fs::create_dir_all(d.join("medals"));
    d
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct VpgMedal {
    pub id: i64,
    pub name: String,
    pub image_id: String,
    pub awarded_at: String,
    pub season: i32,
    pub wins: i32,
    pub draws: i32,
    pub losses: i32,
}

pub fn get_cached_medals(db_path: &Path, username: &str) -> Option<Vec<VpgMedal>> {
    let conn = open_conn(db_path).ok()?;
    let raw: String = conn
        .query_row(
            "SELECT COALESCE(medals_json, '') FROM player_meta WHERE LOWER(username)=LOWER(?1)",
            params![username],
            |r| r.get(0),
        )
        .ok()?;
    if raw.is_empty() {
        return None;
    }
    serde_json::from_str::<Vec<VpgMedal>>(&raw).ok()
}

pub fn get_cached_image_id(db_path: &Path, username: &str) -> Option<String> {
    let conn = open_conn(db_path).ok()?;
    let img: String = conn
        .query_row(
            "SELECT COALESCE(image_id, '') FROM player_meta WHERE LOWER(username)=LOWER(?1)",
            params![username],
            |r| r.get(0),
        )
        .ok()?;
    if img.is_empty() {
        None
    } else {
        Some(img)
    }
}

pub fn get_cached_club_logo_id(db_path: &Path, club_slug: &str) -> Option<String> {
    let conn = open_conn(db_path).ok()?;
    let img: String = conn
        .query_row(
            "SELECT COALESCE(logo_id, '') FROM clubs WHERE LOWER(team_slug)=LOWER(?1) OR LOWER(team_name)=LOWER(?1) LIMIT 1",
            params![club_slug],
            |r| r.get(0),
        )
        .ok()?;
    if img.is_empty() {
        None
    } else {
        Some(img)
    }
}

/// Fetch & disk-cache a real VPG player avatar or club logo (returns local cached image bytes).
pub async fn fetch_vpg_image_bytes(kind: &str, image_id: &str) -> Option<Vec<u8>> {
    if !matches!(kind, "avatars" | "logos" | "medals") || image_id.trim().is_empty() || image_id.len() > 160 {
        return None;
    }
    let safe_name: String = image_id
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    let fpath = cache_dir().join(kind).join(format!("{safe_name}.img"));
    if let Ok(bytes) = std::fs::read(&fpath) {
        if !bytes.is_empty() {
            return Some(bytes);
        }
    }
    let c = client().ok()?;
    let url = format!("{VPG_IMG_CDN}{}/public", urlencoding::encode(image_id.trim()));
    let resp = c.get(&url).send().await.ok()?;
    if !resp.status().is_success() {
        return None;
    }
    let bytes = resp.bytes().await.ok()?.to_vec();
    if bytes.len() > 16 {
        let _ = std::fs::write(&fpath, &bytes);
        return Some(bytes);
    }
    None
}

/// Normalize VPG nationality codes (including `GB-ENG`, `GB-SCT`, `GB-WLS`, `GB-NIR`) for flagcdn.com.
pub fn normalize_flag_code(nat: &str) -> Option<String> {
    let mut cc = nat.trim().to_lowercase().replace('_', "-");
    if cc.is_empty() {
        return None;
    }
    if cc == "uk" {
        cc = "gb".into();
    } else if cc == "england" || cc == "eng" {
        cc = "gb-eng".into();
    } else if cc == "scotland" || cc == "sco" {
        cc = "gb-sct".into();
    } else if cc == "wales" || cc == "wal" {
        cc = "gb-wls".into();
    } else if cc == "northern ireland" || cc == "nir" {
        cc = "gb-nir".into();
    }
    let valid = (cc.len() == 2 && cc.bytes().all(|b| b.is_ascii_alphabetic()))
        || matches!(cc.as_str(), "gb-eng" | "gb-sct" | "gb-wls" | "gb-nir");
    if valid {
        Some(cc)
    } else {
        None
    }
}

/// Fetch & disk-cache a crisp PNG country flag (`https://flagcdn.com/w40/{cc}.png`).
pub async fn fetch_flag_bytes(nat: &str) -> Option<Vec<u8>> {
    let cc = normalize_flag_code(nat)?;
    let fpath = cache_dir().join("flags").join(format!("{cc}.png"));
    if let Ok(bytes) = std::fs::read(&fpath) {
        if bytes.len() > 8 {
            return Some(bytes);
        }
    }
    let c = client().ok()?;
    let url = format!("https://flagcdn.com/w40/{cc}.png");
    let resp = c.get(&url).send().await.ok()?;
    if !resp.status().is_success() {
        return None;
    }
    let bytes = resp.bytes().await.ok()?.to_vec();
    if bytes.len() > 8 {
        let _ = std::fs::write(&fpath, &bytes);
        return Some(bytes);
    }
    None
}

pub async fn fetch_club_signed_contracts(db: &Path, slug: &str, name: &str) -> Result<Vec<String>, String> {
    if use_legacy(db) {
        return legacy::fetch_club_signed_contracts(db, slug, name).await;
    }
    provider(db, json!({"action":"contracts","slug":slug,"name":name})).await
}

pub async fn fetch_player_medals(db: &Path, username: &str) -> Vec<VpgMedal> {
    if use_legacy(db) {
        return legacy::fetch_player_medals(db, username).await;
    }
    let mut medals = match get_cached_medals(db, username) {
        Some(m) => m,
        None => provider(db, json!({"action":"medals","username":username})).await.unwrap_or_default(),
    };
    medals.truncate(12);
    for medal in &medals {
        let _ = fetch_vpg_image_bytes("medals", &medal.image_id).await;
    }
    medals
}

pub async fn fetch_player_avatar_bytes(db: &Path, username: &str) -> Option<Vec<u8>> {
    if use_legacy(db) {
        return legacy::fetch_player_avatar_bytes(db, username).await;
    }
    let id = match get_cached_image_id(db, username) {
        Some(id) => id,
        None => provider(db, json!({"action":"avatar","username":username})).await.ok()?,
    };
    fetch_vpg_image_bytes("avatars", &id).await
}

pub async fn fetch_club_logo_bytes(db: &Path, slug: &str) -> Option<Vec<u8>> {
    if use_legacy(db) {
        return legacy::fetch_club_logo_bytes(db, slug).await;
    }
    let id = match get_cached_club_logo_id(db, slug) {
        Some(id) => id,
        None => provider(db, json!({"action":"logo","slug":slug})).await.ok()?,
    };
    fetch_vpg_image_bytes("logos", &id).await
}

pub async fn enrich_missing_nationalities(db: &Path, usernames: Vec<String>) -> usize {
    if use_legacy(db) {
        return legacy::enrich_missing_nationalities(db, usernames).await;
    }
    let flags: Vec<String> =
        provider(db, json!({"action":"enrich","players":usernames})).await.unwrap_or_default();
    for flag in &flags {
        let _ = fetch_flag_bytes(flag).await;
    }
    flags.len()
}

pub async fn hydrate_player_from_vpg(
    db: &Path,
    username: &str,
    max_seasons: usize,
) -> Result<(String, usize), String> {
    if use_legacy(db) {
        return legacy::hydrate_player_from_vpg(db, username, max_seasons).await;
    }
    let result: (String, usize) = provider(
        db,
        json!({"action":"profile","username":username,
                                                     "max_seasons":max_seasons}),
    )
    .await?;
    crate::rating::refresh_ratings(db, false)?;
    if let Some(id) = get_cached_image_id(db, &result.0) {
        let _ = fetch_vpg_image_bytes("avatars", &id).await;
    }
    Ok(result)
}

pub async fn hydrate_club_roster(db: &Path, slug: &str, max_players: usize) -> Result<usize, String> {
    if use_legacy(db) {
        return legacy::hydrate_club_roster(db, slug, max_players).await;
    }
    let count: usize = provider(db, json!({"action":"roster","slug":slug,"max_players":max_players})).await?;
    if count > 0 {
        crate::rating::refresh_ratings(db, false)?;
    }
    let _ = fetch_club_logo_bytes(db, slug).await;
    Ok(count)
}

