use serde::Deserialize;
use serde_json::Value;
use std::collections::HashMap;
use std::path::Path;

#[derive(Clone, Debug)]
pub struct TrackDot {
    pub tid: i32,
    pub x: f32,
    pub y: f32,
    pub is_gk: bool,
    pub username: String,
}

#[derive(Clone, Debug)]
pub struct TrackFrame {
    pub t: f64,
    pub home: Vec<TrackDot>,
    pub away: Vec<TrackDot>,
    pub ball: Option<(f32, f32)>,
    pub stagger_m: f32,
    pub rest_def: i32,
    pub visible: bool,
    pub cut: bool,
}

#[derive(Clone, Debug)]
pub struct MatchEvent {
    pub t: f64,
    pub kind: String,
    pub category: &'static str, // "GOAL" | "SAVE" | "SHOT" | "KEY_PASS" | "LINE_BREAKING_PASS" | "PASS" | "DEFENSIVE" | "OTHER"
    pub side: String,
    pub phase: String,
    pub first_time: bool,
    pub confidence: f32,
    pub detail: String,
    pub player: String,
    pub playstyle: String,
    pub bypassed: i32,
    pub vaep: f32,
    pub xg: f32,
    pub under_pressure: bool,
}

#[derive(Clone, Debug)]
pub struct VodBox {
    pub x1: f32,
    pub y1: f32,
    pub x2: f32,
    pub y2: f32,
    pub team: i32, // 0=Home, 1=Away, 2=Ball
    pub label: String,
}

#[derive(Clone, Debug)]
pub struct VodBoxFrame {
    pub t: f64,
    pub f: String,
    pub b: Vec<VodBox>,
    pub ln: String,
    pub rn: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct PitchControlFrame {
    pub t: f64,
    #[serde(default)]
    pub home_ctrl_pct: f32,
    #[serde(default)]
    pub grid: Vec<Vec<u8>>, // 14x21 values 0..100
}

#[derive(Clone, Debug)]
pub struct PassNetNode {
    pub username: String,
    pub x_m: f32,
    pub y_m: f32,
    pub touches: i32,
}

#[derive(Clone, Debug)]
pub struct PassNetEdge {
    pub from_xy: (f32, f32),
    pub to_xy: (f32, f32),
    pub count: i32,
    pub xt: f32,
}

#[derive(Clone, Debug)]
pub struct OffBallRunRec {
    pub t: f64,
    pub duration_s: f64,
    pub team: String,
    pub username: String,
    pub run_type: String,
    pub start_xy: (f32, f32),
    pub end_xy: (f32, f32),
    pub targeted: bool,
}

#[derive(Clone, Debug)]
pub struct TacticalMotif {
    pub team: String,
    pub kind: String,
    pub title: String,
    pub detail: String,
    pub first_ts: f32,
}

#[derive(Clone, Debug)]
pub struct VodRun {
    pub run_id: String,
    pub pitch_review: Option<std::path::PathBuf>,
    pub lineup_review: bool,
    pub opposing_review: Option<u32>,
    pub run_dir: std::path::PathBuf,
    pub title: String,
    pub home_team: String,
    pub away_team: String,
    pub duration_s: f64,
    pub fps: f64,
    pub frames: Vec<TrackFrame>,
    pub playback: Vec<crate::playback::Layer>,
    pub ball_playback: Vec<crate::playback::BallSample>,
    pub vod_frames: Vec<VodBoxFrame>,
    pub events: Vec<MatchEvent>,
    pub pitch_control: Vec<PitchControlFrame>,
    pub pass_nodes: Vec<PassNetNode>,
    pub pass_edges: Vec<PassNetEdge>,
    pub offball_runs: Vec<OffBallRunRec>,
    pub motifs: Vec<TacticalMotif>,
    pub tactical_brief: String,
    pub reports: Vec<(String, String, String)>,
    pub kpi_xg: String,
    pub kpi_vaep: String,
    pub kpi_ppda: String,
    pub kpi_packing: String,
    pub avg_stagger_m: f32,
    pub avg_rest_def: f32,
    pub gk_lock_pct: f32,
}

fn classify_event_category(cat_raw: &str, action_raw: &str) -> &'static str {
    let c = cat_raw.to_uppercase();
    if c == "PASS" { return "PASS"; }
    if c == "GOAL" {
        return "GOAL";
    }
    if c == "SAVE" {
        return "SAVE";
    }
    if c == "SHOT" {
        return "SHOT";
    }
    if c == "KEY_PASS" {
        return "KEY_PASS";
    }
    if c == "LINE_BREAKING_PASS" {
        return "LINE_BREAKING_PASS";
    }
    if c == "DEFENSIVE" {
        return "DEFENSIVE";
    }
    let u = action_raw.to_uppercase();
    if u.contains("GOAL") {
        "GOAL"
    } else if u.contains("SAVE") {
        "SAVE"
    } else if u.contains("SHOT") || u.contains("FINESSE") || u.contains("DRIVEN_SHOT") || u.contains("CHIP") {
        "SHOT"
    } else if u.contains("THROUGH") || u.contains("PRECISION") || u.contains("CROSS") || u.contains("CUTBACK") || u.contains("SWERVE") || u.contains("LOB") {
        "KEY_PASS"
    } else if u.contains("INTERCEPT") || u.contains("CLEARANCE") || u.contains("TACKLE") {
        "DEFENSIVE"
    } else if u.contains("PASS") {
        "PASS"
    } else {
        "OTHER"
    }
}

#[derive(Deserialize)]
struct RawTrackFrame {
    t: f64,
    #[serde(default)]
    h: Vec<Vec<Value>>,
    #[serde(default)]
    a: Vec<Vec<Value>>,
    #[serde(default)]
    b: Option<Vec<f64>>,
    #[serde(default, alias = "stag")]
    stagger_m: Option<f64>,
    #[serde(default, alias = "rest")]
    rest_def: Option<i32>,
    #[serde(default)]
    vis: Option<bool>,
    #[serde(default)]
    cut: bool,
}

fn parse_dot(arr: &[Value]) -> Option<TrackDot> {
    if arr.len() >= 5 {
        Some(TrackDot {
            tid: arr[0].as_i64().unwrap_or(-99) as i32,
            x: arr[1].as_f64()? as f32,
            y: arr[2].as_f64()? as f32,
            is_gk: arr[3].as_i64().unwrap_or(0) != 0 || arr[3].as_bool().unwrap_or(false),
            username: arr[4].as_str().unwrap_or("").to_string(),
        })
    } else if arr.len() == 4 {
        Some(TrackDot {
            tid: arr[0].as_i64().unwrap_or(-99) as i32,
            x: arr[1].as_f64()? as f32,
            y: arr[2].as_f64()? as f32,
            is_gk: arr[3].as_i64().unwrap_or(0) != 0 || arr[3].as_bool().unwrap_or(false),
            username: String::new(),
        })
    } else if arr.len() == 3 {
        Some(TrackDot {
            tid: arr[0].as_i64().unwrap_or(-99) as i32,
            x: arr[1].as_f64()? as f32,
            y: arr[2].as_f64()? as f32,
            is_gk: false,
            username: String::new(),
        })
    } else if arr.len() >= 2 {
        Some(TrackDot {
            tid: -99,
            x: arr[0].as_f64()? as f32,
            y: arr[1].as_f64()? as f32,
            is_gk: false,
            username: String::new(),
        })
    } else {
        None
    }
}

fn parse_vod_frames(path: &Path) -> Vec<VodBoxFrame> {
    let Ok(raw) = std::fs::read_to_string(path) else {
        return vec![];
    };
    let Ok(Value::Array(arr)) = serde_json::from_str::<Value>(&raw) else {
        return vec![];
    };
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let t = item.get("t").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let f = item.get("f").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let ln = item.get("ln").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let rn = item.get("rn").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let mut boxes = vec![];
        if let Some(barr) = item.get("b").and_then(|v| v.as_array()) {
            for b in barr {
                if let Some(vals) = b.as_array() {
                    if vals.len() >= 5 {
                        let x1 = vals[0].as_f64().unwrap_or(0.0) as f32;
                        let y1 = vals[1].as_f64().unwrap_or(0.0) as f32;
                        let x2 = vals[2].as_f64().unwrap_or(0.0) as f32;
                        let y2 = vals[3].as_f64().unwrap_or(0.0) as f32;
                        let team = if let Some(s) = vals[4].as_str() {
                            match s {
                                "H" => 0,
                                "A" => 1,
                                _ => 2,
                            }
                        } else {
                            vals[4].as_i64().unwrap_or(0) as i32
                        };
                        let label = vals.get(5).and_then(|v| v.as_str()).unwrap_or("").to_string();
                        boxes.push(VodBox { x1, y1, x2, y2, team, label });
                    }
                }
            }
        }
        out.push(VodBoxFrame { t, f, b: boxes, ln, rn });
    }
    out
}

pub fn list_run_ids(runs_dir: &Path) -> Vec<String> {
    let Ok(rd) = std::fs::read_dir(runs_dir) else { return vec![] };
    let mut ids = vec![];
    for entry in rd.flatten() {
        let p = entry.path();
        if p.is_dir() && (p.join("match_analysis.json").exists() || p.join("tracks.json").exists()) {
            if let Some(name) = p.file_name().and_then(|s| s.to_str()) {
                ids.push(name.to_string());
            }
        }
    }
    ids.sort();
    ids
}

pub fn load_run(runs_dir: &Path, run_id: &str) -> Option<VodRun> {
    let dir = runs_dir.join(run_id);
    let mut source_crc = None;
    let (rep_opt, raw_frames): (Option<Value>, Vec<RawTrackFrame>) = if dir.join("match_analysis.json").exists() {
        let raw_s = std::fs::read_to_string(dir.join("match_analysis.json")).ok()?;
        source_crc = Some(crc32fast::hash(raw_s.as_bytes()));
        let mut val: Value = serde_json::from_str(&raw_s).ok()?;
        let key = if val.get("frames").is_some() {"frames"} else {"tracks"};
        let tracks_val = val.get_mut(key).map(|v| v.take())
            .unwrap_or(Value::Array(vec![]));
        let rf: Vec<RawTrackFrame> = serde_json::from_value(tracks_val).ok()?;
        (Some(val), rf)
    } else {
        let tracks_raw = std::fs::read_to_string(dir.join("tracks.json")).ok()?;
        let rf: Vec<RawTrackFrame> = serde_json::from_str(&tracks_raw).ok()?;
        let rep = std::fs::read_to_string(dir.join("report.json"))
            .ok()
            .and_then(|s| serde_json::from_str::<Value>(&s).ok());
        (rep, rf)
    };

    let mut frames = Vec::with_capacity(raw_frames.len());
    let mut gk_hits = 0usize;
    let mut stag_sum = 0.0_f64;
    let mut stag_n = 0usize;
    let mut rd_sum = 0.0_f64;
    for rf in raw_frames {
        let home: Vec<TrackDot> = rf.h.iter().filter_map(|v| parse_dot(v)).collect();
        let away: Vec<TrackDot> = rf.a.iter().filter_map(|v| parse_dot(v)).collect();
        if home.iter().any(|d| d.is_gk) || away.iter().any(|d| d.is_gk) {
            gk_hits += 1;
        }
        let ball = rf.b.as_ref().and_then(|b| {
            if b.len() >= 2 {
                Some((b[0] as f32, b[1] as f32))
            } else {
                None
            }
        });
        let st = rf.stagger_m.unwrap_or(0.0) as f32;
        if st > 0.01 {
            stag_sum += st as f64;
            stag_n += 1;
        }
        let rd = rf.rest_def.unwrap_or(0);
        rd_sum += rd as f64;
        frames.push(TrackFrame {
            t: rf.t,
            home,
            away,
            ball,
            stagger_m: st,
            rest_def: rd,
            visible: rf.vis.unwrap_or(true),
            cut: rf.cut,
        });
    }

    let duration_s = frames.last().map(|f| f.t).unwrap_or(0.0);
    let fps = if frames.len() > 2 && duration_s > 0.1 {
        ((frames.len() as f64 / duration_s) * 10.0).round() / 10.0
    } else {
        30.0
    };

    let mut home_team = "Siege".to_string();
    let mut away_team = "Opponent".to_string();
    let mut title = run_id.to_string();
    let mut events = vec![];
    let mut pass_nodes = vec![];
    let mut pass_edges = vec![];
    let mut offball_runs = vec![];
    let mut motifs = vec![];
    let mut tactical_brief = String::new();
    let mut reports = Vec::new();
    let mut kpi_xg = "0.00 - 0.00".to_string();
    let mut kpi_vaep = "+0.00".to_string();
    let mut kpi_ppda = "".to_string();
    let mut kpi_packing = "0".to_string();

    let opposing_review = rep_opt.as_ref().and_then(|rep| {
        let view=rep.pointer("/coverage/opposing_view")?;
        let source=rep.get("source")?;
        let primary=view.get("primary")?.as_str()?;
        let alt=view.get("alternate")?.as_str()?;
        if view.get("status")?.as_str()? != "aligned" || view.get("analysis_eligible")?.as_bool()?
            || view.get("match_id")?.as_i64()? != source.get("match_id")?.as_i64()?
            || source.get("url")?.as_str()? != format!("https://www.twitch.tv/videos/{primary}")
            || primary==alt || [primary,alt].iter().any(|v| v.is_empty() || !v.bytes().all(|c|c.is_ascii_digit()))
            || !dir.join("pair-review.html").is_file() {return None;}
        u32::try_from(view.get("crc32")?.as_u64()?).ok()
    });
    let lineup_review = rep_opt.as_ref()
        .and_then(|rep| rep.pointer("/coverage/lineup_tracking/status"))
        .and_then(Value::as_str)
        .is_some_and(|s| matches!(s, "candidate tracks" | "unsupported opening" | "reader error"))
        && dir.join("lineup.html").is_file();
    if let Some(rep) = rep_opt {
        if let Some(h) = rep.get("home_team").and_then(|v| v.as_str()) {
            home_team = h.to_string();
        }
        if let Some(a) = rep.get("away_team").and_then(|v| v.as_str()) {
            away_team = a.to_string();
        }
        title = format!("{home_team} vs {away_team}");
        if let Some(b) = rep.get("tactical_brief").and_then(|v| v.as_str()) {
            tactical_brief = b.to_string();
        }
        if rep.get("coverage").is_none() {
            tactical_brief = format!("Legacy clip    coverage and player identities unverified\n{tactical_brief}");
        } else if let Some(players) = rep["player_telemetry"].as_object() {
            for (name,p) in players {
                let side = p["team"].as_str().unwrap_or_default();
                let role = p["role_label"].as_str().unwrap_or_default();
                let n = |k:&str| p[k].as_i64().unwrap_or_default();
                let style = p["tendencies"].as_array().into_iter().flatten()
                    .filter_map(|v| v.as_str()).collect::<Vec<_>>().join("    ");
                let line = if p["status"].as_str() == Some("review only") {
                    format!("Candidate    {:.0}s tracked    {} possible recoveries    {} last controls before a loss    {} linked passes    {} runs    {} carries    Partial coverage",
                        p["observed_s"].as_f64().unwrap_or_default(),n("possible_recoveries"),
                        n("last_control_before_loss"),n("passes"),n("offball_runs"),n("carries"))
                } else { format!("{} won    {} lost ({} own half)    {}/{} passes    {} runs    {} carries    {:.0}s tracked",
                    n("possessions_won"),n("possessions_lost"),n("turnovers_own_half"),n("passes_completed"),
                    n("passes"),n("offball_runs"),n("carries"),p["observed_s"].as_f64().unwrap_or_default()) };
                reports.push((name.clone(), format!("{side}  {role}"), if style.is_empty() {line} else {format!("{line}\n{style}")}));
            }
            reports.sort_by(|a,b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
        }
        if let Some(kpis) = rep.get("tactical_kpis") {
            let hxg = kpis.get("home_xg").and_then(|v| v.as_f64()).unwrap_or(0.0);
            let axg = kpis.get("away_xg").and_then(|v| v.as_f64()).unwrap_or(0.0);
            kpi_xg = format!("{hxg:.2} - {axg:.2}");
            let hvaep = kpis.get("home_vaep").and_then(|v| v.as_f64()).unwrap_or(0.0);
            kpi_vaep = format!("{hvaep:+.2}");
            let hppda = kpis.get("home_ppda").and_then(|v| v.as_f64()).unwrap_or(0.0);
            kpi_ppda = if hppda > 0.0 { format!("{hppda:.1}") } else { "".into() };
            let hpack = kpis.get("home_packing").and_then(|v| v.as_i64()).unwrap_or(0);
            kpi_packing = format!("{hpack}");

            if let Some(pnet) = kpis.get("passing_network") {
                let mut pos_map: HashMap<String, (f32, f32)> = HashMap::new();
                if let Some(nodes) = pnet.get("nodes").and_then(|v| v.as_array()) {
                    for nd in nodes {
                        let u = nd.get("username").and_then(|v| v.as_str()).unwrap_or("").to_string();
                        let x = nd.get("x_m").and_then(|v| v.as_f64()).unwrap_or(52.5) as f32;
                        let y = nd.get("y_m").and_then(|v| v.as_f64()).unwrap_or(34.0) as f32;
                        let tc = nd.get("touches").and_then(|v| v.as_i64()).unwrap_or(0) as i32;
                        pos_map.insert(u.clone(), (x, y));
                        pass_nodes.push(PassNetNode { username: u, x_m: x, y_m: y, touches: tc });
                    }
                }
                if let Some(edges) = pnet.get("edges").and_then(|v| v.as_array()) {
                    for ed in edges {
                        let f_u = ed.get("from").and_then(|v| v.as_str()).unwrap_or("");
                        let t_u = ed.get("to").and_then(|v| v.as_str()).unwrap_or("");
                        if let (Some(&p1), Some(&p2)) = (pos_map.get(f_u), pos_map.get(t_u)) {
                            pass_edges.push(PassNetEdge {
                                from_xy: p1,
                                to_xy: p2,
                                count: ed.get("count").and_then(|v| v.as_i64()).unwrap_or(1) as i32,
                                xt: ed.get("xt").and_then(|v| v.as_f64()).unwrap_or(0.0) as f32,
                            });
                        }
                    }
                }
            }
        }
        if let Some(m_arr) = rep.get("motifs").and_then(|v| v.as_array()) {
            for m in m_arr {
                let first_ts = m
                    .get("timestamps_s")
                    .and_then(|v| v.as_array())
                    .and_then(|a| a.first())
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0) as f32;
                motifs.push(TacticalMotif {
                    team: m.get("team").and_then(|v| v.as_str()).unwrap_or("HOME").to_string(),
                    kind: m.get("kind").and_then(|v| v.as_str()).unwrap_or("MOTIF").to_string(),
                    title: m.get("title").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                    detail: m.get("detail").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                    first_ts,
                });
            }
        }
        if let Some(r_arr) = rep.get("offball_runs").and_then(|v| v.as_array()) {
            for r in r_arr {
                let sx = r.get("start_xy").and_then(|v| v.as_array());
                let ex = r.get("end_xy").and_then(|v| v.as_array());
                if let (Some(s), Some(e)) = (sx, ex) {
                    if s.len() >= 2 && e.len() >= 2 {
                        offball_runs.push(OffBallRunRec {
                            t: r.get("timestamp_s").and_then(|v| v.as_f64()).unwrap_or(0.0),
                            duration_s: r.get("duration_s").and_then(|v| v.as_f64()).unwrap_or(1.0),
                            team: r.get("team").and_then(|v| v.as_str()).unwrap_or("HOME").to_string(),
                            username: r.get("player_username").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                            run_type: r.get("run_type").and_then(|v| v.as_str()).unwrap_or("SUPPORT_RUN").to_string(),
                            start_xy: (s[0].as_f64().unwrap_or(0.0) as f32, s[1].as_f64().unwrap_or(0.0) as f32),
                            end_xy: (e[0].as_f64().unwrap_or(0.0) as f32, e[1].as_f64().unwrap_or(0.0) as f32),
                            targeted: r.get("targeted").and_then(|v| v.as_bool()).unwrap_or(false),
                        });
                    }
                }
            }
        }
        if let Some(ev_arr) = rep.get("events").and_then(|v| v.as_array()) {
            for ev in ev_arr {
                let t = ev
                    .get("timestamp_s")
                    .or_else(|| ev.get("t"))
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0);
                let raw_act = ev
                    .get("action")
                    .or_else(|| ev.get("event_type"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("EVENT");
                let raw_cat = ev.get("category").and_then(|v| v.as_str()).unwrap_or("");
                let category = classify_event_category(raw_cat, raw_act);
                let player = ev.get("player_username").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let playstyle = ev.get("playstyle_plus").and_then(|v| v.as_str()).unwrap_or("NONE").to_string();
                let bypassed = ev.get("defenders_bypassed").and_then(|v| v.as_i64()).unwrap_or(0) as i32;
                let vaep = ev.get("vaep_delta").and_then(|v| v.as_f64()).unwrap_or(0.0) as f32;
                let xg = ev.get("xg").and_then(|v| v.as_f64()).unwrap_or(0.0) as f32;
                let under_pressure = ev.get("under_pressure").and_then(|v| v.as_bool()).unwrap_or(false);
                let mut kind = raw_act.replace('_', " ");
                if !player.is_empty() {
                    kind = format!("{player}    {kind}");
                }
                if let Some(recipient) = ev.get("receiver_username").and_then(|v| v.as_str()).filter(|v| !v.is_empty()) {
                    kind.push_str(&format!("    {recipient}"));
                }
                if let Some(zone) = ev.get("zone").and_then(|v| v.as_str()) {
                    if raw_act == "POSSESSION_WON" { kind.push_str(&format!("    {zone}")); }
                }
                if bypassed >= 2 {
                    kind.push_str(&format!(" (+{bypassed} def)"));
                }
                if playstyle != "NONE" && !playstyle.is_empty() {
                    kind.push_str(&format!(" [{}]", playstyle.replace('_', " ")));
                }
                let side = ev.get("team").and_then(|v| v.as_str()).unwrap_or("HOME").to_string();
                let mut phase = ev.get("phase").and_then(|v| v.as_str()).unwrap_or("Open Play").replace('_', " ");
                if vaep.abs() >= 0.01 {
                    phase = format!("{phase}    {vaep:+.2}");
                }
                let first_time = ev.get("is_first_time").and_then(|v| v.as_bool()).unwrap_or(false);
                let confidence = ev.get("confidence").and_then(|v| v.as_f64()).unwrap_or(0.75) as f32;
                let detail = ev.get("summary").and_then(|v| v.as_str()).unwrap_or("").to_string();
                events.push(MatchEvent {
                    t,
                    kind,
                    category,
                    side,
                    phase,
                    first_time,
                    confidence,
                    detail,
                    player,
                    playstyle,
                    bypassed,
                    vaep,
                    xg,
                    under_pressure,
                });
            }
        }
    }

    let vod_frames = parse_vod_frames(&dir.join("vod_overlay.json"));
    let pitch_control: Vec<PitchControlFrame> = std::fs::read_to_string(dir.join("pitch_control.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();

    let n = frames.len().max(1) as f32;
    let cache = source_crc.and_then(|crc| crate::playback::load_cache(runs_dir,run_id,crc,&mut frames));
    let ball_playback = crate::playback::prepare_ball(&frames,cache.as_ref());
    let playback = crate::playback::prepare_with_cache(&frames,cache.as_ref());
    Some(VodRun {
        run_id: run_id.to_string(),
        pitch_review: source_crc.and_then(|crc| crate::review::active(&dir,crc)),
        lineup_review,
        opposing_review,
        run_dir: dir,
        title,
        home_team,
        away_team,
        duration_s,
        fps,
        ball_playback,
        playback,
        frames,
        vod_frames,
        events,
        pitch_control,
        pass_nodes,
        pass_edges,
        offball_runs,
        motifs,
        tactical_brief,
        reports,
        kpi_xg,
        kpi_vaep,
        kpi_ppda,
        kpi_packing,
        avg_stagger_m: if stag_n > 0 { (stag_sum / stag_n as f64) as f32 } else { 0.0 },
        avg_rest_def: (rd_sum / n as f64) as f32,
        gk_lock_pct: (gk_hits as f32 / n) * 100.0,
    })
}

pub fn generate_clip_review(run: &VodRun, center_t: f64) -> String {
    if !run.tactical_brief.is_empty() && center_t < 2.0 {
        return run.tactical_brief.clone();
    }
    let start_t = (center_t - 6.0).max(0.0);
    let end_t = center_t + 6.0;
    let window: Vec<&TrackFrame> = run
        .frames
        .iter()
        .filter(|f| f.visible && f.t >= start_t && f.t <= end_t && f.ball.is_some() && f.home.len() >= 9)
        .collect();
    if window.is_empty() {
        return "No tracking frames in clip window.".into();
    }
    let min_rd = window.iter().map(|f| f.rest_def).min().unwrap_or(0);
    let max_stag = window
        .iter()
        .map(|f| f.stagger_m)
        .fold(0.0_f32, f32::max);
    let avg_stag = window.iter().map(|f| f.stagger_m as f64).sum::<f64>() / window.len() as f64;
    let clip_evs: Vec<&MatchEvent> = run
        .events
        .iter()
        .filter(|e| e.t >= start_t && e.t <= end_t)
        .collect();
    let clip_runs: Vec<&OffBallRunRec> = run
        .offball_runs
        .iter()
        .filter(|r| r.t >= start_t && r.t <= end_t)
        .collect();

    let mut notes = vec![format!(
        "CLIP {:02}:{:02}–{:02}:{:02} | Rest Floor Min: {} | Back-3 Stagger: {:.1}m avg ({:.1}m peak) | {} events, {} runs",
        (start_t as i32) / 60,
        (start_t as i32) % 60,
        (end_t as i32) / 60,
        (end_t as i32) % 60,
        min_rd,
        avg_stag,
        max_stag,
        clip_evs.len(),
        clip_runs.len()
    )];

    notes.push("Position estimates cover visible tracks only. Check the footage before assigning responsibility.".into());
    for e in clip_evs.iter().take(4) {
        notes.push(format!(
            "• {:02}:{:02} [{}] {} ({})",
            (e.t as i32) / 60,
            (e.t as i32) % 60,
            e.side,
            e.kind,
            e.phase
        ));
    }
    notes.join("\n")
}

#[cfg(test)]
mod opposing_tests {
    use super::*;

    #[test]
    #[ignore = "requires the local two-broadcast queue rehearsal"]
    fn real_opposing_archive() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation/opposing-integrated");
        let id = "auto_1664581_noir_nexo_vs_acg_prolific";
        let run = load_run(&root, id).unwrap();
        let html = std::fs::read(root.join(id).join("pair-review.html")).unwrap();
        assert_eq!(run.opposing_review, Some(crc32fast::hash(&html)));
    }

    #[test]
    fn comparison_belongs_to_one_run() {
        let root=std::env::temp_dir().join(format!("siege-pair-test-{}",std::process::id()));
        std::fs::create_dir(&root).unwrap();
        let dir=root.join("sample");
        std::fs::create_dir(&dir).unwrap();
        let mut report=serde_json::json!({
            "frames":[],
            "coverage":{"opposing_view":{"match_id":12,"primary":"100","alternate":"101",
                "status":"aligned","analysis_eligible":false,"crc32":123}},
            "source":{"match_id":12,"url":"https://www.twitch.tv/videos/100"}
        });
        let path=dir.join("match_analysis.json");
        let probe=|r:&Value| {
            std::fs::write(&path,r.to_string()).unwrap();
            load_run(&root,"sample").unwrap().opposing_review
        };
        assert_eq!(probe(&report),None);
        let page=dir.join("pair-review.html");
        std::fs::write(&page,"comparison").unwrap();
        assert_eq!(probe(&report),Some(123));
        report["source"]["match_id"]=13.into();
        assert_eq!(probe(&report),None);
        report["source"]["match_id"]=12.into();
        report["coverage"]["opposing_view"]["alternate"]="100".into();
        assert_eq!(probe(&report),None);
        report["coverage"]["opposing_view"]["alternate"]="102".into();
        report["coverage"]["opposing_view"]["analysis_eligible"]=true.into();
        assert_eq!(probe(&report),None);
        std::fs::remove_file(page).unwrap();
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(dir).unwrap();
        std::fs::remove_dir(root).unwrap();
    }
}

