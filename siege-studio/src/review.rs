//! Opt-in offline review. Never opens the production database.
use rusqlite::{params, Connection, OptionalExtension};
use serde::Deserialize;
use slint::{ComponentHandle, ModelRc, VecModel};
use std::{cell::RefCell, path::Path, rc::Rc};

slint::slint! {
 #[edition = "1.19"]
 import { Button, Slider, LineEdit, CheckBox } from "std-widgets.slint";
 export struct Marker { px:float, py:float, legend:string, tone:color, estimated:bool, camera:bool, peer:bool, ball:bool }
 export component ReviewWindow inherits Window {
    title: "Siege Studio    Evidence review";
    background: #10171f;
    width: 1100px; height: 740px;
    in property <[Marker]> dots;
    in property <string> heading;
    in property <string> status;
    in property <string> detail;
    in property <string> saved;
    in-out property <string> note;
    in property <float> tick;
    in property <float> limit;
    callback seek(float);
    callback step(int);
    callback choose(int);
    callback record(string);
    callback source();
    callback toggle();
    callback jump();
    in-out property <bool> raw;
    in-out property <bool> hide-refs;
    in property <bool> playing;
    VerticalLayout {
      padding: 22px; spacing: 12px;
      Text { text:root.heading; color:#70e1c4; font-size:23px; }
      HorizontalLayout {
        spacing: 18px;
        pitch := Rectangle {
          background:#153f38; border-radius:8px;
          width: 685px; height: 442px;
          Rectangle { x:parent.width*0.03;y:parent.height*0.04;width:94%;height:92%;border-color:#659286;border-width:1px; }
          Rectangle { x:parent.width*0.5;y:parent.height*0.04;width:1px;height:92%;background:#659286; }
          Rectangle { x:parent.width/2 - 56px;y:parent.height/2 - 56px;width:112px;height:112px;border-radius:56px;border-color:#659286;border-width:1px; }
          for dot in root.dots : Rectangle {
            x: pitch.width * dot.px - self.width/2; y:pitch.height * dot.py - self.height/2;
            width: dot.legend=="" ? 12px : 24px; height:self.width; border-radius:self.width/2;
            background:dot.estimated ? #153f38 : dot.tone; border-color:dot.peer ? #b899ff : dot.camera ? #ffce58 : dot.tone; border-width:2px;
            if dot.ball : Rectangle {
              width:32px; height:32px; x:(parent.width - self.width)/2; y:(parent.height - self.height)/2;
              border-radius:16px; border-width:2px; border-color:dot.legend=="?" ? #c3d4d4 : #ffffff;
            }
            Text { text:dot.legend; color:dot.estimated ? dot.tone : #10171f; font-size:10px; horizontal-alignment:center; vertical-alignment:center; }
          }
        }
        VerticalLayout {
          spacing:8px;
          Text {text:"REVIEW ONLY    /    NO PLAYER CREDIT";color:#ffcb77;}
          HorizontalLayout { Button {text:"Previous";clicked=>{root.step(-1);}} Button {text:"Next passage";clicked=>{root.step(1);}} }
          Text {text:root.detail;wrap:word-wrap;color:#edf3f7;vertical-alignment:top;}
          HorizontalLayout { Button {text:"Previous row";clicked=>{root.choose(-1);}} Button {text:"Next row";clicked=>{root.choose(1);}} }
          LineEdit {text <=> root.note; placeholder-text:"Review note or correction";}
          HorizontalLayout { Button {text:"Confirm";clicked=>{root.record("confirmed");}} Button {text:"Dispute";clicked=>{root.record("disputed");}} Button {text:"Reset";clicked=>{root.record("open");}} }
          Text {text:root.saved;color:#70e1c4;wrap:word-wrap;}
        }
      }
      Text {text:root.status;color:#edf3f7;}
      Slider {minimum:0; maximum:root.limit;value:root.tick;changed(v)=>{root.seek(v);}}
      HorizontalLayout {
        Button {text:"−1";clicked=>{root.seek(root.tick - 1);}}
        Button {text:root.playing ? "Pause" : "Play";clicked=>{root.toggle();}}
        Button {text:"+1";clicked=>{root.seek(root.tick + 1);}}
        Button {text:"Open source";clicked=>{root.source();}}
        Button {text:"Switch review list";clicked=>{root.jump();}}
        CheckBox {text:"Source only";checked <=> root.raw;toggled=>{root.seek(root.tick);}}
        CheckBox {text:"Hide unknowns";checked <=> root.hide-refs;toggled=>{root.seek(root.tick);}}
      }
      Text {text:"Gold edge = camera    Solid = radar    Purple = other feed    Ring = interpolation    ~ forecast    ? unknown, reference only    White = ball";color:#becdd7;}
    }
 }
}

type Point = (i32, f64, f64, u8, i32);
#[derive(Deserialize, Clone)]
struct Flight {
    z: f64,
    #[serde(default)]
    samples: Option<[[f64; 3]; 4]>,
}
#[derive(Deserialize, Clone)]
struct ResetLink {
    team: [i8; 11],
    other: [i8; 11],
    ball: bool,
}
#[derive(Deserialize, Clone)]
struct Frame {
    #[serde(default)]
    reset_link: Option<ResetLink>,
    #[serde(default)]
    flight3d: Option<Flight>,
    #[serde(default)]
    goal_region: bool,
    #[serde(default)]
    paired_ground: bool,
    #[serde(default)]
    motion30: Vec<(usize, [[f64; 2]; 4])>,
    #[serde(default)]
    contact_motion: Option<usize>,
    live: bool,
    cut: bool,
    team: Vec<Point>,
    other: Vec<Point>,
    ball: Option<(f64, f64, u8)>,
    #[serde(default)]
    stop: bool,
    control: String,
}
#[derive(Deserialize)]
struct Episode {
    first: usize,
    last: usize,
    rows: Vec<(String, usize, String)>,
}
#[derive(Deserialize)]
struct Gap {
    role: String,
    first: usize,
    last: usize,
    category: String,
    repeated: usize,
}
#[derive(Deserialize)]
struct Timeline {
    #[serde(default)]
    state_hz: u32,
    #[serde(default)]
    motion_guides: bool,
    #[serde(default)]
    persistent_slots: bool,
    #[serde(default)]
    continuous: bool,
    #[serde(default)]
    pitch_first: bool,
    schema: i32,
    id: u64,
    title: String,
    vod: String,
    start: f64,
    fps: f64,
    analysis_eligible: bool,
    frames: Vec<Frame>,
    episodes: Vec<Episode>,
    #[serde(default)]
    issues: Vec<Episode>,
    #[serde(default)]
    queue: Vec<Gap>,
    #[serde(default)]
    initial: usize,
    roles: std::collections::BTreeMap<String, String>,
}
#[derive(Deserialize)]
struct Manifest {
    fixture: u64,
    crc: u32,
    revision: String,
    frames: usize,
}
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

pub fn active(dir: &Path, crc: u32) -> Option<std::path::PathBuf> {
    let root = dir.join("pitch-first");
    let m: serde_json::Value =
        serde_json::from_slice(&std::fs::read(root.join("active.json")).ok()?).ok()?;
    let revision = m.get("revision")?.as_str()?;
    if m.get("crc")?.as_u64()? != crc as u64
        || revision.len() != 64
        || !revision.bytes().all(|v| v.is_ascii_hexdigit())
    {
        return None;
    }
    let path = root.join(revision);
    (path.join("manifest.json").is_file() && path.join("timeline.json").is_file()).then_some(path)
}

fn load(dir: &Path) -> Result<(Timeline, String)> {
    let m: Manifest = serde_json::from_slice(&std::fs::read(dir.join("manifest.json"))?)?;
    let bytes = std::fs::read(dir.join("timeline.json"))?;
    if crc32fast::hash(&bytes) != m.crc {
        return Err("Damaged review revision".into());
    }
    let mut d: Timeline = serde_json::from_slice(&bytes)?;
    if d.initial >= d.episodes.len() {
        return Err("Missing opening passage".into());
    }
    d.episodes.append(&mut d.issues);
    for gap in d.queue.drain(..) {
        d.episodes.push(Episode {
            first: gap.first,
            last: gap.last,
            rows: vec![
                (
                    "Missing slot".into(),
                    gap.first,
                    format!("{}    {}", gap.role, gap.category),
                ),
                (
                    "Last absent sample".into(),
                    gap.last,
                    format!("{} repeated readings    identity unresolved", gap.repeated),
                ),
            ],
        });
    }
    if d.schema != 2
        || d.analysis_eligible
        || d.id != m.fixture
        || d.fps != 6.
        || d.frames.len() != m.frames
        || d.frames.is_empty()
        || d.vod.is_empty()
        || !d.vod.bytes().all(|v| v.is_ascii_digit())
        || d.episodes.is_empty()
        || d.episodes.iter().any(|e| {
            e.rows.is_empty()
                || e.first > e.last
                || e.last >= m.frames
                || e.rows.iter().any(|r| r.1 >= m.frames)
        })
        || d.frames.iter().any(|f| {
            [&f.team, &f.other]
                .iter()
                .any(|g| g.len() > 11 || g.iter().any(|p| !(1..=7).contains(&p.3)))
                || f.ball.is_some_and(|p| !(1..=7).contains(&p.2))
        })
    {
        return Err("Unsupported review data".into());
    }
    Ok((d, m.revision))
}

fn sample(d: &Timeline, t: f64) -> Frame {
    let i = t.floor() as usize;
    let mut a = d.frames[i].clone();
    let Some(b) = d.frames.get(i + 1) else {
        return a;
    };
    if !a.live || !b.live || t.fract() == 0. {
        return a;
    }
    // An observed ball reversal can span a reset of the player slots.
    let flight = a.flight3d.as_ref().and_then(|p| p.samples);
    if !a.stop && !b.stop {
        if let (Some(row), Some(p), Some(q), Some(l), Some(r)) =
            (flight, &mut a.flight3d, &b.flight3d, a.ball, b.ball)
        {
            let u = t.fract() * 5.;
            let k = (u.floor() as usize).min(4);
            let left = if k == 0 { [l.0, l.1, p.z] } else { row[k - 1] };
            let right = if k == 4 { [r.0, r.1, q.z] } else { row[k] };
            let [x, y, z] = std::array::from_fn(|j| {
                left[j] + (right[j] - left[j]) * (u - k as f64)
            });
            p.z = z;
            a.ball = Some((x, y, 6));
        }
    }
    let mix = |x: &mut f64, y: &mut f64, u: f64, v: f64, limit: f64| {
        if ((*x - u) * 105. / 194.).hypot((*y - v) * 68. / 106.) <= limit {
            *x += (u - *x) * t.fract();
            *y += (v - *y) * t.fract();
        }
    };
    if b.cut {
        if let Some(link) = &b.reset_link {
            for (row, next, mapping) in [
                (&mut a.team, &b.team, &link.team),
                (&mut a.other, &b.other, &link.other),
            ] {
                for (p, &index) in row.iter_mut().zip(mapping) {
                    if let Some(q) = next.get(index as usize) {
                        if p.3 != 7 && q.3 != 7 {
                            mix(&mut p.1, &mut p.2, q.1, q.2, 3.);
                            p.3 = 6;
                        }
                    }
                }
            }
            if link.ball && flight.is_none() && !a.stop && !b.stop {
                if let (Some(p), Some(q)) = (&mut a.ball, b.ball) {
                    mix(&mut p.0, &mut p.1, q.0, q.1, 7.4);
                    p.2 = 6;
                }
            }
        }
        return a;
    }
    for (row, next) in [(&mut a.team, &b.team), (&mut a.other, &b.other)] {
        let aligned = d.continuous && row.len() == 11 && next.len() == 11;
        for (index, p) in row.iter_mut().enumerate() {
            if aligned && (d.persistent_slots || p.3 >= 5 || next[index].3 >= 5) {
                let q = next[index];
                if d.motion_guides || (p.3 != 7 && q.3 != 7) {
                    mix(&mut p.1, &mut p.2, q.1, q.2, 3.1)
                }
                if d.motion_guides && q.3 == 7 { p.3 = 7; }
                continue;
            }
            if let Some(q) = next
                .iter()
                .find(|q| q.0 == p.0 && q.4 == p.4 && (q.3 == p.3 || d.pitch_first))
            {
                mix(&mut p.1, &mut p.2, q.1, q.2, 3.1)
            }
        }
    }
    if !a.stop && !b.stop && flight.is_none() {
        if let (Some(p), Some(q)) = (&mut a.flight3d, &b.flight3d) {
            p.z += (q.z - p.z) * t.fract();
        }
        if let (Some(p), Some(q)) = (&mut a.ball, b.ball) {
            if (d.motion_guides || (p.2 != 7 && q.2 != 7)) && (p.2 == q.2 || d.pitch_first) {
                mix(&mut p.0, &mut p.1, q.0, q.1, 7.4)
            }
            if d.motion_guides && q.2 == 7 { p.2 = 7; }
        }
    }
    for (j, row) in &d.frames[i].motion30 {
        let u = t.fract() * 5.;
        let k = (u.floor() as usize).min(4);
        let eval = |start: [f64; 2], end: [f64; 2]| {
            let left = if k == 0 { start } else { row[k - 1] };
            let right = if k == 4 { end } else { row[k] };
            std::array::from_fn::<_, 2, _>(|axis| {
                left[axis] + (right[axis] - left[axis]) * (u - k as f64)
            })
        };
        if *j == 22 && (a.contact_motion.is_some() || (!a.stop && !b.stop)) {
            if let (Some(p), Some(l), Some(r)) = (&mut a.ball, d.frames[i].ball, b.ball) {
                [p.0, p.1] = eval([l.0, l.1], [r.0, r.1]);
                if a.contact_motion.is_some() {
                    p.2 = 6;
                }
            }
        } else if *j < 22 {
            let (out, start, end) = if *j < 11 {
                (&mut a.team, &d.frames[i].team, &b.team)
            } else {
                (&mut a.other, &d.frames[i].other, &b.other)
            };
            let col = *j % 11;
            if let (Some(p), Some(l), Some(r)) = (out.get_mut(col), start.get(col), end.get(col)) {
                [p.1, p.2] = eval([l.1, l.2], [r.1, r.2]);
            }
        }
    }
    a
}

fn database(file: &Path) -> Result<Connection> {
    let c = Connection::open(file)?;
    c.execute_batch(
        "CREATE TABLE IF NOT EXISTS reviews(
 revision TEXT, episode INTEGER, item INTEGER, state TEXT, note TEXT,
 PRIMARY KEY(revision,episode,item));
 CREATE TABLE IF NOT EXISTS changes(
 id INTEGER PRIMARY KEY, revision TEXT, episode INTEGER, item INTEGER, state TEXT, note TEXT,
 changed TEXT DEFAULT CURRENT_TIMESTAMP);",
    )?;
    Ok(c)
}
struct Session {
    d: Timeline,
    revision: String,
    db: Connection,
    event: usize,
    row: usize,
}
impl Session {
    fn save(&mut self, state: &str, note: &str) -> Result<()> {
        if !matches!(state, "open" | "confirmed" | "disputed") {
            return Err("Invalid state".into());
        }
        let tx = self.db.transaction()?;
        let args = params![
            self.revision,
            self.event,
            self.row,
            state,
            if state == "open" { "" } else { note }
        ];
        if tx.execute("INSERT INTO reviews VALUES(?1,?2,?3,?4,?5) ON CONFLICT(revision,episode,item)
 DO UPDATE SET state=excluded.state,note=excluded.note WHERE state<>excluded.state OR note<>excluded.note",args)?!=0 {
 tx.execute("INSERT INTO changes(revision,episode,item,state,note) VALUES(?1,?2,?3,?4,?5)",args)?;
 }
        tx.commit()?;
        Ok(())
    }
    fn draw(&self, w: &ReviewWindow, t: f64) {
        let t = t.clamp(0., (self.d.frames.len() - 1) as f64);
        let mut f = sample(&self.d, t);
        if w.get_raw() {
            f = self.d.frames[t.floor() as usize].clone();
            f.team.retain(|p| matches!(p.3, 1 | 3 | 4));
            f.other.retain(|p| matches!(p.3, 1 | 3 | 4));
            f.ball = f.ball.filter(|p| matches!(p.2, 1 | 3 | 4));
        } else if w.get_hide_refs() {
            f.team.retain(|p| p.3 != 7);
            f.other.retain(|p| p.3 != 7);
            f.ball = f.ball.filter(|p| p.2 != 7);
        }
        let mut dots = vec![];
        let mut add = |x: f64, y: f64, state: u8, color: u32, label: String| {
            dots.push(Marker {
                px: (0.03 + (x - 14.) * 0.94 / 194.) as f32,
                py: (0.04 + (y - 11.) * 0.92 / 106.) as f32,
                tone: slint::Color::from_argb_encoded(color),
                peer: state == 3,
                ball: color == 0xffffffff,
                estimated: state == 2 || state >= 5,
                camera: state == 4,
                legend: match state { 7 => "?".into(), 6 => "~".into(), _ => label.into() },
            })
        };
        for p in &f.other {
            add(p.1, p.2, p.3, 0xffff948b, String::new())
        }
        for p in &f.team {
            add(
                p.1,
                p.2,
                p.3,
                0xff76e8cd,
                self.d
                    .roles
                    .get(&p.0.to_string())
                    .cloned()
                    .unwrap_or_default(),
            )
        }
        if let Some(p) = f.ball {
            add(p.0, p.1, p.2, 0xffffffff, String::new())
        }
        w.set_dots(ModelRc::new(VecModel::from(dots)));
        w.set_tick(t as f32);
        let ball = match f.ball.map(|p| p.2) {
            Some(_) if f.goal_region => "goal area estimate",
            Some(_) if f.paired_ground => "two-camera estimate",
            Some(1) => "radar", Some(3) => "peer", Some(4) => "camera",
            Some(2 | 5) => "interpolated", Some(6) => "forecast", Some(7) => "reference only",
            _ => "unknown",
        };
        let refs = f.team.iter().chain(&f.other).filter(|p| p.3 == 7).count();
        let ball = match &f.flight3d {
            Some(flight) => format!("{ball}    estimated height {:.1} m", flight.z),
            None => ball.to_string(),
        };
        w.set_status(format!("Source {:.2} s    /    Sample {:.2}    /    {} + {} markers    /    {} player references    /    Ball {}    /    {}",self.d.start+t/6.,t,f.team.len(),f.other.len(),refs,ball,f.control).into());
    }
    fn focus(&self, w: &ReviewWindow) -> Result<()> {
        let e = &self.d.episodes[self.event];
        let (label, t, evidence) = &e.rows[self.row];
        let (state, note): (String, String) = self
            .db
            .query_row(
                "SELECT state,note FROM reviews WHERE revision=? AND episode=? AND item=?",
                params![self.revision, self.event, self.row],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .optional()?
            .unwrap_or(("open".into(), String::new()));
        w.set_detail(
            format!(
                "Passage {} of {}    {}–{}\n\n{} / {}    {}\n{}\n\nSample {}",
                self.event + 1,
                self.d.episodes.len(),
                e.first,
                e.last,
                self.row + 1,
                e.rows.len(),
                label,
                evidence,
                t
            )
            .into(),
        );
        w.set_saved(state.into());
        w.set_note(note.into());
        w.set_playing(false);
        self.draw(w, *t as f64);
        Ok(())
    }
}
pub fn run(dir: &Path) -> Result<()> {
    let (d, revision) = load(dir)?;
    let opening = d.initial;
    let gaps = d
        .episodes
        .iter()
        .position(|e| e.rows[0].0 == "Missing slot");
    let conflict = d
        .episodes
        .iter()
        .position(|e| e.rows[0].0 == "Disputed anchor");
    let w = ReviewWindow::new()?;
    w.set_heading(d.title.clone().into());
    w.set_limit((d.frames.len() - 1) as f32);
    let s = Rc::new(RefCell::new(Session {
        d,
        revision,
        db: database(&dir.join("review.sqlite"))?,
        event: opening,
        row: 0,
    }));
    s.borrow().focus(&w)?;
    let a = s.clone();
    let ui = w.as_weak();
    w.on_jump(move || {
        if let Some(w) = ui.upgrade() {
            let mut a = a.borrow_mut();
            a.event = [conflict, gaps]
                .into_iter()
                .flatten()
                .find(|i| *i > a.event)
                .unwrap_or(opening);
            a.row = 0;
            if let Err(e) = a.focus(&w) {
                w.set_saved(e.to_string().into())
            }
        }
    });
    let a = s.clone();
    let ui = w.as_weak();
    w.on_seek(move |t| {
        if let Some(w) = ui.upgrade() {
            w.set_playing(false);
            a.borrow().draw(&w, t.round() as f64)
        }
    });
    let a = s.clone();
    let ui = w.as_weak();
    w.on_step(move |by| {
        if let Some(w) = ui.upgrade() {
            let mut a = a.borrow_mut();
            a.event = (a.event as i32 + by).rem_euclid(a.d.episodes.len() as i32) as usize;
            a.row = 0;
            if let Err(e) = a.focus(&w) {
                w.set_saved(e.to_string().into())
            }
        }
    });
    let a = s.clone();
    let ui = w.as_weak();
    w.on_choose(move |by| {
        if let Some(w) = ui.upgrade() {
            let mut a = a.borrow_mut();
            a.row =
                (a.row as i32 + by).rem_euclid(a.d.episodes[a.event].rows.len() as i32) as usize;
            if let Err(e) = a.focus(&w) {
                w.set_saved(e.to_string().into())
            }
        }
    });
    let a = s.clone();
    let ui = w.as_weak();
    w.on_record(move |state: slint::SharedString| {
        if let Some(w) = ui.upgrade() {
            let mut a = a.borrow_mut();
            if let Err(e) = a.save(&state, &w.get_note()).and_then(|_| a.focus(&w)) {
                w.set_saved(e.to_string().into())
            }
        }
    });
    let ui = w.as_weak();
    w.on_toggle(move || {
        if let Some(w) = ui.upgrade() {
            w.set_playing(!w.get_playing())
        }
    });
    let a = s.clone();
    let ui = w.as_weak();
    w.on_source(move || {
        if let Some(w) = ui.upgrade() {
            let a = a.borrow();
            let sec = (a.d.start + w.get_tick() as f64 / 6. - 3.).max(0.) as u64;
            if let Err(e) = std::process::Command::new("explorer.exe")
                .arg(format!(
                    "https://www.twitch.tv/videos/{}?t={}s",
                    a.d.vod, sec
                ))
                .spawn()
            {
                w.set_saved(e.to_string().into())
            }
        }
    });
    let timer = slint::Timer::default();
    let ui = w.as_weak();
    let rate = if s.borrow().d.state_hz == 30 { 5.0 } else { 4.0 };
    timer.start(
        slint::TimerMode::Repeated,
        std::time::Duration::from_secs_f64(1. / (6. * rate)),
        move || {
            if let Some(w) = ui.upgrade() {
                if w.get_playing() {
                    s.borrow().draw(&w, ((w.get_tick() as f64 * rate).round() + 1.) / rate);
                    if w.get_tick() >= w.get_limit() {
                        w.set_playing(false)
                    }
                }
            }
        },
    );
    w.run()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn hash(d: &Timeline) -> u32 {
        let mut h = 2166136261u32;
        let mut feed = |v: u32| h = (h ^ v).wrapping_mul(16777619);
        let pos = |x: f64| (x * 1000. + 0.500001).floor() as u32;
        for j in (0..=4 * (d.frames.len() - 1)).rev() {
            let f = sample(d, j as f64 / 4.);
            feed(j as u32);
            feed(pos(d.start + j as f64 / 24.));
            feed(f.live as u32);
            feed(f.cut as u32);
            for group in [&f.team, &f.other] {
                feed(group.len() as u32);
                for p in group {
                    feed(p.0 as u32);
                    feed(pos(p.1));
                    feed(pos(p.2));
                    feed(p.3 as u32);
                    feed(p.4 as u32)
                }
            }
            if let Some((x, y, s)) = f.ball {
                feed(s as u32);
                feed(pos(x));
                feed(pos(y))
            } else {
                feed(0)
            }
            for b in f.control.bytes() {
                feed(b as u32)
            }
        }
        h
    }

    #[test]
    #[ignore = "requires generated browser revisions"]
    fn cross_client() -> Result<()> {
        let root = std::env::var("SIEGE_REVIEW_DIR")
            .unwrap_or_else(|_| "validation/reconstruction-20261213T125818430401Z".into());
        let names: &[&str] = if Path::new(&root).join("mindset").exists()
            || Path::new(&root).join("villarreal").exists() {
            &["noir", "mindset", "villarreal"]
        } else {
            &["siege", "noir"]
        };
        for &name in names {
            let dir = Path::new(&root).join(name);
            let (d, revision) = load(&dir)?;
            let check: (u32, usize) =
                serde_json::from_slice(&std::fs::read(dir.join("browser-check.json"))?)?;
            assert_eq!((hash(&d), d.episodes.len()), check);
            for (i, frame) in d.frames.iter().enumerate() {
                if let Some(row) = frame.flight3d.as_ref().and_then(|f| f.samples) {
                    for (j, expected) in row.iter().enumerate() {
                        let f = sample(&d, i as f64 + (j + 1) as f64 / 5.);
                        let (x, y, state) = f.ball.unwrap();
                        assert_eq!(state, 6);
                        let xyz = [x, y, f.flight3d.unwrap().z];
                        for k in 0..3 {
                            assert!((xyz[k] - expected[k]).abs() < 1e-6);
                        }
                        if d.frames[i + 1].cut && d.frames[i + 1].reset_link.is_none() {
                            assert_eq!(f.team, frame.team);
                            assert_eq!(f.other, frame.other);
                        }
                    }
                }
            }
            if name == "siege" {
                let event = d
                    .episodes
                    .iter()
                    .position(|e| e.first == 3889 && e.last == 3899)
                    .unwrap();
                let file = std::env::temp_dir().join(format!(
                    "siege-test-{}-{}.sqlite",
                    std::process::id(),
                    chrono::Utc::now().timestamp_nanos_opt().unwrap()
                ));
                let mut s = Session {
                    d,
                    revision,
                    db: database(&file)?,
                    event,
                    row: 3,
                };
                s.save("confirmed", "collection")?;
                s.save("confirmed", "collection")?;
                s.row = 5;
                s.save("disputed", "unresolved")?;
                s.db = database(&file)?;
                assert_eq!(
                    s.db.query_row("SELECT count(*) FROM changes", [], |r| r.get::<_, usize>(0))?,
                    2
                );
                s.save("open", "")?;
                assert_eq!(
                    s.db.query_row(
                        "SELECT item FROM reviews WHERE state='confirmed'",
                        [],
                        |r| r.get::<_, usize>(0)
                    )?,
                    3
                );
                assert_eq!(
                    s.db.query_row("SELECT count(*) FROM changes", [], |r| r.get::<_, usize>(0))?,
                    3
                );
                drop(s);
                std::fs::remove_file(file)?;
            }
        }
        Ok(())
    }
}
