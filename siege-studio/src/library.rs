//! Shared data rules for the native application and the headless index benchmark.
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;

// Both engines use config/taxonomy.json. Leave unknown provider roles blank.
#[derive(Deserialize)]
struct Taxonomy<'a> {
    version: u8,
    #[serde(borrow)]
    positions: HashMap<&'a str, &'a str>,
    #[serde(borrow)]
    leagues: Vec<(&'a str, &'a str, &'a str, i32, f64, &'a str)>,
}
static TAXONOMY: std::sync::LazyLock<Taxonomy<'static>> = std::sync::LazyLock::new(|| {
    let taxonomy: Taxonomy = serde_json::from_str(include_str!("../../config/taxonomy.json"))
        .expect("Invalid embedded VPG taxonomy");
    assert_eq!(taxonomy.version, 1);
    taxonomy
});

pub fn league_meta(slug: &str) -> (&'static str, f64) {
    TAXONOMY.leagues.iter().find(|r| r.0.eq_ignore_ascii_case(slug)).map_or(("VPG", 0.74), |r| (r.1, r.4))
}

pub fn league_region(slug: &str) -> &'static str {
    TAXONOMY.leagues.iter().find(|r| r.0.eq_ignore_ascii_case(slug)).map_or("", |r| r.2)
}

pub fn short_league_name(slug: &str) -> &'static str {
    TAXONOMY.leagues.iter().find(|r| r.0.eq_ignore_ascii_case(slug)).map_or("", |r| r.5)
}

/// Format a player or club's current competitions as `EU League / Domestic League` (or just one if they only play in one).
pub fn format_eu_domestic_label(eu_slug: Option<&str>, dom_slug: Option<&str>) -> String {
    match (eu_slug, dom_slug) {
        (Some(eu), Some(dom)) if !eu.is_empty() && !dom.is_empty() => {
            format!("{} / {}", short_league_name(eu), short_league_name(dom))
        }
        (Some(eu), _) if !eu.is_empty() => league_meta(eu).0.to_string(),
        (_, Some(dom)) if !dom.is_empty() => league_meta(dom).0.to_string(),
        _ => "VPG".to_string(),
    }
}

pub fn norm_pos_group(raw: &str) -> &'static str {
    let label = raw.trim();
    if let Some(role) = TAXONOMY.positions.get(label) {
        return role;
    }
    TAXONOMY.positions.get(label.to_ascii_uppercase().as_str()).copied().unwrap_or("")
}

pub fn is_placeholder_slot(username: &str) -> bool {
    let u = username.trim().to_lowercase();
    if u.is_empty() || u == "ryan2vx" {
        return true;
    }
    const SUFFIXES: &[&str] = &[
        "_gk", "_lcb", "_ccb", "_rcb", "_lwb", "_rwb", "_cdm", "_lcm", "_rcm", "_lst", "_rst", "_cb", "_cm",
        "_cam", "_st", "_wb",
    ];
    SUFFIXES.iter().any(|s| u.ends_with(s))
}

pub fn open_conn(path: &Path) -> rusqlite::Result<Connection> {
    let conn = Connection::open(path)?;
    conn.busy_timeout(std::time::Duration::from_secs(10))?;
    conn.execute_batch("PRAGMA synchronous=NORMAL; PRAGMA temp_store=MEMORY; PRAGMA mmap_size=268435456;")?;
    Ok(conn)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SeasonCareerRow {
    pub season: String,
    pub team_name: String,
    pub league_name: String,
    pub position_group: String,
    pub apps: i32,
    pub avg_rating: f64,
    pub goals: i32,
    pub assists: i32,
    pub tackles: i32,
    pub passes: i32,
    pub clean_sheets: i32,
    #[serde(default)]
    pub valid: [i32; 5],
}
