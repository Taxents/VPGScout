//! Keep league totals separate from role grades. A player can appear in the
//! overall, scorer, assist and multiple position tables for the same match.
use crate::db::{league_meta, norm_pos_group};
use crate::scouting_stats::{display_round, Ledger};
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Season {
    pub label: String,
    pub apps: i32,
    pub goals: Option<i32>,
    pub assists: Option<i32>,
    pub rating: Option<f64>,
    pub rated: i32,
    pub listed: i32,
    pub graded: i32,
    pub official: bool,
    pub minimum: bool,
    pub leagues: Vec<Competition>,
    pub roles: BTreeMap<String, i32>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Competition {
    pub roles: BTreeMap<String, i32>,
    pub graded: i32,
    pub listed: i32,
    pub name: String,
    pub slug: String,
    pub apps: i32,
    pub goals: Option<i32>,
    pub assists: Option<i32>,
    pub rating: Option<f64>,
    pub rated: i32,
    pub official: bool,
    pub minimum: bool,
    pub ranks: Vec<Rank>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Rank {
    pub category: String,
    pub rank: i32,
    pub games: i32,
    pub goals: Option<i32>,
    pub assists: Option<i32>,
    pub passes: Option<i32>,
    pub tackles: Option<i32>,
    pub saves: Option<i32>,
    pub clean: Option<i32>,
    pub shots: Option<i32>,
    pub rating: Option<f64>,
}

pub fn board_label(category: &str) -> &'static str {
    match category {
        "highest_rated" => "Rating",
        "top_scorer" => "Goals",
        "top_assist" => "Assists",
        "top_gk" => "Goalkeepers",
        "top_cb" => "Centre backs",
        "top_fb" => "Full backs",
        "top_cdm" => "Defensive mids",
        "top_cam" => "Attacking mids",
        "top_wingers" => "Wingers",
        "top_strikers" => "Strikers",
        _ => "Other",
    }
}

fn category_role(category: &str) -> Option<&'static str> {
    match category {
        "top_gk" => Some("GK"),
        "top_cb" => Some("CB"),
        "top_fb" => Some("FB"),
        "top_cdm" => Some("CDM"),
        "top_cam" => Some("CAM"),
        "top_wingers" => Some("WM"),
        "top_strikers" => Some("ST"),
        _ => None,
    }
}

#[derive(Default)]
struct Line {
    roles: BTreeMap<String, i32>,
    listed: i32,
    grades: Vec<f64>,
    goals: Vec<i32>,
    assists: Vec<i32>,
    ranks: Vec<Rank>,
}

fn sum_all(v: &[i32], n: i32) -> Option<i32> {
    (n > 0 && v.len() == n as usize).then(|| v.iter().sum())
}

impl Line {
    fn finish(mut self, slug: String) -> Competition {
        let name = league_meta(&slug).0;
        self.ranks.sort_by_key(|r| match r.category.as_str() {
            "highest_rated" => (0, 0),
            "top_scorer" => (1, 0),
            "top_assist" => (2, 0),
            _ => (3, r.rank),
        });
        // The attacking and defensive midfield leaderboards can contain
        // exactly the same 32 appearances. Only the three general categories
        // are valid for all-position totals. Join only equal denominators.
        let find = |cat: &str| {
            let mut rows = self.ranks.iter().filter(|r| r.category == cat);
            let one = rows.next()?;
            rows.next().is_none().then_some(one)
        };
        let general = ["highest_rated", "top_scorer", "top_assist"].map(find);
        // The grade table can omit appearances without a reported grade.
        // Prefer a larger appearance count only when both output tables agree.
        let mut official = general.iter().flatten().next().map(|r| r.games).unwrap_or_default();
        if let (Some(goals), Some(assists)) = (general[1], general[2]) {
            if goals.games == assists.games {
                official = official.max(goals.games);
            }
        }
        // Position boards can overlap (CM can appear on both midfield
        // leaderboards). The largest category proves a lower bound only.
        let position_floor = self
            .ranks
            .iter()
            .filter(|r| category_role(&r.category).is_some())
            .map(|r| r.games)
            .max()
            .unwrap_or_default();
        let apps = official.max(self.listed).max(position_floor);
        let minimum = (position_floor > self.listed && position_floor > official)
            || (official > 0 && self.listed > official);
        let same = |i: usize| general[i].filter(|r| r.games == apps);
        let fallback = |v: &[i32]| {
            if self.listed == apps {
                sum_all(v, apps)
            } else if !v.is_empty() {
                Some(v.iter().sum())
            } else {
                None
            }
        };
        let rating = general[0].and_then(|r| r.rating).or_else(|| {
            (apps > 0 && self.grades.len() == apps as usize)
                .then(|| self.grades.iter().sum::<f64>() / f64::from(apps))
        });
        Competition {
            roles: self.roles,
            listed: self.listed,
            graded: self.grades.len() as i32,
            name: if name == "VPG" { String::new() } else { name.to_string() },
            slug,
            apps,
            official: official > 0 && official == apps,
            minimum,
            rating,
            rated: if rating.is_some() {
                general[0].filter(|r| r.rating.is_some()).map_or(apps, |r| r.games)
            } else {
                0
            },
            goals: same(1).and_then(|r| r.goals).or_else(|| fallback(&self.goals)),
            assists: same(2).and_then(|r| r.assists).or_else(|| fallback(&self.assists)),
            ranks: self.ranks,
        }
    }
}

#[derive(Default)]
struct Working {
    by_league: BTreeMap<String, Line>,
    roles: BTreeMap<String, i32>,
    listed: i32,
    graded: i32,
}

impl Working {
    fn finish(self, label: &str) -> Season {
        let mut leagues: Vec<_> = self.by_league.into_iter().map(|(slug, v)| v.finish(slug)).collect();
        leagues.sort_by_key(|l| std::cmp::Reverse(l.apps));
        let counted: Vec<_> = leagues.iter().filter(|l| l.apps > 0).collect();
        let apps: i32 = counted.iter().map(|l| l.apps).sum();
        let total = |f: fn(&Competition) -> Option<i32>| {
            if apps == 0 {
                None
            } else if counted.iter().any(|l| f(l).is_some()) {
                Some(counted.iter().filter_map(|l| f(l)).sum())
            } else {
                None
            }
        };
        let rated = counted.iter().map(|l| l.rated).sum::<i32>();
        let rating = counted
            .iter()
            .map(|l| l.rating.map(|r| r * f64::from(l.rated)))
            .sum::<Option<f64>>()
            .filter(|_| rated > 0)
            .map(|sum| display_round(sum / f64::from(rated), 100.));
        Season {
            label: label.to_owned(),
            apps,
            goals: total(|l| l.goals),
            assists: total(|l| l.assists),
            listed: self.listed,
            graded: self.graded,
            official: apps > 0 && counted.iter().all(|l| l.official),
            minimum: counted.iter().any(|l| l.minimum),
            rating,
            rated,
            leagues,
            roles: self.roles,
        }
    }
}

#[derive(Default)]
pub struct Book {
    pub seasons: HashMap<String, Season>,
    pub identities: HashMap<String, (String, String, String, String)>,
}

pub fn key(ledger: &Ledger, name: &str) -> String {
    let name = name.trim().to_lowercase();
    ledger
        .ids
        .get(&name)
        .and_then(|uid| ledger.latest.get(uid))
        .map(|n| n.trim().to_lowercase())
        .unwrap_or(name)
}

impl Season {
    pub fn scoped(&self, lg: &Competition) -> Season {
        Season {
            label: self.label.clone(),
            rated: lg.rated,
            apps: lg.apps,
            goals: lg.goals,
            assists: lg.assists,
            rating: lg.rating.map(|r| display_round(r, 100.)),
            official: lg.official,
            minimum: lg.minimum,
            graded: lg.graded,
            listed: lg.listed,
            roles: lg.roles.clone(),
            leagues: vec![lg.clone()],
        }
    }

    pub fn appearance_label(&self) -> String {
        if self.apps <= 0 {
            String::new()
        } else if self.minimum {
            format!("{}+", self.apps)
        } else {
            self.apps.to_string()
        }
    }

    pub fn primary(&self) -> &'static str {
        if let Some((role, _)) = self.roles.iter().max_by_key(|(_, n)| *n) {
            return norm_pos_group(role);
        }
        let mut choices = HashSet::new();
        for row in self.leagues.iter().flat_map(|l| &l.ranks) {
            if let Some(role) = category_role(&row.category) {
                choices.insert(role);
            }
        }
        // Shared CM rows or mixed positions do not establish a primary role.
        if choices.len() == 1 && (choices.contains("GK") || choices.contains("CB")) {
            *choices.iter().next().unwrap()
        } else {
            ""
        }
    }
}
// Use a single definition for the ranking table and the player's season.
pub fn board_sql(c: &Connection) -> rusqlite::Result<String> {
    // Old snapshots zero-filled every absent field. Select only the
    // counters known to be returned by that category. New snapshots
    // retain NULL for each genuinely absent counter.
    let backed: bool = c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table'
        AND name='studio_board_rows')",
        [],
        |r| r.get(0),
    )?;
    let source = if backed {
        "SELECT league_slug,category,username,team_name,team_slug,matches_played,
         coalesce(json_extract(metrics,'$._rank'),
            rank() OVER(PARTITION BY league_slug,category ORDER BY points DESC)) ranking,
         rating_sum/nullif(1.0*matches_played,0) grade, json_extract(metrics,'$.goals'),
         json_extract(metrics,'$.assists'),json_extract(metrics,'$.passes_made'),
         json_extract(metrics,'$.tackles_made'),json_extract(metrics,'$.saves'),
         json_extract(metrics,'$.clean_sheet'),json_extract(metrics,'$.shots'), coalesce(nationality,'')
         FROM studio_board_rows b WHERE season=?1 AND matches_played>0 AND (?2='' OR category=?2) AND (?3='' OR league_slug=?3)
         UNION ALL "
    } else {
        ""
    };
    let exclude = if backed {
        " AND NOT EXISTS(SELECT 1 FROM studio_board_snapshots s WHERE s.league_slug=b.league_slug
                         AND s.category=b.category AND s.season=b.season)"
    } else {
        ""
    };
    let sql=format!("{source}SELECT league_slug,category,username,coalesce(team_name,''),coalesce(team_slug,''),
         matches_played,rank_pos,avg_rating,
         CASE WHEN category NOT IN ('highest_rated','top_assist','top_gk') THEN goals END,
         CASE WHEN category NOT IN ('highest_rated','top_scorer','top_gk') THEN assists END,
         CASE WHEN category IN ('top_cdm','top_cam','top_wingers') THEN passes_made END,
         CASE WHEN category IN ('top_cb','top_fb','top_cdm') THEN tackles_made END,
         CASE WHEN category='top_gk' THEN saves END,
         CASE WHEN category IN ('top_gk','top_cb','top_fb','top_cdm') THEN clean_sheet END,NULL,coalesce(nationality,'')
         FROM vpg_leaderboards b WHERE season=?1 AND matches_played>0 AND (?2='' OR category=?2) AND (?3='' OR league_slug=?3) {exclude}");
    Ok(sql)
}

pub fn current(c: &Connection) -> String {
    c.query_row(
        "SELECT season FROM leagues WHERE season<>'' GROUP BY season
            ORDER BY count(*) DESC, cast(substr(season,2) AS integer) DESC LIMIT 1",
        [],
        |r| r.get::<_, String>(0),
    )
    .unwrap_or_else(|_| "S20".to_owned())
}

/// Collect the season while reading the verified appearances once. Identity
/// resolution is delayed until the last confirmed handle of the season is known.
#[derive(Default)]
pub struct SeasonEntries {
    rows: HashMap<i64, Working>,
    clubs: HashMap<i64, (String, String, String)>,
}

impl SeasonEntries {
    pub fn record(
        &mut self,
        uid: i64,
        club: &str,
        slug: &str,
        league: &str,
        role: &str,
        values: Option<&[Option<f64>; 8]>,
    ) {
        let entry = self.rows.entry(uid).or_default();
        let latest = self.clubs.entry(uid).or_default();
        if latest.0 != club || latest.1 != slug || latest.2 != league {
            *latest = (club.to_owned(), slug.to_owned(), league.to_owned());
        }
        entry.listed += 1;
        let line = entry.by_league.entry(league.to_owned()).or_default();
        line.listed += 1;
        if matches!(role, "GK" | "CB" | "FB" | "WB" | "CDM" | "CM" | "CAM" | "WM" | "W" | "FW" | "ST") {
            *entry.roles.entry(role.to_owned()).or_default() += 1;
            *line.roles.entry(role.to_owned()).or_default() += 1;
        }
        if let Some(v) = values {
            entry.graded += 1;
            if let Some(n) = v[0] {
                line.grades.push(n);
            }
            if let Some(n) = v[4] {
                line.goals.push(n as i32);
            }
            if let Some(n) = v[5] {
                line.assists.push(n as i32);
            }
        }
    }

    pub fn finish(mut self, ledger: &Ledger, boards: Boards) -> Book {
        let mut book = Book::default();
        let mut records: HashMap<String, Working> = HashMap::with_capacity(self.rows.len());
        for (uid, aggregate) in self.rows {
            let Some(name) = ledger.latest.get(&uid) else { continue };
            let handle = name.trim().to_lowercase();
            if ledger.ids.get(&handle) != Some(&uid) {
                continue;
            }
            let (club, slug, league) = self.clubs.remove(&uid).unwrap_or_default();
            book.identities.insert(handle.clone(), (name.clone(), club, slug, league));
            records.insert(handle, aggregate);
        }
        for (name, club, slug, league, rank) in boards.rows {
            if name.trim().is_empty() || ledger.ambiguous.contains(&name.trim().to_lowercase()) {
                continue;
            }
            let handle = key(ledger, &name);
            book.identities.entry(handle.clone()).or_insert((name, club, slug, league.clone()));
            records.entry(handle).or_default().by_league.entry(league).or_default().ranks.push(rank);
        }
        book.seasons = records.into_iter().map(|(h, r)| (h, r.finish(&ledger.season))).collect();
        book
    }
}

/// Read the public league tables concurrently with fixture verification.
/// Only the revision-checked publication transaction can expose the result.
pub struct Boards {
    rows: Vec<(String, String, String, String, Rank)>,
    pub nations: Vec<(String, String)>,
}

impl Boards {
    pub fn read(c: &Connection) -> rusqlite::Result<Self> {
        let season = current(c);
        let sql = board_sql(c)? + " ORDER BY 1,2,7";
        let mut stmt = c.prepare(&sql)?;
        let mut rows = stmt.query([season.as_str(), "", ""])?;
        let mut data = Vec::new();
        while let Some(row) = rows.next()? {
            let rank = Rank {
                category: row.get(1)?,
                rank: row.get(6)?,
                games: row.get(5)?,
                rating: row.get::<_, Option<f64>>(7)?.filter(|x| *x > 0. && *x <= 10.),
                goals: row.get(8)?,
                assists: row.get(9)?,
                passes: row.get(10)?,
                tackles: row.get(11)?,
                saves: row.get(12)?,
                clean: row.get(13)?,
                shots: row.get(14)?,
            };
            data.push((row.get(2)?, row.get(3)?, row.get(4)?, row.get(0)?, rank));
        }
        let mut flags = c.prepare(
            "SELECT username, nationality FROM vpg_leaderboards
            WHERE coalesce(nationality,'')<>'' ORDER BY updated_utc DESC,league_slug,category",
        )?;
        let nations = flags
            .query_map([], |row| Ok((row.get(0)?, row.get(1)?)))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        Ok(Self { rows: data, nations })
    }
}

/// Full appearance ledger for career history. Graded form is queried separately.
/// An archive league guessed from the club's current membership is not a
/// historical assignment. Only identify a league through the corresponding fixture.
pub fn career(
    c: &Connection,
    uid: i64,
    selected: Option<&str>,
    league: Option<&str>,
) -> rusqlite::Result<Vec<crate::db::SeasonCareerRow>> {
    type Key = (String, String, String, String);
    #[derive(Default)]
    struct Group {
        apps: i32,
        grades: i32,
        sum: f64,
        values: [i32; 5],
        valid: [i32; 5],
    }
    let mut totals = BTreeMap::<Key, Group>::new();
    let mut st = c.prepare(
        "WITH games AS (
         SELECT p.*,count(*) OVER (PARTITION BY p.match_id) AS appearances
          FROM player_matches p WHERE p.vpg_user_id=?1 AND p.vpg_user_id>0)
         SELECT p.season,p.team_name,CASE WHEN f.season=p.season THEN f.league_slug ELSE '' END,
            coalesce(nullif(p.position,''),''),p.match_rating,p.passes_made,p.tackles_made,
            p.shots,p.goals,p.assists,p.saves,CASE WHEN f.match_id IS NOT NULL THEN p.clean_sheet END,
            f.match_id IS NULL OR a.basis='linked fixtures'
         FROM games p LEFT JOIN fixtures f USING(match_id)
         LEFT JOIN studio_appearance_index a ON p.match_id=a.match_id AND a.uid=p.vpg_user_id
             AND trim(p.username)=a.name
         WHERE p.appearances=1 AND p.is_forfeit=0 AND (?2 IS NULL OR f.league_slug=?2) AND
          (f.match_id IS NULL OR (f.status='complete' AND f.is_forfeit=0 AND f.season=p.season
          AND julianday(f.kickoff_utc)<julianday('now') AND f.home_slug<>f.away_slug
          AND ((f.home_team=p.team_name AND f.home_slug=p.team_slug)
           OR (f.away_team=p.team_name AND f.away_slug=p.team_slug))))",
    )?;
    let mut rows = st.query(rusqlite::params![uid, league])?;
    while let Some(row) = rows.next()? {
        let pos: String = row.get(3)?;
        let role = crate::scouting_stats::position(&pos);
        if selected.is_some_and(|s| s != role) {
            continue;
        }
        let key = (
            row.get(0)?,
            row.get::<_, Option<String>>(1)?.unwrap_or_default(),
            row.get::<_, Option<String>>(2)?.unwrap_or_default(),
            role.to_owned(),
        );
        let g = totals.entry(key).or_default();
        g.apps += 1;
        if !row.get::<_, Option<bool>>(12)?.unwrap_or_default() {
            continue;
        }
        let mut v: [Option<f64>; 8] = [None; 8];
        for (i, s) in v.iter_mut().enumerate() {
            *s = row.get(4 + i)?;
        }
        crate::scouting_stats::sanitize(role, &mut v);
        let Some(grade) = v[0].filter(|n| *n > 0.) else { continue };
        g.sum += grade;
        g.grades += 1;
        for (i, j) in [4, 5, 2, 1, 7].into_iter().enumerate() {
            if i == 4 && !matches!(role, "CB" | "GK" | "FB" | "WB" | "CDM") {
                continue;
            }
            if let Some(value) = v[j] {
                g.values[i] += value as i32;
                g.valid[i] += 1;
            }
        }
    }
    let mut career = Vec::new();
    for ((season, team_name, slug, position_group), g) in totals {
        let name = league_meta(&slug).0;
        let [goals, assists, tackles, passes, clean_sheets] = g.values;
        career.push(crate::db::SeasonCareerRow {
            season,
            team_name,
            league_name: if name == "VPG" { String::new() } else { name.into() },
            position_group,
            apps: g.apps,
            avg_rating: g.sum / f64::from(g.grades.max(1)),
            goals,
            assists,
            tackles,
            passes,
            clean_sheets,
            valid: g.valid,
        });
    }
    career.sort_by_key(|s| {
        std::cmp::Reverse((s.season.trim_start_matches('S').parse::<i32>().unwrap_or_default(), s.apps))
    });
    Ok(career)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn row(category: &str, n: i32) -> Rank {
        Rank { category: category.into(), rank: 2, games: n, ..Rank::default() }
    }
    #[test]
    fn cm_does_not_play_102_games_by_appearing_in_multiple_tables() {
        let mut v = Working { listed: 31, graded: 24, ..Working::default() };
        v.roles.insert("CM".into(), 31);
        let b = v.by_league.entry("Championship-B".into()).or_default();
        b.ranks = vec![
            Rank { rating: Some(305.7 / 38.), ..row("highest_rated", 38) },
            Rank { goals: Some(22), ..row("top_scorer", 38) },
            Rank { assists: Some(19), ..row("top_assist", 38) },
            row("top_cam", 32),
            row("top_cdm", 32),
        ];
        let s = v.finish("S20");
        assert_eq!(
            (s.apps, s.goals, s.assists, s.rating, s.primary()),
            (38, Some(22), Some(19), Some(8.04), "CM")
        );
        assert_eq!((s.listed, s.graded, s.leagues[0].ranks.len()), (31, 24, 5));
    }
    #[test]
    fn ungraded_appearances_are_included_once_with_independent_rating_weight() {
        let mut w = Working::default();
        for (lg, n, graded, r, g, a) in [("A", 32, 30, 207.9, 9, 2), ("B", 15, 14, 94.2, 1, 0)] {
            w.by_league.entry(lg.into()).or_default().ranks = vec![
                Rank { rating: Some(r / f64::from(graded)), ..row("highest_rated", graded) },
                Rank { goals: Some(g), ..row("top_scorer", n) },
                Rank { assists: Some(a), ..row("top_assist", n) },
            ];
        }
        let s = w.finish("S20");
        assert_eq!((s.apps, s.rated, s.goals, s.assists, s.rating), (47, 44, Some(10), Some(2), Some(6.87)));
        assert_eq!(s.scoped(&s.leagues[1]).rated, 14);
    }
    #[test]
    fn overlapping_position_boards_are_a_floor_without_a_season_total() {
        let mut w = Working::default();
        w.by_league.entry("one".into()).or_default().ranks =
            vec![row("top_cdm", 32), row("top_cam", 32), row("top_strikers", 2)];
        let s = w.finish("S20");
        assert_eq!(s.apps, 32);
        assert!(s.minimum && !s.official);
        assert_eq!(s.appearance_label(), "32+");
        assert_eq!(s.scoped(&s.leagues[0]).appearance_label(), "32+");
        assert_eq!((s.primary(), s.goals, s.rating), ("", None, None));
        let mut w = Working::default();
        w.by_league.entry("one".into()).or_default().ranks = vec![row("top_gk", 20)];
        let g = w.finish("S20");
        assert_eq!((g.primary(), g.appearance_label()), ("GK", "20+".to_owned()));
    }
    #[test]
    fn missing_metrics_and_different_samples_are_not_zeroes() {
        let mut w = Working::default();
        for (lg, n) in [("A", 30), ("B", 12)] {
            let c = w.by_league.entry(lg.into()).or_default();
            c.ranks = vec![
                row("highest_rated", n),
                Rank { goals: Some(5), ..row("top_scorer", n) },
                Rank { assists: Some(4), ..row("top_assist", n - 1) },
            ];
        }
        let s = w.finish("S20");
        assert_eq!((s.apps, s.goals, s.assists, s.rating), (42, Some(10), None, None));
        assert!(s.leagues.iter().all(|l| l.name.is_empty()));
    }
}
