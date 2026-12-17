//! One long-lived local worker per library. Stdio is private to the child.
//! Replies are multiplexed by id so progress, cancellation and withdrawal can
//! all travel while a long video or VPG operation is running.
use rusqlite::{Connection, OpenFlags};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{mpsc, Arc, Mutex};
use std::time::{Duration, Instant};

type Reply = Result<Value, String>;
type Waiters = Arc<Mutex<HashMap<u64, mpsc::SyncSender<Reply>>>>;
static CLIENT: Mutex<Option<Arc<Worker>>> = Mutex::new(None);
static STOPPING: AtomicBool = AtomicBool::new(false);
static NEXT: AtomicU64 = AtomicU64::new(1);
static PROGRESS: Mutex<Option<(i64, u8, String)>> = Mutex::new(None);
const LOST: &str = "The analysis worker stopped. Check the queue before retrying.";
const LIMIT: u64 = 2 * 1024 * 1024;

pub fn migrated(c: &Connection) -> bool {
    c.query_row(
        "SELECT val FROM studio_data_version WHERE key='video_schema'",
        [],
        |row| row.get::<_, i64>(0),
    )
    .ok()
        == Some(3)
}

pub fn runtime_available() -> bool {
    let root = crate::locate_ai_work_root();
    let python = if cfg!(windows) {
        "siege-studio/runtime/v3/Scripts/python.exe"
    } else {
        "siege-studio/runtime/v3/bin/python"
    };
    root.join(python).is_file() && root.join("siege_engine/daemon.py").is_file()
}

pub fn enabled(db: &Path) -> bool {
    Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY).is_ok_and(|c| migrated(&c))
}

pub fn ready(db: &Path) -> bool {
    let Ok(c) = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return false;
    };
    c.query_row(
        "SELECT EXISTS(SELECT 1 FROM studio_video_jobs
            WHERE state IN ('QUEUED','PROCESSING'))",
        [],
        |row| row.get(0),
    )
    .unwrap_or(false)
}

pub fn progress() -> Option<(i64, u8, String)> {
    PROGRESS.lock().ok()?.take()
}

// Use a job object to include the Python venv launcher and spawned solvers.
// Dropping the last handle also covers unexpected exits of the native app.
#[cfg(windows)]
fn own_tree(child: &Child) -> std::io::Result<std::os::windows::io::OwnedHandle> {
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use windows_sys::Win32::System::JobObjects::*;
    unsafe {
        let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if handle.is_null() {
            return Err(std::io::Error::last_os_error());
        }
        let owner = OwnedHandle::from_raw_handle(handle);
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            handle,
            JobObjectExtendedLimitInformation,
            std::ptr::from_ref(&info).cast(),
            std::mem::size_of_val(&info) as u32,
        ) == 0
            || AssignProcessToJobObject(handle, child.as_raw_handle()) == 0
        {
            return Err(std::io::Error::last_os_error());
        }
        Ok(owner)
    }
}

struct Worker {
    path: PathBuf,
    child: Mutex<Child>,
    pipe: Mutex<ChildStdin>,
    waiting: Waiters,
    lost: Arc<AtomicBool>,
    #[cfg(windows)]
    _owner: std::os::windows::io::OwnedHandle,
}

fn dispatch(line: &[u8], waiting: &Waiters) {
    let Ok(value) = serde_json::from_slice::<Value>(line) else {
        return;
    };
    if value["jsonrpc"] != "2.0" {
        return;
    }
    if value["method"] == "progress" {
        let p = &value["params"];
        if let (Some(mid), Some(n), Some(stage)) = (
            p["mid"].as_i64(),
            p["progress"].as_u64(),
            p["stage"].as_str(),
        ) {
            if let Ok(mut entry) = PROGRESS.lock() {
                *entry = Some((mid, n.min(100) as u8, stage.chars().take(100).collect()))
            }
        }
        return;
    }
    let Some(id) = value["id"].as_u64() else {
        return;
    };
    let Some(waiter) = waiting.lock().ok().and_then(|mut w| w.remove(&id)) else {
        return;
    };
    let reply = if let Some(error) = value.get("error") {
        Err(error["message"]
            .as_str()
            .unwrap_or("Request failed")
            .chars()
            .take(256)
            .collect())
    } else {
        value
            .get("result")
            .cloned()
            .ok_or_else(|| "Invalid reply from worker".into())
    };
    let _ = waiter.send(reply);
}

fn read_output(input: impl Read, waiting: Waiters, lost: Arc<AtomicBool>) {
    let mut input = BufReader::new(input);
    let mut line = Vec::new();
    loop {
        line.clear();
        let Ok(n) = input.by_ref().take(LIMIT + 1).read_until(b'\n', &mut line) else {
            break;
        };
        if n == 0 || n as u64 > LIMIT {
            break;
        }
        dispatch(&line, &waiting);
    }
    lost.store(true, Ordering::Release);
    if let Ok(mut w) = waiting.lock() {
        for (_, reply) in w.drain() {
            let _ = reply.send(Err(LOST.into()));
        }
    }
}

impl Worker {
    fn open(db: &Path) -> Result<Arc<Self>, String> {
        let root = crate::locate_ai_work_root();
        let python = if cfg!(windows) {
            "siege-studio/runtime/v3/Scripts/python.exe"
        } else {
            "siege-studio/runtime/v3/bin/python"
        };
        let python = root.join(python);
        if !python.is_file() || !root.join("siege_engine/daemon.py").is_file() {
            return Err("The local analysis runtime is missing".into());
        }
        let mut cmd = Command::new(python);
        cmd.current_dir(&root)
            .args(["-B", "-u", "-m", "siege_engine.daemon", "--db"])
            .arg(db)
            .env("PYTHONUTF8", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(crate::CREATE_NO_WINDOW);
        }
        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Cannot start analysis worker ({e})"))?;
        #[cfg(windows)]
        let owner = match own_tree(&child) {
            Ok(owner) => owner,
            Err(e) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("Could not supervise the analysis worker ({e})"));
            }
        };
        let stdin = child.stdin.take().ok_or(LOST)?;
        let stdout = child.stdout.take().ok_or(LOST)?;
        let waiting = Waiters::default();
        let lost = Arc::new(AtomicBool::new(false));
        let client = Arc::new(Self {
            path: db.to_owned(),
            child: Mutex::new(child),
            pipe: Mutex::new(stdin),
            waiting: waiting.clone(),
            lost: lost.clone(),
            #[cfg(windows)]
            _owner: owner,
        });
        std::thread::Builder::new()
            .name("siege-rpc".into())
            .spawn(move || read_output(stdout, waiting, lost))
            .map_err(|e| e.to_string())?;
        Ok(client)
    }

    fn send(&self, method: &str, params: Value, limit: Duration) -> Reply {
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        let mut bytes =
            serde_json::to_vec(&json!({"jsonrpc":"2.0","id":id,"method":method,"params":params}))
                .map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        if bytes.len() > 65536 {
            return Err("Request is too large".into());
        }
        let (tx, rx) = mpsc::sync_channel(1);
        {
            let mut w = self.waiting.lock().map_err(|_| LOST)?;
            if self.lost.load(Ordering::Acquire) {
                return Err(LOST.into());
            }
            if w.len() >= 64 {
                return Err("The analysis queue is busy".into());
            }
            w.insert(id, tx);
        }
        let sent = self.pipe.lock().map_err(|_| LOST).and_then(|mut pipe| {
            pipe.write_all(&bytes)
                .and_then(|_| pipe.flush())
                .map_err(|_| LOST)
        });
        if sent.is_err() {
            self.lost.store(true, Ordering::Release);
        } else if let Ok(result) = rx.recv_timeout(limit) {
            return result;
        }
        if let Ok(mut w) = self.waiting.lock() {
            w.remove(&id);
        }
        // Never replay mutations automatically. The response may have been
        // lost after the database commit, especially on an app shutdown.
        Err(if sent.is_err() {
            LOST
        } else {
            "Analysis is taking longer than expected. Check job status."
        }
        .into())
    }
    fn close(&self) {
        if !self.lost.load(Ordering::Acquire) {
            let _ = self.send("shutdown", json!({}), Duration::from_secs(2));
        }
        if let Ok(mut ch) = self.child.lock() {
            let start = Instant::now();
            while start.elapsed() < Duration::from_secs(6) {
                if ch.try_wait().ok().flatten().is_some() {
                    return;
                }
                std::thread::sleep(Duration::from_millis(40));
            }
            let _ = ch.kill();
            let _ = ch.wait();
        }
    }
}

pub fn call(db: &Path, method: &str, params: Value) -> Reply {
    let worker = {
        let mut active = CLIENT.lock().map_err(|_| LOST)?;
        if STOPPING.load(Ordering::Acquire) {
            return Err(LOST.into());
        }
        if let Some(worker) = active.as_ref() {
            if worker.path != db {
                return Err("Another library is open".into());
            }
        }
        if active
            .as_ref()
            .is_some_and(|x| x.lost.load(Ordering::Acquire))
        {
            if let Some(dead) = active.take() {
                dead.close()
            }
        }
        if active.is_none() {
            *active = Some(Worker::open(db)?)
        }
        active.as_ref().ok_or(LOST)?.clone()
    };
    let seconds = match method {
        "work" | "manual" | "clips" | "index" | "sync" | "matchday" | "scan" | "refresh" | "vpg" => 7200,
        "decision" | "export" => 180,
        _ => 45,
    };
    worker.send(method, params, Duration::from_secs(seconds))
}

pub fn shutdown() {
    STOPPING.store(true, Ordering::Release);
    if let Some(worker) = CLIENT.lock().ok().and_then(|mut w| w.take()) {
        worker.close()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn progress_and_unordered_replies_survive_an_interrupted_pipe() {
        let w = Waiters::default();
        let mut rx = Vec::new();
        for n in 1..=3 {
            let (s, r) = mpsc::sync_channel(1);
            w.lock().unwrap().insert(n, s);
            rx.push(r);
        }
        let lost = Arc::new(AtomicBool::new(false));
        read_output(
            br#"ignore unexpected output
{"jsonrpc":"2.0","id":2,"result":{"state":"QUEUED"}}
{"jsonrpc":"2.0","method":"progress","params":{"mid":1658000,"progress":55,"stage":"Reading match"}}
{"jsonrpc":"2.0","id":1,"error":{"message":"Stale revision"}}
"#
            .as_slice(),
            w.clone(),
            lost.clone(),
        );
        assert_eq!(rx[1].try_recv().unwrap().unwrap()["state"], "QUEUED");
        assert_eq!(rx[0].try_recv().unwrap().unwrap_err(), "Stale revision");
        assert_eq!(rx[2].try_recv().unwrap().unwrap_err(), LOST);
        assert!(w.lock().unwrap().is_empty() && lost.load(Ordering::Acquire));
        assert_eq!(progress(), Some((1658000, 55, "Reading match".to_string())));
    }
    #[test]
    #[ignore = "requires an isolated migrated test library and the Windows worker runtime"]
    fn native_worker_round_trip() {
        let db = PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(db.is_absolute() && enabled(&db));
        assert!(db.components().any(|c| c.as_os_str() == "validation"));
        let worker = Worker::open(&db).unwrap();
        let request = |method| {
            worker
                .send(method, json!({}), Duration::from_secs(30))
                .unwrap()
        };
        assert_eq!(request("status")["schema"], 3);
        assert_eq!(request("pause")["paused"], true);
        assert!(matches!(
            request("work")["status"].as_str(),
            Some("PAUSED" | "PAUSED_GAMING")
        ));
        assert_eq!(request("resume")["paused"], false);
        worker.close();
        assert!(worker
            .child
            .lock()
            .unwrap()
            .try_wait()
            .unwrap()
            .unwrap()
            .success());
    }
}
