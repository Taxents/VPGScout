//! Public VPG adapter for libraries that have never been migrated.
//! A failed or paused v3 worker must never invoke this writer.
use super::{client, fetch_flag_bytes, fetch_vpg_image_bytes, get_cached_medals,
            get_cached_image_id, get_cached_club_logo_id, VpgMedal};
use crate::db::{norm_pos_group, open_conn};
use rusqlite::params;
use serde_json::Value;
use std::collections::HashMap;
use std::path::Path;
const VPG_API: &str = "https://api.virtualprogaming.com/public/";
async fn vpg_get(c: &reqwest::Client, path: &str) -> Result<Value, String> {
    let url = format!("{VPG_API}{}", path.trim_start_matches('/'));
    let resp = c
        .get(&url)
        .header("Accept", "application/json")
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(match resp.status().as_u16() {
            404 => "No matching VPG player or club was found".to_string(),
            400 => "Invalid VPG player or club name".to_string(),
            429 => "VPG is rate-limiting requests. Try again shortly".to_string(),
            code => format!("VPG request failed (HTTP {code})"),
        });
    }
    resp.json::<Value>().await.map_err(|e| e.to_string())
}

fn ensure_image_columns(db_path: &Path) {
    if let Ok(conn) = open_conn(db_path) {
        let _ = conn.execute("ALTER TABLE player_meta ADD COLUMN image_id TEXT DEFAULT ''", []);
        let _ = conn.execute("ALTER TABLE player_meta ADD COLUMN medals_json TEXT DEFAULT ''", []);
        let _ = conn.execute("ALTER TABLE clubs ADD COLUMN logo_id TEXT DEFAULT ''", []);
        let _ = conn.execute(
            "CREATE TABLE IF NOT EXISTS club_contracts (
                team_slug TEXT NOT NULL,
                team_name TEXT NOT NULL,
                username TEXT NOT NULL,
                status TEXT NOT NULL,
                position TEXT DEFAULT '',
                nationality TEXT DEFAULT '',
                avatar_id TEXT DEFAULT '',
                updated_utc TEXT,
                PRIMARY KEY (team_slug, username)
            )",
            [],
        );
    }
}

/// Fetch & persist ONLY currently signed (`status == "active"`) contracts for a club from `teams/{slug}/contracts/`.
pub async fn fetch_club_signed_contracts(
    db_path: &Path,
    team_slug: &str,
    team_name: &str,
) -> Result<Vec<String>, String> {
    ensure_image_columns(db_path);
    let c = client()?;
    let enc = urlencoding::encode(team_slug.trim());
    let raw = vpg_get(&c, &format!("teams/{enc}/contracts/")).await?;
    let mut conn = open_conn(db_path).map_err(|e| e.to_string())?;
    store_contracts(&mut conn, team_slug.trim(), team_name.trim(), &raw)
}

fn store_contracts(conn: &mut rusqlite::Connection, slug: &str, name: &str, raw: &Value)
    -> Result<Vec<String>, String>
{
    let rows = raw.as_array().or_else(|| raw["results"].as_array()).ok_or("Malformed roster")?;
    if slug.is_empty() || name.is_empty() || !raw["next"].is_null() || !raw["previous"].is_null()
        || (!raw["count"].is_null() && raw["count"].as_u64() != Some(rows.len() as u64)) {
        return Err("Incomplete roster".into());
    }
    let mut signed = Vec::new();
    let mut users = std::collections::HashSet::new();
    let mut handles = std::collections::HashSet::new();
    let mut team = None;
    for row in rows {
        let field = |key: &str| row[key].as_str().unwrap_or("").trim();
        if field("status").is_empty() { return Err("Missing contract status".into()); }
        if !field("status").eq_ignore_ascii_case("active") { continue; }
        let uid = row["user_id"].as_i64().filter(|n| *n>0).ok_or("Missing player ID")?;
        let tid = row["team_id"].as_i64().filter(|n| *n>0).ok_or("Missing team ID")?;
        let handle = field("username");
        if team.replace(tid).is_some_and(|id| id != tid) || handle.is_empty()
            || !users.insert(uid) || !handles.insert(handle.to_lowercase()) {
            return Err("Inconsistent contracts".into());
        }
        signed.push((uid, handle, norm_pos_group(field("position")).to_string(),
                     field("nationality").to_uppercase(), field("avatar")));
    }
    let tid = team.ok_or("No confirmed active contracts")?;
    let now = chrono::Utc::now().to_rfc3339();
    let mut write = || -> rusqlite::Result<()> {
        let tx = conn.transaction()?;
        tx.execute("CREATE TABLE IF NOT EXISTS studio_club_ids(
            team_slug TEXT PRIMARY KEY COLLATE NOCASE,vpg_team_id INTEGER NOT NULL UNIQUE)", [])?;
        tx.execute("INSERT INTO studio_club_ids VALUES(?1,?2) ON CONFLICT(team_slug) DO NOTHING", params![slug,tid])?;
        tx.query_row("SELECT 1 FROM studio_club_ids WHERE team_slug=?1 AND vpg_team_id=?2", params![slug,tid], |_| Ok(()))?;
        let linked = crate::identity::installed(&tx);
        if linked {
            tx.execute("DELETE FROM studio_references WHERE kind='contract' AND owner=?1 COLLATE NOCASE",[slug])?;
        }
        tx.execute("DELETE FROM club_contracts WHERE team_slug=?1 COLLATE NOCASE", [slug])?;
        for (uid,u,pos,nat,av) in &signed {
            tx.execute("INSERT INTO club_contracts
                (team_slug,team_name,username,status,position,nationality,avatar_id,updated_utc)
                VALUES(?1,?2,?3,'active',?4,?5,?6,?7)",params![slug,name,u,pos,nat,av,now])?;
            if linked {
                tx.execute("INSERT INTO studio_aliases VALUES(?1,?2,?3,?4,?4,'contract')
                    ON CONFLICT(vpg_user_id,handle,team_slug,origin) DO UPDATE SET last_seen=max(last_seen,excluded.last_seen)",
                    params![uid,u,slug,now])?;
                tx.execute("INSERT INTO studio_references VALUES('contract',?1,?2,?2,?3,'linked')",params![slug,u,uid])?;
                if crate::identity::participant(&tx,u) != Some(*uid) { continue; }
            }
            tx.execute("INSERT INTO player_meta
                (username,nationality,declared_pos,active_club,active_club_slug,image_id,hydrated_utc,vpg_user_id)
                VALUES(?1,?2,?3,?4,?5,?6,?7,?8)
                ON CONFLICT(username) DO UPDATE SET
                    nationality=COALESCE(NULLIF(excluded.nationality,''),player_meta.nationality),
                    active_club=excluded.active_club,active_club_slug=excluded.active_club_slug,
                    image_id=COALESCE(NULLIF(excluded.image_id,''),player_meta.image_id),
                    vpg_user_id=excluded.vpg_user_id
                WHERE coalesce(player_meta.vpg_user_id,0) IN (0,excluded.vpg_user_id)",
                params![u,nat,pos,name,slug,av,now,uid])?;
        }
        tx.commit()
    };
    write().map_err(|e| e.to_string())?;
    Ok(signed.into_iter().map(|x| x.1.to_owned()).collect())
}

// Missing counters stay NULL. The same importer must preserve explicit zeros
// in a partially populated line without treating an absent report as a forfeit.
fn reported_count(m:&Value, key:&str) -> Option<i32> {
    let raw = m.get(key)?;
    if let Some(flag) = raw.as_bool() {
        return matches!(key, "red_card" | "clean_sheet").then_some(i32::from(flag));
    }
    if let Some(s) = raw.as_str() {
        return s.bytes().all(|v| v.is_ascii_digit()).then(|| s.parse::<i32>().ok()).flatten();
    }
    let n=raw.as_f64()?;
    (n.is_finite() && n.fract()==0. && (0.0..=i32::MAX as f64).contains(&n)).then_some(n as i32)
}

fn may_add_appearance(c:&rusqlite::Connection, mid:i64, handle:&str, uid:i64) -> rusqlite::Result<bool> {
    c.query_row("SELECT NOT EXISTS(SELECT 1 FROM player_matches WHERE match_id=?1
        AND (username=?2 COLLATE NOCASE OR vpg_user_id=?3))
        AND NOT EXISTS(SELECT 1 FROM fixtures WHERE match_id=?1 AND data_synced=1)",
        params![mid,handle,uid], |r|r.get(0))
}

#[cfg(test)]
mod contract_tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn field_presence_and_zero_are_distinct() {
        let m=json!({"goals":0,"shots":null,"tackles_made":2,"passes_made":3.5,
                     "clean_sheet":true,"assists":"3","red_card":false,"saves":4294967296_i64});
        for key in ["interceptions","shots","passes_made","saves"] {
            assert_eq!(reported_count(&m,key),None);
        }
        for (key,n) in [("goals",0),("tackles_made",2),("assists",3),("clean_sheet",1),("red_card",0)] {
            assert_eq!(reported_count(&m,key),Some(n));
        }
    }
    #[test]
    fn profile_import_never_replaces_match_evidence() {
        let c=rusqlite::Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE fixtures(match_id,data_synced);
            INSERT INTO fixtures VALUES(1,1),(2,0);
            CREATE TABLE player_matches(match_id,username,vpg_user_id);
            INSERT INTO player_matches VALUES(2,'Old',42);").unwrap();
        assert!(!may_add_appearance(&c,1,"New",12).unwrap());
        assert!(!may_add_appearance(&c,2,"New",42).unwrap());
        assert!(!may_add_appearance(&c,2,"OLD",12).unwrap());
        assert!(may_add_appearance(&c,2,"New",12).unwrap());
    }
    #[test]
    fn roster_refresh_is_atomic_and_scoped_by_id() {
        let mut c = rusqlite::Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE club_contracts(team_slug,team_name,username,status,position,nationality,avatar_id,updated_utc);
            INSERT INTO club_contracts VALUES('b','Club','other','active','','','','');
            CREATE TABLE player_meta(username PRIMARY KEY,nationality,declared_pos,active_club,active_club_slug,image_id,hydrated_utc,vpg_user_id);
            CREATE TABLE studio_migrations(name,version);
            INSERT INTO studio_migrations VALUES('references',1);
            CREATE TABLE player_matches(username,vpg_user_id);
            CREATE TABLE studio_aliases(vpg_user_id,handle,team_slug,first_seen,last_seen,origin,PRIMARY KEY(vpg_user_id,handle,team_slug,origin));
            CREATE TABLE studio_references(kind,owner,slot,original_name,vpg_user_id,state);
            CREATE TRIGGER abort_write BEFORE INSERT ON club_contracts WHEN NEW.username='fail'
            BEGIN SELECT RAISE(ABORT,'write failure'); END;").unwrap();
        let row = |u:&str,id:i64,t:i64| json!({"username":u,"status":"active","user_id":id,"team_id":t});
        let a = row("A",1,7);
        let mut save = |raw:Value| store_contracts(&mut c,"a","Club",&raw);
        save(json!([a])).unwrap();
        for bad in [json!([]),json!({}),json!([a,a]),json!([a,{}]),json!([row("B",2,8)]),
                    json!([a,row("B",2,8)]),json!({"results":[a],"next":"2"}),
                    json!({"results":[a],"count":3}),json!([row("B",2,7),row("fail",3,7)])] {
            assert!(save(bad).is_err());
        }
        assert_eq!(c.query_row("SELECT count(*) FROM club_contracts WHERE username IN ('A','other')",[],|r|r.get::<_,i64>(0)).unwrap(),2);
        assert_eq!(c.query_row("SELECT count(*) FROM studio_aliases",[],|r|r.get::<_,i64>(0)).unwrap(),1);
        store_contracts(&mut c,"a","Club",&json!([row("A",4,7)])).unwrap();
        assert_eq!(crate::identity::participant(&c,"A"),None);
        assert_eq!(c.query_row("SELECT vpg_user_id FROM player_meta WHERE username='A'",[],|r|r.get::<_,i64>(0)).unwrap(),1);
        assert_eq!(c.query_row("SELECT vpg_user_id FROM studio_references",[],|r|r.get::<_,i64>(0)).unwrap(),4);
    }
}

/// Fetch real VPG trophies & medals (`GET users/{username}/medals/`), persist in SQLite, and cache trophy PNG artwork!
pub async fn fetch_player_medals(db_path: &Path, username: &str) -> Vec<VpgMedal> {
    ensure_image_columns(db_path);
    let mut medals = if let Some(cached) = get_cached_medals(db_path, username) {
        cached
    } else {
        let Ok(c) = client() else { return vec![] };
        let enc = urlencoding::encode(username.trim());
        let arr = vpg_get(&c, &format!("users/{enc}/medals/"))
            .await
            .ok()
            .and_then(|v| v.as_array().cloned())
            .unwrap_or_default();
        let parsed: Vec<VpgMedal> = arr
            .into_iter()
            .filter_map(|m| {
                let name = m.get("name").and_then(|v| v.as_str())?.trim().to_string();
                if name.is_empty() { return None; }
                Some(VpgMedal {
                    id: m.get("id").and_then(|v| v.as_i64()).unwrap_or(0),
                    name,
                    image_id: m.get("image_id").and_then(|v| v.as_str()).unwrap_or("").trim().to_string(),
                    awarded_at: m.get("awarded_at").and_then(|v| v.as_str()).unwrap_or("").chars().take(10).collect(),
                    season: m.get("season").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                    wins: m.get("wins").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                    draws: m.get("draws").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                    losses: m.get("losses").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                })
            })
            .collect();
        if let Ok(conn) = open_conn(db_path) {
            let j = serde_json::to_string(&parsed).unwrap_or_else(|_| "[]".into());
            let _ = conn.execute(
                "INSERT INTO player_meta (username, medals_json, hydrated_utc)
                 VALUES (?1, ?2, ?3)
                 ON CONFLICT(username) DO UPDATE SET medals_json=excluded.medals_json",
                params![username.trim(), j, chrono::Utc::now().to_rfc3339()],
            );
        }
        parsed
    };
    medals.truncate(12);
    for m in &medals {
        if !m.image_id.is_empty() {
            let _ = fetch_vpg_image_bytes("medals", &m.image_id).await;
        }
    }
    medals
}

/// Fetch & disk-cache a player's VPG avatar directly (looks up `image_id` from SQLite or VPG API if missing).
pub async fn fetch_player_avatar_bytes(db_path: &Path, username: &str) -> Option<Vec<u8>> {
    ensure_image_columns(db_path);
    let mut img_id = get_cached_image_id(db_path, username);
    if img_id.is_none() {
        let c = client().ok()?;
        let enc = urlencoding::encode(username.trim());
        if let Ok(raw) = vpg_get(&c, &format!("users/{enc}/")).await {
            if let Some(id) = raw.get("image_id").and_then(|v| v.as_str()) {
                if !id.is_empty() {
                    img_id = Some(id.to_string());
                    if let Ok(conn) = open_conn(db_path) {
                        let _ = conn.execute(
                            "UPDATE player_meta SET image_id=?1 WHERE LOWER(username)=LOWER(?2)",
                            params![id, username],
                        );
                    }
                }
            }
        }
    }
    let id = img_id?;
    fetch_vpg_image_bytes("avatars", &id).await
}

/// Fetch & disk-cache a club's VPG logo (`logo_id`).
pub async fn fetch_club_logo_bytes(db_path: &Path, team_slug: &str) -> Option<Vec<u8>> {
    ensure_image_columns(db_path);
    let mut logo_id = get_cached_club_logo_id(db_path, team_slug);
    if logo_id.is_none() {
        let c = client().ok()?;
        let enc = urlencoding::encode(team_slug.trim());
        if let Ok(raw) = vpg_get(&c, &format!("teams/{enc}/")).await {
            if let Some(id) = raw.get("logo_id").and_then(|v| v.as_str()) {
                if !id.is_empty() {
                    logo_id = Some(id.to_string());
                    if let Ok(conn) = open_conn(db_path) {
                        let _ = conn.execute(
                            "UPDATE clubs SET logo_id=?1 WHERE LOWER(team_slug)=LOWER(?2) OR LOWER(team_name)=LOWER(?2)",
                            params![id, team_slug],
                        );
                    }
                }
            }
        }
    }
    let id = logo_id?;
    fetch_vpg_image_bytes("logos", &id).await
}

/// Lightweight public-field enrichment (`nationality` + `image_id`) for players missing flags in SQLite.
pub async fn enrich_missing_nationalities(db_path: &Path, usernames: Vec<String>) -> usize {
    ensure_image_columns(db_path);
    let Ok(c) = client() else { return 0 };
    let mut updated = 0usize;
    for u in usernames {
        let enc = urlencoding::encode(u.trim());
        let Ok(raw) = vpg_get(&c, &format!("users/{enc}/")).await else { continue };
        let nat = raw
            .get("nationality")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_uppercase();
        let img_id = raw
            .get("image_id")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_string();
        if nat.is_empty() && img_id.is_empty() {
            continue;
        }
        if let Ok(conn) = open_conn(db_path) {
            if !nat.is_empty() {
                let _ = conn.execute(
                    "UPDATE player_ratings SET nationality=?1 WHERE LOWER(username)=LOWER(?2) AND (nationality IS NULL OR nationality='')",
                    params![&nat, &u],
                );
            }
            let _ = conn.execute(
                "INSERT INTO player_meta (username, nationality, image_id, hydrated_utc)
                 VALUES (?1, ?2, ?3, ?4)
                 ON CONFLICT(username) DO UPDATE SET
                   nationality=COALESCE(NULLIF(excluded.nationality,''), player_meta.nationality),
                   image_id=COALESCE(NULLIF(excluded.image_id,''), player_meta.image_id)",
                params![&u, &nat, &img_id, chrono::Utc::now().to_rfc3339()],
            );
            updated += 1;
        }
        if !nat.is_empty() {
            let _ = fetch_flag_bytes(&nat).await;
        }
    }
    updated
}

/// Live VPG Public API Player Hydration (strictly PII-whitelisted — NEVER stores email/real name!).
pub async fn hydrate_player_from_vpg(
    db_path: &Path,
    username: &str,
    max_seasons: usize,
) -> Result<(String, usize), String> {
    let result=hydrate_profile(db_path,username,max_seasons).await?;
    crate::rating::refresh_ratings(db_path,false)?;
    Ok(result)
}

async fn hydrate_profile(
    db_path: &Path,
    username: &str,
    max_seasons: usize,
) -> Result<(String, usize), String> {
    ensure_image_columns(db_path);
    let clean = username.trim();
    if clean.is_empty() {
        return Err("Empty username".into());
    }
    let c = client()?;
    let enc = urlencoding::encode(clean);
    let raw_u = vpg_get(&c, &format!("users/{enc}/")).await?;

    // Strict public gaming whitelist ONLY (no email, given_name, family_name!)
    let canonical = raw_u
        .get("username")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();
    let vpg_uid = raw_u.get("id").and_then(|v| v.as_i64()).filter(|n| *n>0)
        .ok_or("VPG profile has no player ID")?;
    if canonical.is_empty() { return Err("Missing VPG username".into()); }
    let nat = raw_u
        .get("nationality")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_uppercase();
    let declared_pos = norm_pos_group(raw_u.get("position").and_then(|v| v.as_str()).unwrap_or(""));
    let date_joined = raw_u
        .get("date_joined")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .chars()
        .take(10)
        .collect::<String>();
    let twitch = raw_u
        .get("twitch")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();
    let image_id = raw_u
        .get("image_id")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();

    let enc_can = urlencoding::encode(&canonical);
    let contracts = vpg_get(&c, &format!("users/{enc_can}/contracts/"))
        .await
        .ok()
        .and_then(|v| v.as_array().cloned())
        .unwrap_or_default();
    let mut active_club = String::new();
    let mut active_slug = String::new();
    for ct in &contracts {
        if ct.get("status").and_then(|v| v.as_str()) == Some("active") {
            if let Some(tn) = ct.get("team_name").and_then(|v| v.as_str()) {
                active_club = tn.to_string();
                active_slug = ct
                    .get("team_slug")
                    .and_then(|v| v.as_str())
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| tn.replace(' ', "-"));
                break;
            }
        }
    }

    let mut seasons: Vec<i32> = vpg_get(&c, &format!("users/{enc_can}/seasons/"))
        .await
        .ok()
        .and_then(|v| v.as_array().cloned())
        .unwrap_or_default()
        .into_iter()
        .filter_map(|v| v.as_i64().map(|n| n as i32).or_else(|| v.as_str().and_then(|s| s.parse().ok())))
        .collect();
    seasons.sort_by(|a, b| b.cmp(a));
    if seasons.is_empty() {
        seasons.push(20);
    }

    // Load local fixtures & club->league lookup for enrichment
    let (fix_map, club_lg_map) = {
        let conn = open_conn(db_path).map_err(|e| e.to_string())?;
        let mut fm: HashMap<i64, (String, String, String, String, i32, i32, String, String, i32)> = HashMap::new();
        if let Ok(mut st) = conn.prepare(
            "SELECT match_id, league_slug, COALESCE(kickoff_utc,''), COALESCE(home_team,''), COALESCE(away_team,''),
                    COALESCE(home_score,0), COALESCE(away_score,0), COALESCE(home_formation,''), COALESCE(away_formation,''), is_forfeit
             FROM fixtures",
        ) {
            if let Ok(rows) = st.query_map([], |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    (
                        r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?, r.get(5)?, r.get(6)?, r.get(7)?, r.get(8)?, r.get(9)?,
                    ),
                ))
            }) {
                for (id, v) in rows.flatten() {
                    fm.insert(id, v);
                }
            }
        }
        let mut cm: HashMap<String, (String, String)> = HashMap::new();
        if let Ok(mut st) = conn.prepare("SELECT team_name, team_slug, current_league_slug FROM clubs") {
            if let Ok(rows) = st.query_map([], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
            }) {
                for (tn, ts, lg) in rows.flatten() {
                    cm.insert(tn.to_lowercase(), (lg, ts));
                }
            }
        }
        if let Ok(mut st) = conn.prepare("SELECT team_name, team_slug, league_slug FROM league_tables AS t WHERE season=(SELECT season FROM leagues l WHERE l.league_slug=t.league_slug)") {
            if let Ok(rows) = st.query_map([], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
            }) {
                for (tn, ts, lg) in rows.flatten() {
                    cm.insert(tn.to_lowercase(), (lg, ts));
                }
            }
        }
        (fm, cm)
    };

    let mut rows_to_save = vec![];
    for &s_num in seasons.iter().take(max_seasons) {
        let Ok(val) = vpg_get(&c, &format!("users/{enc_can}/match_data/?season={s_num}")).await else {
            continue;
        };
        let Some(arr) = val.as_array() else { continue };
        let s_label = format!("S{s_num}");
        for m in arr {
            let mid = m.get("match_id").and_then(|v| v.as_i64()).unwrap_or(0);
            if mid <= 0 || m.get("user_id").is_some_and(|id| id.as_i64()!=Some(vpg_uid)) {
                continue;
            }
            let mr = m.get("match_rating").and_then(|v| v.as_f64()
                .or_else(|| v.as_str()?.parse::<f64>().ok())).filter(|x| (0.0..=10.).contains(x));
            let [goals,assists,shots,passes,tackles,ints,pwon,saves,cs,rc] =
                ["goals","assists","shots","passes_made","tackles_made","interceptions",
                 "possession_won","saves","clean_sheet","red_card"].map(|key| reported_count(m,key));
            let flagged = ["forfeit","is_forfeit"].iter().any(|key| m.get(*key)
                .is_some_and(|v| v.as_bool()==Some(true) || v.as_i64()==Some(1)));
            let tname = m.get("team_name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();

            let (lg_slug, tslug, mdate, opp, gf, ga, res, tform, is_forf) = if let Some(fx) = fix_map.get(&mid) {
                let is_home = tname.eq_ignore_ascii_case(&fx.2);
                if !is_home && !tname.eq_ignore_ascii_case(&fx.3) { continue; }
                let opp = if is_home { fx.3.clone() } else { fx.2.clone() };
                let (gf, ga) = if is_home { (fx.4, fx.5) } else { (fx.5, fx.4) };
                let res = if gf > ga { "W" } else if gf == ga { "D" } else { "L" }.to_string();
                let tform = if is_home { fx.6.clone() } else { fx.7.clone() };
                let tslug = club_lg_map
                    .get(&tname.to_lowercase())
                    .map(|x| x.1.clone())
                    .unwrap_or_else(|| tname.replace(' ', "-"));
                let md = fx.1.chars().take(10).collect();
                (fx.0.clone(), tslug, md, opp, gf, ga, res, tform, i32::from(fx.8 != 0 || flagged))
            } else {
                let (_, ts) = club_lg_map
                    .get(&tname.to_lowercase())
                    .cloned()
                    .unwrap_or_else(|| (String::new(), tname.replace(' ', "-")));
                (String::new(), ts, s_label.clone(), String::new(), 0, 0, String::new(), String::new(), i32::from(flagged))
            };
            let pos_raw = m
                .get("position")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .trim()
                .to_string();
            let pos_idx = m.get("position_idx").and_then(|v| v.as_i64()).unwrap_or(-1) as i32;
            rows_to_save.push((
                mid, canonical.clone(), vpg_uid, s_label.clone(), lg_slug, mdate,
                tname, tslug, opp, tform, gf, ga, res,
                pos_raw.clone(), pos_idx, norm_pos_group(&pos_raw).to_string(),
                mr, goals, assists, shots, passes, tackles, ints, pwon, saves, cs, rc, is_forf,
            ));
        }
    }

    let mut saved = 0;
    {
        let mut conn = open_conn(db_path).map_err(|e| e.to_string())?;
        let tx = conn.transaction().map_err(|e| e.to_string())?;
        {
            let mut ins = tx
                .prepare(
                    "INSERT INTO player_matches (
                        match_id, username, vpg_user_id, season, league_slug, match_date,
                        team_name, team_slug, opponent, team_formation, team_gf, team_ga, team_result,
                        position, position_idx, position_group, match_rating, goals, assists, shots,
                        passes_made, tackles_made, interceptions, possession_won, saves, clean_sheet,
                        red_card, is_forfeit
                    ) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21,?22,?23,?24,?25,?26,?27,?28) ON CONFLICT DO NOTHING",
                )
                .map_err(|e| e.to_string())?;
            for r in &rows_to_save {
                // Per-user histories can lag a corrected fixture or use a newer handle.
                // Only the match importer can update existing participants.
                if !may_add_appearance(&tx,r.0,&r.1,r.2).map_err(|e|e.to_string())? { continue; }
                saved += ins.execute(params![
                    r.0, r.1, r.2, r.3, r.4, r.5, r.6, r.7, r.8, r.9, r.10, r.11, r.12,
                    r.13, r.14, r.15, r.16, r.17, r.18, r.19, r.20, r.21, r.22, r.23, r.24, r.25, r.26, r.27
                ]).map_err(|e|e.to_string())?;
            }
        }
        let now = chrono::Utc::now().to_rfc3339();
        tx.execute(
            "INSERT INTO player_meta (
                username, vpg_user_id, nationality, declared_pos, date_joined,
                twitch_login, active_club, active_club_slug, seasons_json, hydrated_utc, image_id
            ) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11)
            ON CONFLICT(username) DO UPDATE SET
                vpg_user_id=excluded.vpg_user_id, nationality=excluded.nationality,
                declared_pos=excluded.declared_pos, twitch_login=excluded.twitch_login,
                active_club=excluded.active_club, active_club_slug=excluded.active_club_slug,
                seasons_json=excluded.seasons_json, hydrated_utc=excluded.hydrated_utc,
                image_id=excluded.image_id WHERE coalesce(player_meta.vpg_user_id,0) IN (0,excluded.vpg_user_id)",
            params![
                canonical,
                vpg_uid,
                nat,
                declared_pos,
                date_joined,
                twitch,
                active_club,
                active_slug,
                serde_json::to_string(&seasons).unwrap_or_else(|_| "[]".into()),
                now,
                image_id,
            ],
        ).map_err(|e|e.to_string()).and_then(|n| if n==1 {Ok(())} else {Err("VPG handle belongs to another account".to_owned())})?;
        tx.commit().map_err(|e| e.to_string())?;
    }

    // Warm avatar cache in background if present
    if !image_id.is_empty() {
        let _ = fetch_vpg_image_bytes("avatars", &image_id).await;
    }
    Ok((canonical, saved))
}

pub async fn hydrate_club_roster(db_path: &Path, team_slug: &str, max_players: usize) -> Result<usize, String> {
    let names = fetch_club_signed_contracts(db_path, team_slug, team_slug).await?;
    let mut ok_cnt = 0usize;
    for u in names.into_iter().take(max_players) {
        if hydrate_profile(db_path, &u, 3).await.is_ok() {
            ok_cnt += 1;
        }
    }
    if ok_cnt>0 {crate::rating::refresh_ratings(db_path,false)?;}
    let _ = fetch_club_logo_bytes(db_path, team_slug).await;
    Ok(ok_cnt)
}
