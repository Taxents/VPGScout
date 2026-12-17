//! Prior seasons inform the overall role rating. League filters never borrow
//! an archive game whose league cannot be established.
use crate::scouting_stats::{display_round, position, Ledger, RoleLine};
use rusqlite::Connection;
use std::collections::{BTreeMap, HashMap};

pub fn season_number(label: &str) -> Option<i32> {
    label.trim().trim_start_matches('S').parse::<i32>().ok().filter(|n| *n > 0 && *n < 1000)
}

type History = BTreeMap<i32, (f64, i32)>;

fn adjust(r: &mut RoleLine, current: i32, history: &History) {
    if r.apps <= 0 || r.index <= 0. {
        return;
    }
    let (mut grades, mut n) = (0., 0.);
    for (&season, &(sum, count)) in history {
        if season >= current || count <= 0 {
            continue;
        }
        let weight = f64::from(count.min(18)) * 0.5_f64.powi(current - season);
        grades += weight * sum / f64::from(count);
        n += weight;
    }
    if n < 0.00001 {
        return;
    }
    let now = f64::from(r.apps);
    let used = n.min(now / 3.);
    let prior = grades / n;
    let pos_sd = crate::scouting_stats::pos_rating_sd(&r.role);
    // Cap prior-season drag once a player has a strong current-season sample (>=20 games).
    let eff_used = if now >= 20.0 { used.min(now * 0.12) } else { used };
    let z_cur = ((r.avg - r.peer_grade) / pos_sd).clamp(-2.5, 3.0);
    let z_prior = ((prior - r.peer_grade) / pos_sd).clamp(-2.5, 3.0);
    let z_grade = (z_cur * now + z_prior * eff_used) / (now + eff_used);
    let total_n = now + eff_used;
    r.index = crate::scouting_stats::blend_role_rating(
        z_grade,
        r.stat_lift,
        r.vod_lift,
        r.vod_matches,
        total_n,
        r.consistency,
    );
    r.prior_pct = display_round(100. * eff_used / total_n, 10.);
}

pub type Archive = HashMap<(i64, String), History>;

pub fn archive(c: &Connection, current: &str) -> rusqlite::Result<Archive> {
    let Some(now) = season_number(current) else {
        return Ok(Archive::new());
    };
    let mut history: HashMap<(i64, String), History> = HashMap::new();
    let mut q = c.prepare(
        "WITH rows AS (
         SELECT p.vpg_user_id,p.position,p.season,p.match_rating,p.is_forfeit,
                count(*) OVER(PARTITION BY p.vpg_user_id,p.match_id) AS n
         FROM player_matches p LEFT JOIN fixtures f USING(match_id)
         WHERE p.vpg_user_id>0 AND f.match_id IS NULL AND p.season<>?1)
         SELECT vpg_user_id,position,season,match_rating FROM rows WHERE n=1 AND is_forfeit=0
           AND match_rating>0 AND match_rating<=10 AND coalesce(position,'')<>''",
    )?;
    let mut rows = q.query([current])?;
    while let Some(row) = rows.next()? {
        let uid = row.get::<_, i64>(0)?;
        let Some(season) = season_number(&row.get::<_, String>(2)?) else {
            continue;
        };
        if season >= now {
            continue;
        }
        let role = position(&row.get::<_, String>(1)?).to_owned();
        let data = history.entry((uid, role)).or_default().entry(season).or_default();
        data.0 += row.get::<_, f64>(3)?;
        data.1 += 1;
    }
    Ok(history)
}

pub fn apply(ledger: &mut Ledger, mut history: Archive) {
    let Some(now) = season_number(&ledger.season) else {
        return;
    };
    let mut scoped = HashMap::<(String, i64, String), History>::new();
    for (uid, role, label, league, grade) in &ledger.previous {
        let Some(season) = season_number(label).filter(|s| *s < now) else {
            continue;
        };
        let all = history.entry((*uid, role.clone())).or_default().entry(season).or_default();
        let same = scoped.entry((league.clone(), *uid, role.clone())).or_default().entry(season).or_default();
        for row in [all, same] {
            row.0 += grade;
            row.1 += 1;
        }
    }
    for (league, by_uid) in &mut ledger.leagues {
        for (uid, roles) in by_uid {
            for r in roles {
                if let Some(prior) = scoped.get(&(league.clone(), *uid, r.role.clone())) {
                    adjust(r, now, prior);
                }
            }
        }
    }
    for (uid, profiles) in &mut ledger.profiles {
        for r in profiles {
            if let Some(prior) = history.get(&(*uid, r.role.clone())) {
                adjust(r, now, prior);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn scouting_season_weights_are_bounded_and_decay() {
        let base = RoleLine { apps: 15, avg: 7., peer_grade: 7., index: 60., ..Default::default() };
        let run = |age: i32, n: i32| {
            let mut r = base.clone();
            adjust(&mut r, 20, &BTreeMap::from([(20 - age, (9. * f64::from(n), n))]));
            assert_eq!(r.avg, 7.);
            r
        };
        assert_eq!(run(0, 20).index, 60.);
        assert!(run(1, 6).index > run(2, 6).index);
        assert!(run(2, 6).index > run(3, 6).index);
        assert_eq!(run(1, 1500).prior_pct, 25.);
    }
}
