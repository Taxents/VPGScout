//! Durable ordered VOD requests. Keep one GPU consumer, deduplicate active
//! sources and preserve the outcome of every request across restarts.
use rusqlite::{params, Connection, OptionalExtension};
use std::fs::{File, OpenOptions};
use std::path::{Path, PathBuf};

#[derive(Clone, Debug, PartialEq)]
pub struct Request {
    pub id: i64,
    pub folder: Option<PathBuf>,
    pub revision: String,
    pub broadcast: Option<String>,
}
impl Request {
    fn read(r: &rusqlite::Row) -> rusqlite::Result<Self> {
        Ok(Self {
            id: r.get(0)?,
            folder: r.get::<_, Option<String>>(1)?.map(PathBuf::from),
            revision: r.get(2)?,
            broadcast: r.get(3)?,
        })
    }
    pub fn label(&self) -> String {
        if let Some(fields) = &self.broadcast {
            let parts = fields.split_ascii_whitespace().collect::<Vec<_>>();
            if let [mid, _, _, _, home, away] = parts.as_slice() {
                if *home == "AUTO" && *away == "AUTO" {
                    if parts[1] != "auto" {
                        return format!("#{mid}    VOD {}", parts[1]);
                    }
                    return format!("#{mid}    Find broadcast");
                }
                return format!("#{mid}    {home} vs {away}");
            }
            return "Broadcast".into();
        }
        if let Some(dir) = &self.folder {
            return format!(
                "Replay    {}",
                dir.file_name().unwrap_or_default().to_string_lossy()
            );
        }
        "Refresh local reports".into()
    }
}
const OPEN: &str = "state IN ('Queued','Running','Paused')";
pub fn library(db: &Path) -> PathBuf {
    if crate::worker_ipc::enabled(db) {
        db.to_owned()
    } else {
        db.with_file_name("scouting-requests.sqlite")
    }
}
fn open(path: &Path) -> rusqlite::Result<Connection> {
    let mut c = Connection::open(path)?;
    c.busy_timeout(std::time::Duration::from_secs(10))?;
    if c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE name='report_jobs' AND type='table')",
        [],
        |r| r.get::<_, bool>(0),
    )? {
        return Ok(c);
    }
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    tx.execute_batch("CREATE TABLE IF NOT EXISTS report_jobs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,folder TEXT,revision TEXT NOT NULL,broadcast TEXT,
        state TEXT NOT NULL DEFAULT 'Queued',detail TEXT NOT NULL DEFAULT 'Waiting for the local worker',
        submitted TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS jobs_state ON report_jobs(state,id);
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_source ON report_jobs(
          ifnull(folder,''),revision,ifnull(broadcast,'')) WHERE state IN ('Queued','Running','Paused');")?;
    // Migrate the v1 request as a unit, including builds before the broadcast column.
    if tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE name='request' AND type='table')",
        [],
        |r| r.get::<_, bool>(0),
    )? {
        let col = if tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM pragma_table_info('request') WHERE name='broadcast')",
            [],
            |r| r.get::<_, bool>(0),
        )? {
            "broadcast"
        } else {
            "NULL"
        };
        tx.execute(&format!("INSERT OR IGNORE INTO report_jobs(folder,revision,broadcast) SELECT folder,revision,{col} FROM request"),[])?;
        tx.execute("DELETE FROM request", [])?;
    }
    tx.commit()?;
    Ok(c)
}
pub fn load(path: &Path) -> rusqlite::Result<Option<Request>> {
    open(path)?.query_row(&format!("SELECT id,folder,revision,broadcast FROM report_jobs WHERE {OPEN} ORDER BY id LIMIT 1"),
        [],Request::read).optional()
}

fn waiting(c: &Connection) -> rusqlite::Result<std::collections::HashSet<i32>> {
    let mut st = c.prepare(&format!(
        "SELECT broadcast FROM report_jobs WHERE broadcast IS NOT NULL AND {OPEN}"
    ))?;
    let mut ids = std::collections::HashSet::new();
    for row in st.query_map([], |r| r.get::<_, String>(0))? {
        if let Some(mid) = row?
            .split_ascii_whitespace()
            .next()
            .and_then(|v| v.parse::<i32>().ok())
        {
            ids.insert(mid);
        }
    }
    if crate::worker_ipc::migrated(c) {
        let mut local=c.prepare("SELECT DISTINCT match_id FROM studio_video_jobs WHERE state IN ('QUEUED','PROCESSING','PAUSED')")?;
        for row in local.query_map([], |r| r.get(0))? {
            ids.insert(row?);
        }
    }
    Ok(ids)
}

pub fn pending(path: &Path) -> rusqlite::Result<std::collections::HashSet<i32>> {
    if !path.is_file() {
        return Ok(Default::default());
    }
    waiting(&open(path)?)
}

/// One explicit action can enqueue up to three displayed candidate matches.
/// A pending manual source also occupies its fixture. Preserve display order.
pub fn next_matches(path: &Path, chosen: &[i32]) -> rusqlite::Result<usize> {
    if chosen.len() > 3 || chosen.iter().any(|id| *id <= 0) {
        return Err(rusqlite::Error::InvalidQuery);
    }
    let mut c = open(path)?;
    let tx = c.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let mut seen = waiting(&tx)?;
    let mut n = 0;
    for mid in chosen {
        if !seen.insert(*mid) {
            continue;
        }
        let fields = format!("{mid} auto auto auto AUTO AUTO");
        n += tx.execute(
            "INSERT INTO report_jobs(revision,broadcast) VALUES('',?)",
            [fields],
        )?;
    }
    tx.commit()?;
    Ok(n)
}

/// Locks are released by the OS if a window crashes. Both background
/// analysis and interactive imports take this lock and check the queue.
pub fn permit(path: &Path) -> Option<File> {
    let guard = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(path.with_extension("worker.lock"))
        .ok()?;
    guard.try_lock().ok()?;
    Some(guard)
}
pub fn claim(path: &Path, _permit: &File) -> rusqlite::Result<Option<Request>> {
    let c = open(path)?;
    c.query_row(&format!("UPDATE report_jobs SET state='Running',detail='Checking the source and lineup',updated=CURRENT_TIMESTAMP
        WHERE id=(SELECT id FROM report_jobs WHERE {OPEN} ORDER BY id LIMIT 1)
        RETURNING id,folder,revision,broadcast"),[],Request::read).optional()
}

pub fn enqueue(path: &Path, folder: Option<PathBuf>) -> Result<Request, &'static str> {
    let revision = if let Some(dir) = &folder {
        let bytes =
            std::fs::read(dir.join("manifest.json")).map_err(|_| "Cannot read replay manifest.")?;
        let data: serde_json::Value =
            serde_json::from_slice(&bytes).map_err(|_| "Invalid replay manifest.")?;
        data["revision"]
            .as_str()
            .filter(|v| v.len() == 64 && v.bytes().all(|b| b.is_ascii_hexdigit()))
            .ok_or("Missing replay checksum.")?
            .to_owned()
    } else {
        String::new()
    };
    store(
        path,
        Request {
            id: 0,
            folder,
            revision,
            broadcast: None,
        },
    )
}

pub fn broadcast(path: &Path, fields: &[&str]) -> Result<Request, &'static str> {
    let mut parts: Vec<String> = fields
        .iter()
        .map(|s| s.trim().to_ascii_uppercase())
        .collect();
    if parts.len() != 6 {
        return Err("Specify all six broadcast fields.");
    }
    if let Some(id) = parts[1].strip_prefix("HTTPS://WWW.TWITCH.TV/VIDEOS/") {
        parts[1] = id
            .split('?')
            .next()
            .unwrap_or("")
            .trim_end_matches('/')
            .to_owned();
    }
    let auto = parts[2].is_empty() && parts[3].is_empty();
    if auto {
        if parts[1].is_empty() {
            parts[1] = "auto".into()
        }
        parts[2] = "auto".into();
        parts[3] = "auto".into();
    }
    if parts[..4].iter().enumerate().any(|(i, s)| {
        !(auto && i > 0 && s == "auto")
            && (s.is_empty() || s.len() > 16 || !s.bytes().all(|c| c.is_ascii_digit()))
    }) || parts[0].parse::<i64>().unwrap_or(0) <= 0
        || (parts[1] != "auto" && parts[1].parse::<i64>().unwrap_or(0) <= 0)
        || (!auto
            && (parts[2].parse::<u32>().unwrap_or(u32::MAX) >= 864000
                || !(480..=1800).contains(&parts[3].parse::<u32>().unwrap_or(0))))
    {
        return Err("Check fixture ID, Twitch VOD, start seconds and duration (480–1800 seconds).");
    }
    if parts[4].is_empty() && parts[5].is_empty() {
        parts[4] = "AUTO".into();
        parts[5] = "AUTO".into();
    } else if parts[4] == parts[5]
        || parts[4..]
            .iter()
            .any(|s| !(2..=4).contains(&s.len()) || !s.bytes().all(|c| c.is_ascii_alphanumeric()))
    {
        return Err("Leave both tags blank or enter two different tags of 2–4 letters or digits.");
    }
    store(
        path,
        Request {
            id: 0,
            folder: None,
            revision: String::new(),
            broadcast: Some(parts.join(" ")),
        },
    )
}

fn store(path: &Path, mut job: Request) -> Result<Request, &'static str> {
    let c = open(path).map_err(|_| "Cannot open the local replay queue.")?;
    let name = job.folder.as_ref().map(|p| p.to_string_lossy().to_string());
    let saved = c
        .execute(
            "INSERT OR IGNORE INTO report_jobs(folder,revision,broadcast) VALUES(?,?,?)",
            params![name, job.revision, job.broadcast],
        )
        .map_err(|_| "Cannot save this request.")?;
    if saved != 1 {
        return Err("This source is already in the import queue.");
    }
    job.id = c.last_insert_rowid();
    Ok(job)
}
pub fn progress(path: &Path, job: &Request, message: &str) -> rusqlite::Result<bool> {
    Ok(open(path)?.execute(
        "UPDATE report_jobs SET detail=?2,updated=CURRENT_TIMESTAMP
             WHERE id=?1 AND state='Running'",
        params![job.id, message],
    )? == 1)
}
pub fn finish(path: &Path, job: &Request, code: i32, message: &str) -> rusqlite::Result<bool> {
    let state = match code {
        0 | 3 => "Ready",
        75 => "Paused",
        4 | 6 | 7 | 8 => "Withheld",
        _ => "Failed",
    };
    Ok(open(path)?.execute(
        "UPDATE report_jobs SET state=?2,detail=?3,updated=CURRENT_TIMESTAMP
        WHERE id=?1 AND state='Running'",
        params![job.id, state, message],
    )? == 1)
}
pub fn cancel(path: &Path, id: i32) -> rusqlite::Result<bool> {
    if id < 0 {
        return Ok(open(path)?.execute(
            "UPDATE studio_video_jobs SET state='CANCELLED',token=NULL,
            expires_utc=NULL,detail='Cancelled by user',updated_utc=CURRENT_TIMESTAMP
            WHERE id=?1 AND source_type='local_file' AND state IN ('QUEUED','PAUSED','PROCESSING')",
            [-i64::from(id)],
        )? == 1);
    }
    Ok(open(path)?.execute("UPDATE report_jobs SET state='Cancelled',detail='Removed from the waiting list',updated=CURRENT_TIMESTAMP
        WHERE id=?1 AND state IN ('Queued','Paused')",[id])?==1)
}
pub fn retry(path: &Path, id: i32) -> Result<Request, &'static str> {
    let c = open(path).map_err(|_| "Cannot open the import queue.")?;
    if id < 0 {
        let n=c.execute("INSERT OR IGNORE INTO studio_video_jobs(match_id,source_key,source_type,spec_json,state,detail)
            SELECT match_id,source_key,source_type,spec_json,'QUEUED','Waiting to retry'
            FROM studio_video_jobs WHERE id=?1 AND source_type='local_file' AND state IN ('FAILED','CANCELLED')",
            [-i64::from(id)]).map_err(|_|"Cannot retry this recording")?;
        if n != 1 {
            return Err("Recording already queued or unavailable");
        }
        return Ok(Request {
            id: -c.last_insert_rowid(),
            folder: None,
            broadcast: None,
            revision: String::new(),
        });
    }
    let job=c.query_row("SELECT id,folder,revision,broadcast FROM report_jobs WHERE id=?1 AND state IN ('Failed','Withheld','Cancelled')",
        [id],Request::read).map_err(|_|"This request is already active or was completed.")?;
    store(path, job)
}

pub fn editable(path: &Path, id: i32) -> Option<[String; 6]> {
    let c = open(path).ok()?;
    let value:String=c.query_row("SELECT broadcast FROM report_jobs WHERE id=?1 AND state IN ('Failed','Withheld','Cancelled')",
        [id],|r|r.get(0)).ok()?;
    let mut fields: [String; 6] = value
        .split_ascii_whitespace()
        .map(str::to_owned)
        .collect::<Vec<_>>()
        .try_into()
        .ok()?;
    for i in 1..4 {
        if fields[i] == "auto" {
            fields[i].clear();
        }
    }
    if fields[4] == "AUTO" && fields[5] == "AUTO" {
        fields[4].clear();
        fields[5].clear();
    }
    Some(fields)
}
pub fn list(path: &Path) -> rusqlite::Result<(i32, Vec<crate::ReportTask>)> {
    let c = open(path)?;
    let count = c.query_row(
        &format!("SELECT COUNT(*) FROM report_jobs WHERE {OPEN}"),
        [],
        |r| r.get::<_, i32>(0),
    )?;
    let mut st = c.prepare(&format!(
        "SELECT id,folder,revision,broadcast,state,detail,
        strftime('%m-%d %H:%M',updated,'localtime') FROM report_jobs
        ORDER BY CASE WHEN {OPEN} THEN 0 ELSE 1 END,CASE WHEN {OPEN} THEN id ELSE -id END LIMIT ?1"
    ))?;
    let rows = st.query_map([count + 12], |r| {
        let job = Request::read(r)?;
        let state: String = r.get(4)?;
        let detail: String = r.get(5)?;
        let when: String = r.get(6)?;
        Ok(crate::ReportTask {
            id: job.id as i32,
            title: job.label().into(),
            state: state.clone().into(),
            detail: format!("{when}    {detail}").into(),
            can_cancel: matches!(state.as_str(), "Queued" | "Paused"),
            can_retry: matches!(state.as_str(), "Cancelled" | "Withheld" | "Failed"),
            can_edit: job.broadcast.is_some()
                && matches!(state.as_str(), "Cancelled" | "Withheld" | "Failed"),
        })
    })?;
    let mut tasks = rows.collect::<Result<Vec<_>, _>>()?;
    let mut total = count;
    if crate::worker_ipc::migrated(&c) {
        let n: i32 = c.query_row(
            "SELECT count(*) FROM studio_video_jobs WHERE source_type='local_file'
            AND state IN ('QUEUED','PROCESSING','PAUSED')",
            [],
            |row| row.get(0),
        )?;
        total += n;
        let mut stmt=c.prepare("SELECT id,match_id,state,progress,detail,
            strftime('%m-%d %H:%M',updated_utc,'localtime'),
            CASE WHEN json_valid(spec_json) THEN json_type(spec_json,'$.second')='object' END
            FROM studio_video_jobs
            WHERE source_type='local_file' ORDER BY state IN ('QUEUED','PROCESSING','PAUSED') DESC,id DESC LIMIT ?1")?;
        let items = stmt
            .query_map([n + 12], |r| {
                let state: String = r.get(2)?;
                let label = match state.as_str() {
                    "PUBLISHED" => "Ready",
                    "REVIEW" => "Review",
                    "FAILED" => "Failed",
                    "QUEUED" => "Queued",
                    "PROCESSING" => "Running",
                    "PAUSED" => "Paused",
                    "CANCELLED" => "Cancelled",
                    _ => "Withheld",
                };
                let mid: i32 = r.get(1)?;
                let when: String = r.get(5)?;
                let detail: String = r.get(4)?;
                let pct: i32 = r.get(3)?;
                let kind = if r.get::<_,Option<bool>>(6)?.unwrap_or(false) {
                    "Local halves"
                } else {
                    "Local recording"
                };
                Ok(crate::ReportTask {
                    id: -r.get::<_, i32>(0)?,
                    title: format!("{kind}    #{mid}").into(),
                    state: label.into(),
                    detail: format!("{when}    {pct}%    {detail}").into(),
                    can_cancel: matches!(state.as_str(), "QUEUED" | "PAUSED" | "PROCESSING"),
                    can_retry: matches!(state.as_str(), "FAILED" | "CANCELLED"),
                    can_edit: false,
                })
            })?
            .collect::<Result<Vec<_>, _>>()?;
        tasks.splice(0..0, items);
        tasks.sort_by_key(|r| !matches!(r.state.as_str(), "Running" | "Queued" | "Paused"));
    }
    Ok((total, tasks))
}
pub fn refresh(ui: &crate::AppWindow, path: &Path) {
    if let Ok((count, items)) = list(path) {
        ui.set_pending_reports(count);
        ui.set_report_tasks(slint::ModelRc::new(slint::VecModel::from(items)));
    }
}

/// Count completed blocks within one pass. Each pass has its own clock.
pub fn stage(line: &str) -> Option<String> {
    let columns: Vec<_> = line.split_ascii_whitespace().take(7).collect();
    let numeric = |s: &str| !s.is_empty() && s.bytes().all(|c| c.is_ascii_digit());
    let measured = match columns.as_slice() {
        [vod, done, "/", total, ..] if numeric(vod) => Some(("Pitch and players", done, total)),
        ["Field", _, done, total, ..] => Some(("Pitch geometry", done, total)),
        ["Context", _, done, total, ..] => Some(("Scoreboard and replays", done, total)),
        ["Appearance", _, done, total, ..] => Some(("Ball appearance", done, total)),
        [mid, done, total, _, _, last, ..] if numeric(mid) && numeric(done) && numeric(total) => {
            Some((
                if last.starts_with("Counter(") {
                    "Set pieces and controls"
                } else {
                    "Names and radar"
                },
                done,
                total,
            ))
        }
        _ => None,
    };
    if let Some((name, a, b)) = measured {
        let done = a.parse::<u32>().ok()?;
        let total = b.parse::<u32>().ok()?;
        if total == 0 || done > total {
            return None;
        }
        return Some(format!(
            "{name}    {}%",
            100u64 * done as u64 / total as u64
        ));
    }
    stage_label(line).map(str::to_owned)
}

fn stage_label(line: &str) -> Option<&'static str> {
    let mut words = line.split_ascii_whitespace();
    match (words.next()?, words.next().unwrap_or("")) {
        ("Checking", "broadcast") => Some("Finding kickoff and matching both teams"),
        ("Streaming", "match") => Some("Reading the broadcast and radar"),
        ("Camera", _) => Some("Measuring the pitch, players and ball at 30 Hz"),
        ("Recovering", "low-opacity") => Some("Reading faded markers across five frames"),
        ("White", "opponents") => Some("Detected white triangles and coloured players"),
        ("Source", _) => Some("Verifying the match clock and score"),
        ("Captured", _) => Some("Reconstructing both teams and the ball"),
        ("Radar", _) => Some("Solving full-match paths"),
        ("Pitch", "first") => Some("Checking contacts, flights and occlusions"),
        ("Ball", "appearance") => Some("Comparing ball detections with radar"),
        ("Joint", "reconstruction") => Some("Checking tracking support and continuity"),
        (_, "measurements") => Some("Loading pitch observations"),
        (_, "names") => Some("Checking player name evidence"),
        (_, "controllers") => Some("Matching controller colours"),
        (_, "report") => Some("Building the match report"),
        ("Recruitment", _) => Some("Checking the scouting directory"),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stage_reports_only_a_verified_fraction_of_one_pass() {
        assert_eq!(
            stage("2954927681 1800 / 30600 18.2").unwrap(),
            "Pitch and players    5%"
        );
        assert_eq!(
            stage("Field 1656146 43 3459 9 35").unwrap(),
            "Pitch geometry    1%"
        );
        assert_eq!(
            stage("1656146 360 6120 2 0 Counter()").unwrap(),
            "Set pieces and controls    5%"
        );
        assert_eq!(
            stage("Appearance 1656146 30600 30600 5").unwrap(),
            "Ball appearance    100%"
        );
        assert!(stage("Appearance 1656146 100 0").is_none());
        assert!(stage("411 100 / 89").is_none());
        assert!(stage("1656146 Counter({'active': 10})").is_none());
    }
    #[test]
    fn batch_has_one_job_per_fixture() {
        let path = std::env::temp_dir().join(format!(
            "siege-batch-{}-{}.sqlite",
            std::process::id(),
            chrono::Utc::now().timestamp_millis()
        ));
        broadcast(&path, &["6", "222", "1", "900", "RED", "BLU"]).unwrap();
        assert_eq!(next_matches(&path, &[9, 6, 9]).unwrap(), 1);
        assert_eq!(next_matches(&path, &[9, 6]).unwrap(), 0);
        assert!(next_matches(&path, &[7, -1]).is_err());
        assert_eq!(pending(&path).unwrap().len(), 2);
        let c = open(&path).unwrap();
        let last: String = c
            .query_row(
                "SELECT broadcast FROM report_jobs ORDER BY id DESC LIMIT 1",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(last, "9 auto auto auto AUTO AUTO");
        drop(c);
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn migrates_restarts_and_deduplicates() {
        let folder = std::env::temp_dir().join(format!(
            "siege-jobs-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        std::fs::create_dir_all(&folder).unwrap();
        let db = folder.join("queue.sqlite");
        let manifest = folder.join("manifest.json");
        std::fs::write(
            &manifest,
            serde_json::json!({"revision":"d".repeat(64)}).to_string(),
        )
        .unwrap();
        Connection::open(&db)
            .unwrap()
            .execute_batch(
                "CREATE TABLE request(id,folder,revision); INSERT INTO request VALUES(1,NULL,'')",
            )
            .unwrap();
        let first = load(&db).unwrap().unwrap();
        assert_eq!(first.folder, None);
        assert!(enqueue(&db, None).is_err());
        let next = enqueue(&db, Some(folder.clone())).unwrap();
        let b = broadcast(
            &db,
            &[
                "1654178",
                "https://www.twitch.tv/videos/2953180100?t=1290s",
                "1290",
                "990",
                "cup",
                "HTG",
            ],
        )
        .unwrap();
        assert_eq!(
            b.broadcast.as_deref(),
            Some("1654178 2953180100 1290 990 CUP HTG")
        );
        assert!(broadcast(&db, &["1", "42", "1", "990", "AA", "aa"]).is_err());
        let auto = broadcast(&db, &["1654178", "", "", "", "CUP", "HTG"]).unwrap();
        assert_eq!(
            auto.broadcast.as_deref(),
            Some("1654178 auto auto auto CUP HTG")
        );
        let scan = broadcast(&db, &["1656068", "", "", "", "", ""]).unwrap();
        assert_eq!(
            scan.broadcast.as_deref(),
            Some("1656068 auto auto auto AUTO AUTO")
        );
        assert!(scan.label().contains("1656068"));
        assert!(broadcast(&db, &["1656068", "", "", "", "", ""]).is_err());
        assert!(broadcast(&db, &["1656068", "", "", "", "AAA", ""]).is_err());
        assert_eq!(list(&db).unwrap().0, 5);
        let lock = permit(&db).unwrap();
        assert!(permit(&db).is_none());
        assert_eq!(claim(&db, &lock).unwrap().as_ref(), Some(&first));
        assert!(!cancel(&db, first.id as i32).unwrap());
        assert!(!finish(&db, &next, 0, "").unwrap());
        assert!(finish(&db, &first, 75, "paused").unwrap());
        assert_eq!(claim(&db, &lock).unwrap().as_ref(), Some(&first));
        drop(lock);
        let lock = permit(&db).unwrap();
        assert_eq!(claim(&db, &lock).unwrap().as_ref(), Some(&first));
        assert!(finish(&db, &first, 5, "offline").unwrap());
        let retry = retry(&db, first.id as i32).unwrap();
        assert_ne!(retry.id, first.id);
        assert!(!finish(&db, &first, 0, "").unwrap());
        assert!(cancel(&db, b.id as i32).unwrap());
        let edit = editable(&db, b.id as i32).unwrap();
        assert_eq!(edit, ["1654178", "2953180100", "1290", "990", "CUP", "HTG"]);
        assert!(editable(&db, scan.id as i32).is_none());
        for item in [next, auto, scan, retry] {
            assert_eq!(claim(&db, &lock).unwrap().as_ref(), Some(&item));
            assert!(finish(&db, &item, 0, "ready").unwrap());
        }
        assert!(load(&db).unwrap().is_none());
        drop(lock);
        for f in [manifest, db.with_extension("worker.lock"), db] {
            std::fs::remove_file(f).unwrap();
        }
        std::fs::remove_dir(folder).unwrap();
    }
}
