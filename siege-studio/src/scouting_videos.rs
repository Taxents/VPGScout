//! An offline directory of private review candidates. Scores, user notes and
//! approved observations never come from these summaries. Evidence links use
//! a verified, pinned match report, including after a new replay is promoted.
#[path="scouting_observations.rs"]
mod observations;
pub use observations::{season_heatmap, Profile};
pub fn roster_matches(c:&Connection,mid:i32,hash:&str)->bool{
    observations::valid_roster(c,mid,hash).unwrap_or(false)
}
use crate::AppWindow;
use ring::digest::{digest, SHA256};
use rusqlite::{Connection, OpenFlags};
use serde::Deserialize;
use slint::ComponentHandle;
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap};
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::{Duration, Instant, SystemTime};

pub(crate) fn sha(bytes: &[u8]) -> String {
    digest(&SHA256, bytes)
        .as_ref()
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

fn hex(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
}

fn read_small(p: &Path, max: u64) -> Option<Vec<u8>> {
    let m = p.symlink_metadata().ok()?;
    if !m.is_file() || m.len() > max {
        return None;
    }
    std::fs::read(p).ok()
}

#[derive(Deserialize, Debug)]
struct Manifest {
    fixture: i32,
    revision: String,
    key: String,
    files: HashMap<String, String>,
}

#[derive(Deserialize, Debug)]
pub struct Example {
    id: i32,
    title: String,
    detail: String,
    cue: Option<String>,
}

#[derive(Deserialize, Debug)]
pub struct Participant {
    side: usize,
    role: String,
    name: String,
    pub count: u32,
    top: Vec<Example>,
    #[serde(default)]
    aliases: Vec<String>,
    #[serde(default)]
    withdrawn: bool,
    focus: Option<RoleEvidence>,
    detail: Option<CandidateDetail>,
}

#[derive(Deserialize, Debug)]
struct RoleEvidence {
    role:String,
    major:Vec<Major>,
    events:Vec<serde::de::IgnoredAny>,
}

#[derive(Deserialize,Debug)]
struct Major { title:String,kind:String,at:i32,clock:Option<u32> }

#[derive(Deserialize,Debug)]
struct CandidateDetail {
    version: u32,
    state: String,
    actions: Vec<Action>,
    positions: Vec<serde::de::IgnoredAny>,
}

#[derive(Deserialize, Debug)]
struct Action {
    id: i32,
    uid: i64,
    group: String,
    outcome: Option<String>,
    proof: Proof,
}

#[derive(Deserialize, Debug)]
struct Proof {
    cue: String,
    offset: i32,
    readings: u32,
    #[serde(rename = "textAt")]
    text_at: bool,
}

impl Participant {
    fn observed_count(&self) -> u32 {
        if self.withdrawn { return 0; }
        self.examples().max(u32::from(self.focus.as_ref().is_some_and(|p|!p.events.is_empty())))
    }

    fn examples(&self) -> u32 {
        self.detail
            .as_ref()
            .map_or(self.count, |d| d.actions.len() as u32)
    }

    fn validate_examples(&self, uid: i64, moments: u32) -> bool {
        let Some(d) = &self.detail else { return true };
        let mut ids = std::collections::HashSet::new();
        d.version == 1
            && d.state == "candidate"
            && self.examples() <= self.count
            && d.actions.iter().all(|a| {
                a.uid == uid
                    && a.id >= 0
                    && (a.id as u32) < moments
                    && ids.insert(a.id)
                    && a.proof.readings >= 2
                    && !a.proof.cue.is_empty()
                    && (!a.proof.text_at
                        || (a.proof.offset == 0
                            && matches!(
                                a.proof.cue.as_str(),
                                "text" | "handle" | "shirt" | "nickname"
                            )))
                    && matches!(
                        (a.group.as_str(), a.outcome.as_deref()),
                        ("control", Some("teammate" | "opponent" | "unclear"))
                            | ("support" | "defence", None)
                    )
            })
            && self.top.iter().all(|e| {
                d.actions
                    .iter()
                    .any(|a| a.id == e.id && e.cue.as_deref() == Some(a.proof.cue.as_str()))
            })
    }
}

#[derive(Deserialize, Debug)]
struct Team {
    name: String,
    count: u32,
}

#[derive(Deserialize, Debug)]
struct Summary {
    fixture: i32,
    revision: String,
    schema: i32,
    date: String,
    score: [i32; 2],
    clubs: [Team; 2],
    players: BTreeMap<i64, Participant>,
    moments: u32,
    with_player: u32,
    publication: bool,
    live: u32,
    complete: u32,
    fps: u32,
}

#[derive(Debug)]
pub struct Entry {
    pub league: String,
    season:String,
    folder: PathBuf,
    manifest: Manifest,
    summary: Option<Summary>,
}

impl Entry {
    fn load(folder: &Path, fixture: i32, c: &Connection) -> Option<Self> {
        let rec: Manifest =
            serde_json::from_slice(&read_small(&folder.join("refresh.json"), 256 * 1024)?).ok()?;
        if rec.fixture != fixture
            || !hex(&rec.revision)
            || !hex(&rec.key)
            || !hex(rec.files.get("index.html")?)
            || !folder.join("index.html").is_file()
        {
            return None;
        }
        let summary = if let Some(expected) = rec.files.get("insights.json") {
            let raw = read_small(&folder.join("insights.json"), 1024 * 1024)?;
            if &sha(&raw) != expected {
                return None;
            }
            let s: Summary = serde_json::from_slice(&raw).ok()?;
            if !matches!(s.schema, 2 | 3)
                || s.publication
                || s.fixture != fixture
                || s.revision != rec.revision
                || s.live == 0
                || s.live < s.complete
                || s.fps != 6
                || s.players.len() != 22
                || s.with_player > s.moments
                || s.moments > 200_000
                || s.clubs[0].name == s.clubs[1].name
            {
                return None;
            }
            let meta = c
                .query_row(
                    "SELECT home_team,away_team,home_score,away_score,date(kickoff_utc)
                FROM fixtures WHERE match_id=?1 AND is_forfeit=0 AND status='complete'",
                    [fixture],
                    |r| {
                        Ok((
                            [r.get::<_, String>(0)?, r.get::<_, String>(1)?],
                            [r.get::<_, i32>(2)?, r.get::<_, i32>(3)?],
                            r.get::<_, String>(4)?,
                        ))
                    },
                )
                .ok()?;
            if s.date != meta.2
                || s.score != meta.1
                || s.clubs.iter().zip(&meta.0).any(|(t, name)| t.name != *name)
            {
                return None;
            }
            let mut query = c
                .prepare(
                    "SELECT vpg_user_id,team_name,position,username FROM player_matches
                    WHERE match_id=?1 AND is_forfeit=0",
                )
                .ok()?;
            let mut line = query.query([fixture]).ok()?;
            let mut seen = std::collections::HashSet::new();
            let mut side = [0; 2];
            while let Some(row) = line.next().ok()? {
                let uid: i64 = row.get(0).ok()?;
                let item = s.players.get(&uid)?;
                if uid <= 0
                    || !seen.insert(uid)
                    || item.side > 1
                    || row.get::<_, String>(1).ok()? != s.clubs[item.side].name
                    || row.get::<_, String>(2).ok()? != item.role
                    || row.get::<_, String>(3).ok()? != item.name
                    || item.count > s.moments
                    || !item.validate_examples(uid, s.moments)
                    || item.top.len() > 3
                    || item.top.len() > item.count as usize
                    || (item.count > 0 && item.top.is_empty())
                    || item.top.iter().any(|e| {
                        e.id < 0
                            || e.id >= s.moments as i32
                            || e.title.len() > 180
                            || e.detail.len() > 2048
                    })
                {
                    return None;
                }
                side[item.side] += 1;
            }
            if side != [11, 11] || s.players.values().map(|p| p.count).sum::<u32>() != s.with_player
            {
                return None;
            }
            Some(s)
        } else {
            None
        };
        Some(Self {
            season:c.query_row("SELECT season FROM fixtures WHERE match_id=?1",[fixture],|r|r.get(0)).unwrap_or_default(),
            league:c.query_row("SELECT league_slug FROM fixtures WHERE match_id=?1",[fixture],
                |r|r.get(0)).unwrap_or_default(),
            folder: folder.to_owned(),
            manifest: rec,
            summary,
        })
    }

    pub fn path(&self, name: &str) -> Option<PathBuf> {
        if self.summary.as_ref().is_some_and(|s|s.schema==3){
            let s=self.summary.as_ref()?;
            if !matches!(name,"index.html"|"home.html"|"away.html"){
                let uid=name.strip_prefix("player-")?.strip_suffix(".html")?.parse::<i64>().ok()?;
                if s.players.get(&uid)?.withdrawn{return None;}
            }
            return Some(self.folder.join(format!("{}.npz",self.manifest.revision)));
        }
        let hash = self.manifest.files.get(name)?;
        if !hex(hash) || !name.ends_with(".html") || name.contains(['/', '\\', ':']) {
            return None;
        }
        let target = self.folder.join(name);
        (sha(&read_small(&target, 32 * 1024)?) == *hash).then_some(target)
    }

    pub fn count(&self, k: &str, player: bool) -> Option<u32> {
        let s = self.summary.as_ref()?;
        if player {
            Some(s.players.get(&k.parse().ok()?)?.examples())
        } else {
            Some(
                s.clubs
                    .iter()
                    .find(|t| t.name.eq_ignore_ascii_case(k))?
                    .count,
            )
        }
    }

    fn destination(&self, fragment: String) -> Option<String> {
        let p = self
            .folder
            .join("history")
            .join(&self.manifest.key)
            .join("index.html");
        let p = if p.is_file() {
            p
        } else {
            self.folder.join("index.html")
        };
        if sha(&read_small(&p, 128 * 1024 * 1024)?) != *self.manifest.files.get("index.html")? {
            return None;
        }
        local_url(&p, &fragment)
    }
}

fn local_url(path: &Path, fragment: &str) -> Option<String> {
    if !path.is_file() || path.extension()?.to_str()? != "html" {
        return None;
    }
    let path = std::path::absolute(path).ok()?;
    let mut url = url::Url::from_file_path(path).ok()?;
    if url.host_str().is_some_and(|s| !s.is_empty()) {
        return None;
    }
    if !fragment.is_empty() {
        url.set_fragment(Some(fragment));
    }
    Some(url.to_string())
}

#[derive(Default, Debug)]
pub struct Catalog {
    observed:observations::Index,
    current_season: String,
    pub reports: BTreeMap<i32, Entry>,
    coverage: BTreeMap<i64, u32>,
    role_counts: HashMap<String, BTreeMap<i64, u32>>,
}

type Stamp = (PathBuf, Option<SystemTime>, u64);
struct Cached {
    path: PathBuf,
    checked: Instant,
    version:Option<(i64,i64,i64)>,
    stamps: Vec<Stamp>,
    book: Rc<Catalog>,
}
thread_local! { static CACHED:RefCell<Option<Cached>>=const {RefCell::new(None)}; }

fn fingerprint(db: &Path) -> Vec<Stamp> {
    let mut paths = Vec::new();
    let mut add = |p: PathBuf| {
        if let Ok(m) = p.metadata() {
            paths.push((p, m.modified().ok(), m.len()));
        }
    };
    add(db.to_owned());
    add(db.with_file_name("scouting-dossiers").join("observations.json"));
    let mut wal = db.as_os_str().to_owned();
    wal.push("-wal");
    add(PathBuf::from(wal));
    if let Ok(dirs) = std::fs::read_dir(db.with_file_name("scouting-evidence")) {
        for folder in dirs.flatten() {
            if folder.file_type().is_ok_and(|t| t.is_dir())
                && folder.file_name().to_string_lossy().parse::<i32>().is_ok()
            {
                for name in ["refresh.json", "insights.json", "index.html"] {
                    add(folder.path().join(name));
                }
            }
        }
    }
    paths.sort_unstable();
    paths
}

impl Catalog {
    pub fn all(&self) -> Vec<(crate::ReportCard, PathBuf)> {
        let mut out = Vec::new();
        for (&id, entry) in &self.reports {
            let Some(s) = entry.summary.as_ref() else {
                continue;
            };
            let title = format!(
                "{}   {}   {} – {}   {}",
                s.date, s.clubs[0].name, s.score[0], s.score[1], s.clubs[1].name
            );
            let detail=format!("{} plays    {} player links    {:.1}% supported including estimates    #{id}",
                s.moments,s.with_player,100.*f64::from(s.complete)/f64::from(s.live));
            out.push((
                crate::ReportCard {
                    mid: id,
                    reviewed: true,
                    title: title.into(),
                    detail: detail.into(),
                    ..Default::default()
                },
                if s.schema==3 {entry.folder.join(format!("{}.npz",entry.manifest.revision))}
                    else {entry.folder.join("index.html")},
            ));
        }
        out.sort_by(|a, b| b.0.title.as_str().cmp(a.0.title.as_str()));
        out
    }

    fn read(path: &Path, stamps: &[Stamp]) -> Self {
        let mut book = Self::default();
        let Ok(c) = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY) else {
            return book;
        };
        let _ = c.execute_batch("BEGIN");
        if crate::worker_ipc::migrated(&c) {
            return observations::from_database(&c,path).unwrap_or_else(|e|{
                eprintln!("Cannot read local scouting evidence ({e})");
                Self::default()
            });
        }
        book.current_season=crate::scouting_season::current(&c);
        for (file, _, _) in stamps {
            if !file.ends_with("refresh.json") {
                continue;
            }
            let Some(folder) = file.parent() else {
                continue;
            };
            let Some(id) = folder
                .file_name()
                .and_then(|f| f.to_str())
                .and_then(|n| n.parse::<i32>().ok())
            else {
                continue;
            };
            if id <= 0 {
                continue;
            }
            let Some(entry) = Entry::load(folder, id, &c) else {
                continue;
            };
            if let Some(s) = &entry.summary {
                for (uid, p) in &s.players {
                    *book.coverage.entry(*uid).or_default() += p.observed_count();
                    let role = crate::scouting_stats::position(&p.role);
                    let bucket = book.role_counts.entry(role.to_owned()).or_default();
                    *bucket.entry(*uid).or_default() += p.observed_count();
                }
            }
            book.reports.insert(id, entry);
        }
        book.observed=observations::Index::read(path,&book.reports).unwrap_or_default();
        book
    }

    pub fn aliases(&self) -> Vec<(i64, &str)> {
        self.reports
            .values()
            .filter_map(|e| e.summary.as_ref())
            .flat_map(|s| s.players.iter())
            .flat_map(|(&uid, p)| p.aliases.iter().map(move |a| (uid, a.as_str())))
            .collect()
    }

    fn counts(&self, role: &str) -> Option<&BTreeMap<i64, u32>> {
        if role.is_empty() || role == "ALL" {
            Some(&self.coverage)
        } else {
            self.role_counts.get(role)
        }
    }

    pub fn links(&self, uid: i64, role: &str) -> u32 {
        self.counts(role)
            .and_then(|b| b.get(&uid))
            .copied()
            .unwrap_or_default()
    }

    pub fn matching(&self, role: &str) -> Vec<i64> {
        self.counts(role)
            .into_iter()
            .flatten()
            .filter_map(|(&k, &n)| (n > 0).then_some(k))
            .collect()
    }
}

fn db_version(db:&Path)->Option<(i64,i64,i64)> {
    let c=Connection::open_with_flags(db,OpenFlags::SQLITE_OPEN_READ_ONLY).ok()?;
    c.query_row("SELECT (SELECT val FROM studio_data_version WHERE key='video_rev'),
        (SELECT val FROM studio_data_version WHERE key='vpg_rev'),coalesce((SELECT max(id) FROM identity_holds),0)
        FROM studio_data_version WHERE key='video_schema' AND val=3",[],|row|Ok((row.get(0)?,row.get(1)?,row.get(2)?))).ok()
}
pub fn catalog(db: &Path) -> Rc<Catalog> {
    CACHED.with(|slot| {
        let mut cache = slot.borrow_mut();
        let version=db_version(db);
        if let Some(v) = cache
            .as_ref()
            .filter(|v| v.path==db && v.version==version && (version.is_some() || v.checked.elapsed()<Duration::from_secs(2)))
        {
            return v.book.clone();
        }
        let stamps = if version.is_some() {vec![]} else {fingerprint(db)};
        if let Some(v) = cache
            .as_mut()
            .filter(|v| v.path == db && v.version==version && v.stamps == stamps)
        {
            v.checked = Instant::now();
            return v.book.clone();
        }
        let book = Rc::new(Catalog::read(db, &stamps));
        *cache = Some(Cached {
            path: db.to_owned(),
            checked: Instant::now(),
            version,
            stamps,
            book: book.clone(),
        });
        book
    })
}

pub fn invalidate() {
    CACHED.with(|slot| *slot.borrow_mut() = None);
}

pub fn show(ui: &AppWindow, db: &Path, uid: Option<i64>, role: &str, league:&str, season:&str) {
    let rows=uid.map(|id|if season.is_empty(){catalog(db).highlights(id,role,league)}
        else{catalog(db).highlights_in(id,role,league,season)}).unwrap_or_default();
    ui.set_d_evidence_account(uid.map(|v| v.to_string()).unwrap_or_default().into());
    ui.set_d_evidence_moments(slint::ModelRc::new(slint::VecModel::from(rows)));
}

pub fn open_report(db: &Path, path: &Path) -> bool {
    if crate::worker_ipc::enabled(db) {return false;}
    let Some(folder) = path.parent() else {
        return false;
    };
    if folder.parent() != Some(db.with_file_name("scouting-evidence").as_path()) {
        return false;
    }
    let Some(id) = folder
        .file_name()
        .and_then(|f| f.to_str())
        .and_then(|s| s.parse::<i32>().ok())
    else {
        return false;
    };
    let Some(file) = path.file_name().and_then(|f| f.to_str()) else {
        return false;
    };
    let Ok(c) = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return false;
    };
    let Some(entry) = Entry::load(folder, id, &c) else {
        return false;
    };
    if file != "index.html" && entry.path(file).as_deref() != Some(path) {
        return false;
    }
    let fragment = match file {
        "index.html" => "match".into(),
        "home.html" => "home".into(),
        "away.html" => "away".into(),
        name => {
            let Some(uid) = name
                .strip_prefix("player-")
                .and_then(|s| s.strip_suffix(".html"))
                .and_then(|s| s.parse::<i64>().ok())
            else {
                return false;
            };
            if uid <= 0 {
                return false;
            }
            format!("u{uid}")
        }
    };
    entry
        .destination(fragment)
        .is_some_and(|url| webbrowser::open(&url).is_ok())
}

pub fn club(db:&Path,slug:&str) -> Option<(i32,Vec<crate::ClubMotifItem>,[String;3])> {
    let slug=slug.trim();
    if slug.is_empty(){return None;}
    let c=Connection::open_with_flags(db,OpenFlags::SQLITE_OPEN_READ_ONLY).ok()?;
    c.execute_batch("BEGIN").ok()?;
    let book=catalog(db);
    let mut fixtures=Vec::new();
    let mut totals=[0_u32;4];
    let mut stmt=c.prepare("SELECT count(*) FILTER(WHERE event_type='pass' AND outcome='success'),
        count(*) FILTER(WHERE event_type='pass' AND outcome='failure'),
        count(*) FILTER(WHERE event_type='pass' AND outcome='unresolved'),
        count(*) FILTER(WHERE event_type='shot')
        FROM video_events e JOIN video_active a USING(match_id,revision_sha)
        WHERE e.match_id=?1 AND e.revision_sha=?2 AND e.side=?3").ok()?;
    let season=crate::scouting_season::current(&c);
    let mut identities=c.prepare("SELECT home_slug=?2 COLLATE NOCASE,away_slug=?2 COLLATE NOCASE
        FROM fixtures WHERE match_id=?1 AND season=?3 AND home_slug<>'' AND away_slug<>''").ok()?;
    for (&mid,e) in book.reports.iter().filter(|(_,r)|r.season==season) {
        let Some(s)=e.summary.as_ref() else {continue};
        let side=match identities.query_row(rusqlite::params![mid,slug,season],
            |r|Ok((r.get::<_,bool>(0)?,r.get::<_,bool>(1)?))) {
            Ok((true,false))=>0usize,Ok((false,true))=>1usize,_=>continue
        };
        let result=stmt.query_row(rusqlite::params![mid,e.manifest.revision,side],
            |r|Ok([r.get::<_,u32>(0)?,r.get(1)?,r.get(2)?,r.get(3)?])).ok()?;
        for (total,n) in totals.iter_mut().zip(result){*total+=n;}
        fixtures.push((s.date.as_str(),mid,format!("{}  {}–{}  {}",s.clubs[side].name,s.score[side],s.score[1-side],s.clubs[1-side].name)));
    }
    if fixtures.is_empty(){return None;}
    fixtures.sort_by(|a,b|b.cmp(a));
    let n=fixtures.len() as i32;
    let items=fixtures.into_iter().take(3).map(|(date,mid,title)|crate::ClubMotifItem{
        run_id:mid.to_string().into(),title:title.into(),detail:date.into(),ts:0.
    }).collect();
    let [success,failure,unclear,shots]=totals;
    let complete=success+failure;
    let passing=if complete>=5 && unclear*100<=(complete+unclear)*35 {
        format!("{:.0}% passing    {success}/{complete}",100.*f64::from(success)/f64::from(complete))
    }else if complete>0{format!("{complete} resolved passes")}else{String::new()};
    let disputed=if unclear>0{format!("{unclear} unclear")}else{String::new()};
    Some((n,items,[passing,disputed,format!("{shots} shots detected")]))
}

pub fn directory(db: &Path, subject: Option<&str>) -> bool {
    if crate::worker_ipc::enabled(db) {return false;}
    let file = db.with_file_name("scouting-dossiers").join("index.html");
    local_url(&file, subject.unwrap_or_default()).is_some_and(|url| webbrowser::open(&url).is_ok())
}

pub fn install(ui: &AppWindow, db: &Path) {
    let weak = ui.as_weak();
    let path = db.to_owned();
    ui.on_open_fixture_report(move |mid| {
        let target = path
            .with_file_name("scouting-evidence")
            .join(mid.to_string())
            .join("index.html");
        if !open_report(&path, &target) {
            invalidate();
            if let Some(u) = weak.upgrade() {
                u.set_status_text("This video report needs a refresh.".into());
            }
        }
    });
    let weak = ui.as_weak();
    let path = db.to_owned();
    crate::scouting_playback::install(ui,db);
    ui.on_open_directory_profile(move || {
        let Some(u) = weak.upgrade() else {
            return;
        };
        if crate::worker_ipc::enabled(&path){u.invoke_open_evidence(true);return;}
        let subject = u.get_d_evidence_account().parse::<i64>().ok().map(|uid| {
            let role = u.get_d_selected_pos();
            if role.is_empty() || role == "ALL" {
                format!("p{uid}")
            } else {
                format!("p{uid}/{role}")
            }
        });
        if !directory(&path, subject.as_deref()) {
            u.set_status_text("Refresh reports to build the scouting directory.".into());
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hash_and_path_validation() {
        assert_eq!(
            sha(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert!(hex(&sha(b"fixture")));
        assert!(!hex(&"../".repeat(32)));
        assert!(local_url(Path::new("Cargo.toml"), "home").is_none());
    }
    #[test]
    fn scouting_grouped_evidence_requires_the_right_person_and_cue() {
        let mut p: Participant = serde_json::from_str(
            r#"{
          "side":1, "role":"CDM", "name":"Test", "count":2, "top":[],
          "detail":{"version":1,"state":"candidate","positions":[],"actions":[
            {"id":5,"uid":42,"group":"control","outcome":"unclear",
             "proof":{"cue":"nickname_marker","readings":3,"offset":0,"textAt":false}}]}}"#,
        )
        .unwrap();
        assert_eq!(p.examples(), 1);
        assert!(p.validate_examples(42, 6));
        assert!(!p.validate_examples(41, 6));
        assert!(!p.validate_examples(42, 5));
        p.detail.as_mut().unwrap().actions[0].proof.text_at = true;
        assert!(!p.validate_examples(42, 6));
    }

    #[test]
    #[ignore = "Uses the staged verified player reports"]
    fn grouped_player_links() {
        let db =
            Path::new("validation/player-scouting-20261214/stage/data/vpg_intelligence.sqlite");
        let book = catalog(db);
        assert!(book.all().len() >= 9);
        assert_eq!(book.links(859189, "CDM"), 20);
        assert_eq!(book.links(859189, "CB"), 0);
        assert!(book.highlights(859189,"CDM","").is_empty(),"Routine actions must never become clips");
    }
    #[test]
    #[ignore = "Uses six archived scouting reports in the review staging area"]
    fn archive_bound_links() {
        let db = Path::new("validation/recovery-20261214/design/data/vpg_intelligence.sqlite");
        let zero = Instant::now();
        let book = catalog(db);
        let cold = zero.elapsed();
        assert_eq!(book.all().len(), 6);
        assert!(book.matching("CDM").contains(&859189));
        assert_eq!(book.links(859189, "ALL"), 21);
        assert_eq!(book.links(859189, "CDM"), 21);
        assert_eq!(book.links(859189, "ST"), 0);
        assert!(!book.matching("ST").contains(&859189));
        assert!(book.highlights(859189,"CDM","").is_empty());
        let target=book.reports.values().next().unwrap();
        let link=target.destination("match".into()).unwrap();
        assert!(link.ends_with("/index.html#match") && link.contains("/history/"));
        assert!(!link.contains(" "));
        let tick = Instant::now();
        for _ in 0..100 {
            assert_eq!(catalog(db).reports.len(), 6);
        }
        eprintln!(
            "Loaded {:?}, 100 cached lookups {:?}.",
            cold,
            tick.elapsed()
        );
    }
}
