//! Render the real desktop components against a disposable local database.
//! This test uses no OS window, network connections or background workers.
use super::*;
use slint::platform::software_renderer::{MinimalSoftwareWindow, RepaintBufferType};
use slint::platform::{self, Platform, WindowAdapter};
use slint::{Model, PhysicalSize, Rgb8Pixel, SharedPixelBuffer};

struct Headless(Rc<MinimalSoftwareWindow>);
impl Platform for Headless {
    fn create_window_adapter(&self) -> Result<Rc<dyn WindowAdapter>, slint::PlatformError> {
        Ok(self.0.clone())
    }
}

fn capture(win: &MinimalSoftwareWindow, folder: &Path, key: &str, w: u32, h: u32) {
    let start = Instant::now();
    win.set_size(PhysicalSize::new(w, h));
    platform::update_timers_and_animations();
    win.request_redraw();
    let mut buffer = SharedPixelBuffer::<Rgb8Pixel>::new(w, h);
    assert!(win.draw_if_needed(|r| {
        r.render(buffer.make_mut_slice(), w as usize);
    }));
    let render = start.elapsed();
    image::save_buffer(
        folder.join(format!("{key}.png")),
        buffer.as_bytes(),
        w,
        h,
        image::ColorType::Rgb8,
    )
    .unwrap();
    eprintln!("Paint {key} {w}x{h} {render:?}");
    if matches!(key,"club"|"club-wide"|"competitions"|"scouting"|"advanced"|"squad") {
        // The whole content column should retain the page's background on both edges.
        let pixels=buffer.as_slice();
        let width=w as usize;
        let clipped=(66..h as usize-20).filter(|y|pixels[y*width+2]!=pixels[(y+1)*width-3]).count();
        assert!(clipped<3,"{key} extends past window on {clipped} scanlines");
    }
}

#[test]
#[ignore = "Renders real local player cards using the isolated scouting validation database"]
fn profile_grid() {
    let root = Path::new("validation/attribution-20261214/design");
    let out = root.join("native");
    std::fs::create_dir_all(&out).unwrap();
    let db = root.join("data/vpg_intelligence.sqlite");
    assert!(db.is_file());
    let start = std::time::Instant::now();
    let n=rating::recompute_all_ratings(&db).unwrap();
    eprintln!("Rebuilt {n} cards in {:?}",start.elapsed());
    assert_eq!(rating::refresh_ratings(&db,false).unwrap(),(n,false));
    let win=MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
    platform::set_platform(Box::new(Headless(win.clone()))).unwrap();
    let u=AppWindow::new().unwrap();
    let media=Arc::new(Mutex::new(MediaCache::new()));
    let rt=Arc::new(tokio::runtime::Builder::new_current_thread().build().unwrap());
    scouting_evidence::install(&u,&db);
    scouting_videos::install(&u,&db);
    scouting_search::install(&u,&db);
    scouting_rankings::install(&u,&db,&media,&rt);
    fixture_library::install(&u,&db);
    u.set_active_tab(3);
    u.set_indexed_players(count_indexed_players(&db));
    u.show().unwrap();
    refresh_scouting_rows(&u,&db,&media,&rt);
    capture(&win,&out,"scouting",1180,740);
    assert!(u.get_scout_next());
    let first=u.get_scout_rows().row_data(0).unwrap().username;
    u.invoke_move_results(1);
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert_eq!(u.get_scout_page(),1);
    assert_ne!(first,u.get_scout_rows().row_data(0).unwrap().username);
    u.invoke_choose_league("EU Championship B".into());
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert_eq!(u.get_scout_league(),"Championship-B");
    assert_eq!(u.get_scout_page(),0);
    capture(&win,&out,"league-search",1180,740);
    u.invoke_choose_league("All leagues".into());
    refresh_scouting_rows(&u,&db,&media,&rt);
    for (name,role,key,w,h) in [
        ("InsideFrezeR","CM","cm",1440,900),
        ("InsideFrezeR","ALL","all",1180,740),
        ("ttttax","CDM","pivot",1440,900),
        ("ttttax","ALL","mixed",1180,740),
        ("VEPZNR1GK","GK","keeper",1180,740),
        ("InsideFrezeR","ST","few",1180,740),
        ("ismo2vr","ST","highlight",1180,740),
    ] {
        let start=Instant::now();
        assert!(load_player_into_dossier_pos(&u,&db,name,Some(role),&media,&rt));
        eprintln!("{key} {:?} attributes {} rows {} season {}",
                  start.elapsed(),u.get_d_attributes_left().row_count()+u.get_d_attributes_right().row_count(),
                  u.get_d_seasons().row_count(),u.get_d_season_label());
        if key=="cm" {
            assert_eq!(u.get_d_selected_pos(),"CM");
            assert!(u.get_d_attributes_left().row_count()>=2);
            assert!(u.get_d_seasons().iter().all(|s|s.league!="VPG"));
            assert!(u.get_d_seasons().iter().any(|s|s.season=="S16" && s.league.is_empty()));
        }
        if key=="highlight"{
            assert_eq!(u.get_d_evidence_moments().row_count(),1);
            assert_eq!(u.get_d_evidence_moments().row_data(0).unwrap().title,"Tight-angle goal");
        }
        if key=="pivot"{
            assert!(u.get_d_focus().iter().any(|f|f.label=="Possessions won / lost"));
            let mut query=db::ScoutFilter::default();
            query.rules.push(scouting_search::Rule{field:"Observed possessions won".into(),
                op:"At least".into(),value:"1".into()});
            let find=|lg:&str|db::search_players_filtered(&db,"ttttax","CDM",lg,"apps",false,&query,10);
            assert!(find("ALL").iter().any(|p|p.username=="ttttax"));
            assert!(find("English-Championship-B").is_empty());
            assert_eq!(u.get_d_season_metrics().row_data(0).unwrap().note,"8 without role");
            assert_eq!(u.get_d_pos_ratings().iter().map(|r|r.apps).sum::<i32>(),39);
            if worker_ipc::enabled(&db){assert!(u.get_d_focus_source().starts_with("Video"));}
        }
        if key=="keeper"{
            assert!(u.get_d_focus().iter().any(|f|f.label=="Save percentage"));
        }
        capture(&win,&out,key,w,h);
    }
    let clubs=db::get_player_dossier(&db,"ttttax").unwrap().leagues;
    assert!(clubs.len()>=2);
    for (i,club) in clubs.iter().enumerate(){
        let name=club.slug.as_str();
        assert!(load_scoped_player(&u,&db,"ttttax",None,name,&media,&rt));
        assert_eq!(u.get_d_league_slug(),name);
        assert_eq!(u.get_d_league_index(),(i+1) as i32);
        assert_eq!(u.get_d_league_codes().row_count(),clubs.len()+1);
        assert_eq!(u.get_d_season_metrics().row_data(0).unwrap().value,club.apps.to_string());
        let found=db::search_players(&db,"ttttax","ALL",name,"apps",false,10);
        assert_eq!(found[0].stats.league,name);
        assert_eq!(found[0].stats.season.apps,club.apps);
        assert!(u.get_d_seasons().iter().all(|s|s.league==club.name));
        capture(&win,&out,&format!("league-{i}"),1180,740);
    }
    u.set_dossier_open(false);
    u.set_scout_season("S18".into());
    u.set_scout_query("ttttax".into());
    u.set_scout_pos("CDM".into());
    u.set_f_main(false);
    refresh_scouting_rows(&u,&db,&media,&rt);
    let past=u.get_scout_rows().row_data(0).expect("S18 must retain a secondary CDM sample");
    assert_eq!(past.apps,"17");
    assert_eq!(past.avg,"7.39");
    assert!(past.index.is_empty() && past.league.is_empty() && !past.has_rating);
    assert!(load_player_into_dossier_pos(&u,&db,"ttttax",Some("CDM"),&media,&rt));
    assert_eq!(u.get_d_season(),"S18");
    assert_eq!(u.get_d_season_metrics().row_data(0).unwrap().value,"43+");
    assert_eq!(u.get_d_pos_ratings().row_data(0).unwrap().pos,"CM");
    assert!(u.get_d_index().is_empty() && u.get_d_evidence_moments().row_count()==0);
    capture(&win,&out,"archive-card",1180,740);
    u.set_dossier_open(false);
    u.set_f_main(true);
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert_eq!(u.get_scout_rows().row_count(),0);
    u.set_scout_query("".into());
    u.set_scout_season("S20".into());
    u.set_scout_pos("CDM".into());
    u.set_f_main(true);
    u.set_adv_filters_open(true);
    for (field,threshold) in [("Season appearances","8"),("Passing involvement / 20","12"),("Tackle activity / 20","10")]{
        let i=u.get_search_conditions().row_count() as i32;
        u.invoke_edit_conditions(-1);
        u.invoke_change_condition(i,"field".into(),field.into());
        u.invoke_change_condition(i,"value".into(),threshold.into());
    }
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert!(u.get_scout_rows().row_count()>0);
    u.set_search_name("Passing pivots".into());
    u.invoke_store_search();
    assert_eq!(u.get_search_notice(),"Saved");
    capture(&win,&out,"advanced",1180,740);
    u.invoke_choose_league("EU Championship B".into());
    u.set_scout_pos("CB".into());
    u.set_f_main(false);
    u.set_match_any(true);
    u.invoke_edit_conditions(0);
    u.invoke_load_search("Passing pivots".into());
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert_eq!(u.get_scout_league(),"ALL");
    assert_eq!(u.get_scout_pos(),"CDM");
    assert!(u.get_f_main() && !u.get_match_any());
    assert_eq!(u.get_search_conditions().row_count(),3);
    capture(&win,&out,"restored",1180,740);
    u.set_quick_filters(true);
    capture(&win,&out,"quick",1180,740);
    u.set_quick_filters(false);
    u.invoke_apply_scout_preset("Passing CB".into());
    refresh_scouting_rows(&u,&db,&media,&rt);
    assert_eq!(u.get_scout_pos(),"CB");
    assert_eq!(u.get_search_conditions().row_count(),3);
    assert_eq!(u.get_search_conditions().row_data(1).unwrap().group,"Per game");
    assert!(u.get_scout_rows().row_count()>0);
    capture(&win,&out,"preset",1180,740);
    u.invoke_reset_scout_filters();
    u.set_active_tab(2);
    u.invoke_refresh_rankings();
    assert!(u.get_rank_next());
    capture(&win,&out,"ranking",1180,740);
    u.invoke_page_rankings(1);
    assert_eq!(u.get_rank_page(),1);
    u.set_rank_league("Championship-B".into());
    u.set_rank_league_index(scouting_search::league_index(&u,"Championship-B"));
    for category in 0..10{
        u.set_rank_category(category);
        u.invoke_refresh_rankings();
        let data=u.get_ranking_rows();
        assert_eq!(u.get_rank_page(),0);
        assert!(data.row_count()>0,"empty board {category}");
        assert!(data.iter().all(|r|r.league_code=="Championship-B" && r.extra.row_count()==u.get_rank_fields().row_count()));
        if category==1{assert!(data.iter().all(|r|r.avg.is_empty()));}
        if category==3 || category==9{capture(&win,&out,&format!("ranking-{category}"),1180,740);}
    }
    u.set_rankings_mode(0);
    u.set_rank_sort_col("index".into());
    u.set_rank_sort_asc(false);
    u.invoke_refresh_rankings();
    assert!(u.get_ranking_rows().row_count()>0);
    capture(&win,&out,"ranking-scout",1180,740);
    u.set_active_tab(1);
    load_competitions_dual_ui(&u,&db,"Championship-B","English-Championship-B");
    capture(&win,&out,"competitions",1180,740);
    u.set_active_tab(4);
    refresh_shortlist_ui(&u,&db);
    load_club_into_ui(&u,&db,"Siege",&media,&rt);
    assert_eq!(u.get_club_roster_label(),"Signed players");
    assert!(u.get_club_squad().iter().any(|r|r.username=="ttttax" && r.apps=="47"));
    if worker_ipc::enabled(&db){assert!(u.get_club_vod_games()>0);}
    capture(&win,&out,"club",1180,740);
    capture(&win,&out,"club-wide",1536,940);
    u.set_active_tab(8);
    u.invoke_today_refresh();
    capture(&win,&out,"today",1180,740);
    u.set_active_tab(7);
    u.invoke_lib_search(0);
    capture(&win,&out,"fixtures",1180,740);
    u.set_active_tab(0);
    u.set_vod_import_open(true);
    capture(&win,&out,"match",1180,740);
    u.set_run_ids(ModelRc::new(VecModel::from(vec!["Example fixture".into(),"Example fixture 2".into()])));
    capture(&win,&out,"loaded",1180,740);
    u.set_vod_import_open(false);
    assert!(populate_compare_ui(&u,&db,"ttttax","InsideFrezeR",None,None,&media,&rt));
    capture(&win,&out,"compare",1180,740);
    assert!(u.get_cmp_attributes().row_count()>0);
    assert_eq!(u.get_cmp_season(),"S20");
    assert!(populate_compare_ui(&u,&db,"ttttax","InsideFrezeR",Some("S18"),Some("CDM"),&media,&rt));
    assert!(u.get_cmp_meta_a().contains("17 reports"));
    assert!(u.get_cmp_idx_a().is_empty() && u.get_cmp_attributes().row_count()==0);
    assert!(u.get_cmp_rows().iter().all(|r|r.winner==0 && !r.label.contains("Video")));
    assert!(u.get_cmp_rows().iter().any(|r|r.label=="SOURCE" && r.val_a=="Archive"));
    capture(&win,&out,"compare-archive",1180,740);
    u.set_cmp_league("Championship-B".into());
    assert!(populate_compare_ui(&u,&db,"ttttax","InsideFrezeR",Some("S18"),Some("CDM"),&media,&rt));
    assert_eq!(u.get_cmp_season(),"S18");
    assert!(u.get_cmp_meta_a().contains("No CDM reports"));
    assert!(populate_compare_ui(&u,&db,"ttttax","InsideFrezeR",Some("S20"),Some("CDM"),&media,&rt));
    assert!(u.get_cmp_meta_a().contains("9 reports"));
    assert!(u.get_cmp_rows().iter().any(|r|r.label=="Observed matches" && r.val_a=="1"));
    capture(&win,&out,"compare-league",1180,740);
    u.set_cmp_league("English-Championship-B".into());
    assert!(populate_compare_ui(&u,&db,"ttttax","InsideFrezeR",Some("S20"),Some("CDM"),&media,&rt));
    assert!(u.get_cmp_rows().iter().all(|r|r.label!="Observed matches" || r.val_a.is_empty()));
    u.set_cmp_league("ALL".into());
    u.set_compare_open(false);
    u.set_active_tab(6);
    u.set_sq_pitch_bg(render_vertical_pitch(620,740));
    populate_squad_ui(&u,&db,&squad::load_squad_plan_key(&db,"default"),"CCB",&media,&rt);
    capture(&win,&out,"squad",1180,740);
    u.set_sq_unsaved(true);
    u.set_sq_close_blocked(true);
    capture(&win,&out,"squad-retry",1180,740);
    u.set_sq_close_blocked(false);
    u.set_sq_unsaved(false);
    for lg in ["ALL","Championship-B"] {
        let mut f=db::ScoutFilter::default();
        let every=db::search_players_filtered(&db,"","CDM",lg,"apps",false,&f,10000);
        f.main_only=true;
        let main=db::search_players_filtered(&db,"","CDM",lg,"apps",false,&f,10000);
        assert!(main.len()<every.len() && !main.is_empty(),"{} {} {}",lg,every.len(),main.len());
        for r in main.iter().take(12) {
            let d=db::get_scoped_dossier(&db,&r.username,None,Some(lg)).unwrap();
            assert_eq!(d.summary.primary_pos,"CDM");
        }
        eprintln!("CDM {lg} main {} any {}",main.len(),every.len());
    }
}

#[test]
#[ignore = "Decodes a public highlight into the actual Slint player in memory"]
fn play_highlight() {
    let root=Path::new("validation/attribution-20261214/design");
    let db=root.join("data/vpg_intelligence.sqlite");
    let win=MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
    platform::set_platform(Box::new(Headless(win.clone()))).unwrap();
    let u=AppWindow::new().unwrap();
    scouting_videos::install(&u,&db);
    u.set_active_tab(3);
    u.set_d_username("ismo2vr".into());
    u.set_d_selected_pos("ST".into());
    u.show().unwrap();
    scouting_videos::show(&u,&db,Some(945119),"ST","","S20");
    let clip=u.get_d_evidence_moments().row_data(0).expect("a bound goal");
    u.invoke_open_moment(clip.mid,clip.moment,clip.report);
    assert!(u.get_clip_visible());
    let started=Instant::now();
    while !u.get_clip_ready() && started.elapsed()<Duration::from_secs(60) {
        platform::update_timers_and_animations();
        if !u.get_clip_ready() && !u.get_clip_message().starts_with("Loading"){break;}
        std::thread::sleep(Duration::from_millis(12));
    }
    assert!(u.get_clip_ready(),"{}",u.get_clip_message());
    u.invoke_clip_control("toggle".into(),0.);
    assert!(!u.get_clip_playing());
    u.invoke_clip_control("seek".into(),0.61);
    assert!((u.get_clip_progress()-0.61).abs()<0.01);
    capture(&win,&root.join("native"),"playback",1180,740);
    u.invoke_clip_control("replay".into(),0.);
    assert!(u.get_clip_playing() && u.get_clip_progress()<0.02);
    u.invoke_clip_control("close".into(),0.);
    assert!(!u.get_clip_visible() && !u.get_clip_ready());
    assert_eq!(u.get_clip_frame().size().width,0);
}

#[test]
#[ignore = "Uses a local test fixture and writes validation screenshots"]
fn desktop() {
    let current = Path::new("validation/player-scouting-20261214/stage");
    let root = if current.join("data/vpg_intelligence.sqlite").is_file() {
        current
    } else {
        Path::new("validation/recovery-20261214/design")
    };
    let out = root.join("native");
    std::fs::create_dir_all(&out).unwrap();
    let db = root.join("data/vpg_intelligence.sqlite");
    assert!(db.is_file());
    let start = std::time::Instant::now();
    let count = rating::recompute_all_ratings(&db).unwrap();
    eprintln!("Rebuilt {count} scouting cards in {:?}", start.elapsed());
    let start = Instant::now();
    assert_eq!(rating::refresh_ratings(&db, false).unwrap(), (count, false));
    eprintln!("Warm start {:?}", start.elapsed());
    let win = MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
    platform::set_platform(Box::new(Headless(win.clone()))).unwrap();
    let tick = Instant::now();
    let u = AppWindow::new().unwrap();
    let media = Arc::new(Mutex::new(MediaCache::new()));
    let rt = Arc::new(
        tokio::runtime::Builder::new_current_thread()
            .build()
            .unwrap(),
    );
    scouting_evidence::install(&u, &db);
    scouting_videos::install(&u, &db);
    u.set_active_tab(3);
    u.set_indexed_players(count_indexed_players(&db));
    u.show().unwrap();
    eprintln!("Window setup {:?}", tick.elapsed());
    let tick = Instant::now();
    refresh_scouting_rows(&u, &db, &media, &rt);
    eprintln!(
        "Initial search {:?} {} rows",
        tick.elapsed(),
        u.get_scout_rows().row_count()
    );
    capture(&win, &out, "scouting", 1440, 900);
    u.set_adv_filters_open(true);
    u.set_f_linked(true);
    refresh_scouting_rows(&u, &db, &media, &rt);
    assert_eq!(u.get_f_active_count(), 1);
    capture(&win, &out, "linked", 1180, 740);
    u.set_f_linked(false);
    u.set_adv_filters_open(false);
    let tick = Instant::now();
    u.set_scout_query("ttttax".into());
    refresh_scouting_rows(&u, &db, &media, &rt);
    assert_eq!(u.get_scout_rows().row_data(0).unwrap().username, "ttttax");
    eprintln!("One player {:?}", tick.elapsed());
    u.set_scout_query("".into());
    u.set_f_video(true);
    let tick = Instant::now();
    refresh_scouting_rows(&u, &db, &media, &rt);
    eprintln!(
        "Video search {:?} {} rows",
        tick.elapsed(),
        u.get_scout_rows().row_count()
    );
    assert!(u.get_scout_rows().row_count() > 25);
    capture(&win, &out, "video", 1180, 740);
    let tick = Instant::now();
    assert!(load_player_into_dossier(&u, &db, "ttttax", &media, &rt));
    eprintln!("Open dossier {:?}", tick.elapsed());
    assert_eq!(u.get_d_evidence_moments().row_count(), 0);
    capture(&win, &out, "dossier", 1440, 900);
    if root == current {
        assert_eq!(scouting_videos::catalog(&db).links(859189,"CDM"),20);
        assert!(load_player_into_dossier_pos(
            &u,
            &db,
            "ttttax",
            Some("CB"),
            &media,
            &rt
        ));
        assert_eq!(u.get_d_evidence_account(), "859189");
        assert_eq!(u.get_d_evidence_moments().row_count(),0);
        capture(&win, &out, "no-footage", 1180, 740);
    }
    let tick = Instant::now();
    assert!(load_player_into_dossier_pos(
        &u,
        &db,
        "ttttax",
        Some("CDM"),
        &media,
        &rt
    ));
    eprintln!("Select role {:?}", tick.elapsed());
    capture(&win, &out, "role", 1180, 740);
    u.invoke_open_evidence(true);
    assert!(u.get_appearances_visible() && u.get_appearances().row_data(0).unwrap().reviewed);
    capture(&win, &out, "history", 1180, 740);
    let rows = u.get_appearances();
    assert!(rows.iter().any(|r| r.mid == 1665002 && r.sources < 0));
    assert!(rows
        .iter()
        .any(|r| r.mid == 1658021 && r.sources == 1 && !r.reviewed));
    assert!(rows
        .iter()
        .any(|r| r.mid == 1657696 && r.sources < 0 && !r.reviewed));
    u.set_scout_query("378892".into());
    u.invoke_search_history();
    u.invoke_open_appearance(0);
    assert_eq!(u.get_next_reports(), 3);
    assert!(u
        .get_appearances()
        .iter()
        .any(|r| r.sources == 1 && r.detail.contains("Player feed")));
    capture(&win, &out, "batch", 1180, 740);
    u.set_scout_query("".into());
    u.set_appearances_visible(false);
    u.set_dossier_open(false);
    u.invoke_show_video_library();
    if root == current {
        let count = std::fs::read_dir(root.join("data/scouting-evidence"))
            .unwrap()
            .flatten()
            .filter(|f| {
                f.file_name().to_string_lossy().parse::<i64>().is_ok()
                    && f.path().join("refresh.json").is_file()
            })
            .count();
        assert!(count >= 9);
        assert_eq!(u.get_appearances().row_count(), count);
    } else {
        assert_eq!(u.get_appearances().row_count(), 6);
    }
    capture(&win, &out, "library", 1440, 900);
    u.set_import_tools(true);
    capture(&win, &out, "import", 1180, 740);
    u.set_source_options(true);
    capture(&win, &out, "source", 1180, 740);
    u.set_source_options(false);
    let queue = out.join(format!(
        "simulated-{}-{}.sqlite",
        std::process::id(),
        chrono::Utc::now().timestamp_millis()
    ));
    let bad = scouting_queue::broadcast(&queue, &["1654178", "", "", "", "CUP", "HTG"]).unwrap();
    let guard = scouting_queue::permit(&queue).unwrap();
    assert_eq!(
        scouting_queue::claim(&queue, &guard).unwrap(),
        Some(bad.clone())
    );
    scouting_queue::finish(
        &queue,
        &bad,
        5,
        "Source was interrupted. Retry to reuse saved blocks.",
    )
    .unwrap();
    let saved = scouting_queue::enqueue(&queue, None).unwrap();
    scouting_queue::claim(&queue, &guard).unwrap();
    scouting_queue::progress(&queue, &saved, "Checking the scouting directory").unwrap();
    scouting_queue::broadcast(&queue, &["1658000", "", "", "", "MXT", "SIE"]).unwrap();
    scouting_queue::refresh(&u, &queue);
    assert_eq!(u.get_pending_reports(), 2);
    assert_eq!(u.get_report_tasks().row_count(), 3);
    u.set_show_jobs(true);
    capture(&win, &out, "jobs", 1180, 740);
    u.set_show_jobs(false);
    drop(guard);
    std::fs::remove_file(queue.with_extension("worker.lock")).unwrap();
    std::fs::remove_file(queue).unwrap();
    u.set_appearances_visible(false);
    let tick = Instant::now();
    assert!(populate_compare_ui(
        &u,
        &db,
        "ttttax",
        "Sharifinho",
        Some("ALL"),
        Some("CDM"),
        &media,
        &rt
    ));
    assert!(u.get_cmp_meta_a().contains("13 reports"));
    let cb = db::search_players(&db, "#859189", "CB", "ALL", "index", false, 2).remove(0);
    assert_eq!(cb.total_apps, 8);
    assert_eq!(cb.avg_rating, 8.30);
    let player = db::get_player_dossier_for_pos(&db, &cb.username, Some("CB")).unwrap();
    assert_eq!(player.summary.vpg_index, cb.vpg_index);
    assert_eq!(player.recent_matches.len(), 8);
    assert_eq!(player.season_career.iter().map(|r| r.apps).sum::<i32>(), 8);
    assert!(player.recent_matches.iter().all(|m| m.position == "CB"));
    eprintln!("Compare {:?}", tick.elapsed());
    capture(&win, &out, "comparison", 1440, 900);
    u.set_compare_open(false);
    u.set_active_tab(4);
    let tick = Instant::now();
    load_club_into_ui(&u, &db, "Siege", &media, &rt);
    eprintln!("Open club {:?}", tick.elapsed());
    capture(&win, &out, "club", 1440, 900);
    assert!(u
        .get_club_fixtures()
        .iter()
        .any(|r| r.match_id == 1658000 && r.vod_status == "REPORT"));
    u.set_active_tab(6);
    u.set_sq_pitch_bg(render_vertical_pitch(620, 740));
    let tick = Instant::now();
    let sq = autofill_club_squad(&db, "Siege", "3-1-4-2");
    assert_eq!(sq.starters.len(), 11);
    let all: Vec<_> = sq
        .starters
        .values()
        .chain(sq.backups.values().flatten())
        .collect();
    assert_eq!(all.iter().collect::<HashSet<_>>().len(), all.len());
    populate_squad_ui(&u, &db, &sq, "CCB", &media, &rt);
    eprintln!("Draft and open squad {:?}", tick.elapsed());
    capture(&win, &out, "squad", 1440, 900);
    u.hide().unwrap();
}

#[test]
#[ignore="uses the isolated v3 library and a hidden software window"]
fn native_fixture_audit() {
    let path=PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
    assert!(path.is_absolute() && path.components().any(|c|c.as_os_str()=="validation") && worker_ipc::enabled(&path));
    let out=path.parent().unwrap().join("renders");
    std::fs::create_dir_all(&out).unwrap();
    let win=MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
    platform::set_platform(Box::new(Headless(win.clone()))).unwrap();
    let u=AppWindow::new().unwrap();
    scouting_evidence::install(&u,&path);
    scouting_videos::install(&u,&path);
    fixture_audit::install(&u,&path);
    u.set_active_tab(3);
    u.show().unwrap();
    let a=u.global::<AuditState>();
    let action=|cmd:&str,value|a.invoke_command(cmd.into(),value);
    let finish=||{
        let start=Instant::now();
        while a.get_busy() && start.elapsed()<Duration::from_secs(30){
            platform::update_timers_and_animations();
            std::thread::sleep(Duration::from_millis(12));
        }
        assert!(!a.get_busy(),"worker timeout");
        assert!(a.get_ready(),"{}",a.get_message());
    };
    u.invoke_open_fixture_report(1658000);
    finish();
    assert!(a.get_published() && a.get_events().row_count()>100);
    assert_eq!(a.get_dots().row_count(),23);
    assert_eq!(a.get_participants().row_count(),23);
    assert_eq!(u.get_active_tab(),0);
    let dots=a.get_dots().iter().filter(|p|p.seen).count();
    eprintln!("{} fixture choices, {} markers, {} events",a.get_fixtures().row_count(),dots,a.get_events().row_count());
    assert!(dots>10);
    capture(&win,&out,"audit",1180,740);
    // The scoreboard can disappear. Event links must always advance in
    // recording time, even at an event without a game clock.
    let stamps: Vec<_> = a.get_events().iter().map(|item| {
        let (m,s)=item.stamp.split_once(':').unwrap();
        m.parse::<u32>().unwrap()*60+s.parse::<u32>().unwrap()
    }).collect();
    assert!(stamps.windows(2).all(|p| p[0]<=p[1]));
    assert!(a.get_gaps().row_count()>0);
    a.invoke_seek(0.);
    action("gap",1);
    assert!(!a.get_playing());
    assert!(a.get_dots().iter().any(|d| !d.seen));
    let start=a.get_progress();
    action("step",1);
    assert!(a.get_progress()>start);
    action("step",-1);
    assert!((a.get_progress()-start).abs()<0.000001);
    a.set_message("".into());
    let selected=a.get_participants().iter().position(|v|v.to_lowercase().contains("ttttax")).unwrap();
    action("player",selected as i32);
    assert!(a.get_can_edit() && a.get_events().row_count()>0);
    assert!(a.get_events().iter().all(|v|v.detail.to_lowercase().contains("ttttax")));
    eprintln!("{}   {}    {}",a.get_headline(),a.get_proof(),a.get_detail());
    capture(&win,&out,"audit-player",1440,900);
    let before=a.get_progress();
    action("play",0);
    let start=Instant::now();
    for _ in 0..15{
        std::thread::sleep(Duration::from_millis(18));
        platform::update_timers_and_animations();
    }
    action("play",0);
    assert!(!a.get_playing());
    assert!(a.get_progress()>before);
    eprintln!("{} s played over {:?}",(a.get_progress()-before)*1020.,start.elapsed());
    a.invoke_seek(0.5);
    assert!((a.get_progress()-0.5).abs()<0.001);
    action("player",0);
    action("category",4);
    assert!(a.get_events().row_count()>0);
    a.set_importing(true);
    capture(&win,&out,"audit-import",1180,740);
    a.set_paired(true);
    a.set_recording("First-half.mp4".into());
    a.set_second_recording("Second-half.mp4".into());
    capture(&win,&out,"audit-halves",1180,740);
    a.set_paired(false);
    a.set_importing(false);
    u.invoke_open_fixture_report(1653934);
    finish();
    assert!(!a.get_published() && !a.get_can_edit());
    capture(&win,&out,"audit-review",1180,740);
    u.hide().unwrap();
}
