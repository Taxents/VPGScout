//! A short, in-memory clip for the selected highlight. Only the displayed
//! frame is expanded. The compressed buffer is released on close.
use crate::{locate_ai_work_root, scouting_videos, spawn_hidden_python, AppWindow};
use slint::{ComponentHandle, Image, Rgb8Pixel, SharedPixelBuffer, Timer, TimerMode};
use std::cell::RefCell;
use std::io::Read;
use std::path::Path;
use std::rc::Rc;
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::time::{Duration, Instant};

const FPS: usize = 24;
const COUNT: usize = 9 * FPS;
const MAX: usize = 16 * 1024 * 1024 + 4 * COUNT;
type Frames = Vec<Vec<u8>>;
type Received = Result<Frames, &'static str>;
const UNAVAILABLE: &str = "Highlight unavailable";

fn split(mut raw: &[u8]) -> Option<Frames> {
    if raw.len() > MAX {
        return None;
    }
    let mut frames = Vec::with_capacity(COUNT);
    while !raw.is_empty() {
        let size = u32::from_le_bytes(raw.get(..4)?.try_into().ok()?) as usize;
        if !(4..=256 * 1024).contains(&size) || frames.len() == COUNT {
            return None;
        }
        let data = raw.get(4..4 + size)?;
        if !data.starts_with(&[255, 216]) || !data.ends_with(&[255, 217]) {
            return None;
        }
        frames.push(data.to_vec());
        raw = &raw[4 + size..];
    }
    (frames.len() == COUNT).then_some(frames)
}

#[derive(PartialEq)]
struct CachedClip {
    file: std::path::PathBuf,
    hash: String,
    size: u64,
}

fn authorized(db: &Path, uid: i64, mid: i32, at: i32, key: &str) -> Option<CachedClip> {
    let c = rusqlite::Connection::open_with_flags(db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
        .ok()?;
    c.execute_batch("BEGIN").ok()?;
    let (event, relative, hash, size, roster): (String, String, String, u64, String) = c
        .query_row(
            "SELECT h.event_id,h.local_mp4_path,h.sha256,h.bytes,r.roster_sha
        FROM player_highlights h JOIN active_video_credits a ON a.event_id=h.event_id
        AND a.vpg_user_id=h.vpg_user_id AND a.match_id=h.match_id AND a.duty='actor'
        JOIN match_video_runs r ON r.match_id=a.match_id AND r.revision_sha=a.revision_sha
        WHERE h.vpg_user_id=?1 AND h.match_id=?2 AND r.report_key=?4
        AND json_extract(h.detail_json,'$.at')=?3 AND json_extract(h.detail_json,'$.key')=?4
        AND h.bytes BETWEEN 1 AND 870400 AND h.priority BETWEEN 1 AND 3",
            rusqlite::params![uid, mid, at, key],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?)),
        )
        .ok()?;
    if uid <= 0
        || mid <= 0
        || at < 0
        || event.len() != 32
        || !event.bytes().all(|b| b.is_ascii_hexdigit())
        || relative != format!("highlights/{uid}/{event}.mp4")
        || !scouting_videos::roster_matches(&c, mid, &roster)
    {
        return None;
    }
    let root = db.parent()?.canonicalize().ok()?;
    let file = root.join(relative);
    let meta = file.symlink_metadata().ok()?;
    if !meta.is_file() || meta.len() != size || file.canonicalize().ok()? != file {
        return None;
    }
    Some(CachedClip { file, hash, size })
}

fn jpeg_stream(raw: &[u8]) -> Option<Frames> {
    if raw.len() > MAX {
        return None;
    }
    let mut frames = Vec::with_capacity(COUNT);
    let mut left = raw;
    while !left.is_empty() {
        if frames.len() >= COUNT || !left.starts_with(&[255, 216]) {
            return None;
        }
        let n = left.windows(2).position(|m| m == [255, 217])? + 2;
        if !(4..=256 * 1024).contains(&n) {
            return None;
        }
        frames.push(left[..n].to_vec());
        left = &left[n..];
    }
    (frames.len() == COUNT).then_some(frames)
}

fn offline(db: &Path, uid: i64, mid: i32, at: i32, key: &str) -> Received {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let clip = authorized(db, uid, mid, at, key).ok_or(UNAVAILABLE)?;
    let mut mp4 = Vec::with_capacity(clip.size as usize);
    std::fs::File::open(&clip.file)
        .and_then(|f| f.take(clip.size + 1).read_to_end(&mut mp4))
        .map_err(|_| UNAVAILABLE)?;
    if mp4.len() as u64 != clip.size || scouting_videos::sha(&mp4) != clip.hash {
        return Err(UNAVAILABLE);
    }
    // Pipe only these verified bytes. No download, file name, URL or media
    // reference from the evidence can reach FFmpeg's input resolver.
    let mut cmd = Command::new("ffmpeg");
    cmd.args([
        "-v",
        "error",
        "-nostdin",
        "-protocol_whitelist",
        "pipe",
        "-f",
        "mov",
        "-threads",
        "2",
        "-i",
        "pipe:0",
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        "216",
        "-f",
        "image2pipe",
        "-c:v",
        "mjpeg",
        "-threads",
        "2",
        "-q:v",
        "4",
        "pipe:1",
    ])
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(crate::CREATE_NO_WINDOW);
    }
    let mut child = cmd.spawn().map_err(|_| "Local playback requires FFmpeg")?;
    let mut input = child.stdin.take().ok_or(UNAVAILABLE)?;
    let written = std::thread::spawn(move || input.write_all(&mp4));
    let mut raw = Vec::new();
    let result = child
        .stdout
        .take()
        .ok_or(UNAVAILABLE)?
        .take((MAX + 1) as u64)
        .read_to_end(&mut raw);
    if result.is_err() || raw.len() > MAX {
        let _ = child.kill();
    }
    if !child.wait().is_ok_and(|s| s.success())
        || !written.join().is_ok_and(|v| v.is_ok())
        || authorized(db, uid, mid, at, key).as_ref() != Some(&clip)
    {
        return Err(UNAVAILABLE);
    }
    jpeg_stream(&raw).ok_or(UNAVAILABLE)
}

fn fetch(db: &Path, uid: i64, mid: i32, at: i32, key: &str) -> Received {
    if crate::worker_ipc::enabled(db) {
        return offline(db, uid, mid, at, key);
    }
    let path = std::path::absolute(db).map_err(|_| UNAVAILABLE)?;
    let mut child = spawn_hidden_python(
        &locate_ai_work_root(),
        &[
            "-m",
            "siege_ai_v2.scouting_highlight",
            "--db",
            &path.to_string_lossy(),
            &uid.to_string(),
            &mid.to_string(),
            &at.to_string(),
            key,
        ],
    )
    .map_err(|_| UNAVAILABLE)?;
    let mut raw = Vec::new();
    if child
        .stdout
        .take()
        .ok_or(UNAVAILABLE)?
        .take((MAX + 1) as u64)
        .read_to_end(&mut raw)
        .is_err()
        || raw.len() > MAX
    {
        let _ = child.kill();
        let _ = child.wait();
        return Err(UNAVAILABLE);
    }
    let status = child.wait().map_err(|_| UNAVAILABLE)?;
    if status.code() == Some(75) {
        return Err("Playback paused while FC is running.");
    }
    if !status.success() {
        eprintln!("Highlight worker stopped with {status}");
        return Err(UNAVAILABLE);
    }
    split(&raw).ok_or(UNAVAILABLE)
}

fn decode(data: &[u8]) -> Option<Image> {
    use image::{codecs::jpeg::JpegDecoder, ImageDecoder};
    let reader = JpegDecoder::new(std::io::Cursor::new(data)).ok()?;
    if reader.dimensions() != (800, 450) || reader.color_type() != image::ColorType::Rgb8 {
        return None;
    }
    let mut pixels = SharedPixelBuffer::<Rgb8Pixel>::new(800, 450);
    reader.read_image(pixels.make_mut_bytes()).ok()?;
    Some(Image::from_rgb8(pixels))
}

#[derive(Default)]
struct Player {
    pending: Option<Receiver<Received>>,
    frames: Frames,
    started: Option<Instant>,
    offset: usize,
    last: Option<usize>,
}

impl Player {
    fn seek(&mut self, frame: usize, playing: bool) {
        self.offset = frame.min(COUNT - 1);
        self.started = playing.then(Instant::now);
    }
    fn tick(&mut self, u: &AppWindow) {
        if let Some(rx) = &self.pending {
            let result = match rx.try_recv() {
                Err(TryRecvError::Empty) => return,
                Err(TryRecvError::Disconnected) => Err(UNAVAILABLE),
                Ok(value) => value,
            };
            self.pending = None;
            match result {
                Ok(data) => {
                    self.frames = data;
                    self.seek(0, true);
                    u.set_clip_message("".into());
                    u.set_clip_ready(true);
                }
                Err(message) => {
                    u.set_clip_message(message.into());
                    return;
                }
            }
        }
        if self.frames.is_empty() {
            return;
        }
        let elapsed = self
            .started
            .map(|t| (t.elapsed().as_secs_f64() * FPS as f64) as usize)
            .unwrap_or(0);
        let frame = (self.offset + elapsed).min(COUNT - 1);
        if frame == COUNT - 1 {
            self.seek(COUNT - 1, false);
        }
        u.set_clip_playing(self.started.is_some());
        if self.last == Some(frame) {
            return;
        }
        let Some(image) = decode(&self.frames[frame]) else {
            *self = Player::default();
            u.set_clip_ready(false);
            u.set_clip_frame(Image::default());
            u.set_clip_message(UNAVAILABLE.into());
            return;
        };
        u.set_clip_frame(image);
        u.set_clip_progress(frame as f32 / (COUNT - 1) as f32);
        self.last = Some(frame);
    }
}

pub fn install(ui: &AppWindow, db: &Path) {
    let timer = Rc::new(Timer::default());
    let state = Rc::new(RefCell::new(Player::default()));
    let weak = ui.as_weak();
    let path = db.to_owned();
    let ticker = timer.clone();
    let session = state.clone();
    ui.on_open_moment(move |mid, at, key| {
        let Some(u) = weak.upgrade() else {
            return;
        };
        let Ok(uid) = u.get_d_evidence_account().parse::<i64>() else {
            return;
        };
        let rows = scouting_videos::catalog(&path).highlights(
            uid,
            &u.get_d_selected_pos(),
            &u.get_d_league_slug(),
        );
        let Some(clip) = rows
            .into_iter()
            .find(|r| r.mid == mid && r.moment == at && r.report == key)
        else {
            u.set_status_text("This highlight has changed. Reopen the player.".into());
            return;
        };
        if u.get_clip_visible() {
            return;
        }
        let (send, recv) = mpsc::channel();
        *session.borrow_mut() = Player {
            pending: Some(recv),
            ..Default::default()
        };
        u.set_clip_title(format!("{}    {}", u.get_d_username(), clip.title).into());
        u.set_clip_detail(clip.detail);
        u.set_clip_message("Loading highlight…".into());
        u.set_clip_frame(Image::default());
        u.set_clip_ready(false);
        u.set_clip_playing(false);
        u.set_clip_progress(0.);
        u.set_clip_visible(true);
        let key = key.to_string();
        let db = path.clone();
        let verify = db.clone();
        let live_key = key.clone();
        let check = crate::worker_ipc::enabled(&db);
        let last = std::cell::Cell::new(Instant::now());
        std::thread::spawn(move || {
            let _ = send.send(fetch(&db, uid, mid, at, &key));
        });
        let weak = u.as_weak();
        let running = session.clone();
        ticker.start(
            TimerMode::Repeated,
            Duration::from_millis(1000 / 48),
            move || {
                if let Some(u) = weak.upgrade() {
                    if check && last.get().elapsed() >= Duration::from_secs(1) {
                        last.set(Instant::now());
                        if authorized(&verify, uid, mid, at, &live_key).is_none() {
                            u.invoke_clip_control("close".into(), 0.);
                            return;
                        }
                    }
                    running.borrow_mut().tick(&u);
                }
            },
        );
    });
    let weak = ui.as_weak();
    ui.on_clip_control(move |action, value| {
        let Some(u) = weak.upgrade() else {
            return;
        };
        let mut player = state.borrow_mut();
        if action == "close" {
            timer.stop();
            *player = Player::default();
            u.set_clip_frame(Image::default());
            u.set_clip_visible(false);
            u.set_clip_ready(false);
            u.set_clip_playing(false);
            return;
        }
        if player.frames.is_empty() {
            return;
        }
        let i = player.last.unwrap_or_default();
        let playing = player.started.is_some();
        match action.as_str() {
            "seek" => player.seek(
                (value.clamp(0., 1.) * (COUNT - 1) as f32).round() as usize,
                playing,
            ),
            "replay" => player.seek(0, true),
            "toggle" => player.seek(if i == COUNT - 1 { 0 } else { i }, !playing),
            _ => return,
        }
        player.tick(&u);
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[ignore = "requires a verified nine-second local clip in an isolated migrated library"]
    fn offline_highlight_uses_exactly_the_approved_bytes() {
        let db = std::path::PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(db.is_absolute() && db.components().any(|c| c.as_os_str() == "validation"));
        let rows = scouting_videos::catalog(&db).highlights(945119, "ALL", "");
        let clip = rows.iter().find(|r| r.mid == 1654168).unwrap();
        let data = fetch(&db, 945119, clip.mid, clip.moment, &clip.report).unwrap();
        eprintln!(
            "{} frames, {} bytes in compressed frame cache",
            data.len(),
            data.iter().map(Vec::len).sum::<usize>()
        );
        assert_eq!(data.len(), COUNT);
        for f in data {
            let frame = image::load_from_memory(&f).unwrap();
            assert_eq!((frame.width(), frame.height()), (800, 450));
        }
        assert!(fetch(&db, 945120, clip.mid, clip.moment, &clip.report).is_err());
        assert!(fetch(&db, 945119, clip.mid, clip.moment + 1, &clip.report).is_err());
        assert!(fetch(&db, 945119, clip.mid, clip.moment, "old").is_err());
    }
    #[test]
    fn bounded_packets_require_every_frame() {
        let frame = [4, 0, 0, 0, 255, 216, 255, 217];
        assert!(split(&frame.repeat(COUNT - 1)).is_none());
        assert_eq!(split(&frame.repeat(COUNT)).unwrap().len(), COUNT);
        assert!(split(&frame.repeat(COUNT + 1)).is_none());
        assert!(split(&[255, 255, 255, 255]).is_none());
        assert!(decode(&frame[4..]).is_none());
    }
}
