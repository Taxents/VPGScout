//! League and position filters must intersect before any counter, attribute,
//! peer comparison or summary is calculated. No club-membership guesses.
use crate::rating::index_to_stars;
use crate::scouting_attributes::Model;
use crate::scouting_season::{Book, Season};
use crate::scouting_stats::{display_round, Ledger, RoleLine};
use rusqlite::{params, Connection};
use std::collections::{BTreeMap, HashMap};

pub(crate) const SCHEMA:&str="
CREATE TABLE IF NOT EXISTS studio_league_rows(
    handle TEXT NOT NULL, slug TEXT NOT NULL, selected TEXT NOT NULL,
    role TEXT NOT NULL, secondary TEXT NOT NULL, games INTEGER NOT NULL,
    avg REAL NOT NULL, rating REAL NOT NULL, stars REAL NOT NULL, consistency INTEGER NOT NULL,
    level TEXT NOT NULL, style TEXT NOT NULL, pros TEXT NOT NULL, cons TEXT NOT NULL,
    stats TEXT NOT NULL, league_name TEXT NOT NULL, uid INTEGER,
    PRIMARY KEY(slug,selected,handle)
);
CREATE INDEX IF NOT EXISTS studio_league_rank_v3 ON studio_league_rows(slug,selected,rating DESC);
CREATE INDEX IF NOT EXISTS studio_league_uid_v3 ON studio_league_rows(slug,selected,uid);
DROP VIEW IF EXISTS studio_scoped_cards;
CREATE VIEW studio_scoped_cards AS
   SELECT p.username,p.display_name,p.nationality,p.current_club,p.current_club_slug,
     r.slug AS current_league_slug,r.league_name AS current_league_name,
     r.role AS primary_pos,r.secondary AS secondary_positions,r.games AS total_apps,
     coalesce((SELECT apps FROM studio_video_apps v WHERE v.uid=r.uid AND v.slug=r.slug AND v.role=r.selected),0)
       AS vod_apps,r.avg AS avg_rating,r.rating AS vpg_index,r.stars AS fm_stars,r.consistency AS consistency_20,
     CASE WHEN r.games>=4 AND r.rating>0 THEN r.rating-60 ELSE 0 END AS hidden_gem_delta,
     CASE WHEN r.games>=12 THEN 'Medium' ELSE 'Low' END AS confidence_tier,
     r.level AS tier_verdict,r.style AS playstyle_tag,'' AS manager_bio,
     json_object('output',r.rating,'consistency',r.consistency*5) AS pillars_json,
     r.pros AS pros_json,r.cons AS cons_json,p.clubs_history_json,
     CASE WHEN r.selected='ALL' THEN r.stats ELSE json_insert(r.stats,
        '$.season',json_extract(l.stats,'$.season'),'$.roles',json_extract(l.stats,'$.roles'))
        END AS stats_summary_json,
     json_array(r.slug) AS leagues_history_json, r.selected AS selection
   FROM studio_league_rows r JOIN player_ratings p ON lower(p.username)=r.handle
   JOIN studio_league_rows l ON l.slug=r.slug AND l.selected='ALL' AND l.handle=r.handle;
";

/// One JSON contract for global, positional and league-scoped cards. Encode
/// the borrowed typed aggregates directly, without constructing Value trees.
#[derive(serde::Serialize)]
pub struct CardFacts<'a> {
    pub account: Option<i64>,
    pub basis: &'a str,
    pub unavailable: i32,
    pub attributes: &'a [crate::scouting_attributes::Attribute],
    pub field_reports: [i32; 7],
    #[serde(skip_serializing_if = "Option::is_none")]
    pub league: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub appearances: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub role_filter: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub season: Option<&'a Season>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub roles: Option<&'a [RoleLine]>,
    pub shots_pg: f64,
    pub goals: i32,
    pub assists: i32,
    pub tackles: i32,
    pub passes: i32,
    pub saves: i32,
    pub clean_sheets: i32,
    pub red_cards: i32,
    pub goals_pg: f64,
    pub assists_pg: f64,
    pub tackles_pg: f64,
    pub passes_pg: f64,
    pub saves_pg: f64,
    pub clean_sheet_pct: f64,
}

pub fn encode(v: &impl serde::Serialize) -> String {
    // All keys in this schema are strings and the numerical fields are
    // sanitized before they enter the model.
    serde_json::to_string(v).expect("Invalid scouting card")
}

pub struct LeagueCard {
    name: String,
    slug: String,
    selection: String,
    role: String,
    secondary: String,
    games: i32,
    avg: f64,
    index: f64,
    consistency: i32,
    level: String,
    style: String,
    pros: String,
    cons: String,
    facts: String,
    league_name: String,
    uid: Option<i64>,
}

pub fn prepare(ledger: &Ledger, book: &Book) -> Vec<LeagueCard> {
    let mut cards = Vec::new();
    let mut groups: BTreeMap<&str, HashMap<String, Season>> = BTreeMap::new();
    for (name, season) in &book.seasons {
        for lg in &season.leagues {
            if lg.slug.is_empty() || lg.apps <= 0 && lg.ranks.is_empty() {
                continue;
            }
            groups.entry(&lg.slug).or_default().insert(name.clone(), season.scoped(lg));
        }
    }
    let empty = HashMap::new();
    for (slug, seasons) in groups {
        let lines = ledger.leagues.get(slug).unwrap_or(&empty);
        let model = Model::fit_rows(&ledger.ids, lines, &seasons);
        for (name, season) in seasons {
            let uid = ledger.ids.get(&name);
            let roles = uid.and_then(|id| lines.get(id)).map(Vec::as_slice).unwrap_or_default();
            let default = roles.first().map_or_else(|| season.primary(), |r| r.role.as_str());
            for selected in std::iter::once("ALL").chain(roles.iter().map(|l| l.role.as_str())) {
                let all = selected == "ALL";
                let role = if all { default } else { selected };
                let active = roles.iter().find(|r| r.role == role);
                let profile = model.profile(role, active, &season, all);
                let other: Vec<_> = roles.iter().filter(|l| l.role != role).map(|l| &l.role).collect();
                let sample: &[RoleLine] =
                    if all { roles } else { active.map(std::slice::from_ref).unwrap_or_default() };
                let n = sample.iter().map(|r| r.apps).sum::<i32>();
                let avg = if n > 0 {
                    display_round(
                        sample.iter().map(|r| r.avg * f64::from(r.apps)).sum::<f64>() / f64::from(n),
                        100.,
                    )
                } else if all {
                    season.rating.unwrap_or_default()
                } else {
                    0.
                };
                let games = if n > 0 || !all { n } else { season.apps };
                let appearances = if all { season.apps } else { active.map_or(0, |r| r.matches) };
                let totals: [i32; 7] = std::array::from_fn(|i| sample.iter().map(|r| r.totals[i]).sum());
                let valid: [i32; 7] = std::array::from_fn(|i| sample.iter().map(|r| r.valid[i]).sum());
                let rate = |i: usize| {
                    (valid[i] > 0)
                        .then(|| display_round(f64::from(totals[i]) / f64::from(valid[i]), 100.))
                        .unwrap_or_default()
                };
                let basis = if n > 0 {
                    "linked fixtures"
                } else if all && (season.official || season.minimum) {
                    "leaderboard"
                } else {
                    "lineup"
                };
                // Persist the season and role list once per account/league.
                // The detail view hydrates them for a particular role.
                let facts = encode(&CardFacts {
                    league: Some(slug),
                    appearances: Some(appearances),
                    role_filter: Some(selected),
                    account: uid.copied(),
                    basis,
                    attributes: &profile.attributes,
                    field_reports: valid,
                    season: all.then_some(&season),
                    roles: all.then_some(roles),
                    shots_pg: rate(2),
                    goals: totals[3],
                    assists: totals[4],
                    tackles: totals[1],
                    passes: totals[0],
                    saves: totals[5],
                    clean_sheets: totals[6],
                    red_cards: sample.iter().map(|r| r.cards).sum::<i32>(),
                    goals_pg: rate(3),
                    assists_pg: rate(4),
                    tackles_pg: rate(1),
                    passes_pg: rate(0),
                    saves_pg: rate(5),
                    clean_sheet_pct: 100. * rate(6),
                    unavailable: season.listed - season.graded,
                });
                cards.push(LeagueCard {
                    name: name.clone(),
                    slug: slug.into(),
                    selection: selected.into(),
                    role: role.into(),
                    secondary: encode(&other),
                    games,
                    avg,
                    index: active.map_or(0., |r| r.index),
                    consistency: active.map_or(0, |r| r.consistency),
                    level: profile.level,
                    style: profile.style,
                    pros: encode(&profile.pros),
                    cons: encode(&profile.cons),
                    facts,
                    league_name: season.leagues[0].name.clone(),
                    uid: uid.copied(),
                });
            }
        }
    }
    cards
}

pub fn write(c: &Connection, cards: Vec<LeagueCard>) -> rusqlite::Result<()> {
    let mut insert = c.prepare(
        "INSERT INTO next_studio_league_rows VALUES
        (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17)",
    )?;
    for r in cards {
        insert.execute(params![
            r.name,
            r.slug,
            r.selection,
            r.role,
            r.secondary,
            r.games,
            r.avg,
            r.index,
            index_to_stars(r.index),
            r.consistency,
            r.level,
            r.style,
            r.pros,
            r.cons,
            r.facts,
            r.league_name,
            r.uid
        ])?;
    }
    Ok(())
}
