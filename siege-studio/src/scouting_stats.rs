//! Source-scoped role samples shared by the search index and player cards.
//! An appearance belongs to one participant ID. Alias collisions stay in
//! ID-based history and cannot contaminate the name-based ratings cache.
use crate::db::norm_pos_group;
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

pub const QUERY: &str = include_str!("../../siege_ai_v2/scouting_sample.sql");

// Decimal inputs such as 7.1 can sum just below a half-step in binary.
// Remove accumulation noise at the display boundary only. Rankings and
// comparisons still use unrounded totals and report counts.
pub fn display_round(value: f64, scale: f64) -> f64 {
    let scaled = value * scale;
    let half = (scaled * 2.).round() / 2.;
    let clean = if (scaled - half).abs() < 1e-9 { half } else { scaled };
    clean.round() / scale
}

/// Eight prior appearances minimized rolling grade error on the development
/// dates. The display scale is a convention, not a probability or a VOD mark.
pub fn pos_rating_sd(role: &str) -> f64 {
    match role {
        "GK" => 0.29,
        "WM" | "W" => 0.30,
        "CB" => 0.32,
        "CAM" | "FW" => 0.35,
        "FB" | "WB" => 0.36,
        "ST" => 0.37,
        "CDM" => 0.38,
        "CM" => 0.42,
        _ => 0.36,
    }
}

/// Unified 3-pillar adaptive role rating (Match Rating + Match Reports + VOD Telemetry).
pub fn blend_role_rating(
    z_grade: f64,
    z_report: f64,
    z_vod: f64,
    vod_matches: i32,
    total_n: f64,
    cons: i32,
) -> f64 {
    let (wg, wr, wv) = if vod_matches >= 6 {
        (0.30, 0.30, 0.40)
    } else if vod_matches >= 3 {
        (0.35, 0.35, 0.30)
    } else if vod_matches >= 1 {
        (0.40, 0.45, 0.15)
    } else {
        (0.45, 0.55, 0.0)
    };
    let cons_bonus = if total_n >= 10.0 && cons > 0 {
        ((f64::from(cons) - 10.0) / 5.0).clamp(-0.35, 0.35) * 0.25
    } else {
        0.0
    };
    let combined_z = wg * z_grade + wr * z_report + wv * z_vod + cons_bonus;
    display_round((64.0 + 16.5 * combined_z * total_n / (total_n + 5.0)).clamp(15.0, 99.0), 10.0)
}

pub fn role_index(lift: f64, n: i32) -> f64 {
    let n = f64::from(n.max(0));
    display_round((60. + 35. * lift * n / (n + 8.)).clamp(15., 99.), 10.)
}

pub fn consistency(values: impl Iterator<Item = f64>) -> i32 {
    // Ratings below 5.0 in FC 27 Clubs are disconnects/quits, not real played matches.
    let grades: Vec<f64> = values.filter(|v| v.is_finite() && *v >= 5.0).collect();
    let n = grades.len();
    if n < 4 {
        return 0;
    }
    let mean = grades.iter().sum::<f64>() / n as f64;
    // Downside-weighted semi-deviation: penalizes real dips below the player's level
    // without punishing elite 9.0-10.0 performances as "inconsistent".
    let sq: f64 = grades
        .iter()
        .map(|&v| {
            let d = if v < mean { (mean - v).min(2.0) } else { (v - mean) * 0.25 };
            d * d
        })
        .sum();
    let down_spread = (sq / (n as f64 - 1.0)).max(0.0).sqrt();
    (20.0 / (1.0 + 1.35 * down_spread * down_spread))
        .round()
        .clamp(1.0, 20.0) as i32
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct RoleLine {
    pub paired_saves: i32,
    pub faced: i32,
    pub keeper_games: i32,
    pub prior_pct: f64,
    pub paired_goals: i32,
    pub paired_shots: i32,
    pub shot_games: i32,
    pub role: String,
    pub group: String,
    pub apps: i32,
    pub populated: i32,
    pub matches: i32,
    pub avg: f64,
    pub passes: f64,
    pub tackles: f64,
    pub goals: f64,
    pub assists: f64,
    pub shots: f64,
    pub saves: f64,
    pub clean: f64,
    pub peers: i32,
    pub peer_grade: f64,
    #[serde(default)]
    pub stat_lift: f64,
    #[serde(default)]
    pub vod_lift: f64,
    #[serde(default)]
    pub vod_matches: i32,
    pub consistency: i32,
    pub totals: [i32; 7],
    pub valid: [i32; 7],
    pub sides: [i32; 2],
    pub cards: i32,
    pub peer_passes: f64,
    pub peer_tackles: f64,
    pub peer_shots: f64,
    pub peer_goals: f64,
    pub peer_assists: f64,
    pub peer_saves: f64,
    pub relative: f64,
    pub index: f64,
}

#[derive(Default)]
struct Totals {
    listed: i32,
    latest: usize,
    paired_saves: i32,
    faced: i32,
    keeper_games: i32,
    paired_goals: i32,
    paired_shots: i32,
    shot_games: i32,
    n: i32,
    populated: i32,
    values: [f64; 8],
    valid: [i32; 8],
    group: String,
    grades: Vec<f64>,
    sides: [i32; 2],
    cards: i32,
}

impl Totals {
    fn keeper(&mut self, saves: Option<f64>, conceded: Option<i32>) {
        if let (Some(s), Some(ga)) = (saves, conceded.filter(|n| (0..=24).contains(n))) {
            self.paired_saves += s as i32;
            self.faced += s as i32 + ga;
            self.keeper_games += 1;
        }
    }

    fn add(&mut self, values: &[Option<f64>; 8], group: &str) {
        if let (Some(shots), Some(goals)) = (values[3], values[4]) {
            if goals <= shots {
                self.paired_goals += goals as i32;
                self.paired_shots += shots as i32;
                self.shot_games += 1;
            }
        }
        self.n += 1;
        if values[1..7].iter().any(Option::is_some) {
            self.populated += 1;
        }
        if self.group.is_empty() {
            self.group = group.to_string();
        }
        if let Some(q) = values[0] {
            self.grades.push(q);
        }
        for (i, &v) in values.iter().enumerate() {
            if let Some(q) = v.filter(|n| n.is_finite() && *n >= 0.) {
                self.values[i] += q;
                self.valid[i] += 1;
            }
        }
    }

    fn mean(&self, i: usize) -> f64 {
        self.values[i] / self.valid[i].max(1) as f64
    }

    fn line(&self, role: &str, totals: &Self, matches: i32) -> RoleLine {
        let peers = totals.n - self.n;
        let peer =
            |i: usize| (totals.values[i] - self.values[i]) / (totals.valid[i] - self.valid[i]).max(1) as f64;
        let round = |x: f64| display_round(x, 100.);
        // Position-calibrated z-score rating model:
        // 50% match-rating z-score (normalized by each position's empirical EA rating spread)
        // + 50% position-weighted individual stat z-score (including Shot Conversion % for ST/FW
        //   and Save % for GK, without penalizing individual CDMs for team clean sheets)
        // + modest consistency bonus for proven (>=10 app) reliable performers.
        let relative = if peers >= 20 { self.mean(0) - peer(0) } else { 0. };
        let cons = consistency(self.grades.iter().copied());
        let (stat_lift, index) = if peers >= 20 {
            let pos_sd = pos_rating_sd(role);
            let z_grade = (relative / pos_sd).clamp(-2.5, 3.0);
            let ratio = |idx: usize, cv: f64, eps: f64| -> Option<f64> {
                if self.valid[idx] < 4 {
                    return None;
                }
                let p = peer(idx);
                if p <= eps * 0.25 {
                    return None;
                }
                let sd = (p * cv).max(eps * cv);
                let raw = ((self.mean(idx) - p) / sd).clamp(-2.5, 2.5);
                let wt = self.valid[idx] as f64 / (self.valid[idx] as f64 + 5.0);
                Some(raw * wt)
            };
            let conv_lift = if self.paired_shots >= 8 {
                let conv = f64::from(self.paired_goals) / f64::from(self.paired_shots);
                let wt = f64::from(self.paired_shots) / (f64::from(self.paired_shots) + 10.0);
                Some(((conv - 0.25) / 0.13).clamp(-2.5, 2.5) * wt)
            } else {
                None
            };
            let save_lift = if self.faced >= 12 {
                let sp = f64::from(self.paired_saves) / f64::from(self.faced);
                let wt = f64::from(self.faced) / (f64::from(self.faced) + 15.0);
                Some(((sp - 0.68) / 0.10).clamp(-2.5, 2.5) * wt)
            } else {
                None
            };
            let cs_lift = if self.valid[7] >= 4 {
                let wt = self.valid[7] as f64 / (self.valid[7] as f64 + 5.0);
                Some(((self.mean(7) - 0.32) / 0.16).clamp(-2.5, 2.5) * wt)
            } else {
                None
            };
            let mut acc = 0.0;
            let mut wsum = 0.0;
            let mut push = |val: Option<f64>, w: f64| {
                if let Some(v) = val {
                    acc += v * w;
                    wsum += w;
                }
            };
            match role {
                "CDM" => {
                    push(ratio(2, 0.35, 0.8), 0.52);
                    push(ratio(1, 0.25, 4.0), 0.48);
                }
                "CB" => {
                    push(ratio(2, 0.35, 0.8), 0.50);
                    push(ratio(1, 0.25, 4.0), 0.30);
                    push(cs_lift, 0.20);
                }
                "FB" | "WB" => {
                    push(ratio(2, 0.35, 0.8), 0.35);
                    push(ratio(1, 0.25, 4.0), 0.35);
                    push(ratio(5, 0.70, 0.15), 0.20);
                    push(cs_lift, 0.10);
                }
                "CM" => {
                    push(ratio(1, 0.25, 4.0), 0.35);
                    push(ratio(2, 0.35, 0.8), 0.25);
                    push(ratio(5, 0.70, 0.20), 0.25);
                    push(ratio(4, 0.70, 0.20), 0.15);
                }
                "CAM" => {
                    push(ratio(5, 0.70, 0.20), 0.40);
                    push(ratio(1, 0.25, 4.0), 0.30);
                    push(ratio(4, 0.70, 0.20), 0.30);
                }
                "WM" | "W" => {
                    push(ratio(5, 0.70, 0.20), 0.35);
                    push(ratio(4, 0.70, 0.20), 0.30);
                    push(ratio(1, 0.25, 4.0), 0.20);
                    push(ratio(2, 0.35, 0.8), 0.15);
                }
                "ST" | "FW" => {
                    push(ratio(4, 0.70, 0.25), 0.40);
                    push(conv_lift, 0.25);
                    push(ratio(5, 0.70, 0.20), 0.20);
                    push(ratio(1, 0.25, 4.0), 0.15);
                }
                "GK" => {
                    push(save_lift, 0.50);
                    push(ratio(6, 0.40, 1.0), 0.25);
                    push(cs_lift, 0.20);
                    push(ratio(1, 0.25, 3.0), 0.05);
                }
                _ => {
                    push(ratio(1, 0.25, 4.0), 0.35);
                    push(ratio(2, 0.35, 0.8), 0.25);
                    push(ratio(4, 0.70, 0.20), 0.20);
                    push(ratio(5, 0.70, 0.20), 0.20);
                }
            }
            let z_stat = if wsum > 0.0 { (acc / wsum) * 1.25 } else { 0.0 };
            let n = f64::from(self.n.max(0));
            let idx = blend_role_rating(z_grade, z_stat, 0.0, 0, n, cons);
            (z_stat, idx)
        } else {
            (0.0, 0.0)
        };
        RoleLine {
            prior_pct: 0.,
            paired_saves: self.paired_saves,
            faced: self.faced,
            keeper_games: self.keeper_games,
            paired_goals: self.paired_goals,
            paired_shots: self.paired_shots,
            shot_games: self.shot_games,
            role: role.to_owned(),
            group: self.group.clone(),
            apps: self.n,
            populated: self.populated,
            matches,
            avg: round(self.mean(0)),
            passes: round(self.mean(1)),
            tackles: round(self.mean(2)),
            shots: round(self.mean(3)),
            goals: round(self.mean(4)),
            assists: round(self.mean(5)),
            saves: round(self.mean(6)),
            clean: round(self.mean(7)),
            peers,
            peer_passes: round(peer(1)),
            peer_tackles: round(peer(2)),
            peer_shots: round(peer(3)),
            peer_goals: round(peer(4)),
            peer_assists: round(peer(5)),
            peer_saves: round(peer(6)),
            valid: std::array::from_fn(|i| self.valid[i + 1]),
            cards: self.cards,
            sides: self.sides,
            totals: std::array::from_fn(|i| self.values[i + 1].round() as i32),
            consistency: cons,
            peer_grade: peer(0),
            stat_lift: round(stat_lift),
            vod_lift: 0.0,
            vod_matches: 0,
            relative: round(relative),
            index,
        }
    }
}

pub struct Appearance {
    pub uid: i64,
    pub username: String,
    pub team: String,
    pub slug: String,
    pub league: String,
    pub season: String,
    pub group: String,
    pub values: [Option<f64>; 8],
    pub cards: i32,
    pub team_delta: Option<f64>,
}

#[derive(Default)]
pub struct Ledger {
    pub season: String,
    pub previous: Vec<(i64, String, String, String, f64)>,
    pub provenance: Vec<(i64, i64, String, String)>,
    pub games: Vec<Appearance>,
    pub profiles: HashMap<i64, Vec<RoleLine>>,
    pub leagues: HashMap<String, HashMap<i64, Vec<RoleLine>>>,
    pub ids: HashMap<String, i64>,
    pub conflict: BTreeMap<i64, String>,
    pub ambiguous: HashSet<String>,
    pub with_records: HashSet<String>,
    pub latest: HashMap<i64, String>,
    pub unavailable: HashMap<i64, i32>,
}

pub fn position(s: &str) -> &str {
    let group = crate::db::norm_pos_group(s);
    if group.is_empty() {
        s
    } else {
        group
    }
}

fn normalize(x: &str) -> String {
    x.trim().to_lowercase()
}

pub fn sanitize(kind: &str, values: &mut [Option<f64>; 8]) {
    // A completely empty action line is ambiguous in VPG. Keep the grade
    // and team outcome. Preserve genuine zero counts in populated lines.
    for (i, max) in [10., 125., 50., 45., 24., 24., 50., 1.].into_iter().enumerate() {
        if (kind == "GK" && (2..=5).contains(&i))
            || (kind != "GK" && i == 6)
            || values[i].is_some_and(|x| !x.is_finite() || x < 0. || x > max || (i > 0 && x.fract() != 0.))
        {
            values[i] = None;
        }
    }
    // Test after removing unsupported fields, including outfield saves.
    if values[1..7].iter().all(|v| v.is_none_or(|x| x == 0.)) {
        values[1..7].fill(None);
    }
}

fn ungraded(role: &str, n: i32) -> RoleLine {
    RoleLine { role: role.to_owned(), group: norm_pos_group(role).into(), matches: n, ..Default::default() }
}

/// Prior-season browsing uses the same sanitised action denominators and
/// paired shots as the active ledger, without fitting a new comparison group.
pub fn historical_line(role:&str,rows:impl Iterator<Item=([Option<f64>;8],Option<i32>)>)->RoleLine {
    let mut total=Totals::default();
    for (values,conceded) in rows {
        total.listed+=1;
        if values[0].is_none(){continue;}
        total.add(&values,role);
        total.keeper(values[6],conceded);
    }
    if total.n==0{ungraded(role,total.listed)}else{total.line(role,&total,total.listed)}
}

fn order_roles(lines: &mut [RoleLine], last: impl Fn(&str) -> usize) {
    // Break ties using the most recently played position, even on an
    // ungraded sheet. The same rule is used inside each league.
    lines.sort_by(|x, y| {
        y.matches
            .cmp(&x.matches)
            .then_with(|| last(&y.role).cmp(&last(&x.role)))
            .then_with(|| x.role.cmp(&y.role))
    });
}

impl Ledger {
    // Independent of the fixture sample query. Read the alias collisions from
    // the same guarded generation while the writer prepares its changed set.
    pub fn identities(c: &Connection) -> rusqlite::Result<Self> {
        let mut out = Self { season: crate::scouting_season::current(c), ..Default::default() };
        let aliases = if crate::identity::installed(c) {
            " UNION SELECT handle,vpg_user_id FROM studio_aliases WHERE vpg_user_id>0"
        } else {
            ""
        };
        let mut stmt = c.prepare(&format!(
            "SELECT username,vpg_user_id FROM player_matches WHERE vpg_user_id>0
                UNION SELECT username,vpg_user_id FROM player_meta WHERE vpg_user_id>0 {aliases}"
        ))?;
        let mut aliases = stmt.query([])?;
        while let Some(row) = aliases.next()? {
            let Some(name) = row.get::<_, Option<String>>(0)? else {
                continue;
            };
            let k = normalize(&name);
            let id = row.get::<_, i64>(1)?;
            if out.ids.insert(k.clone(), id).is_some_and(|other| other != id) {
                out.ambiguous.insert(k);
            }
        }
        out.ids.retain(|name, _| !out.ambiguous.contains(name));
        Ok(out)
    }

    pub fn load(c: &Connection, mut out: Self) -> rusqlite::Result<(Self, crate::scouting_season::SeasonEntries)> {
        if out.season != crate::scouting_season::current(c) {
            return Err(rusqlite::Error::InvalidQuery);
        }
        let mut team: HashMap<(i64, String), (f64, u32)> = HashMap::new();
        let mut full: HashMap<&'static str, Totals> = HashMap::new();
        let mut active: HashMap<(i64, &'static str), Totals> = HashMap::new();
        let mut league_total: HashMap<(String, &'static str), Totals> = HashMap::new();
        let mut league_active: HashMap<(String, i64, &'static str), Totals> = HashMap::new();
        let mut entries = crate::scouting_season::SeasonEntries::default();
        let mut sequence = 0;
        let mut linked = HashSet::new();
        let mut pending = Vec::new();
        let mut stmt = c.prepare(
            "SELECT uid,match_id,username,position,evidence,season,lineup_linked,league_slug,
           match_rating,passes_made,tackles_made,shots,goals,assists,saves,clean_sheet,
           keeper_goals,red_card,club,team_slug FROM temp.rating_samples ORDER BY played,match_id,uid",
        )?;
        let mut records = stmt.query([])?;
        while let Some(row) = records.next()? {
            let uid: i64 = row.get(0)?;
            let mid: i64 = row.get(1)?;
            let role = row.get_ref(3)?.as_str_or_null()?.unwrap_or_default();
            let kind = norm_pos_group(role);
            let source = row.get_ref(4)?.as_str()?;
            let season = row.get_ref(5)?.as_str_or_null()?.unwrap_or_default();
            if season != out.season {
                if source == "observed" && row.get::<_, bool>(6)? {
                    out.previous.push((uid, position(role).into(), season.into(), row.get(7)?, row.get(8)?));
                }
                continue;
            }
            linked.insert(uid);
            if !row.get::<_, bool>(6)? {
                out.conflict.insert(mid, source.into());
                continue;
            }
            let name = row.get_ref(2)?.as_str_or_null()?.unwrap_or_default();
            if out.ids.get(&normalize(name)) == Some(&uid) && out.latest.get(&uid).is_none_or(|n| n != name) {
                out.latest.insert(uid, name.into());
            }
            if source == "lineup conflict" {
                out.conflict.insert(mid, source.into());
                *out.unavailable.entry(uid).or_default() += 1;
                continue;
            }
            let league = row.get_ref(7)?.as_str_or_null()?.unwrap_or_default();
            let club = row.get_ref(18)?.as_str_or_null()?.unwrap_or_default();
            let slug = row.get_ref(19)?.as_str_or_null()?.unwrap_or_default();
            let mut values = [None; 8];
            let graded = source == "observed";
            if graded {
                for (i, value) in values.iter_mut().enumerate() {
                    *value = row.get(8 + i)?;
                }
                sanitize(kind, &mut values);
            }
            entries.record(uid, club, slug, league, kind, graded.then_some(&values));
            if kind.is_empty() {
                if source.ends_with("conflict") {
                    out.conflict.insert(mid, source.into());
                }
                *out.unavailable.entry(uid).or_default() += 1;
                continue;
            }
            sequence += 1;
            let sample = active.entry((uid, kind)).or_default();
            let local = league_active.entry((league.into(), uid, kind)).or_default();
            for aggregate in [&mut *sample, &mut *local] {
                aggregate.listed += 1;
                aggregate.latest = sequence;
            }
            if !graded {
                if source.ends_with("conflict") {
                    out.conflict.insert(mid, source.into());
                }
                *out.unavailable.entry(uid).or_default() += 1;
                continue;
            }
            out.provenance.push((mid, uid, name.into(), kind.into()));
            let conceded = row.get::<_, Option<i32>>(16)?;
            let cards = row.get::<_, Option<i32>>(17)?.unwrap_or_default();
            for aggregate in [sample, local] {
                aggregate.add(&values, kind);
                aggregate.keeper(values[6], conceded);
                aggregate.cards += cards;
                match role {
                    "LM" | "LB" | "LW" | "LWB" | "LF" => aggregate.sides[0] += 1,
                    "RM" | "RB" | "RW" | "RWB" | "RF" => aggregate.sides[1] += 1,
                    _ => (),
                }
            }
            league_total.entry((league.into(), kind)).or_default().add(&values, kind);
            full.entry(kind).or_default().add(&values, kind);
            let others = team.entry((mid, club.into())).or_default();
            others.0 += values[0].unwrap();
            others.1 += 1;
            pending.push((
                mid,
                Appearance {
                    uid,
                    username: String::new(),
                    team: club.into(),
                    slug: slug.into(),
                    league: league.into(),
                    season: season.into(),
                    group: kind.into(),
                    values,
                    cards,
                    team_delta: None,
                },
            ));
        }
        for (uk, id) in &out.ids {
            if linked.contains(id) {
                out.with_records.insert(uk.clone());
            }
        }
        // Listed games determine position. Only reported grades inform the index.
        for (&(uid, role), t) in &active {
            let line = if t.n > 0 { t.line(role, &full[role], t.listed) } else { ungraded(role, t.listed) };
            out.profiles.entry(uid).or_default().push(line);
        }
        apply_vod_telemetry(c, &out.season, &mut out.profiles);
        let pref_pos = load_preferred_positions(c);
        for (&uid, lines) in &mut out.profiles {
            order_roles(lines, |role| active[&(uid, norm_pos_group(role))].latest);
            apply_preferred_pos(lines, pref_pos.get(&uid).map(String::as_str));
        }
        for ((league, uid, role), t) in &league_active {
            let line = if t.n > 0 {
                t.line(role, &league_total[&(league.clone(), *role)], t.listed)
            } else {
                ungraded(role, t.listed)
            };
            out.leagues.entry(league.clone()).or_default().entry(*uid).or_default().push(line);
        }
        for (league, groups) in &mut out.leagues {
            for (&uid, lines) in groups {
                order_roles(lines, |role| league_active[&(league.clone(), uid, norm_pos_group(role))].latest);
                apply_preferred_pos(lines, pref_pos.get(&uid).map(String::as_str));
            }
        }
        for (mid, mut row) in pending.into_iter().rev() {
            let Some(handle) = out.latest.get(&row.uid) else {
                continue;
            };
            row.username = handle.clone();
            let (total, n) = team[&(mid, row.team.clone())];
            if n >= 6 {
                let mark = row.values[0].unwrap();
                row.team_delta = Some(mark - (total - mark) / (n - 1) as f64);
            }
            out.games.push(row);
        }
        Ok((out, entries))
    }
}

/// Load each player's VPG profile selected position (`player_meta.preferred_pos`), normalized to role code.
fn load_preferred_positions(c: &Connection) -> HashMap<i64, String> {
    let mut out = HashMap::new();
    let Ok(mut st) = c.prepare(
        "SELECT vpg_user_id, preferred_pos FROM player_meta WHERE vpg_user_id > 0 AND COALESCE(preferred_pos,'') != ''",
    ) else {
        return out;
    };
    let Ok(rows) = st.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?))) else {
        return out;
    };
    for (uid, raw) in rows.flatten() {
        let norm = position(&raw);
        if !norm.is_empty() {
            out.insert(uid, norm.to_owned());
        }
    }
    out
}

/// If a player has played their VPG selected position in >=10% of their games that season,
/// make it their primary position (`roles[0]`).
fn apply_preferred_pos(lines: &mut Vec<RoleLine>, pref: Option<&str>) {
    let Some(target) = pref else {
        return;
    };
    let total: i32 = lines.iter().map(|r| r.matches.max(r.apps)).sum();
    if total <= 0 {
        return;
    }
    if let Some(idx) = lines.iter().position(|r| r.role == target) {
        let played = lines[idx].matches.max(lines[idx].apps);
        if played * 10 >= total && idx > 0 {
            let item = lines.remove(idx);
            lines.insert(0, item);
        }
    }
}

/// Enrich each player's RoleLine with position-weighted VOD Telemetry z-score (`vod_lift`)
/// from `video_metric_values` and recompute their 3-pillar adaptive Role Rating.
fn apply_vod_telemetry(c: &Connection, season: &str, profiles: &mut HashMap<i64, Vec<RoleLine>>) {
    let has_table: bool = c
        .query_row(
            "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_metric_values')",
            [],
            |r| r.get(0),
        )
        .unwrap_or(false);
    if !has_table || season.is_empty() {
        return;
    }
    let Ok(mut st) = c.prepare(
        "SELECT vpg_user_id, role_code, metric, value, matches
         FROM video_metric_values
         WHERE season = ?1 AND league_slug = '' AND value IS NOT NULL AND matches > 0",
    ) else {
        return;
    };
    let mut player_vals: HashMap<(i64, String), (i32, HashMap<String, f64>)> = HashMap::new();
    let mut cohorts: HashMap<(String, String), Vec<f64>> = HashMap::new();
    if let Ok(rows) = st.query_map([season], |r| {
        Ok((
            r.get::<_, i64>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, f64>(3)?,
            r.get::<_, i32>(4)?,
        ))
    }) {
        for (uid, role_code, metric, val, matches) in rows.flatten() {
            if !val.is_finite() || matches <= 0 {
                continue;
            }
            let rate = if metric.ends_with("_pct") || metric == "xt" || metric == "xt_created" || metric == "xt_conceded" {
                val
            } else {
                val / f64::from(matches)
            };
            let entry = player_vals.entry((uid, role_code.clone())).or_insert_with(|| (0, HashMap::new()));
            if matches > entry.0 {
                entry.0 = matches;
            }
            entry.1.insert(metric.clone(), rate);
            cohorts.entry((role_code, metric)).or_default().push(rate);
        }
    }
    if player_vals.is_empty() {
        return;
    }
    // Precompute (mean, sd) for each (role_code, metric) cohort
    let mut stats: HashMap<(String, String), (f64, f64)> = HashMap::new();
    for (k, vals) in &cohorts {
        if vals.len() < 3 {
            continue;
        }
        let n = vals.len() as f64;
        let mean = vals.iter().sum::<f64>() / n;
        let var = vals.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / (n - 1.0).max(1.0);
        let sd = var.sqrt().max(if k.1.ends_with("_pct") { 8.0 } else { 0.35 });
        stats.insert(k.clone(), (mean, sd));
    }

    let vod_weights = |role: &str| -> &'static [(&'static str, f64)] {
        match role {
            "CDM" => &[
                ("won", 0.22), ("interceptions", 0.18), ("lines", 0.15), ("pressure_pct", 0.15),
                ("passing_pct", 0.12), ("progressive", 0.10), ("lost", -0.08),
            ],
            "CB" => &[
                ("interceptions", 0.22), ("clearances", 0.18), ("duels_pct", 0.18), ("won", 0.15),
                ("passing_pct", 0.12), ("pressure_pct", 0.10), ("lost", -0.05),
            ],
            "FB" | "WB" => &[
                ("wide_pct", 0.20), ("won", 0.18), ("progressive", 0.15), ("carry", 0.15),
                ("cutbacks", 0.06), ("key", 0.06), ("passing_pct", 0.12), ("lost", -0.08),
            ],
            "CM" => &[
                ("progressive", 0.20), ("pressure_pct", 0.18), ("lines", 0.15), ("won", 0.15),
                ("carry", 0.12), ("passing_pct", 0.12), ("lost", -0.08),
            ],
            "CAM" => &[
                ("key", 0.12), ("xa", 0.10), ("lines", 0.20), ("progressive", 0.18),
                ("box", 0.15), ("pressure_pct", 0.12), ("takeon", 0.08), ("lost", -0.05),
            ],
            "WM" | "W" => &[
                ("runs", 0.20), ("carry", 0.18), ("box", 0.15), ("cutbacks", 0.08),
                ("key", 0.07), ("takeon", 0.12), ("won", 0.12), ("lost", -0.08),
            ],
            "ST" | "FW" => &[
                ("box", 0.22), ("runs", 0.20), ("xg", 0.10), ("conversion_pct", 0.08),
                ("receptions", 0.15), ("takeon", 0.12), ("passing_pct", 0.08), ("lost", -0.05),
            ],
            "GK" => &[
                ("save_pct", 0.35), ("claims", 0.25), ("outlets_pct", 0.25), ("outlets", 0.15),
            ],
            _ => &[
                ("progressive", 0.20), ("won", 0.20), ("passing_pct", 0.20),
                ("pressure_pct", 0.20), ("carry", 0.12), ("lost", -0.08),
            ],
        }
    };

    for (&uid, lines) in profiles.iter_mut() {
        for line in lines.iter_mut() {
            let Some((v_matches, metrics)) = player_vals
                .get(&(uid, line.role.clone()))
                .or_else(|| player_vals.get(&(uid, "ALL".to_string())))
            else {
                continue;
            };
            if *v_matches <= 0 {
                continue;
            }
            let mut acc = 0.0;
            let mut wsum = 0.0;
            for &(mkey, w) in vod_weights(&line.role) {
                let Some(&val) = metrics.get(mkey) else { continue; };
                let Some(&(mean, sd)) = stats
                    .get(&(line.role.clone(), mkey.to_string()))
                    .or_else(|| stats.get(&("ALL".to_string(), mkey.to_string())))
                else {
                    continue;
                };
                let z = ((val - mean) / sd).clamp(-2.0, 2.5);
                acc += z * w;
                wsum += w.abs();
            }
            if wsum > 0.0 && line.peers >= 20 && line.apps > 0 {
                let sample_wt = f64::from(*v_matches) / (f64::from(*v_matches) + 2.0);
                let z_vod = (acc / wsum) * 1.45 * sample_wt;
                line.vod_lift = display_round(z_vod, 100.0);
                line.vod_matches = *v_matches;
                let z_grade = ((line.avg - line.peer_grade) / pos_rating_sd(&line.role)).clamp(-2.5, 3.0);
                line.index = blend_role_rating(
                    z_grade,
                    line.stat_lift,
                    line.vod_lift,
                    line.vod_matches,
                    f64::from(line.apps),
                    line.consistency,
                );
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;
    use std::time::Instant;

    #[test]
    fn scouting_decimal_precision_survives_accumulation() {
        assert_eq!(display_round(7.325 - 1e-14, 100.), 7.33);
        assert_eq!(display_round(7.325 - 1e-8, 100.), 7.32);
        assert_eq!(display_round(-0.355 + 1e-14, 100.), -0.36);
        assert_eq!(role_index(1.85 / 17.5 - 1e-14, 8), 61.9);
    }

    #[test]
    fn main_position_counts_appearances_and_uses_latest_for_ties() {
        let mut lines = [RoleLine { apps: 3, ..ungraded("ST", 3) }, ungraded("CDM", 5), ungraded("CB", 5)];
        order_roles(&mut lines, |r| if r == "CDM" { 5 } else { 1 });
        assert_eq!(lines[0].role, "CDM");
        assert_eq!(lines[0].index, 0.);
        assert_eq!(lines[0].apps, 0);
        assert_eq!(lines[2].role, "ST");
    }

    #[test]
    fn grade_only_is_not_a_zero_activity_match() {
        let mut values = [Some(0.); 8];
        values[0] = Some(7.2);
        sanitize("WM", &mut values);
        assert_eq!(values[0], Some(7.2));
        assert!(values[1..7].iter().all(Option::is_none));
        let mut sample = Totals::default();
        sample.add(&values, "WM");
        let role = sample.line("WM", &sample, 1);
        let view = crate::scouting_attributes::Model::default().profile(
            "WM",
            Some(&role),
            &Default::default(),
            false,
        );
        assert!(view.attributes.is_empty() && view.pros.is_empty() && view.cons.is_empty());
        let mut other = [Some(0.); 8];
        other[0] = Some(7.8);
        other[1] = Some(14.);
        sanitize("WM", &mut other);
        sample.add(&other, "WM");
        let r = sample.line("WM", &sample, 2);
        assert_eq!((r.apps, r.avg, r.passes, r.valid[0], r.valid[1], r.tackles), (2, 7.5, 14., 1, 1, 0.));
    }

    #[test]
    fn roles_and_aliases() {
        assert_eq!(position("RM"), "WM");
        assert_eq!(position("RB"), "FB");
        assert_eq!(position("LW"), "W");
        assert_ne!(position("RW"), position("ST"));
        assert_ne!(position("CB"), position("CDM"));
        assert_eq!(normalize(" Alex_89 "), "alex_89");
    }

    #[test]
    fn priors_exclude_self_and_missing() {
        let mut own = Totals::default();
        let mut full = Totals::default();
        let mut a = [Some(0.); 8];
        a[0] = Some(4.);
        a[1] = Some(20.);
        own.add(&a, "CM");
        full.add(&a, "CM");
        a[0] = Some(6.);
        a[1] = None;
        own.add(&a, "CM");
        full.add(&a, "CM");
        a[1] = Some(10.);
        for _ in 0..30 {
            full.add(&a, "CM");
        }
        let s = own.line("CM", &full, 3);
        assert_eq!(s.passes, 20.);
        assert_eq!(s.avg, 5.);
        assert_eq!(s.apps, 2);
        assert_eq!(s.matches, 3);
        assert_eq!(s.peer_passes, 10.);
        assert_eq!(s.peers, 30);
        assert!(s.index < 60.);
        let view =
            crate::scouting_attributes::Model::default().profile("CM", Some(&s), &Default::default(), false);
        assert_eq!(view.level, "Small sample");
    }

    #[test]
    #[ignore = "Uses a disposable local snapshot of the December study"]
    fn rebuild_snapshot() {
        let path = Path::new("validation/recovery-20261214/verified-review/ratings.sqlite");
        assert!(path.exists());
        let start = Instant::now();
        let n = crate::rating::recompute_all_ratings(path).unwrap();
        println!("Indexed {n} names in {:?}", start.elapsed());
        let c = Connection::open(path).unwrap();
        let count: i64 = c.query_row("SELECT count(*) FROM player_ratings", [], |r| r.get(0)).unwrap();
        assert_eq!(n as i64, count);
        for id in [49137, 656386] {
            let result = crate::db::search_players(path, &format!("#{id}"), "ALL", "ALL", "index", false, 1);
            assert_eq!(result.first().unwrap().stats.account, Some(id));
        }
        let (rows, indexed): (i64, i64) = c
            .query_row(
                "SELECT
            (SELECT count(*) FROM studio_appearance_index WHERE basis='linked fixtures'),
            (SELECT sum(total_apps) FROM studio_role_rows)",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .unwrap();
        assert_eq!(rows, indexed);
        let reason: String = c
            .query_row("SELECT reason FROM studio_fixture_health WHERE match_id=1665002", [], |r| r.get(0))
            .unwrap();
        assert_eq!(reason, "score conflict");
        let s = crate::db::get_player_dossier(path, "ttttax").unwrap();
        assert_eq!(s.summary.stats.account, Some(859189));
        assert_eq!(s.summary.stats.basis, "linked fixtures");
        assert!(s.summary.stats.roles.iter().any(|r| r.role == "WM"));
        assert!(s.summary.stats.roles.iter().any(|r| r.role == "CDM"));
        assert!(!s.recent_matches.is_empty());
        let role = crate::db::get_player_dossier_for_pos(path, "ttttax", Some("CDM")).unwrap();
        let (latest, prior) = role.form.unwrap();
        assert!((latest - 7.28).abs() < 1e-8 && (prior - 7.04).abs() < 1e-8);
        assert!(role.percentiles.iter().any(|(name, p)| name == "Passes / g" && *p == 69));
        assert!(role.percentiles.iter().any(|(name, p)| name == "Match grade" && *p == 26));
        let mut threshold = crate::db::ScoutFilter::default();
        threshold.min_apps = 12;
        threshold.min_passes_pg = 9.;
        let uses_field = |f: &crate::db::ScoutFilter| {
            crate::db::search_players_filtered(path, "#859189", "CDM", "ALL", "apps", false, f, 1)
        };
        assert!(uses_field(&threshold).is_empty());
        threshold.min_apps = 11;
        assert_eq!(uses_field(&threshold).len(), 1);
        let a = crate::db::get_player_dossier(path, "SB9").unwrap();
        println!("SB9 {} {} {:?}", a.summary.total_apps, a.summary.stats.passes_pg, a.summary.stats.roles);
        assert_eq!(a.summary.stats.account, Some(377647));
        assert!(!a.summary.playstyle_tag.contains("Swerve"));
        let user = crate::db::search_players(path, "#859189", "ALL", "ALL", "index", false, 1);
        assert_eq!(user.first().unwrap().stats.account, Some(859189));
        let mut f = crate::db::ScoutFilter::default();
        f.min_apps = 6;
        f.min_passes_pg = 9.;
        let filtered = crate::db::search_players_filtered(path, "", "ALL", "ALL", "apps", false, &f, 40);
        assert_eq!(filtered.len(), 40);
        assert!(filtered.iter().all(|p| p.stats.passes_pg >= 9. && p.total_apps >= 6));
        let start = Instant::now();
        for _ in 0..20 {
            let r = crate::db::search_players(path, "", "ALL", "ALL", "index", false, 150);
            assert_eq!(r.len(), 150);
        }
        println!("20 full table searches {:?}", start.elapsed());
        // A leaderboard total or archived aggregate alone cannot give a
        // current role score, even if its appearance count is high.
        let mut legacy = 0;
        for p in &filtered {
            if p.stats.basis == "linked fixtures" {
                continue;
            }
            legacy += 1;
            assert!(crate::squad::compute_player_position_ratings(path, p).is_empty());
            assert_eq!(crate::squad::adapted_rating_for_pos(path, p, "CDM"), (0., 0., 0., "Unrated"));
        }
        assert!(legacy > 0);
        f.linked_only = true;
        let linked = crate::db::search_players_filtered(path, "", "ALL", "ALL", "apps", false, &f, 40);
        assert_eq!(linked.len(), 40);
        let start = Instant::now();
        for p in &linked {
            assert_eq!(p.stats.basis, "linked fixtures");
            assert!(p.stats.passes_pg >= 9. && p.total_apps >= 6);
            assert!(p.stats.roles.iter().map(|r| r.valid[0]).sum::<i32>() >= 6);
            assert!(!crate::squad::compute_player_position_ratings(path, p).is_empty());
        }
        println!("{} position profiles {:?}", linked.len(), start.elapsed());
    }
}
