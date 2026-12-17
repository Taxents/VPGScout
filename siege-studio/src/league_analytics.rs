//! Monte Carlo season odds simulation, Pre-Match Opponent Scout Brief,
//! Automated Talking Points, and Global Ctrl+F Quick-Jump Search.
use crate::db::{open_conn, TableRow};
use rusqlite::params;
use std::collections::HashMap;
use std::path::Path;

#[derive(Clone, Debug, Default)]
pub struct ClubOdds {
    pub title_pct: f64,
    pub top3_pct: f64,
    pub exp_pts: f64,
}

#[derive(Clone, Debug, Default)]
pub struct QuickSearchHit {
    pub kind: String,     // "PLAYER" | "CLUB" | "LEAGUE"
    pub title: String,    // username / team_name / league_name
    pub subtitle: String, // e.g. "CDM · Siege · 76.1 (4.0★)"
    pub key: String,      // username / team_slug / league_slug
    pub extra: String,    // primary_pos for players
}

#[derive(Clone, Debug, Default)]
pub struct FixtureScoutBrief {
    pub title: String,
    pub win_probs: String,
    pub h2h_summary: String,
    pub home_form: String,
    pub away_form: String,
    pub home_danger: String,
    pub away_danger: String,
    pub talking_points: Vec<String>,
}

struct XorShift64(u64);
impl XorShift64 {
    fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }
    fn next_f64(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 / ((1u64 << 53) as f64)
    }
}

/// Compute (p_home, p_draw, p_away) from Elo ratings (home advantage +18 Elo).
pub fn match_probs(elo_home: f64, elo_away: f64) -> (f64, f64, f64) {
    let diff = (elo_home - elo_away) + 18.0;
    let p_draw = (0.24 * (-(diff / 310.0).powi(2)).exp()).clamp(0.10, 0.28);
    let win_share = 1.0 / (1.0 + 10.0_f64.powf(-diff / 400.0));
    let p_home = (1.0 - p_draw) * win_share;
    let p_away = (1.0 - p_draw) * (1.0 - win_share);
    (p_home, p_draw, p_away)
}

/// 3,000-iteration Monte Carlo simulation over remaining scheduled fixtures in `league_slug`.
pub fn simulate_league_odds(db_path: &Path, league_slug: &str, rows: &[TableRow]) -> HashMap<String, ClubOdds> {
    let mut out = HashMap::new();
    if rows.is_empty() || league_slug.is_empty() {
        return out;
    }
    let mut slug_to_idx: HashMap<String, usize> = HashMap::new();
    let mut name_to_idx: HashMap<String, usize> = HashMap::new();
    for (i, r) in rows.iter().enumerate() {
        slug_to_idx.insert(r.team_slug.to_lowercase(), i);
        name_to_idx.insert(r.team_name.to_lowercase(), i);
    }

    let mut remaining: Vec<(usize, usize, f64, f64)> = Vec::new();
    if let Ok(conn) = open_conn(db_path) {
        if let Ok(mut st) = conn.prepare(
            "SELECT f.home_slug, f.away_slug, f.home_team, f.away_team
             FROM fixtures f
             JOIN leagues l ON l.league_slug = f.league_slug AND l.season = f.season
             WHERE f.league_slug = ?1 AND f.status != 'complete' AND f.is_forfeit = 0",
        ) {
            if let Ok(frows) = st.query_map([league_slug], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                ))
            }) {
                for (hs, as_, ht, at) in frows.flatten() {
                    let hi = slug_to_idx.get(&hs.to_lowercase()).or_else(|| name_to_idx.get(&ht.to_lowercase())).copied();
                    let ai = slug_to_idx.get(&as_.to_lowercase()).or_else(|| name_to_idx.get(&at.to_lowercase())).copied();
                    if let (Some(h), Some(a)) = (hi, ai) {
                        if h != a {
                            let (ph, pd, _) = match_probs(rows[h].club_elo, rows[a].club_elo);
                            remaining.push((h, a, ph, ph + pd));
                        }
                    }
                }
            }
        }
    }

    let n = rows.len();
    let iters = 3000usize;
    let mut title_hits = vec![0u32; n];
    let mut top3_hits = vec![0u32; n];
    let mut pts_sum = vec![0.0_f64; n];
    let mut rng = XorShift64(0x51E6_E270_1337_CAFE ^ (n as u64));
    let mut pts = vec![0i32; n];
    let mut order: Vec<usize> = (0..n).collect();

    for _ in 0..iters {
        for i in 0..n {
            pts[i] = rows[i].points;
        }
        for &(h, a, ph, phd) in &remaining {
            let u = rng.next_f64();
            if u < ph {
                pts[h] += 3;
            } else if u < phd {
                pts[h] += 1;
                pts[a] += 1;
            } else {
                pts[a] += 3;
            }
        }
        for i in 0..n {
            pts_sum[i] += f64::from(pts[i]);
        }
        order.sort_by(|&a, &b| {
            pts[b]
                .cmp(&pts[a])
                .then_with(|| rows[b].goal_diff.cmp(&rows[a].goal_diff))
                .then_with(|| rows[b].goals_for.cmp(&rows[a].goals_for))
        });
        if !order.is_empty() {
            title_hits[order[0]] += 1;
        }
        for &idx in order.iter().take(3) {
            top3_hits[idx] += 1;
        }
    }

    let denom = iters as f64;
    for (i, r) in rows.iter().enumerate() {
        out.insert(
            r.team_slug.to_lowercase(),
            ClubOdds {
                title_pct: 100.0 * f64::from(title_hits[i]) / denom,
                top3_pct: 100.0 * f64::from(top3_hits[i]) / denom,
                exp_pts: pts_sum[i] / denom,
            },
        );
    }
    out
}

/// Global Ctrl+F quick-jump search across Players, Clubs, and Leagues.
pub fn quick_search(db_path: &Path, query: &str) -> Vec<QuickSearchHit> {
    let q = query.trim();
    if q.is_empty() {
        return vec![];
    }
    let Ok(conn) = open_conn(db_path) else { return vec![] };
    let like = format!("%{q}%");
    let prefix = format!("{q}%");
    let mut hits = Vec::new();

    // 1. Top 6 matching players
    if let Ok(mut st) = conn.prepare(
        "SELECT username, COALESCE(primary_pos,''), COALESCE(current_club,''), vpg_index, fm_stars
         FROM player_ratings
         WHERE username LIKE ?1 COLLATE NOCASE
         ORDER BY CASE WHEN username LIKE ?2 COLLATE NOCASE THEN 0 ELSE 1 END, vpg_index DESC
         LIMIT 6",
    ) {
        if let Ok(rows) = st.query_map(params![&like, &prefix], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, f64>(3).unwrap_or(0.0),
                r.get::<_, f64>(4).unwrap_or(0.0),
            ))
        }) {
            for (u, pos, club, idx, stars) in rows.flatten() {
                let mut sub = pos.clone();
                if !club.is_empty() {
                    if !sub.is_empty() { sub.push_str(" · "); }
                    sub.push_str(&club);
                }
                if idx > 0.0 {
                    sub.push_str(&format!(" · {idx:.1} ({stars:.1}★)"));
                }
                hits.push(QuickSearchHit {
                    kind: "PLAYER".into(),
                    title: u.clone(),
                    subtitle: sub,
                    key: u,
                    extra: pos,
                });
            }
        }
    }

    // 2. Top 4 matching clubs
    if let Ok(mut st) = conn.prepare(
        "SELECT t.team_name, t.team_slug, l.name, t.position, t.points
         FROM league_tables t
         JOIN leagues l ON l.league_slug = t.league_slug AND l.season = t.season
         WHERE t.team_name LIKE ?1 COLLATE NOCASE
         GROUP BY LOWER(t.team_name)
         ORDER BY CASE WHEN t.team_name LIKE ?2 COLLATE NOCASE THEN 0 ELSE 1 END, t.points DESC
         LIMIT 4",
    ) {
        if let Ok(rows) = st.query_map(params![&like, &prefix], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, i32>(3).unwrap_or(0),
                r.get::<_, i32>(4).unwrap_or(0),
            ))
        }) {
            for (name, slug, lg, pos, pts) in rows.flatten() {
                hits.push(QuickSearchHit {
                    kind: "CLUB".into(),
                    title: name,
                    subtitle: format!("{lg} · #{pos} · {pts} pts"),
                    key: slug,
                    extra: String::new(),
                });
            }
        }
    }

    // 3. Top 3 matching leagues
    if let Ok(mut st) = conn.prepare(
        "SELECT league_slug, name, season FROM leagues
         WHERE name LIKE ?1 COLLATE NOCASE OR league_slug LIKE ?1 COLLATE NOCASE
         ORDER BY tier_rank ASC LIMIT 3",
    ) {
        if let Ok(rows) = st.query_map([&like], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
        }) {
            for (slug, name, season) in rows.flatten() {
                hits.push(QuickSearchHit {
                    kind: "LEAGUE".into(),
                    title: name,
                    subtitle: format!("Competition · {season}"),
                    key: slug,
                    extra: String::new(),
                });
            }
        }
    }

    hits
}

/// Build Pre-Match Opponent Scout Brief & Automated Talking Points for any fixture.
pub fn fixture_scout_brief(db_path: &Path, match_id: i64) -> Option<FixtureScoutBrief> {
    let conn = open_conn(db_path).ok()?;
    let (h_team, h_slug, a_team, a_slug, l_slug): (String, String, String, String, String) = conn
        .query_row(
            "SELECT home_team, home_slug, away_team, away_slug, league_slug FROM fixtures WHERE match_id=?1",
            [match_id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?)),
        )
        .ok()?;

    let club_elo = |slug: &str, name: &str| -> f64 {
        conn.query_row(
            "SELECT club_elo FROM league_tables WHERE LOWER(team_slug)=LOWER(?1) OR LOWER(team_name)=LOWER(?2) ORDER BY points DESC LIMIT 1",
            params![slug, name],
            |r| r.get::<_, f64>(0),
        )
        .unwrap_or(1500.0)
    };
    let h_elo = club_elo(&h_slug, &h_team);
    let a_elo = club_elo(&a_slug, &a_team);
    let (ph, pd, pa) = match_probs(h_elo, a_elo);
    let win_probs = format!(
        "{} {:.0}%  ·  Draw {:.0}%  ·  {} {:.0}%",
        h_team,
        ph * 100.0,
        pd * 100.0,
        a_team,
        pa * 100.0
    );

    // Head-to-head across all fixtures
    let (mut hw, mut hd, mut aw) = (0, 0, 0);
    let mut h2h_last = Vec::new();
    if let Ok(mut st) = conn.prepare(
        "SELECT home_team, away_team, home_score, away_score
         FROM fixtures
         WHERE status='complete' AND is_forfeit=0 AND home_score IS NOT NULL AND away_score IS NOT NULL
           AND ((LOWER(home_team)=LOWER(?1) AND LOWER(away_team)=LOWER(?2))
                OR (LOWER(home_team)=LOWER(?2) AND LOWER(away_team)=LOWER(?1)))
         ORDER BY kickoff_utc DESC LIMIT 6",
    ) {
        if let Ok(rows) = st.query_map(params![&h_team, &a_team], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, i32>(2)?, r.get::<_, i32>(3)?))
        }) {
            for (ht, _at, hs, as_) in rows.flatten() {
                let h_is_home = ht.eq_ignore_ascii_case(&h_team);
                let (hg, ag) = if h_is_home { (hs, as_) } else { (as_, hs) };
                if hg > ag { hw += 1; } else if hg == ag { hd += 1; } else { aw += 1; }
                if h2h_last.len() < 3 {
                    h2h_last.push(format!("{hg}-{ag}"));
                }
            }
        }
    }
    let h2h_summary = if hw + hd + aw > 0 {
        format!("{h_team} {hw}W-{hd}D-{aw}L  (recent: {})", h2h_last.join(", "))
    } else {
        "First recorded meeting this season".into()
    };

    // Recent form + streak detection per side
    let form_and_streak = |slug: &str, name: &str| -> (String, i32, i32, i32) {
        let mut seq = Vec::new();
        let mut cs_streak = 0;
        let mut cs_open = true;
        if let Ok(mut st) = conn.prepare(
            "SELECT home_slug, home_team, home_score, away_score
             FROM fixtures
             WHERE (LOWER(home_slug)=LOWER(?1) OR LOWER(away_slug)=LOWER(?1)
                    OR LOWER(home_team)=LOWER(?2) OR LOWER(away_team)=LOWER(?2))
               AND status='complete' AND is_forfeit=0 AND home_score IS NOT NULL AND away_score IS NOT NULL
             ORDER BY kickoff_utc DESC LIMIT 8",
        ) {
            if let Ok(rows) = st.query_map(params![slug, name], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, i32>(2)?, r.get::<_, i32>(3)?))
            }) {
                for (hs, ht, g1, g2) in rows.flatten() {
                    let is_h = hs.eq_ignore_ascii_case(slug) || ht.eq_ignore_ascii_case(name);
                    let (gf, ga) = if is_h { (g1, g2) } else { (g2, g1) };
                    if cs_open && ga == 0 { cs_streak += 1; } else { cs_open = false; }
                    seq.push(if gf > ga { 'W' } else if gf == ga { 'D' } else { 'L' });
                }
            }
        }
        let win_streak = seq.iter().take_while(|&&c| c == 'W').count() as i32;
        let unbeaten = seq.iter().take_while(|&&c| c != 'L').count() as i32;
        let label = if seq.is_empty() {
            "No recent results".into()
        } else {
            seq.iter().take(5).collect::<String>()
        };
        (label, win_streak, unbeaten, cs_streak)
    };
    let (h_form, h_ws, h_unb, h_cs) = form_and_streak(&h_slug, &h_team);
    let (a_form, a_ws, a_unb, a_cs) = form_and_streak(&a_slug, &a_team);

    let danger_man = |club: &str| -> String {
        conn.query_row(
            "SELECT username, primary_pos, vpg_index FROM player_ratings
             WHERE LOWER(current_club)=LOWER(?1) AND total_apps>=5 AND vpg_index>0
             ORDER BY vpg_index DESC LIMIT 1",
            [club],
            |r| Ok(format!("{} ({} · {:.1})", r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, f64>(2)?)),
        )
        .unwrap_or_else(|_| "—".into())
    };
    let home_danger = danger_man(&h_team);
    let away_danger = danger_man(&a_team);

    let mut talking_points = Vec::new();
    if h_ws >= 3 {
        talking_points.push(format!("{h_team} arrive on a {h_ws}-match winning streak"));
    } else if h_unb >= 4 {
        talking_points.push(format!("{h_team} are unbeaten in their last {h_unb} matches"));
    }
    if a_ws >= 3 {
        talking_points.push(format!("{a_team} arrive on a {a_ws}-match winning streak"));
    } else if a_unb >= 4 {
        talking_points.push(format!("{a_team} are unbeaten in their last {a_unb} matches"));
    }
    if h_cs >= 2 {
        talking_points.push(format!("{h_team} have kept {h_cs} consecutive clean sheets"));
    }
    if a_cs >= 2 {
        talking_points.push(format!("{a_team} have kept {a_cs} consecutive clean sheets"));
    }
    if (h_elo - a_elo).abs() >= 90.0 {
        let (fav, dog, gap) = if h_elo > a_elo { (&h_team, &a_team, h_elo - a_elo) } else { (&a_team, &h_team, a_elo - h_elo) };
        talking_points.push(format!("Elo mismatch: {fav} hold a +{gap:.0} rating edge over {dog}"));
    }
    if talking_points.is_empty() && !l_slug.is_empty() {
        talking_points.push(format!("Evenly matched fixture ({:.0} vs {:.0} Elo)", h_elo, a_elo));
    }

    Some(FixtureScoutBrief {
        title: format!("{h_team} vs {a_team}"),
        win_probs,
        h2h_summary,
        home_form: format!("{h_team}: {h_form}"),
        away_form: format!("{a_team}: {a_form}"),
        home_danger,
        away_danger,
        talking_points,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn match_probs_sum_to_one_and_favor_higher_elo() {
        let (h, d, a) = match_probs(1700.0, 1500.0);
        assert!((h + d + a - 1.0).abs() < 1e-9);
        assert!(h > a && h > 0.55);
    }
}
