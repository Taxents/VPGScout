#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod db;
mod worker_ipc;
mod timeline;
mod fixture_data;
mod fixture_audit;
mod tray;
mod identity;
mod fixture_library;
mod scouting_evidence;
mod scouting_videos;
mod scouting_playback;
#[cfg(test)]
mod ui_audit;
mod scouting_stats;
mod scouting_season;
mod scouting_attributes;
mod scouting_card;
mod scouting_scope;
mod scouting_history;
mod scouting_period;
mod scouting_search;
mod scouting_rankings;
mod scouting_compare;
mod scouting_cache;
mod scouting_queue;
mod league_analytics;
mod pitch;
mod playback;
mod review;
mod private;
mod rating;
mod runs;
mod squad;
mod standalone_sync;
mod tactics_sql;
mod update;
mod vpg_api;

use db::{
    build_player_comparison, count_indexed_players, fixture_vod_status_map, format_stars,
    get_club_dossier, get_club_vod_profile, get_fixtures, get_league_table, 
    get_shortlist, get_vod_queue_summary, list_vod_queue,
    locate_db_path, locate_runs_dir, queue_clear_finished, queue_enqueue_fixture,
    queue_prioritize_match, queue_retry_match, queue_skip_match, search_players,
    search_players_filtered, set_league_sync_mode, toggle_shortlist, PlayerSummary, ScoutFilter,
};
use pitch::{
    decode_image_bytes, empty_avatar, render_dual_spider_radar, render_heatmap, render_radar_frame,
    render_spider_radar, render_star_rating, render_trophy_icon, render_vertical_pitch,
    render_vod_frame_with_overlay, Arrow,
};
use runs::{generate_clip_review, list_run_ids, load_run, VodRun};
use slint::{ComponentHandle, Image, Model, ModelRc, SharedString, Timer, TimerMode, VecModel};
#[cfg(test)]
use squad::autofill_club_squad;
use squad::{
    adapted_rating_for_pos, compute_player_position_ratings, diagnose_squad,
    formation_slots, load_squad_plan_key, SavedSquad,
};
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn locate_ai_work_root() -> PathBuf {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));
    let cwd=std::env::current_dir().unwrap_or_else(|_|PathBuf::from("."));
    exe_dir.ancestors().take(6).chain(cwd.ancestors().take(3))
        .find(|p| p.join("siege_ai_v2/auto_queue.py").is_file())
        .map(Path::to_owned).unwrap_or_else(||PathBuf::from("."))
}

fn spawn_hidden_python(work_root: &Path, args: &[&str]) -> std::io::Result<std::process::Child> {
    let bundled = work_root.join(if cfg!(windows) {
        "siege-studio/runtime/v3/Scripts/python.exe"
    } else {
        "siege-studio/runtime/v3/bin/python"
    });
    let python = if bundled.is_file() { bundled } else { PathBuf::from("python") };
    let mut cmd = std::process::Command::new(python);
    cmd.env("PYTHONUTF8","1").current_dir(work_root)
        .args(args)
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::null());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn()
}

fn queue_status_badge(status: &str, attempts: i32) -> String {
    match status {
        "PROCESSING" => "LIVE".into(),
        "QUEUED" => "QUEUED".into(),
        "WAITING_VOD" => format!("RETRY #{attempts}"),
        "DONE" => "DONE".into(),
        "SKIPPED_DEFAULT" => "DEFAULT".into(),
        "SKIPPED_USER" => "SKIPPED".into(),
        "NO_VOD" => "NO VOD".into(),
        "FAILED" => "FAILED".into(),
        other => other.to_string(),
    }
}

fn refresh_queue_ui(ui: &AppWindow, db_path: &Path) {
    let prev_active = ui.get_queue_active_cnt();
    let prev_done = ui.get_queue_done_cnt();
    let prev_wait = ui.get_queue_waiting_cnt();
    let had_prev = prev_active > 0 || prev_done > 0 || prev_wait > 0;
    let sum = get_vod_queue_summary(db_path);
    ui.set_queue_active_cnt(sum.active_count);
    ui.set_queue_done_cnt(sum.done_count);
    ui.set_queue_waiting_cnt(sum.waiting_count);
    if had_prev && sum.done_count > prev_done {
        ui.set_queue_done_glow(true);
        let w = ui.as_weak();
        slint::Timer::single_shot(std::time::Duration::from_millis(1800), move || {
            if let Some(u) = w.upgrade() {
                u.set_queue_done_glow(false);
            }
        });
    }
    if had_prev && sum.waiting_count > prev_wait {
        ui.set_queue_skip_glow(true);
        let w = ui.as_weak();
        slint::Timer::single_shot(std::time::Duration::from_millis(1800), move || {
            if let Some(u) = w.upgrade() {
                u.set_queue_skip_glow(false);
            }
        });
    }
    if let Some(aj) = sum.active_job {
        ui.set_queue_has_active(true);
        ui.set_queue_active_title(format!("{} vs {} ({})", aj.home_team, aj.away_team, aj.score_str).into());
        let src = if !aj.twitch_channel.is_empty() {
            let mode = if aj.stream_mode == "temp_mp4" { "Temp" } else { "HLS" };
            format!("{mode}    @{}", aj.twitch_channel)
        } else {
            "Searching Twitch...".into()
        };
        ui.set_queue_active_source(src.into());
        ui.set_queue_active_stage(aj.stage_msg.into());
        ui.set_queue_active_pct(aj.progress_pct);
    } else {
        ui.set_queue_has_active(false);
    }
    let tab_key = match ui.get_queue_tab() {
        1 => "done",
        2 => "waiting",
        _ => "active",
    };
    let rows = list_vod_queue(db_path, tab_key);
    let items: Vec<QueueJobItem> = rows
        .into_iter()
        .map(|r| QueueJobItem {
            match_id: r.match_id as i32,
            title: format!("{} vs {}", r.home_team, r.away_team).into(),
            score: r.score_str.into(),
            meta: format!("{}    {}", r.league_short, r.kickoff_short).into(),
            status_label: queue_status_badge(&r.status, r.attempts).into(),
            status: r.status.into(),
            stage_msg: r.stage_msg.into(),
            progress: r.progress_pct,
            channel: r.twitch_channel.into(),
            stream_mode: r.stream_mode.into(),
            run_id: r.run_id.into(),
        })
        .collect();
    ui.set_queue_items(ModelRc::new(VecModel::from(items)));
}

slint::include_modules!();

struct MediaCache {
    avatars: HashMap<String, Vec<u8>>, // lower(username) -> raw bytes
    flags: HashMap<String, Vec<u8>>,   // lower(cc) -> raw bytes
    logos: HashMap<String, Vec<u8>>,   // lower(slug) -> raw bytes
    medals: HashMap<String, Vec<u8>>,  // image_id -> raw bytes
    inflight: HashSet<String>,
}

impl MediaCache {
    fn new() -> Self {
        Self {
            avatars: HashMap::new(),
            flags: HashMap::new(),
            logos: HashMap::new(),
            medals: HashMap::new(),
            inflight: HashSet::new(),
        }
    }

    fn medal_image(&self, image_id: &str, name: &str) -> Image {
        if !image_id.is_empty() {
            if let Some(bytes) = self.medals.get(image_id) {
                if let Some(img) = decode_image_bytes(bytes, 44) {
                    return img;
                }
            }
            let safe: String = image_id
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
                .collect();
            let fpath = vpg_api::cache_dir().join("medals").join(format!("{safe}.img"));
            if let Ok(bytes) = std::fs::read(&fpath) {
                if let Some(img) = decode_image_bytes(&bytes, 44) {
                    return img;
                }
            }
        }
        let low = name.to_lowercase();
        let is_trophy = low.contains("champion")
            || low.contains("winner")
            || low.contains("cup")
            || low.contains("trophy")
            || low.contains("title")
            || low.contains("1st");
        render_trophy_icon(is_trophy, 22)
    }

    fn flag_image(&self, nat: &str) -> (Image, bool) {
        let Some(cc) = vpg_api::normalize_flag_code(nat) else {
            return (Image::default(), false);
        };
        if let Some(bytes) = self.flags.get(&cc) {
            if let Some(img) = decode_image_bytes(bytes, 40) {
                return (img, true);
            }
        }
        let fpath = vpg_api::cache_dir().join("flags").join(format!("{cc}.png"));
        if let Ok(bytes) = std::fs::read(&fpath) {
            if let Some(img) = decode_image_bytes(&bytes, 40) {
                return (img, true);
            }
        }
        (Image::default(), false)
    }

    fn avatar_image(&self, db_path: &Path, username: &str, size: u32) -> Image {
        let key = username.trim().to_lowercase();
        if let Some(bytes) = self.avatars.get(&key) {
            if let Some(img) = decode_image_bytes(bytes, size) {
                return img;
            }
        }
        if let Some(img_id) = vpg_api::get_cached_image_id(db_path, username) {
            let safe: String = img_id
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
                .collect();
            let fpath = vpg_api::cache_dir().join("avatars").join(format!("{safe}.img"));
            if let Ok(bytes) = std::fs::read(&fpath) {
                if let Some(img) = decode_image_bytes(&bytes, size) {
                    return img;
                }
            }
        }
        empty_avatar(size as usize)
    }

    fn club_logo_image(&self, db_path: &Path, club_slug: &str) -> (Image, bool) {
        let key = club_slug.trim().to_lowercase();
        if let Some(bytes) = self.logos.get(&key) {
            if let Some(img) = decode_image_bytes(bytes, 96) {
                return (img, true);
            }
        }
        if let Some(logo_id) = vpg_api::get_cached_club_logo_id(db_path, club_slug) {
            let safe: String = logo_id
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
                .collect();
            let fpath = vpg_api::cache_dir().join("logos").join(format!("{safe}.img"));
            if let Ok(bytes) = std::fs::read(&fpath) {
                if let Some(img) = decode_image_bytes(&bytes, 96) {
                    return (img, true);
                }
            }
        }
        (Image::default(), false)
    }
}

struct MatchState {
    pending:Option<std::sync::mpsc::Receiver<Option<VodRun>>>,
    last_draw:Option<(u64,[bool;7],usize)>,
    run: Option<VodRun>,
    cur_t: f64,
    arrows: Vec<Arrow>,
    last_vod_idx: Option<usize>,
    last_vod_overlay: bool,
}

fn displayed_sample(p:&PlayerSummary)->(i32,f64){
    let overall=p.stats.role_filter.is_empty() || p.stats.role_filter=="ALL";
    let season=&p.stats.season;
    let apps=if overall && season.apps>0 {season.apps}else{p.stats.roles.iter()
        .find(|r|r.role==p.stats.role_filter).map_or(p.total_apps,|r|r.matches)};
    let fallback=if p.stats.basis=="archive" && !season.label.is_empty(){0.}else{p.avg_rating};
    (apps,if overall {season.rating.unwrap_or(fallback)}else{p.avg_rating})
}

fn to_player_row(rank: usize, p: &PlayerSummary, media: &MediaCache) -> PlayerRowItem {
    let (flag, has_flag) = media.flag_image(&p.nationality);
    let rated = p.total_apps > 0 && p.vpg_index > 0.0;
    let overall=p.stats.role_filter.is_empty() || p.stats.role_filter=="ALL";
    let season=&p.stats.season;
    let (apps,mark)=displayed_sample(p);
    PlayerRowItem {
        rank: rank as i32,
        username: p.username.clone().into(),
        nat: p.nationality.clone().into(),
        flag,
        has_flag,
        club: p.current_club.clone().into(),
        league: p.current_league_name.clone().into(),
        pos: p.primary_pos.trim_matches('—').into(),
        apps: if overall && season.apps>0 {season.appearance_label()}else if apps>0 {apps.to_string()}else{String::new()}.into(),
        avg: if mark>0. { format!("{:.2}",mark) } else { "".into() }.into(),
        index: if rated { format!("{:.1}", p.vpg_index) } else { "".into() }.into(),
        rating: if rated { format_stars(p.star_rating) } else { "".into() }.into(),
        rating_img: if rated { render_star_rating(p.star_rating) } else { Image::default() },
        has_rating: rated,
        cons: if p.consistency_20>0 { format!("{}/20", p.consistency_20) } else { "".into() }.into(),
        extra: {
            let line=p.stats.roles.iter().find(|r|r.role==p.stats.role_filter);
            let output=if overall{[season.goals,season.assists]}else{
                [3usize,4].map(|i|line.filter(|r|r.valid[i]>0).map(|r|r.totals[i]))
            };
            ModelRc::new(VecModel::from(output.map(|n|SharedString::from(n.map(|v|v.to_string()).unwrap_or_default())).to_vec()))
        },
        league_code:p.stats.league.clone().into(),
        playstyle: p.playstyle_tag.clone().into(),
        verdict: p.tier_verdict.clone().into(),
        video_links: 0,
    }
}

fn format_mmss(sec: f64) -> String {
    let s = sec.max(0.0) as i32;
    format!("{:02}:{:02}", s / 60, s % 60)
}

fn queue_flags_download(
    rt: &Arc<tokio::runtime::Runtime>,
    db_path: &Path,
    media: &Arc<Mutex<MediaCache>>,
    ui_weak: slint::Weak<AppWindow>,
    nats: Vec<String>,
    missing_nat_users: Vec<String>,
) {
    let mut to_fetch = vec![];
    let mut to_enrich = vec![];
    {
        let mut mc = media.lock().unwrap();
        for n in nats {
            let Some(cc) = vpg_api::normalize_flag_code(&n) else { continue };
            let key = format!("flag:{cc}");
            let disk = vpg_api::cache_dir().join("flags").join(format!("{cc}.png"));
            if !mc.flags.contains_key(&cc) && !disk.exists() && mc.inflight.insert(key) {
                to_fetch.push(cc);
            }
        }
        for u in missing_nat_users {
            let low = u.trim().to_lowercase();
            if low.is_empty() { continue; }
            let key = format!("nat:{low}");
            if mc.inflight.insert(key) {
                to_enrich.push(u);
            }
        }
    }
    if to_fetch.is_empty() && to_enrich.is_empty() {
        return;
    }
    let media_c = Arc::clone(media);
    let db_c = db_path.to_path_buf();
    rt.spawn(async move {
        let mut loaded = 0usize;
        for cc in to_fetch {
            if let Some(bytes) = vpg_api::fetch_flag_bytes(&cc).await {
                media_c.lock().unwrap().flags.insert(cc, bytes);
                loaded += 1;
            }
        }
        if !to_enrich.is_empty() {
            let n = vpg_api::enrich_missing_nationalities(&db_c, to_enrich.into_iter().take(35).collect()).await;
            loaded += n;
        }
        if loaded > 0 {
            let _ = slint::invoke_from_event_loop(move || {
                if let Some(ui) = ui_weak.upgrade() {
                    let tab = ui.get_active_tab();
                    if tab == 2 {
                        ui.invoke_refresh_rankings();
                    } else if tab == 3 {
                        ui.invoke_refresh_scouting();
                    } else if tab == 4 {
                        let cur_club = ui.get_club_slug().to_string();
                        if !cur_club.is_empty() {
                            ui.invoke_load_club(cur_club.into());
                        }
                    }
                }
            });
        }
    });
}

fn queue_avatars_download(
    rt: &Arc<tokio::runtime::Runtime>,
    db_path: PathBuf,
    media: &Arc<Mutex<MediaCache>>,
    ui_weak: slint::Weak<AppWindow>,
    usernames: Vec<String>,
    refresh_squad: bool,
) {
    let mut to_fetch = vec![];
    {
        let mut mc = media.lock().unwrap();
        for u in usernames {
            let low = u.trim().to_lowercase();
            if low.is_empty() {
                continue;
            }
            let key = format!("av:{low}");
            if !mc.avatars.contains_key(&low) && mc.inflight.insert(key) {
                to_fetch.push(u);
            }
        }
    }
    if to_fetch.is_empty() {
        return;
    }
    let media_c = Arc::clone(media);
    rt.spawn(async move {
        let mut loaded = 0usize;
        for u in to_fetch {
            if let Some(bytes) = vpg_api::fetch_player_avatar_bytes(&db_path, &u).await {
                media_c.lock().unwrap().avatars.insert(u.to_lowercase(), bytes);
                loaded += 1;
            }
        }
        if loaded > 0 {
            let _ = slint::invoke_from_event_loop(move || {
                if let Some(ui) = ui_weak.upgrade() {
                    if refresh_squad {
                        let cur = ui.get_sq_formation().to_string();
                        ui.invoke_sq_set_formation(cur.into());
                    }
                    if ui.get_dossier_open() {
                        let cur_u = ui.get_d_username().to_string();
                        if !cur_u.is_empty() {
                            ui.invoke_open_player(cur_u.into());
                        }
                    }
                }
            });
        }
    });
}

fn squad_score(score:f64) -> SharedString {
    if score.is_finite() && score>0. {format!("{score:.1}").into()}else{Default::default()}
}

fn populate_squad_ui(
    ui: &AppWindow,
    db_path: &Path,
    sq: &SavedSquad,
    selected_slot: &str,
    media: &Arc<Mutex<MediaCache>>,
    rt: &Arc<tokio::runtime::Runtime>,
) {
    let slots = formation_slots(&sq.formation);
    let sel_slot_obj = slots
        .iter()
        .find(|s| s.slot_id == selected_slot)
        .unwrap_or(&slots[0]);
    let sel_id = sel_slot_obj.slot_id;
    let sel_pg = sel_slot_obj.pos_group;

    ui.set_sq_formation(sq.formation.clone().into());
    ui.set_sq_selected_slot(sel_id.into());
    ui.set_sq_selected_pos_group(sel_pg.into());

    let mut cards = Vec::with_capacity(slots.len());
    let mut avatars_to_fetch = vec![];
    let mc = media.lock().unwrap();

    for sl in &slots {
        let b_cnt = sq.backups.get(sl.slot_id).map(|v| v.len()).unwrap_or(0) as i32;
        if let Some(uname) = sq.starters.get(sl.slot_id) {
            if let Some(dos) = db::get_player_summary(db_path, uname) {
                let (idx, stars, fam, fit) = adapted_rating_for_pos(db_path, &dos, sl.pos_group);
                let fit_lvl = if idx<=0. {-1} else if fam >= 0.94 { 2 } else if fam >= 0.86 { 1 } else { 0 };
                avatars_to_fetch.push(dos.username.clone());
                let av = mc.avatar_image(db_path, &dos.username, 88);
                cards.push(LineupCardItem {
                    slot_id: sl.slot_id.into(),
                    pos_group: sl.pos_group.into(),
                    x_frac: sl.x,
                    y_frac: sl.y,
                    username: dos.username.into(),
                    rating_str: squad_score(idx),
                    stars_str: if idx>0.{format_stars(stars).into()}else{Default::default()},
                    stars_img: if idx>0.{render_star_rating(stars)}else{Image::default()},
                    fit_label: fit.into(),
                    fit_level: fit_lvl,
                    avatar: av,
                    occupied: true,
                    backup_count: b_cnt,
                });
                continue;
            }
        }
        cards.push(LineupCardItem {
            slot_id: sl.slot_id.into(),
            pos_group: sl.pos_group.into(),
            x_frac: sl.x,
            y_frac: sl.y,
            username: sq.starters.get(sl.slot_id).cloned().unwrap_or_default().into(),
            rating_str: "".into(),
            stars_str: "".into(),
            stars_img: Image::default(),
            fit_label: "".into(),
            fit_level: -1,
            avatar: empty_avatar(64),
            occupied: sq.starters.contains_key(sl.slot_id),
            backup_count: b_cnt,
        });
    }

    // Selected slot starter detail
    if let Some(st_u) = sq.starters.get(sel_id) {
        if let Some(dos) = db::get_player_summary(db_path, st_u) {
            let (idx, stars, _, fit) = adapted_rating_for_pos(db_path, &dos, sel_pg);
            ui.set_sq_has_starter(true);
            ui.set_sq_starter_name(dos.username.clone().into());
            let evidence=dos.stats.roles.iter()
                .find(|r|r.role.eq_ignore_ascii_case(sel_pg))
                .map(|r|format!("{} {} report{}",r.apps,r.role,if r.apps==1{""}else{"s"}))
                .unwrap_or_else(||format!("{fit} at {sel_pg}"));
            let other=if dos.primary_pos.is_empty() || dos.primary_pos.eq_ignore_ascii_case(sel_pg){String::new()}
                      else{format!("    Main {}",dos.primary_pos)};
            let score=if idx>0. {format!("{idx:.1} {}    ",format_stars(stars))}else{String::new()};
            ui.set_sq_starter_meta(format!("{score}{evidence}{other}").into());
            ui.set_sq_starter_avatar(mc.avatar_image(db_path, &dos.username, 72));
        } else {
            ui.set_sq_has_starter(true);
            ui.set_sq_starter_name(st_u.clone().into());
            ui.set_sq_starter_meta("".into());
            ui.set_sq_starter_avatar(empty_avatar(72));
        }
    } else {
        ui.set_sq_has_starter(false);
        ui.set_sq_starter_name("".into());
        ui.set_sq_starter_meta("".into());
        ui.set_sq_starter_avatar(empty_avatar(72));
    }

    // Selected slot backups list
    let mut b_items = vec![];
    if let Some(b_list) = sq.backups.get(sel_id) {
        for bu in b_list {
            if let Some(dos) = db::get_player_summary(db_path, bu) {
                let (idx, stars, _, fit) = adapted_rating_for_pos(db_path, &dos, sel_pg);
                avatars_to_fetch.push(dos.username.clone());
                let av = mc.avatar_image(db_path, &dos.username, 64);
                b_items.push(BackupItem {
                    username: dos.username.into(),
                    pos: dos.primary_pos.into(),
                    adapted_index: squad_score(idx),
                    stars: if idx>0.{format_stars(stars).into()}else{Default::default()},
                    fit_label: fit.into(),
                    avatar: av,
                });
            } else {
                b_items.push(BackupItem{username:bu.clone().into(),avatar:empty_avatar(64),..Default::default()});
            }
        }
    }
    drop(mc);

    // Diagnostics & XI avg
    let (xi_avg, issues) = diagnose_squad(db_path, sq);
    ui.set_sq_xi_avg(squad_score(xi_avg));
    ui.set_sq_cards(ModelRc::new(VecModel::from(cards)));
    ui.set_sq_backups(ModelRc::new(VecModel::from(b_items)));
    ui.set_sq_issues(ModelRc::new(VecModel::from(
        issues
            .into_iter()
            .map(|i| SquadIssueItem {
                severity: i.severity.into(),
                title: i.title.into(),
                detail: i.detail.into(),
                scout_preset: i.scout_preset.into(),
            })
            .collect::<Vec<_>>(),
    )));

    // Refresh slot search results adapted to `sel_pg` (respecting Siege / Shortlist / All VPG pool!)
    let q = ui.get_sq_search_query().to_string();
    populate_squad_search(ui, db_path, sq, sel_id, &q, sel_pg);

    // Async fetch VPG avatars for all lineup/backup players
    if !cfg!(test){queue_avatars_download(rt, db_path.to_path_buf(), media, ui.as_weak(), avatars_to_fetch, true);}
}

fn populate_squad_search(
    ui: &AppWindow,
    db_path: &Path,
    sq: &SavedSquad,
    selected_slot: &str,
    query: &str,
    target_pos: &str,
) {
    let pool_mode = ui.get_sq_pool_mode();
    let q_trim = query.trim().to_lowercase();

    // Compute current starter's adapted index in this slot for Δ XI upgrade/downgrade preview
    let cur_starter_opt = sq.starters.get(selected_slot).cloned();
    let cur_starter_idx = cur_starter_opt
        .as_deref()
        .and_then(|u| db::get_player_summary(db_path, u))
        .map(|d| adapted_rating_for_pos(db_path, &d, target_pos).0);

    let mut cands: Vec<PlayerSummary> = match pool_mode {
        0 => {
            // Selected Squad Team Pool (starts blank until user searches/selects a team)
            let club_slug = {
                let sq_c = ui.get_sq_club_slug().to_string();
                if !sq_c.is_empty() { sq_c } else { ui.get_club_slug().to_string() }
            };
            let mut club_players = if club_slug.is_empty() {
                Vec::new()
            } else {
                get_club_dossier(db_path, &club_slug).squad
            };
            if !q_trim.is_empty() {
                club_players.retain(|p| {
                    p.username.to_lowercase().contains(&q_trim)
                        || p.primary_pos.to_lowercase().contains(&q_trim)
                        || p.playstyle_tag.to_lowercase().contains(&q_trim)
                });
            }
            club_players
        }
        1 => {
            // Shortlist Pool
            let mut sl = vec![];
            for item in get_shortlist(db_path) {
                if let Some(dos) = db::get_player_summary(db_path, &item.username) {
                    if q_trim.is_empty()
                        || dos.username.to_lowercase().contains(&q_trim)
                        || dos.current_club.to_lowercase().contains(&q_trim)
                    {
                        sl.push(dos);
                    }
                }
            }
            sl
        }
        _ => {
            let role=if target_pos=="WB"{"WM"}else{target_pos};
            let mut candidates=search_players(db_path,query,role,"ALL","index",false,80);
            if candidates.len()<40{
                for p in search_players(db_path,query,"ALL","ALL","index",false,80){
                    if !candidates.iter().any(|q|q.username==p.username){candidates.push(p);}
                }
            }
            candidates
        },
    };

    // Map players already starting in XI so the list clearly tags them (e.g. "XI    CCB")
    let mut in_xi: HashMap<String, String> = HashMap::new();
    for (slot_id, uname) in &sq.starters {
        in_xi.insert(uname.to_lowercase(), slot_id.clone());
    }

    // Sort by adapted rating for the currently selected formation slot!
    let mut scored: Vec<(f64, &'static str, PlayerSummary)> = cands
        .drain(..)
        .map(|p| {
            let (idx, _, _, fit) = adapted_rating_for_pos(db_path, &p, target_pos);
            (idx, fit, p)
        })
        .collect();
    scored.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
    scored.truncate(40);

    let items: Vec<SquadSearchItem> = scored
        .into_iter()
        .map(|(idx, fit, p)| {
            let role_tag = if let Some(sl) = in_xi.get(&p.username.to_lowercase()) {
                format!("In XI ({sl})    {fit}")
            } else {
                fit.to_string()
            };
            let is_cur_starter = cur_starter_opt
                .as_deref()
                .map(|s| s.eq_ignore_ascii_case(&p.username))
                .unwrap_or(false);
            let (delta_str, delta_pos) = if is_cur_starter {
                ("XI".to_string(), 0)
            } else if let Some(base) = cur_starter_idx.filter(|v|*v>0. && idx>0.) {
                let d = idx - base;
                if d >= 0.1 {
                    (format!("+{d:.1}"), 1)
                } else if d <= -0.1 {
                    (format!("{d:.1}"), -1)
                } else {
                    ("0.0".to_string(), 0)
                }
            } else {
                (String::new(), 0)
            };
            SquadSearchItem {
                username: p.username.into(),
                club: p.current_club.into(),
                primary_pos: p.primary_pos.into(),
                adapted_index: squad_score(idx),
                delta_str: delta_str.into(),
                delta_pos,
                fit_label: role_tag.into(),
            }
        })
        .collect();
    ui.set_sq_search_results(ModelRc::new(VecModel::from(items)));
}

fn persist_squad(ui:&AppWindow,path:&Path,key:&str,sq:&SavedSquad,slot:&str)->bool {
    match squad::store(path,key,sq,slot) {
        Ok(())=>{
            if ui.get_sq_unsaved(){ui.set_status_text("Squad saved".into());}
            ui.set_sq_unsaved(false);
            true
        }
        Err(err)=>{
            eprintln!("Could not save squad {key} ({err})");
            ui.set_sq_unsaved(true);
            ui.set_status_text("Squad changes unsaved".into());
            false
        }
    }
}

fn remember_slot(ui:&AppWindow,path:&Path,key:&str,slot:&str){
    if let Err(err)=squad::select(path,key,slot){
        eprintln!("Could not save squad selection ({err})");
        ui.set_status_text("Plan selection unsaved".into());
    }
}

fn build_medal_items(medals: &[vpg_api::VpgMedal], mc: &MediaCache) -> Vec<MedalItem> {
    medals
        .iter()
        .take(12)
        .map(|m| {
            let mut parts = vec![m.name.clone()];
            if m.season > 0 {
                parts.push(format!("S{}", m.season));
            }
            if !m.awarded_at.is_empty() {
                parts.push(m.awarded_at.clone());
            }
            if m.wins + m.draws + m.losses > 0 {
                parts.push(format!("{}W-{}D-{}L", m.wins, m.draws, m.losses));
            }
            MedalItem {
                name: m.name.clone().into(),
                tooltip: parts.join("    ").into(),
                icon: mc.medal_image(&m.image_id, &m.name),
            }
        })
        .collect()
}

fn load_player_into_dossier(
    ui: &AppWindow,
    db_path: &Path,
    username: &str,
    media: &Arc<Mutex<MediaCache>>,
    rt: &Arc<tokio::runtime::Runtime>,
) -> bool {
    load_player_into_dossier_pos(ui, db_path, username, None, media, rt)
}

fn load_player_into_dossier_pos(
    ui: &AppWindow,
    db_path: &Path,
    username: &str,
    pos_filter: Option<&str>,
    media: &Arc<Mutex<MediaCache>>,
    rt: &Arc<tokio::runtime::Runtime>,
) -> bool {
    let league=if ui.get_dossier_open() && ui.get_d_username().as_str().eq_ignore_ascii_case(username) {
        ui.get_d_league_slug()
    }else if ui.get_active_tab()==3 && !ui.get_dossier_open() {
        ui.get_scout_league()
    }else if ui.get_active_tab()==2 && !ui.get_dossier_open() {
        ui.get_rank_league()
    }else{SharedString::default()};
    load_scoped_player(ui,db_path,username,pos_filter,league.as_str(),media,rt)
}

fn load_scoped_player(ui:&AppWindow,db_path:&Path,username:&str,pos_filter:Option<&str>,league:&str,
    media:&Arc<Mutex<MediaCache>>,rt:&Arc<tokio::runtime::Runtime>)->bool {
    let period=if ui.get_dossier_open() && ui.get_d_username().as_str().eq_ignore_ascii_case(username) {
        ui.get_d_season()
    }else if ui.get_active_tab()==3 && !ui.get_dossier_open(){
        ui.get_scout_season()
    }else{SharedString::default()};
    let latest=ui.get_scout_seasons().row_data(0).unwrap_or_default();
    let archive=!period.is_empty() && period!=latest;
    let read=|pos:&str| {
        if archive{
            let c=db::open_conn(db_path).ok()?;
            scouting_period::dossier(&c,username,&period,if league=="ALL"{""}else{league},pos)
        }else{
            db::get_scoped_dossier(db_path,username,Some(pos),Some(league))
        }
    };
    let mut active_pos_key = match pos_filter {
        Some(p) if !p.trim().is_empty() && !p.eq_ignore_ascii_case("ALL") => db::norm_pos_group(p).to_string(),
        _ => "ALL".to_string(),
    };
    let dos=match read(&active_pos_key){
        Some(d)=>d,
        None=>{
            active_pos_key="ALL".into();
            let Some(d)=read("ALL") else{return false;};
            ui.set_status_text("This role has no reports in the selected league. Showing all roles.".into());
            d
        }
    };
    let s=&dos.summary;
    let view_season=if archive{period}else{latest};
    ui.set_d_season(view_season.clone());
    let pos_ratings=compute_player_position_ratings(db_path,s);
    let best_pos=s.stats.roles.first().map_or_else(||s.primary_pos.clone(),|r|r.role.clone());
    let line=s.stats.roles.iter().find(|r|r.role==s.primary_pos);
    let current_id=s.stats.account.filter(|_|s.stats.basis=="linked fixtures" || s.stats.basis=="lineup");
    let library=scouting_videos::catalog(db_path);
    // The focus panel, attributes and notes describe a single role, even on
    // the overview. The highlights list still includes all selected roles.
    let evidence=current_id.and_then(|id|if view_season.is_empty(){
        library.profile(id,&s.primary_pos,&s.stats.league)
    }else{library.profile_in(id,&s.primary_pos,&s.stats.league,&view_season)});
    scouting_card::show(db_path,ui,s,&dos.leagues,&dos.season_career,evidence);
    let mut unified_stats = scouting_card::vpg_deep_stats(s, &dos.recent_matches, &dos.season_career);
    let mut seen_lbl: HashSet<String> = unified_stats.iter().map(|x| x.label.to_lowercase()).collect();
    if let Some(obs) = evidence {
        for st in obs.all_fields() {
            if seen_lbl.insert(st.label.to_lowercase()) {
                unified_stats.push(st);
            }
        }
    }
    if let Some(uid) = current_id {
        for st in tactics_sql::load_player_tactical_stats(db_path, uid) {
            if seen_lbl.insert(st.label.to_lowercase()) {
                unified_stats.push(st);
            }
        }
    }
    ui.set_d_vpg_deep(ModelRc::new(VecModel::from(unified_stats)));
    ui.set_d_drill_open(false);
    ui.set_d_trend(ModelRc::new(VecModel::from(dos.recent_matches.iter().take(10).rev().map(|m|{
        GradePoint{value:m.match_rating as f32,grade:format!("{:.1}",m.match_rating).into(),
            pos:m.position.clone().into(),opponent:m.opponent.clone().into(),day:m.match_date.clone().into()}
    }).collect::<Vec<_>>())));
    let side=line.filter(|r|r.sides[0]+r.sides[1]>0).map(|r|format!("{} left    {} right",r.sides[0],r.sides[1]));
    ui.set_d_big_game_str(side.unwrap_or_default().into());

    ui.set_d_username(s.username.clone().into());
    ui.set_has_player_evidence(scouting_evidence::available(db_path, &s.username, true));
    scouting_videos::show(ui,db_path,current_id,&active_pos_key,&s.stats.league,&view_season);
    ui.set_d_nat(s.nationality.clone().into());
    ui.set_d_club(s.current_club.clone().into());
    ui.set_d_league(if s.stats.league.is_empty() && dos.leagues.len()>1{
        format!("{} leagues",dos.leagues.len())
    }else{s.current_league_name.clone()}.into());
    ui.set_d_pos(s.primary_pos.trim_matches('—').into());
    ui.set_d_selected_pos(active_pos_key.clone().into());
    ui.set_d_sec_pos(s.secondary_positions.join("    ").into());
    ui.set_d_playstyle(s.playstyle_tag.clone().into());
    ui.set_d_verdict(s.tier_verdict.clone().into());
    ui.set_d_rating(format_stars(s.star_rating).into());
    ui.set_d_rating_img(render_star_rating(s.star_rating));
    ui.set_d_index(if s.vpg_index>0. {format!("{:.1}",s.vpg_index)}else{"".into()}.into());
    ui.set_d_avg(if s.avg_rating>0. {format!("{:.2}",s.avg_rating)}else{String::new()}.into());
    ui.set_d_apps(s.total_apps);
    ui.set_d_cons(if s.consistency_20>0 {format!("{}/20",s.consistency_20)}else{"".into()}.into());
    let form_str = match dos.form {
        Some((latest,previous)) => format!("Last 5 {latest:.2}    Prior 5 {previous:.2}"),
        None => String::new(),
    };
    ui.set_d_form_str(form_str.into());
    ui.set_d_medal_tooltip("".into());
    ui.set_d_bio(s.manager_bio.clone().into());
    ui.set_d_shortlisted(dos.shortlisted);

    let pr_items: Vec<PosRatingItem> = pos_ratings
        .iter()
        .map(|r| PosRatingItem {
            pos: r.pos.clone().into(),
            index: if r.vpg_index>0.{format!("{:.1}",r.vpg_index)}else{String::new()}.into(),
            stars: if r.vpg_index>0.{format_stars(r.star_rating)}else{String::new()}.into(),
            stars_img: if r.vpg_index>0.{render_star_rating(r.star_rating)}else{Image::default()},
            avg: if r.avg_rating>0.{format!("{:.2}",r.avg_rating)}else{String::new()}.into(),
            apps: s.stats.roles.iter().find(|line|line.role==r.pos).map_or(r.apps,|l|l.matches),
            is_best: r.pos == best_pos,
        })
        .collect();
    ui.set_d_pos_ratings(ModelRc::new(VecModel::from(pr_items)));

    ui.set_d_pros(scouting_card::notes(evidence.map(|p|p.pros.as_slice()),&s.pros));
    ui.set_d_cons_list(scouting_card::notes(evidence.map(|p|p.cons.as_slice()),&s.cons));

    ui.set_d_spider(render_spider_radar(&dos.percentiles, 220));
    ui.set_d_percentiles(ModelRc::new(VecModel::from(
        dos.percentiles
            .iter()
            .map(|(l, v)| PercentileItem {
                label: l.clone().into(),
                val: *v,
            })
            .collect::<Vec<_>>(),
    )));

    let (heat_grid, heat_matches, heat_pts) = if let Some(id) = current_id {
        let (g, m, p) = scouting_videos::season_heatmap(db_path, id, &active_pos_key, &s.stats.league, &view_season);
        if p > 0 { (g, m, p) } else if !dos.heatmap_21x14.is_empty() { (dos.heatmap_21x14.clone(), 0, 1) } else { (Vec::new(), 0, 0) }
    } else if !dos.heatmap_21x14.is_empty() {
        (dos.heatmap_21x14.clone(), 0, 1)
    } else {
        (Vec::new(), 0, 0)
    };
    ui.set_d_has_heatmap(!heat_grid.is_empty());
    ui.set_d_heatmap(render_heatmap(&heat_grid, 440, 275));
    ui.set_d_heatmap_meta(if heat_matches > 0 {
        format!("{heat_matches} match{} · {heat_pts} actions · Own goal ← | Attack →", if heat_matches == 1 { "" } else { "es" }).into()
    } else if !heat_grid.is_empty() {
        "Own goal ← | Attack →".into()
    } else {
        "Own goal ← | Attack →".into()
    });

    let total = |sc:&db::SeasonCareerRow, field:usize, count:i32| match sc.valid[field] {
        0 => "".to_owned(),
        n if n<sc.apps => format!("{count}*"),
        _ => count.to_string(),
    };
    let count = |value:Option<i32>| value.map(|n|n.to_string()).unwrap_or_else(||"".into());
    let joined=|a:String,k:&str,b:String,j:&str| [(&a,k),(&b,j)].iter().filter(|(s,_)|!s.is_empty()).map(|(s,l)|format!("{s}{l}")).collect::<Vec<_>>().join("  ");
    ui.set_d_seasons(ModelRc::new(VecModel::from(
        dos.season_career
            .iter()
            .map(|sc| SeasonItem {
                season: sc.season.clone().into(),
                club: sc.team_name.clone().into(),
                league: sc.league_name.clone().into(),
                pos: sc.position_group.clone().into(),
                apps: sc.apps,
                avg: if sc.avg_rating>0. {format!("{:.2}",sc.avg_rating)}else{"".to_string()}.into(),
                ga: joined(total(sc,0,sc.goals),"G",total(sc,1,sc.assists),"A").into(),
                tkl_pass: joined(total(sc,2,sc.tackles),"T",total(sc,3,sc.passes),"P").into(),
                cs: total(sc,4,sc.clean_sheets).into(),
            })
            .collect::<Vec<_>>(),
    )));

    ui.set_d_matches(ModelRc::new(VecModel::from(
        dos.recent_matches
            .iter()
            .take(15)
            .map(|m| MatchLogItem {
                date: m.match_date.clone().into(),
                opp: if m.opponent.is_empty() { m.team_name.clone() } else { format!("vs {}", m.opponent) }.into(),
                res: format!("{} {}", m.result, m.score).trim().to_string().into(),
                pos: m.position.clone().into(),
                rating: if m.match_rating>0. {format!("{:.1}",m.match_rating)}else{String::new()}.into(),
                ga: joined(count(m.goals),"G",count(m.assists),"A").into(),
                tkl_pass: joined(count(m.tackles),"T",count(m.passes),"P").into(),
            })
            .collect::<Vec<_>>(),
    )));

    ui.set_d_similar(ModelRc::new(VecModel::from(
        dos.similar
            .iter()
            .map(|sm| SimilarItem {
                username: sm.username.clone().into(),
                club: sm.current_club.clone().into(),
                pos: sm.primary_pos.clone().into(),
                index: format!("{:.1}", sm.vpg_index).into(),
                sim: format!("{:.0}%", sm.similarity_pct).into(),
            })
            .collect::<Vec<_>>(),
    )));

    {
        let mc = media.lock().unwrap();
        let (flag, has_flag) = mc.flag_image(&s.nationality);
        ui.set_d_flag(flag);
        ui.set_d_has_flag(has_flag);
        ui.set_d_avatar(mc.avatar_image(db_path, &s.username, 128));
        if let Some(cached_medals) = vpg_api::get_cached_medals(db_path, &s.username) {
            ui.set_d_medals(ModelRc::new(VecModel::from(build_medal_items(&cached_medals, &mc))));
        } else {
            ui.set_d_medals(ModelRc::new(VecModel::from(Vec::<MedalItem>::new())));
        }
    }

    ui.set_dossier_open(true);
    if cfg!(test){return true;}
    let miss_u = if s.nationality.trim().is_empty() { vec![s.username.clone()] } else { vec![] };
    queue_flags_download(rt, db_path, media, ui.as_weak(), vec![s.nationality.clone()], miss_u);
    queue_avatars_download(rt, db_path.to_path_buf(), media, ui.as_weak(), vec![s.username.clone()], false);

    // Fetch live VPG trophies & medals asynchronously + cache trophy icons
    {
        let db_m = db_path.to_path_buf();
        let uname_m = s.username.clone();
        let media_m = Arc::clone(media);
        let ui_w = ui.as_weak();
        rt.spawn(async move {
            let medals = vpg_api::fetch_player_medals(&db_m, &uname_m).await;
            let _ = slint::invoke_from_event_loop(move || {
                if let Some(u) = ui_w.upgrade() {
                    if u.get_d_username().eq_ignore_ascii_case(&uname_m) {
                        let mc = media_m.lock().unwrap();
                        u.set_d_medals(ModelRc::new(VecModel::from(build_medal_items(&medals, &mc))));
                    }
                }
            });
        });
    }
    true
}

fn populate_compare_ui(
    ui: &AppWindow,
    db_path: &Path,
    uname_a: &str,
    uname_b: &str,
    req_season: Option<&str>,
    req_pos: Option<&str>,
    media: &Arc<Mutex<MediaCache>>,
    rt: &Arc<tokio::runtime::Runtime>,
) -> bool {
    let league=ui.get_cmp_league();
    let result=if league.is_empty() || league=="ALL" {
        build_player_comparison(db_path, uname_a, uname_b, req_season, req_pos)
    }else{
        scouting_compare::build_scoped_comparison(db_path,uname_a,uname_b,req_season,req_pos,&league)
    };
    let Some(cmp) = result else {
        return false;
    };
    ui.set_cmp_league_index(scouting_search::league_index(ui,&league));
    let sa = &cmp.summary_a;
    let sb = &cmp.summary_b;
    let sn_a = &cmp.snap_a;
    let sn_b = &cmp.snap_b;

    ui.set_cmp_pos(cmp.selected_pos.clone().into());
    ui.set_cmp_season(cmp.selected_season.clone().into());
    ui.set_cmp_pos_menu_open(false);
    ui.set_cmp_season_menu_open(false);

    // Position dropdown options with per-position app counts ("34g vs 28g")
    let pos_opts: Vec<ComparePosOptionItem> = cmp
        .pos_options
        .iter()
        .map(|o| ComparePosOptionItem {
            pos: o.pos.clone().into(),
            apps_str: format!("{}g vs {}g", o.apps_a, o.apps_b).into(),
            active: o.pos == cmp.selected_pos,
        })
        .collect();
    ui.set_cmp_pos_options(ModelRc::new(VecModel::from(pos_opts)));

    ui.set_cmp_seasons(ModelRc::new(VecModel::from(
        cmp.available_seasons
            .iter()
            .cloned()
            .map(SharedString::from)
            .collect::<Vec<_>>(),
    )));

    // Per-Season Rating Strip for the chosen position
    let sr_items: Vec<CompareSeasonRatingItem> = cmp
        .season_ratings
        .iter()
        .map(|sr| {
            let (ia, ib, w) = match (sr.idx_a, sr.idx_b) {
                (Some(a), Some(b)) => (
                    format!("{a:.1}"),
                    format!("{b:.1}"),
                    if sr.apps_a.min(sr.apps_b)<5{0}
                    else if a - b > 0.05 { 1 } else if b - a > 0.05 { 2 } else { 0 },
                ),
                (Some(a), None) => (format!("{a:.1}"), "".into(), 0),
                (None, Some(b)) => ("".into(), format!("{b:.1}"), 0),
                (None, None) => ("".into(), "".into(), 0),
            };
            CompareSeasonRatingItem {
                season: sr.season.clone().into(),
                idx_a: ia.into(),
                idx_b: ib.into(),
                apps_str: format!("{} / {} reports", sr.apps_a, sr.apps_b).into(),
                winner: w,
                active: sr.season == cmp.selected_season,
            }
        })
        .collect();
    ui.set_cmp_season_ratings(ModelRc::new(VecModel::from(sr_items)));

    // Player A & Player B seasonal + positional headers
    ui.set_cmp_name_a(sa.username.clone().into());
    if sn_a.has_data {
        ui.set_cmp_idx_a(if sn_a.vpg_index>0. {format!("{:.1}",sn_a.vpg_index)}else{"".into()}.into());
        ui.set_cmp_stars_a(if sn_a.vpg_index>0.{render_star_rating(sn_a.star_rating)}else{Image::default()});
        ui.set_cmp_meta_a(
            format!("{}    {} reports    {}",cmp.selected_pos,sn_a.apps,sn_a.club).into(),
        );
    } else {
        ui.set_cmp_idx_a("".into());
        ui.set_cmp_stars_a(Image::default());
        ui.set_cmp_meta_a(format!("No {} reports in this selection",cmp.selected_pos).into());
    }

    ui.set_cmp_name_b(sb.username.clone().into());
    if sn_b.has_data {
        ui.set_cmp_idx_b(if sn_b.vpg_index>0. {format!("{:.1}",sn_b.vpg_index)}else{"".into()}.into());
        ui.set_cmp_stars_b(if sn_b.vpg_index>0.{render_star_rating(sn_b.star_rating)}else{Image::default()});
        ui.set_cmp_meta_b(
            format!("{}    {} reports    {}",cmp.selected_pos,sn_b.apps,sn_b.club).into(),
        );
    } else {
        ui.set_cmp_idx_b("".into());
        ui.set_cmp_stars_b(Image::default());
        ui.set_cmp_meta_b(format!("No {} reports in this selection",cmp.selected_pos).into());
    }
    ui.set_cmp_search_b(sb.username.clone().into());

    {
        let mc = media.lock().unwrap();
        ui.set_cmp_avatar_a(mc.avatar_image(db_path, &sa.username, 96));
        ui.set_cmp_avatar_b(mc.avatar_image(db_path, &sb.username, 96));
    }

    // Position-specific Dual Overlapping Spider Radar + 6-axis legend
    ui.set_cmp_dual_spider(render_dual_spider_radar(&cmp.spider_a, &cmp.spider_b, 240));
    let axes: Vec<CompareAxisItem> = cmp
        .spider_a
        .iter()
        .zip(cmp.spider_b.iter())
        .map(|((lbl, pa), (_, pb))| CompareAxisItem {
            label: lbl.clone().into(),
            pct_a: *pa,
            pct_b: *pb,
        })
        .collect();
    if axes.len()<3 {ui.set_compare_chart(false);}
    ui.set_cmp_axes(ModelRc::new(VecModel::from(axes)));
    let attributes:Vec<_>=cmp.attributes.into_iter().map(|r|CompareRowItem{
        label:r.label.into(),val_a:r.val_a.into(),val_b:r.val_b.into(),winner:r.winner,..Default::default()
    }).collect();
    ui.set_cmp_attributes(ModelRc::new(VecModel::from(attributes)));

    let rows: Vec<CompareRowItem> = cmp
        .rows
        .into_iter()
        .map(|r| CompareRowItem {
            label: r.label.into(),
            val_a: r.val_a.into(),
            val_b: r.val_b.into(),
            note_a:r.note_a.into(),note_b:r.note_b.into(),
            winner: r.winner,
        })
        .collect();
    ui.set_cmp_rows(ModelRc::new(VecModel::from(rows)));
    ui.set_dossier_open(false);
    ui.set_compare_open(true);
    if cfg!(test){return true;}

    queue_avatars_download(
        rt,
        db_path.to_path_buf(),
        media,
        ui.as_weak(),
        vec![sa.username.clone(), sb.username.clone()],
        false,
    );
    true
}

fn load_club_into_ui(
    ui: &AppWindow,
    db_path: &Path,
    club_q: &str,
    media: &Arc<Mutex<MediaCache>>,
    rt: &Arc<tokio::runtime::Runtime>,
) {
    let cd = get_club_dossier(db_path, club_q);
    if cd.team_slug.is_empty(){
        ui.set_status_text("Enter a unique club name or VPG club slug.".into());
        return;
    }
    ui.set_club_name(cd.team_name.clone().into());
    ui.set_has_club_evidence(scouting_evidence::available(db_path, &cd.team_name, false));
    ui.set_club_slug(cd.team_slug.clone().into());
    ui.set_club_league(cd.league_name.clone().into());
    ui.set_club_roster_label(if cd.contracts{"Signed players"}else{"Club listed on profile"}.into());
    ui.set_club_formations(cd.formation_summary.clone().into());
    ui.set_club_index_leaders(cd.index_leaders.clone().into());
    if let Some(tr) = &cd.table_row {
        ui.set_club_record(format!("#{}    {}W-{}D-{}L    {} pts", tr.position, tr.wins, tr.draws, tr.losses, tr.points).into());
        ui.set_club_elo(format!("{:.0}", tr.club_elo).into());
    } else {
        ui.set_club_record("".into());
        ui.set_club_elo("".into());
    }

    // Populate FM-style Club Overview KPIs, form badges, competitions & clickable leaders
    let ov = &cd.overview;
    let mut kpis: Vec<ScoutValue> = Vec::new();
    if ov.played > 0 {
        let win_pct = 100.0 * f64::from(ov.wins) / f64::from(ov.played);
        let ppg = f64::from(ov.wins * 3 + ov.draws) / f64::from(ov.played);
        kpis.push(ScoutValue {
            label: "Season record".into(),
            value: format!("{}W-{}D-{}L", ov.wins, ov.draws, ov.losses).into(),
            note: format!("{win_pct:.0}% win · {ppg:.2} pts/g").into(),
        });
        let gd = ov.gf - ov.ga;
        let gf_g = f64::from(ov.gf) / f64::from(ov.played);
        let ga_g = f64::from(ov.ga) / f64::from(ov.played);
        kpis.push(ScoutValue {
            label: "Goals".into(),
            value: format!("{} : {} ({gd:+})", ov.gf, ov.ga).into(),
            note: format!("{gf_g:.2} for · {ga_g:.2} against").into(),
        });
        let cs_pct = 100.0 * f64::from(ov.clean_sheets) / f64::from(ov.played);
        kpis.push(ScoutValue {
            label: "Clean sheets".into(),
            value: format!("{cs_pct:.0}%").into(),
            note: format!("{} of {} matches", ov.clean_sheets, ov.played).into(),
        });
        kpis.push(ScoutValue {
            label: "Home / Away".into(),
            value: if !ov.home_record.is_empty() { ov.home_record.clone() } else { "—".into() }.into(),
            note: if !ov.away_record.is_empty() { format!("Away {}", ov.away_record) } else { String::new() }.into(),
        });
    }
    if ov.top_xi_index > 0.0 {
        kpis.push(ScoutValue {
            label: "Top XI index".into(),
            value: format!("{:.1}", ov.top_xi_index).into(),
            note: if ov.squad_avg_rating > 0.0 { format!("Squad avg {:.2}", ov.squad_avg_rating) } else { String::new() }.into(),
        });
    }
    if !ov.depth_line.is_empty() {
        kpis.push(ScoutValue {
            label: "Squad depth".into(),
            value: format!("{} players", cd.squad.len()).into(),
            note: ov.depth_line.clone().into(),
        });
    }
    ui.set_club_overview_kpis(ModelRc::new(VecModel::from(kpis)));
    let form_items: Vec<SharedString> = ov.recent_form.iter().take(8).map(|s| s.clone().into()).collect();
    ui.set_club_form(ModelRc::new(VecModel::from(form_items)));
    let comp_items: Vec<ClubCompItem> = ov.competitions.iter().take(2).map(|c| ClubCompItem {
        league: c.league.clone().into(),
        pos: format!("#{}", c.pos).into(),
        record: format!("{}W-{}D-{}L", c.w, c.d, c.l).into(),
        goals: format!("{}:{}", c.gf, c.ga).into(),
        pts: format!("{} pts", c.pts).into(),
    }).collect();
    ui.set_club_comps(ModelRc::new(VecModel::from(comp_items)));
    let leader_items: Vec<ClubLeaderItem> = ov.leaders.iter().map(|l| ClubLeaderItem {
        title: l.title.clone().into(),
        username: l.username.clone().into(),
        pos: l.pos.clone().into(),
        metric: l.metric.clone().into(),
    }).collect();
    ui.set_club_leaders(ModelRc::new(VecModel::from(leader_items)));

    let mut squad_list = cd.squad;
    let scol = ui.get_club_sort_col().to_string();
    let sasc = ui.get_club_sort_asc();
    squad_list.sort_by(|a, b| {
        let measure=|p:&PlayerSummary|match scol.as_str(){
            "apps"=>f64::from(displayed_sample(p).0),
            "avg"=>displayed_sample(p).1,
            "rating"=>p.star_rating,
            "cons"=>f64::from(p.consistency_20),
            "username"|"pos"|"playstyle"=>1.,
            _=>p.vpg_index
        };
        let (x,y)=(measure(a),measure(b));
        if (x>0.)!=(y>0.) {return (y>0.).cmp(&(x>0.));}
        let ord = match scol.as_str() {
            "username" => a.username.to_lowercase().cmp(&b.username.to_lowercase()),
            "pos" => a.primary_pos.cmp(&b.primary_pos),
            "playstyle" => a.playstyle_tag.to_lowercase().cmp(&b.playstyle_tag.to_lowercase()),
            _ => x.total_cmp(&y),
        };
        (if sasc { ord } else { ord.reverse() }).then_with(||a.username.cmp(&b.username))
    });

    let nats: Vec<String> = squad_list.iter().map(|p| p.nationality.clone()).collect();
    let miss_nats: Vec<String> = squad_list.iter().filter(|p| p.nationality.trim().is_empty()).map(|p| p.username.clone()).collect();
    {
        let mc = media.lock().unwrap();
        let (logo, has_logo) = mc.club_logo_image(db_path, &cd.team_slug);
        ui.set_club_logo(logo);
        ui.set_has_club_logo(has_logo);
        let rows: Vec<PlayerRowItem> = squad_list
            .iter()
            .enumerate()
            .map(|(i, p)| to_player_row(i + 1, p, &mc))
            .collect();
        ui.set_club_squad(ModelRc::new(VecModel::from(rows)));
    }

    let vod_map = fixture_vod_status_map(db_path);
    let fx_items: Vec<FixtureItem> = cd
        .recent_fixtures
        .iter()
        .map(|f| {
            let at_home=f.home_slug.eq_ignore_ascii_case(&cd.team_slug);
            let (vst, vrid) = vod_map.get(&f.match_id).cloned().unwrap_or_default();
            FixtureItem {
                match_id: f.match_id as i32,
                opponent:if at_home {format!("{}  (H)",f.away_team)}else{format!("{}  (A)",f.home_team)}.into(),
                date: f.kickoff_utc.chars().take(10).collect::<String>().into(),
                league: f.league_name.clone().into(),
                home: f.home_team.clone().into(),
                away: f.away_team.clone().into(),
                score: match (f.home_score, f.away_score) {
                    (Some(h), Some(a)) if at_home => format!("{h}–{a}"),
                    (Some(h), Some(a)) => format!("{a}–{h}"),
                    _ => "vs".into(),
                }
                .into(),
                status: f.status.clone().into(),
                vod_status: vst.into(),
                vod_run_id: vrid.into(),
            }
        })
        .collect();
    ui.set_club_fixtures(ModelRc::new(VecModel::from(fx_items)));

    if worker_ipc::enabled(db_path) {
        if let Some(ct) = tactics_sql::load_club_tactics(db_path, &cd.team_name) {
            let (_g, mut fixtures, _) = scouting_videos::club(db_path, &cd.team_slug).unwrap_or_default();
            let mut combined = ct.items;
            combined.append(&mut fixtures);
            ui.set_club_vod_games(ct.matches);
            ui.set_club_vod_xg(ct.shape_kpi.into());
            ui.set_club_vod_ppda(ct.rest_kpi.into());
            ui.set_club_vod_vaep(ct.tempo_kpi.into());
            ui.set_club_vod_motifs(ModelRc::new(VecModel::from(combined)));
        } else {
            let (games,fixtures,[passes,other,shots])=scouting_videos::club(db_path,&cd.team_slug).unwrap_or_default();
            ui.set_club_vod_games(games);
            ui.set_club_vod_xg(passes.into());
            ui.set_club_vod_ppda(other.into());
            ui.set_club_vod_vaep(shots.into());
            ui.set_club_vod_motifs(ModelRc::new(VecModel::from(fixtures)));
        }
    } else if let Some(cv) = get_club_vod_profile(db_path, &cd.team_name) {
        ui.set_club_vod_games(cv.vod_games);
        ui.set_club_vod_xg(format!("Avg xG {:.2}", cv.avg_xg_for).into());
        ui.set_club_vod_ppda(format!("PPDA {:.1}", cv.avg_ppda).into());
        ui.set_club_vod_vaep(format!("Net VAEP {:+.2}", cv.avg_vaep).into());
        let cm_items: Vec<ClubMotifItem> = cv
            .top_motifs
            .into_iter()
            .map(|m| ClubMotifItem {
                run_id: m.run_id.into(),
                title: m.label.into(),
                detail: m.detail.into(),
                ts: m.timestamp_s as f32,
            })
            .collect();
        ui.set_club_vod_motifs(ModelRc::new(VecModel::from(cm_items)));
    } else {
        ui.set_club_vod_games(0);
        ui.set_club_vod_motifs(ModelRc::new(VecModel::from(Vec::<ClubMotifItem>::new())));
    }
    if cfg!(test){return;}
    queue_flags_download(rt, db_path, media, ui.as_weak(), nats, miss_nats);

    // Auto-sync live signed VPG contracts (`status == "active"`) once per club per session so Club Lists ALWAYS show only signed players!
    {
        let ckey = format!("contracts:{}", cd.team_slug.to_lowercase());
        let should_fetch = media.lock().unwrap().inflight.insert(ckey);
        if should_fetch {
            let slug_c = cd.team_slug.clone();
            let name_c = cd.team_name.clone();
            let db_c = db_path.to_path_buf();
            let ui_w = ui.as_weak();
            rt.spawn(async move {
                let signed = vpg_api::fetch_club_signed_contracts(&db_c, &slug_c, &name_c).await;
                if let Err(error) = &signed {
                    let msg = format!("Roster unchanged for {name_c}. {error}");
                    let _ = slint::invoke_from_event_loop(move || {
                        if let Some(u) = ui_w.upgrade() {
                            if u.get_club_slug().eq_ignore_ascii_case(&slug_c) {
                                u.set_status_text(msg.into());
                            }
                        }
                    });
                } else if let Ok(signed) = signed {
                    let _ = slint::invoke_from_event_loop(move || {
                        if let Some(u) = ui_w.upgrade() {
                            let is_current = u.get_club_slug().eq_ignore_ascii_case(&slug_c);
                            if is_current {
                                u.set_status_text(format!("{} signed players ({})", signed.len(), name_c).into());
                                u.invoke_load_club(slug_c.clone().into());
                            }
                            if is_current && u.get_sq_pool_mode() == 0 {
                                let q = u.get_sq_search_query();
                                u.invoke_sq_search_changed(q);
                            }
                        }
                    });
                }
            });
        }
    }

    // Async fetch VPG club badge if not yet cached
    let slug_c = cd.team_slug.clone();
    let db_c = db_path.to_path_buf();
    let media_c = Arc::clone(media);
    let ui_w = ui.as_weak();
    let needs_logo = !ui.get_has_club_logo();
    if needs_logo {
        rt.spawn(async move {
            if let Some(bytes) = vpg_api::fetch_club_logo_bytes(&db_c, &slug_c).await {
                media_c.lock().unwrap().logos.insert(slug_c.to_lowercase(), bytes.clone());
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_w.upgrade() {
                        if let Some(img) = decode_image_bytes(&bytes, 96) {
                            u.set_club_logo(img);
                            u.set_has_club_logo(true);
                        }
                    }
                });
            }
        });
    }
}

fn refresh_shortlist_ui(ui: &AppWindow, db_path: &Path) {
    let items: Vec<ShortlistItem> = get_shortlist(db_path)
        .into_iter()
        .map(|s| ShortlistItem {
            username: s.username.into(),
            pos: s.primary_pos.into(),
            club: s.current_club.into(),
            index: format!("{:.1}", s.vpg_index).into(),
            rating: format_stars(s.star_rating).into(),
            cons: if s.consistency_20>0 {format!("{}/20",s.consistency_20)}else{"".into()}.into(),
        })
        .collect();
    ui.set_shortlist_rows(ModelRc::new(VecModel::from(items)));
}

fn sort_table_rows(rows: &mut [db::TableRow], col: &str, asc: bool) {
    rows.sort_by(|a, b| {
        let ord = match col {
            "team" => a.team_name.to_lowercase().cmp(&b.team_name.to_lowercase()),
            "played" => a.played.cmp(&b.played),
            "w" => a.wins.cmp(&b.wins),
            "d" => a.draws.cmp(&b.draws),
            "l" => a.losses.cmp(&b.losses),
            "gd" => a.goal_diff.cmp(&b.goal_diff),
            "pts" => a.points.cmp(&b.points),
            "elo" => a.club_elo.partial_cmp(&b.club_elo).unwrap_or(std::cmp::Ordering::Equal),
            _ => a.position.cmp(&b.position),
        };
        if asc { ord } else { ord.reverse() }
    });
}

fn to_table_items(
    rows: Vec<db::TableRow>,
    odds: &std::collections::HashMap<String, league_analytics::ClubOdds>,
) -> ModelRc<TableItem> {
    ModelRc::new(VecModel::from(
        rows.into_iter()
            .map(|r| {
                let o = odds.get(&r.team_slug.to_lowercase());
                let title_pct = match o {
                    Some(x) if x.title_pct >= 0.5 => format!("{:.0}%", x.title_pct),
                    Some(x) if x.title_pct > 0.0 => "<1%".into(),
                    _ => "—".into(),
                };
                let exp_pts = match o {
                    Some(x) => format!("{:.0}", x.exp_pts),
                    None => "—".into(),
                };
                TableItem {
                    pos: r.position,
                    team: r.team_name.into(),
                    slug: r.team_slug.into(),
                    played: r.played,
                    w: r.wins,
                    d: r.draws,
                    l: r.losses,
                    gd: r.goal_diff,
                    pts: r.points,
                    elo: format!("{:.0}", r.club_elo).into(),
                    title_pct: title_pct.into(),
                    exp_pts: exp_pts.into(),
                }
            })
            .collect::<Vec<_>>(),
    ))
}

fn load_competitions_dual_ui(ui: &AppWindow, db_path: &Path, slug1: &str, slug2: &str) {
    let identify=|slug:&str| {
        let options=ui.get_leagues();
        options.iter().enumerate().find(|(_,l)|l.slug==slug)
            .map(|(i,l)|(i as i32,l.name)).unwrap_or_else(||(0,db::league_meta(slug).0.into()))
    };
    let (left,name)=identify(slug1);
    let (right,other)=identify(slug2);
    ui.set_selected_league_slug(slug1.into());
    ui.set_selected_league2_slug(slug2.into());
    ui.set_selected_league_name(name);
    ui.set_selected_league2_name(other);
    ui.set_comp_left(left);
    ui.set_comp_right(right);

    let tcol = ui.get_tbl_sort_col().to_string();
    let tasc = ui.get_tbl_sort_asc();

    let mut tbl1 = get_league_table(db_path, slug1);
    let odds1 = league_analytics::simulate_league_odds(db_path, slug1, &tbl1);
    let ad_rows: Vec<&db::TableRow> = tbl1.iter().filter(|r| r.played >= 3).collect();
    let has_map = ad_rows.len() >= 2;
    ui.set_has_league_ad_map(has_map);
    ui.set_league_ad_hover("".into());
    if has_map {
        let (mut x_min, mut x_max) = (f32::MAX, f32::MIN);
        let (mut y_min, mut y_max) = (f32::MAX, f32::MIN);
        let (mut x_sum, mut y_sum) = (0.0_f32, 0.0_f32);
        for r in &ad_rows {
            let p = r.played as f32;
            let gf = r.goals_for as f32 / p;
            let ga = r.goals_against as f32 / p;
            x_min = x_min.min(gf);
            x_max = x_max.max(gf);
            y_min = y_min.min(ga);
            y_max = y_max.max(ga);
            x_sum += gf;
            y_sum += ga;
        }
        let x_avg = x_sum / ad_rows.len() as f32;
        let y_avg = y_sum / ad_rows.len() as f32;
        let x_span = (x_max - x_min).max(0.4) * 1.18;
        let y_span = (y_max - y_min).max(0.4) * 1.18;
        let x0 = (x_min + x_max) * 0.5 - x_span * 0.5;
        let y0 = (y_min + y_max) * 0.5 - y_span * 0.5;
        let x_avg_f = ((x_avg - x0) / x_span).clamp(0.05, 0.95);
        let y_avg_f = ((y_avg - y0) / y_span).clamp(0.05, 0.95);
        ui.set_league_ad_map(pitch::render_attack_defence_map(x_avg_f, y_avg_f, 400, 210));

        let load_logo = |slug: &str| -> (Image, bool) {
            if let Some(logo_id) = vpg_api::get_cached_club_logo_id(db_path, slug) {
                let safe: String = logo_id
                    .chars()
                    .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
                    .collect();
                let fpath = vpg_api::cache_dir().join("logos").join(format!("{safe}.img"));
                if let Ok(bytes) = std::fs::read(&fpath) {
                    if let Some(img) = decode_image_bytes(&bytes, 48) {
                        return (img, true);
                    }
                }
            }
            (Image::default(), false)
        };
        let short_tag = |name: &str| -> String {
            let words: Vec<&str> = name.split_whitespace().collect();
            if words.len() >= 2 {
                format!(
                    "{}{}",
                    words[0].chars().next().unwrap_or('C').to_ascii_uppercase(),
                    words[1].chars().next().unwrap_or('F').to_ascii_uppercase()
                )
            } else {
                name.chars().take(2).collect::<String>().to_ascii_uppercase()
            }
        };

        let selected_club = ui.get_club_slug().to_string();
        let mut pts: Vec<AdMapPoint> = Vec::with_capacity(ad_rows.len());
        let mut selected_pt: Option<AdMapPoint> = None;
        for r in &ad_rows {
            let p = r.played as f32;
            let gf = r.goals_for as f32 / p;
            let ga = r.goals_against as f32 / p;
            let xf = ((gf - x0) / x_span).clamp(0.0, 1.0);
            let yf = ((ga - y0) / y_span).clamp(0.0, 1.0);
            let is_selected_club = !selected_club.is_empty()
                && (r.team_slug.eq_ignore_ascii_case(&selected_club)
                    || r.team_name.eq_ignore_ascii_case(&selected_club));
            let (logo, has_logo) = load_logo(&r.team_slug);
            let item = AdMapPoint {
                team: r.team_name.clone().into(),
                slug: r.team_slug.clone().into(),
                tag: short_tag(&r.team_name).into(),
                x_frac: xf,
                y_frac: yf,
                logo,
                has_logo,
                is_selected_club,
                pos: r.position,
                detail: format!("{}  #{} · {:.2} GF/g · {:.2} GA/g · {} pts", r.team_name, r.position, gf, ga, r.points).into(),
            };
            if is_selected_club {
                selected_pt = Some(item);
            } else {
                pts.push(item);
            }
        }
        if let Some(sp) = selected_pt {
            pts.push(sp);
        }
        ui.set_league_ad_points(ModelRc::new(VecModel::from(pts)));
    } else {
        ui.set_league_ad_points(ModelRc::new(VecModel::from(Vec::<AdMapPoint>::new())));
    }
    sort_table_rows(&mut tbl1, &tcol, tasc);
    ui.set_league_table(to_table_items(tbl1, &odds1));

    let mut tbl2 = get_league_table(db_path, slug2);
    let odds2 = league_analytics::simulate_league_odds(db_path, slug2, &tbl2);
    sort_table_rows(&mut tbl2, &tcol, tasc);
    ui.set_league_table2(to_table_items(tbl2, &odds2));

    let mut fxs = get_fixtures(db_path, Some(slug1), None, 25);
    if !slug2.eq_ignore_ascii_case(slug1) {
        fxs.extend(get_fixtures(db_path, Some(slug2), None, 25));
    }
    fxs.sort_by(|a, b| b.kickoff_utc.cmp(&a.kickoff_utc));
    fxs.truncate(45);
    let vod_map = fixture_vod_status_map(db_path);
    ui.set_league_fixtures(ModelRc::new(VecModel::from(
        fxs.into_iter()
            .map(|f| {
                let (vst, vrid) = vod_map.get(&f.match_id).cloned().unwrap_or_default();
                FixtureItem {
                    match_id: f.match_id as i32,
                    opponent:Default::default(),
                    date: f.kickoff_utc.chars().take(10).collect::<String>().into(),
                    league: f.league_name.into(),
                    home: f.home_team.into(),
                    away: f.away_team.into(),
                    score: match (f.home_score, f.away_score) {
                        (Some(h), Some(a)) => format!("{h} - {a}"),
                        _ => "vs".into(),
                    }
                    .into(),
                    status: f.status.into(),
                    vod_status: vst.into(),
                    vod_run_id: vrid.into(),
                }
            })
            .collect::<Vec<_>>(),
    )));
}

fn refresh_scouting_rows(u:&AppWindow,db_c:&Path,media_c:&Arc<Mutex<MediaCache>>,rt_c:&Arc<tokio::runtime::Runtime>){
    let q = u.get_scout_query().to_string();
    let pos = u.get_scout_pos().to_string();
    let lg = u.get_scout_league().to_string();
    let col = u.get_scout_sort_col().to_string();
    let asc = u.get_scout_sort_asc();

    u.set_scout_league_index(scouting_search::league_index(u,&lg));
    let flt=scouting_search::read(u);
    let sig=serde_json::json!([&q,&pos,&lg,&col,asc,&flt]).to_string();
    if u.get_scout_signature().as_str()!=sig {
        u.set_scout_signature(sig.into());
        u.set_scout_page(0);
        if u.get_search_notice()=="Saved"{u.set_search_notice("".into());}
    }
    let mut active_cnt=flt.rules.iter().filter(|r|!r.value.trim().is_empty()).count() as i32;
    if !flt.nationality.trim().is_empty() { active_cnt += 1; }
    if !flt.exclude_club.trim().is_empty() { active_cnt += 1; }
    if flt.hidden_gems_only { active_cnt += 1; }
    if flt.linked_only { active_cnt += 1; }
    u.set_f_active_count(active_cnt);

    let mut at=u.get_scout_page().max(0) as usize;
    let mut rows=db::search_page(db_c,&q,&pos,&lg,&col,asc,&flt,151,at*150);
    if at>0 && rows.is_empty(){
        at=0;
        u.set_scout_page(0);
        rows=db::search_page(db_c,&q,&pos,&lg,&col,asc,&flt,151,0);
    }
    u.set_scout_next(rows.len()>150);
    rows.truncate(150);
    let nats: Vec<String> = rows.iter().map(|p| p.nationality.clone()).collect();
    let miss: Vec<String> = rows.iter().filter(|p| p.nationality.trim().is_empty()).map(|p| p.username.clone()).collect();
    let items: Vec<PlayerRowItem> = {
        let mc = media_c.lock().unwrap();
        let book=scouting_videos::catalog(db_c);
        let links=book.links_in(&pos,&lg,&flt.season);
        rows.iter().enumerate().map(|(i, p)| {
            let mut row=to_player_row(at*150+i+1,p,&mc);
            row.video_links=p.stats.account.and_then(|id|links.get(&id).copied()).unwrap_or_default() as i32;
            row
        }).collect()
    };
    u.set_scout_rows(ModelRc::new(VecModel::from(items)));
    if !cfg!(test){queue_flags_download(rt_c, db_c, media_c, u.as_weak(), nats, miss);}
}

fn main() -> Result<(), slint::PlatformError> {
    update::clean_up();
    let mut args = std::env::args_os().skip(1);
    let command=args.next();
    if command.as_deref() == Some(std::ffi::OsStr::new("--version")) {
        println!("VPGScout {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    if command.as_deref() == Some(std::ffi::OsStr::new("--standalone-sync")) {
        let mut force=false;
        let mut db_opt=None;
        for arg in args {
            if arg == std::ffi::OsString::from("--force") { force=true; }
            else if db_opt.is_none() { db_opt=Some(PathBuf::from(arg)); }
        }
        let db_path=db_opt.unwrap_or_else(locate_db_path);
        match standalone_sync::sync_vpg_and_cloud_force(&db_path, force) {
            Ok(report)=>println!("{report}"),
            Err(e)=>{eprintln!("Sync failed. {e}");std::process::exit(1);}
        }
        match rating::refresh_ratings(&db_path,true) {
            Ok((n,changed))=>println!("{n} scouting cards. Rebuilt {changed}."),
            Err(e)=>{eprintln!("Scouting update failed. {e}");std::process::exit(1);}
        }
        return Ok(());
    }
    if command.as_deref() == Some(std::ffi::OsStr::new("--check-update")) {
        let st = update::check(&|_| {});
        println!("{st:?}");
        return Ok(());
    }
    if matches!(command.as_deref().and_then(|s|s.to_str()),Some("--rebuild-scouting"|"--refresh-scouting")){
        let db_path=args.next().map(PathBuf::from).unwrap_or_else(locate_db_path);
        let force=command.as_deref()==Some(std::ffi::OsStr::new("--rebuild-scouting"));
        let start=Instant::now();
        match rating::refresh_ratings(&db_path,force){
            Ok((n,changed))=>println!("{n} scouting cards. Rebuilt {changed}. {:?}",start.elapsed()),
            Err(error)=>{eprintln!("Scouting update failed. {error}");std::process::exit(1);}
        }
        return Ok(());
    }
    if command.as_deref() == Some(std::ffi::OsStr::new("--review")) {
        let Some(dir) = args.next() else { std::process::exit(2) };
        if let Err(e) = review::run(std::path::Path::new(&dir)) {
            eprintln!("Cannot load review: {e}");
            std::process::exit(1);
        }
        return Ok(());
    }
    if command.is_none() && tray::restore_existing(){return Ok(())}
    let rt = Arc::new(
        tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build()
            .expect("Tokio runtime failed"),
    );
    let db_path = locate_db_path();
    let _ = standalone_sync::ensure_db_initialized(&db_path);
    let runs_dir = locate_runs_dir();
    let modern=worker_ipc::enabled(&db_path) && worker_ipc::runtime_available();
    let warm=count_indexed_players(&db_path)>0;
    if !warm {
        if let Err(message)=rating::refresh_ratings(&db_path,false) {
        eprintln!("Scouting update failed. Keeping the last successful index. {message}");
        }
    }
    let media = Arc::new(Mutex::new(MediaCache::new()));
    if !cfg!(test) {
        let db_f = db_path.clone();
        rt.spawn(async move {
            let nats: Vec<String> = db::open_conn(&db_f)
                .ok()
                .and_then(|c| {
                    c.prepare("SELECT DISTINCT nationality FROM player_meta WHERE TRIM(COALESCE(nationality,''))<>''")
                        .ok()
                        .and_then(|mut st| {
                            st.query_map([], |r| r.get::<_, String>(0))
                                .ok()
                                .map(|rows| rows.filter_map(Result::ok).collect())
                        })
                })
                .unwrap_or_default();
            for nat in nats {
                let _ = vpg_api::fetch_flag_bytes(&nat).await;
            }
        });
    }

    let ui = AppWindow::new()?;
    fixture_library::install(&ui,&db_path);
    scouting_evidence::install(&ui, &db_path);
    scouting_videos::install(&ui,&db_path);
    fixture_audit::install(&ui,&db_path);
    tray::install(&ui);
    {
        let ui_upd = ui.as_weak();
        std::thread::spawn(move || {
            if let update::Status::Available(_) = update::check(&|_| {}) {
                if let update::Status::Ready(ver) = update::install_now(&|_| {}) {
                    let _ = slint::invoke_from_event_loop(move || {
                        if let Some(u) = ui_upd.upgrade() {
                            u.set_status_text(
                                format!("VPGScout {ver} installed — restart to finish updating").into(),
                            );
                        }
                    });
                }
            }
        });
    }
    ui.set_engine_enabled(modern);
    ui.set_active_tab(3);
    ui.set_indexed_players(count_indexed_players(&db_path));

    if warm {
        let path=db_path.clone();
        let weak=ui.as_weak();
        std::thread::spawn(move || {
            match rating::refresh_ratings(&path,false) {
                Ok((_,true))=>{
                    let _=slint::invoke_from_event_loop(move||if let Some(u)=weak.upgrade() {
                        u.set_indexed_players(count_indexed_players(&path));
                        u.invoke_refresh_scouting();
                    });
                },
                Ok(_)=>{},
                Err(e)=>eprintln!("Profile refresh failed. Keeping the last successful index. {e}"),
            }
        });
    }
    let (active_plan,selected_slot)=squad::resume(&db_path);
    ui.set_sq_plan_key(active_plan.clone().into());
    ui.set_sq_selected_slot(selected_slot.into());
    let saved=load_squad_plan_key(&db_path,&active_plan);
    if saved.formation.is_empty(){ui.set_status_text("Could not restore saved squad".into());}
    let sq_state=Rc::new(RefCell::new(saved));
    let cmp_a: Arc<Mutex<String>> = Arc::new(Mutex::new(String::new()));
    let cmp_b: Arc<Mutex<String>> = Arc::new(Mutex::new(String::new()));

    // Load Match Room VOD runs
    let run_ids = if modern{vec![]}else{list_run_ids(&runs_dir)};
    let match_state = Rc::new(RefCell::new(MatchState {
        pending:None,last_draw:None,
        run: None,
        cur_t: 0.0,
        arrows: vec![],
        last_vod_idx: None,
        last_vod_overlay: true,
    }));
    ui.set_run_ids(ModelRc::new(VecModel::from(
        run_ids.iter().cloned().map(SharedString::from).collect::<Vec<_>>(),
    )));

    let sync_events_filtered = |ui: &AppWindow, run: &VodRun| {
        let filt = ui.get_event_filter();
        let q = ui.get_event_query().to_string().trim().to_lowercase();
        let evs: Vec<EventItem> = run
            .events
            .iter()
            .filter(|e| match filt {
                1 => matches!(e.category, "GOAL" | "SAVE" | "SHOT" | "KEY_PASS" | "LINE_BREAKING_PASS"),
                2 => matches!(e.category, "GOAL" | "SAVE" | "SHOT" | "DEFENSIVE" | "OTHER"),
                3 => e.bypassed >= 2 || e.category == "LINE_BREAKING_PASS",
                4 => e.playstyle != "NONE" && !e.playstyle.is_empty(),
                _ => true,
            })
            .filter(|e| {
                if q.is_empty() {
                    true
                } else {
                    (if q.starts_with("home_") || q.starts_with("away_") { e.player.eq_ignore_ascii_case(&q) } else { e.kind.to_lowercase().contains(&q) })

                        || e.category.to_lowercase().contains(&q)
                        || e.phase.to_lowercase().contains(&q)
                        || e.playstyle.to_lowercase().contains(&q)
                        || (q.contains("press") && e.under_pressure)
                        || (q.contains("first") && e.first_time)
                }
            })
            .map(|e| EventItem {
                time_str: format_mmss(e.t).into(),
                t_sec: e.t as f32,
                kind: e.kind.clone().into(),
                category: e.category.into(),
                side: e.side.clone().into(),
                phase: e.phase.clone().into(),
                first_time: e.first_time,
            })
            .collect();
        ui.set_match_events(ModelRc::new(VecModel::from(evs)));
    };

    let sync_match_meta = move |ui: &AppWindow, ms: &mut MatchState| {
        ms.last_vod_idx = None;
        ui.set_opposing_available(ms.run.as_ref().is_some_and(|run| run.opposing_review.is_some()));
        ui.set_lineup_available(ms.run.as_ref().is_some_and(|run| run.lineup_review));
        ui.set_pitch_review_available(ms.run.as_ref().is_some_and(|run| run.pitch_review.is_some()));
        if let Some(run) = &ms.run {
            ui.set_match_title(run.title.clone().into());
            ui.set_metric_gklock(format!("{:.0}%", run.gk_lock_pct).into());
            ui.set_metric_xg(run.kpi_xg.clone().into());
            ui.set_metric_vaep(run.kpi_vaep.clone().into());
            ui.set_metric_ppda(run.kpi_ppda.clone().into());
            ui.set_metric_packing(run.kpi_packing.clone().into());
            ui.set_clip_review(run.tactical_brief.clone().into());
            ui.set_track_summaries(ModelRc::new(VecModel::from(run.reports.iter().map(|(name,role,detail)|
                TrackSummary { name: name.as_str().into(), role: role.as_str().into(), detail: detail.as_str().into() }
            ).collect::<Vec<_>>())));
            ui.set_vod_image(slint::Image::default());
            ui.set_vod_box_count(0);
            ui.set_vod_hud_names("".into());
            ui.set_match_motifs(ModelRc::new(VecModel::from(
                run.motifs
                    .iter()
                    .map(|m| MotifItem {
                        team: m.team.clone().into(),
                        title: m.title.clone().into(),
                        detail: m.detail.clone().into(),
                        first_ts: m.first_ts,
                    })
                    .collect::<Vec<_>>(),
            )));
            sync_events_filtered(ui, run);
        }
    };
    let radar_timer=Rc::new(Timer::default());
    let last_pulse=Rc::new(std::cell::Cell::new(Instant::now()));
    {
        let ui_w=ui.as_weak();
        let db=db_path.clone();
        let squad=sq_state.clone();
        let media=media.clone();
        let rt=rt.clone();
        let first=std::cell::Cell::new(true);
        let timer=radar_timer.clone();
        let clock=last_pulse.clone();
        let state=match_state.clone();
        ui.on_prepare_tab(move|tab|{
            let Some(u)=ui_w.upgrade()else{return};
            if tab!=0 {timer.stop();}
            match tab {
                0 if modern=>{},
                0=>{
                    let empty={let ms=state.borrow();ms.run.is_none() && ms.pending.is_none()};
                    if empty && u.get_run_ids().row_count()>0 {u.invoke_select_run(u.get_active_run_idx().max(0));}
                    clock.set(Instant::now());
                    timer.restart();
                }
                1=>{
                    let left=u.get_selected_league_slug();
                    let right=u.get_selected_league2_slug();
                    let a=if left.is_empty(){"Championship-B"}else{left.as_str()};
                    let b=if right.is_empty(){"English-Championship-B"}else{right.as_str()};
                    load_competitions_dual_ui(&u,&db,a,b);
                }
                4=>{
                    let club=u.get_club_slug();
                    if !club.is_empty() {
                        load_club_into_ui(&u,&db,club.as_str(),&media,&rt);
                    }
                    refresh_shortlist_ui(&u,&db);
                }
                6=>{
                    if first.replace(false){u.set_sq_pitch_bg(render_vertical_pitch(620,740));}
                    let slot=u.get_sq_selected_slot();
                    populate_squad_ui(&u,&db,&squad.borrow(),if slot.is_empty(){"CCB"}else{slot.as_str()},&media,&rt);
                }
                _=>()
            }
        });
    }

    // Initial Scouting & Rankings tables
    scouting_search::install(&ui,&db_path);
    let do_refresh_scouting = {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        move || {
            let Some(u) = ui_w.upgrade() else { return };
            refresh_scouting_rows(&u,&db_c,&media_c,&rt_c);
        }
    };
    do_refresh_scouting();

    scouting_rankings::install(&ui,&db_path,&media,&rt);

    // ==================== WIRE ALL CALLBACKS ====================

    // Scouting callbacks
    {
        let f = do_refresh_scouting.clone();
        ui.on_refresh_scouting(move || f());
        let timer=slint::Timer::default();
        let weak=ui.as_weak();
        ui.on_filter_scouting(move||{
            let weak=weak.clone();
            timer.start(slint::TimerMode::SingleShot,std::time::Duration::from_millis(100),move||{
                if let Some(u)=weak.upgrade(){u.invoke_refresh_scouting();}
            });
        });
    }
    {
        let ui_w = ui.as_weak();
        let f = do_refresh_scouting.clone();
        ui.on_sort_scouting(move |col| {
            if let Some(u) = ui_w.upgrade() {
                let cur = u.get_scout_sort_col().to_string();
                if cur == col.as_str() {
                    u.set_scout_sort_asc(!u.get_scout_sort_asc());
                } else {
                    u.set_scout_sort_col(col);
                    u.set_scout_sort_asc(false);
                }
                f();
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_live_vpg_lookup(move |raw_q| {
            let q = raw_q.trim().to_string();
            if q.is_empty() {
                return;
            }
            if let Some(u) = ui_w.upgrade() {
                // If already locally hydrated with matches, open immediately & also allow Refresh VPG
                if load_player_into_dossier(&u, &db_c, &q, &media_c, &rt_c) {
                    return;
                }
                u.set_busy(true);
                u.set_status_text(format!("Fetching {q} from VPG...").into());
            }
            let db_bg = db_c.clone();
            let ui_bg = ui_w.clone();
            let media_bg = Arc::clone(&media_c);
            let rt_bg = Arc::clone(&rt_c);
            rt_c.spawn(async move {
                let res = vpg_api::hydrate_player_from_vpg(&db_bg, &q, 4).await;
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_bg.upgrade() {
                        u.set_busy(false);
                        match res {
                            Ok((canonical, saved)) => {
                                u.set_indexed_players(count_indexed_players(&db_bg));
                                u.set_status_text(format!("Loaded {canonical} ({saved} matches)").into());
                                u.invoke_refresh_scouting();
                                load_player_into_dossier(&u, &db_bg, &canonical, &media_bg, &rt_bg);
                            }
                            Err(e) => u.set_status_text(format!("Not found: {e}").into()),
                        }
                    }
                });
            });
        });
    }

    // Player Dossier callbacks
    {
        let w=ui.as_weak();
        let db=db_path.clone();
        let media=media.clone();
        let runtime=rt.clone();
        ui.on_open_ranked_player(move|name,league|{
            let Some(u)=w.upgrade()else{return;};
            let role=if u.get_rankings_mode()==0{u.get_rank_pos()}else{"ALL".into()};
            if !load_scoped_player(&u,&db,&name,Some(&role),&league,&media,&runtime){
                u.invoke_live_vpg_lookup(name);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_open_player(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let role=if u.get_dossier_open(){u.get_d_pos()}else if u.get_active_tab()==3{u.get_scout_pos()}else if u.get_active_tab()==2 && u.get_rankings_mode()==0{u.get_rank_pos()}else{"ALL".into()};
                if !load_player_into_dossier_pos(&u,&db_c,&uname,Some(&role),&media_c,&rt_c) {
                    u.invoke_live_vpg_lookup(uname);
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_open_player_in_role(move |uname, raw_pos| {
            if let Some(u) = ui_w.upgrade() {
                let cleaned = raw_pos.trim().trim_end_matches(|c: char| c.is_ascii_digit()).to_uppercase();
                let norm = db::norm_pos_group(&cleaned);
                let role = if !norm.is_empty() { norm } else if !cleaned.is_empty() { cleaned.as_str() } else { "ALL" };
                if !load_player_into_dossier_pos(&u, &db_c, &uname, Some(role), &media_c, &rt_c) {
                    u.invoke_live_vpg_lookup(uname);
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_select_dossier_pos(move |pos| {
            if let Some(u) = ui_w.upgrade() {
                let uname = u.get_d_username().to_string();
                if !uname.is_empty() {
                    load_player_into_dossier_pos(&u, &db_c, &uname, Some(&pos), &media_c, &rt_c);
                }
            }
        });
    }
    {
        let ui_w=ui.as_weak();
        let db_c=db_path.clone();
        let media_c=Arc::clone(&media);
        let rt_c=Arc::clone(&rt);
        ui.on_select_dossier_league(move |index|{
            let Some(u)=ui_w.upgrade() else{return;};
            let Some(slug)=u.get_d_league_codes().row_data(index as usize) else{return;};
            let name=u.get_d_username();
            let role=u.get_d_selected_pos();
            if !name.is_empty(){
                load_scoped_player(&u,&db_c,name.as_str(),Some(role.as_str()),slug.as_str(),&media_c,&rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_open_dossier_drill(move |target| {
            let Some(u) = ui_w.upgrade() else { return; };
            let name = u.get_d_username().to_string();
            if name.is_empty() { return; }
            let role = u.get_d_selected_pos().to_string();
            let league = u.get_d_league_slug().to_string();
            let view_season = u.get_d_season().to_string();
            let pos_key = if role.is_empty() { "ALL" } else { role.as_str() };
            let Some(dos) = db::get_scoped_dossier(&db_c, &name, Some(pos_key), Some(&league)) else { return; };
            let s = &dos.summary;
            let current_id = s.stats.account.filter(|_| s.stats.basis == "linked fixtures" || s.stats.basis == "lineup");
            let library = scouting_videos::catalog(&db_c);
            let evidence = current_id.and_then(|id| {
                if view_season.is_empty() {
                    library.profile(id, &s.primary_pos, &s.stats.league)
                } else {
                    library.profile_in(id, &s.primary_pos, &s.stats.league, &view_season)
                }
            });
            let (title, sub, stats) = scouting_card::drilldown(&target, s, &dos.recent_matches, &dos.season_career, evidence);
            u.set_d_drill_title(title.into());
            u.set_d_drill_sub(sub.into());
            u.set_d_drill_stats(ModelRc::new(VecModel::from(stats)));
            u.set_d_drill_open(true);
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_close_dossier_drill(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_d_drill_open(false);
            }
        });
    }
    ui.set_lib_pitch_bg(render_vertical_pitch(320, 460));
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_refresh_player_vpg(move |uname| {
            let name = uname.to_string();
            if let Some(u) = ui_w.upgrade() {
                u.set_busy(true);
                u.set_status_text(format!("Refreshing {name}...").into());
            }
            let db_bg = db_c.clone();
            let ui_bg = ui_w.clone();
            let media_bg = Arc::clone(&media_c);
            let rt_bg = Arc::clone(&rt_c);
            rt_c.spawn(async move {
                let res = vpg_api::hydrate_player_from_vpg(&db_bg, &name, 4).await;
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_bg.upgrade() {
                        u.set_busy(false);
                        match res {
                            Ok((can, n)) => {
                                u.set_indexed_players(count_indexed_players(&db_bg));
                                u.set_status_text(format!("Updated {can} ({n} matches)").into());
                                load_player_into_dossier(&u, &db_bg, &can, &media_bg, &rt_bg);
                            }
                            Err(e) => u.set_status_text(format!("Refresh failed: {e}").into()),
                        }
                    }
                });
            });
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_toggle_player_shortlist(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let cur = u.get_d_shortlisted();
                let pos = u.get_d_pos().to_string();
                if toggle_shortlist(&db_c, &uname, cur, &pos) {
                    u.set_d_shortlisted(!cur);
                } else {
                    u.set_status_text("Shortlist unchanged. Check player identity and database access.".into());
                }
                refresh_shortlist_ui(&u, &db_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_remove_shortlist(move |uname| {
            let removed=toggle_shortlist(&db_c, &uname, true, "");
            if let Some(u) = ui_w.upgrade() {
                if !removed { u.set_status_text("Shortlist entry retained. Check its identity.".into()); }
                refresh_shortlist_ui(&u, &db_c);
            }
        });
    }

    // Each table selects its own league. Choosing the other table swaps them.
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_select_league_slot(move |slot, slug| {
            let Some(u)=ui_w.upgrade() else{return};
            let (left,right)=(u.get_selected_league_slug(),u.get_selected_league2_slug());
            if (slot==0 && slug==right) || (slot==1 && slug==left) {
                load_competitions_dual_ui(&u,&db_c,&right,&left);
            }else if slot==0{
                load_competitions_dual_ui(&u,&db_c,&slug,&right);
            }else{
                load_competitions_dual_ui(&u,&db_c,&left,&slug);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_sort_table(move |col| {
            if let Some(u) = ui_w.upgrade() {
                let cur = u.get_tbl_sort_col().to_string();
                if cur == col.as_str() {
                    u.set_tbl_sort_asc(!u.get_tbl_sort_asc());
                } else {
                    u.set_tbl_sort_col(col.clone());
                    u.set_tbl_sort_asc(col.as_str() == "pos" || col.as_str() == "team");
                }
                let s1 = u.get_selected_league_slug().to_string();
                let s2 = u.get_selected_league2_slug().to_string();
                load_competitions_dual_ui(&u, &db_c, &s1, &s2);
            }
        });
    }
    // Ctrl+F Quick-Jump Search Palette callbacks
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_quick_search(move |q| {
            if let Some(u) = ui_w.upgrade() {
                let hits: Vec<QuickHitItem> = league_analytics::quick_search(&db_c, &q)
                    .into_iter()
                    .map(|h| QuickHitItem {
                        kind: h.kind.into(),
                        title: h.title.into(),
                        subtitle: h.subtitle.into(),
                        key: h.key.into(),
                        extra: h.extra.into(),
                    })
                    .collect();
                u.set_quick_hits(ModelRc::new(VecModel::from(hits)));
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_quick_jump(move |kind, key, extra| {
            if let Some(u) = ui_w.upgrade() {
                match kind.as_str() {
                    "PLAYER" => {
                        let pos_opt = if extra.is_empty() { None } else { Some(extra.as_str()) };
                        load_scoped_player(&u, &db_c, &key, pos_opt, "ALL", &media_c, &rt_c);
                        u.set_dossier_open(true);
                    }
                    "CLUB" => {
                        u.set_active_tab(4);
                        u.set_club_query(key.clone());
                        load_club_into_ui(&u, &db_c, &key, &media_c, &rt_c);
                    }
                    "LEAGUE" => {
                        u.set_active_tab(1);
                        let other = u.get_selected_league2_slug().to_string();
                        load_competitions_dual_ui(&u, &db_c, &key, &other);
                    }
                    _ => {}
                }
            }
        });
    }
    // Clubs callbacks
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_load_club(move |cq| {
            if let Some(u) = ui_w.upgrade() {
                load_club_into_ui(&u, &db_c, &cq, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sort_club_squad(move |col| {
            if let Some(u) = ui_w.upgrade() {
                let cur = u.get_club_sort_col().to_string();
                if cur == col.as_str() {
                    u.set_club_sort_asc(!u.get_club_sort_asc());
                } else {
                    u.set_club_sort_col(col);
                    u.set_club_sort_asc(false);
                }
                let cname = u.get_club_slug().to_string();
                load_club_into_ui(&u, &db_c, &cname, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sync_club_squad(move |slug| {
            let sl = slug.to_string();
            if let Some(u) = ui_w.upgrade() {
                u.set_busy(true);
                u.set_status_text(format!("Syncing {sl} squad...").into());
            }
            let db_bg = db_c.clone();
            let ui_bg = ui_w.clone();
            let media_bg = Arc::clone(&media_c);
            let rt_bg = Arc::clone(&rt_c);
            rt_c.spawn(async move {
                let res = vpg_api::hydrate_club_roster(&db_bg, &sl, 22).await;
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_bg.upgrade() {
                        u.set_busy(false);
                        match res {
                            Ok(cnt) => {
                                u.set_indexed_players(count_indexed_players(&db_bg));
                                u.set_status_text(format!("Synced {cnt} players for {sl}").into());
                                load_club_into_ui(&u, &db_bg, &sl, &media_bg, &rt_bg);
                            }
                            Err(e) => u.set_status_text(format!("Squad sync failed: {e}").into()),
                        }
                    }
                });
            });
        });
    }

    // A close request gets one more chance to commit any failed edit.
    {
        let w = ui.as_weak();
        ui.window().on_close_requested(move || {
            if let Some(u) = w.upgrade() {
                if u.get_sq_unsaved() { u.invoke_sq_retry(); }
                if u.get_sq_unsaved() {
                    u.set_sq_close_blocked(true);
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
            }
            slint::CloseRequestResponse::HideWindow
        });
        let w = ui.as_weak();
        ui.on_sq_close(move |discard| {
            if let Some(u) = w.upgrade() {
                if !discard { u.invoke_sq_retry(); }
                if discard || !u.get_sq_unsaved() { let _ = u.hide(); }
            }
        });
    }

    // ==================== SQUAD PLANNER CALLBACKS ====================
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        ui.on_sq_retry(move || {
            if let Some(u)=ui_w.upgrade(){
                let key=u.get_sq_plan_key();
                let slot=u.get_sq_selected_slot();
                persist_squad(&u,&db_c,&key,&sq_c.borrow(),&slot);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_set_plan(move |plan_key| {
            if let Some(u)=ui_w.upgrade() {
                if u.get_sq_unsaved() && !persist_squad(&u,&db_c,&u.get_sq_plan_key(),
                        &sq_c.borrow(),&u.get_sq_selected_slot()){return;}
                let loaded=load_squad_plan_key(&db_c,&plan_key);
                if loaded.formation.is_empty(){
                    u.set_status_text("Could not load squad".into());
                    return;
                }
                u.set_sq_plan_key(plan_key.clone());
                *sq_c.borrow_mut()=loaded;
                let sel=u.get_sq_selected_slot().to_string();
                populate_squad_ui(&u,&db_c,&sq_c.borrow(),&sel,&media_c,&rt_c);
                remember_slot(&u,&db_c,&plan_key,&u.get_sq_selected_slot());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_set_formation(move |form| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let mut sq = sq_c.borrow_mut();
                squad::remap(&mut sq,&form);
                let sel = u.get_sq_selected_slot().to_string();
                populate_squad_ui(&u, &db_c, &sq, &sel, &media_c, &rt_c);
                persist_squad(&u,&db_c,&pkey,&sq,&u.get_sq_selected_slot());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_select_slot(move |slot_id, open_info| {
            if let Some(u) = ui_w.upgrade() {
                let sq = sq_c.borrow();
                populate_squad_ui(&u, &db_c, &sq, &slot_id, &media_c, &rt_c);
                remember_slot(&u,&db_c,&u.get_sq_plan_key(),&slot_id);
                if open_info {
                    if let Some(uname) = sq.starters.get(slot_id.as_str()) {
                        let cleaned = slot_id.trim().trim_end_matches(|c: char| c.is_ascii_digit()).to_uppercase();
                        let norm = db::norm_pos_group(&cleaned);
                        let role = if !norm.is_empty() { norm } else { "ALL" };
                        load_player_into_dossier_pos(&u, &db_c, uname, Some(role), &media_c, &rt_c);
                    }
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_drop_swap(move |from_slot, drop_x, drop_y| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let mut sq = sq_c.borrow_mut();
                let slots = formation_slots(&sq.formation);
                // Find closest pitch slot to drop coordinates (normalized 0..1)
                let mut best: Option<(&str, f32)> = None;
                for sl in &slots {
                    let dx = sl.x - drop_x;
                    let dy = sl.y - drop_y;
                    let dist = (dx * dx + dy * dy).sqrt();
                    if dist < 0.17 && best.map(|b| dist < b.1).unwrap_or(true) {
                        best = Some((sl.slot_id, dist));
                    }
                }
                if let Some((target_slot, _)) = best {
                    if target_slot != from_slot.as_str() {
                        let a = sq.starters.remove(from_slot.as_str());
                        let b = sq.starters.remove(target_slot);
                        if let Some(pa) = a {
                            sq.starters.insert(target_slot.to_string(), pa);
                        }
                        if let Some(pb) = b {
                            sq.starters.insert(from_slot.to_string(), pb);
                        }
                        persist_squad(&u,&db_c,&pkey,&sq,target_slot);
                        populate_squad_ui(&u, &db_c, &sq, target_slot, &media_c, &rt_c);
                    }
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        ui.on_sq_set_pool_mode(move |mode| {
            if let Some(u) = ui_w.upgrade() {
                u.set_sq_pool_mode(mode);
                let sel = u.get_sq_selected_slot().to_string();
                let q = u.get_sq_search_query().to_string();
                let pg = u.get_sq_selected_pos_group().to_string();
                populate_squad_search(&u, &db_c, &sq_c.borrow(), &sel, &q, &pg);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        ui.on_sq_search_changed(move |q| {
            if let Some(u) = ui_w.upgrade() {
                let sel = u.get_sq_selected_slot().to_string();
                let pg = u.get_sq_selected_pos_group().to_string();
                populate_squad_search(&u, &db_c, &sq_c.borrow(), &sel, &q, &pg);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_assign_starter(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let slot = u.get_sq_selected_slot().to_string();
                let mut sq = sq_c.borrow_mut();
                // Remove player if already starting in another slot to prevent duplicates
                let dup_keys: Vec<String> = sq
                    .starters
                    .iter()
                    .filter(|(_, v)| v.eq_ignore_ascii_case(&uname))
                    .map(|(k, _)| k.clone())
                    .collect();
                for k in dup_keys {
                    sq.starters.remove(&k);
                }
                sq.starters.insert(slot.clone(), uname.to_string());
                if let Some(bl) = sq.backups.get_mut(&slot) {
                    bl.retain(|x| !x.eq_ignore_ascii_case(&uname));
                }
                persist_squad(&u,&db_c,&pkey,&sq,&slot);
                populate_squad_ui(&u, &db_c, &sq, &slot, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_add_backup(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let slot = u.get_sq_selected_slot().to_string();
                let mut sq = sq_c.borrow_mut();
                let entry = sq.backups.entry(slot.clone()).or_default();
                if !entry.iter().any(|x| x.eq_ignore_ascii_case(&uname)) {
                    entry.push(uname.to_string());
                }
                persist_squad(&u,&db_c,&pkey,&sq,&slot);
                populate_squad_ui(&u, &db_c, &sq, &slot, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_promote_backup(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let slot = u.get_sq_selected_slot().to_string();
                let mut sq = sq_c.borrow_mut();
                sq.starters.retain(|other,name|other==&slot || !name.eq_ignore_ascii_case(&uname));
                let prev = sq.starters.insert(slot.clone(), uname.to_string());
                let bl = sq.backups.entry(slot.clone()).or_default();
                bl.retain(|x| !x.eq_ignore_ascii_case(&uname));
                if let Some(old_st) = prev {
                    if !old_st.eq_ignore_ascii_case(&uname) {
                        bl.insert(0, old_st);
                    }
                }
                persist_squad(&u,&db_c,&pkey,&sq,&slot);
                populate_squad_ui(&u, &db_c, &sq, &slot, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_remove_backup(move |uname| {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let slot = u.get_sq_selected_slot().to_string();
                let mut sq = sq_c.borrow_mut();
                if let Some(bl) = sq.backups.get_mut(&slot) {
                    bl.retain(|x| !x.eq_ignore_ascii_case(&uname));
                }
                persist_squad(&u,&db_c,&pkey,&sq,&slot);
                populate_squad_ui(&u, &db_c, &sq, &slot, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_clear_slot(move || {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let slot = u.get_sq_selected_slot().to_string();
                let mut sq = sq_c.borrow_mut();
                sq.starters.remove(&slot);
                persist_squad(&u,&db_c,&pkey,&sq,&slot);
                populate_squad_ui(&u, &db_c, &sq, &slot, &media_c, &rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let sq_c = Rc::clone(&sq_state);
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        ui.on_sq_autofill_club(move || {
            if let Some(u) = ui_w.upgrade() {
                let pkey = u.get_sq_plan_key().to_string();
                let sel = u.get_sq_selected_slot().to_string();
                let club = {
                    let sq_c = u.get_sq_club_slug().to_string();
                    if !sq_c.is_empty() { sq_c } else { u.get_club_slug().to_string() }
                };
                if club.is_empty() {
                    u.set_status_text("Search and select a team in the Squad Planner first".into());
                    return;
                }
                let mut sq=sq_c.borrow_mut();
                squad::fill_gaps(&db_c,&club,&mut sq);
                persist_squad(&u,&db_c,&pkey,&sq,&sel);
                populate_squad_ui(&u,&db_c,&sq,&sel,&media_c,&rt_c);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_sq_club_search(move |q| {
            if let Some(u) = ui_w.upgrade() {
                let needle = q.trim().to_lowercase();
                if needle.is_empty() {
                    u.set_sq_club_results(ModelRc::new(VecModel::from(Vec::<SharedString>::new())));
                    return;
                }
                let matches: Vec<SharedString> = db::list_club_names(&db_c)
                    .into_iter()
                    .filter(|name| name.to_lowercase().contains(&needle))
                    .take(5)
                    .map(SharedString::from)
                    .collect();
                u.set_sq_club_results(ModelRc::new(VecModel::from(matches)));
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_sq_select_club(move |club_input| {
            if let Some(u) = ui_w.upgrade() {
                let trimmed = club_input.trim().to_string();
                if trimmed.is_empty() {
                    u.set_sq_club_slug("".into());
                    u.set_sq_club_name("".into());
                    u.set_sq_club_results(ModelRc::new(VecModel::from(Vec::<SharedString>::new())));
                    return;
                }
                let dossier = get_club_dossier(&db_c, &trimmed);
                let resolved_name = if dossier.team_name.is_empty() { trimmed.clone() } else { dossier.team_name };
                let resolved_slug = if dossier.team_slug.is_empty() { trimmed } else { dossier.team_slug };
                u.set_sq_club_slug(resolved_slug.into());
                u.set_sq_club_name(resolved_name.clone().into());
                u.set_sq_club_query(resolved_name.into());
                u.set_sq_club_results(ModelRc::new(VecModel::from(Vec::<SharedString>::new())));
                let q = u.get_sq_search_query();
                u.invoke_sq_search_changed(q);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        
        ui.on_sq_diagnostic_scout(move |preset| {
            if let Some(u) = ui_w.upgrade() {
                let p = preset.trim().to_string();
                if p.is_empty() {
                    return;
                }
                u.set_active_tab(3);
                u.set_adv_filters_open(true);
                scouting_search::preset(&u,&p);
                u.set_scout_query("".into());
                u.set_quick_filters(true);
                let cur_club = u.get_club_name().to_string();
                u.set_f_exclude_club(cur_club.into());
                u.invoke_refresh_scouting();
            }
        });
    }

    // ==================== 2-PLAYER COMPARISON CALLBACKS ====================
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        let cmp_a_c = Arc::clone(&cmp_a);
        let cmp_b_c = Arc::clone(&cmp_b);
        ui.on_start_compare(move |uname_a| {
            let Some(u) = ui_w.upgrade() else { return };
            let ua = uname_a.trim().to_string();
            if ua.is_empty() {
                return;
            }
            *cmp_a_c.lock().unwrap() = ua.clone();
            let current=u.get_d_selected_pos();
            let role=if current=="ALL" {u.get_d_pos().to_string()}else{current.to_string()};
            let league=u.get_d_league_slug();
            u.set_cmp_league(if league.is_empty(){"ALL".into()}else{league.clone()});
            let default_b=u.get_d_similar().row_data(0).map(|r|r.username.to_string()).or_else(||{
                let flt=ScoutFilter{season:u.get_d_season().to_string(),min_apps:4,..Default::default()};
                search_players_filtered(&db_c,"",&role,&league,"apps",false,&flt,3)
                    .into_iter().find(|p|!p.username.eq_ignore_ascii_case(&ua)).map(|p|p.username)
            });
            let Some(default_b)=default_b else{
                u.set_status_text("No other player has a comparable role sample.".into());
                return;
            };
            *cmp_b_c.lock().unwrap()=default_b.clone();
            let period=u.get_d_season();
            populate_compare_ui(&u,&db_c,&ua,&default_b,(!period.is_empty()).then_some(period.as_str()),Some(&role),&media_c,&rt_c);
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        let cmp_a_c = Arc::clone(&cmp_a);
        let cmp_b_c = Arc::clone(&cmp_b);
        ui.on_set_compare_b(move |raw_b| {
            let ub = raw_b.trim().to_string();
            if ub.is_empty() {
                return;
            }
            let ua = cmp_a_c.lock().unwrap().clone();
            if ua.is_empty() {
                return;
            }
            if let Some(u) = ui_w.upgrade() {
                if ua.eq_ignore_ascii_case(&ub){u.set_status_text("Choose another player to compare.".into());return;}
                if populate_compare_ui(&u,&db_c,&ua,&ub,Some(&u.get_cmp_season()),Some(&u.get_cmp_pos()),&media_c,&rt_c) {
                    *cmp_b_c.lock().unwrap() = ub;
                    return;
                }
                u.set_busy(true);
                u.set_status_text(format!("Fetching {ub} from VPG for comparison...").into());
            }
            let db_bg = db_c.clone();
            let ui_bg = ui_w.clone();
            let media_bg = Arc::clone(&media_c);
            let rt_bg = Arc::clone(&rt_c);
            let cmp_b_bg = Arc::clone(&cmp_b_c);
            rt_c.spawn(async move {
                let res = vpg_api::hydrate_player_from_vpg(&db_bg, &ub, 4).await;
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_bg.upgrade() {
                        u.set_busy(false);
                        match res {
                            Ok((can_b, _)) => {
                                u.set_indexed_players(count_indexed_players(&db_bg));
                                u.set_status_text(format!("Comparing {ua} vs {can_b}").into());
                                *cmp_b_bg.lock().unwrap() = can_b.clone();
                                populate_compare_ui(&u,&db_bg,&ua,&can_b,Some(&u.get_cmp_season()),Some(&u.get_cmp_pos()),&media_bg,&rt_bg);
                            }
                            Err(e) => u.set_status_text(format!("Compare lookup failed: {e}").into()),
                        }
                    }
                });
            });
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        let cmp_a_c = Arc::clone(&cmp_a);
        let cmp_b_c = Arc::clone(&cmp_b);
        ui.on_set_compare_pos(move |pos| {
            let Some(u) = ui_w.upgrade() else { return };
            let ua = cmp_a_c.lock().unwrap().clone();
            let ub = cmp_b_c.lock().unwrap().clone();
            if ua.is_empty() || ub.is_empty() {
                return;
            }
            let cur_season = u.get_cmp_season().to_string();
            populate_compare_ui(&u, &db_c, &ua, &ub, Some(&cur_season), Some(&pos), &media_c, &rt_c);
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let media_c = Arc::clone(&media);
        let rt_c = Arc::clone(&rt);
        let cmp_a_c = Arc::clone(&cmp_a);
        let cmp_b_c = Arc::clone(&cmp_b);
        ui.on_set_compare_season(move |season| {
            let Some(u) = ui_w.upgrade() else { return };
            let ua = cmp_a_c.lock().unwrap().clone();
            let ub = cmp_b_c.lock().unwrap().clone();
            if ua.is_empty() || ub.is_empty() {
                return;
            }
            let cur_pos = u.get_cmp_pos().to_string();
            populate_compare_ui(&u, &db_c, &ua, &ub, Some(&season), Some(&cur_pos), &media_c, &rt_c);
        });
    }
    {
        let w=ui.as_weak();
        let db=db_path.clone();
        let media=media.clone();
        let runtime=rt.clone();
        ui.on_set_compare_league(move |index|{
            let Some(u)=w.upgrade() else{return};
            let Some(slug)=u.get_scout_league_codes().row_data(index as usize) else{return};
            let previous=u.get_cmp_league();
            u.set_cmp_league(slug);
            if !populate_compare_ui(&u,&db,&u.get_cmp_name_a(),&u.get_cmp_name_b(),
                Some(&u.get_cmp_season()),Some(&u.get_cmp_pos()),&media,&runtime){
                u.set_cmp_league(previous);
                u.set_status_text("Could not load this comparison.".into());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let rt_c = Arc::clone(&rt);
        ui.on_sq_live_add_starter(move |raw_q| {
            let q = raw_q.trim().to_string();
            if q.is_empty() {
                return;
            }
            if let Some(u) = ui_w.upgrade() {
                if db::get_player_summary(&db_c,&q).is_some() {
                    u.invoke_sq_assign_starter(q.into());
                    return;
                }
                u.set_busy(true);
                u.set_status_text(format!("Fetching {q} from VPG...").into());
            }
            let db_bg = db_c.clone();
            let ui_bg = ui_w.clone();
            rt_c.spawn(async move {
                let res = vpg_api::hydrate_player_from_vpg(&db_bg, &q, 4).await;
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = ui_bg.upgrade() {
                        u.set_busy(false);
                        match res {
                            Ok((canonical, saved)) => {
                                u.set_indexed_players(count_indexed_players(&db_bg));
                                u.set_status_text(format!("Fetched {canonical} ({saved} matches)").into());
                                u.invoke_sq_assign_starter(canonical.into());
                            }
                            Err(e) => u.set_status_text(format!("Not found: {e}").into()),
                        }
                    }
                });
            });
        });
    }

    // ==================== MATCH ROOM CALLBACKS + 60FPS RADAR TIMER ====================
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_open_opposing_review(move || {
            let ms=ms_c.borrow();
            let Some(run)=ms.run.as_ref() else { return };
            let Some(expected)=run.opposing_review else { return };
            let path=run.run_dir.join("pair-review.html");
            let valid=path.metadata().is_ok_and(|m|m.is_file() && m.len()<=8*1024*1024)
                && std::fs::read(&path).is_ok_and(|raw|crc32fast::hash(&raw)==expected);
            if !valid || std::process::Command::new("explorer.exe").arg(path).spawn().is_err() {
                if let Some(u)=ui_w.upgrade(){
                    u.set_status_text("The broadcast comparison has changed or is unavailable.".into());
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_open_pitch_review(move || {
            let ms=ms_c.borrow();
            let Some(run)=ms.run.as_ref() else {return};
            let path=std::fs::read(run.run_dir.join("match_analysis.json")).ok()
                .and_then(|b|review::active(&run.run_dir,crc32fast::hash(&b)));
            if let Some(dir)=path.filter(|p|Some(p)==run.pitch_review.as_ref()) {
                if std::env::current_exe().and_then(|exe|std::process::Command::new(exe)
                    .arg("--review").arg(dir).spawn()).is_ok(){return}
            }
            if let Some(u)=ui_w.upgrade(){
                u.set_status_text("Pitch replay changed or is unavailable. Reopen this match.".into());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_open_lineup_review(move || {
            let ms = ms_c.borrow();
            let Some(run) = ms.run.as_ref().filter(|run| run.lineup_review) else { return };
            let path = run.run_dir.join("lineup.html");
            if !path.is_file() || std::process::Command::new("explorer.exe").arg(path).spawn().is_err() {
                if let Some(u) = ui_w.upgrade() {
                    u.set_status_text("Could not open this match's lineup review.".into());
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        let rdir = runs_dir.clone();
        let rt=Arc::clone(&rt);
        let loading=Arc::new(Mutex::new(()));
        let generation=Arc::new(std::sync::atomic::AtomicU64::new(0));
        ui.on_select_run(move |idx| {
            let Some(u) = ui_w.upgrade() else { return };
            let Some(rid)=u.get_run_ids().row_data(idx as usize) else{return};
            let rid=rid.to_string();
            let stamp=generation.fetch_add(1,Ordering::SeqCst)+1;
            let (send,recv)=std::sync::mpsc::sync_channel(1);
            let mut ms=ms_c.borrow_mut();
            ms.run=None;
            ms.pending=Some(recv);
            ms.last_draw=None;
            ms.last_vod_idx=None;
            ms.cur_t=0.;
            ms.arrows.clear();
            u.set_playing(false);
            u.set_match_title("Opening match…".into());
            u.set_match_progress(0.);
            u.set_match_time_label("".into());
            u.set_match_events(ModelRc::default());
            u.set_metric_gklock("".into());
            u.set_metric_xg("".into());
            u.set_metric_vaep("".into());
            u.set_metric_ppda("".into());
            u.set_metric_packing("".into());
            u.set_metric_hull("".into());
            u.set_metric_rd("".into());
            u.set_metric_stagger("".into());
            u.set_match_motifs(ModelRc::default());
            u.set_track_summaries(ModelRc::default());
            u.set_pitch_image(Image::default());
            u.set_vod_image(Image::default());
            u.set_vod_box_count(0);
            u.set_vod_hud_names("".into());
            u.set_opposing_available(false);
            u.set_lineup_available(false);
            u.set_pitch_review_available(false);
            u.set_clip_review("".into());
            let (generation,loading,dir)=(generation.clone(),loading.clone(),rdir.clone());
            rt.spawn_blocking(move||{
                let _lock=loading.lock().unwrap_or_else(|e|e.into_inner());
                if generation.load(Ordering::SeqCst)==stamp {let _=send.send(load_run(&dir,&rid));}
            });
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_seek_match(move |frac| {
            let Some(u) = ui_w.upgrade() else { return };
            let mut ms = ms_c.borrow_mut();
            if let Some(run) = &ms.run {
                ms.cur_t = (frac.clamp(0.0, 1.0) as f64) * run.duration_s;
                u.set_match_progress(frac.clamp(0.0, 1.0));
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_set_speed(move |spd| {
            if let Some(u) = ui_w.upgrade() {
                u.set_playback_speed(spd);
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_play(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_playing(!u.get_playing());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_hull(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_hull(!u.get_show_hull());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_backline(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_backline(!u.get_show_backline());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_toggle_vod_overlay(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_vod_overlay(!u.get_show_vod_overlay());
                ms_c.borrow_mut().last_vod_idx = None;
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_pitch_ctrl(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_pitch_ctrl(!u.get_show_pitch_ctrl());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_pass_net(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_pass_net(!u.get_show_pass_net());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        ui.on_toggle_runs(move || {
            if let Some(u) = ui_w.upgrade() {
                u.set_show_runs(!u.get_show_runs());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_set_event_filter(move |f| {
            if let Some(u) = ui_w.upgrade() {
                u.set_event_filter(f);
                if let Some(run) = &ms_c.borrow().run {
                    sync_events_filtered(&u, run);
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_set_event_query(move |q| {
            if let Some(u) = ui_w.upgrade() {
                u.set_event_query(q);
                if let Some(run) = &ms_c.borrow().run {
                    sync_events_filtered(&u, run);
                }
            }
        });
    }
    private::install(&ui, &runs_dir, Arc::clone(&rt));
    {
        let ms_c = Rc::clone(&match_state);
        ui.on_add_arrow(move |x0, y0, x1, y1| {
            if (x1 - x0).hypot(y1 - y0) > 0.02 {
                ms_c.borrow_mut().arrows.push(Arrow { x0, y0, x1, y1 });
            }
        });
    }
    {
        let ms_c = Rc::clone(&match_state);
        ui.on_clear_arrows(move || {
            let mut ms=ms_c.borrow_mut();
            ms.arrows.clear();
            ms.last_draw=None;
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_request_clip_review(move || {
            let Some(u) = ui_w.upgrade() else { return };
            let ms = ms_c.borrow();
            if let Some(run) = &ms.run {
                u.set_clip_review(generate_clip_review(run, ms.cur_t).into());
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let ms_c = Rc::clone(&match_state);
        ui.on_jump_to_time(move |t_sec| {
            let Some(u) = ui_w.upgrade() else { return };
            let mut ms = ms_c.borrow_mut();
            ms.cur_t = t_sec as f64;
            if let Some(run) = &ms.run {
                if run.duration_s > 0.0 {
                    u.set_match_progress((ms.cur_t / run.duration_s).clamp(0.0, 1.0) as f32);
                }
            }
        });
    }

    // The timer is stopped outside Match Room. Time follows the monotonic
    // clock, independent of render speed. Paused frames only redraw on change.
    {
        let ui_w=ui.as_weak();
        let ms_c=Rc::clone(&match_state);
        let last=last_pulse.clone();
        radar_timer.start(TimerMode::Repeated,Duration::from_millis(33),move||{
            let Some(u)=ui_w.upgrade()else{return};
            let now=Instant::now();
            let elapsed=now.duration_since(last.replace(now)).as_secs_f64();
            if u.get_active_tab()!=0{return;}
            let mut ms=ms_c.borrow_mut();
            if let Some(recv)=&ms.pending {
                let ready=match recv.try_recv(){
                    Ok(run)=>run,
                    Err(std::sync::mpsc::TryRecvError::Disconnected)=>None,
                    Err(std::sync::mpsc::TryRecvError::Empty)=>return,
                };
                ms.pending=None;
                ms.run=ready;
                if let Some(run)=&ms.run{
                    ms.cur_t=ms.cur_t.clamp(0.,run.duration_s.max(0.));
                    sync_match_meta(&u,&mut ms);
                }else{u.set_match_title("Could not read the selected replay".into());return;}
            }
            let playing = u.get_playing();
            let spd = u.get_playback_speed() as f64;
            let show_hull = u.get_show_hull();
            let show_bl = u.get_show_backline();
            let show_vod_ov = u.get_show_vod_overlay();
            let show_pc = u.get_show_pitch_ctrl();
            let show_pn = u.get_show_pass_net();
            let show_runs = u.get_show_runs();

            let dur_opt = ms.run.as_ref().and_then(|r| if r.frames.is_empty() { None } else { Some(r.duration_s) });
            let Some(duration_s) = dur_opt else { return };
            if playing && duration_s>0. {
                if elapsed<2. {ms.cur_t=(ms.cur_t+elapsed*spd).rem_euclid(duration_s);}
            }
            let t = ms.cur_t.clamp(0.,duration_s.max(0.));
            let key=(t.to_bits(),[show_hull,show_bl,show_vod_ov,show_pc,show_pn,show_runs,u.get_smooth_radar()],ms.arrows.len());
            if ms.last_draw==Some(key){return;}
            ms.last_draw=Some(key);
            let mut new_vod_idx: Option<Option<usize>> = None;
            if let Some(run) = &ms.run {
                let idx = run
                    .frames
                    .partition_point(|f| f.t <= t)
                    .saturating_sub(1);
                let motion = u.get_smooth_radar().then(||playback::sample(&run.frames,&run.playback,idx,t));
                let fr = &run.frames[idx];
                let (ball,trail) = playback::ball_at(&run.frames,&run.ball_playback,idx,t,motion.is_some());
                let pc_opt = if show_pc && !run.pitch_control.is_empty() {
                    run.pitch_control.partition_point(|p|p.t<=t).checked_sub(1)
                        .map(|pidx|run.pitch_control[pidx].grid.as_slice())
                } else {
                    None
                };
                let pn_opt = if show_pn {
                    Some((run.pass_nodes.as_slice(), run.pass_edges.as_slice()))
                } else {
                    None
                };
                let active_runs: Vec<&runs::OffBallRunRec> = if show_runs {
                    run.offball_runs
                        .iter()
                        .filter(|r| t >= r.t - 0.5 && t <= r.t + r.duration_s + 1.2)
                        .collect()
                } else {
                    vec![]
                };
                let (img, hull) = render_radar_frame(
                    Some(fr),
                    ball,
                    motion.as_ref(),
                    &trail,
                    &ms.arrows,
                    show_hull,
                    show_bl,
                    pc_opt,
                    pn_opt,
                    &active_runs,
                    840,
                    540,
                );
                u.set_pitch_image(img);
                u.set_match_time_label(format!("{} / {}", format_mmss(t), format_mmss(duration_s)).into());
                if duration_s > 0.0 {
                    u.set_match_progress((t / duration_s).clamp(0.0, 1.0) as f32);
                }
                u.set_metric_rd(format!("{}", fr.rest_def).into());
                u.set_metric_stagger(format!("{:.1} m", fr.stagger_m).into());
                u.set_metric_hull(if hull.is_empty() { "".into() } else { hull.into() });

                let sample=run.vod_frames.partition_point(|vf|vf.t<=t).checked_sub(1)
                    .filter(|&i|t-run.vod_frames[i].t<=0.4);
                if ms.last_vod_idx!=sample || ms.last_vod_overlay!=show_vod_ov {
                    let frame=sample.and_then(|i|{
                        let vf=&run.vod_frames[i];
                        let bytes=std::fs::read(run.run_dir.join("frames").join(&vf.f)).ok()?;
                        let image=render_vod_frame_with_overlay(&bytes,&vf.b,show_vod_ov)?;
                        Some((vf,image))
                    });
                    if let Some((vf,image))=frame {
                        u.set_vod_image(image);
                        u.set_vod_box_count(vf.b.len() as i32);
                        u.set_vod_hud_names([vf.ln.as_str(),vf.rn.as_str()].into_iter()
                            .filter(|s|!s.is_empty()).collect::<Vec<_>>().join(" / ").into());
                    }else{
                        u.set_vod_image(Image::default());
                        u.set_vod_box_count(0);
                        u.set_vod_hud_names("".into());
                    }
                    new_vod_idx=Some(sample);
                }
            }
            if let Some(vidx) = new_vod_idx {
                ms.last_vod_idx = vidx;
                ms.last_vod_overlay = show_vod_ov;
            }
        });
    }

    radar_timer.stop();

    // ==================== AUTOMATED LEAGUE TRACKER & COLLAPSIBLE VOD QUEUE ====================
    let queue_auto_enabled = Arc::new(AtomicBool::new(false));
    {
        let report = locate_ai_work_root().join("siege-studio/validation/review.html");
        ui.set_review_available(report.is_file());
        let weak = ui.as_weak();
        ui.on_open_evidence_review(move || {
            if !report.is_file() || std::process::Command::new("explorer.exe").arg(&report).spawn().is_err() {
                if let Some(u) = weak.upgrade() {
                    u.set_status_text("Could not open the local pilot report.".into());
                }
            }
        });
    }
    let queue_shutdown = Arc::new(AtomicBool::new(false));
    let queue_scan_trigger = Arc::new(AtomicBool::new(!warm));
    let request_db=scouting_queue::library(&db_path);
    scouting_queue::refresh(&ui,&request_db);
    if ui.get_pending_reports()>0{ui.set_report_status("Restoring queued scouting requests…".into());}
    {
        let path=request_db.clone();
        let weak=ui.as_weak();
        ui.on_cancel_import(move|id|{
            let Some(u)=weak.upgrade()else{return};
            let msg=if scouting_queue::cancel(&path,id).unwrap_or_default() {"Waiting request cancelled."}else{"The job already started or finished."};
            u.set_report_status(msg.into());
            scouting_queue::refresh(&u,&path);
            u.invoke_refresh_history();
        });
        let path=request_db.clone();
        let weak=ui.as_weak();
        ui.on_retry_import(move|id|{
            let Some(u)=weak.upgrade()else{return};
            let msg=match scouting_queue::retry(&path,id){Ok(_)=>"Retry queued.",Err(s)=>s};
            u.set_report_status(msg.into());
            scouting_queue::refresh(&u,&path);
            u.invoke_refresh_history();
        });
    }
    {
        let queue_db=request_db.clone();
        let weak=ui.as_weak();
        ui.on_import_broadcast(move |mid,vod,start,duration,home,away| {
            let Some(u)=weak.upgrade() else {return};
            match scouting_queue::broadcast(&queue_db,&[&mid,&vod,&start,&duration,&home,&away]) {
                Ok(job)=>{
                    scouting_queue::refresh(&u,&queue_db);
                    u.set_report_status(format!("{} queued. View progress in Jobs.",job.label()).into());
                    u.invoke_refresh_history();
                },
                Err(msg)=>u.set_report_status(msg.into()),
            }
        });
    }
    {
        let queue_db=request_db.clone();
        let weak=ui.as_weak();
        ui.on_import_replay(move |text| {
            let Some(u)=weak.upgrade() else {return};
            let path=PathBuf::from(text.trim().trim_matches('"'));
            if !path.is_absolute() || !path.join("manifest.json").is_file() || !path.join("timeline.json").is_file() {
                u.set_report_status("Choose an absolute replay folder containing manifest.json and timeline.json.".into());
                return
            }
            match scouting_queue::enqueue(&queue_db,Some(path)) {
                Ok(_)=>scouting_queue::refresh(&u,&queue_db),
                Err(msg)=>{u.set_report_status(msg.into());return}
            }
            u.set_report_status("Replay queued. Checking source measurements and fixture lineup…".into());
        });
        let weak=ui.as_weak();
        let controls=db_path.with_file_name("scouting-validation");
        ui.on_control_assessment(move || {
            if let Ok(id)=std::fs::read_to_string(controls.join("latest.txt")) {
                let id=id.trim();
                if id.len()==64 && id.bytes().all(|b|b.is_ascii_hexdigit()) {
                    let path=controls.join(id).join("review.html");
                    if path.is_file() && std::process::Command::new("explorer.exe").arg(path).spawn().is_ok() {return}
                }
            }
            if let Some(u)=weak.upgrade(){u.set_report_status("No control sample ready. Refresh reports with both halves and a final clock.".into());}
        });
        let weak=ui.as_weak();
        let base=db_path.with_file_name("scouting-blind");
        ui.on_blind_assessment(move || {
            if let Ok(id)=std::fs::read_to_string(base.join("active.txt")) {
                let id=id.trim();
                if id.len()==64 && id.bytes().all(|b|b.is_ascii_hexdigit()) {
                    let path=base.join(id).join("index.html");
                    if path.is_file() && std::process::Command::new("explorer.exe").arg(path).spawn().is_ok() {return}
                }
            }
            if let Some(u)=weak.upgrade(){u.set_report_status("No assessment ready. Refresh trials first.".into());}
        });
    }
    {
        let queue_db=request_db.clone();
        let weak = ui.as_weak();
        ui.on_refresh_reports(move || {
            if let Some(u) = weak.upgrade() {
                    match scouting_queue::enqueue(&queue_db,None) {
                    Ok(_)=>{scouting_queue::refresh(&u,&queue_db);u.set_report_status("Local report refresh queued.".into())},
                    Err(msg)=>u.set_report_status(msg.into())
                }
            }
        });
        let weak=ui.as_weak();
        let path=db_path.clone();
        ui.on_recruitment(move || {
            if modern {
                if let Some(u)=weak.upgrade() {
                    u.set_appearances_visible(false);
                    u.set_dossier_open(false);
                    u.set_active_tab(3);
                    u.set_f_video(true);
                    u.invoke_refresh_scouting();
                }
                return;
            }
            if scouting_videos::directory(&path,None){return}
            if let Some(u)=weak.upgrade(){
                u.set_report_status("Refresh reports to create the scouting directory.".into());
                u.set_status_text(u.get_report_status());
            }
        });
    }
    let queue_throttle = Arc::new(Mutex::new("balanced".to_string()));
    let scanner_pid: Arc<Mutex<Option<u32>>> = Arc::new(Mutex::new(None));
    let active_child_pid: Arc<Mutex<Option<u32>>> = Arc::new(Mutex::new(None));

    refresh_queue_ui(&ui, &db_path);

    // Per-league Detail Level Toggle (Off | Stats | Full VOD)
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let scan_trig = Arc::clone(&queue_scan_trigger);
        ui.on_set_league_detail(move |slug, mode| {
            let slug_s = slug.to_string();
            let mode_s = mode.to_string();
            let saved=set_league_sync_mode(&db_c,&slug_s,&mode_s);
            if let Some(u) = ui_w.upgrade() {
                scouting_search::load_leagues(&u,&db_c);
                if let Err(e)=saved {
                    u.set_status_text(format!("Could not save league settings ({e})").into());
                    return;
                }
                let label = match mode_s.as_str() {
                    "disabled" => "Off",
                    "full_vod" => "Full + Auto VOD",
                    _ => "Tables & Stats",
                };
                u.set_status_text(format!("{slug_s} tracking set to {label}").into());
            }
            if mode_s == "full_vod" {
                scan_trig.store(true, Ordering::SeqCst);
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let auto_c = Arc::clone(&queue_auto_enabled);
        ui.on_queue_toggle_auto(move || {
            if !modern && !locate_ai_work_root().join("siege_ai_v2/auto_queue.py").is_file() {
                auto_c.store(false, Ordering::SeqCst);
                if let Some(u) = ui_w.upgrade() {
                    u.set_queue_auto_enabled(false);
                    u.set_status_text(
                        "Automatic VOD analysis requires the local analysis runtime.".into(),
                    );
                }
                return;
            }
            let next = !auto_c.load(Ordering::SeqCst);
            auto_c.store(next, Ordering::SeqCst);
            if let Some(u) = ui_w.upgrade() {
                u.set_queue_auto_enabled(next);
                u.set_status_text(
                    if next {
                        "Auto VOD Queue resumed"
                    } else {
                        "Auto VOD Queue paused"
                    }
                    .into(),
                );
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let thr_c = Arc::clone(&queue_throttle);
        ui.on_queue_set_throttle(move |thr| {
            let t = thr.to_string();
            *thr_c.lock().unwrap() = t.clone();
            if let Some(u) = ui_w.upgrade() {
                u.set_queue_throttle(t.into());
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let scan_trig = Arc::clone(&queue_scan_trigger);
        ui.on_queue_scan_now(move || {
            if let Some(u)=ui_w.upgrade(){
                if u.get_sync_running(){return;}
                u.set_sync_running(true);
                scan_trig.store(true,Ordering::SeqCst);
                u.set_status_text("VPG sync queued".into());
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_refresh(move || {
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_prioritize(move |mid| {
            queue_prioritize_match(&db_c, mid as i64);
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
                u.set_status_text(format!("Match #{mid} moved to top of AI queue").into());
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_skip(move |mid| {
            queue_skip_match(&db_c, mid as i64);
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_retry(move |mid| {
            queue_retry_match(&db_c, mid as i64);
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
                u.set_status_text(format!("Match #{mid} re-queued for Twitch VOD lookup").into());
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_clear_finished(move || {
            queue_clear_finished(&db_c);
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        ui.on_queue_enqueue_fixture(move |mid| {
            queue_enqueue_fixture(&db_c, mid as i64);
            if let Some(u) = ui_w.upgrade() {
                refresh_queue_ui(&u, &db_c);
                let s1 = u.get_selected_league_slug().to_string();
                let s2 = u.get_selected_league2_slug().to_string();
                load_competitions_dual_ui(&u, &db_c, &s1, &s2);
                u.set_status_text(format!("Added match #{mid} to AI VOD Queue").into());
            }
        });
    }

    {
        let ui_w = ui.as_weak();
        let rdir = runs_dir.clone();
        ui.on_queue_open_run(move |rid| {
            let rid_s = rid.to_string();
            let Some(u) = ui_w.upgrade() else { return };
            let new_ids = list_run_ids(&rdir);
            u.set_run_ids(ModelRc::new(VecModel::from(
                new_ids.iter().cloned().map(SharedString::from).collect::<Vec<_>>(),
            )));
            if let Some(pos) = new_ids.iter().position(|x| x == &rid_s) {
                u.set_active_run_idx(pos as i32);
                u.set_active_tab(0);
                u.invoke_select_run(pos as i32);
            } else {
                u.set_status_text(format!("Run {rid_s} not found on disk").into());
            }
        });
    }

    {
        let db_p = db_path.clone();
        ui.on_copy_club_brief(move |club_name| {
            if let Some(sheet) = tactics_sql::load_club_role_sheet(&db_p, club_name.as_str()) {
                use std::io::Write;
                if let Ok(mut child) = std::process::Command::new("clip")
                    .stdin(std::process::Stdio::piped())
                    .spawn()
                {
                    if let Some(mut stdin) = child.stdin.take() {
                        let _ = stdin.write_all(sheet.as_bytes());
                    }
                    let _ = child.wait();
                }
            }
        });
    }
    {
        let ui_w = ui.as_weak();
        let rdir = runs_dir.clone();
        ui.on_queue_open_motif(move |rid, ts| {
            if modern {
                if let (Ok(mid),Some(u))=(rid.parse::<i32>(),ui_w.upgrade()) {u.invoke_open_fixture_report(mid);}
                return
            }
            let rid_s = rid.to_string();
            let Some(u) = ui_w.upgrade() else { return };
            let new_ids = list_run_ids(&rdir);
            u.set_run_ids(ModelRc::new(VecModel::from(
                new_ids.iter().cloned().map(SharedString::from).collect::<Vec<_>>(),
            )));
            if let Some(pos) = new_ids.iter().position(|x| x == &rid_s) {
                u.set_active_run_idx(pos as i32);
                u.set_active_tab(0);
                u.invoke_select_run(pos as i32);
                u.invoke_jump_to_time(ts);
            }
        });
    }

    // Managed In-App Background Queue Coordinator (ONLY runs while vpgscout.exe is open; zero orphan workers!)
    {
        let db_bg = db_path.clone();
        let rdir_bg = runs_dir.clone();
        let ui_bg = ui.as_weak();
        let auto_bg = Arc::clone(&queue_auto_enabled);
        let shut_bg = Arc::clone(&queue_shutdown);
        let scan_pid = Arc::clone(&scanner_pid);
        let scan_bg = Arc::clone(&queue_scan_trigger);
        let thr_bg = Arc::clone(&queue_throttle);
        let pid_bg = Arc::clone(&active_child_pid);

        let db_worker = db_bg.clone();
        let worker_queue=request_db.clone();
        let auto_worker = auto_bg.clone();
        let shut_worker = shut_bg.clone();
        let ui_worker = ui_bg.clone();
        let checking_results = Arc::new(AtomicBool::new(db::matchday_pending(&db_bg)));
        let wait_for_results = checking_results.clone();
        let sync_active = Arc::new(AtomicBool::new(false));
        let sync_active_worker = Arc::clone(&sync_active);
        std::thread::spawn(move || {
            let work_root = locate_ai_work_root();
            let mut startup_done = false;
            let mut last_sched_day: Option<chrono::NaiveDate> = None;
            let mut next_matchday = Instant::now();
            let mut retry_at=Instant::now();
            let mut last_cloud_pull=Instant::now();
            while !shut_bg.load(Ordering::SeqCst) {
                std::thread::sleep(Duration::from_secs(3));
                if shut_bg.load(Ordering::SeqCst) {
                    break;
                }

                let replay=if Instant::now()>=retry_at && scouting_queue::load(&request_db).ok().flatten().is_some(){
                    scouting_queue::permit(&request_db).and_then(|permit|{
                        scouting_queue::claim(&request_db,&permit).ok().flatten().map(|job|(permit,job))
                    })
                }else{None};
                if let Some((_permit,job))=replay {
                    let notify=|message:&str|{
                        let handle=ui_bg.clone();
                        let queue=request_db.clone();
                        let text=format!("{}    {}",job.label(),message);
                        let _=slint::invoke_from_event_loop(move||{
                            if let Some(u)=handle.upgrade(){
                                u.set_report_status(text.into());
                                scouting_queue::refresh(&u,&queue);
                            }
                        });
                    };
                    notify("Checking the source and lineup");
                    let code=if modern {
                        worker_ipc::call(&db_bg,"manual",serde_json::json!({"request":job.id}))
                            .ok().and_then(|r|r["code"].as_i64()).unwrap_or(-1) as i32
                    } else {
                    let database=db_bg.to_string_lossy();
                    let mut args=vec!["-m", "siege_ai_v2.scouting_pipeline", "--db", &database];
                    let source=job.folder.as_ref().map(|p|p.to_string_lossy());
                    if let Some(spec)=&job.broadcast {
                        args[1]="siege_ai_v2.scouting_intake";
                        args.extend(["--reports","--"]);
                        args.extend(spec.split_whitespace());
                    } else if let Some(path)=&source {args.extend(["--expected-revision",job.revision.as_str(),"--",path.as_ref()])} else {args.push("--offline")}
                    let result=spawn_hidden_python(&work_root,&args).and_then(|mut ch|{
                        use std::io::BufRead;
                        *scan_pid.lock().unwrap()=Some(ch.id());
                        if let Some(stdout)=ch.stdout.take(){
                            let mut prior=String::new();
                            for raw in std::io::BufReader::new(stdout).split(b'\n'){
                                let Ok(bytes)=raw else{break};
                                if let Some(stage)=scouting_queue::stage(&String::from_utf8_lossy(&bytes)){
                                    if stage!=prior {
                                        let _=scouting_queue::progress(&request_db,&job,&stage);
                                        notify(&stage);
                                        prior=stage;
                                    }
                                }
                            }
                        }
                        let status=ch.wait();
                        *scan_pid.lock().unwrap()=None;
                        status
                    });
                    if shut_bg.load(Ordering::SeqCst){break;}
                    result.ok().and_then(|s|s.code()).unwrap_or(-1)
                    };
                    if shut_bg.load(Ordering::SeqCst){break;}
                    if modern && matches!(code,0|3) {let _=rating::refresh_ratings(&db_bg,false);}
                    let msg=match code{
                        0=>"Report refresh complete.",
                        75=>"Paused by the gameplay guard. Retrying in one minute.",
                        3=>"Report ready. No movement windows qualified for blind assessment.",
                        4=>"Withheld. Check lineup, clock, scoreboard tags, score and replay coverage.",
                        5=>"Incomplete source. Saved blocks will be reused on retry.",
                        6=>"Recording unavailable. Choose a public broadcast for this fixture.",
                        7=>"No unique broadcast. Add a Twitch VOD or specify its start and length.",
                        8=>"Team tags unclear. Enter both as displayed on the scoreboard.",
                        _=>"Import failed. Check source files and the local Python installation.",
                    };
                    let saved=scouting_queue::finish(&request_db,&job,code,msg).unwrap_or_default();
                    if !saved || code==75{retry_at=Instant::now()+Duration::from_secs(60);}
                    notify(if saved{msg}else{"Could not save status. Checking the request again in one minute."});
                    let handle=ui_bg.clone();
                    let _=slint::invoke_from_event_loop(move||{
                        if let Some(u)=handle.upgrade(){
                            scouting_videos::invalidate();
                            if u.get_appearances_visible() && u.get_appearance_title().starts_with("Match reports") {
                                let tools=u.get_import_tools();
                                let jobs=u.get_show_jobs();
                                u.invoke_show_video_library();
                                u.set_import_tools(tools);
                                u.set_show_jobs(jobs);
                            } else if u.get_appearances_visible() {
                                u.invoke_refresh_history();
                            }
                            if u.get_active_tab()==3{u.invoke_refresh_scouting();}
                            if u.get_active_tab()==4{u.invoke_load_club(u.get_club_slug());}
                        }
                    });
                    continue;
                }
                // Keep cloud data fresh and gradually backfill official match/player data.
                if last_cloud_pull.elapsed() >= Duration::from_secs(600) {
                    last_cloud_pull = Instant::now();
                    sync_active.store(true, Ordering::SeqCst);
                    let (cloud_applied, lineup_rows) =
                        standalone_sync::background_sync(&db_bg, None).unwrap_or((0, 0));
                    sync_active.store(false, Ordering::SeqCst);
                    if cloud_applied > 0 || lineup_rows > 0 {
                        let _ = rating::refresh_ratings(&db_bg, false);
                        let handle=ui_bg.clone();
                        let _= slint::invoke_from_event_loop(move||if let Some(u)=handle.upgrade(){
                            scouting_videos::invalidate();
                            if u.get_active_tab()==3{u.invoke_refresh_scouting();}
                            if u.get_active_tab()==4{u.invoke_load_club(u.get_club_slug());}
                        });
                    }
                }
                // Data sync (standings, boards, fixtures, cloud pull) runs ONLY: once at startup,
                // at 00:00 UTC on Tue/Wed/Fri (after Mon/Tue/Thu VPG games finalize), or manually.
                // The Auto toggle gates GPU VOD processing only (worker thread below).
                let manual_scan = scan_bg.swap(false, Ordering::SeqCst);
                let now_utc = chrono::Utc::now();
                let today = now_utc.date_naive();
                let sync_day = matches!(
                    chrono::Datelike::weekday(&now_utc),
                    chrono::Weekday::Tue | chrono::Weekday::Wed | chrono::Weekday::Fri
                );
                let startup = !startup_done;
                let scheduled = !startup && sync_day && last_sched_day != Some(today);
                if startup || scheduled {
                    // A startup sync on a sync day also satisfies that day's midnight sync.
                    if sync_day { last_sched_day = Some(today); }
                    startup_done = true;
                }
                let _ = &auto_bg;
                let matchday = false;
                checking_results.store(false,Ordering::SeqCst);
                if manual_scan || startup || scheduled {
                    let handle=ui_bg.clone();
                    let _=slint::invoke_from_event_loop(move||if let Some(u)=handle.upgrade(){
                        if !matchday {u.set_sync_running(true);}
                        if manual_scan {u.set_status_text("Updating VPG…".into());}
                    });
                    sync_active.store(true, Ordering::SeqCst);
                    let report=if modern {
                        let method=if manual_scan{"sync"}else if matchday{"matchday"}else{"scan"};
                        match worker_ipc::call(&db_bg,method,serde_json::json!({})) {
                            Ok(r)=>Some(r),
                            Err(_)=>standalone_sync::sync_vpg_and_cloud_force(&db_bg, manual_scan).ok(),
                        }
                    } else if work_root.join("siege_ai_v2/auto_queue.py").is_file() {
                        spawn_hidden_python(&work_root,&[
                        "-m","siege_ai_v2.auto_queue","--action",if manual_scan{"sync"}else if matchday{"matchday"}else{"scan"},
                        "--db-path",&db_bg.to_string_lossy(),
                    ]).ok().and_then(|ch|{
                        *scan_pid.lock().unwrap()=Some(ch.id());
                        let result=ch.wait_with_output();
                        *scan_pid.lock().unwrap()=None;
                        result.ok().filter(|o|o.status.success())
                    }).and_then(|o|serde_json::from_slice::<serde_json::Value>(&o.stdout).ok())
                    } else {
                        standalone_sync::sync_vpg_and_cloud_force(&db_bg, manual_scan).ok()
                    };
                    sync_active.store(false, Ordering::SeqCst);
                    checking_results.store(false,Ordering::SeqCst);
                    if matchday {
                        let Some(r) = report.as_ref() else {continue};
                        if r["paused"]==true {
                            next_matchday = Instant::now() + Duration::from_secs(30);
                        } else if r["more"]==true && r["checked"].as_u64().unwrap_or(0)>0 {
                            // The worker drained its bounded burst. Resume next loop.
                            next_matchday = Instant::now();
                        }
                        if ["checked","fixtures","enqueued"].iter().all(|k|r[*k].as_u64().unwrap_or(0)==0) {
                            continue;
                        }
                    }
                    if matchday && next_matchday<=Instant::now() && report.as_ref().is_some_and(|r|r["more"]==true) {continue;}
                    let msg=if let Some(r)=report{
                        let errors=r["errors"].as_array().map_or(0,Vec::len)
                            +r["standings"]["errors"].as_array().map_or(0,Vec::len);
                        if let Err(e)=rating::refresh_ratings(&db_bg,false){
                            eprintln!("Could not update scouting ({e})");
                            "VPG data saved. Profile update failed".to_owned()
                        }else if r["paused"]==true{
                            "VPG sync paused during gameplay or cooldown".to_string()
                        }else if matchday {
                            "Matchday results updated".to_string()
                        }else{
                            let mut result=format!("VPG    {} tables    {} lineups    {} player boards",
                                r["standings"]["tables"],r["lineups"],r["boards"]["tables"]);
                            if errors>0{result.push_str(&format!("    {errors} failed"));}
                            result
                        }
                    }else{"League scan failed".to_string()};
                    let (ui_u,db_u,queued)=(ui_bg.clone(),db_bg.clone(),scan_bg.clone());
                    let _=slint::invoke_from_event_loop(move||if let Some(u)=ui_u.upgrade(){
                        u.set_sync_running(queued.load(Ordering::SeqCst));
                        refresh_queue_ui(&u,&db_u);
                        scouting_search::load_leagues(&u,&db_u);
                        u.set_indexed_players(count_indexed_players(&db_u));
                        match u.get_active_tab(){
                            1=>load_competitions_dual_ui(&u,&db_u,&u.get_selected_league_slug(),&u.get_selected_league2_slug()),
                            2=>u.invoke_refresh_rankings(),3=>u.invoke_refresh_scouting(),
                            4=>u.invoke_load_club(u.get_club_slug()),8=>u.invoke_today_refresh(),
                            _=>{}
                        }
                        if manual_scan || msg.contains("failed"){u.set_status_text(msg.into());}
                    });
                }

            }
        });
        std::thread::spawn(move || {
            let (db_bg, auto_bg, shut_bg, ui_bg) = (db_worker,auto_worker,shut_worker,ui_worker);
            let work_root = locate_ai_work_root();
            let worker_ready = modern || work_root.join("siege_ai_v2/auto_queue.py").is_file();
            while !shut_bg.load(Ordering::SeqCst) {
                std::thread::sleep(Duration::from_secs(3));
                if shut_bg.load(Ordering::SeqCst) {break;}
                if !worker_ready { continue; }
                let automatic=auto_bg.load(Ordering::SeqCst);
                let explicit=modern && worker_ipc::ready(&db_bg);
                if !automatic && !explicit {continue;}

                // 2. Process next ready queued match one-at-a-time on GPU (respects FC27.exe gaming guard!)
                if !sync_active_worker.load(Ordering::SeqCst)
                    && (explicit || (automatic && !wait_for_results.load(Ordering::SeqCst) && db::has_ready_job(&db_bg)))
                {
                    let Some(_permit)=scouting_queue::permit(&worker_queue) else{continue};
                    if !matches!(scouting_queue::load(&worker_queue),Ok(None)){continue;}
                    let thr_now = thr_bg.lock().unwrap().clone();
                    let (result,clean_exit)=if modern {
                        let response=worker_ipc::call(&db_bg,"work",serde_json::json!({
                            "limit":8,"automatic":automatic
                        }));
                        let clean=response.is_ok();
                        (response.ok(),clean)
                    } else if let Ok(mut ch) = spawn_hidden_python(
                        &work_root,
                        &[
                            "-m", "siege_ai_v2.auto_queue",
                            "--action", "scout-next",
                            "--throttle", &thr_now,
                            "--db-path", &db_bg.to_string_lossy(),
                            "--runs-dir", &rdir_bg.to_string_lossy(),
                        ],
                    ) {
                        *pid_bg.lock().unwrap() = Some(ch.id());
                        // Process one bounded line at a time. Detector logs can be large,
                        // and a diagnostic is never a job completion signal.
                        let mut result = None;
                        if let Some(mut stdout) = ch.stdout.take() {
                            use std::io::BufRead;
                            for line in std::io::BufReader::new(&mut stdout).split(b'\n') {
                                let Ok(bytes) = line else { break };
                                if let Some(data) = bytes.strip_prefix(b"SCOUT_RESULT ") {
                                    result = serde_json::from_slice::<serde_json::Value>(data).ok();
                                }
                            }
                        }
                        let clean_exit = ch.wait().is_ok_and(|s| s.success());
                        *pid_bg.lock().unwrap() = None;
                        (result,clean_exit)
                    }else{(None,false)};
                    {
                        let state = result.as_ref().and_then(|r| r["status"].as_str());
                        let gaming_paused = state == Some("PAUSED_GAMING");
                        let did_finish_vod = clean_exit && state == Some("DONE");
                        let failed = !clean_exit || state.is_none() || state == Some("FAILED");
                        let changed = result.as_ref().and_then(|r| r["existing"].as_bool()) != Some(true);
                        if did_finish_vod && modern {let _=rating::refresh_ratings(&db_bg,false);}
                        let ui_u = ui_bg.clone();
                        let db_u = db_bg.clone();
                        let _ = slint::invoke_from_event_loop(move || {
                            if let Some(u) = ui_u.upgrade() {
                                u.set_queue_gaming_paused(gaming_paused);
                                if modern {scouting_queue::refresh(&u,&db_u);}
                                refresh_queue_ui(&u, &db_u);
                                if did_finish_vod {
                                    scouting_videos::invalidate();
                                    if u.get_appearances_visible() && u.get_appearance_title().starts_with("Match reports") {
                                        let tools=u.get_import_tools();
                                        let jobs=u.get_show_jobs();
                                        u.invoke_show_video_library();
                                        u.set_import_tools(tools);
                                        u.set_show_jobs(jobs);
                                    } else if u.get_appearances_visible() {
                                        u.invoke_refresh_history();
                                    }
                                    if u.get_active_tab()==3 {u.invoke_refresh_scouting();}
                                    if u.get_active_tab()==4 {u.invoke_load_club(u.get_club_slug());}
                                    if changed {
                                        u.set_status_text("New match analysed    Player reports updated".into());
                                    }
                                } else if failed {
                                    u.set_status_text("Scouting interrupted    See the queue for details".into());
                                }
                            }
                        });
                        if gaming_paused && !modern {
                            // Wait 20s before checking if FC 27 closed
                            for _ in 0..10 {
                                if shut_bg.load(Ordering::SeqCst) {
                                    break;
                                }
                                std::thread::sleep(Duration::from_secs(2));
                            }
                        }
                    }
                }
            }
        });
    }

    // Periodic 3-second UI refresh for Queue Sidebar progress bar when open or processing
    let queue_ui_timer = Timer::default();
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        queue_ui_timer.start(TimerMode::Repeated, Duration::from_secs(3), move || {
            let Some(u) = ui_w.upgrade() else { return };
            if let Some((mid,pct,stage))=worker_ipc::progress(){
                u.set_report_status(format!("#{mid}    {stage}    {pct}%").into());
                if modern {scouting_queue::refresh(&u,&db_c);}
            }
            if u.get_queue_open() || u.get_queue_has_active() {
                refresh_queue_ui(&u, &db_c);
            }
        });
    }

    // Keep the full lineup join off the UI thread and independent of the GPU queue.
    let coverage_timer = Timer::default();
    {
        let ui_w = ui.as_weak();
        let db_c = db_path.clone();
        let busy = Arc::new(AtomicBool::new(false));
        let refresh = move || {
            if busy.swap(true, Ordering::SeqCst) { return; }
            let done = busy.clone();
            let db = db_c.clone();
            let weak = ui_w.clone();
            std::thread::spawn(move || {
                let (label,reason) = db::lineup_coverage(&db).unwrap_or_else(|_| ("Lineups unavailable".into(),String::new()));
                let _ = slint::invoke_from_event_loop(move || {
                    if let Some(u) = weak.upgrade() { u.set_lineup_coverage(label.into()); u.set_lineup_reasons(reason.into()); }
                });
                done.store(false,Ordering::SeqCst);
            });
        };
        refresh();
        coverage_timer.start(TimerMode::Repeated, Duration::from_secs(60), refresh);
    }
    let res = ui.run();
    // Clean shutdown: signal worker loop & immediately terminate any active child Python process (zero orphans!)
    queue_shutdown.store(true, Ordering::SeqCst);
    worker_ipc::shutdown();
    for pid in [*active_child_pid.lock().unwrap(), *scanner_pid.lock().unwrap()].into_iter().flatten() {
        #[cfg(windows)]
        {
            let mut k = std::process::Command::new("taskkill");
            k.args(["/PID", &pid.to_string(), "/T", "/F"])
                .creation_flags(CREATE_NO_WINDOW);
            let _ = k.output();
        }
    }
    res
}
