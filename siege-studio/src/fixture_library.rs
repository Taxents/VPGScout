//! Read-only fixture navigation. The same window predicate guards Python dispatch and native replay links.
use crate::{AppWindow, FixtureCard, Passage, RosterEntry};
use rusqlite::{params, Connection, OpenFlags, OptionalExtension};
use slint::{ComponentHandle, Model, ModelRc, VecModel};
use std::{cell::RefCell, path::Path, rc::Rc};

#[path = "today.rs"]
mod today;
const WINDOW: &str = include_str!("../../siege_ai_v2/current_window.sql");
const PAGE: i32 = 32;
const BASE:&str="FROM fixtures f JOIN leagues l USING(league_slug)
    LEFT JOIN vod_processing_queue q ON q.match_id=f.match_id
    LEFT JOIN lineup_health h ON h.match_id=f.match_id
    WHERE f.status='complete' AND f.is_forfeit=0 AND l.season=f.season
    AND l.sync_mode IN ('full_vod','stats_only') AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
    AND julianday(f.kickoff_utc)<=julianday('now')";
const SAME: &str = "q.league_slug=f.league_slug AND q.kickoff_utc=f.kickoff_utc
    AND q.home_team=f.home_team AND q.away_team=f.away_team
    AND q.score_str=f.home_score||'-'||f.away_score";

fn reader(path: &Path) -> rusqlite::Result<Connection> {
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    c.busy_timeout(std::time::Duration::from_millis(150))?;
    c.execute_batch("BEGIN")?;
    Ok(c)
}

#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
struct Replay {
    mid: i32,
    vod: String,
    start: i32,
    end: i32,
    evidence: String,
}
impl Replay {
    fn link(&self, at: i32) -> Option<String> {
        if self.vod.is_empty()
            || !self.vod.bytes().all(|b| b.is_ascii_digit())
            || !(self.start..=self.end).contains(&at)
        {
            return None;
        }
        Some(format!(
            "https://www.twitch.tv/videos/{}?t={}h{}m{}s",
            self.vod,
            at / 3600,
            at % 3600 / 60,
            at % 60
        ))
    }
    fn passages(&self) -> Vec<Passage> {
        let mut points = vec![Passage {
            label: "Opening".into(),
            at: self.start,
        }];
        if let Ok(data) = serde_json::from_str::<serde_json::Value>(&self.evidence) {
            if let Some(changes) = data["window"]["changes"].as_array() {
                for change in changes {
                    if let (Some(t), Some(score)) =
                        (change["timestamp_s"].as_f64(), change["score"].as_str())
                    {
                        if t >= self.start as f64 && t <= self.end as f64 {
                            points.push(Passage {
                                label: format!("Score {score}").into(),
                                at: t.round() as i32,
                            });
                        }
                    }
                }
            }
        }
        points.push(Passage {
            label: "End".into(),
            at: self.end,
        });
        points
    }
}

fn replay(c: &Connection, mid: i32) -> rusqlite::Result<Option<Replay>> {
    let sql = format!(
        "SELECT w.vod_id,w.start_s,w.end_s,w.evidence FROM match_windows w
        JOIN vod_processing_queue q USING(match_id) JOIN fixtures f USING(match_id)
        WHERE w.match_id=? AND f.status='complete' AND f.is_forfeit=0 AND {SAME} AND {WINDOW}
        AND length(w.vod_id)>0 AND w.vod_id NOT GLOB '*[^0-9]*'"
    );
    c.query_row(&sql, [mid], |r| {
        Ok(Replay {
            mid,
            vod: r.get(0)?,
            start: r.get(1)?,
            end: r.get(2)?,
            evidence: r.get(3)?,
        })
    })
    .optional()
}

fn clock(t: i32) -> String {
    format!("{:02}:{:02}:{:02}", t / 3600, t % 3600 / 60, t % 60)
}
fn model<T: 'static + Clone>(items: Vec<T>) -> ModelRc<T> {
    ModelRc::new(VecModel::from(items))
}

fn list(c: &Connection, query: &str, filter: i32, page: i32) -> rusqlite::Result<Vec<FixtureCard>> {
    let sql=format!("WITH matches AS (
        SELECT f.match_id AS mid, f.home_team||'   '||f.home_score||' – '||f.away_score||'   '||f.away_team AS title,
        f.league_slug AS league, f.kickoff_utc AS ko, f.data_synced AS full,
        (EXISTS(SELECT 1 FROM video_active a WHERE a.match_id=f.match_id) OR
         EXISTS(SELECT 1 FROM match_windows w WHERE {SAME} AND {WINDOW}
            AND length(w.vod_id)>0 AND w.vod_id NOT GLOB '*[^0-9]*')) AS reviewed
        {BASE} AND (?1='' OR instr(lower(f.home_team||' '||f.away_team||' '||f.league_slug||' '||f.match_id),lower(?1))>0
        OR EXISTS(SELECT 1 FROM player_matches p WHERE p.match_id=f.match_id
            AND (instr(lower(p.username),lower(?1))>0 OR CAST(p.vpg_user_id AS TEXT)=?1))))
        SELECT mid,title,league,substr(ko,1,10),full,reviewed FROM matches WHERE
        (?2=0 OR (?2=1 AND reviewed) OR (?2=2 AND full=1) OR (?2=3 AND coalesce(full,0)=0))
        ORDER BY ko DESC,mid DESC LIMIT ?3 OFFSET ?4");
    let mut st = c.prepare(&sql)?;
    let rows = st.query_map(
        params![
            query.trim(),
            filter,
            PAGE + 1,
            page.max(0).saturating_mul(PAGE)
        ],
        |r| {
            let reviewed = r.get::<_, bool>(5)?;
            let state = if reviewed {
                "Replay"
            } else if r.get::<_, Option<bool>>(4)?.unwrap_or(false) {
                "Lineups"
            } else {
                "Partial / missing"
            };
            Ok(FixtureCard {
                mid: r.get(0)?,
                title: r.get::<_, String>(1)?.into(),
                reviewed,
                detail: format!(
                    "{}    {}    {state}",
                    r.get::<_, String>(3)?,
                    r.get::<_, String>(2)?
                )
                .into(),
            })
        },
    )?;
    rows.collect()
}

struct Detail {
    home: String,
    away: String,
    score: String,
    meta: String,
    status: String,
    rosters: [Vec<RosterEntry>; 2],
    replay: Option<Replay>,
}
fn avatar_file_for_key(key: &str) -> Option<std::path::PathBuf> {
    let safe: String = key
        .trim()
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' })
        .collect();
    if safe.is_empty() {
        return None;
    }
    Some(crate::vpg_api::cache_dir().join("avatars").join(format!("{safe}.img")))
}

fn load_cached_avatar(c: &Connection, username: &str) -> (slint::Image, bool) {
    let image_id: Option<String> = c
        .query_row(
            "SELECT COALESCE(image_id, '') FROM player_meta WHERE LOWER(username) = LOWER(?1) AND COALESCE(image_id, '') != '' LIMIT 1",
            [username],
            |r| r.get(0),
        )
        .ok();
    for key in [image_id.as_deref(), Some(username)] {
        if let Some(k) = key {
            if let Some(fpath) = avatar_file_for_key(k) {
                if let Ok(bytes) = std::fs::read(&fpath) {
                    if let Some(img) = crate::pitch::decode_image_bytes(&bytes, 64) {
                        return (img, true);
                    }
                }
            }
        }
    }
    (crate::pitch::empty_avatar(64), false)
}

fn prefetch_lineup_avatars(db: std::path::PathBuf, ui_weak: slint::Weak<AppWindow>, mid: i32, names: Vec<String>) {
    use std::sync::{Mutex, OnceLock};
    static INFLIGHT: OnceLock<Mutex<std::collections::HashSet<String>>> = OnceLock::new();
    let set = INFLIGHT.get_or_init(|| Mutex::new(std::collections::HashSet::new()));
    let mut todo = Vec::new();
    if let Ok(mut guard) = set.lock() {
        for name in names {
            let low = name.trim().to_lowercase();
            if !low.is_empty() && guard.insert(low) {
                todo.push(name);
            }
        }
    }
    if todo.is_empty() || cfg!(test) {
        return;
    }
    std::thread::spawn(move || {
        let Ok(rt) = tokio::runtime::Builder::new_current_thread().enable_all().build() else {
            return;
        };
        let loaded = rt.block_on(async {
            let mut n = 0usize;
            for name in todo {
                if crate::vpg_api::fetch_player_avatar_bytes(&db, &name).await.is_some() {
                    n += 1;
                }
            }
            n
        });
        if loaded > 0 {
            let _ = slint::invoke_from_event_loop(move || {
                if let Some(ui) = ui_weak.upgrade() {
                    if ui.get_lib_mid() == mid && !ui.get_lib_profile() {
                        ui.invoke_lib_open(mid);
                    }
                }
            });
        }
    });
}

/// Map an 11v11 VPG Clubs position string to normalized vertical pitch coordinates (x in [0..1], y in [0..1] where y=0.90 is GK and y=0.14 is ST).
fn base_pitch_xy(pos: &str) -> (f32, f32) {
    match pos.trim().to_uppercase().as_str() {
        "GK" => (0.50, 0.90),
        "LB" => (0.14, 0.72),
        "LWB" => (0.12, 0.62),
        "LCB" => (0.28, 0.74),
        "CB" => (0.50, 0.74),
        "RCB" => (0.72, 0.74),
        "RB" => (0.86, 0.72),
        "RWB" => (0.88, 0.62),
        "LDM" => (0.34, 0.58),
        "CDM" => (0.50, 0.58),
        "RDM" => (0.66, 0.58),
        "LM" => (0.14, 0.44),
        "LCM" => (0.33, 0.45),
        "CM" => (0.50, 0.45),
        "RCM" => (0.67, 0.45),
        "RM" => (0.86, 0.44),
        "LAM" => (0.28, 0.30),
        "CAM" => (0.50, 0.30),
        "RAM" => (0.72, 0.30),
        "LW" | "LF" => (0.18, 0.20),
        "RW" | "RF" => (0.82, 0.20),
        "LS" => (0.36, 0.14),
        "RS" => (0.64, 0.14),
        "ST" | "CF" | "FW" => (0.50, 0.14),
        _ => (0.50, 0.50),
    }
}

fn layout_lineup_pitch(entries: &mut [RosterEntry]) {
    let mut by_band: std::collections::BTreeMap<i32, Vec<usize>> = std::collections::BTreeMap::new();
    for (i, e) in entries.iter_mut().enumerate() {
        let (x, y) = base_pitch_xy(&e.pos);
        e.px = x;
        e.py = y;
        by_band.entry((y * 20.0).round() as i32).or_default().push(i);
    }
    // De-overlap players sharing the same vertical band (e.g., 3x CB or 2x CM or 2x ST)
    for idxs in by_band.values() {
        if idxs.len() <= 1 { continue; }
        let mut sorted = idxs.clone();
        sorted.sort_by(|&a, &b| entries[a].px.total_cmp(&entries[b].px).then(a.cmp(&b)));
        let close = sorted.windows(2).any(|w| (entries[w[1]].px - entries[w[0]].px).abs() < 0.16);
        if close {
            let n = sorted.len() as f32;
            let (lo, hi) = if sorted.len() >= 4 { (0.13_f32, 0.87_f32) }
                else if sorted.len() == 3 { (0.20_f32, 0.80_f32) }
                else { (0.32_f32, 0.68_f32) };
            for (k, &idx) in sorted.iter().enumerate() {
                entries[idx].px = lo + (hi - lo) * (k as f32 / (n - 1.0));
            }
        }
    }
}

fn detail(c: &Connection, mid: i32) -> rusqlite::Result<Detail> {
    let sql=format!("SELECT f.home_team,f.away_team,f.home_score||' – '||f.away_score,
        f.league_slug,substr(f.kickoff_utc,1,16),coalesce(q.status,'NO JOB'),coalesce(h.state,'unchecked')
        {BASE} AND f.match_id=?");
    let (home, away, score, league, date, job, health) = c.query_row(&sql, [mid], |r| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, String>(3)?,
            r.get::<_, String>(4)?,
            r.get::<_, String>(5)?,
            r.get::<_, String>(6)?,
        ))
    })?;
    let mut st = c.prepare(
        "SELECT username,team_name,coalesce(position,''),coalesce(vpg_user_id,0),
        count(*) OVER (PARTITION BY vpg_user_id),
        coalesce(match_rating,0.0),coalesce(goals,0),coalesce(assists,0)
        FROM player_matches WHERE match_id=?
        ORDER BY position_idx,username COLLATE NOCASE",
    )?;
    let mut rosters = [Vec::new(), Vec::new()];
    let mut unresolved = 0;
    for row in st.query_map([mid], |r| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, i64>(3)?,
            r.get::<_, i64>(4)?,
            r.get::<_, f64>(5)?,
            r.get::<_, i32>(6)?,
            r.get::<_, i32>(7)?,
        ))
    })? {
        let (name, team, pos, id, n, rating_val, goals, assists) = row?;
        let side = if team == home {
            0
        } else if team == away {
            1
        } else {
            unresolved += 1;
            continue;
        };
        let unique = id > 0 && n == 1;
        if !unique {
            unresolved += 1;
        }
        let (avatar, _) = load_cached_avatar(c, &name);
        let rating = if rating_val > 0.0 { format!("{rating_val:.1}") } else { String::new() };
        rosters[side].push(RosterEntry {
            name: name.into(),
            pos: pos.into(),
            uid: if unique {
                id.to_string().into()
            } else {
                "".into()
            },
            rating: rating.into(),
            rating_val: rating_val as f32,
            goals,
            assists,
            avatar,
            px: 0.5,
            py: 0.5,
        });
    }
    for side in &mut rosters {
        layout_lineup_pitch(side);
    }
    let status = if unresolved > 0 {
        format!("{unresolved} unresolved entries    check identities")
    } else if rosters.iter().all(|r| r.len() == 11) {
        "22 unique VPG accounts".to_owned()
    } else {
        match health.as_str() {
            "unchecked" => "Incomplete local roster    awaiting VPG check".into(),
            "empty" => "VPG returned an empty lineup".into(),
            "unavailable" => "VPG unavailable    retry pending".into(),
            _ => format!("Lineup check    {}", health.replace('_', " ")),
        }
    };
    Ok(Detail {
        home,
        away,
        score,
        meta: format!(
            "{league}    {} UTC    #{mid}    {}",
            date.replace('T', " "),
            job.replace('_', " ")
        ),
        status,
        rosters,
        replay: replay(c, mid)?,
    })
}

fn player(
    c: &Connection,
    mid: i32,
    uid: i64,
) -> rusqlite::Result<(String, String, Vec<FixtureCard>)> {
    let info = c.query_row(
        "SELECT min(username),min(team_name),coalesce(min(position),'') FROM player_matches
        WHERE match_id=?1 AND vpg_user_id=?2 AND vpg_user_id>0 HAVING count(*)=1",
        params![mid, uid],
        |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
            ))
        },
    )?;
    let mut st=c.prepare("SELECT f.match_id,p.username,p.team_name,coalesce(p.position,''),f.home_team,f.away_team,
        f.home_score,f.away_score,substr(f.kickoff_utc,1,10),f.league_slug FROM player_matches p
        JOIN fixtures f USING(match_id) JOIN leagues l ON l.league_slug=f.league_slug
        WHERE p.vpg_user_id=? AND l.season=f.season AND l.sync_mode IN ('full_vod','stats_only')
        AND f.status='complete' AND f.is_forfeit=0 AND julianday(f.kickoff_utc)<=julianday('now')
        AND p.team_name IN (f.home_team,f.away_team) AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
        AND (SELECT count(*) FROM player_matches b WHERE b.match_id=p.match_id AND b.vpg_user_id=p.vpg_user_id)=1
        ORDER BY f.kickoff_utc DESC,f.match_id DESC LIMIT 20")?;
    let rows = st
        .query_map([uid], |r| {
            let id = r.get::<_, i32>(0)?;
            Ok(FixtureCard {
                mid: id,
                reviewed: id == mid,
                title: format!(
                    "{}   {} – {}   {}",
                    r.get::<_, String>(4)?,
                    r.get::<_, i32>(6)?,
                    r.get::<_, i32>(7)?,
                    r.get::<_, String>(5)?
                )
                .into(),
                detail: format!(
                    "{}    {}    {}    {}    {}",
                    r.get::<_, String>(8)?,
                    r.get::<_, String>(9)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, String>(1)?
                )
                .into(),
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    if rows.iter().all(|r| r.mid != mid)
        && !detail(c, mid)?
            .rosters
            .iter()
            .flatten()
            .any(|r| r.uid.as_str() == uid.to_string())
    {
        return Err(rusqlite::Error::QueryReturnedNoRows);
    }
    Ok((
        info.0,
        format!("VPG #{uid}    {}    Listed as {}", info.1, info.2),
        rows,
    ))
}

#[derive(Clone, Default, serde::Serialize, serde::Deserialize)]
struct Place {
    mid: i32,
    source: Option<Replay>,
    at: i32,
    uid: Option<i64>,
}
#[derive(Default)]
struct Session {
    current: Place,
    back: Vec<Place>,
}

fn show(
    u: &AppWindow,
    c: &Connection,
    state: &mut Session,
    mut target: Place,
    push: bool,
) -> rusqlite::Result<()> {
    let d = detail(c, target.mid)?;
    let changed = target.source.is_some() && d.replay != target.source;
    target.at = match &d.replay {
        Some(r) if target.source == d.replay => target.at.clamp(r.start, r.end),
        Some(r) => r.start,
        None => 0,
    };
    target.source = d.replay;
    if push && state.current.mid > 0 && state.current.mid != target.mid {
        if state.back.len() >= 32 {
            state.back.remove(0);
        }
        state.back.push(state.current.clone());
    }
    u.set_lib_mid(target.mid);
    u.set_lib_has_report(c.path().is_some_and(|db|crate::scouting_videos::catalog(std::path::Path::new(db)).reports.contains_key(&target.mid)));
    u.set_lib_home(d.home.into());
    u.set_lib_away(d.away.into());
    u.set_lib_score(d.score.into());
    u.set_lib_meta(d.meta.into());
    u.set_lib_health(d.status.into());
    if let Some(brief) = c.path().and_then(|db| crate::league_analytics::fixture_scout_brief(std::path::Path::new(db), target.mid as i64)) {
        u.set_lib_brief_probs(brief.win_probs.into());
        u.set_lib_brief_h2h(brief.h2h_summary.into());
        u.set_lib_brief_forms(format!("{}   ·   {}", brief.home_form, brief.away_form).into());
        u.set_lib_brief_danger(format!("Key threats:  {}   vs   {}", brief.home_danger, brief.away_danger).into());
        u.set_lib_brief_points(model(brief.talking_points.into_iter().map(Into::into).collect()));
    } else {
        u.set_lib_brief_probs("".into());
        u.set_lib_brief_h2h("".into());
        u.set_lib_brief_forms("".into());
        u.set_lib_brief_danger("".into());
        u.set_lib_brief_points(model(vec![]));
    }
    let [home, away] = d.rosters;
    if let Some(db_str) = c.path() {
        let missing: Vec<String> = home
            .iter()
            .chain(away.iter())
            .filter_map(|p| {
                let nm = p.name.to_string();
                if nm.is_empty() || load_cached_avatar(c, &nm).1 { None } else { Some(nm) }
            })
            .collect();
        if !missing.is_empty() {
            prefetch_lineup_avatars(std::path::PathBuf::from(db_str), u.as_weak(), target.mid, missing);
        }
    }
    u.set_lib_hosts(model(home));
    u.set_lib_visitors(model(away));
    u.set_lib_note(if changed {
        "The reviewed window changed. Check the new source.".into()
    } else {
        "".into()
    });
    u.set_lib_has_back(!state.back.is_empty());
    u.set_lib_profile(false);
    u.set_lib_points(model(
        target
            .source
            .as_ref()
            .map(Replay::passages)
            .unwrap_or_default(),
    ));
    u.set_lib_time(clock(target.at).into());
    u.set_lib_second(target.at);
    u.set_lib_video(
        target
            .source
            .as_ref()
            .map(|r| {
                format!(
                    "Twitch    {}   /   {} – {}",
                    r.vod,
                    clock(r.start),
                    clock(r.end)
                )
            })
            .unwrap_or_default()
            .into(),
    );
    if let Some(uid) = target.uid {
        match player(c, target.mid, uid) {
            Ok((name, meta, history)) => {
                u.set_lib_name(name.into());
                u.set_lib_person(meta.into());
                u.set_lib_history(model(history));
                u.set_lib_profile(true);
            }
            Err(_) => {
                target.uid = None;
                u.set_lib_note("Participant unavailable for this fixture revision.".into())
            }
        }
    }
    state.current = target;
    u.set_active_tab(7);
    u.set_queue_open(false);
    Ok(())
}

fn save_place(path: &Path, place: &Place) -> rusqlite::Result<()> {
    let payload = serde_json::to_string(place)
        .map_err(|e| rusqlite::Error::ToSqlConversionFailure(Box::new(e)))?;
    let c = Connection::open(path)?;
    c.busy_timeout(std::time::Duration::from_millis(150))?;
    c.execute_batch("CREATE TABLE IF NOT EXISTS fixture_resume(slot INTEGER PRIMARY KEY CHECK(slot=1), payload TEXT NOT NULL)")?;
    c.execute("INSERT INTO fixture_resume VALUES(1,?) ON CONFLICT(slot) DO UPDATE SET payload=excluded.payload",[payload])?;
    Ok(())
}

fn saved_place(path: &Path) -> Option<Place> {
    let c = reader(path).ok()?;
    let json: String = c
        .query_row("SELECT payload FROM fixture_resume WHERE slot=1", [], |r| {
            r.get(0)
        })
        .ok()?;
    let p: Place = serde_json::from_str(&json).ok()?;
    if p.mid <= 0
        || p.uid.is_some_and(|id| id <= 0)
        || p.source
            .as_ref()
            .is_some_and(|r| r.mid != p.mid || r.link(p.at).is_none())
    {
        return None;
    }
    Some(p)
}

fn caption(p: &Place) -> slint::SharedString {
    let mut label = format!("#{}", p.mid);
    if p.source.is_some() {
        label.push_str(&format!("    {}", clock(p.at)))
    }
    if let Some(id) = p.uid {
        label.push_str(&format!("    VPG {id}"))
    }
    label.into()
}

pub fn install(u: &AppWindow, path: &Path) {
    install_with_store(u, path, &path.with_file_name("studio-navigation.sqlite"));
}

fn install_with_store(u: &AppWindow, path: &Path, store: &Path) {
    today::install(u, path);
    let state = Rc::new(RefCell::new(Session::default()));
    let db = path.to_owned();
    let weak = u.as_weak();
    let session = state.clone();
    if let Some(place) = saved_place(store) {
        u.set_lib_saved(caption(&place))
    }
    let save_path = store.to_owned();
    let save_session = state.clone();
    let save_ui = u.as_weak();
    u.on_lib_save(move || {
        let Some(u) = save_ui.upgrade() else { return };
        let s = save_session.borrow();
        let p = &s.current;
        if p.mid <= 0 || p.mid != u.get_lib_mid() {
            return;
        }
        if save_place(&save_path, p).is_ok() {
            u.set_lib_saved(caption(p));
            u.set_lib_note("Place saved on this computer.".into());
        } else {
            u.set_lib_note("Could not save this place. Check local storage.".into())
        }
    });
    let resume_path = store.to_owned();
    let resume_db = path.to_owned();
    let resume_session = state.clone();
    let resume_ui = u.as_weak();
    u.on_lib_resume(move || {
        let Some(u) = resume_ui.upgrade() else { return };
        let Some(p) = saved_place(&resume_path) else {
            u.set_lib_note("Saved place unavailable. Check local storage.".into());
            return;
        };
        let mut s = resume_session.borrow_mut();
        if reader(&resume_db)
            .and_then(|c| {
                let query = p.mid.to_string();
                let cards = list(&c, &query, 0, 0)?;
                show(&u, &c, &mut s, p, true)?;
                u.set_lib_query(query.into());
                u.set_lib_filter(0);
                u.set_lib_page(0);
                u.set_lib_next(false);
                u.set_lib_cards(model(cards));
                Ok(())
            })
            .is_err()
        {
            u.set_lib_note("Saved fixture unavailable. Check the tracked season.".into());
        }
    });
    u.on_lib_search(move |page| {
        let Some(u) = weak.upgrade() else { return };
        let page = page.max(0);
        let result = (|| -> rusqlite::Result<()> {
            let c = reader(&db)?;
            let mut rows = list(&c, &u.get_lib_query(), u.get_lib_filter(), page)?;
            u.set_lib_next(rows.len() > PAGE as usize);
            rows.truncate(PAGE as usize);
            u.set_lib_page(page);
            let first = rows.first().map(|r| r.mid);
            u.set_lib_cards(model(rows));
            u.set_active_tab(7);
            u.set_lib_note("".into());
            if let Some(mid) = first {
                let mut s = session.borrow_mut();
                let target = if mid == s.current.mid {
                    s.current.clone()
                } else {
                    Place {
                        mid,
                        ..Default::default()
                    }
                };
                show(&u, &c, &mut s, target, false)?;
            } else {
                u.set_lib_mid(0);
                u.set_lib_profile(false);
            }
            Ok(())
        })();
        if result.is_err() {
            u.set_lib_note("Could not read the fixture library. Refresh to retry.".into());
        }
    });
    let db = path.to_owned();
    let weak = u.as_weak();
    let session = state.clone();
    u.on_lib_open(move |mid| {
        let Some(u) = weak.upgrade() else { return };
        if u.get_lib_cards().row_count() == 0 {
            u.invoke_lib_search(0);
        }
        let mut s = session.borrow_mut();
        let target = if mid == s.current.mid {
            Place {
                uid: None,
                ..s.current.clone()
            }
        } else {
            Place {
                mid,
                ..Default::default()
            }
        };
        let push = s.current.uid.is_some();
        if reader(&db)
            .and_then(|c| show(&u, &c, &mut s, target, push))
            .is_err()
        {
            u.set_status_text("Fixture unavailable for this tracked season.".into());
            u.set_lib_note("This fixture is not available in the tracked season.".into());
        }
    });
    let db = path.to_owned();
    let weak = u.as_weak();
    let session = state.clone();
    u.on_lib_participant(move |id| {
        let Some(u) = weak.upgrade() else { return };
        let Ok(uid) = id.parse::<i64>() else { return };
        let mut s = session.borrow_mut();
        let target = Place {
            uid: Some(uid),
            ..s.current.clone()
        };
        if reader(&db)
            .and_then(|c| show(&u, &c, &mut s, target, false))
            .is_err()
        {
            u.set_lib_note("Participant unavailable. Refresh the fixture.".into());
        }
    });
    let db = path.to_owned();
    let weak = u.as_weak();
    let session = state.clone();
    u.on_lib_back(move || {
        let Some(u) = weak.upgrade() else { return };
        let mut s = session.borrow_mut();
        let target = if s.current.uid.is_some() {
            Place {
                uid: None,
                ..s.current.clone()
            }
        } else if let Some(old) = s.back.pop() {
            old
        } else {
            return;
        };
        if reader(&db)
            .and_then(|c| show(&u, &c, &mut s, target, false))
            .is_err()
        {
            u.set_lib_note("The previous fixture is no longer available.".into());
        }
    });
    let db = path.to_owned();
    let weak = u.as_weak();
    u.on_lib_seek(move |at, launch| {
        let Some(u) = weak.upgrade() else { return };
        let mut s = state.borrow_mut();
        let Some(source) = s.current.source.clone() else {
            return;
        };
        if launch
            && reader(&db)
                .and_then(|c| replay(&c, source.mid))
                .ok()
                .flatten()
                .as_ref()
                != Some(&source)
        {
            u.set_lib_note("The source changed. Reopen this fixture before playback.".into());
            return;
        }
        let at = at.clamp(source.start, source.end);
        s.current.at = at;
        u.set_lib_second(at);
        u.set_lib_time(clock(at).into());
        if launch {
            if let Some(url) = source.link(at) {
                if std::process::Command::new("explorer.exe")
                    .arg(url)
                    .spawn()
                    .is_err()
                {
                    u.set_lib_note("Windows could not open the Twitch passage.".into());
                }
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn replay_links_are_scoped() {
        let mut r = Replay {
            mid: 1,
            vod: "123".into(),
            start: 20,
            end: 4000,
            evidence: String::new(),
        };
        assert_eq!(
            r.link(3672).unwrap(),
            "https://www.twitch.tv/videos/123?t=1h1m12s"
        );
        assert!(r.link(19).is_none() && r.link(4001).is_none());
        r.vod = "12/../".into();
        assert!(r.link(35).is_none());
    }

    #[test]
    #[ignore = "requires the local VPG validation database"]
    fn real_fixture_navigation() {
        use slint::platform::{
            self,
            software_renderer::{MinimalSoftwareWindow, RepaintBufferType},
            WindowAdapter,
        };
        struct Headless(Rc<MinimalSoftwareWindow>);
        impl platform::Platform for Headless {
            fn create_window_adapter(&self) -> Result<Rc<dyn WindowAdapter>, slint::PlatformError> {
                Ok(self.0.clone())
            }
        }
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let path = root.join("dist/data/vpg_intelligence.sqlite");
        let c = reader(&path).unwrap();
        let start = std::time::Instant::now();
        for filter in 0..=3 {
            let rows = list(&c, "", filter, 0).unwrap();
            assert!(!rows.is_empty());
            println!(
                "filter {} returned {} in {:?}",
                filter,
                rows.len(),
                start.elapsed()
            );
        }
        let src = replay(&c, 1658021).unwrap().unwrap();
        assert_eq!(
            src.link(5694).unwrap(),
            "https://www.twitch.tv/videos/2954983023?t=1h34m54s"
        );
        let window = MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
        platform::set_platform(Box::new(Headless(window.clone()))).unwrap();
        let u = AppWindow::new().unwrap();
        let store = root.join("validation").join("navigation-test.sqlite");
        install_with_store(&u, &path, &store);
        u.set_lib_query("Siege".into());
        u.invoke_lib_search(0);
        u.invoke_lib_open(1658021);
        assert_eq!(u.get_lib_hosts().row_count(), 11);
        assert_eq!(u.get_lib_visitors().row_count(), 11);
        assert_eq!(u.get_lib_points().row_data(1).unwrap().at, 5694);
        u.invoke_lib_seek(5694, false);
        u.show().unwrap();
        let capture = |file: &str, width: u32, height: u32| {
            window.set_size(slint::PhysicalSize::new(width, height));
            platform::update_timers_and_animations();
            let mut pixels = slint::SharedPixelBuffer::<slint::Rgb8Pixel>::new(width, height);
            window.request_redraw();
            assert!(window.draw_if_needed(|renderer| {
                renderer.render(pixels.make_mut_slice(), width as usize);
            }));
            image::save_buffer(
                root.join("validation").join(file),
                pixels.as_bytes(),
                width,
                height,
                image::ColorType::Rgb8,
            )
            .unwrap();
        };
        u.invoke_lib_save();
        u.set_active_tab(8);
        assert!(u.get_today_ours().row_count() > 0);
        let slug = u.get_today_slug();
        for (club, cards) in [
            ("Siege", u.get_today_ours()),
            (slug.as_str(), u.get_today_theirs()),
        ] {
            for card in cards.iter() {
                let valid: i32 = c
                    .query_row(
                        "SELECT count(*) FROM fixtures WHERE match_id=?1
                    AND (home_slug=?2 OR away_slug=?2) AND status='complete' AND is_forfeit=0
                    AND julianday(kickoff_utc)<=julianday('now')",
                        params![card.mid, club],
                        |r| r.get(0),
                    )
                    .unwrap();
                assert_eq!(valid, 1);
            }
        }
        for f in u.get_today_schedule().iter() {
            let valid: i32 = c
                .query_row(
                    "SELECT count(*) FROM fixtures WHERE match_id=?1 AND status='scheduled'
                AND julianday(kickoff_utc)>julianday('now')",
                    [f.mid],
                    |r| r.get(0),
                )
                .unwrap();
            assert_eq!(valid, 1);
        }
        capture("today.png", 1440, 900);
        capture("today-compact.png", 1180, 740);
        u.set_active_tab(7);
        capture("fixture-library.png", 1440, 900);
        capture("fixture-compact.png", 1180, 740);
        let entry = u.get_lib_visitors().row_data(0).unwrap();
        assert!(!entry.uid.is_empty());
        u.invoke_lib_participant(entry.uid.clone());
        assert_eq!(entry.name, u.get_lib_name());
        assert!(u.get_lib_profile());
        u.invoke_lib_save();
        assert!(!u.get_lib_saved().is_empty());
        capture("fixture-player.png", 1180, 740);
        let other = u
            .get_lib_history()
            .iter()
            .find(|r| r.mid != 1658021)
            .unwrap();
        u.invoke_lib_open(other.mid);
        assert_eq!(u.get_lib_mid(), other.mid);
        u.invoke_lib_back();
        assert_eq!(u.get_lib_mid(), 1658021);
        assert!(u.get_lib_profile());
        assert_eq!(u.get_lib_name(), entry.name);
        u.invoke_lib_back();
        assert!(!u.get_lib_profile());
        assert_eq!(u.get_lib_second(), 5694);
        u.invoke_lib_seek(0, false);
        assert_eq!(u.get_lib_second(), 4990);
        u.invoke_lib_seek(99999, false);
        assert_eq!(u.get_lib_second(), 5862);
        u.set_lib_query(entry.uid);
        u.invoke_lib_search(0);
        assert!(u.get_lib_cards().iter().any(|r| r.mid == 1658021));
        u.set_lib_query("absent-fixture-xyz".into());
        u.invoke_lib_search(0);
        assert_eq!(u.get_lib_mid(), 0);
        u.hide().unwrap();
        let reopened = AppWindow::new().unwrap();
        install_with_store(&reopened, &path, &store);
        reopened.invoke_lib_resume();
        assert_eq!(reopened.get_lib_mid(), 1658021);
        assert!(reopened.get_lib_profile());
        assert_eq!(reopened.get_lib_cards().row_data(0).unwrap().mid, 1658021);
        assert_eq!(reopened.get_lib_name(), entry.name);
        assert_eq!(reopened.get_lib_second(), 5694);
        let mut stale = saved_place(&store).unwrap();
        stale.source.as_mut().unwrap().evidence.push(' ');
        save_place(&store, &stale).unwrap();
        reopened.invoke_lib_resume();
        assert_eq!(reopened.get_lib_second(), 4990);
        assert!(reopened.get_lib_note().contains("changed"));
        stale.uid = Some(i64::MAX);
        save_place(&store, &stale).unwrap();
        reopened.invoke_lib_resume();
        assert!(!reopened.get_lib_profile());
        assert!(reopened.get_lib_note().contains("Participant unavailable"));
    }
}
