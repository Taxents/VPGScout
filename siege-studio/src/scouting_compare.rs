//! Same role, same source and same period for both players. Compare only
//! defined measurements. A sample size, a tackle or a team result is not
//! evidence of a better individual decision.
use crate::db::{norm_pos_group, open_conn, player_summary, PlayerSummary, SimilarPlayer};
use crate::rating::index_to_stars;
use crate::scouting_stats::{self, RoleLine};
use rusqlite::{params, Connection};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

type Values = [Option<f64>; 8];
type Ranks = Vec<(String, i32)>;
const LABELS: [&str; 8] = [
    "Match grade",
    "Passes / g",
    "Tackles / g",
    "Shots / g",
    "Goals / g",
    "Assists / g",
    "Saves / g",
    "Clean sheets",
];
const MIN_REPORTS: i32 = 5;

#[derive(Default)]
struct Distribution {
    sum: [f64; 8],
    n: [i32; 8],
}
impl Distribution {
    fn add(&mut self, values: Values) {
        for (i, v) in values.iter().enumerate() {
            if let Some(x) = v {
                self.sum[i] += x;
                self.n[i] += 1;
            }
        }
    }
    fn rates(&self) -> Values {
        std::array::from_fn(|i| {
            (self.n[i] >= MIN_REPORTS).then(|| self.sum[i] / f64::from(self.n[i]))
        })
    }
}

fn rounded(v: f64) -> f64 {
    crate::scouting_stats::display_round(v, 100.)
}
fn rates(r: &RoleLine) -> Values {
    let v = [
        r.passes,
        r.tackles,
        r.shots,
        r.goals,
        r.assists,
        r.saves,
        100. * r.clean,
    ];
    std::array::from_fn(|i| {
        if i == 0 {
            Some(r.avg)
        } else {
            (r.valid[i - 1] > 0).then(|| v[i - 1])
        }
    })
}

struct Peer {
    name: String,
    club: String,
    index: f64,
    tag: String,
    values: Values,
}
struct Reference {
    peers: Vec<Peer>,
    columns: [Vec<f64>; 8],
    axes: Vec<usize>,
    targets: BTreeMap<i64, Values>,
}
impl Reference {
    fn load(c: &Connection, pos: &str, exclude: &[i64], season: &str, league:&str) -> rusqlite::Result<Self> {
        // Recreate unrounded rates from the same player, role, period and
        // source as the card. A grade on its own counts only toward grade.
        let mut st = c.prepare(
            "SELECT vpg_user_id,match_rating,passes_made,tackles_made,shots,
                    goals,assists,saves,clean_sheet FROM studio_reported_matches
             WHERE studio_role=?1 AND studio_basis='linked fixtures'
                    AND (?2='ALL' OR season=?2) AND (?3='' OR league_slug=?3)",
        )?;
        let mut rows = st.query(params![pos, season,league])?;
        let mut data = BTreeMap::<i64, Distribution>::new();
        while let Some(row) = rows.next()? {
            let uid = row.get(0)?;
            let mut values = [None; 8];
            for (i, v) in values.iter_mut().enumerate() {
                *v = row.get(i + 1)?;
            }
            scouting_stats::sanitize(pos, &mut values);
            data.entry(uid).or_default().add(values);
        }
        let targets = exclude
            .iter()
            .filter_map(|uid| Some((*uid, data.remove(uid)?.rates())))
            .collect();
        let query=if league.is_empty(){
            "SELECT r.uid,r.username,p.current_club,r.vpg_index,r.playstyle_tag
             FROM studio_role_rows r JOIN player_ratings p ON p.username=r.username
             WHERE r.primary_pos=?1 AND r.total_apps>=?2 AND ?3='' ORDER BY r.uid"
        }else{
            "SELECT r.uid,p.username,p.current_club,r.rating,r.style
             FROM studio_league_rows r JOIN player_ratings p ON lower(p.username)=r.handle
             WHERE r.selected=?1 AND r.games>=?2 AND r.slug=?3 AND r.uid IS NOT NULL ORDER BY r.uid"
        };
        let mut st = c.prepare(query)?;
        let mut rows = st.query(params![pos, MIN_REPORTS,league])?;
        let mut peers = Vec::new();
        while let Some(row) = rows.next()? {
            let uid: i64 = row.get(0)?;
            if let Some(d) = data.remove(&uid).filter(|d| d.n[0] >= MIN_REPORTS) {
                peers.push(Peer {
                    name: row.get(1)?,
                    club: row.get(2)?,
                    index: row.get(3)?,
                    tag: row.get(4)?,
                    values: d.rates(),
                });
            }
        }
        let columns = std::array::from_fn(|i| {
            let mut x = peers.iter().filter_map(|p| p.values[i]).collect::<Vec<_>>();
            x.sort_by(f64::total_cmp);
            x
        });
        let priority: &[usize] = match pos {
            "GK" => &[0, 6, 1, 7],
            "CB" | "CDM" | "FB" | "WB" => &[0, 1, 2, 7, 5, 3, 4],
            "CAM" | "WM" | "CM" => &[0, 1, 5, 3, 4, 2],
            _ => &[0, 4, 3, 5, 1, 2],
        };
        let axes = priority
            .iter()
            .copied()
            .filter(|&i| usable(&columns[i]))
            .take(6)
            .collect();
        Ok(Self {
            peers,
            columns,
            axes,
            targets,
        })
    }
    fn ranks(&self, v: &Values, both: Option<&Values>) -> Ranks {
        self.axes
            .iter()
            .filter_map(|&i| {
                if both.is_some_and(|b| b[i].is_none()) {
                    return None;
                }
                Some((LABELS[i].into(), midrank(&self.columns[i], v[i]?)?))
            })
            .collect()
    }
}
fn usable(sorted: &[f64]) -> bool {
    sorted.len() >= 10 && sorted.first() != sorted.last()
}
fn midrank(sorted: &[f64], x: f64) -> Option<i32> {
    if !usable(sorted) || !x.is_finite() {
        return None;
    }
    let lower = sorted.partition_point(|v| *v < x - 1e-8);
    let upper = sorted.partition_point(|v| *v <= x + 1e-8);
    Some((50. * (lower + upper) as f64 / sorted.len() as f64).round_ties_even() as i32)
}

pub fn peers(c: &Connection, target: &PlayerSummary) -> (Ranks, Vec<SimilarPlayer>) {
    let role = &target.primary_pos;
    let Some(_) = target
        .stats
        .roles
        .iter()
        .find(|r| &r.role == role && r.apps >= MIN_REPORTS)
    else {
        return Default::default();
    };
    let Some(uid) = target.stats.account else {
        return Default::default();
    };
    let Ok(group) = Reference::load(c, role, &[uid], &target.stats.season.label,&target.stats.league) else {
        return Default::default();
    };
    let Some(&x) = group.targets.get(&uid) else {
        return Default::default();
    };
    let ranks = group.ranks(&x, None);
    // Compare the distribution of actions only, excluding grade and team results.
    let metrics: Vec<usize> = (1..7)
        .filter(|&i| x[i].is_some() && usable(&group.columns[i]))
        .collect();
    if metrics.len() < 2 {
        return (ranks, vec![]);
    }
    let mut similar = Vec::new();
    for p in &group.peers {
        let mut diff = 0.;
        let mut n = 0;
        for &i in &metrics {
            let Some(y) = p.values[i] else { continue };
            let a = midrank(&group.columns[i], x[i].unwrap()).unwrap();
            let b = midrank(&group.columns[i], y).unwrap();
            diff += f64::from((a - b).abs());
            n += 1;
        }
        if n != metrics.len() {
            continue;
        }
        similar.push(SimilarPlayer {
            username: p.name.clone(),
            current_club: p.club.clone(),
            primary_pos: role.clone(),
            vpg_index: p.index,
            star_rating: index_to_stars(p.index),
            playstyle_tag: p.tag.clone(),
            similarity_pct: rounded(100. - diff / n as f64),
        });
    }
    similar.sort_by(|a, b| {
        b.similarity_pct
            .total_cmp(&a.similarity_pct)
            .then(a.username.cmp(&b.username))
    });
    similar.truncate(6);
    (ranks, similar)
}

#[derive(Default)]
pub struct SeasonPosSnapshot {
    pub has_data: bool,
    pub apps: i32,
    pub club: String,
    pub vpg_index: f64,
    pub star_rating: f64,
    values: Values,
    valid: [i32; 8],
    consistency: i32,
    win_pct: Option<f64>,
    conceded: Option<f64>,
    conversion: Option<f64>,
    saves_faced: Option<(i32,i32)>,
    linked: bool,
    mixed: bool,
}
pub struct SeasonRatingPair {
    pub season: String,
    pub idx_a: Option<f64>,
    pub apps_a: i32,
    pub idx_b: Option<f64>,
    pub apps_b: i32,
}
pub struct ComparePosOption {
    pub pos: String,
    pub apps_a: i32,
    pub apps_b: i32,
}
#[derive(Default)]
pub struct CompareMetricRow {
    pub label: String,
    pub val_a: String,
    pub val_b: String,
    pub winner: i32,
    pub note_a: String,
    pub note_b: String,
}
pub struct PlayerComparison {
    pub summary_a: PlayerSummary,
    pub summary_b: PlayerSummary,
    pub selected_pos: String,
    pub selected_season: String,
    pub pos_options: Vec<ComparePosOption>,
    pub available_seasons: Vec<String>,
    pub snap_a: SeasonPosSnapshot,
    pub snap_b: SeasonPosSnapshot,
    pub season_ratings: Vec<SeasonRatingPair>,
    pub spider_a: Ranks,
    pub spider_b: Ranks,
    pub rows: Vec<CompareMetricRow>,
    pub attributes: Vec<CompareMetricRow>,
}

struct Game {
    season: String,
    role: String,
    team: String,
    values: Values,
    win: Option<f64>,
    ga: Option<f64>,
    linked: bool,
    keeper_goals: Option<i32>,
}
fn games(c: &Connection, player: &PlayerSummary,current:&str,league:&str) -> rusqlite::Result<Vec<Game>> {
    // The rating cache keeps a single active basis per account. Read earlier
    // reports separately so a current lineup cannot hide an older archive.
    // Unlinked reports carry no reliable league or team outcome.
    let mut st=c.prepare("
        SELECT r.season,r.studio_role role,r.team_name,r.match_rating,r.passes_made,r.tackles_made,r.shots,
            r.goals,r.assists,r.saves,r.clean_sheet,
            CASE WHEN r.studio_basis='linked fixtures' AND r.team_ga>=0 AND r.team_gf>=0 THEN r.team_gf>r.team_ga END won,
            CASE WHEN r.studio_basis='linked fixtures' THEN r.team_ga END conceded,
            r.studio_basis='linked fixtures' linked,s.keeper_goals,r.verified_kickoff played,r.match_id
        FROM studio_reported_matches r LEFT JOIN studio_sample_cache s ON s.match_id=r.match_id AND s.uid=r.vpg_user_id
        WHERE r.vpg_user_id=?1 AND r.studio_basis=?2 AND r.season=?3
            AND (?4='' OR (r.studio_basis='linked fixtures' AND s.league_slug=?4))
        ORDER BY r.verified_kickoff DESC,r.match_id DESC")?;
    let rows = st.query_map(params![player.stats.account, player.stats.basis,current,league], |r| {
        let role=norm_pos_group(&r.get::<_,Option<String>>(1)?.unwrap_or_default()).to_owned();
        let mut values = [None; 8];
        for (i, v) in values.iter_mut().enumerate() {
            *v = r.get(i + 3)?;
        }
        scouting_stats::sanitize(&role, &mut values);
        if !r.get::<_,bool>(13)?{values[7]=None;}
        Ok(Game {
            season: r.get(0)?,
            role,
            team: r.get::<_,Option<String>>(2)?.unwrap_or_default(),
            values,
            win: r.get(11)?,
            ga: r.get(12)?,
            linked: r.get(13)?,
            keeper_goals:r.get(14)?,
        })
    })?;
    let mut out=rows.collect::<rusqlite::Result<Vec<_>>>()?;
    if let Some(uid)=player.stats.account{
        for r in crate::scouting_period::prior(c,current,None,Some(uid))? {
            if !league.is_empty() && league!=r.league{continue;}
            out.push(Game{season:r.season,role:r.role,team:r.team,values:r.values,win:r.win,ga:r.ga,
                linked:r.linked,keeper_goals:r.keeper_goals});
        }
    }
    out.retain(|g|!g.role.is_empty() && g.values[0].is_some());
    Ok(out)
}
fn average(iter: impl Iterator<Item = Option<f64>>) -> Option<f64> {
    let (sum, n) = iter.flatten().fold((0., 0), |(sum, n), x| (sum + x, n + 1));
    (n > 0).then(|| sum / f64::from(n))
}
fn snapshot(games: &[Game], player: &PlayerSummary, pos: &str, season: &str) -> SeasonPosSnapshot {
    let rows = games
        .iter()
        .filter(|g| g.role == pos && (season == "ALL" || g.season == season))
        .collect::<Vec<_>>();
    let apps = rows.len() as i32;
    if apps == 0 {
        return SeasonPosSnapshot::default();
    }
    let mut values: Values = std::array::from_fn(|i| average(rows.iter().map(|g| g.values[i])));
    for v in values.iter_mut() {
        *v = v.map(rounded);
    }
    values[7] = values[7].map(|v| 100. * v);
    let mut index = 0.;
    let linked = rows.iter().all(|g|g.linked);
    if let Some(line) = player
        .stats
        .roles
        .iter()
        .find(|r| r.role == pos && r.peers >= 20)
    {
        // Equal numbers of reports in two seasons do not make them the
        // same games. Never reuse this year's attributes for an archive.
        if linked && line.apps == apps && rows.iter().all(|g|g.season==player.stats.season.label) {
            index = line.index;
            values = rates(line);
        }
    }
    let mut shots = 0.;
    let mut goals = 0.;
    let (mut saved,mut faced)=(0,0);
    for g in &rows {
        if let (Some(s), Some(t)) = (g.values[3],g.values[4]){
            if s>=t && t>=0. {shots+=s;goals+=t;}
        }
        if let (Some(s),Some(ga))=(g.values[6],g.keeper_goals.filter(|n|(0..=24).contains(n))) {
            saved+=s as i32;
            faced+=s as i32+ga;
        }
    }
    SeasonPosSnapshot {
        has_data: true,
        apps,
        club: rows[0].team.clone(),
        vpg_index: index,
        star_rating: index_to_stars(index),
        values,
        valid: std::array::from_fn(|i| {
            rows.iter().filter(|g| g.values[i].is_some()).count() as i32
        }),
        linked,
        mixed: !linked && rows.iter().any(|g|g.linked),
        consistency: scouting_stats::consistency(rows.iter().filter_map(|g| g.values[0])),
        win_pct: average(rows.iter().map(|g| g.win)).map(|v| 100. * v),
        conceded: average(rows.iter().map(|g| g.ga)),
        conversion: (shots > 0.).then(|| 100. * goals / shots),
        saves_faced: (pos=="GK" && faced>0).then_some((saved,faced)),
    }
}
fn compare_rows(a: &SeasonPosSnapshot, b: &SeasonPosSnapshot, pos: &str) -> Vec<CompareMetricRow> {
    let mut out = vec![];
    let source = |v: &SeasonPosSnapshot| {
        if !v.has_data {
            ""
        } else if v.mixed {
            "Mixed"
        } else if v.linked {
            "Fixtures"
        } else {
            "Archive"
        }
    };
    out.push(CompareMetricRow {
        label: "SOURCE".into(),
        val_a: source(a).into(),
        val_b: source(b).into(),
        ..Default::default()
    });
    let mut add =
        |name: &str, x: Option<f64>, y: Option<f64>, digits: usize, suffix: &str, rank: bool| {
            if x.is_none() && y.is_none() {
                return;
            }
            let display = |n: Option<f64>| {
                n.map(|v| format!("{v:.digits$}{suffix}"))
                    .unwrap_or_else(|| "".into())
            };
            let annotate = |v: Option<f64>, source: &SeasonPosSnapshot| {
                let mut s = display(v);
                if let Some(i) = LABELS.iter().position(|k| k.eq_ignore_ascii_case(name)) {
                    if v.is_some() && source.valid[i] > 0 && source.valid[i] < source.apps {
                        s.push_str(&format!(" (n={})", source.valid[i]));
                    }
                }
                s
            };
            let (val_a, val_b) = (annotate(x, a), annotate(y, b));
            let winner = match (x, y) {
                (Some(l), Some(r))
                    if rank
                        && a.linked
                        && b.linked
                        && a.apps >= MIN_REPORTS
                        && b.apps >= MIN_REPORTS
                        && val_a != val_b =>
                {
                    if l > r {
                        1
                    } else {
                        2
                    }
                }
                _ => 0,
            };
            out.push(CompareMetricRow {
                label: name.into(),
                val_a,
                val_b,
                winner,
                ..Default::default()
            });
        };
    let positive = |x: f64| (x > 0.).then_some(x);
    add(
        "ROLE INDEX",
        positive(a.vpg_index),
        positive(b.vpg_index),
        1,
        "",
        true,
    );
    add(
        "REPORTS",
        positive(a.apps as f64),
        positive(b.apps as f64),
        0,
        "",
        false,
    );
    add("MATCH GRADE", a.values[0], b.values[0], 2, "", true);
    add(
        "CONSISTENCY",
        positive(a.consistency as f64),
        positive(b.consistency as f64),
        0,
        "/20",
        false,
    );
    let order: &[usize] = match pos {
        "GK" => &[6, 1, 7],
        "CB" | "CDM" | "FB" | "WB" => &[1, 2, 7, 5, 4, 3],
        _ => &[4, 5, 3, 1, 2],
    };
    for &i in order {
        add(
            &LABELS[i].to_uppercase(),
            a.values[i],
            b.values[i],
            if i == 7 { 0 } else { 2 },
            if i == 7 { "%" } else { "" },
            false,
        );
    }
    if pos == "GK" {
        add("TEAM CONCEDED / G", a.conceded, b.conceded, 2, "", false);
    }
    if matches!(pos, "ST" | "FW" | "W" | "CAM") {
        add("GOALS / SHOTS", a.conversion, b.conversion, 0, "%", false);
    }
    add("TEAM WINS", a.win_pct, b.win_pct, 0, "%", false);
    if pos=="GK" && (a.saves_faced.is_some()||b.saves_faced.is_some()){
        let label=|v:&SeasonPosSnapshot| v.saves_faced.map(|(saved,faced)|
            format!("{:.0}% ({saved}/{faced})",100.*f64::from(saved)/f64::from(faced))).unwrap_or_default();
        out.push(CompareMetricRow{label:"SAVE PERCENTAGE".into(),val_a:label(a),val_b:label(b),..Default::default()});
    }
    out
}
fn role_attributes(c:&Connection,a:&PlayerSummary,b:&PlayerSummary,pos:&str,league:&str)->Vec<CompareMetricRow>{
    let attributes=|p:&PlayerSummary|crate::db::scoped_summary(c,&p.username,Some(pos),league)
        .filter(|s|s.stats.account==p.stats.account && s.stats.basis=="linked fixtures" && s.total_apps>0)
        .map(|r|r.stats.attributes).unwrap_or_default();
    let (left,right)=(attributes(a),attributes(b));
    let mut rows=Vec::new();
    for attr in left.iter().chain(&right){
        if rows.iter().any(|r:&CompareMetricRow|r.label==attr.label){continue;}
        let grade=|all:&[crate::scouting_attributes::Attribute]|all.iter().find(|r|r.key==attr.key).map(|r|(r.grade,r.sample));
        let (l,r)=(grade(&left),grade(&right));
        let (x,y)=(l.map(|v|v.0),r.map(|v|v.0));
        let winner=match (l.filter(|v|v.1>=MIN_REPORTS).map(|v|v.0),r.filter(|v|v.1>=MIN_REPORTS).map(|v|v.0)) {
            (Some(l),Some(r)) if l>r=>1,
            (Some(l),Some(r)) if r>l=>2,
            _=>0,
        };
        rows.push(CompareMetricRow{
            label:attr.label.clone(),winner,
            val_a:x.map(|n|n.to_string()).unwrap_or_default(),val_b:y.map(|n|n.to_string()).unwrap_or_default(),
            ..Default::default()
        });
    }
    rows
}

pub fn build_player_comparison(
    path: &Path,
    ua: &str,
    ub: &str,
    season: Option<&str>,
    role: Option<&str>,
) -> Option<PlayerComparison> {
    build_scoped_comparison(path,ua,ub,season,role,"")
}

pub fn build_scoped_comparison(
    path: &Path,
    ua: &str,
    ub: &str,
    season: Option<&str>,
    role: Option<&str>,
    league: &str,
) -> Option<PlayerComparison> {
    let c = open_conn(path).ok()?;
    let league=if league=="ALL"{""}else{league};
    let current=crate::scouting_season::current(&c);
    let selected_player=|name:&str| {
        crate::db::scoped_summary(&c,name,None,league).or_else(||{
            let mut identity=player_summary(&c,name,None)?;
            // Retain the identity for an empty comparison column. A global
            // role index or attribute must never leak into this league.
            identity.stats.roles.clear();
            identity.stats.attributes.clear();
            Some(identity)
        })
    };
    let a=selected_player(ua)?;
    let b=selected_player(ub)?;
    if a.username.eq_ignore_ascii_case(&b.username) || (a.stats.account.is_some() && a.stats.account==b.stats.account){return None;}
    let ga = games(&c, &a,&current,league).ok()?;
    let gb = games(&c, &b,&current,league).ok()?;
    let mut seasons = ga
        .iter()
        .chain(&gb)
        .map(|g| g.season.clone())
        .chain(std::iter::once(current.clone()))
        .chain(season.filter(|s|s.strip_prefix('S').and_then(|v|v.parse::<u32>().ok()).is_some()).map(str::to_owned))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect::<Vec<_>>();
    seasons.sort_by_key(|s| {
        std::cmp::Reverse(s.trim_start_matches('S').parse::<u32>().unwrap_or_default())
    });
    seasons.push("ALL".into());
    let selected = season.or(Some(current.as_str()))
        .and_then(|s| seasons.iter().find(|q| q.eq_ignore_ascii_case(s)))
        .cloned()
        .unwrap_or_else(||current.clone());
    let mut counts = BTreeMap::<String, [i32; 2]>::new();
    for (i, sample) in [&ga, &gb].iter().enumerate() {
        for g in sample
            .iter()
            .filter(|g| selected == "ALL" || g.season == selected)
        {
            counts.entry(g.role.clone()).or_default()[i] += 1;
        }
    }
    let requested=role.map(norm_pos_group).filter(|r|!r.is_empty());
    if let Some(p)=requested{counts.entry(p.to_string()).or_default();}
    let mut options = counts
        .into_iter()
        .map(|(pos, [apps_a, apps_b])| ComparePosOption {
            pos,
            apps_a,
            apps_b,
        })
        .collect::<Vec<_>>();
    options.sort_by_key(|r| std::cmp::Reverse((r.apps_a.min(r.apps_b), r.apps_a + r.apps_b)));
    let chosen = requested
        .and_then(|p| options.iter().find(|q| q.pos == p))
        .or_else(|| options.first())
        .map(|p| p.pos.clone())
        .unwrap_or_else(|| a.primary_pos.clone());
    let x = snapshot(&ga, &a, &chosen, &selected);
    let y = snapshot(&gb, &b, &chosen, &selected);
    let season_ratings = seasons
        .iter()
        .filter(|s| *s != "ALL")
        .filter_map(|s| {
            let l = snapshot(&ga, &a, &chosen, s);
            let r = snapshot(&gb, &b, &chosen, s);
            (l.has_data || r.has_data).then_some(SeasonRatingPair {
                season: s.clone(),
                idx_a: (l.vpg_index > 0.).then_some(l.vpg_index),
                idx_b: (r.vpg_index > 0.).then_some(r.vpg_index),
                apps_a: l.apps,
                apps_b: r.apps,
            })
        })
        .collect();
    let (spider_a, spider_b) =
        if selected==current && x.linked && y.linked && x.apps >= MIN_REPORTS && y.apps >= MIN_REPORTS {
            let (first, second) = (a.stats.account?, b.stats.account?);
            let group = Reference::load(&c, &chosen, &[first, second], &selected,league).ok()?;
            match (group.targets.get(&first), group.targets.get(&second)) {
                (Some(l), Some(r)) if first != second => {
                    (group.ranks(l, Some(r)), group.ranks(r, Some(l)))
                }
                _ => Default::default(),
            }
        } else {
            Default::default()
        };
    let mut rows = compare_rows(&x, &y, &chosen);
    if selected!="ALL" {
        let evidence=crate::scouting_videos::catalog(path);
        rows.extend(evidence.comparison(a.stats.account,b.stats.account,&chosen,&selected,league));
    }
    let attributes=if selected==current{role_attributes(&c,&a,&b,&chosen,league)}else{Vec::new()};
    Some(PlayerComparison {
        summary_a: a,
        summary_b: b,
        selected_pos: chosen,
        selected_season: selected,
        pos_options: options,
        available_seasons: seasons,
        snap_a: x,
        snap_b: y,
        season_ratings,
        spider_a,
        spider_b,
        rows,attributes,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn scouting_field_coverage_is_independent_of_grades() {
        let mut d = Distribution::default();
        for i in 0..5 {
            let mut line = [None; 8];
            line[0] = Some(7.);
            line[1] = Some(if i == 4 { 6. } else { 5. });
            line[2] = (i < 4).then_some(0.);
            d.add(line);
        }
        assert_eq!(&d.rates()[..3], &[Some(7.), Some(5.2), None]);
        let mut first = SeasonPosSnapshot {
            apps: 5,
            has_data: true,
            ..Default::default()
        };
        first.values[2] = Some(0.);
        first.valid[2] = 4;
        let rows = compare_rows(&first, &SeasonPosSnapshot::default(), "CM");
        assert!(rows
            .iter()
            .any(|r| r.label == "TACKLES / G" && r.val_a == "0.00 (n=4)" && r.val_b == ""));
    }

    #[test]
    fn unavailable_or_constant_axes_are_absent() {
        assert_eq!(midrank(&[], 0.), None);
        assert_eq!(midrank(&[0.; 100], 0.), None);
        assert_eq!(midrank(&[0., 1.], 0.), None);
        assert_eq!(
            midrank(&[0., 0., 1., 1., 1., 1., 1., 1., 2., 2.], 1.),
            Some(50)
        );
    }
    #[test]
    fn no_win_from_missing_or_volume() {
        let mut a = SeasonPosSnapshot {
            apps: 3,
            vpg_index: 51.,
            linked: true,
            has_data: true,
            ..Default::default()
        };
        a.values[2] = Some(3.);
        let mut b = SeasonPosSnapshot {
            apps: 4,
            linked: true,
            has_data: true,
            ..Default::default()
        };
        b.values[2] = Some(1.);
        assert!(compare_rows(&a, &b, "CB").iter().all(|r| r.winner == 0));
    }
}
