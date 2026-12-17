//! Historical samples are read-only, scoped by stable VPG account. Old
//! profile downloads can include the player's present league on every row,
//! so only a matching fixture can supply a historical league.
use crate::db::{self, PlayerDossier, PlayerSummary, RecentMatchRow, StatsSummary};
use crate::scouting_season::{self, Competition, Season};
use crate::scouting_stats::{self, RoleLine};
use rusqlite::{params, Connection, Result};
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap};
use std::rc::Rc;

#[derive(Default, Debug)]
pub struct Report {
    pub uid: i64,
    pub season: String,
    pub role: String,
    pub team: String,
    pub league: String,
    pub values: [Option<f64>; 8],
    pub win: Option<f64>,
    pub ga: Option<f64>,
    pub linked: bool,
    pub keeper_goals: Option<i32>,
    slug: String,
    played: String,
    opponent: String,
}

fn number(s: &str) -> Option<i32> {
    let n = s.strip_prefix('S')?.parse::<i32>().ok()?;
    (n > 0 && s == format!("S{n}")).then_some(n)
}

pub fn seasons(c: &Connection) -> Result<Vec<String>> {
    let current = scouting_season::current(c);
    let mut q = c.prepare(
        "SELECT DISTINCT season FROM player_matches NOT INDEXED
        WHERE vpg_user_id>0 AND is_forfeit=0 AND season IS NOT NULL",
    )?;
    let mut labels = q
        .query_map([], |r| r.get::<_, String>(0))?
        .collect::<Result<Vec<_>>>()?;
    labels.retain(|s| number(s).is_some_and(|n| n < number(&current).unwrap_or_default()));
    labels.sort_by_key(|s| std::cmp::Reverse(number(s)));
    labels.insert(0, current);
    Ok(labels)
}

/// Read either a season of the directory or a player's earlier career. A
/// reused fixture/account pair is rejected even if the second row has a
/// different username, season, or forfeit flag.
pub fn prior(c: &Connection, current: &str, season: Option<&str>, uid: Option<i64>) -> Result<Vec<Report>> {
    let Some(now) = number(current) else {
        return Ok(vec![]);
    };
    if season.is_some_and(|s| !number(s).is_some_and(|n| n < now)) {
        return Ok(vec![]);
    }
    let who = if uid.is_some() {
        "p.vpg_user_id=?1"
    } else {
        "?1 IS NULL AND p.vpg_user_id>0"
    };
    // A season-wide lookup needs most player rows. Avoid an account index
    // walk and random table lookup for every row in the library.
    let scan = if uid.is_none() { "NOT INDEXED" } else { "" };
    let mut q = c.prepare(&format!(
        "SELECT p.vpg_user_id,p.season,p.position,p.team_name,p.team_slug,
        coalesce(f.league_slug,''),coalesce(datetime(f.kickoff_utc),datetime(p.match_date),''),
        coalesce(p.opponent,''),f.match_id IS NOT NULL,s.evidence,s.keeper_goals,
        p.match_rating,p.passes_made,p.tackles_made,p.shots,p.goals,p.assists,p.saves,p.clean_sheet,
        p.team_gf,p.team_ga
        FROM player_matches p {scan} LEFT JOIN fixtures f USING(match_id)
        LEFT JOIN studio_sample_cache s ON s.match_id=p.match_id AND s.uid=p.vpg_user_id
        WHERE {who} AND (?2 IS NULL OR p.season=?2) AND p.is_forfeit=0 AND p.match_id>0
        AND substr(p.season,1,1)='S' AND cast(substr(p.season,2) AS integer) BETWEEN 1 AND ?3
        AND NOT EXISTS(SELECT 1 FROM player_matches other WHERE other.match_id=p.match_id
            AND other.vpg_user_id=p.vpg_user_id AND other.username<>p.username)
        AND (f.match_id IS NULL OR (s.lineup_linked=1 AND s.evidence<>'lineup conflict'
            AND s.season=p.season AND f.season=p.season AND f.league_slug=s.league_slug
            AND f.status='complete' AND f.is_forfeit=0 AND julianday(f.kickoff_utc)<julianday('now')
            AND NOT EXISTS(SELECT 1 FROM studio_changed_fixtures WHERE mid=p.match_id)))
        ORDER BY cast(substr(p.season,2) AS integer) DESC,7 DESC,p.match_id DESC"
    ))?;
    let mut rows = q.query(params![uid, season, now - 1])?;
    let mut out = Vec::new();
    while let Some(r) = rows.next()? {
        let label: String = r.get(1)?;
        if number(&label).is_none() {
            continue;
        }
        let role = db::norm_pos_group(&r.get::<_, Option<String>>(2)?.unwrap_or_default());
        let linked: bool = r.get(8)?;
        let mut values = [None; 8];
        if !linked || r.get::<_, Option<String>>(9)?.as_deref() == Some("observed") {
            for (i, v) in values.iter_mut().enumerate() {
                *v = r.get(i + 11)?;
            }
            scouting_stats::sanitize(role, &mut values);
            if !values[0].is_some_and(|v| v > 0.) {
                values.fill(None);
            }
        }
        // A missing archive score is frequently stored as 0-0.
        if !linked {
            values[7] = None;
        }
        let ga = r.get::<_, Option<f64>>(20)?.filter(|v| linked && *v >= 0.);
        let win = r
            .get::<_, Option<f64>>(19)?
            .filter(|v| *v >= 0.)
            .zip(ga)
            .map(|(gf, ga)| if gf > ga { 1. } else { 0. });
        out.push(Report {
            uid: r.get(0)?,
            season: label,
            role: role.to_owned(),
            team: r.get::<_, Option<String>>(3)?.unwrap_or_default(),
            slug: r.get::<_, Option<String>>(4)?.unwrap_or_default(),
            league: r.get(5)?,
            played: r.get(6)?,
            opponent: r.get(7)?,
            linked,
            win,
            ga,
            keeper_goals: if linked { r.get(10)? } else { None },
            values,
        });
    }
    Ok(out)
}

fn line(role: &str, rows: &[&Report]) -> RoleLine {
    scouting_stats::historical_line(role, rows.iter().map(|g| (g.values, g.keeper_goals)))
}

fn aggregate(rows: &[&Report], label: &str) -> Season {
    let total = line("ALL", rows);
    let mut roles = BTreeMap::new();
    for r in rows.iter().filter(|r| !r.role.is_empty()) {
        *roles.entry(r.role.clone()).or_default() += 1;
    }
    let full = |i: usize| (total.valid[i] == total.matches && total.matches > 0).then_some(total.totals[i]);
    Season {
        label: label.to_owned(),
        apps: total.matches,
        listed: total.matches,
        graded: total.apps,
        rated: total.apps,
        rating: (total.apps > 0).then_some(total.avg),
        goals: full(3),
        assists: full(4),
        roles,
        minimum: true,
        ..Default::default()
    }
}

fn competitions(rows: &[Report], label: &str) -> Vec<Competition> {
    let mut groups = BTreeMap::<&str, Vec<&Report>>::new();
    for g in rows.iter().filter(|r| r.linked && !r.league.is_empty()) {
        groups.entry(&g.league).or_default().push(g);
    }
    groups
        .into_iter()
        .map(|(slug, rows)| {
            let s = aggregate(&rows, label);
            let name = db::league_meta(slug).0;
            Competition {
                slug: slug.into(),
                name: if name == "VPG" { slug } else { name }.into(),
                apps: s.apps,
                roles: s.roles,
                listed: s.listed,
                graded: s.graded,
                rated: s.rated,
                goals: s.goals,
                assists: s.assists,
                rating: s.rating,
                minimum: true,
                ..Default::default()
            }
        })
        .collect()
}

struct Card {
    summary: PlayerSummary,
    main: String,
    leagues: Vec<Competition>,
}

fn card(
    rows: &[Report],
    name: &str,
    nationality: &str,
    label: &str,
    league: &str,
    role: &str,
) -> Option<Card> {
    let rows_in: Vec<_> = rows
        .iter()
        .filter(|r| league.is_empty() || r.league == league)
        .collect();
    let leagues = competitions(rows, label);
    let mut season = aggregate(&rows_in, label);
    season.leagues = leagues
        .iter()
        .filter(|l| league.is_empty() || league == l.slug)
        .cloned()
        .collect();
    let mut roles = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for g in &rows_in {
        if g.role.is_empty() || !seen.insert(&g.role) {
            continue;
        }
        let group: Vec<_> = rows_in.iter().copied().filter(|r| r.role == g.role).collect();
        roles.push(line(&g.role, &group));
    }
    // Stable sort preserves most recent appearance as the tiebreaker.
    roles.sort_by_key(|r| std::cmp::Reverse(r.matches));
    let main = roles.first()?.role.clone();
    let all = role.is_empty() || role == "ALL";
    let selected = if all { main.as_str() } else { role };
    let active: Vec<_> = rows_in
        .iter()
        .copied()
        .filter(|r| all || r.role == role)
        .collect();
    let latest = active.first()?;
    let sample = line(selected, &active);
    let linked = active.iter().all(|r| r.linked);
    let basis = if linked {
        "linked fixtures"
    } else if active.iter().any(|r| r.linked) {
        "mixed"
    } else {
        "archive"
    };
    let style = if linked {
        "Fixture reports"
    } else if basis == "mixed" {
        "Mixed reports"
    } else {
        "Archive"
    };
    let competition = if league.is_empty() {
        if season.leagues.len() == 1 && linked {
            season.leagues[0].name.clone()
        } else {
            String::new()
        }
    } else {
        season.leagues.first()?.name.clone()
    };
    let summary = PlayerSummary {
        username: name.into(),
        display_name: name.into(),
        nationality: nationality.into(),
        current_club: latest.team.clone(),
        current_club_slug: latest.slug.clone(),
        current_league_slug: league.into(),
        current_league_name: competition,
        primary_pos: selected.into(),
        secondary_positions: roles
            .iter()
            .filter(|r| r.role != selected)
            .map(|r| r.role.clone())
            .collect(),
        total_apps: sample.apps,
        vod_apps: 0,
        avg_rating: sample.avg,
        vpg_index: 0.,
        star_rating: 0.,
        consistency_20: sample.consistency,
        hidden_gem_delta: 0.,
        confidence_tier: "Historical".into(),
        tier_verdict: style.into(),
        playstyle_tag: style.into(),
        manager_bio: String::new(),
        pillars: Default::default(),
        pros: vec![],
        cons: vec![],
        clubs_history: vec![],
        stats: StatsSummary {
            account: Some(latest.uid),
            roles,
            season,
            basis: basis.into(),
            role_filter: if all { "ALL" } else { role }.into(),
            league: league.into(),
            appearances: sample.matches,
            field_reports: sample.valid.to_vec(),
            passes: sample.totals[0],
            tackles: sample.totals[1],
            goals: sample.totals[3],
            assists: sample.totals[4],
            saves: sample.totals[5],
            clean_sheets: sample.totals[6],
            passes_pg: sample.passes,
            tackles_pg: sample.tackles,
            shots_pg: sample.shots,
            goals_pg: sample.goals,
            assists_pg: sample.assists,
            saves_pg: sample.saves,
            clean_sheet_pct: sample.clean * 100.,
            ..Default::default()
        },
    };
    Some(Card {
        summary,
        main,
        leagues,
    })
}

struct Person {
    name: String,
    nationality: String,
    rows: Vec<Report>,
}

#[derive(PartialEq)]
struct Revision {
    file: String,
    label: String,
    digest: String,
}

thread_local! {
    static DIRECTORY:RefCell<Option<(Revision,Rc<Vec<Person>>)>>=const{RefCell::new(None)};
}

fn revision(c: &Connection, label: &str) -> Option<Revision> {
    let file = c.path()?.to_owned();
    if file.is_empty() {
        return None;
    }
    let digest = crate::scouting_cache::fingerprint(c).ok()?;
    // A changed source and its newly generated cards arrive in separate
    // transactions. Never reuse samples across an outstanding rebuild.
    crate::scouting_cache::current(c, &digest).ok()??;
    Some(Revision {
        file,
        label: label.to_owned(),
        digest,
    })
}

fn directory(c: &Connection, current: &str, label: &str) -> Result<Rc<Vec<Person>>> {
    let stamp = revision(c, label);
    if let Some(cached) = DIRECTORY.with(|slot| {
        slot.borrow()
            .as_ref()
            .and_then(|(key, data)| (Some(key) == stamp.as_ref()).then(|| data.clone()))
    }) {
        return Ok(cached);
    }
    let mut groups = HashMap::<i64, Vec<Report>>::new();
    for row in prior(c, current, Some(label), None)? {
        groups.entry(row.uid).or_default().push(row);
    }
    let mut ids = c.prepare(
        "SELECT json_extract(stats_summary_json,'$.account') id,min(username),coalesce(min(nationality),'')
        FROM player_ratings GROUP BY id HAVING id>0 AND count(*)=1",
    )?;
    let mut people = ids.query([])?;
    let mut out = Vec::new();
    while let Some(p) = people.next()? {
        let Some(rows) = groups.remove(&p.get::<_, i64>(0)?) else {
            continue;
        };
        out.push(Person {
            name: p.get(1)?,
            nationality: p.get(2)?,
            rows,
        });
    }
    // Only one period stays resident. No video credits, clips or scores
    // are cached here, and withdrawals are checked on each search.
    let out = Rc::new(out);
    DIRECTORY.with(|slot| *slot.borrow_mut() = stamp.map(|key| (key, out.clone())));
    Ok(out)
}

/// Materialise just the selected period, role and league on the search
/// connection. This reuses the normal typed predicates, ordering and paging
/// without touching player_ratings or treating an archive as a rating prior.
pub fn stage(c: &Connection, current: &str, label: &str, league: &str, role: &str) -> Result<()> {
    let tx = c.unchecked_transaction()?;
    let people = directory(&tx, current, label)?;
    c.execute_batch(
        "CREATE TEMP TABLE scout_history AS SELECT *,'' AS selected_main,'' AS selection
        FROM player_ratings WHERE 0",
    )?;
    let mut insert=c.prepare("INSERT INTO temp.scout_history(
        username,display_name,nationality,current_club,current_club_slug,current_league_slug,
        current_league_name,primary_pos,secondary_positions,total_apps,vod_apps,avg_rating,
        vpg_index,fm_stars,consistency_20,hidden_gem_delta,confidence_tier,tier_verdict,playstyle_tag,
        manager_bio,pillars_json,pros_json,cons_json,clubs_history_json,stats_summary_json,selected_main,selection)
        VALUES(?1,?1,?2,?3,?4,?5,?6,?7,?8,?9,0,?10,0,0,?11,0,'Historical',?12,?12,'','{}','[]','[]','[]',?13,?14,?15)")?;
    for p in people.iter() {
        let Some(card) = card(&p.rows, &p.name, &p.nationality, label, league, role) else {
            continue;
        };
        let s = &card.summary;
        let json = serde_json::to_string(&s.stats).map_err(|_| rusqlite::Error::InvalidQuery)?;
        let secondary =
            serde_json::to_string(&s.secondary_positions).map_err(|_| rusqlite::Error::InvalidQuery)?;
        insert.execute(params![
            s.username,
            s.nationality,
            s.current_club,
            s.current_club_slug,
            league,
            s.current_league_name,
            s.primary_pos,
            secondary,
            s.total_apps,
            s.avg_rating,
            s.consistency_20,
            s.playstyle_tag,
            json,
            card.main,
            if role.is_empty() { "ALL" } else { role }
        ])?;
    }
    drop(insert);
    tx.commit()
}

pub fn dossier(c: &Connection, name: &str, label: &str, league: &str, role: &str) -> Option<PlayerDossier> {
    let identity = db::player_summary(c, name, None)?;
    let uid = identity.stats.account?;
    let current = scouting_season::current(c);
    let rows = prior(c, &current, Some(label), Some(uid)).ok()?;
    let card = card(
        &rows,
        &identity.username,
        &identity.nationality,
        label,
        league,
        role,
    )?;
    let selected = (!role.is_empty() && role != "ALL").then_some(role);
    let competition = (!league.is_empty()).then_some(league);
    let mut career = scouting_season::career(c, uid, selected, competition).ok()?;
    career.retain(|s| s.season == label);
    let recent = rows
        .iter()
        .filter(|g| selected.is_none_or(|r| r == g.role) && competition.is_none_or(|l| l == g.league))
        .filter_map(|g| {
            Some(RecentMatchRow {
                season: label.into(),
                match_date: g.played.chars().take(10).collect(),
                kickoff: g.played.clone(),
                team_name: g.team.clone(),
                position: g.role.clone(),
                opponent: g.opponent.clone(),
                result: String::new(),
                score: String::new(),
                match_rating: g.values[0]?,
                goals: g.values[4].map(|v| v as i32),
                assists: g.values[5].map(|v| v as i32),
                passes: g.values[1].map(|v| v as i32),
                tackles: g.values[2].map(|v| v as i32),
            })
        })
        .take(20)
        .collect();
    let shortlisted = c
        .query_row(
            "SELECT EXISTS(SELECT 1 FROM shortlists WHERE username=?1 COLLATE NOCASE)",
            [crate::identity::shortlist_key(c, name)],
            |r| r.get(0),
        )
        .unwrap_or(false);
    Some(PlayerDossier {
        summary: card.summary,
        leagues: card.leagues,
        season_career: career,
        recent_matches: recent,
        position_splits: vec![],
        percentiles: vec![],
        similar: vec![],
        heatmap_21x14: vec![],
        shortlisted,
        form: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "read-only scope checks against the isolated S20 design library"]
    fn native_period_samples() {
        let path=std::path::PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(path.is_absolute() && path.components().any(|c|c.as_os_str()=="validation") && path.is_file());
        let find=|username:&str,label:&str,role:&str,league:&str,main:bool|{
            let start=std::time::Instant::now();
            let f=db::ScoutFilter{season:label.to_owned(),main_only:main,..Default::default()};
            let rows=db::search_players_filtered(&path,username,role,league,"apps",false,&f,5000);
            eprintln!("{label} {role} {league} main={main} {} cards in {:?}",rows.len(),start.elapsed());
            rows
        };
        let full=find("","S19","ALL","ALL",false);
        assert!(full.len()>500);
        assert!(full.iter().all(|p|p.stats.account.is_some() && p.stats.season.label=="S19" && p.vpg_index==0.));
        let subset=find("","S19","CDM","ALL",false);
        let main=find("","S19","CDM","ALL",true);
        assert!(!main.is_empty() && main.len()<subset.len());
        assert!(main.iter().all(|p|p.stats.roles.first().is_some_and(|r|r.role=="CDM")));
        assert_eq!(find("ttttax","S18","CDM","ALL",false)[0].total_apps,17);
        assert!(find("ttttax","S18","CDM","ALL",true).is_empty());
        assert!(find("ttttax","S18","CDM","Championship-B",false).is_empty());
        let live=find("ttttax","S20","CDM","Championship-B",true);
        assert_eq!(live[0].stats.roles[0].matches,9);
        for (label,league,expected) in [("S18","",17),("S18","Championship-B",0),
            ("S20","Championship-B",9),("S20","",13)]{
            let cmp=crate::scouting_compare::build_scoped_comparison(
                &path,"ttttax","InsideFrezeR",Some(label),Some("CDM"),league).unwrap();
            assert_eq!(cmp.snap_a.apps,expected);
            if label=="S18"{
                assert!(cmp.rows.iter().all(|r|r.winner==0));
                assert!(cmp.attributes.is_empty() && cmp.spider_a.is_empty() && cmp.snap_a.vpg_index==0.);
            }
        }
    }

    fn example() -> Connection {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE player_matches(match_id,username,vpg_user_id,season,position,team_name,team_slug,
                match_date,opponent,match_rating,passes_made,tackles_made,shots,goals,assists,saves,clean_sheet,team_gf,team_ga,is_forfeit);
            CREATE TABLE fixtures(match_id,league_slug,kickoff_utc,status,is_forfeit,season);
            CREATE TABLE studio_sample_cache(match_id,uid,league_slug,season,evidence,lineup_linked,keeper_goals);
            CREATE TABLE studio_changed_fixtures(mid);
            INSERT INTO player_matches VALUES
              (1,'old',7,'S19','CDM','Previous','old','2026-01-01','Other',7.0,10,1,1,0,1,0,0,0,0,0),
              (2,'old',7,'S19','CM','Previous','old','2026-01-02','Other',7.0,10,0,1,0,0,0,0,0,0,0),
              (3,'old',7,'S19','CDM','Previous','old','2026-01-03','Other',8.0,0,0,0,0,0,0,0,0,0,0),
              (4,'old',7,'S19','GK','Previous','old','2026-01-04','Other',8.0,3,0,0,0,0,5,0,1,1,0),
              (5,'old',7,'S19','GK','Previous','old','2026-01-05','Other',8.0,3,0,0,0,0,9,0,1,1,1),
              (6,'old',7,'S19','ST','Previous','old','2026-01-06','Other',9.0,2,0,2,2,0,0,1,2,0,0),
              (6,'alias',7,'S18','ST','Previous','old','2026-01-06','Other',9.0,2,0,2,2,0,0,1,2,0,0);
            INSERT INTO fixtures VALUES(4,'West','2026-01-04 18:00','complete',0,'S19');
            INSERT INTO studio_sample_cache VALUES(4,7,'West','S19','observed',1,1);").unwrap();
        c
    }

    #[test]
    fn archive_keeps_coverage_separate_from_reports_and_leagues() {
        let c = example();
        let rows = prior(&c, "S20", Some("S19"), Some(7)).unwrap();
        assert_eq!(rows.len(), 4);
        assert!(rows
            .iter()
            .filter(|r| !r.linked)
            .all(|r| r.ga.is_none() && r.values[7].is_none()));
        let scoped = card(&rows, "renamed", "NL", "S19", "", "CDM").unwrap();
        assert_eq!(scoped.main, "CDM");
        let s = scoped.summary;
        assert_eq!((s.total_apps, s.avg_rating, s.stats.season.apps), (2, 7.5, 4));
        assert_eq!(s.stats.field_reports[0], 1);
        assert_eq!(s.stats.season.goals, None);
        assert!(s.stats.attributes.is_empty() && s.vpg_index == 0.);
        assert!(card(&rows, "renamed", "NL", "S19", "West", "CDM").is_none());
        let keeper = card(&rows, "renamed", "NL", "S19", "West", "GK").unwrap().summary;
        assert_eq!(
            (keeper.stats.roles[0].paired_saves, keeper.stats.roles[0].faced),
            (5, 6)
        );
        c.execute("INSERT INTO studio_changed_fixtures VALUES(4)", [])
            .unwrap();
        assert_eq!(prior(&c, "S20", Some("S19"), Some(7)).unwrap().len(), 3);
        assert!(prior(&c, "S20", Some("S20"), Some(7)).unwrap().is_empty());
        assert!(prior(&c, "S20", Some("S19a"), Some(7)).unwrap().is_empty());
    }
}
