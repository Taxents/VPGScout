use crate::db::{is_placeholder_slot, league_meta, norm_pos_group, open_conn, short_league_name};
use crate::scouting_scope::{encode, CardFacts};
use rusqlite::params;
use std::collections::{HashMap, HashSet};
use std::path::Path;

fn clamp(v: f64, lo: f64, hi: f64) -> f64 {
    v.max(lo).min(hi)
}

pub fn index_to_stars(idx: f64) -> f64 {
    if idx <= 0.0 {
        return 0.;
    }
    if idx >= 88.0 {
        5.0
    } else if idx >= 82.0 {
        4.5
    } else if idx >= 75.5 {
        4.0
    } else if idx >= 68.5 {
        3.5
    } else if idx >= 61.0 {
        3.0
    } else if idx >= 53.0 {
        2.5
    } else if idx >= 45.0 {
        2.0
    } else if idx >= 36.0 {
        1.5
    } else if idx >= 26.0 {
        1.0
    } else {
        0.5
    }
}

#[derive(Default)]
struct PlayerAcc {
    username: String,
    display_name: String,
    nationality: String,
    pos_counts: HashMap<&'static str, i32>,
    clubs: HashMap<String, i32>,
    club_slugs: HashMap<String, String>,
    leagues: HashMap<String, i32>,
    latest_league: String,
    latest_club: String,
    latest_club_slug: String,
    match_ratings: Vec<f64>,
    match_tiers: Vec<(f64, f64)>,
    apps: i32,
    rated_apps: i32,
    cs_apps: i32,
    rating_sum: f64,
    goals: i32,
    assists: i32,
    tackles: i32,
    passes: i32,
    saves: i32,
    clean_sheets: i32,
    red_cards: i32,
    team_avg_deltas: Vec<f64>,
}

/// Rebuild the VPG comparison index. Fixture evidence, archive rows and
/// leaderboard-only accounts have separate sample denominators.
pub fn recompute_all_ratings(db_path: &Path) -> Result<usize, String> {
    refresh_ratings(db_path, true).map(|p| p.0)
}

pub fn refresh_ratings(db_path: &Path, force: bool) -> Result<(usize, bool), String> {
    if !db_path.is_file() {
        return Err("VPG data file is missing.".into());
    }
    // A concurrent correction invalidates the computed rows. A fresh
    // connection also discards all private TEMP data from the old attempt.
    for _ in 0..3 {
        if let Some(done) = build_snapshot(db_path, force)? {
            return Ok(done);
        }
    }
    Err("The input changed during each refresh. Keeping the last complete scouting index.".into())
}

fn build_snapshot(db_path: &Path, force: bool) -> Result<Option<(usize, bool)>, String> {
    use crate::scouting_cache as cache;
    let started = std::time::Instant::now();
    let mut source = open_conn(db_path).map_err(|e| e.to_string())?;
    source
        .execute_batch(
            "PRAGMA cache_size=-262144; PRAGMA temp.cache_size=-196608; PRAGMA wal_autocheckpoint=0;",
        )
        .map_err(|e| e.to_string())?;
    cache::install(&mut source).map_err(|e| e.to_string())?;
    let tx = source.transaction().map_err(|e| e.to_string())?;
    let conn = &tx;
    let key = cache::fingerprint(conn).map_err(|e| e.to_string())?;
    let schema: i64 =
        conn.query_row("PRAGMA schema_version", [], |row| row.get(0)).map_err(|e| e.to_string())?;
    if !force {
        if let Some(n) = cache::current(conn, &key).map_err(|e| e.to_string())? {
            return Ok(Some((n, false)));
        }
    }
    let video_rev = cache::video_revision(conn).map_err(|e| e.to_string())?;
    let video_apps = conn
        .prepare("SELECT uid,apps FROM studio_video_apps WHERE role='ALL' AND slug=''")
        .and_then(|mut st| {
            st.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, i32>(1)?)))?
                .collect::<rusqlite::Result<HashMap<_, _>>>()
        })
        .map_err(|e| e.to_string())?;
    // League rankings and older seasons need no staged rows. Let SQLite
    // read them on another WAL snapshot while the fixture pass runs. The
    // revision/clock check before publication also covers the second read.
    let (mut ledger, entries, mut boards, history, stage_ms) = std::thread::scope(|scope| {
        let open_reader = || -> rusqlite::Result<_> {
            let reader =
                rusqlite::Connection::open_with_flags(db_path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
            reader.busy_timeout(std::time::Duration::from_secs(10))?;
            reader.execute_batch("PRAGMA temp_store=MEMORY; PRAGMA mmap_size=268435456; BEGIN;")?;
            Ok(reader)
        };
        let identities = scope.spawn(move || crate::scouting_stats::Ledger::identities(&open_reader()?));
        let handle = scope.spawn(move || -> rusqlite::Result<_> {
            let reader = open_reader()?;
            let label = crate::scouting_season::current(&reader);
            let boards = crate::scouting_season::Boards::read(&reader)?;
            let history = crate::scouting_history::archive(&reader, &label)?;
            Ok((boards, history))
        });
        cache::stage(conn, force).map_err(|e| e.to_string())?;
        let stage_ms = started.elapsed().as_millis();
        let seed = identities.join().map_err(|_| "Identity reader failed".to_owned())?
            .map_err(|e| e.to_string())?;
        let (ledger, entries) = crate::scouting_stats::Ledger::load(conn, seed).map_err(|e| e.to_string())?;
        let (boards, history) =
            handle.join().map_err(|_| "Standings reader failed".to_owned())?.map_err(|e| e.to_string())?;
        Ok::<_, String>((ledger, entries, boards, history, stage_ms))
    })?;
    let now = chrono::Utc::now().to_rfc3339();
    let tracing = std::env::var_os("SIEGE_PROFILE_INDEX").is_some();
    let mut previous = std::time::Instant::now();
    let mut mark = |part: &str| {
        if tracing {
            eprintln!("Index {part} {:.2}ms", previous.elapsed().as_secs_f64() * 1000.);
            previous = std::time::Instant::now();
        }
    };

    if tracing {
        eprintln!("Index appearances and standings {}ms", started.elapsed().as_millis() - stage_ms);
    }
    // 1. Compute club Elos using the current, completed league matches.
    let mut elos: HashMap<String, f64> = HashMap::new();
    {
        let mut st = conn
            .prepare("SELECT team_slug, league_slug FROM league_tables WHERE season=?1 ORDER BY league_slug")
            .map_err(|e| e.to_string())?;
        let rows = st
            .query_map([&ledger.season], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
            .map_err(|e| e.to_string())?;
        for (tslug, lslug) in rows.flatten() {
            let (_, tw) = league_meta(&lslug);
            elos.insert(tslug, 1150.0 + tw * 550.0);
        }

        let mut mst = conn
            .prepare(
                "SELECT league_slug, home_slug, away_slug, home_score, away_score, match_id
                 FROM fixtures
                 WHERE season=?1 AND status='complete' AND is_forfeit=0 AND home_score IS NOT NULL AND away_score IS NOT NULL
                   AND julianday(kickoff_utc)<julianday('now')
                 ORDER BY kickoff_utc ASC, match_id ASC",
            )
            .map_err(|e| e.to_string())?;
        let mrows = mst
            .query_map([&ledger.season], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, i32>(3)?,
                    r.get::<_, i32>(4)?,
                    r.get::<_, i64>(5)?,
                ))
            })
            .map_err(|e| e.to_string())?;
        for (lslug, hs, as_, hg, ag, mid) in mrows.flatten() {
            if ledger.conflict.contains_key(&mid) {
                continue;
            }
            let (_, tw) = league_meta(&lslug);
            let base = 1150.0 + tw * 550.0;
            let rh = *elos.get(&hs).unwrap_or(&base);
            let ra = *elos.get(&as_).unwrap_or(&base);
            let exp_h = 1.0 / (1.0 + 10.0_f64.powf((ra - rh) / 400.0));
            let act_h = if hg > ag {
                1.0
            } else if hg == ag {
                0.5
            } else {
                0.0
            };
            let margin = (1.0 + (hg - ag).abs() as f64 * 0.22).min(2.0);
            let k = 18.0 * margin;
            elos.insert(hs, ((rh + k * (act_h - exp_h)) * 10.0).round() / 10.0);
            elos.insert(as_, ((ra + k * ((1.0 - act_h) - (1.0 - exp_h))) * 10.0).round() / 10.0);
        }
    }

    // Club metadata can resolve a badge. Only a personal record establishes a competition.
    let mut club_to_league: HashMap<String, (String, String)> = HashMap::new();

    {
        if let Ok(mut st) = conn.prepare("SELECT team_name, team_slug, current_league_slug FROM clubs") {
            if let Ok(rows) = st.query_map([], |r| {
                Ok((
                    r.get::<_, Option<String>>(0)?.unwrap_or_default(),
                    r.get::<_, Option<String>>(1)?.unwrap_or_default(),
                    r.get::<_, Option<String>>(2)?.unwrap_or_default(),
                ))
            }) {
                for (tn, ts, lg) in rows.flatten() {
                    if !lg.is_empty() {
                        if !tn.is_empty() {
                            club_to_league.insert(tn.to_lowercase(), (lg.clone(), ts.clone()));
                        }
                        if !ts.is_empty() {
                            club_to_league.insert(ts.to_lowercase(), (lg, ts));
                        }
                    }
                }
            }
        }
        if let Ok(mut st) = conn.prepare("SELECT team_name, team_slug, league_slug FROM league_tables WHERE season=?1 ORDER BY played DESC") {
            if let Ok(rows) = st.query_map([&ledger.season], |r| {
                Ok((
                    r.get::<_, Option<String>>(0)?.unwrap_or_default(),
                    r.get::<_, Option<String>>(1)?.unwrap_or_default(),
                    r.get::<_, Option<String>>(2)?.unwrap_or_default(),
                ))
            }) {
                for (tn, ts, lg) in rows.flatten() {
                    if !lg.is_empty() {
                        if !tn.is_empty() {
                            club_to_league.insert(tn.to_lowercase(), (lg.clone(), ts.clone()));

                        }
                        if !ts.is_empty() {
                            club_to_league.insert(ts.to_lowercase(), (lg.clone(), ts.clone()));

                        }
                    }
                }
            }
        }
    }

    let mut players: HashMap<String, PlayerAcc> = HashMap::new();
    let ensure = |players: &mut HashMap<String, PlayerAcc>, uname: &str| -> String {
        let k = uname.trim().to_lowercase();
        players.entry(k.clone()).or_insert_with(|| PlayerAcc {
            username: uname.trim().to_string(),
            display_name: uname.trim().to_string(),
            ..Default::default()
        });
        k
    };

    // 0. player_meta
    if let Ok(mut st) = conn.prepare(
        "SELECT username, COALESCE(nationality,''), COALESCE(declared_pos,''), COALESCE(active_club,''), COALESCE(active_club_slug,'') FROM player_meta",
    ) {
        if let Ok(rows) = st.query_map([], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, String>(3)?,
                r.get::<_, String>(4)?,
            ))
        }) {
            for (u, nat, dpos, aclub, aslug) in rows.flatten() {
                if is_placeholder_slot(&u) {
                    continue;
                }
                let k = ensure(&mut players, &u);
                let p = players.get_mut(&k).unwrap();
                if !nat.is_empty() {
                    p.nationality = nat;
                }
                if !aclub.is_empty() {
                    p.latest_club = aclub.clone();
                    p.latest_club_slug = aslug.clone();
                    if let Some((lg, ts)) = club_to_league
                        .get(&aclub.to_lowercase())
                        .or_else(|| club_to_league.get(&aslug.to_lowercase()))
                    {
                        p.latest_league = lg.clone();
                        p.latest_club_slug = ts.clone();
                    }
                }
                // A declared position does not add a match to the sample.
                let _ = dpos;
            }
        }
    }

    mark("clubs");
    struct PmRow {
        season: String,
        league_slug: String,
        username: String,
        team_name: String,
        team_slug: String,
        pos_group: String,
        match_rating: f64,
        goals: i32,
        assists: i32,
        passes: i32,
        tackles: i32,
        saves: i32,
        clean_sheet: i32,
        red_card: i32,
    }
    let mut pm_rows = vec![];
    let mut match_users = HashSet::new();
    let mut archived = HashSet::new();
    let mut archive_rows = Vec::new();
    for row in std::mem::take(&mut ledger.games) {
        let v = &row.values;
        let key = row.username.trim().to_lowercase();
        match_users.insert(key.clone());
        let index = ensure(&mut players, &row.username);
        let player = players.get_mut(&index).unwrap();
        if let Some(q) = row.team_delta {
            player.team_avg_deltas.push(q);
        }
        pm_rows.push(PmRow {
            season: row.season,
            league_slug: row.league,
            username: row.username,
            team_name: row.team,
            team_slug: row.slug,
            pos_group: row.group,
            match_rating: v[0].unwrap(),
            goals: v[4].unwrap_or_default() as i32,
            assists: v[5].unwrap_or_default() as i32,
            passes: v[1].unwrap_or_default() as i32,
            tackles: v[2].unwrap_or_default() as i32,
            saves: v[6].unwrap_or_default() as i32,
            clean_sheet: v[7].unwrap_or_default() as i32,
            red_card: row.cards,
        });
    }
    mark("current");
    // Preserve historical coverage for accounts with no usable dated
    // reports. Never mix seasons of unattached rows into current form.
    {
        let mut st=conn.prepare("SELECT p.season,COALESCE(p.league_slug,''),p.username,
            COALESCE(p.team_name,''),COALESCE(p.team_slug,''),COALESCE(nullif(p.position,''),p.position_group,''),
            p.match_rating,coalesce(p.goals,0),coalesce(p.assists,0),coalesce(p.passes_made,0),
            coalesce(p.tackles_made,0),coalesce(p.saves,0),coalesce(p.clean_sheet,0),coalesce(p.red_card,0),
            p.vpg_user_id,p.match_id
            FROM player_matches p LEFT JOIN fixtures f USING(match_id)
            WHERE f.match_id IS NULL AND p.is_forfeit=0 AND p.match_rating>0 AND p.match_rating<=10 AND p.vpg_user_id>0
            ORDER BY p.match_id DESC").map_err(|e|e.to_string())?;
        let source = st
            .query_map([], |r| {
                Ok((
                    r.get::<_, i64>(14)?,
                    r.get::<_, i64>(15)?,
                    PmRow {
                        season: r.get(0)?,
                        league_slug: r.get(1)?,
                        username: r.get(2)?,
                        team_name: r.get(3)?,
                        team_slug: r.get(4)?,
                        pos_group: r.get(5)?,
                        match_rating: r.get(6)?,
                        goals: r.get(7)?,
                        assists: r.get(8)?,
                        passes: r.get(9)?,
                        tackles: r.get(10)?,
                        saves: r.get(11)?,
                        clean_sheet: r.get(12)?,
                        red_card: r.get(13)?,
                    },
                ))
            })
            .map_err(|e| e.to_string())?;
        let mut handles = HashMap::new();
        for value in source {
            let (uid, mid, mut row) = value.map_err(|e| e.to_string())?;
            let key = row.username.trim().to_lowercase();
            if ledger.ids.get(&key) != Some(&uid) || ledger.profiles.contains_key(&uid) {
                continue;
            }
            let role = norm_pos_group(&row.pos_group);
            archive_rows.push((mid, uid, row.username.trim().to_owned(), role.to_owned()));
            row.username = handles
                .entry(uid)
                .or_insert_with(|| ledger.latest.get(&uid).cloned().unwrap_or_else(|| row.username.clone()))
                .clone();
            let canonical = row.username.trim().to_lowercase();
            archived.insert(canonical.clone());
            match_users.insert(canonical);
            pm_rows.push(row);
        }
    }

    mark("archive");
    let flags = std::mem::take(&mut boards.nations);
    let book = entries.finish(&ledger, boards);
    mark("leaderboards");
    crate::scouting_history::apply(&mut ledger, history);
    mark("history");
    let attributes = crate::scouting_attributes::Model::fit(&ledger, &book);
    mark("model");
    // Keep an account searchable even when every linked appearance lacks
    // a grade. Never turn those appearances into zero-rated matches.
    for (handle, (name, club, slug, league)) in &book.identities {
        if ledger.ambiguous.contains(handle) {
            continue;
        }
        let key = ensure(&mut players, name);
        if key != *handle {
            continue;
        }
        let p = players.get_mut(handle).unwrap();
        let season = &book.seasons[handle];
        if p.latest_club.is_empty() {
            p.latest_club = club.clone();
            p.latest_club_slug = slug.clone();
            p.latest_league = league.clone();
        }
        if !match_users.contains(handle) {
            p.apps = season.apps;
            if let Some(avg) = season.rating {
                p.rating_sum = avg * f64::from(season.rated);
                p.rated_apps = season.rated;
            }
            p.goals = season.goals.unwrap_or_default();
            p.assists = season.assists.unwrap_or_default();
            p.pos_counts.insert(season.primary(), season.apps);
            if !club.is_empty() {
                p.clubs.insert(club.clone(), season.apps);
            }
        }
    }
    for (name, nation) in flags {
        if let Some(p) = players.get_mut(&crate::scouting_season::key(&ledger, &name)) {
            if p.nationality.is_empty() {
                p.nationality = nation;
            }
        }
    }

    // 2. Verified player_matches
    for r in &pm_rows {
        if is_placeholder_slot(&r.username) && !match_users.contains(&r.username.trim().to_lowercase()) {
            continue;
        }
        let k = ensure(&mut players, &r.username);
        let p = players.get_mut(&k).unwrap();
        let pg = norm_pos_group(&r.pos_group);
        p.match_ratings.push(r.match_rating);
        if !r.team_name.is_empty() {
            let tslug = r.team_slug.clone();
            *p.clubs.entry(r.team_name.clone()).or_insert(0) += 1;
            p.club_slugs.insert(r.team_name.clone(), tslug.clone());
            if p.apps == 0 || p.latest_club.is_empty() {
                p.latest_club = r.team_name.clone();
                p.latest_club_slug = tslug;
                p.latest_league = r.league_slug.clone();
            }
        }
        let (lname, tw) = league_meta(&r.league_slug);
        if lname != "VPG" {
            *p.leagues.entry(r.league_slug.clone()).or_insert(0) += 1;
            let age = crate::scouting_history::season_number(&ledger.season)
                .zip(crate::scouting_history::season_number(&r.season))
                .map_or(1, |(now, then)| (now - then).max(0));
            p.match_tiers.push((tw, 0.5_f64.powi(age)));
        }
        {
            *p.pos_counts.entry(pg).or_insert(0) += 1;

            p.apps += 1;
            p.rated_apps += 1;
            if matches!(pg, "GK" | "CB" | "CDM" | "WB") || r.clean_sheet > 0 {
                p.cs_apps += 1;
            }
            p.rating_sum += r.match_rating;
            p.goals += r.goals;
            p.assists += r.assists;
            p.tackles += r.tackles;
            p.passes += r.passes;
            p.saves += r.saves;
            p.clean_sheets += r.clean_sheet;
            p.red_cards += r.red_card;
        }
    }

    mark("forms");
    let load_ms = started.elapsed().as_millis();
    let (written, cards_ms) = std::thread::scope(|scope| {
        // All workers below share immutable aggregates. Only this connection
        // stages and publishes rows, so no extra SQLite writer is introduced.
        let leagues = scope.spawn(|| crate::scouting_scope::prepare(&ledger, &book));
        {
            let mut elo_row = tx.prepare("INSERT INTO next_elo VALUES(?1,?2)").map_err(|e| e.to_string())?;
            for (slug, elo) in &elos {
                elo_row.execute(params![slug, elo]).map_err(|e| e.to_string())?;
            }
        }
        {
            let mut changed = tx.prepare("SELECT mid FROM temp.changed").map_err(|e| e.to_string())?;
            let changed = changed
                .query_map([], |r| r.get::<_, i64>(0))
                .and_then(|it| it.collect::<rusqlite::Result<HashSet<_>>>())
                .map_err(|e| e.to_string())?;
            let mut mark = tx
                .prepare(
                    "INSERT INTO next_studio_appearance_index(match_id,uid,name,role,basis)
                                  VALUES(?1,?2,?3,?4,?5)",
                )
                .map_err(|e| e.to_string())?;
            for (basis, rows) in [("linked fixtures", &ledger.provenance), ("archive", &archive_rows)] {
                for (mid, uid, name, role) in rows {
                    if basis == "linked fixtures" && !changed.contains(mid) {
                        continue;
                    }
                    mark.execute(params![mid, uid, name, role, basis]).map_err(|e| e.to_string())?;
                }
            }
        }
        for (mid, reason) in &ledger.conflict {
            tx.execute(
                "INSERT INTO next_studio_fixture_health(match_id,reason) VALUES (?1,?2)",
                params![mid, reason],
            )
            .map_err(|e| e.to_string())?;
        }

        mark("proof");
        let mut ins = tx
        .prepare(
            "INSERT INTO next_player_ratings (
                username, display_name, nationality, current_club, current_club_slug,
                current_league_slug, current_league_name, primary_pos, secondary_positions,
                total_apps, vod_apps, avg_rating, vpg_index, fm_stars, consistency_20,
                hidden_gem_delta, confidence_tier, tier_verdict, playstyle_tag, manager_bio,
                pillars_json, pros_json, cons_json, clubs_history_json, leagues_history_json,
                stats_summary_json, vod_summary_json, updated_utc
            ) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21,?22,?23,?24,?25,?26,?27,?28)",
        )
        .map_err(|e| e.to_string())?;

        let mut role_ins = tx
            .prepare(
                "INSERT INTO next_studio_role_rows(username,primary_pos,total_apps,avg_rating,
        vpg_index,fm_stars,consistency_20,tier_verdict,playstyle_tag,manager_bio,pros_json,cons_json,
        stats_summary_json,secondary_positions,uid,passes,tackles,shots,goals,assists,saves,clean_sheet_pct)
        VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17,?18,?19,?20,?21,?22)",
            )
            .map_err(|e| e.to_string())?;
        let mut written = 0usize;
        for (handle, p) in &players {
            let id = ledger.ids.get(handle);
            let roles = id.and_then(|id| ledger.profiles.get(id)).map(Vec::as_slice).unwrap_or_default();
            let vod_apps = id.and_then(|id| video_apps.get(id)).copied().unwrap_or_default();
            let unavailable = id.and_then(|id| ledger.unavailable.get(id)).copied().unwrap_or(0);
            let empty = crate::scouting_season::Season::default();
            let season = book.seasons.get(handle).unwrap_or(&empty);
            let basis = if roles.iter().any(|r| r.apps > 0) {
                "linked fixtures"
            } else if archived.contains(handle) {
                "archive"
            } else if season.official || season.minimum {
                "leaderboard"
            } else {
                "lineup"
            };
            if p.apps <= 0 && season.leagues.is_empty()
                || (roles.is_empty() && season.leagues.is_empty() && is_placeholder_slot(&p.username))
                || ledger.ambiguous.contains(handle)
            {
                continue;
            }
            let eff_apps = p.apps.max(1) as f64;
            let avg_r = if p.rated_apps > 0 {
                crate::scouting_stats::display_round(p.rating_sum / p.rated_apps as f64, 100.)
            } else {
                0.
            };

            let mut fallback: Vec<_> = p.pos_counts.iter().filter(|(k, _)| !k.is_empty()).collect();
            fallback.sort_by(|a, b| b.1.cmp(a.1).then(a.0.cmp(b.0)));
            let ranked_pos: Vec<&str> = if roles.is_empty() {
                fallback.iter().map(|(pos, _)| **pos).collect()
            } else {
                roles.iter().map(|r| r.role.as_str()).collect()
            };
            let primary_pos = ranked_pos.first().copied().unwrap_or_default();
            let sec_pos: Vec<_> = ranked_pos.iter().copied().skip(1).collect();

            // A grade is evidence for the role index. It does not by itself
            // establish any action counts. Denominators vary by metric and role.
            let rate = |i: usize, total: i32| {
                let usable = roles.iter().map(|r| r.valid[i]).sum::<i32>();
                let n = if roles.is_empty() { eff_apps } else { usable.max(1) as f64 };
                total as f64 / n
            };
            let g_pg = rate(3, p.goals);
            let a_pg = rate(4, p.assists);
            let t_pg = rate(1, p.tackles);
            let p_pg = rate(0, p.passes);
            let s_pg = rate(5, p.saves);
            let cs_pct = (100.0 * rate(6, p.clean_sheets)).min(100.0);
            let valid: [i32; 7] = std::array::from_fn(|i| roles.iter().map(|r| r.valid[i]).sum());
            // All displays use the same reported-grade comparison at a specific
            // role. Club strength, tackle counts and coverage are context only.
            let role = roles.iter().find(|r| r.role == primary_pos);
            let sample = role.map_or(0, |r| r.apps);
            let vpg_index = role.map_or(0., |r| r.index);
            let consistency_20 = role.map_or(0, |r| r.consistency);
            let resolved_club = p.latest_club.clone();
            let mut club_slug = p.latest_club_slug.clone();
            if club_slug.is_empty() {
                if let Some((_, slug)) = club_to_league.get(&resolved_club.to_lowercase()) {
                    club_slug = slug.clone();
                }
            }
            let cur_lg = season.leagues.first().map_or_else(String::new, |l| l.slug.clone());
            let (_, lg_tw) = league_meta(&cur_lg);

            let mean_tw = if !p.match_tiers.is_empty() {
                let num: f64 = p.match_tiers.iter().map(|(tw, w)| tw * w).sum();
                let den: f64 = p.match_tiers.iter().map(|(_, w)| *w).sum();
                num / den.max(1e-6)
            } else {
                lg_tw
            };
            let c_elo = *elos.get(&club_slug).unwrap_or(&(1150.0 + mean_tw * 550.0));
            let elo_norm = clamp((c_elo - 1350.0) / 500.0 * 100.0, 20.0, 100.0);
            let pedigree_score = ((0.65 * (mean_tw * 100.0) + 0.35 * elo_norm) * 10.0).round() / 10.0;

            let delta = if !p.team_avg_deltas.is_empty() {
                p.team_avg_deltas.iter().sum::<f64>() / p.team_avg_deltas.len() as f64
            } else {
                0.0
            };
            let team_carry_score = (clamp(58.0 + delta * 36.0, 20.0, 100.0) * 10.0).round() / 10.0;

            let star_rating = index_to_stars(vpg_index);
            let conf_tier = if sample >= 12 { "Medium" } else { "Low" };
            let hidden_gem_delta = if sample >= 4 && vpg_index > 0. { vpg_index - 60. } else { 0. };

            let mut clubs_vec: Vec<(String, i32)> = p.clubs.iter().map(|(k, &v)| (k.clone(), v)).collect();
            clubs_vec.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
            let clubs_hist: Vec<String> = clubs_vec.into_iter().take(8).map(|(k, _)| k).collect();

            let tracked_lg_slugs: Vec<_> =
                season.leagues.iter().filter(|l| !l.name.is_empty()).map(|l| l.slug.as_str()).collect();
            let display_lg_name = if tracked_lg_slugs.len() == 1 {
                league_meta(tracked_lg_slugs[0]).0.to_string()
            } else {
                tracked_lg_slugs.iter().map(|slug| short_league_name(slug)).collect::<Vec<_>>().join(" / ")
            };
            let leagues_hist_json = serde_json::json!(tracked_lg_slugs).to_string();

            let card = attributes.profile(primary_pos, role, season, true);
            let (playstyle, verdict, bio, pros, cons) =
                (&card.style, &card.level, "", &card.pros, &card.cons);

            let pillars_json = serde_json::json!({
                "output": vpg_index,
                "pedigree_elo": pedigree_score,
                "vod_tactical": serde_json::Value::Null,
                "team_carry": team_carry_score,
                "consistency": f64::from(consistency_20)*5.,
            })
            .to_string();
            let stats_json = encode(&CardFacts {
                season: Some(season),
                attributes: &card.attributes,
                league: None,
                role_filter: None,
                appearances: None,
                basis,
                roles: Some(roles),
                account: id.copied(),
                unavailable,
                field_reports: valid,
                shots_pg: rate(2, roles.iter().map(|r| r.totals[2]).sum()),
                goals: p.goals,
                assists: p.assists,
                tackles: p.tackles,
                passes: p.passes,
                saves: p.saves,
                clean_sheets: p.clean_sheets,
                red_cards: p.red_cards,
                goals_pg: (g_pg * 100.).round() / 100.,
                assists_pg: (a_pg * 100.).round() / 100.,
                tackles_pg: (t_pg * 100.).round() / 100.,
                passes_pg: (p_pg * 10.).round() / 10.,
                saves_pg: (s_pg * 100.).round() / 100.,
                clean_sheet_pct: (cs_pct * 10.).round() / 10.,
            });

            ins.execute(params![
                p.username,
                p.display_name,
                p.nationality,
                resolved_club,
                club_slug,
                cur_lg,
                display_lg_name,
                primary_pos,
                serde_json::to_string(&sec_pos).unwrap_or_else(|_| "[]".into()),
                p.apps,
                vod_apps,
                avg_r,
                vpg_index,
                star_rating,
                consistency_20,
                hidden_gem_delta,
                conf_tier,
                verdict,
                playstyle,
                bio,
                pillars_json,
                serde_json::to_string(&pros).unwrap_or_else(|_| "[]".into()),
                serde_json::to_string(&cons).unwrap_or_else(|_| "[]".into()),
                serde_json::to_string(&clubs_hist).unwrap_or_else(|_| "[]".into()),
                leagues_hist_json,
                stats_json,
                format!("{{\"vod_apps\":{vod_apps}}}"),
                now,
            ])
            .map_err(|e| e.to_string())?;
            // A secondary position is searchable with its own denominators,
            // comparison, consistency and facts. No duplication of fixture rows.
            for r in roles {
                let card = attributes.profile(&r.role, Some(r), season, false);
                let (style, status, summary, facts, limits) =
                    (&card.style, &card.level, "", &card.pros, &card.cons);
                let others: Vec<_> = roles.iter().filter(|x| x.role != r.role).map(|x| &x.role).collect();
                let [passes, tackles, _shots, goals, assists, saves, clean] = r.totals;
                let info = encode(&CardFacts {
                    attributes: &card.attributes,
                    role_filter: Some(&r.role),
                    appearances: Some(r.matches),
                    basis: if r.apps > 0 { basis } else { "lineup" },
                    account: id.copied(),
                    unavailable,
                    league: None,
                    season: None,
                    roles: None,
                    field_reports: r.valid,
                    shots_pg: r.shots,
                    goals,
                    assists,
                    tackles,
                    passes,
                    saves,
                    clean_sheets: clean,
                    red_cards: r.cards,
                    goals_pg: r.goals,
                    assists_pg: r.assists,
                    tackles_pg: r.tackles,
                    passes_pg: r.passes,
                    saves_pg: r.saves,
                    clean_sheet_pct: 100. * r.clean,
                });
                let rate = |i: usize, rate: f64| (r.valid[i] > 0).then_some(rate);
                role_ins
                    .execute(params![
                        p.username,
                        r.role,
                        r.apps,
                        r.avg,
                        r.index,
                        index_to_stars(r.index),
                        r.consistency,
                        status,
                        style,
                        summary,
                        encode(facts),
                        encode(limits),
                        info,
                        encode(&others),
                        id,
                        rate(0, r.passes),
                        rate(1, r.tackles),
                        rate(2, r.shots),
                        rate(3, r.goals),
                        rate(4, r.assists),
                        rate(5, r.saves),
                        rate(6, 100. * r.clean)
                    ])
                    .map_err(|e| e.to_string())?;
            }
            written += 1;
        }
        drop(ins);
        drop(role_ins);
        let cards_ms = started.elapsed().as_millis();
        let rows = leagues.join().map_err(|_| "League projection failed".to_owned())?;
        crate::scouting_scope::write(&tx, rows).map_err(|e| e.to_string())?;
        Ok::<_, String>((written, cards_ms))
    })?;
    let scope_ms = started.elapsed().as_millis();
    cache::delta(conn).map_err(|e| e.to_string())?;
    tx.commit().map_err(|e| e.to_string())?;
    let delta_ms = started.elapsed().as_millis();
    let publish = source
        .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)
        .map_err(|e| e.to_string())?;
    let writer = std::time::Instant::now();
    let schema_now: i64 =
        publish.query_row("PRAGMA schema_version", [], |row| row.get(0)).map_err(|e| e.to_string())?;
    if schema_now != schema
        || cache::video_revision(&publish).map_err(|e| e.to_string())? != video_rev
        || cache::fingerprint(&publish).map_err(|e| e.to_string())? != key
    {
        return Ok(None);
    }
    if !force && cache::current(&publish, &key).map_err(|e| e.to_string())?.is_some() {
        return Ok(Some((written, false)));
    }
    let changes = cache::publish(&publish, &ledger.season, &key).map_err(|e| e.to_string())?;
    publish.commit().map_err(|e| e.to_string())?;
    eprintln!("Rating refresh ms. Inputs {stage_ms}, ledger {}, cards {}, league {}, diff {}, writer {}, changed {changes}, total {}",
        load_ms-stage_ms,cards_ms-load_ms,scope_ms-cards_ms,delta_ms-scope_ms,
        writer.elapsed().as_millis(),started.elapsed().as_millis());
    let _ = source.execute_batch("PRAGMA wal_checkpoint(PASSIVE)");
    Ok(Some((written, true)))
}
