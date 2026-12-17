//! Native fixture inspection. Timeline IO and all worker calls are off the
//! event thread. Only the displayed 23 markers are updated during playback.
use crate::timeline::{AIR, BALL, PHASE, RESTART, SLOTS, STOP};
use crate::{
    fixture_data::{self, Choice, Fixture, Loaded},
    scouting_videos, worker_ipc, AppWindow, AuditDot, AuditEvent, AuditGap, AuditState, CameraBox,
};
use serde_json::json;
use slint::{ComponentHandle, Model, ModelRc, SharedString, Timer, TimerMode, VecModel};
use std::cell::RefCell;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::time::{Duration, Instant};

fn text_list(data: impl IntoIterator<Item = String>) -> ModelRc<SharedString> {
    ModelRc::new(VecModel::from(
        data.into_iter()
            .map(Into::into)
            .collect::<Vec<SharedString>>(),
    ))
}
fn stamp(seconds: f64) -> String {
    let t = seconds.max(0.) as u32;
    format!("{}:{:02}", t / 60, t % 60)
}

enum Response {
    View(Loaded),
    Decision(Loaded, i64, bool),
    Submitted(String),
    Report(String),
    Picked(Option<PathBuf>, bool),
}

type Result<T> = std::result::Result<T, String>;
struct Session {
    db: PathBuf,
    choices: Vec<Choice>,
    game: Option<Fixture>,
    dots: Rc<VecModel<AuditDot>>,
    pending: Option<Receiver<Result<Response>>>,
    at: f64,
    last: Instant,
    last_tick: Option<usize>,
    visible: Vec<usize>,
    gaps: Vec<std::ops::Range<usize>>,
    event: Option<usize>,
    person: Option<usize>,
    marker: Option<usize>,
    trace: Option<(usize, usize, usize)>,
    playing: bool,
    resume_at: Option<f64>,
}

impl Session {
    fn new(db: &Path) -> Self {
        Self {
            db: db.to_owned(),
            choices: vec![],
            game: None,
            dots: Rc::new(VecModel::from(vec![AuditDot::default(); SLOTS])),
            pending: None,
            at: 0.,
            last: Instant::now(),
            last_tick: None,
            visible: vec![],
            gaps: vec![],
            event: None,
            person: None,
            marker: None,
            trace: None,
            playing: false,
            resume_at: None,
        }
    }
    fn launch(
        &mut self,
        ui: &AppWindow,
        f: impl FnOnce(PathBuf) -> Result<Response> + Send + 'static,
    ) {
        if self.pending.is_some() {
            return;
        }
        let (send, recv) = mpsc::sync_channel(1);
        let path = self.db.clone();
        let a = ui.global::<AuditState>();
        self.play(ui, false);
        a.set_busy(true);
        self.pending = Some(recv);
        std::thread::spawn(move || {
            let _ = send.send(f(path));
        });
    }
    fn open(&mut self, u: &AppWindow, mid: i32, key: Option<String>) {
        if self.pending.is_some() {
            return;
        }
        u.set_appearances_visible(false);
        u.set_dossier_open(false);
        u.set_compare_open(false);
        u.set_queue_open(false);
        if u.get_clip_visible() {
            u.invoke_clip_control("close".into(), 0.);
        }
        u.set_active_tab(0);
        let a = u.global::<AuditState>();
        a.set_message("".into());
        a.set_ready(false);
        a.set_published(false);
        self.resume_at = None;
        self.launch(u, move |db| {
            fixture_data::load(&db, mid, key.as_deref()).map(Response::View)
        });
    }

    fn set_view(&mut self, u: &AppWindow, loaded: Loaded, focus: Option<i64>) {
        let a = u.global::<AuditState>();
        self.choices = loaded.choices;
        a.set_fixtures(text_list(self.choices.iter().map(|x| x.label.clone())));
        a.set_fixture(loaded.selected as i32);
        self.game = loaded.game;
        a.set_ready(self.game.is_some());
        a.set_headline("".into());
        a.set_date("".into());
        a.set_published(false);
        self.marker = None;
        self.event = None;
        self.trace = None;
        self.person = None;
        self.last_tick = None;
        self.visible.clear();
        self.gaps.clear();
        a.set_gaps(ModelRc::default());
        let Some(g) = self.game.as_ref() else { return };
        let track = &g.track;
        self.gaps = track.gaps();
        let base = track.times[0];
        let duration = (track.end() - base).max(0.001);
        let fraction = |tick: usize| track.times.get(tick).map_or(1., |&t| ((t - base) / duration) as f32);
        a.set_gaps(ModelRc::new(VecModel::from(self.gaps.iter().map(|span| AuditGap {
            start: fraction(span.start),
            end: if span.end < track.times.len()
                && track.times[span.end] - track.times[span.end - 1] > 0.36 {
                fraction(span.end - 1)
            } else { fraction(span.end) },
        }).collect::<Vec<_>>())));
        let (time, event) = g.opening();
        self.at = self
            .resume_at
            .take()
            .unwrap_or(time)
            .clamp(g.track.times[0], g.track.end());
        a.set_published(g.published);
        a.set_home(if g.orientation > 1 {
            "Side 1".into()
        } else {
            g.home.clone().into()
        });
        a.set_away(if g.orientation > 1 {
            "Side 2".into()
        } else {
            g.away.clone().into()
        });
        a.set_date(g.date.clone().into());
        a.set_message(g.status.clone().into());
        a.set_coverage(g.coverage.clone().into());
        a.set_match_id(g.mid.to_string().into());
        a.set_category(0);
        a.set_participants(text_list(std::iter::once("All players".to_owned()).chain(
            g.people.iter().map(|p| {
                let flag = if p.withheld { "    Withdrawn" } else { "" };
                format!("{}    {}    {}{flag}", p.position, p.name, g.club(p.side))
            }),
        )));
        let person = focus.and_then(|id| g.people.iter().position(|p| p.uid == id));
        a.set_player(person.map_or(0, |p| p as i32 + 1));
        a.set_dots(ModelRc::from(self.dots.clone()));
        self.list(u);
        let next = if focus.is_some() {
            self.nearest()
        } else {
            event
        };
        self.inspect(u, next, None);
        self.draw(u);
    }

    fn list(&mut self, u: &AppWindow) {
        let Some(g) = self.game.as_ref() else { return };
        let a = u.global::<AuditState>();
        let person = usize::try_from(a.get_player() - 1).ok();
        self.visible = g
            .events
            .iter()
            .enumerate()
            .filter(|(_, e)| e.matches(a.get_category(), person))
            .map(|(i, _)| i)
            .collect();
        let rows = self
            .visible
            .iter()
            .map(|&i| {
                let e = &g.events[i];
                let title = e.title();
                // Every row keys off the same PTS axis as the transport.
                // The in-game scoreboard is intermittent and advances faster.
                let stamp = stamp(g.track.times[e.start] - g.track.times[0]);
                let shown = person.and_then(|pid| e.credits.iter().find(|c| c.person == pid))
                    .or_else(|| e.credits.first());
                let detail = if let Some(c) = shown {
                    let p = &g.people[c.person];
                    let kind = if c.duty == "actor" {
                        String::new()
                    } else {
                        format!("    {}", c.duty)
                    };
                    format!("{}    {}{kind}", p.position, p.name)
                } else if g.orientation > 1 {
                    "Unattributed".to_string()
                } else {
                    e.side.map(|s| g.club(s).to_owned()).unwrap_or_default()
                };
                AuditEvent {
                    index: i as i32,
                    title: title.into(),
                    stamp: stamp.into(),
                    detail: detail.into(),
                    uncertain: e.outcome == "unresolved",
                    away: e.side == Some(1),
                }
            })
            .collect::<Vec<_>>();
        a.set_events(ModelRc::new(VecModel::from(rows)));
    }

    fn nearest(&self) -> Option<usize> {
        let g = self.game.as_ref()?;
        let t = g.track.tick(self.at);
        let j = self.visible.partition_point(|&i| g.events[i].start <= t);
        self.visible.get(j.saturating_sub(1)).copied()
    }

    fn inspect(&mut self, u: &AppWindow, index: Option<usize>, subject: Option<usize>) {
        let Some(g) = self.game.as_ref() else { return };
        let a = u.global::<AuditState>();
        let event = index.and_then(|j| g.events.get(j));
        a.set_event_clock(event.and_then(|e| e.clock)
            .map(|s| format!("Match {}", stamp(s as f64))).unwrap_or_default().into());
        self.event = index;
        self.person = None;
        self.trace = None;
        self.marker = None;
        self.last_tick = None;
        a.set_can_edit(false);
        a.set_withdrawn(false);
        a.set_span_start(0.);
        a.set_span_end(0.);
        a.set_detail("".into());
        a.set_proof("".into());
        a.set_values("".into());
        a.set_subjects(ModelRc::default());
        a.set_subject(-1);
        a.set_focus_event(index.map_or(-1, |i| i as i32));
        a.set_focus_row(
            index
                .and_then(|i| self.visible.binary_search(&i).ok())
                .map_or(-1, |i| i as i32),
        );
        let filter = usize::try_from(a.get_player() - 1)
            .ok()
            .filter(|&i| i < g.people.len());
        let Some(e) = event else {
            if let Some(ix) = filter {
                let p = &g.people[ix];
                self.person = Some(ix);
                a.set_can_edit(g.published && p.withheld);
                a.set_withdrawn(p.withheld);
                a.set_headline(format!("{}    {}", p.name, p.position).into());
                a.set_proof(if p.withheld {
                    "Identity withdrawn for this fixture".into()
                } else {
                    "No attributed event in this selection".into()
                });
            } else {
                a.set_headline("Select an event or marker".into());
            }
            return;
        };
        let idx = subject
            .or_else(|| filter.and_then(|i| e.credits.iter().position(|cr| cr.person == i)))
            .unwrap_or(0);
        if !e.credits.is_empty() {
            a.set_subjects(text_list(e.credits.iter().map(|cr| {
                let p = &g.people[cr.person];
                format!(
                    "{}    {}    {}",
                    p.position,
                    p.name,
                    if cr.duty == "actor" {
                        "primary"
                    } else {
                        &cr.duty
                    }
                )
            })));
            a.set_subject(idx as i32);
        }
        let Some(cr) = e.credits.get(idx) else {
            a.set_headline(e.title().into());
            a.set_proof(e.reason.clone().into());
            a.set_detail(if g.published {
                "Team evidence only".into()
            } else {
                "Unpublished recording".into()
            });
            return;
        };
        let p = &g.people[cr.person];
        self.person = Some(cr.person);
        self.trace = Some((cr.slot, cr.first, cr.last));
        a.set_can_edit(g.published);
        a.set_withdrawn(p.withheld);
        a.set_headline(format!("{}    {}", p.name, p.position).into());
        let first = g.track.times[0];
        a.set_proof(format!("{}    {}", cr.evidence, stamp(g.track.times[cr.cue] - first)).into());
        a.set_values(cr.values.clone().into());
        let lo = g.track.times[cr.first];
        let hi = g.track.times[cr.last];
        let times = if cr.first == cr.last {
            format!("Cue {}", stamp(lo - first))
        } else {
            format!("Track {}–{}", stamp(lo - first), stamp(hi - first))
        };
        a.set_detail(format!("{times}    {}", g.club(p.side)).into());
        let length = (g.track.end() - first).max(0.001);
        a.set_span_start(((lo - first) / length) as f32);
        a.set_span_end(((hi - first) / length) as f32);
    }

    fn draw(&mut self, u: &AppWindow) {
        let Some(g) = self.game.as_ref() else { return };
        let a = u.global::<AuditState>();
        let (tick, f) = g.track.sample(self.at);
        let dur = g.track.end();
        let base = g.track.times[0];
        if self.last_tick != Some(tick) {
            self.last_tick = Some(tick);
            let observed = g.track.frames[tick].points.iter().filter(|p| p.direct()).count();
            let supported = g.track.frames[tick].points.iter().filter(|p| p.supported()).count();
            let state = if !f.live() {
                "Outside active play".to_owned()
            } else if f.missing_kicker {
                "Corner    Taker missing from the 22 tracks".to_owned()
            } else if f.flags & (RESTART | PHASE | STOP) != 0 {
                "Stoppage".to_owned()
            } else {
                let ball = if f.points[BALL].disputed {
                    "Ball disputed".into()
                } else if f.flags & AIR != 0 && f.points[BALL].supported() {
                    f.height
                        .filter(|h| *h > 0.)
                        .map_or("Airborne".into(), |h| format!("Ball {h:.1} m"))
                } else if f.points[BALL].supported() {
                    format!("Ball    {}", f.points[BALL].source())
                } else {
                    "Ball unseen".into()
                };
                format!(
                    "{observed} measured    {} estimated    {} unseen    {ball}",
                    supported - observed,
                    23 - supported
                )
            };
            let state = match g.track.file_clock(tick, self.at) {
                (Some(half), offset) => format!("File {half}   {}    {state}", stamp(offset)),
                _ => state,
            };
            a.set_status(state.into());
            a.set_time(format!("{} / {}", stamp(self.at - base), stamp(dur - base)).into());
        }
        a.set_progress(((self.at - base) / (dur - base).max(0.001)) as f32);
        let camera = match f.footprint() {
            Some([[ax, ay], [bx, by], [cx, cy], [dx, dy]]) => CameraBox {
                valid: true,
                ax,
                ay,
                bx,
                by,
                cx,
                cy,
                dx,
                dy,
            },
            None => CameraBox::default(),
        };
        a.set_camera(camera);
        for (i, p) in f.points.iter().enumerate() {
            let traced = self
                .trace
                .is_some_and(|(slot, first, last)| slot == i && (first..=last).contains(&tick))
                && p.supported() && !p.disputed;
            let name = if traced {
                self.person
                    .map(|person| g.people[person].name.clone())
                    .unwrap_or_default()
            } else if i == BALL {
                "Ball".to_owned()
            } else {
                format!("Track {}    {}", i % 11 + 1, p.source())
            };
            let dot = AuditDot {
                slot: i as i32,
                px: p.x,
                py: p.y,
                seen: p.supported(),
                measured: p.direct(),
                away: i != BALL && (i / 11) ^ (g.orientation.min(1)) == 1,
                disputed: p.disputed,
                label: name.into(),
                highlighted: traced || self.marker == Some(i),
                lift: if i == BALL && f.flags & AIR != 0 && !p.disputed {
                    f.height.unwrap_or_default().max(0.)
                } else {
                    0.
                },
            };
            if self.dots.row_data(i).as_ref() != Some(&dot) {
                self.dots.set_row_data(i, dot)
            }
        }
    }

    fn play(&mut self, u: &AppWindow, on: bool) {
        self.playing = on;
        u.global::<AuditState>().set_playing(on);
        self.last = Instant::now();
    }
    fn jump(&mut self, u: &AppWindow, time: f64, choose: bool) {
        let Some(g) = self.game.as_ref() else { return };
        self.at = time.clamp(g.track.times[0], g.track.end());
        self.last = Instant::now();
        if choose {
            let nearest = self.nearest().filter(|&i| {
                let e = &g.events[i];
                let t = g.track.tick(self.at);
                t >= e.start && t <= e.end
            });
            if self.event != nearest {
                self.inspect(u, nearest, None);
            }
        }
        self.draw(u);
    }

    fn marker(&mut self, u: &AppWindow, slot: usize) {
        let Some(g) = self.game.as_ref() else { return };
        let tick = g.track.tick(self.at);
        let Some(p) = g.track.sample(self.at).1.points.get(slot).copied() else {
            return;
        };
        let a = u.global::<AuditState>();
        self.play(u, false);
        let hit = self.game.as_ref().and_then(|g| {
            self.visible
                .iter()
                .filter_map(|&i| {
                    let e = &g.events[i];
                    e.credits
                        .iter()
                        .position(|cr| cr.slot == slot && tick >= cr.first && tick <= cr.last)
                        .map(|j| (tick.abs_diff(e.start), i, j))
                })
                .min()
        });
        if let Some((_, i, j)) = hit.filter(|_| !p.disputed && p.supported()) {
            self.inspect(u, Some(i), Some(j));
        } else {
            self.inspect(u, None, None);
            self.person = None;
            self.marker = Some(slot);
            a.set_can_edit(false);
            a.set_headline(if slot == BALL {
                "Ball".into()
            } else {
                format!("Track {}", slot % 11 + 1).into()
            });
            a.set_proof(format!("{}    {:.1} m, {:.1} m", p.source(), p.x, p.y).into());
            a.set_detail(if p.disputed {
                if slot == BALL { "Ball position disputed".into() } else { "Identity disputed".into() }
            } else if slot == BALL {
                if let Some(g) = &self.game {
                    let (part, at) = g.track.file_clock(tick,self.at);
                    match part {
                        Some(half) => format!("File {half}    {}",stamp(at)),
                        None => format!("Recording offset {}",stamp(at)),
                    }.into()
                } else {
                    "".into()
                }
            } else if p.sigma > 0 {
                "No verified name at this instant".into()
            } else {
                "".into()
            });
        }
        self.draw(u);
    }

    fn submit(&mut self, u: &AppWindow) {
        let a = u.global::<AuditState>();
        let num = |raw: SharedString| raw.trim().parse::<u32>().ok();
        let Some(mid) = num(a.get_match_id()).filter(|&n| n > 0) else {
            a.set_message("Enter a completed fixture ID".into());
            return;
        };
        let paired = a.get_paired();
        let start = if paired || a.get_start().trim().is_empty() {
            Some(0)
        } else {
            num(a.get_start())
        };
        let duration = if paired || a.get_duration().trim().is_empty() {
            Some(None)
        } else {
            num(a.get_duration())
                .filter(|n| (15..=1800).contains(n))
                .map(Some)
        };
        let (Some(start), Some(duration)) = (start, duration) else {
            a.set_message("Enter whole seconds and a length of 15 to 1,800 seconds".into());
            return;
        };
        let path = PathBuf::from(a.get_recording().trim().trim_matches('"'));
        if !path.is_absolute() || !path.is_file() {
            a.set_message("Choose a local video file".into());
            return;
        }
        let second_path = if paired {
            let other = PathBuf::from(a.get_second_recording().trim().trim_matches('"'));
            if !other.is_absolute() || !other.is_file() || path == other {
                a.set_message("Choose a different file for the second half".into());
                return;
            }
            Some(other)
        } else {
            None
        };
        let tags = [
            a.get_home_tag().trim().to_uppercase(),
            a.get_away_tag().trim().to_uppercase(),
        ];
        if tags.iter().any(|s| !s.is_empty())
            && (tags[0] == tags[1]
                || tags.iter().any(|s| {
                    !(2..=4).contains(&s.len()) || !s.bytes().all(|b| b.is_ascii_alphanumeric())
                }))
        {
            a.set_message("Use both scoreboard tags or leave both blank".into());
            return;
        }
        a.set_message("Checking the lineup and recording…".into());
        self.launch(u, move |db| {
            let result = worker_ipc::call(
                &db,
                "submit",
                json!({"mid":mid,"path":path,"second_path":second_path,
                    "start":start,"duration":duration,"tags":tags}),
            )?;
            let text = match result["state"].as_str() {
                Some("QUEUED") if result["existing"] != true => "Recording queued",
                Some("PUBLISHED") => "Already analysed",
                Some("REVIEW") => "Already analysed and held for review",
                Some("REJECTED_CAMERA") => "Unsupported camera",
                _ => "Already in the queue",
            };
            Ok(Response::Submitted(format!("{text}    #{mid}")))
        });
    }

    fn command(&mut self, u: &AppWindow, cmd: &str, value: i32) {
        let a = u.global::<AuditState>();
        let index = value.max(0) as usize;
        if self.pending.is_some() && cmd != "jobs" {
            return;
        }
        match cmd {
            "open" => {
                let mid = if value == 0 {
                    self.game.as_ref().map_or(0, |g| g.mid)
                } else {
                    value
                };
                self.open(u, mid, None)
            }
            "fixture" => {
                if let Some(choice) = self.choices.get(index).cloned() {
                    self.open(u, choice.mid, Some(choice.revision));
                }
            }
            "jobs" => {
                self.play(u, false);
                crate::scouting_queue::refresh(u, &crate::scouting_queue::library(&self.db));
                u.invoke_show_video_library();
                u.set_show_jobs(true);
            }
            "library" => {
                self.play(u, false);
                u.invoke_lib_search(0);
            }
            "browse" => {
                a.set_importing(true);
                self.launch(u, move |_| Ok(Response::Picked(pick_file(), index == 1)));
            }
            "submit" => self.submit(u),
            "event" => {
                let Some(t) = self
                    .game
                    .as_ref()
                    .and_then(|g| g.events.get(index).map(|e| g.track.times[e.start]))
                else {
                    return;
                };
                self.play(u, false);
                self.inspect(u, Some(index), None);
                self.jump(u, t, false);
            }
            "marker" => self.marker(u, index),
            "player" | "category" => {
                self.play(u, false);
                if cmd == "player" {
                    a.set_player(value);
                } else {
                    a.set_category(value);
                }
                self.list(u);
                let next = self.visible.first().copied();
                self.inspect(u, next, None);
                if let Some(i) = next {
                    let g = self.game.as_ref().unwrap();
                    self.jump(u, g.track.times[g.events[i].start], false);
                } else {
                    self.draw(u);
                }
            }
            "subject" => {
                self.inspect(u, self.event, Some(index));
                self.draw(u);
            }
            "play" => {
                let Some(g) = self.game.as_ref() else { return };
                if self.at >= g.track.end() {
                    self.at = g.track.times[0];
                }
                self.play(u, !self.playing);
            }
            "skip" => self.jump(u, self.at + value as f64, true),
            "step" => {
                let Some(g) = &self.game else { return };
                let at = g.track.step(self.at, value > 0);
                self.play(u, false);
                self.jump(u, at, true);
            }
            "gap" if !self.gaps.is_empty() => {
                let Some(g) = &self.game else { return };
                let tick = g.track.tick(self.at);
                let j = self.gaps.partition_point(|r| r.start <= tick) % self.gaps.len();
                let interval = &self.gaps[j];
                let at = g.track.times[interval.start];
                let missing_ball = g.track.frames[interval.clone()].iter()
                    .filter(|f| !f.points[BALL].supported()).count();
                let note = format!("Gap {} of {}    {} samples    Ball missing in {}",
                    j+1, self.gaps.len(), interval.len(), missing_ball);
                self.play(u, false);
                self.jump(u, at, true);
                a.set_message(note.into());
            }
            "speed" => {
                a.set_speed(value.clamp(0, 3));
                self.last = Instant::now();
            }
            "trace" => {
                if let (Some((_, start, _)), Some(g)) = (self.trace, &self.game) {
                    let t = g.track.times[start];
                    self.play(u, false);
                    self.jump(u, t, false);
                }
            }
            "decision" if a.get_can_edit() => {
                let Some(g) = self.game.as_ref().filter(|g| g.published) else {
                    return;
                };
                let Some(p) = self.person.and_then(|k| g.people.get(k)) else {
                    return;
                };
                let (uid, mid, previous, revision, withheld) =
                    (p.uid, g.mid, p.previous, g.revision.clone(), !p.withheld);
                let request = json!({"uid":uid,"mid":mid,"previous":previous,"revision":revision,"withheld":withheld});
                self.resume_at = Some(self.at);
                a.set_message("Updating credited events…".into());
                a.set_can_edit(false);
                self.launch(u, move |db| {
                    worker_ipc::call(&db, "decision", request)?;
                    fixture_data::load(&db, mid, Some(&revision))
                        .map(|game| Response::Decision(game, uid, withheld))
                });
            }
            "export" => {
                if let Some(g) = self.game.as_ref().filter(|g| g.published) {
                    let input = json!({"mid":g.mid,"revision":g.revision});
                    a.set_message("Exporting fixture…".into());
                    self.launch(u, move |db| {
                        let reply = worker_ipc::call(&db, "export", input)?;
                        let file =
                            PathBuf::from(reply["file"].as_str().ok_or("Missing export receipt")?);
                        if !file.is_file()
                            || file.parent() != Some(db.with_file_name("exports").as_path())
                            || file.extension().is_none_or(|x| x != "html")
                        {
                            return Err("Invalid export location".into());
                        }
                        #[cfg(windows)]
                        {
                            use std::os::windows::process::CommandExt;
                            let _ = std::process::Command::new("explorer.exe")
                                .arg(format!("/select,{}", file.display()))
                                .creation_flags(crate::CREATE_NO_WINDOW)
                                .spawn();
                        }
                        Ok(Response::Report(format!("Saved {}", file.display())))
                    });
                }
            }
            _ => {}
        }
    }

    fn tick(&mut self, u: &AppWindow) {
        let a = u.global::<AuditState>();
        if let Some(rx) = &self.pending {
            let reply = match rx.try_recv() {
                Ok(v) => v,
                Err(TryRecvError::Disconnected) => Err("The request was interrupted".into()),
                Err(TryRecvError::Empty) => return,
            };
            self.pending = None;
            a.set_busy(false);
            match reply {
                Err(msg) => {
                    if self.resume_at.is_some() {
                        scouting_videos::invalidate();
                        a.set_ready(false);
                        a.set_published(false);
                        self.game = None;
                        self.resume_at = None;
                    }
                    a.set_message(msg.clone().into());
                    u.set_status_text(msg.into());
                }
                Ok(Response::View(v)) => self.set_view(u, v, None),
                Ok(Response::Decision(v, uid, held)) => {
                    scouting_videos::invalidate();
                    self.set_view(u, v, Some(uid));
                    a.set_message(if held {
                        "Identity withdrawn for this fixture".into()
                    } else {
                        "Identity restored".into()
                    });
                    if u.get_clip_visible() {
                        u.invoke_clip_control("close".into(), 0.);
                    }
                    u.invoke_refresh_scouting();
                    if u.get_dossier_open() {
                        u.invoke_select_dossier_pos(u.get_d_selected_pos());
                    }
                    if u.get_compare_open() {
                        u.invoke_set_compare_pos(u.get_cmp_pos());
                    }
                    if u.get_active_tab() == 4 {
                        u.invoke_load_club(u.get_club_slug());
                    }
                    if u.get_appearances_visible() {
                        u.invoke_refresh_history();
                    }
                }
                Ok(Response::Picked(file, second)) => {
                    if let Some(path) = file {
                        if second {
                            a.set_second_recording(path.to_string_lossy().to_string().into());
                        } else {
                            a.set_recording(path.to_string_lossy().to_string().into());
                        }
                        a.set_message("".into());
                    }
                }
                Ok(Response::Submitted(note)) => {
                    a.set_importing(false);
                    a.set_paired(false);
                    a.set_second_recording("".into());
                    a.set_message(note.into());
                    crate::scouting_queue::refresh(u, &self.db);
                }
                Ok(Response::Report(note)) => a.set_message(note.into()),
            }
        }
        if !self.playing {
            return;
        }
        if u.get_active_tab() != 0 || u.get_appearances_visible() {
            self.play(u, false);
            return;
        }
        let Some(end) = self.game.as_ref().map(|g| g.track.end()) else {
            self.play(u, false);
            return;
        };
        let speed = [0.5, 1., 2., 4.][a.get_speed().clamp(0, 3) as usize];
        let time = self.at + self.last.elapsed().as_secs_f64() * speed;
        self.jump(u, time, true);
        if self.at >= end {
            self.play(u, false);
        }
    }
}

#[cfg(windows)]
fn pick_file() -> Option<PathBuf> {
    use std::os::windows::ffi::OsStringExt;
    use windows_sys::Win32::UI::Controls::Dialogs::*;
    let mut buffer = vec![0_u16; 32768];
    let filters: Vec<u16> = "Recordings\0*.mp4;*.m4v;*.mkv;*.webm;*.mov;*.ts;*.m2ts\0\0"
        .encode_utf16()
        .collect();
    let mut dialog: OPENFILENAMEW = unsafe { std::mem::zeroed() };
    dialog.lStructSize = std::mem::size_of::<OPENFILENAMEW>() as u32;
    dialog.lpstrFilter = filters.as_ptr();
    dialog.lpstrFile = buffer.as_mut_ptr();
    dialog.nMaxFile = buffer.len() as u32;
    dialog.Flags = OFN_EXPLORER
        | OFN_NOCHANGEDIR
        | OFN_FILEMUSTEXIST
        | OFN_PATHMUSTEXIST
        | OFN_DONTADDTORECENT;
    // The UTF-16 buffers outlive this synchronous native picker.
    if unsafe { GetOpenFileNameW(&mut dialog) } == 0 {
        return None;
    }
    let n = buffer.iter().position(|&x| x == 0)?;
    Some(PathBuf::from(std::ffi::OsString::from_wide(&buffer[..n])))
}
#[cfg(not(windows))]
fn pick_file() -> Option<PathBuf> {
    None
}

fn dropped(u: &AppWindow, path: &Path) {
    if !path.is_file() {
        return;
    }
    let a = u.global::<AuditState>();
    if u.get_active_tab() != 0 {
        let mid = if u.get_active_tab() == 7 {
            u.get_lib_mid()
        } else {
            0
        };
        a.set_match_id(if mid > 0 {
            mid.to_string().into()
        } else {
            "".into()
        });
        u.set_appearances_visible(false);
        u.set_compare_open(false);
        u.set_dossier_open(false);
        u.set_queue_open(false);
        u.set_active_tab(0);
    }
    if a.get_importing() && a.get_paired() && !a.get_recording().is_empty()
        && a.get_second_recording().is_empty() {
        a.set_second_recording(path.to_string_lossy().to_string().into());
    } else {
        a.set_recording(path.to_string_lossy().to_string().into());
        a.set_second_recording("".into());
    }
    a.set_importing(true);
    a.set_dropping(false);
    a.set_message("".into());
}

pub fn install(u: &AppWindow, db: &Path) {
    let state = Rc::new(RefCell::new(Session::new(db)));
    // No poll loop while the screen is idle. Playback follows the monotonic
    // clock, independently of display jitter, at a requested 60 Hz.
    let timer = Rc::new(Timer::default());
    let owner = Rc::downgrade(&timer);
    let weak = u.as_weak();
    let session = state.clone();
    timer.start(
        TimerMode::Repeated,
        Duration::from_secs_f64(1. / 60.),
        move || {
            let Some(ui) = weak.upgrade() else { return };
            let mut state = session.borrow_mut();
            state.tick(&ui);
            if state.pending.is_none() && !state.playing {
                if let Some(timer) = owner.upgrade() {
                    timer.stop()
                }
            }
        },
    );
    timer.stop();
    let a = u.global::<AuditState>();
    let weak = u.as_weak();
    let session = state.clone();
    a.on_command(move |cmd, value| {
        let Some(ui) = weak.upgrade() else { return };
        let mut s = session.borrow_mut();
        s.command(&ui, cmd.as_str(), value);
        if s.playing || s.pending.is_some() {
            timer.restart();
        }
    });
    let weak = u.as_weak();
    a.on_seek(move |value| {
        let Some(ui) = weak.upgrade() else { return };
        let mut s = state.borrow_mut();
        if let Some(g) = s.game.as_ref() {
            let first = g.track.times[0];
            let t = first + (g.track.end() - first) * value.clamp(0., 1.) as f64;
            s.jump(&ui, t, true);
        }
    });
    if worker_ipc::enabled(db) {
        let weak = u.as_weak();
        u.on_open_fixture_report(move |mid| {
            if let Some(ui) = weak.upgrade() {
                ui.global::<AuditState>().invoke_command("open".into(), mid);
            }
        });
    }
    use slint::winit_030::{winit::event::WindowEvent, EventResult, WinitWindowAccessor};
    let weak = u.as_weak();
    u.window().on_winit_window_event(move |_, event| {
        if let Some(ui) = weak.upgrade() {
            match event {
                WindowEvent::DroppedFile(p) => dropped(&ui, p),
                WindowEvent::HoveredFile(_) => ui.global::<AuditState>().set_dropping(true),
                WindowEvent::HoveredFileCancelled => ui.global::<AuditState>().set_dropping(false),
                _ => {}
            }
        }
        EventResult::Propagate
    });
}
