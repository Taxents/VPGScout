use crate::AppWindow;
use rusqlite::{Connection, OpenFlags};
use slint::ComponentHandle;
use std::path::{Path, PathBuf};

use crate::ReportCard;
use std::{cell::RefCell, collections::HashMap, rc::Rc};

fn key(c: &Connection, name: &str, player: bool) -> Option<String> {
    if name.trim().is_empty() {
        return None;
    }
    if player {
        crate::identity::participant(c, name).map(|id| id.to_string())
    } else {
        Some(name.trim().to_owned())
    }
}

pub fn available(db: &Path, name: &str, player: bool) -> bool {
    let Ok(c) = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return false;
    };
    let Some(k) = key(&c, name, player) else {
        return false;
    };
    let field = if player { "vpg_user_id" } else { "team_name" };
    c.query_row(&format!("SELECT EXISTS(SELECT 1 FROM player_matches WHERE {field}=?1 COLLATE NOCASE AND is_forfeit=0)"),[k], |r| r.get(0)).unwrap_or(false)
}

type History = (Vec<ReportCard>, HashMap<i32, PathBuf>);

fn feed_choices(path: &Path, mid: i32) -> rusqlite::Result<Vec<crate::ReportFeed>> {
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut st = c.prepare(include_str!("scouting_sources.sql"))?;
    let mut rows = st.query([format!("[{mid}]")])?;
    let mut result = Vec::new();
    while let Some(row) = rows.next()? {
        let Some(vod) = row.get::<_, Option<String>>(3)? else {
            continue;
        };
        let account: String = row.get(5)?;
        let caption = if account.chars().count() > 19 {
            format!("{}…", account.chars().take(18).collect::<String>())
        } else {
            account
        };
        result.push(crate::ReportFeed {
            caption: caption.into(),
            vod: vod.into(),
        });
    }
    Ok(result)
}

fn videos(c: &Connection, k: &str, player: bool) -> rusqlite::Result<HashMap<i32, Vec<String>>> {
    let field = if player { "vpg_user_id" } else { "team_name" };
    let selected: String = c.query_row(
        &format!(
            "SELECT json_group_array(DISTINCT match_id) FROM player_matches
        WHERE {field}=?1 COLLATE NOCASE AND is_forfeit=0"
        ),
        [k],
        |r| r.get(0),
    )?;
    let mut result = HashMap::new();
    let mut st = c.prepare(include_str!("scouting_sources.sql"))?;
    let mut rows = st.query([selected])?;
    while let Some(row) = rows.next()? {
        let id: i32 = row.get(0)?;
        let items = result.entry(id).or_insert_with(Vec::new);
        let Some(kind) = row.get::<_, Option<String>>(7)? else {
            continue;
        };
        let account: String = row.get(5)?;
        let source = format!(
            "{}    {}",
            if kind == "CLUB" {
                "Club feed"
            } else {
                "Player feed"
            },
            account
        );
        items.push(source);
    }
    Ok(result)
}

fn history(db: &Path, name: &str, player: bool) -> rusqlite::Result<History> {
    let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let k = key(&c, name, player).ok_or(rusqlite::Error::QueryReturnedNoRows)?;
    by_key(db, &c, &k, player)
}

fn by_key(db: &Path, c: &Connection, k: &str, player: bool) -> rusqlite::Result<History> {
    let book = crate::scouting_videos::catalog(db);
    let broadcasts = videos(c, k, player).ok();
    let requests = crate::scouting_queue::pending(&crate::scouting_queue::library(db))
        .unwrap_or_default();
    let field = if player {
        "p.vpg_user_id"
    } else {
        "p.team_name"
    };
    let clock = if crate::identity::has_clock(c) {
        "coalesce(datetime(f.kickoff_utc),datetime(p.match_date))"
    } else {
        "datetime(p.match_date)"
    };
    let audits = c
        .query_row(
            "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE name='studio_fixture_health')",
            [],
            |r| r.get::<_, bool>(0),
        )
        .unwrap_or(false);
    let audit = if audits {
        "(SELECT reason FROM studio_fixture_health q WHERE q.match_id=p.match_id)"
    } else {
        "NULL"
    };
    let mut query = c.prepare(&format!("SELECT p.match_id, coalesce(substr(datetime(max({clock}),'localtime'),1,16)||' local','Date unknown'), min(p.team_name),
        coalesce(min(p.opponent),'Unknown opponent'), coalesce(min(p.position),'Unspecified'),
        max(p.match_rating), count(*), count(distinct p.team_name), f.home_team, f.away_team,{audit}
        FROM player_matches p LEFT JOIN fixtures f ON f.match_id=p.match_id
        WHERE {field}=?1 COLLATE NOCASE AND p.is_forfeit=0
        GROUP BY p.match_id ORDER BY max({clock}) DESC, p.match_id DESC"))?;
    let mut rows = query.query([&k])?;
    let mut cards = Vec::new();
    let mut files = HashMap::new();
    while let Some(r) = rows.next()? {
        let id: i32 = r.get(0)?;
        let date: String = r.get(1)?;
        let team: String = r.get(2)?;
        let opponent: String = r.get(3)?;
        let role: String = r.get(4)?;
        let rating: Option<f64> = r.get(5)?;
        let count: i64 = r.get(6)?;
        let side = match (
            r.get::<_, Option<String>>(8)?,
            r.get::<_, Option<String>>(9)?,
        ) {
            (Some(h), Some(a)) if h != a && h == team => Some("home"),
            (Some(h), Some(a)) if h != a && a == team => Some("away"),
            _ => None,
        };
        let ambiguous = (player && count != 1) || r.get::<_, i64>(7)? != 1 || side.is_none();
        let report = book.reports.get(&id);
        let file = if player {
            format!("player-{k}.html")
        } else {
            format!("{}.html", side.unwrap_or_default())
        };
        let target = if ambiguous {
            None
        } else {
            report.and_then(|e| e.path(&file))
        };
        let linked = target.is_some();
        if let Some(target) = target {
            files.insert(id, target);
        }
        let issue: Option<String> = r.get(10)?;
        let available = broadcasts.as_ref().and_then(|b| b.get(&id));
        let feeds = available.map(Vec::as_slice).unwrap_or_default();
        let pending = requests.contains(&id);
        let sources = if ambiguous || issue.is_some() {
            -1
        } else if broadcasts.is_some() && available.is_none() {
            -2
        } else {
            feeds.len() as i32
        };
        let status = if ambiguous {
            "Check lineup".to_owned()
        } else if linked {
            match report.and_then(|e| e.count(k, player)) {
                Some(0) if player => "Video    No personal link".into(),
                Some(n) if player => format!(
                    "Video    {n} possible player link{}",
                    if n == 1 { "" } else { "s" }
                ),
                Some(n) => format!("Video    {n} team moments"),
                None => "Video report".into(),
            }
        } else if pending {
            "Queued for analysis".into()
        } else if sources == -2 {
            "Needs a completed lineup".into()
        } else if sources < 0 {
            "Check fixture before analysis".into()
        } else if let [feed] = feeds {
            feed.to_owned()
        } else if !feeds.is_empty() {
            format!("{} possible broadcasts", feeds.len())
        } else {
            "No linked recording".into()
        };
        let info = if ambiguous {
            "Unresolved".to_owned()
        } else if let Some(issue) = issue {
            format!("Withheld    {issue}")
        } else if player {
            let grade = rating
                .filter(|x| *x > 0. && *x <= 10.)
                .map(|x| format!("VPG {x:.1}"))
                .unwrap_or_else(|| "Rating unavailable".into());
            format!("{role}    {grade}")
        } else {
            format!("{count} lineup entries")
        };
        cards.push(ReportCard {
            mid: id,
            reviewed: linked,
            sources,
            pending,
            title: format!("{date}   {team} vs {opponent}").into(),
            detail: format!("{info}    {status}    #{id}").into(),
        });
    }
    cards.sort_by_key(|card| {
        (
            !card.reviewed,
            !card.pending && card.sources <= 0,
            card.sources < 0,
        )
    });
    Ok((cards, files))
}

#[derive(Debug)]
struct Choice {
    key: String,
    player: bool,
    title: String,
    detail: String,
}

fn rank(name: &str, q: &str) -> Option<u8> {
    let value = name.to_lowercase();
    if value == q {
        return Some(0);
    }
    if value.starts_with(q) {
        return Some(1);
    }
    if value.contains(q) {
        return Some(2);
    }
    if q.chars().count() < 4 {
        return None;
    }
    let (a, b) = (
        value.chars().collect::<Vec<_>>(),
        q.chars().collect::<Vec<_>>(),
    );
    if a.len().abs_diff(b.len()) > 1 {
        return None;
    }
    let (mut i, mut j, mut edits) = (0, 0, 0);
    while i < a.len() && j < b.len() {
        if a[i] == b[j] {
            i += 1;
            j += 1;
            continue;
        }
        edits += 1;
        if edits > 1 {
            return None;
        }
        if a.len() >= b.len() {
            i += 1
        }
        if b.len() >= a.len() {
            j += 1
        }
    }
    (edits + a.len() - i + b.len() - j <= 1).then_some(3)
}

fn choices(c: &Connection, raw: &str) -> rusqlite::Result<Vec<Choice>> {
    let q = raw.trim().to_lowercase();
    if q.is_empty() {
        return Ok(vec![]);
    }
    let id = q
        .strip_prefix('#')
        .unwrap_or(&q)
        .parse::<i64>()
        .ok()
        .filter(|v| *v > 0);
    let aliases = if crate::identity::installed(c) {
        " UNION SELECT vpg_user_id,handle FROM studio_aliases "
    } else {
        ""
    };
    let time = if crate::identity::has_clock(c) {
        "coalesce(datetime(f.kickoff_utc),datetime(p.match_date))"
    } else {
        "datetime(p.match_date)"
    };
    let mut query=c.prepare(&format!("WITH names AS (
        SELECT vpg_user_id,username FROM player_matches WHERE is_forfeit=0
        UNION SELECT vpg_user_id,username FROM player_meta {aliases}
    ), latest AS (
        SELECT p.vpg_user_id,p.username,p.team_name,substr({time},1,10) AS match_date,
               row_number() OVER(PARTITION BY p.vpg_user_id ORDER BY {time} DESC,p.match_id DESC,p.username) AS n
        FROM player_matches p LEFT JOIN fixtures f USING(match_id) WHERE p.is_forfeit=0 AND p.vpg_user_id>0
    ) SELECT n.vpg_user_id,n.username,l.username,l.team_name,l.match_date
        FROM names n JOIN latest l ON n.vpg_user_id=l.vpg_user_id AND l.n=1
        WHERE n.username IS NOT NULL ORDER BY n.vpg_user_id,n.username"))?;
    let mut rows = query.query([])?;
    let mut found = Vec::new();
    while let Some(row) = rows.next()? {
        let uid: i64 = row.get(0)?;
        let handle: String = row.get(1)?;
        let current: String = row.get(2)?;
        let Some(score) = (if id == Some(uid) {
            Some(0)
        } else {
            rank(&handle, &q).map(|s| s + 1)
        }) else {
            continue;
        };
        let club: String = row.get(3)?;
        let date = row.get::<_, Option<String>>(4)?.unwrap_or_default();
        let alias = if handle != current && score > 0 {
            format!("    matched {handle}")
        } else {
            String::new()
        };
        found.push((
            score,
            Choice {
                key: uid.to_string(),
                player: true,
                title: format!("{current}    VPG {uid}"),
                detail: format!("{club}    {date}{alias}"),
            },
        ));
    }
    let mut clubs = c.prepare(&format!(
        "SELECT p.team_name,count(distinct p.match_id),substr(max({time}),1,10)
        FROM player_matches p LEFT JOIN fixtures f USING(match_id)
        WHERE p.is_forfeit=0 AND p.team_name IS NOT NULL GROUP BY p.team_name"
    ))?;
    let mut rows = clubs.query([])?;
    while let Some(row) = rows.next()? {
        let club: String = row.get(0)?;
        let Some(score) = rank(&club, &q) else {
            continue;
        };
        let count: i64 = row.get(1)?;
        let last = row.get::<_, Option<String>>(2)?.unwrap_or_default();
        found.push((
            score + 1,
            Choice {
                key: club.clone(),
                player: false,
                title: club,
                detail: format!("Club    {count} fixtures    {last}"),
            },
        ));
    }
    found.sort_by(|a, b| (a.0, &a.1.title).cmp(&(b.0, &b.1.title)));
    let mut seen = std::collections::HashSet::new();
    Ok(found
        .into_iter()
        .map(|(_, x)| x)
        .filter(|x| seen.insert((x.player, x.key.clone())))
        .take(100)
        .collect())
}

fn display(u: &AppWindow, title: &str, cards: Vec<ReportCard>, n: usize) {
    let count = cards
        .iter()
        .filter(|x| !x.reviewed && !x.pending && x.sources == 1)
        .take(3)
        .count();
    u.set_next_reports(count as i32);
    let noun = |n: usize| if n == 1 { "" } else { "s" };
    u.set_appearance_title(
        format!(
            "{title}    {} fixture{}    {n} report{}",
            cards.len(),
            noun(cards.len()),
            noun(n)
        )
        .into(),
    );
    u.set_appearances(slint::ModelRc::new(slint::VecModel::from(cards)));
    u.set_choosing_appearance(false);
    u.set_appearances_visible(true);
}

pub fn install(ui: &AppWindow, db: &Path) {
    use slint::Model;
    let weak = ui.as_weak();
    let db = db.to_owned();
    let files = Rc::new(RefCell::new(HashMap::new()));
    let selected = Rc::new(RefCell::new(None::<(String, bool, String)>));
    let selected_ui = selected.clone();
    let selected_db = db.clone();
    let selected_files = files.clone();
    let visible = ui.as_weak();
    ui.on_refresh_history(move || {
        let Some(u) = visible.upgrade() else { return };
        if !u.get_appearances_visible() || u.get_choosing_appearance() {
            return;
        }
        let current = selected_ui.borrow();
        let Some((id, person, title)) = current.as_ref() else {
            return;
        };
        if let Ok((cards, paths)) =
            Connection::open_with_flags(&selected_db, OpenFlags::SQLITE_OPEN_READ_ONLY)
                .and_then(|c| by_key(&selected_db, &c, id, *person))
        {
            display(&u, title, cards, paths.len());
            *selected_files.borrow_mut() = paths;
        }
    });
    let queue = crate::scouting_queue::library(&db);
    let feed_db = db.clone();
    let feed_ui = ui.as_weak();
    ui.on_source_choices(move |mid| {
        let Some(u) = feed_ui.upgrade() else { return };
        let feeds = feed_choices(&feed_db, mid).unwrap_or_default();
        u.set_source_for(mid.to_string().into());
        u.set_linked_feeds(slint::ModelRc::new(slint::VecModel::from(feeds)));
    });
    let job_ui = ui.as_weak();
    let job_db = queue.clone();
    ui.on_edit_import(move |id| {
        let Some(u) = job_ui.upgrade() else { return };
        let Some([mid, vod, start, duration, home, away]) =
            crate::scouting_queue::editable(&job_db, id)
        else {
            u.set_report_status("This request is no longer available for editing.".into());
            return;
        };
        u.invoke_source_choices(mid.parse().unwrap_or_default());
        u.set_intake_mid(mid.into());
        u.set_intake_vod(vod.into());
        u.set_intake_start(start.into());
        u.set_intake_length(duration.into());
        u.set_intake_home(home.into());
        u.set_intake_away(away.into());
        u.set_source_options(true);
        u.set_import_tools(true);
        u.set_show_jobs(false);
        u.set_report_status(
            "Check the source details, then choose Analyse VOD to queue a new attempt.".into(),
        );
    });
    let batch_ui = ui.as_weak();
    ui.on_queue_recent(move || {
        let Some(u) = batch_ui.upgrade() else { return };
        let rows = u.get_appearances();
        let ids = rows
            .iter()
            .filter(|r| !r.reviewed && !r.pending && r.sources == 1)
            .take(3)
            .map(|r| r.mid)
            .collect::<Vec<_>>();
        let message = match crate::scouting_queue::next_matches(&queue, &ids) {
            Ok(0) => "These fixtures are already queued.".to_string(),
            Ok(1) => "One fixture queued. Open Jobs to follow progress.".to_string(),
            Ok(n) => format!("{n} fixtures queued. Open Jobs to follow progress."),
            Err(_) => "Could not save this batch. The previous queue is unchanged.".to_string(),
        };
        u.set_report_status(message.into());
        crate::scouting_queue::refresh(&u, &queue);
        u.invoke_refresh_history();
    });
    let links = files.clone();
    let lookup_db = db.clone();
    let library_db = db.clone();
    let library = files.clone();
    let library_ui = ui.as_weak();
    let library_selection = selected.clone();
    ui.on_show_video_library(move || {
        let Some(u) = library_ui.upgrade() else {
            return;
        };
        *library_selection.borrow_mut() = None;
        u.set_next_reports(0);
        u.set_show_jobs(false);
        crate::scouting_videos::invalidate();
        let book = crate::scouting_videos::catalog(&library_db);
        let mut paths = library.borrow_mut();
        paths.clear();
        let cards = book
            .all()
            .into_iter()
            .map(|(card, link)| {
                paths.insert(card.mid, link);
                card
            })
            .collect::<Vec<_>>();
        u.set_appearance_title(format!("Match reports    {} indexed", cards.len()).into());
        u.set_import_tools(cards.is_empty());
        u.set_appearances(slint::ModelRc::new(slint::VecModel::from(cards)));
        u.set_choosing_appearance(false);
        u.set_appearances_visible(true);
    });
    let history_selection = selected.clone();
    ui.on_open_evidence(move |player| {
        let Some(u) = weak.upgrade() else { return };
        let name = if player {
            u.get_d_username()
        } else {
            u.get_club_name()
        };
        links.borrow_mut().clear();
        u.set_import_tools(false);
        u.set_show_jobs(false);
        u.set_choosing_appearance(false);
        match history(&db, &name, player) {
            Ok((cards, paths)) if !cards.is_empty() => {
                *history_selection.borrow_mut() =
                    Connection::open_with_flags(&db, OpenFlags::SQLITE_OPEN_READ_ONLY)
                        .ok()
                        .and_then(|c| key(&c, &name, player))
                        .map(|k| (k, player, name.to_string()));
                display(&u, &name, cards, paths.len());
                *links.borrow_mut() = paths;
            }
            _ => u.set_status_text(
                "Fixture history unavailable. Check the participant and lineup.".into(),
            ),
        }
    });
    let options = Rc::new(RefCell::new(Vec::new()));
    let results = options.clone();
    let weak = ui.as_weak();
    let search_db = lookup_db.clone();
    ui.on_search_history(move || {
        let Some(u) = weak.upgrade() else { return };
        let q = u.get_scout_query();
        if q.trim().is_empty() {
            u.set_status_text("Enter a player, club or VPG ID.".into());
            return;
        }
        u.set_import_tools(false);
        let found = Connection::open_with_flags(&search_db, OpenFlags::SQLITE_OPEN_READ_ONLY)
            .and_then(|c| {
                let mut options = choices(&c, &q)?;
                let book = crate::scouting_videos::catalog(&search_db);
                for (id, alias) in book.aliases() {
                    if !alias.trim().eq_ignore_ascii_case(q.trim())
                        || options.iter().any(|x| x.player && x.key == id.to_string())
                    {
                        continue;
                    }
                    if let Some(mut item) = choices(&c, &id.to_string())?
                        .into_iter()
                        .find(|x| x.player && x.key == id.to_string())
                    {
                        item.detail = format!("Possible lobby handle {alias}    {}", item.detail);
                        options.insert(0, item);
                    }
                }
                Ok(options)
            });
        let Ok(found) = found else {
            u.set_status_text("Could not read the local lineup index.".into());
            return;
        };
        let cards = found
            .iter()
            .enumerate()
            .map(|(i, x)| ReportCard {
                mid: i as i32,
                title: x.title.as_str().into(),
                detail: x.detail.as_str().into(),
                reviewed: true,
                ..Default::default()
            })
            .collect::<Vec<_>>();
        u.set_next_reports(0);
        u.set_show_jobs(false);
        u.set_appearance_title(format!("{}    {} local results", q, cards.len()).into());
        *results.borrow_mut() = found;
        u.set_appearances(slint::ModelRc::new(slint::VecModel::from(cards)));
        u.set_choosing_appearance(true);
        u.set_appearances_visible(true);
    });
    let weak = ui.as_weak();
    ui.on_open_appearance(move |id| {
        let Some(u) = weak.upgrade() else { return };
        if u.get_choosing_appearance() {
            let choices = options.borrow();
            let Some(x) = choices.get(id as usize) else {
                return;
            };
            let result = Connection::open_with_flags(&lookup_db, OpenFlags::SQLITE_OPEN_READ_ONLY)
                .and_then(|c| by_key(&lookup_db, &c, &x.key, x.player));
            if let Ok((cards, paths)) = result {
                *selected.borrow_mut() = Some((x.key.clone(), x.player, x.title.clone()));
                display(&u, &x.title, cards, paths.len());
                *files.borrow_mut() = paths;
            } else {
                u.set_report_status("Unable to read fixture history.".into())
            }
            return;
        }
        if let Some(path) = files.borrow().get(&id) {
            if path.extension().is_some_and(|s|s=="npz") {
                if let Some(u)=weak.upgrade() {u.invoke_open_fixture_report(id);}
                return;
            }
            if crate::scouting_videos::open_report(&lookup_db, path) {
                return;
            }
        }
        if let Some(u) = weak.upgrade() {
            u.set_status_text("Report unavailable. Refresh fixture history.".into());
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn alias_transfer_missing_and_conflict() {
        let dir = std::env::temp_dir().join(format!(
            "siege-history-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("test.sqlite");
        let c = Connection::open(&db).unwrap();
        c.execute_batch(
            "CREATE TABLE fixtures(match_id,home_team,away_team);
          CREATE TABLE player_meta(username,vpg_user_id);
          CREATE TABLE player_matches(match_id,match_date,team_name,opponent,position,
            match_rating,username,vpg_user_id INTEGER,is_forfeit);
          INSERT INTO fixtures VALUES(1,'A','B'),(2,'C','D'),(3,'E','F');
          INSERT INTO player_matches VALUES
            (1,'2026-01-01','A','B','CM',0,'old',12,0),
            (2,'2026-01-02','D','C','CB',8.5,'new',12,0),
            (3,'2026-01-03','E','F','CB',7.0,'new',12,0),
            (3,'2026-01-03','F','E','CM',6.0,'new',12,0);",
        )
        .unwrap();
        let (cards, files) = history(&db, "old", true).unwrap();
        assert_eq!(cards.len(), 3);
        assert!(files.is_empty());
        let by_fixture = |mid| cards.iter().find(|r| r.mid == mid).unwrap();
        assert!(by_fixture(3).detail.contains("Check lineup"));
        assert!(by_fixture(3).sources < 0 && !by_fixture(3).reviewed);
        assert!(by_fixture(2).title.contains("D vs C"));
        assert!(by_fixture(1).detail.contains("Rating unavailable"));
        c.execute("INSERT INTO player_meta VALUES('old',13)", [])
            .unwrap();
        assert!(!available(&db, "old", true));
        assert_eq!(choices(&c, "#12").unwrap()[0].key, "12");
        assert_eq!(choices(&c, "old").unwrap()[0].key, "12");
        c.execute(
            "INSERT INTO player_matches VALUES(1,'2026-01-01','A','B','ST',7,'old',13,0)",
            [],
        )
        .unwrap();
        assert_eq!(choices(&c, "old").unwrap().len(), 2);
        assert_eq!(rank("Néxo", "néxa"), Some(3));
        assert_eq!(rank("ABC", "xyz"), None);
        drop(c);
        std::fs::remove_file(db).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }

    #[test]
    #[ignore = "Requires registered Casa Pia fixture"]
    fn registered_profiles() {
        let db = Path::new("dist/data/vpg_intelligence.sqlite");
        let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let mut query = c
            .prepare(
                "SELECT DISTINCT vpg_user_id, team_name FROM player_matches
            WHERE match_id=1654178 AND is_forfeit=0",
            )
            .unwrap();
        let mut rows = query.query([]).unwrap();
        let mut seen = 0;
        while let Some(row) = rows.next().unwrap() {
            let id: i64 = row.get(0).unwrap();
            let club: String = row.get(1).unwrap();
            assert!(by_key(db, &c, &id.to_string(), true).unwrap().1[&1654178]
                .ends_with(format!("player-{id}.html")));
            assert!(history(db, &club, false).unwrap().1.contains_key(&1654178));
            seen += 1;
        }
        assert_eq!(seen, 22);
    }

    #[test]
    #[ignore = "Requires local fixture reports"]
    fn local_profiles() {
        let db = Path::new("dist/data/vpg_intelligence.sqlite");
        let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let hits = choices(&c, "378892").unwrap();
        assert_eq!(hits[0].key, "378892");
        let files = by_key(db, &c, &hits[0].key, true).unwrap().1;
        // The local catalogue grows. Keep the known returns as regressions
        // and independently reconcile the rest with the registered lineups.
        for mid in [1654147, 1654168, 1654206, 1654214, 1664572, 1664581] {
            assert!(files[&mid].ends_with("player-378892.html"));
        }
        let book = crate::scouting_videos::catalog(db);
        let active: Vec<i32> = book.reports.keys().copied().collect();
        let ids = serde_json::to_string(&active).unwrap();
        let expected: usize = c.query_row(
            "SELECT count(DISTINCT match_id) FROM player_matches
             WHERE match_id IN (SELECT value FROM json_each(?1))
             AND is_forfeit=0 AND vpg_user_id=378892",
            [&ids], |r| r.get(0)
        ).unwrap();
        assert_eq!(files.len(), expected);
        assert!(choices(&c, "Noir Nexo")
            .unwrap()
            .iter()
            .any(|x| !x.player && x.key == "Noir Nexo"));
        let mut query = c
            .prepare(
                "SELECT username, team_name, vpg_user_id, match_id FROM player_matches
            WHERE match_id IN (SELECT value FROM json_each(?1)) AND is_forfeit=0",
            )
            .unwrap();
        let mut seen = 0;
        let mut rows = query.query([&ids]).unwrap();
        while let Some(row) = rows.next().unwrap() {
            let username: String = row.get(0).unwrap();
            let club: String = row.get(1).unwrap();
            let id: i64 = row.get(2).unwrap();
            let mid: i32 = row.get(3).unwrap();
            assert!(history(db, &club, false).unwrap().1.contains_key(&mid));
            if crate::identity::participant(&c, &username) == Some(id) {
                assert!(history(db, &username, true).unwrap().1[&mid]
                    .ends_with(format!("player-{id}.html")));
            } else {
                assert!(history(db, &username, true).is_err());
                assert!(by_key(db, &c, &id.to_string(), true).unwrap().1[&mid]
                    .ends_with(format!("player-{id}.html")));
            }
            seen += 1;
        }
        assert_eq!(seen, 22 * active.len());
        println!("Verified {seen} player and club links across {} fixtures", active.len());
        assert!(history(db, "../", true).is_err());
    }
}
