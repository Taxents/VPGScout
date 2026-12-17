use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

#[path = "library.rs"]
mod library;
pub use library::*;

pub fn locate_db_path() -> PathBuf {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));

    let candidates = [
        exe_dir.join("data").join("vpg_intelligence.sqlite"),
        exe_dir.join("vpg_intelligence.sqlite"),

    ];
    for c in &candidates {
        if c.exists() {
            return c.canonicalize().unwrap_or_else(|_| c.clone());
        }
    }
    exe_dir.join("data").join("vpg_intelligence.sqlite")
}

pub fn locate_runs_dir() -> PathBuf {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));

    let candidates = [
        exe_dir.join("runs"),
        PathBuf::from("fc27_cv_analytics/runs"),
        PathBuf::from("../fc27_cv_analytics/runs"),
        exe_dir.join("../../fc27_cv_analytics/runs"),
        exe_dir.join("../../../fc27_cv_analytics/runs"),
    ];
    for c in &candidates {
        if c.exists() {
            return c.canonicalize().unwrap_or_else(|_| c.clone());
        }
    }
    exe_dir.join("runs")
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LeagueRow {
    pub league_slug: String,
    pub name: String,
    pub region: String,
    pub tier_rank: i32,
    pub tier_weight: f64,
    pub sync_mode: String,
    pub teams_count: i32,
    pub fixtures_count: i32,
    pub lb_players: i32,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TableRow {
    pub position: i32,
    pub team_name: String,
    pub team_slug: String,
    pub played: i32,
    pub wins: i32,
    pub draws: i32,
    pub losses: i32,
    pub goals_for: i32,
    pub goals_against: i32,
    pub goal_diff: i32,
    pub points: i32,
    pub club_elo: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FixtureRow {
    pub match_id: i64,
    pub league_slug: String,
    pub league_name: String,
    pub kickoff_utc: String,
    pub home_slug: String,
    pub status: String,
    pub home_team: String,
    pub away_team: String,
    pub home_score: Option<i32>,
    pub away_score: Option<i32>,
    pub home_formation: String,
    pub away_formation: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct StatsSummary {
    #[serde(default)]
    pub field_reports:Vec<i32>,
    #[serde(default)]
    pub shots_pg:f64,
    #[serde(default)]
    pub appearances:i32,
    #[serde(default)]
    pub league:String,
    #[serde(default)]
    pub role_filter:String,
    #[serde(default)]
    pub season: crate::scouting_season::Season,
    #[serde(default)]
    pub attributes: Vec<crate::scouting_attributes::Attribute>,
    #[serde(default)]
    pub basis: String,
    #[serde(default)]
    pub account: Option<i64>,
    #[serde(default)]
    pub unavailable: i32,
    #[serde(default)]
    pub roles: Vec<crate::scouting_stats::RoleLine>,
    #[serde(default)]
    pub goals: i32,
    #[serde(default)]
    pub assists: i32,
    #[serde(default)]
    pub tackles: i32,
    #[serde(default)]
    pub passes: i32,
    #[serde(default)]
    pub saves: i32,
    #[serde(default)]
    pub clean_sheets: i32,
    #[serde(default)]
    pub red_cards: i32,
    #[serde(default)]
    pub goals_pg: f64,
    #[serde(default)]
    pub assists_pg: f64,
    #[serde(default)]
    pub tackles_pg: f64,
    #[serde(default)]
    pub passes_pg: f64,
    #[serde(default)]
    pub saves_pg: f64,
    #[serde(default)]
    pub clean_sheet_pct: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct Pillars {
    #[serde(default)]
    pub output: f64,
    #[serde(default)]
    pub pedigree_elo: f64,
    #[serde(default)]
    pub vod_tactical: Option<f64>,
    #[serde(default)]
    pub team_carry: f64,
    #[serde(default)]
    pub consistency: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlayerSummary {
    pub username: String,
    pub display_name: String,
    pub nationality: String,
    pub current_club: String,
    pub current_club_slug: String,
    pub current_league_slug: String,
    pub current_league_name: String,
    pub primary_pos: String,
    pub secondary_positions: Vec<String>,
    pub total_apps: i32,
    pub vod_apps: i32,
    pub avg_rating: f64,
    pub vpg_index: f64,
    pub star_rating: f64,
    pub consistency_20: i32,
    pub hidden_gem_delta: f64,
    pub confidence_tier: String,
    pub tier_verdict: String,
    pub playstyle_tag: String,
    pub manager_bio: String,
    pub pillars: Pillars,
    pub pros: Vec<String>,
    pub cons: Vec<String>,
    pub clubs_history: Vec<String>,
    pub stats: StatsSummary,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PosSplitRow {
    pub position_group: String,
    pub apps: i32,
    pub avg_rating: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct RecentMatchRow {
    pub season: String,
    pub match_date: String,
    #[serde(default)]
    pub kickoff: String,
    pub team_name: String,
    pub opponent: String,
    pub result: String,
    pub score: String,
    pub position: String,
    pub match_rating: f64,
    pub goals: Option<i32>,
    pub assists: Option<i32>,
    pub tackles: Option<i32>,
    pub passes: Option<i32>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SimilarPlayer {
    pub username: String,
    pub current_club: String,
    pub primary_pos: String,
    pub vpg_index: f64,
    pub star_rating: f64,
    pub playstyle_tag: String,
    pub similarity_pct: f64,
}

#[derive(Clone, Debug)]
pub struct PlayerDossier {
    pub leagues:Vec<crate::scouting_season::Competition>,
    pub summary: PlayerSummary,
    pub season_career: Vec<SeasonCareerRow>,
    pub position_splits: Vec<PosSplitRow>,
    pub recent_matches: Vec<RecentMatchRow>,
    pub percentiles: Vec<(String, i32)>,
    pub similar: Vec<SimilarPlayer>,
    pub heatmap_21x14: Vec<Vec<f64>>,
    pub shortlisted: bool,
    pub form: Option<(f64, f64)>,
}

#[derive(Clone, Debug)]
pub struct ShortlistRow {
    pub username: String,
    pub status: String,
    pub target_role: String,
    pub primary_pos: String,
    pub current_club: String,
    pub vpg_index: f64,
    pub star_rating: f64,
    pub consistency_20: i32,
}

#[derive(Clone, Debug, Default)]
pub struct ClubCompetitionRow {
    pub league: String,
    pub pos: i32,
    pub played: i32,
    pub w: i32,
    pub d: i32,
    pub l: i32,
    pub gf: i32,
    pub ga: i32,
    pub pts: i32,
}

#[derive(Clone, Debug, Default)]
pub struct ClubLeader {
    pub title: String,
    pub username: String,
    pub pos: String,
    pub metric: String,
}

#[derive(Clone, Debug, Default)]
pub struct ClubOverview {
    pub played: i32,
    pub wins: i32,
    pub draws: i32,
    pub losses: i32,
    pub gf: i32,
    pub ga: i32,
    pub clean_sheets: i32,
    pub home_record: String,
    pub away_record: String,
    pub recent_form: Vec<String>,
    pub competitions: Vec<ClubCompetitionRow>,
    pub leaders: Vec<ClubLeader>,
    pub top_xi_index: f64,
    pub squad_avg_rating: f64,
    pub depth_line: String,
}

#[derive(Clone, Debug)]
pub struct ClubDossier {
    pub team_name: String,
    pub team_slug: String,
    pub league_name: String,
    pub table_row: Option<TableRow>,
    pub squad: Vec<PlayerSummary>,
    pub contracts: bool,
    pub recent_fixtures: Vec<FixtureRow>,
    pub formation_summary: String,
    pub index_leaders: String,
    pub overview: ClubOverview,
}

pub fn count_indexed_players(db_path: &Path) -> i32 {
    let Ok(conn) = open_conn(db_path) else { return 0 };
    conn.query_row("SELECT COUNT(*) FROM player_ratings", [], |r| r.get(0))
        .unwrap_or(0)
}

pub fn get_leagues(db_path: &Path) -> Vec<LeagueRow> {
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    let mut stmt = match conn.prepare(
        "SELECT l.league_slug, l.name, '' AS region, COALESCE(l.tier_rank, 5), COALESCE(l.tier_weight, 0.75), COALESCE(l.sync_mode, 'stats_only'),
                (SELECT COUNT(*) FROM league_tables t WHERE t.league_slug=l.league_slug AND t.season=l.season) AS teams_count,
                (SELECT COUNT(*) FROM fixtures f WHERE f.league_slug=l.league_slug AND f.season=l.season) AS fixtures_count,
                (SELECT COUNT(DISTINCT username) FROM vpg_leaderboards lb WHERE lb.league_slug=l.league_slug AND lb.season=l.season) AS lb_players
         FROM leagues l ORDER BY l.tier_rank ASC, l.name ASC",
    ) {
        Ok(s) => s,
        Err(_) => return vec![],
    };
    stmt.query_map([], |r| {
        let slug: String = r.get(0)?;
        let _unused_region: String = r.get(2)?;
        Ok(LeagueRow {
            region: league_region(&slug).to_string(),
            league_slug: slug,
            name: r.get(1)?,
            tier_rank: r.get(3)?,
            tier_weight: r.get(4)?,
            sync_mode: r.get(5)?,
            teams_count: r.get(6)?,
            fixtures_count: r.get(7)?,
            lb_players: r.get(8)?,
        })
    })
    .map(|it| it.filter_map(|x| x.ok()).collect())
    .unwrap_or_default()
}

pub fn get_league_table(db_path: &Path, league_slug: &str) -> Vec<TableRow> {
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    let mut stmt = match conn.prepare(
        "SELECT t.position, t.team_name, t.team_slug, t.played, t.wins, t.draws, t.losses,
                t.goals_for, t.goals_against, t.goal_diff, t.points,
                COALESCE(c.elo_rating, t.elo_rating) AS club_elo
         FROM league_tables t
         LEFT JOIN clubs c ON c.team_slug = t.team_slug
         WHERE t.league_slug=?1 AND t.season=(SELECT season FROM leagues WHERE league_slug=?1)
         ORDER BY t.position ASC, t.points DESC, t.goal_diff DESC",
    ) {
        Ok(s) => s,
        Err(_) => return vec![],
    };
    let rows: Vec<TableRow> = stmt
        .query_map(params![league_slug], |r| {
            Ok(TableRow {
                position: r.get(0)?,
                team_name: r.get(1)?,
                team_slug: r.get(2)?,
                played: r.get(3)?,
                wins: r.get(4)?,
                draws: r.get(5)?,
                losses: r.get(6)?,
                goals_for: r.get(7)?,
                goals_against: r.get(8)?,
                goal_diff: r.get(9)?,
                points: r.get(10)?,
                club_elo: r.get(11)?,
            })
        })
        .map(|it| it.filter_map(|x| x.ok()).collect())
        .unwrap_or_default();

    rows
}

pub fn get_fixtures(db_path: &Path, league_slug: Option<&str>, team_q: Option<&str>, limit: i32) -> Vec<FixtureRow> {
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    let mut clauses=vec![
        "f.status='complete' AND f.is_forfeit=0 AND l.season=f.season AND f.home_score IS NOT NULL
         AND f.away_score IS NOT NULL AND julianday(f.kickoff_utc)<=julianday('now')".to_string()
    ];
    let mut args: Vec<String> = vec![];
    if let Some(lg) = league_slug {
        if !lg.is_empty() && lg != "ALL" {
            clauses.push(format!("f.league_slug = ?{}", args.len() + 1));
            args.push(lg.to_string());
        }
    }
    if let Some(tq) = team_q {
        let t = tq.trim().to_lowercase();
        if !t.is_empty() {
            let p1 = args.len() + 1;
            clauses.push(format!("(LOWER(f.home_slug)=?{p1} OR LOWER(f.away_slug)=?{p1})
                AND l.sync_mode IN ('full_vod','stats_only')"));
            args.push(t);
        }
    }
    let where_sql = if clauses.is_empty() {
        String::new()
    } else {
        format!("WHERE {}", clauses.join(" AND "))
    };
    let sql = format!(
        "SELECT f.match_id, f.league_slug, COALESCE(l.name, f.league_slug), COALESCE(f.kickoff_utc,''),
                COALESCE(f.status,''), COALESCE(f.home_team,''), COALESCE(f.away_team,''),
                f.home_score, f.away_score, COALESCE(f.home_formation,''), COALESCE(f.away_formation,''), COALESCE(f.home_slug,'')
         FROM fixtures f LEFT JOIN leagues l ON l.league_slug=f.league_slug
         {where_sql}
         ORDER BY f.kickoff_utc DESC, f.match_id DESC LIMIT {limit}"
    );
    let mut stmt = match conn.prepare(&sql) {
        Ok(s) => s,
        Err(_) => return vec![],
    };
    let refs: Vec<&dyn rusqlite::ToSql> = args.iter().map(|s| s as &dyn rusqlite::ToSql).collect();
    stmt.query_map(refs.as_slice(), |r| {
        Ok(FixtureRow {
            match_id: r.get(0)?,
            league_slug: r.get(1)?,
            league_name: r.get(2)?,
            kickoff_utc: r.get(3)?,
            status: r.get(4)?,
            home_team: r.get(5)?,
            away_team: r.get(6)?,
            home_score: r.get(7)?,
            away_score: r.get(8)?,
            home_formation: r.get(9)?,
            away_formation: r.get(10)?,
            home_slug: r.get(11)?,
        })
    })
    .map(|it| it.filter_map(|x| x.ok()).collect())
    .unwrap_or_default()
}

fn row_to_player(r: &rusqlite::Row) -> rusqlite::Result<PlayerSummary> {
    let sec_json: String = r.get::<_, Option<String>>(8)?.unwrap_or_default();
    let pil_json: String = r.get::<_, Option<String>>(20)?.unwrap_or_default();
    let pros_json: String = r.get::<_, Option<String>>(21)?.unwrap_or_default();
    let cons_json: String = r.get::<_, Option<String>>(22)?.unwrap_or_default();
    let clubs_json: String = r.get::<_, Option<String>>(23)?.unwrap_or_default();
    let stats_json: String = r.get::<_, Option<String>>(24)?.unwrap_or_default();

    Ok(PlayerSummary {
        username: r.get(0)?,
        display_name: r.get(1)?,
        nationality: r.get::<_, Option<String>>(2)?.unwrap_or_default(),
        current_club: r.get::<_, Option<String>>(3)?.unwrap_or_default(),
        current_club_slug: r.get::<_, Option<String>>(4)?.unwrap_or_default(),
        current_league_slug: r.get::<_, Option<String>>(5)?.unwrap_or_default(),
        current_league_name: r.get::<_, Option<String>>(6)?.unwrap_or_default(),
        primary_pos: r.get::<_, Option<String>>(7)?.unwrap_or_default(),
        secondary_positions: serde_json::from_str(&sec_json).unwrap_or_default(),
        total_apps: r.get(9)?,
        vod_apps: r.get(10)?,
        avg_rating: r.get(11)?,
        vpg_index: r.get(12)?,
        star_rating: r.get(13)?,
        consistency_20: r.get(14)?,
        hidden_gem_delta: r.get(15)?,
        confidence_tier: r.get::<_, Option<String>>(16)?.unwrap_or_default(),
        tier_verdict: r.get::<_, Option<String>>(17)?.unwrap_or_default(),
        playstyle_tag: r.get::<_, Option<String>>(18)?.unwrap_or_default(),
        manager_bio: r.get::<_, Option<String>>(19)?.unwrap_or_default(),
        pillars: serde_json::from_str(&pil_json).unwrap_or_default(),
        pros: serde_json::from_str(&pros_json).unwrap_or_default(),
        cons: serde_json::from_str(&cons_json).unwrap_or_default(),
        clubs_history: serde_json::from_str(&clubs_json).unwrap_or_default(),
        stats: serde_json::from_str(&stats_json).unwrap_or_default(),
    })
}

const PLAYER_SELECT: &str = "SELECT username, display_name, nationality, current_club, current_club_slug,
    current_league_slug, current_league_name, primary_pos, secondary_positions,
    total_apps, vod_apps, avg_rating, vpg_index, fm_stars, consistency_20,
    hidden_gem_delta, confidence_tier, tier_verdict, playstyle_tag, manager_bio,
    pillars_json, pros_json, cons_json, clubs_history_json, stats_summary_json
    FROM player_ratings";

pub fn search_players(
    db_path: &Path,
    query: &str,
    pos: &str,
    league_slug: &str,
    sort_col: &str,
    sort_asc: bool,
    limit: usize,
) -> Vec<PlayerSummary> {
    search_players_filtered(db_path,query,pos,league_slug,sort_col,sort_asc,&ScoutFilter::default(),limit)
}

#[derive(Clone, Debug, Default,Serialize,Deserialize)]
#[serde(default)]
pub struct ScoutFilter {
    pub season:String,
    pub rules:Vec<crate::scouting_search::Rule>,
    pub main_only:bool,
    pub any:bool,
    pub min_apps: i32,
    pub min_avg: f64,
    pub min_index: f64,
    pub min_cons: i32,
    pub min_goals_pg: f64,
    pub min_assists_pg: f64,
    pub min_tackles_pg: f64,
    pub min_passes_pg: f64,
    pub min_cs_pct: f64,
    pub nationality: String,
    pub exclude_club: String,
    pub hidden_gems_only: bool,
    pub video_only: bool,
    pub linked_only: bool,
}

pub fn search_players_filtered(
    db_path: &Path,
    query: &str,
    pos: &str,
    league_slug: &str,
    sort_col: &str,
    sort_asc: bool,
    filter: &ScoutFilter,
    limit: usize,
) -> Vec<PlayerSummary> {
    search_page(db_path,query,pos,league_slug,sort_col,sort_asc,filter,limit,0)
}

pub fn search_page(db_path:&Path,query:&str,pos:&str,league_slug:&str,sort_col:&str,
                   sort_asc:bool,filter:&ScoutFilter,limit:usize,skip:usize)->Vec<PlayerSummary>{
    // Apply every predicate before limiting the result. Deserialize
    // complete player profiles only for rows actually displayed.
    use rusqlite::types::Value;
    let Ok(conn) = open_conn(db_path) else {return Vec::new()};
    let mut args=Vec::<Value>::new();
    let mut conditions=Vec::<String>::new();
    let mut order=String::new();
    let q=query.trim().to_lowercase();
    if !q.is_empty() {
        args.push(q.clone().into());
        let index=q.strip_prefix('#').unwrap_or(&q).parse::<i64>().ok().filter(|v|*v>0);
        let mut term="instr(lower(username),?1)>0 OR instr(lower(current_club),?1)>0 OR instr(lower(playstyle_tag),?1)>0".to_string();
        // Keep exact-handle lookup available for all numeric usernames.
        // Old handles resolve through a stable ID only when unambiguous.
        let resolved=index.or_else(||crate::identity::participant(&conn,&q));
        if let Some(uid)=resolved {
            args.push(uid.into());
            term.push_str(" OR json_extract(stats_summary_json,'$.account')=?2");
            order.push_str("CASE WHEN json_extract(stats_summary_json,'$.account')=?2 THEN 0 WHEN lower(username)=?1 THEN 1 ELSE 2 END, ");
        } else {order.push_str("CASE WHEN lower(username)=?1 THEN 0 ELSE 1 END, ");}
        conditions.push(format!("({term})"));
    }
    if !pos.is_empty() && pos!="ALL" {
        args.push(pos.to_string().into());
        conditions.push(format!("primary_pos=?{}",args.len()));
    }
    let scoped=!league_slug.is_empty() && league_slug!="ALL";
    if scoped {
        args.push(league_slug.to_owned().into());
        conditions.push(format!("current_league_slug=?{}",args.len()));
        args.push(if pos.is_empty() {"ALL"}else{pos}.to_owned().into());
        conditions.push(format!("selection=?{}",args.len()));
    }
    let all_roles=pos.is_empty() || pos=="ALL";
    let current=crate::scouting_season::current(&conn);
    let season=if filter.season.is_empty(){&current}else{&filter.season};
    let historical=season!=&current;
    if historical {
        if crate::scouting_period::stage(&conn,&current,season,if scoped{league_slug}else{""},pos).is_err(){return Vec::new();}
    }else if !filter.season.is_empty(){
        args.push(season.to_owned().into());
        conditions.push(format!("json_extract(stats_summary_json,'$.season.label')=?{}",args.len()));
    }
    if crate::scouting_search::stage_evidence(&conn,db_path,filter,league_slug,pos,season).is_err(){return Vec::new();}
    crate::scouting_search::conditions(filter,league_slug,pos,historical,&mut args,&mut conditions);
    let appearances=if all_roles {"coalesce(nullif(json_extract(stats_summary_json,'$.season.apps'),0),total_apps)"}else{"coalesce(json_extract(stats_summary_json,'$.appearances'),total_apps)"};
    let avg=if all_roles {"coalesce(json_extract(stats_summary_json,'$.season.rating'),
        CASE WHEN json_extract(stats_summary_json,'$.basis')<>'archive'
        OR coalesce(json_extract(stats_summary_json,'$.season.label'),'')='' THEN nullif(avg_rating,0) END)"}
        else{"nullif(avg_rating,0)"};
    for (field,min) in [(appearances,filter.min_apps as f64),(avg,filter.min_avg),
        ("vpg_index",filter.min_index),("consistency_20",filter.min_cons as f64),
        ("json_extract(stats_summary_json,'$.goals_pg')",filter.min_goals_pg),
        ("json_extract(stats_summary_json,'$.assists_pg')",filter.min_assists_pg),
        ("json_extract(stats_summary_json,'$.tackles_pg')",filter.min_tackles_pg),
        ("json_extract(stats_summary_json,'$.passes_pg')",filter.min_passes_pg),
        ("json_extract(stats_summary_json,'$.clean_sheet_pct')",filter.min_cs_pct)] {
        if min.is_finite() && min>0. {
            args.push(min.into());conditions.push(format!("{field}>=?{}",args.len()));
        }
    }
    // On a linked profile, a threshold must come from enough reports for
    // that field. Grade-only appearances cannot qualify a one-game rate.
    // Older aggregate leaderboards have no per-field presence information.
    if filter.min_apps > 0 {
        let limits = [(0,filter.min_passes_pg), (1,filter.min_tackles_pg),
                      (3,filter.min_goals_pg), (4,filter.min_assists_pg), (6,filter.min_cs_pct)];
        for (i,min) in limits {
            if !min.is_finite() || min<=0. { continue; }
            args.push(i64::from(filter.min_apps).into());
            conditions.push(format!("(json_extract(stats_summary_json,'$.basis')!='linked fixtures'
                OR json_extract(stats_summary_json,'$.field_reports[{i}]')>=?{})",args.len()));
        }
    }
    if !filter.nationality.trim().is_empty(){
        args.push(filter.nationality.trim().to_lowercase().into());
        conditions.push(format!("instr(lower(nationality),?{})>0",args.len()));
    }
    if !filter.exclude_club.trim().is_empty() {
        args.push(filter.exclude_club.trim().to_lowercase().into());
        conditions.push(format!("instr(lower(coalesce(current_club,'')),?{})=0",args.len()));
    }
    if filter.hidden_gems_only {conditions.push("hidden_gem_delta>=4".into());}
    if filter.linked_only {
        conditions.push("json_extract(stats_summary_json,'$.basis')='linked fixtures' AND json_array_length(stats_summary_json,'$.roles')>0".into());
    }
    let sort=match sort_col {
        "username"=>"username COLLATE NOCASE", "pos"=>"primary_pos",
        "club"=>"current_club COLLATE NOCASE", "league"=>"current_league_name COLLATE NOCASE",
        "playstyle"=>"playstyle_tag COLLATE NOCASE", "apps"=>appearances,
        "avg"=>avg, "rating"=>"nullif(fm_stars,0)", "cons"=>"nullif(consistency_20,0)",
        "goals"|"Goals" if all_roles=>"json_extract(stats_summary_json,'$.season.goals')",
        "assists"|"Assists" if all_roles=>"json_extract(stats_summary_json,'$.season.assists')",
        "goals"|"Goals"=>"CASE WHEN json_extract(stats_summary_json,'$.field_reports[3]')>0 THEN json_extract(stats_summary_json,'$.goals') END",
        "assists"|"Assists"=>"CASE WHEN json_extract(stats_summary_json,'$.field_reports[4]')>0 THEN json_extract(stats_summary_json,'$.assists') END",
        "gem"=>"hidden_gem_delta",_=>"nullif(vpg_index,0)",
    };
    let direction=if sort_asc {"ASC"} else {"DESC"};
    let criteria=if conditions.is_empty() {String::new()} else {format!("WHERE {}",conditions.join(" AND "))};
    let limit=limit.min(i64::MAX as usize);
    let select=if historical{PLAYER_SELECT.replace("FROM player_ratings","FROM temp.scout_history")}
    else if scoped{PLAYER_SELECT.replace("FROM player_ratings","FROM studio_scoped_cards")}
    else if all_roles {PLAYER_SELECT.to_owned()}else{
        PLAYER_SELECT.replace("FROM player_ratings","FROM studio_role_cards")
    };
    let sql=format!("{select} {criteria} ORDER BY {order}{sort} {direction} NULLS LAST,username COLLATE NOCASE ASC LIMIT {limit} OFFSET {skip}");
    let Ok(mut statement)=conn.prepare(&sql) else {return Vec::new()};
    let Ok(rows)=statement.query_map(rusqlite::params_from_iter(args.iter()),row_to_player) else {return Vec::new()};
    // Account-backed names such as Nixx_st can resemble generated slots.
    rows.flatten().filter(|p|!p.stats.roles.is_empty() || !p.stats.season.leagues.is_empty() || !is_placeholder_slot(&p.username)).collect()
}

pub(crate) fn player_summary(conn:&Connection,username:&str,pos:Option<&str>)->Option<PlayerSummary>{
    let handle=username.trim().to_lowercase();
    let mut role_clause=String::new();
    let select=if let Some(role)=pos {
        role_clause.push_str(" AND primary_pos=?2");
        let text=PLAYER_SELECT.replace("FROM player_ratings","FROM studio_role_cards");
        let sql=format!("{text} WHERE lower(username)=?1{role_clause} LIMIT 1");
        return conn.query_row(&sql,params![handle,role],row_to_player).ok();
    }else{PLAYER_SELECT};
    let sql=format!("{select} WHERE LOWER(username)=?1 LIMIT 1");
    conn.query_row(&sql,params![handle],row_to_player).ok()
}

pub fn get_player_summary(db_path:&Path,username:&str)->Option<PlayerSummary>{
    player_summary(&open_conn(db_path).ok()?,username,None)
}

pub(crate) fn scoped_summary(c:&Connection,username:&str,role:Option<&str>,league:&str)->Option<PlayerSummary>{
    if league.is_empty() || league=="ALL"{return player_summary(c,username,role);}
    let select=PLAYER_SELECT.replace("FROM player_ratings","FROM studio_scoped_cards");
    let sql=format!("{select} WHERE lower(username)=?1 AND current_league_slug=?2 AND selection=?3");
    c.query_row(&sql,params![username.trim().to_lowercase(),league,role.unwrap_or("ALL")],row_to_player).ok()
}

pub fn get_player_dossier(db_path:&Path,username:&str)->Option<PlayerDossier>{
    get_player_dossier_for_pos(db_path,username,None)
}

/// Read both tables from one ordered sample. Missing counters cannot turn
/// into a zero in a match row or silently remove its VPG grade.
fn scouting_history(conn:&Connection, uid:i64, role:Option<&str>, basis:&str)
        -> rusqlite::Result<(Vec<SeasonCareerRow>,Vec<RecentMatchRow>)> {
    scouting_history_for(conn,uid,role,basis,None,None)
}

fn scouting_history_for(conn:&Connection,uid:i64,role:Option<&str>,basis:&str,league:Option<&str>,season:Option<&str>)
        -> rusqlite::Result<(Vec<SeasonCareerRow>,Vec<RecentMatchRow>)> {
    type Stint=(String,String,String,String);
    let mut groups=std::collections::BTreeMap::<Stint,(i32,f64,[i32;5],[i32;5])>::new();
    let mut recent=Vec::new();
    let mut st=conn.prepare(
        "SELECT coalesce(season,''),coalesce(team_name,''),coalesce(league_slug,''),studio_role,
                coalesce(date(verified_kickoff),''),coalesce(opponent,''),coalesce(team_result,''),
                team_gf,team_ga,coalesce(position,''),match_rating,passes_made,tackles_made,
                shots,goals,assists,saves,clean_sheet,coalesce(datetime(verified_kickoff),'')
         FROM studio_reported_matches
         WHERE vpg_user_id=?1 AND (?2 IS NULL OR studio_role=?2) AND studio_basis=?3
           AND (?4 IS NULL OR league_slug=?4) AND (?5 IS NULL OR season=?5)
         ORDER BY verified_kickoff DESC,match_id DESC")?;
    let mut records=st.query(params![uid,role,basis,league,season])?;
    while let Some(row)=records.next()? {
        let stint:Stint=(row.get(0)?,row.get(1)?,row.get(2)?,row.get(3)?);
        let mut v=[None;8];
        for (i,value) in v.iter_mut().enumerate(){*value=row.get(10+i)?;}
        crate::scouting_stats::sanitize(&stint.3,&mut v);
        let Some(grade)=v[0] else {continue};
        let counters=[4,5,2,1,7].map(|i|v[i].map(|n|n as i32));
        if recent.len()<20 {
            let result:String=row.get(6)?;
            let score=match (row.get::<_,Option<i32>>(7)?,row.get::<_,Option<i32>>(8)?) {
                (Some(gf),Some(ga)) if !result.is_empty()=>format!("{gf}-{ga}"),
                _=>String::new(),
            };
            recent.push(RecentMatchRow {
                kickoff:row.get(18)?,
                season:stint.0.clone(),team_name:stint.1.clone(),match_date:row.get(4)?,
                opponent:row.get(5)?,result,score,position:row.get(9)?,match_rating:grade,
                goals:counters[0],assists:counters[1],tackles:counters[2],passes:counters[3],
            });
        }
        let (apps,grades,totals,valid)=groups.entry(stint).or_default();
        *apps+=1;
        *grades+=grade;
        for (i,field) in counters.into_iter().enumerate() {
            if let Some(value)=field {totals[i]+=value;valid[i]+=1;}
        }
    }
    let mut career=Vec::new();
    for ((season,team_name,slug,position_group),(apps,grades,totals,valid)) in groups {
        let (name,_)=league_meta(&slug);
        let [goals,assists,tackles,passes,clean_sheets]=totals;
        career.push(SeasonCareerRow{
            season,team_name,league_name:if name=="VPG"{String::new()}else{name.into()},
            position_group,apps,avg_rating:grades/f64::from(apps),
            goals,assists,tackles,passes,clean_sheets,valid,
        });
    }
    career.sort_by_key(|s|std::cmp::Reverse((
        s.season.trim_start_matches('S').parse::<i32>().unwrap_or_default(),s.apps)));
    Ok((career,recent))
}

#[test]
fn scouting_history_keeps_grade_when_counters_are_missing() {
    let c = Connection::open_in_memory().unwrap();
    c.execute_batch(
        "CREATE TABLE studio_reported_matches(season,team_name,league_slug,studio_role,
        verified_kickoff,opponent,team_result,team_gf,team_ga,position,match_rating,
        passes_made,tackles_made,shots,goals,assists,saves,clean_sheet,vpg_user_id,match_id);
        INSERT INTO studio_reported_matches VALUES
        ('S1','Club','','CM','2026-03-01','A','W',1,0,'LCM',7.0,12,0,1,0,NULL,0,1,5,21),
        ('S1','Club','','CM','2026-03-02','B','D',0,0,'RCM',8.0,0,0,0,0,0,3,1,5,22),
        ('S1','Club','','CB','2026-03-03','C','W',3,2,'CB',6.0,7,5,0,0,2,0,0,5,23),
        ('S1','Club','','CM','2026-03-04','D','W',1,0,'RCM',9.0,40,1,0,0,1,0,1,1,24),
        ('S0','Club','','CM','2025-03-04','E','W',1,0,'RCM',9.0,40,1,0,0,1,0,1,5,25);
        ALTER TABLE studio_reported_matches ADD COLUMN studio_basis TEXT DEFAULT 'linked fixtures';
        UPDATE studio_reported_matches SET studio_basis='archive' WHERE match_id=25;"
    ).unwrap();
    let (career, recent) = scouting_history(&c, 5, Some("CM"), "linked fixtures").unwrap();
    assert_eq!((career.len(), recent.len()), (1, 2));
    assert_eq!(career[0].valid, [1, 0, 1, 1, 2]);
    assert_eq!((career[0].apps, career[0].passes, career[0].avg_rating), (2, 12, 7.5));
    assert_eq!((recent[0].match_rating, recent[0].passes), (8.0, None));
    assert_eq!((recent[1].tackles, recent[1].assists), (Some(0), None));
    assert_eq!(scouting_history(&c, 5, None, "linked fixtures").unwrap().0.len(), 2);
    assert_eq!(scouting_history(&c, 5, None, "archive").unwrap().1.len(), 1);
}

pub fn get_player_dossier_for_pos(db_path:&Path,username:&str,pos_filter:Option<&str>)->Option<PlayerDossier>{
    get_scoped_dossier(db_path,username,pos_filter,None)
}

pub fn get_scoped_dossier(db_path:&Path,username:&str,pos_filter:Option<&str>,league:Option<&str>)->Option<PlayerDossier>{
    let conn=open_conn(db_path).ok()?;
    let role=pos_filter.filter(|p|!p.trim().is_empty() && !p.eq_ignore_ascii_case("ALL")).map(norm_pos_group);
    let league=league.filter(|s|!s.is_empty() && *s!="ALL");
    let (summary,leagues)=if let Some(slug)=league{
        let all=player_summary(&conn,username,None)?;
        let card=scoped_summary(&conn,username,role,slug)?;
        (card,all.stats.season.leagues)
    }else{
        let card=player_summary(&conn,username,role)?;
        let leagues=card.stats.season.leagues.clone();
        (card,leagues)
    };
    let participant=summary.stats.account;
    let (season_career,recent_matches)=match participant {
        Some(uid)=>{
            let period=(!summary.stats.season.label.is_empty()).then_some(summary.stats.season.label.as_str());
            let (_,recent)=scouting_history_for(&conn,uid,role,&summary.stats.basis,league,period).ok()?;
            (crate::scouting_season::career(&conn,uid,role,league).ok()?,recent)
        },
        None=>Default::default(),
    };

    // Position splits
    let mut position_splits = vec![];
    if let Ok(mut st) = conn.prepare(
        "SELECT studio_role, COUNT(*) AS apps, ROUND(AVG(match_rating), 2)
         FROM studio_reported_matches
         WHERE vpg_user_id=?1 AND studio_basis=?2 AND (?3 IS NULL OR league_slug=?3)
         GROUP BY studio_role ORDER BY apps DESC,studio_role",
    ) {
        if let Ok(rows) = st.query_map(params![participant,summary.stats.basis,league], |r| {
            Ok(PosSplitRow {
                position_group: r.get(0)?,
                apps: r.get(1)?,
                avg_rating: r.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
            })
        }) {
            position_splits = rows.filter_map(|x| x.ok()).collect();
        }
    }

    let (percentiles,similar)=crate::scouting_compare::peers(&conn,&summary);

    let _ = conn.execute_batch(include_str!("published.sql"));
    // VOD heatmap (merged 21x14 if any VOD records bound to this real player)
    let mut agg_heat = vec![vec![0.0_f64; 21]; 14];
    let mut has_heat = false;
    if let Ok(mut st) = conn.prepare(
        "SELECT heatmap_json FROM approved_player_stats WHERE participant_id=?1 AND ?2 IS NULL AND ?3 IS NULL",
    ) {
        if let Ok(rows) = st.query_map(params![participant,role,league], |r| r.get::<_, Option<String>>(0)) {
            for hm_opt in rows.flatten().flatten() {
                if let Ok(hm) = serde_json::from_str::<Vec<Vec<f64>>>(&hm_opt) {
                    if hm.len() == 14 && hm.iter().all(|row| row.len() == 21) {
                        has_heat = true;
                        for y in 0..14 {
                            for x in 0..21 {
                                agg_heat[y][x] += hm[y][x];
                            }
                        }
                    }
                }
            }
        }
    }

    let shortlisted: bool = conn
        .query_row(
            "SELECT 1 FROM shortlists WHERE LOWER(username)=?1 LIMIT 1",
            params![crate::identity::shortlist_key(&conn,username).to_lowercase()],
            |_| Ok(true),
        )
        .optional()
        .unwrap_or(None)
        .unwrap_or(false);

    // Same non-overlapping five-report blocks as the role explorer.
    // Withhold the comparison if tied kickoff times straddle a boundary.
    let form = if recent_matches.len() >= 10 && recent_matches[4].kickoff > recent_matches[5].kickoff
        && (recent_matches.len() == 10 || recent_matches[9].kickoff > recent_matches[10].kickoff)
        && recent_matches[..10].iter().all(|m| !m.kickoff.is_empty()) {
        let mean = |chunk: &[RecentMatchRow]| chunk.iter().map(|m| m.match_rating).sum::<f64>() / 5.;
        Some((mean(&recent_matches[..5]),mean(&recent_matches[5..10])))
    } else {None};

    Some(PlayerDossier {
        leagues,
        summary,
        season_career,
        position_splits,
        recent_matches,
        percentiles,
        similar,
        heatmap_21x14: if has_heat { agg_heat } else { vec![] },
        shortlisted,
        form,
    })
}

fn contract_binding(c:&Connection,slug:&str,original:&str)->Option<(i64,String)> {
    let uid=c.query_row("SELECT min(vpg_user_id) FROM studio_references
        WHERE kind='contract' AND owner=?1 COLLATE NOCASE AND slot=?2 AND original_name=?2
        AND state='linked' AND vpg_user_id>0 HAVING count(*)=1",
        params![slug,original],|r|r.get::<_,i64>(0)).ok()?;
    let handle=c.query_row("SELECT min(username) FROM studio_role_rows WHERE uid=?1
        HAVING count(DISTINCT lower(username))=1",[uid],|r|r.get::<_,String>(0))
        .ok().or_else(||(crate::identity::participant(c,original)==Some(uid)).then(||original.into()))?;
    Some((uid,handle))
}

#[test]
fn contract_uses_account_after_rename_or_reuse() {
    let c=Connection::open_in_memory().unwrap();
    c.execute_batch("CREATE TABLE studio_references(kind,owner,slot,original_name,vpg_user_id,state);
        CREATE TABLE studio_role_rows(uid,username);
        INSERT INTO studio_references VALUES('contract','club-a','old','old',71,'linked'),
            ('contract','club-b','old','old',92,'linked'),('contract','club-c','old','old',NULL,'missing');
        INSERT INTO studio_role_rows VALUES(71,'new'),(71,'new'),(92,'old');").unwrap();
    assert_eq!(contract_binding(&c,"Club-A","old"),Some((71,"new".into())));
    assert_eq!(contract_binding(&c,"club-b","old"),Some((92,"old".into())));
    assert!(contract_binding(&c,"club-c","old").is_none());
    assert!(contract_binding(&c,"club-d","old").is_none());
}

pub fn get_club_dossier(db_path: &Path, club_query: &str) -> ClubDossier {
    let q = club_query.trim().to_lowercase();
    let unavailable=||ClubDossier {
            team_name: club_query.into(),
            team_slug: String::new(),
            league_name: "VPG".into(),
            table_row: None,
            squad: vec![],
            contracts: false,
            recent_fixtures: vec![],
            formation_summary: "".into(),
            index_leaders: "".into(),
            overview: ClubOverview::default(),
        };
    if q.is_empty(){return unavailable();}
    let Ok(conn) = open_conn(db_path) else {return unavailable();};
    // Prefer a stable slug. A partial lookup may resolve only when all
    // best-matching rows describe the same club, across both leagues.
    let (matches,slug)=conn.query_row("WITH candidates AS (
          SELECT lower(t.team_slug) slug,CASE WHEN lower(t.team_slug)=?1 THEN 0
              WHEN lower(t.team_name)=?1 THEN 1 ELSE 2 END priority
          FROM league_tables t JOIN leagues l ON t.league_slug=l.league_slug AND t.season=l.season
          WHERE t.team_slug<>'' AND (lower(t.team_slug)=?1 OR instr(lower(t.team_name),?1)>0))
        SELECT count(DISTINCT slug),min(slug) FROM candidates WHERE priority=(SELECT min(priority) FROM candidates)",
        [&q],|r|Ok((r.get::<_,usize>(0)?,r.get::<_,Option<String>>(1)?))).unwrap_or_default();
    if matches>1{return unavailable();}
    let slug=slug.unwrap_or_else(||q.clone());

    let tbl_opt: Option<(TableRow, String)> = conn
        .query_row(
            "SELECT t.position, t.team_name, t.team_slug, t.played, t.wins, t.draws, t.losses,
                    t.goals_for, t.goals_against, t.goal_diff, t.points,
                    COALESCE(c.elo_rating, t.elo_rating), COALESCE(l.name, t.league_slug)
             FROM league_tables t
             LEFT JOIN clubs c ON c.team_slug=t.team_slug
             LEFT JOIN leagues l ON l.league_slug=t.league_slug
             WHERE LOWER(t.team_slug)=?1 AND t.season=l.season
             ORDER BY t.played DESC,t.league_slug LIMIT 1",
            params![slug],
            |r| {
                Ok((
                    TableRow {
                        position: r.get(0)?,
                        team_name: r.get(1)?,
                        team_slug: r.get(2)?,
                        played: r.get(3)?,
                        wins: r.get(4)?,
                        draws: r.get(5)?,
                        losses: r.get(6)?,
                        goals_for: r.get(7)?,
                        goals_against: r.get(8)?,
                        goal_diff: r.get(9)?,
                        points: r.get(10)?,
                        club_elo: r.get(11)?,
                    },
                    r.get::<_, String>(12)?,
                ))
            },
        )
        .optional()
        .unwrap_or(None);

    let (team_name, team_slug, _single_lg, table_row) = if let Some((tr, ln)) = tbl_opt {
        (tr.team_name.clone(), tr.team_slug.clone(), ln, Some(tr))
    } else {
        (club_query.to_string(), club_query.replace(' ', "-"), "VPG".into(), None)
    };

    // Resolve all current leagues this club competes in -> display `EU League / Domestic League`!
    let mut eu_club_lg: Option<String> = None;
    let mut dom_club_lg: Option<String> = None;
    if let Ok(mut st) = conn.prepare(
        "SELECT league_slug FROM league_tables AS t WHERE season=(SELECT season FROM leagues l WHERE l.league_slug=t.league_slug) AND LOWER(team_slug)=?1 ORDER BY played DESC",
    ) {
        if let Ok(rows) = st.query_map(params![team_slug.to_lowercase()], |r| r.get::<_, String>(0)) {
            for lslug in rows.flatten() {
                match league_region(&lslug) {
                    "EU" if eu_club_lg.is_none() => eu_club_lg = Some(lslug),
                    "UK" if dom_club_lg.is_none() => dom_club_lg = Some(lslug),
                    _ => {}
                }
            }
        }
    }
    let league_name = if eu_club_lg.is_some() || dom_club_lg.is_some() {
        format_eu_domestic_label(eu_club_lg.as_deref(), dom_club_lg.as_deref())
    } else {
        _single_lg
    };

    // Contract sync owns the roster. A cleared or expired roster remains
    // empty even if an old profile still names this club.
    let contracts=conn.query_row("SELECT EXISTS(SELECT 1 FROM club_contracts WHERE team_slug=?1 COLLATE NOCASE)",
        [&team_slug],|r|r.get::<_,bool>(0)).unwrap_or(false)
        || conn.query_row("SELECT EXISTS(SELECT 1 FROM studio_club_ids WHERE team_slug=?1 COLLATE NOCASE)",
            [&team_slug],|r|r.get::<_,bool>(0)).unwrap_or(false);
    let mut signed_rows: Vec<(String, String, String)> = conn
        .prepare(
            "SELECT username, COALESCE(position,''), COALESCE(nationality,'')
             FROM club_contracts
             WHERE status='active' AND team_slug=?1 COLLATE NOCASE",
        )
        .and_then(|mut st| {
            st.query_map(params![team_slug.to_lowercase()], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
            })
            .map(|it| it.filter_map(|x| x.ok()).collect())
        })
        .unwrap_or_default();

    // Fallback to player_meta.active_club only before club_contracts has been synced for this club
    if !contracts {
        signed_rows = conn
            .prepare(
                "SELECT username, COALESCE(declared_pos,''), COALESCE(nationality,'')
                 FROM player_meta
                 WHERE LOWER(COALESCE(active_club_slug,''))=?1
                    OR (COALESCE(active_club_slug,'')='' AND LOWER(COALESCE(active_club,''))=?2)",
            )
            .and_then(|mut st| {
                st.query_map(params![team_slug.to_lowercase(), team_name.to_lowercase()], |r| {
                    Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
                })
                .map(|it| it.filter_map(|x| x.ok()).collect())
            })
            .unwrap_or_default();
    }

    let mut squad: Vec<PlayerSummary> = Vec::with_capacity(signed_rows.len());
    let mut seen_u: std::collections::HashSet<String> = std::collections::HashSet::new();
    let single_sql = format!("{PLAYER_SELECT} WHERE LOWER(username)=?1 LIMIT 1");
    let bound=contracts && crate::identity::installed(&conn);
    for (original, c_pos, c_nat) in signed_rows {
        // A contract survives a rename, and the old username may now point
        // at a different person. Never borrow that person's current grades.
        let binding=if bound {contract_binding(&conn,&team_slug,&original)}else{None};
        let uname=binding.as_ref().map(|(_,name)|name.clone()).unwrap_or_else(||original.clone());
        let low = uname.trim().to_lowercase();
        if low.is_empty() || !seen_u.insert(low.clone()) {
            continue;
        }
        let card=conn.query_row(&single_sql, params![&low], row_to_player).ok().filter(|p|
            !bound || binding.as_ref().is_some_and(|(id,_)|p.stats.account==Some(*id)));
        if let Some(mut p) = card {
            if p.stats.roles.is_empty() && is_placeholder_slot(&uname) {continue;}
            if p.nationality.trim().is_empty() && !c_nat.is_empty() {
                p.nationality = c_nat;
            }
            squad.push(p);
        } else {
            if is_placeholder_slot(&uname) {continue;}
            // A signed player can be present before the first match report.
            squad.push(PlayerSummary {
                username: uname.clone(),
                display_name: uname,
                nationality: c_nat,
                current_club: team_name.clone(),
                current_club_slug: team_slug.clone(),
                current_league_slug: eu_club_lg.clone().or_else(|| dom_club_lg.clone()).unwrap_or_default(),
                current_league_name: league_name.clone(),
                primary_pos: norm_pos_group(&c_pos).into(),
                secondary_positions: vec![],
                total_apps: 0,
                vod_apps: 0,
                avg_rating: 0.0,
                vpg_index: 0.0,
                star_rating: 0.0,
                consistency_20: 0,
                hidden_gem_delta: 0.0,
                confidence_tier: "Unrated".into(),
                tier_verdict: if bound && binding.is_none() {"Unresolved"}else{"Unrated"}.into(),
                playstyle_tag: if bound && binding.is_none() {"Unresolved contract"}
                    else if contracts {"Signed"}else{"Profile only"}.into(),
                manager_bio: String::new(),
                pillars: Pillars::default(),
                pros: vec![],
                cons: vec![],
                clubs_history: vec![team_name.clone()],
                stats: StatsSummary::default(),
            });
        }
    }
    squad.sort_by(|a, b| b.vpg_index.partial_cmp(&a.vpg_index).unwrap_or(std::cmp::Ordering::Equal));

    let recent_fixtures = get_fixtures(db_path, None, Some(&team_slug), 12);

    // Full FM-style club overview across all S20 complete fixtures + standings + squad depth/leaders.
    let mut ov = ClubOverview::default();
    let mut form_wdl: HashMap<String, (i32, i32, i32, i32)> = HashMap::new();
    let (mut hw, mut hd, mut hl, mut aw, mut ad, mut al) = (0, 0, 0, 0, 0, 0);
    if let Ok(mut st) = conn.prepare(
        "SELECT f.home_slug, f.away_slug, f.home_team, f.away_team, f.home_score, f.away_score,
                COALESCE(f.home_formation,''), COALESCE(f.away_formation,'')
         FROM fixtures f
         WHERE (LOWER(f.home_slug)=LOWER(?1) OR LOWER(f.away_slug)=LOWER(?1)
                OR LOWER(f.home_team)=LOWER(?2) OR LOWER(f.away_team)=LOWER(?2))
           AND f.status='complete' AND f.is_forfeit=0
           AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
         ORDER BY f.kickoff_utc DESC",
    ) {
        if let Ok(rows) = st.query_map(params![&team_slug, &team_name], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, String>(3)?,
                r.get::<_, i32>(4)?,
                r.get::<_, i32>(5)?,
                r.get::<_, String>(6)?,
                r.get::<_, String>(7)?,
            ))
        }) {
            for (hslug, _aslug, hteam, _ateam, hs, as_, hform, aform) in rows.flatten() {
                let is_home = hslug.eq_ignore_ascii_case(&team_slug) || hteam.eq_ignore_ascii_case(&team_name);
                let (gf, ga) = if is_home { (hs, as_) } else { (as_, hs) };
                ov.played += 1;
                ov.gf += gf;
                ov.ga += ga;
                if ga == 0 {
                    ov.clean_sheets += 1;
                }
                let res = if gf > ga {
                    ov.wins += 1;
                    if is_home { hw += 1; } else { aw += 1; }
                    "W"
                } else if gf == ga {
                    ov.draws += 1;
                    if is_home { hd += 1; } else { ad += 1; }
                    "D"
                } else {
                    ov.losses += 1;
                    if is_home { hl += 1; } else { al += 1; }
                    "L"
                };
                if ov.recent_form.len() < 10 {
                    ov.recent_form.push(res.to_string());
                }
                let shape = if is_home { hform.trim() } else { aform.trim() };
                if !shape.is_empty() {
                    let e = form_wdl.entry(shape.to_string()).or_default();
                    e.0 += 1;
                    match res {
                        "W" => e.1 += 1,
                        "D" => e.2 += 1,
                        _ => e.3 += 1,
                    }
                }
            }
        }
    }
    if hw + hd + hl > 0 {
        ov.home_record = format!("{hw}W-{hd}D-{hl}L");
    }
    if aw + ad + al > 0 {
        ov.away_record = format!("{aw}W-{ad}D-{al}L");
    }

    // All current-season league standings rows for this club (clubs often play in 2+ leagues!)
    if let Ok(mut st) = conn.prepare(
        "SELECT l.name, t.position, t.played, t.wins, t.draws, t.losses, t.goals_for, t.goals_against, t.points
         FROM league_tables t
         JOIN leagues l ON l.league_slug = t.league_slug AND l.season = t.season
         WHERE LOWER(t.team_slug)=LOWER(?1) OR LOWER(t.team_name)=LOWER(?2)
         ORDER BY l.tier_rank ASC, t.points DESC",
    ) {
        if let Ok(rows) = st.query_map(params![&team_slug, &team_name], |r| {
            Ok(ClubCompetitionRow {
                league: short_league_name(&r.get::<_, String>(0)?).to_string(),
                pos: r.get(1)?,
                played: r.get(2)?,
                w: r.get(3)?,
                d: r.get(4)?,
                l: r.get(5)?,
                gf: r.get(6)?,
                ga: r.get(7)?,
                pts: r.get(8)?,
            })
        }) {
            ov.competitions = rows.flatten().collect();
        }
    }

    // Squad depth by line + Top XI rating + clickable FM key leaders
    let (mut gk_n, mut def_n, mut mid_n, mut fwd_n) = (0, 0, 0, 0);
    let mut rated_idx: Vec<f64> = Vec::new();
    let mut rating_sum = 0.0;
    let mut rating_n = 0;
    for p in &squad {
        match p.primary_pos.as_str() {
            "GK" => gk_n += 1,
            "CB" | "FB" | "WB" => def_n += 1,
            "CDM" | "CM" | "CAM" | "WM" | "W" => mid_n += 1,
            "ST" | "FW" => fwd_n += 1,
            _ => {}
        }
        if p.vpg_index > 0.0 {
            rated_idx.push(p.vpg_index);
        }
        if p.avg_rating > 0.0 && p.total_apps >= 3 {
            rating_sum += p.avg_rating;
            rating_n += 1;
        }
    }
    rated_idx.sort_by(|a, b| b.total_cmp(a));
    let top_n = rated_idx.len().min(11);
    if top_n > 0 {
        ov.top_xi_index = rated_idx[..top_n].iter().sum::<f64>() / top_n as f64;
    }
    if rating_n > 0 {
        ov.squad_avg_rating = rating_sum / rating_n as f64;
    }
    ov.depth_line = format!("{gk_n} GK · {def_n} DEF · {mid_n} MID · {fwd_n} FWD");

    if let Some(star) = squad.iter().filter(|p| p.total_apps >= 5 && p.vpg_index > 0.0).max_by(|a, b| a.vpg_index.total_cmp(&b.vpg_index)) {
        ov.leaders.push(ClubLeader {
            title: "Key player".into(),
            username: star.username.clone(),
            pos: star.primary_pos.clone(),
            metric: format!("{:.1} ({:.1}★)", star.vpg_index, star.star_rating),
        });
    }
    if let Some(scorer) = squad.iter().filter(|p| p.stats.season.goals.unwrap_or(p.stats.goals) > 0)
        .max_by_key(|p| p.stats.season.goals.unwrap_or(p.stats.goals))
    {
        let g = scorer.stats.season.goals.unwrap_or(scorer.stats.goals);
        ov.leaders.push(ClubLeader {
            title: "Top scorer".into(),
            username: scorer.username.clone(),
            pos: scorer.primary_pos.clone(),
            metric: format!("{g} goals"),
        });
    }
    if let Some(provider) = squad.iter().filter(|p| p.stats.season.assists.unwrap_or(p.stats.assists) > 0)
        .max_by_key(|p| p.stats.season.assists.unwrap_or(p.stats.assists))
    {
        let a = provider.stats.season.assists.unwrap_or(provider.stats.assists);
        ov.leaders.push(ClubLeader {
            title: "Top creator".into(),
            username: provider.username.clone(),
            pos: provider.primary_pos.clone(),
            metric: format!("{a} assists"),
        });
    }
    if let Some(rock) = squad.iter().filter(|p| p.total_apps >= 8 && p.consistency_20 > 0)
        .max_by_key(|p| (p.consistency_20, (p.avg_rating * 100.0) as i32))
    {
        ov.leaders.push(ClubLeader {
            title: "Most reliable".into(),
            username: rock.username.clone(),
            pos: rock.primary_pos.clone(),
            metric: format!("{}/20 · {:.2}", rock.consistency_20, rock.avg_rating),
        });
    }

    let mut fv: Vec<(String, (i32, i32, i32, i32))> = form_wdl.into_iter().collect();
    fv.sort_by(|a, b| b.1 .0.cmp(&a.1 .0));
    let total_shapes: i32 = fv.iter().map(|(_, v)| v.0).sum();
    let formation_summary = if fv.is_empty() {
        "No formation logs".into()
    } else {
        fv.into_iter()
            .take(3)
            .map(|(f, (c, w, d, l))| {
                let pct = if total_shapes > 0 { 100 * c / total_shapes } else { 0 };
                format!("{f} ({pct}% · {w}W-{d}D-{l}L)")
            })
            .collect::<Vec<_>>()
            .join("    ")
    };

    let index_leaders = squad
        .iter()
        .filter(|p| p.total_apps >= 5 && p.vpg_index>0.)
        .take(3)
        .map(|p| format!("{} ({} {:.1})", p.username, p.primary_pos, p.vpg_index))
        .collect::<Vec<_>>()
        .join("    ");

    ClubDossier {
        team_name,
        team_slug,
        league_name,
        table_row,
        squad,
        contracts,
        recent_fixtures,
        formation_summary,
        index_leaders,
        overview: ov,
    }
}

pub fn get_shortlist(db_path: &Path) -> Vec<ShortlistRow> {
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    let Ok(mut st)=conn.prepare("SELECT username, status, COALESCE(target_role,'')
        FROM shortlists ORDER BY added_utc DESC") else { return vec![] };
    let Ok(mut rating)=conn.prepare("SELECT primary_pos,current_club,vpg_index,fm_stars,consistency_20
        FROM player_ratings WHERE username=?1 COLLATE NOCASE LIMIT 1") else {return vec![]};
    let migrated=crate::identity::installed(&conn);
    let Ok(rows)=st.query_map([], |r| {
        let saved:String=r.get(0)?;
        let username=if migrated {crate::identity::display(&conn,"shortlist","",&saved,&saved)} else {saved};
        let (primary_pos,current_club,vpg_index,star_rating,consistency_20)=rating.query_row(
            [&username],|p|Ok((p.get(0)?,p.get(1)?,p.get(2)?,p.get(3)?,p.get(4)?))).unwrap_or_default();
        Ok(ShortlistRow {username,status:r.get(1)?,target_role:r.get(2)?,
            primary_pos,current_club,vpg_index,star_rating,consistency_20})
    }) else {return vec![]};
    rows.flatten().collect()
}

pub fn toggle_shortlist(db_path: &Path, username: &str, remove: bool, role: &str) -> bool {
    fn change(conn:&mut Connection,username:&str,remove:bool,role:&str)->rusqlite::Result<bool>{
        let tx=conn.transaction()?;
        let key=crate::identity::shortlist_key(&tx,username);
        let migrated=crate::identity::installed(&tx);
        if migrated && !crate::identity::display(&tx,"shortlist","",&key,&key).eq_ignore_ascii_case(username) {
            return Ok(false)
        }
        if remove {
            let count=tx.execute("DELETE FROM shortlists WHERE username=?1 COLLATE NOCASE",[&key])?;
            if count!=1{return Ok(false)}
            if migrated {
                tx.execute("DELETE FROM studio_references WHERE kind='shortlist' AND slot=?1 COLLATE NOCASE",[&key])?;
            }
        } else {
            tx.execute("INSERT INTO shortlists(username,status,target_role,notes,added_utc)
                        VALUES (?1,'Priority',?2,'',?3)
                        ON CONFLICT(username) DO UPDATE SET status='Priority',target_role=excluded.target_role",
                params![key,role,chrono::Utc::now().to_rfc3339()])?;
            if migrated {crate::identity::bind(&tx,"shortlist","",&key,&key)?;}
        }
        tx.commit()?;
        Ok(true)
    }
    open_conn(db_path).and_then(|mut c| change(&mut c,username,remove,role)).unwrap_or(false)
}

pub fn list_club_names(db_path: &Path) -> Vec<String> {
    let Ok(conn) = open_conn(db_path) else { return vec!["Siege".into()] };
    let mut out = vec!["Siege".to_string()];
    if let Ok(mut st) = conn.prepare(
        "SELECT DISTINCT team_name FROM league_tables AS t WHERE season=(SELECT season FROM leagues l WHERE l.league_slug=t.league_slug) ORDER BY team_name ASC",
    ) {
        if let Ok(rows) = st.query_map([], |r| r.get::<_, String>(0)) {
            for name in rows.flatten() {
                if !name.eq_ignore_ascii_case("Siege") {
                    out.push(name);
                }
            }
        }
    }
    out
}

pub fn format_stars(r: f64) -> String {
    let full = r.floor() as usize;
    let half = if (r - r.floor()) >= 0.45 { 1 } else { 0 };
    let empty = 5usize.saturating_sub(full + half);
    format!(
        "{}{}{}",
        "★".repeat(full.min(5)),
        if half == 1 { "½" } else { "" },
        "☆".repeat(empty)
    )
}

#[allow(dead_code)]
pub fn nat_badge(nat: &str) -> String {
    let c = nat.trim().to_uppercase();
    if c.len() == 2 && c.bytes().all(|b| b.is_ascii_alphabetic()) {
        c
    } else {
        "--".into()
    }
}

#[allow(dead_code)]
pub fn club_elo_map(db_path: &Path) -> HashMap<String, f64> {
    let Ok(conn) = open_conn(db_path) else { return HashMap::new() };
    let mut map = HashMap::new();
    if let Ok(mut st) = conn.prepare("SELECT team_slug, elo_rating FROM clubs") {
        if let Ok(rows) = st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, f64>(1)?))) {
            for (k, v) in rows.flatten() {
                map.insert(k, v);
            }
        }
    }
    map
}

pub use crate::scouting_compare::build_player_comparison;

// =========================================================================
// AUTOMATED LEAGUE TRACKING, VOD PROCESSING QUEUE & AUTO-MINED TELEMETRY
// =========================================================================

pub fn ensure_queue_tables(conn: &Connection) {
    let _ = conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS league_tracking_settings (
            league_slug TEXT PRIMARY KEY,
            detail_level TEXT NOT NULL DEFAULT 'stats_only',
            club_scope TEXT NOT NULL DEFAULT 'all',
            backfill_days INTEGER NOT NULL DEFAULT 14,
            keep_vod_frames INTEGER NOT NULL DEFAULT 0,
            updated_utc TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS vod_processing_queue (
            match_id INTEGER PRIMARY KEY,
            league_slug TEXT NOT NULL DEFAULT '',
            home_team TEXT NOT NULL DEFAULT '',
            away_team TEXT NOT NULL DEFAULT '',
            home_slug TEXT NOT NULL DEFAULT '',
            away_slug TEXT NOT NULL DEFAULT '',
            score_str TEXT NOT NULL DEFAULT '',
            kickoff_utc TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'QUEUED',
            priority INTEGER NOT NULL DEFAULT 50,
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_id TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            seek_offset_s INTEGER DEFAULT 0,
            stream_mode TEXT DEFAULT '',
            run_id TEXT DEFAULT '',
            progress_pct INTEGER DEFAULT 0,
            stage_msg TEXT DEFAULT '',
            error_msg TEXT DEFAULT '',
            updated_utc TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS vod_runs_meta (
            run_id TEXT PRIMARY KEY,
            match_id INTEGER,
            league_slug TEXT DEFAULT '',
            home_team TEXT DEFAULT '',
            away_team TEXT DEFAULT '',
            score_str TEXT DEFAULT '',
            kickoff_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            home_xg REAL DEFAULT 0.0,
            away_xg REAL DEFAULT 0.0,
            home_vaep REAL DEFAULT 0.0,
            away_vaep REAL DEFAULT 0.0,
            home_ppda REAL DEFAULT 0.0,
            away_ppda REAL DEFAULT 0.0,
            tactical_brief TEXT DEFAULT '',
            has_frames INTEGER DEFAULT 1,
            created_utc TEXT DEFAULT ''
        );",
    );
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct VodQueueRow {
    pub match_id: i64,
    pub league_slug: String,
    pub league_short: String,
    pub home_team: String,
    pub away_team: String,
    pub score_str: String,
    pub kickoff_short: String,
    pub status: String,
    pub priority: i32,
    pub attempts: i32,
    pub twitch_channel: String,
    pub stream_mode: String,
    pub run_id: String,
    pub progress_pct: i32,
    pub stage_msg: String,
}

#[derive(Clone, Debug, Default)]
pub struct VodQueueSummary {
    pub active_count: i32,
    pub processing_count: i32,
    pub done_count: i32,
    pub waiting_count: i32,
    pub active_job: Option<VodQueueRow>,
}

pub fn set_league_sync_mode(db_path: &Path, league_slug: &str, mode: &str) -> rusqlite::Result<()> {
    if !matches!(mode,"disabled"|"stats_only"|"full_vod"){return Err(rusqlite::Error::InvalidQuery);}
    let mut conn=open_conn(db_path)?;
    ensure_queue_tables(&conn);
    let tx=conn.transaction()?;
    if tx.execute("UPDATE leagues SET sync_mode=?1 WHERE league_slug=?2", params![mode,league_slug])?!=1{
        return Err(rusqlite::Error::QueryReturnedNoRows);
    }
    tx.execute(
        "INSERT INTO league_tracking_settings (league_slug, detail_level, updated_utc)
         VALUES (?1, ?2, datetime('now'))
         ON CONFLICT(league_slug) DO UPDATE SET detail_level=excluded.detail_level, updated_utc=excluded.updated_utc",
        params![league_slug, mode],
    )?;
    if mode != "full_vod" {
        tx.execute(
            "UPDATE vod_processing_queue
             SET status='ARCHIVED', stage_msg='League set to stats/disabled'
             WHERE league_slug=?1 AND status IN ('QUEUED', 'WAITING_VOD') AND COALESCE(priority, 0) < 190",
            params![league_slug],
        )?;
    }
    tx.commit()
}

pub fn list_vod_queue(db_path: &Path, tab: &str) -> Vec<VodQueueRow> {
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    ensure_queue_tables(&conn);
    let has_runs: bool = conn
        .query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='match_video_runs')", [], |r| r.get(0))
        .unwrap_or(false);
    let has_jobs: bool = conn
        .query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_video_jobs')", [], |r| r.get(0))
        .unwrap_or(false);

    let mut out: Vec<VodQueueRow> = Vec::new();
    let mut seen_mids: std::collections::HashSet<i64> = std::collections::HashSet::new();

    if tab == "done" && has_runs {
        let sql = "SELECT r.match_id, COALESCE(r.league_slug, f.league_slug, ''),
                          COALESCE(f.home_team, 'Home'), COALESCE(f.away_team, 'Away'),
                          CASE WHEN f.home_score IS NOT NULL AND f.away_score IS NOT NULL THEN f.home_score || '-' || f.away_score ELSE '' END,
                          COALESCE(r.played, f.kickoff_utc, ''),
                          r.revision_sha, r.processing_sec, r.live_ticks, r.supported_ticks, r.direct_ticks
                   FROM video_active a
                   JOIN match_video_runs r USING(match_id, revision_sha)
                   LEFT JOIN fixtures f ON f.match_id = r.match_id
                   ORDER BY r.created_utc DESC LIMIT 80";
        if let Ok(mut st) = conn.prepare(sql) {
            if let Ok(rows) = st.query_map([], |r| {
                let mid: i64 = r.get(0)?;
                let lslug: String = r.get(1)?;
                let ko: String = r.get(5)?;
                let ko_short = if ko.len() >= 10 { ko[..10].to_string() } else { ko };
                let psec: f64 = r.get::<_, f64>(7).unwrap_or(0.0);
                let live: i64 = r.get::<_, i64>(8).unwrap_or(0);
                let supp: i64 = r.get::<_, i64>(9).unwrap_or(0);
                let direct: i64 = r.get::<_, i64>(10).unwrap_or(0);
                let pct = if live > 0 { (100 * supp / live) as i32 } else { 0 };
                let msg = format!("{psec:.1}s · {pct}% tracked · {direct} direct reads");
                Ok(VodQueueRow {
                    match_id: mid,
                    league_short: short_league_name(&lslug).to_string(),
                    league_slug: lslug,
                    home_team: r.get(2)?,
                    away_team: r.get(3)?,
                    score_str: r.get(4)?,
                    kickoff_short: ko_short,
                    status: "DONE".into(),
                    priority: 100,
                    attempts: 1,
                    twitch_channel: String::new(),
                    stream_mode: "v3".into(),
                    run_id: r.get(6)?,
                    progress_pct: 100,
                    stage_msg: msg,
                })
            }) {
                for row in rows.flatten() {
                    if seen_mids.insert(row.match_id) {
                        out.push(row);
                    }
                }
            }
        }
    }

    if tab == "waiting" && has_jobs {
        let sql = "SELECT j.match_id, COALESCE(f.league_slug, ''),
                          COALESCE(f.home_team, 'Match ' || j.match_id), COALESCE(f.away_team, ''),
                          CASE WHEN f.home_score IS NOT NULL AND f.away_score IS NOT NULL THEN f.home_score || '-' || f.away_score ELSE '' END,
                          COALESCE(f.kickoff_utc, j.updated_utc, ''),
                          j.state, j.progress, COALESCE(j.detail, ''),
                          COALESCE(r.processing_sec, 0.0), COALESCE(r.live_ticks, 0), COALESCE(r.supported_ticks, 0)
                   FROM studio_video_jobs j
                   LEFT JOIN fixtures f ON f.match_id = j.match_id
                   LEFT JOIN match_video_runs r ON r.match_id = j.match_id
                   WHERE j.state IN ('REVIEW', 'FAILED', 'REJECTED_CAMERA', 'REJECTED_GATE')
                   GROUP BY j.id
                   ORDER BY j.id DESC LIMIT 40";
        if let Ok(mut st) = conn.prepare(sql) {
            if let Ok(rows) = st.query_map([], |r| {
                let mid: i64 = r.get(0)?;
                let lslug: String = r.get(1)?;
                let ko: String = r.get(5)?;
                let ko_short = if ko.len() >= 10 { ko[..10].to_string() } else { ko };
                let state: String = r.get(6)?;
                let detail: String = r.get(8)?;
                let psec: f64 = r.get::<_, f64>(9).unwrap_or(0.0);
                let live: i64 = r.get::<_, i64>(10).unwrap_or(0);
                let supp: i64 = r.get::<_, i64>(11).unwrap_or(0);
                let pct = if live > 0 { (100 * supp / live) as i32 } else { 0 };
                let msg = if psec > 0.0 && live > 0 {
                    format!("{psec:.1}s · {pct}% tracked · {detail}")
                } else {
                    detail
                };
                Ok(VodQueueRow {
                    match_id: mid,
                    league_short: short_league_name(&lslug).to_string(),
                    league_slug: lslug,
                    home_team: r.get(2)?,
                    away_team: r.get(3)?,
                    score_str: r.get(4)?,
                    kickoff_short: ko_short,
                    status: state,
                    priority: 100,
                    attempts: 1,
                    twitch_channel: String::new(),
                    stream_mode: "v3".into(),
                    run_id: String::new(),
                    progress_pct: r.get(7)?,
                    stage_msg: msg,
                })
            }) {
                for row in rows.flatten() {
                    if seen_mids.insert(row.match_id) {
                        out.push(row);
                    }
                }
            }
        }
    }

    let where_clause = match tab {
        "done" => "WHERE q.status = 'DONE'",
        "waiting" => "WHERE q.status IN ('REVIEW', 'WAITING_VOD', 'NO_VOD', 'FAILED', 'SKIPPED_USER', 'SKIPPED_DEFAULT')",
        "all" => "WHERE q.status != 'ARCHIVED'",
        _ => "WHERE q.status = 'PROCESSING' OR (q.status IN ('QUEUED', 'WAITING_VOD') AND (COALESCE(q.priority,0) >= 190 OR q.league_slug IN (SELECT league_slug FROM leagues WHERE sync_mode = 'full_vod')))",
    };
    let sql = format!(
        "SELECT q.match_id, q.league_slug, q.home_team, q.away_team, q.score_str, q.kickoff_utc,
                q.status, q.priority, q.attempts, COALESCE(q.twitch_channel,''),
                COALESCE(q.stream_mode,''), COALESCE(q.run_id,''), COALESCE(q.progress_pct,0),
                COALESCE(NULLIF(q.stage_msg,''), COALESCE(q.error_msg,''))
         FROM vod_processing_queue q
         {where_clause}
         ORDER BY
            CASE q.status WHEN 'PROCESSING' THEN 0 WHEN 'REVIEW' THEN 1 WHEN 'WAITING_VOD' THEN 2 WHEN 'NO_VOD' THEN 3 WHEN 'QUEUED' THEN 4 WHEN 'DONE' THEN 5 ELSE 6 END,
            CASE WHEN q.status IN ('WAITING_VOD','NO_VOD','REVIEW','FAILED') THEN q.updated_utc ELSE '' END DESC,
            q.priority DESC,
            q.kickoff_utc DESC
         LIMIT 80"
    );
    if let Ok(mut st) = conn.prepare(&sql) {
        if let Ok(rows) = st.query_map([], |r| {
            let lslug: String = r.get(1)?;
            let ko: String = r.get(5)?;
            let ko_short = if ko.len() >= 10 { ko[..10].to_string() } else { ko };
            Ok(VodQueueRow {
                match_id: r.get(0)?,
                league_short: short_league_name(&lslug).to_string(),
                league_slug: lslug,
                home_team: r.get(2)?,
                away_team: r.get(3)?,
                score_str: r.get(4)?,
                kickoff_short: ko_short,
                status: r.get(6)?,
                priority: r.get(7)?,
                attempts: r.get(8)?,
                twitch_channel: r.get(9)?,
                stream_mode: r.get(10)?,
                run_id: r.get(11)?,
                progress_pct: r.get(12)?,
                stage_msg: r.get(13)?,
            })
        }) {
            for row in rows.flatten() {
                if seen_mids.insert(row.match_id) {
                    out.push(row);
                }
            }
        }
    }
    out.truncate(80);
    out
}

pub fn lineup_coverage(path: &Path) -> rusqlite::Result<(String,String)> {
    let c = Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let history:bool = c.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='lineup_health')",[], |r|r.get(0))?;
    let join = if history {
        "LEFT JOIN lineup_health health USING(match_id)"
    } else {
        "LEFT JOIN (SELECT NULL AS match_id, NULL AS state) health USING(match_id)"
    };
    c.query_row(
        &format!("WITH roster AS (
           SELECT f.match_id, COUNT(p.match_id) AS n,
            COUNT(DISTINCT CASE WHEN p.vpg_user_id>0 THEN p.vpg_user_id END) AS ids,
            SUM(p.team_name=f.home_team) AS h, SUM(p.team_name=f.away_team) AS a
           FROM fixtures f JOIN leagues l USING(league_slug)
           LEFT JOIN player_matches p USING(match_id)
           WHERE f.season=l.season AND l.sync_mode='full_vod' AND f.status='complete'
           AND f.is_forfeit=0 AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
           AND julianday(f.kickoff_utc)<=julianday('now') GROUP BY f.match_id
         ) SELECT COUNT(*),coalesce(SUM(n=22 AND ids=22 AND h=11 AND a=11),0),
           coalesce(SUM(n=0),0),
           COUNT(CASE WHEN n=0 AND state IS NULL THEN 1 END),
           COUNT(CASE WHEN n=0 AND state='empty' THEN 1 END)
           FROM roster {join}"),
        [], |r| {
            let (total,full,missing) = (r.get::<_,i64>(0)?,r.get::<_,i64>(1)?,r.get::<_,i64>(2)?);
            let unchecked=r.get::<_,i64>(3)?;
            let empty=r.get::<_,i64>(4)?;
            Ok((format!("{full} complete    {} partial    {missing} missing", total-full-missing),
                format!("{unchecked} unchecked    {empty} empty at VPG    {} other",missing-empty-unchecked)))
        })
}

pub fn matchday_pending(path: &Path) -> bool {
    let Ok(c) = Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY) else {
        return false;
    };
    c.query_row("SELECT EXISTS(SELECT 1 FROM fixtures f JOIN leagues l USING(league_slug)
        WHERE f.season=l.season AND l.sync_mode IN ('full_vod','stats_only')
        AND julianday(f.kickoff_utc) BETWEEN julianday('now','-4 hours') AND julianday('now','-8 minutes')
        AND (f.status='scheduled' OR (f.status='complete' AND f.is_forfeit=0 AND f.data_synced=0)))",
        [], |r| r.get(0)).unwrap_or(false)
}

fn job_elapsed(c: &Connection, mid: i64) -> Option<String> {
    let seconds: i64 = c.query_row("SELECT CAST(86400*(julianday('now')-julianday(started)) AS INTEGER)
        FROM vod_dispatch_usage WHERE match_id=?1 AND finished IS NULL ORDER BY started DESC LIMIT 1",
        [mid], |row| row.get(0)).ok()?;
    if seconds < 0 {return None}
    Some(if seconds < 60 {format!("{seconds}s")}
    else {format!("{}m {:02}s",seconds/60,seconds%60)})
}

pub fn has_ready_job(path: &Path) -> bool {
    let Ok(conn) = open_conn(path) else { return false };
    // The dispatcher acquires the exclusive worker lock and rechecks the
    // token. This query only decides whether it should be woken.
    let expired = conn.query_row("SELECT EXISTS(
        SELECT 1 FROM vod_job_leases l JOIN vod_processing_queue q USING(match_id)
        WHERE q.status='PROCESSING' AND julianday(l.expires_utc)<=julianday('now'))",
        [], |r|r.get::<_,bool>(0)).unwrap_or(false);
    if expired {return true;}
    conn.query_row(
        "SELECT CASE WHEN EXISTS(SELECT 1 FROM vod_processing_queue WHERE status='PROCESSING')
         THEN EXISTS(SELECT 1 FROM vod_processing_queue WHERE status='PROCESSING'
            AND (stream_mode='scouting-pending' OR julianday(updated_utc)<julianday('now','-45 minutes')))
         ELSE EXISTS(SELECT 1 FROM vod_processing_queue WHERE status IN ('QUEUED','WAITING_VOD')
          AND (coalesce(next_retry_utc,'')='' OR julianday(next_retry_utc)<=julianday('now'))
          AND (priority>=190 OR (league_slug IN (SELECT league_slug FROM leagues WHERE sync_mode='full_vod')
          AND match_id IN (SELECT match_id FROM fixtures WHERE status='complete' AND is_forfeit=0)))) END",
        [], |row| row.get(0)
    ).unwrap_or(false)
}

pub fn get_vod_queue_summary(db_path: &Path) -> VodQueueSummary {
    let mut s = VodQueueSummary::default();
    let Ok(conn) = open_conn(db_path) else { return s };
    ensure_queue_tables(&conn);
    if let Ok(mut st) = conn.prepare(
        "SELECT q.status, COUNT(*)
         FROM vod_processing_queue q
         WHERE q.status != 'ARCHIVED'
           AND (q.status != 'QUEUED' OR COALESCE(q.priority,0) >= 190 OR q.league_slug IN (SELECT league_slug FROM leagues WHERE sync_mode = 'full_vod'))
         GROUP BY q.status",
    ) {
        if let Ok(rows) = st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, i32>(1)?))) {
            for (st_name, cnt) in rows.flatten() {
                match st_name.as_str() {
                    "PROCESSING" => {
                        s.processing_count += cnt;
                        s.active_count += cnt;
                    }
                    "QUEUED" => s.active_count += cnt,
                    "DONE" => s.done_count += cnt,
                    "ARCHIVED" => (),
                    _ => s.waiting_count += cnt,
                }
            }
        }
    }
    if let Ok(n) = conn.query_row("SELECT COUNT(DISTINCT match_id) FROM video_active", [], |r| r.get::<_, i32>(0)) {
        if n > s.done_count {
            s.done_count = n;
        }
    }
    if s.processing_count > 0 {
        let active = list_vod_queue(db_path, "active");
        s.active_job = active.into_iter().find(|r| r.status == "PROCESSING");
        if let Some(job) = &mut s.active_job {
            if let Some(elapsed) = job_elapsed(&conn, job.match_id) {
                job.stage_msg = format!("{}    {elapsed}",job.stage_msg);
            }
        }
    }
    s
}

pub fn queue_prioritize_match(db_path: &Path, match_id: i64) {
    let Ok(conn) = open_conn(db_path) else { return };
    ensure_queue_tables(&conn);
    let _ = conn.execute(
        "UPDATE vod_processing_queue SET priority=200, status='QUEUED', next_retry_utc='', stage_msg='Prioritized by user' WHERE match_id=?1 AND status!='PROCESSING'",
        params![match_id],
    );
}

pub fn queue_skip_match(db_path: &Path, match_id: i64) {
    let Ok(conn) = open_conn(db_path) else { return };
    ensure_queue_tables(&conn);
    let _ = conn.execute(
        "UPDATE vod_processing_queue SET status='SKIPPED_USER', stage_msg='Skipped by user' WHERE match_id=?1",
        params![match_id],
    );
}

pub fn queue_retry_match(db_path: &Path, match_id: i64) {
    let Ok(conn) = open_conn(db_path) else { return };
    ensure_queue_tables(&conn);
    let _ = conn.execute(
        "UPDATE vod_processing_queue SET status='QUEUED', attempts=0, next_retry_utc='', error_msg='', stage_msg='Queued for manual retry' WHERE match_id=?1",
        params![match_id],
    );
}

pub fn queue_clear_finished(db_path: &Path) {
    let Ok(conn) = open_conn(db_path) else { return };
    ensure_queue_tables(&conn);
    let _ = conn.execute(
        "UPDATE vod_processing_queue
         SET status='ARCHIVED'
         WHERE status IN ('SKIPPED_DEFAULT', 'SKIPPED_USER', 'NO_VOD', 'FAILED', 'WAITING_VOD')
            OR (status = 'QUEUED' AND COALESCE(priority, 0) < 190 AND league_slug NOT IN (SELECT league_slug FROM leagues WHERE sync_mode = 'full_vod'))",
        [],
    );
}

pub fn queue_enqueue_fixture(db_path: &Path, match_id: i64) {
    let Ok(conn) = open_conn(db_path) else { return };
    ensure_queue_tables(&conn);
    let row: Option<(String, String, String, String, String, Option<i32>, Option<i32>, String)> = conn
        .query_row(
            "SELECT league_slug, home_team, away_team, COALESCE(home_slug,''), COALESCE(away_slug,''),
                    home_score, away_score, COALESCE(kickoff_utc,'')
             FROM fixtures WHERE match_id=?1",
            params![match_id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?, r.get(5)?, r.get(6)?, r.get(7)?)),
        )
        .optional()
        .ok()
        .flatten();
    if let Some((lslug, ht, at, hs, aslug, hsc, asc, ko)) = row {
        let score = match (hsc, asc) {
            (Some(a), Some(b)) => format!("{a}-{b}"),
            _ => "vs".into(),
        };
        let _ = conn.execute(
            "INSERT INTO vod_processing_queue
             (match_id, league_slug, home_team, away_team, home_slug, away_slug, score_str, kickoff_utc, status, priority, stage_msg, updated_utc)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,'QUEUED',190,'Manually queued from fixture',datetime('now'))
             ON CONFLICT(match_id) DO UPDATE SET status='QUEUED', priority=190, attempts=0, next_retry_utc='', stage_msg='Manually re-queued' WHERE status!='PROCESSING'",
            params![match_id, lslug, ht, at, hs, aslug, score, ko],
        );
    }
}

pub fn fixture_vod_status_map(db_path: &Path) -> HashMap<i64, (String, String)> {
    let mut map = HashMap::new();
    let Ok(conn) = open_conn(db_path) else { return map };
    ensure_queue_tables(&conn);
    if let Ok(mut st) = conn.prepare("SELECT match_id, status, COALESCE(run_id,'') FROM vod_processing_queue WHERE status!='ARCHIVED'") {
        if let Ok(rows) = st.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))) {
            for (mid, st_s, rid) in rows.flatten() {
                map.insert(mid, (st_s, rid));
            }
        }
    }
    // The local scouting library may have a newer review than the legacy
    // queue. Opening it rechecks the manifest, lineup and report digest.
    for &id in crate::scouting_videos::catalog(db_path).reports.keys(){
        map.insert(i64::from(id),("REPORT".to_owned(),String::new()));
    }
    map
}

/// Approved imports are a fallback when a new player report has no observations.
/// Suppress repeats and partially populated counts. Preserve actual zeroes.
#[derive(Debug,Default)]
pub struct ApprovedActions {
    pub games:i32,
    pub possessions:Option<(i32,i32)>,
    pub key_passes:Option<i32>,
    pub lines:Option<i32>,
    pub runs:Option<i32>,
}
pub fn approved_actions(db_path:&Path,uid:i64,role:&str,league:&str)->Option<ApprovedActions>{
    let c=open_conn(db_path).ok()?;
    c.execute_batch(include_str!("published.sql")).ok()?;
    c.query_row("WITH sample AS (
        SELECT p.possessions_won AS won,p.possessions_lost AS lost,p.key_passes AS assists,
               p.line_breaking_passes AS lines,p.offball_runs AS runs
        FROM approved_player_stats p
        JOIN studio_appearance_index a ON a.match_id=p.match_id AND a.uid=p.participant_id
        JOIN fixtures f ON f.match_id=p.match_id
        JOIN leagues l ON l.league_slug=f.league_slug AND l.season=f.season
        WHERE p.participant_id=?1 AND a.role=?2 AND a.basis='linked fixtures'
          AND f.is_forfeit=0 AND f.status='complete' AND (?3='' OR f.league_slug=?3)
        GROUP BY p.match_id HAVING count(*)=1)
        SELECT count(*),
            CASE WHEN count(won)=count(*) AND min(won)>=0 THEN sum(won) END,
            CASE WHEN count(lost)=count(*) AND min(lost)>=0 THEN sum(lost) END,
            CASE WHEN count(assists)=count(*) AND min(assists)>=0 THEN sum(assists) END,
            CASE WHEN count(lines)=count(*) AND min(lines)>=0 THEN sum(lines) END,
            CASE WHEN count(runs)=count(*) AND min(runs)>=0 THEN sum(runs) END
        FROM sample HAVING count(*)>0",params![uid,role,league],|r|{
        Ok(ApprovedActions{games:r.get(0)?,possessions:r.get::<_,Option<i32>>(1)?.zip(r.get(2)?),
            key_passes:r.get(3)?,lines:r.get(4)?,runs:r.get(5)?})
    }).ok()
}

#[derive(Clone, Debug, Default)]
pub struct ClubVodMotifItem {
    pub run_id: String,
    pub label: String,
    pub detail: String,
    pub timestamp_s: f64,
}

#[derive(Clone, Debug, Default)]
pub struct ClubVodProfile {
    pub vod_games: i32,
    pub avg_xg_for: f64,
    pub avg_ppda: f64,
    pub avg_vaep: f64,
    pub top_motifs: Vec<ClubVodMotifItem>,
    pub latest_run_id: String,
}

pub fn get_club_vod_profile(db_path: &Path, club_name: &str) -> Option<ClubVodProfile> {
    let conn = open_conn(db_path).ok()?;
    let cname = club_name.trim().to_lowercase();
    if cname.is_empty() {
        return None;
    }
    conn.execute_batch(include_str!("published.sql")).ok()?;
    let mut st = conn
        .prepare(
            "SELECT run_id, motifs_json, kpis_json
             FROM approved_club_motifs
             WHERE LOWER(club_name)=?1
             ORDER BY updated_utc DESC LIMIT 15",
        )
        .ok()?;
    let rows: Vec<(String, String, String)> = st
        .query_map(params![cname], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))
        .ok()?
        .filter_map(|x| x.ok())
        .collect();
    if rows.is_empty() {
        return None;
    }
    let mut xg_sum = 0.0;
    let mut ppda_sum = 0.0;
    let mut vaep_sum = 0.0;
    let mut motifs_out: Vec<ClubVodMotifItem> = Vec::new();
    for (rid, mj, kj) in &rows {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(kj) {
            let side = if v["club_side"] == "AWAY" { "away" } else { "home" };
            xg_sum += v.get(format!("{side}_xg")).and_then(|x| x.as_f64()).unwrap_or(0.0);
            ppda_sum += v.get(format!("{side}_ppda")).and_then(|x| x.as_f64()).unwrap_or(0.0);
            vaep_sum += v.get(format!("{side}_vaep")).and_then(|x| x.as_f64()).unwrap_or(0.0);
        }
        if let Ok(arr) = serde_json::from_str::<Vec<serde_json::Value>>(mj) {
            for item in arr.into_iter().take(2) {
                let lbl = item.get("title").or_else(|| item.get("label")).and_then(|x| x.as_str()).unwrap_or("Pattern").to_string();
                let det = item.get("detail").and_then(|x| x.as_str()).unwrap_or("").to_string();
                let ts = item
                    .get("timestamps_s").or_else(|| item.get("timestamps"))
                    .and_then(|x| x.as_array())
                    .and_then(|a| a.first())
                    .and_then(|x| x.as_f64())
                    .unwrap_or(0.0);
                motifs_out.push(ClubVodMotifItem {
                    run_id: rid.clone(),
                    label: lbl,
                    detail: det,
                    timestamp_s: ts,
                });
            }
        }
    }
    let n = rows.len() as f64;
    Some(ClubVodProfile {
        vod_games: rows.len() as i32,
        avg_xg_for: (xg_sum / n * 100.0).round() / 100.0,
        avg_ppda: (ppda_sum / n * 10.0).round() / 10.0,
        avg_vaep: (vaep_sum / n * 100.0).round() / 100.0,
        top_motifs: motifs_out.into_iter().take(5).collect(),
        latest_run_id: rows[0].0.clone(),
    })
}
