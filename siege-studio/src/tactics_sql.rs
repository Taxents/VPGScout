//! Read-only SQLite accessors for v4 tactical tables (`club_tactical_profiles`, `player_tactical_match`).
//! Gracefully returns empty/None on v3 databases that have not yet run the additive v4 migration.
use crate::{ClubMotifItem, ScoutValue};
use rusqlite::{Connection, OpenFlags};
use serde_json::Value;
use std::path::Path;

fn open_ro(db_path: &Path) -> Option<Connection> {
    Connection::open_with_flags(db_path, OpenFlags::SQLITE_OPEN_READ_ONLY).ok()
}

fn has_table(c: &Connection, name: &str) -> bool {
    c.query_row(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?1",
        [name],
        |_| Ok(()),
    )
    .is_ok()
}

pub struct ClubTacticalView {
    pub matches: i32,
    pub shape_kpi: String,
    pub rest_kpi: String,
    pub tempo_kpi: String,
    pub items: Vec<ClubMotifItem>,
}

pub fn load_club_tactics(db_path: &Path, club_name: &str) -> Option<ClubTacticalView> {
    let c = open_ro(db_path)?;
    if !has_table(&c, "club_tactical_profiles") {
        return None;
    }
    let row: (i32, String) = c
        .query_row(
            "SELECT matches_observed, opponent_brief_json
             FROM club_tactical_profiles
             WHERE lower(club_name)=lower(?1) AND league_slug=''
             ORDER BY matches_observed DESC LIMIT 1",
            [club_name],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .ok()?;
    let brief: Value = serde_json::from_str(&row.1).ok()?;
    let ip = brief.get("ip_shape").and_then(Value::as_str).unwrap_or("");
    let oop = brief.get("oop_shape").and_then(Value::as_str).unwrap_or("");
    let m = brief.get("metrics");
    let line_h = m.and_then(|v| v.get("line_height_m")).and_then(Value::as_f64);
    let rest_avg = m.and_then(|v| v.get("rest_def_avg")).and_then(Value::as_f64);
    let rest_u4 = m.and_then(|v| v.get("rest_def_under4_pct")).and_then(Value::as_f64);
    let tempo = m.and_then(|v| v.get("tempo_s")).and_then(Value::as_f64);
    let tilt = m.and_then(|v| v.get("field_tilt")).and_then(Value::as_f64);

    let shape_kpi = match (ip.is_empty(), oop.is_empty(), line_h) {
        (false, false, Some(lh)) => format!("{ip} -> {oop} · Line {lh:.0}m"),
        (false, false, None) => format!("{ip} -> {oop}"),
        _ => "Shape observed".into(),
    };
    let rest_kpi = match (rest_avg, rest_u4) {
        (Some(a), Some(u)) => format!("Rest {a:.1} ({u:.0}% <4)"),
        (Some(a), None) => format!("Rest {a:.1} behind"),
        _ => "Rest def N/A".into(),
    };
    let tempo_kpi = match (tempo, tilt) {
        (Some(t), Some(ft)) => format!("Tempo {t:.2}s · Tilt {ft:.0}%"),
        (Some(t), None) => format!("Tempo {t:.2}s"),
        (None, Some(ft)) => format!("Field Tilt {ft:.0}%"),
        _ => "Tempo N/A".into(),
    };

    let mut items = Vec::new();
    if let Some(threats) = brief.get("threats").and_then(Value::as_array) {
        for t in threats.iter().take(2) {
            if let Some(s) = t.as_str() {
                items.push(ClubMotifItem {
                    run_id: String::new().into(),
                    title: "Threat".into(),
                    detail: s.into(),
                    ts: 0.0,
                });
            }
        }
    }
    if let Some(weaks) = brief.get("weaknesses").and_then(Value::as_array) {
        for w in weaks.iter().take(2) {
            if let Some(s) = w.as_str() {
                items.push(ClubMotifItem {
                    run_id: String::new().into(),
                    title: "Exploit".into(),
                    detail: s.into(),
                    ts: 0.0,
                });
            }
        }
    }
    if let Some(motifs) = brief.get("motifs").and_then(Value::as_array) {
        for mo in motifs.iter().take(3) {
            let title = mo.get("title").and_then(Value::as_str).unwrap_or("Motif");
            let succ = mo.get("success").and_then(Value::as_i64).unwrap_or(0);
            let fail = mo.get("failure").and_then(Value::as_i64).unwrap_or(0);
            let pct = mo.get("success_pct").and_then(Value::as_f64).unwrap_or(0.0);
            items.push(ClubMotifItem {
                run_id: String::new().into(),
                title: title.into(),
                detail: format!("{succ}/{} ({pct:.0}%)", succ + fail).into(),
                ts: 0.0,
            });
        }
    }

    Some(ClubTacticalView {
        matches: row.0,
        shape_kpi,
        rest_kpi,
        tempo_kpi,
        items,
    })
}

pub fn load_club_role_sheet(db_path: &Path, club_name: &str) -> Option<String> {
    let c = open_ro(db_path)?;
    if !has_table(&c, "club_tactical_profiles") {
        return None;
    }
    let raw: String = c
        .query_row(
            "SELECT opponent_brief_json FROM club_tactical_profiles
             WHERE lower(club_name)=lower(?1) AND league_slug=''
             ORDER BY matches_observed DESC LIMIT 1",
            [club_name],
            |r| r.get(0),
        )
        .ok()?;
    let brief: Value = serde_json::from_str(&raw).ok()?;
    brief.get("role_sheet_text").and_then(Value::as_str).map(str::to_owned)
}

pub fn load_player_tactical_stats(db_path: &Path, uid: i64) -> Vec<ScoutValue> {
    let Some(c) = open_ro(db_path) else {
        return vec![];
    };
    if !has_table(&c, "player_tactical_match") {
        return vec![];
    }
    let row = c.query_row(
        "SELECT COUNT(*), SUM(observed_mins), AVG(dwell_mean_s), AVG(one_touch_pct),
                AVG(obv_offball), AVG(pinning_score), AVG(lane_screen_score),
                AVG(width_score), AVG(stamina_drop_70)
         FROM player_tactical_match p
         JOIN video_active a USING(match_id, revision_sha)
         WHERE p.vpg_user_id=?1 AND p.withheld=0",
        [uid],
        |r| {
            Ok((
                r.get::<_, i64>(0)?,
                r.get::<_, Option<f64>>(1)?,
                r.get::<_, Option<f64>>(2)?,
                r.get::<_, Option<f64>>(3)?,
                r.get::<_, Option<f64>>(4)?,
                r.get::<_, Option<f64>>(5)?,
                r.get::<_, Option<f64>>(6)?,
                r.get::<_, Option<f64>>(7)?,
                r.get::<_, Option<f64>>(8)?,
            ))
        },
    );
    let Ok((cnt, mins, dwell, one_t, obv, pin, screen, width, drop70)) = row else {
        return vec![];
    };
    if cnt == 0 {
        return vec![];
    }
    let mut out = Vec::new();
    let note = format!("{cnt} VODs · {:.0}m", mins.unwrap_or(0.0));
    if let Some(v) = dwell {
        out.push(ScoutValue {
            label: "Dwell tempo".into(),
            value: format!("{v:.2}s").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = one_t {
        out.push(ScoutValue {
            label: "1-touch release".into(),
            value: format!("{v:.0}%").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = obv {
        out.push(ScoutValue {
            label: "Off-ball value".into(),
            value: format!("{v:.0}").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = pin {
        out.push(ScoutValue {
            label: "CB pinning".into(),
            value: format!("{v:.0}%").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = screen {
        out.push(ScoutValue {
            label: "Lane screening".into(),
            value: format!("{v:.0}%").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = width {
        out.push(ScoutValue {
            label: "Width discipline".into(),
            value: format!("{v:.0}%").into(),
            note: note.clone().into(),
        });
    }
    if let Some(v) = drop70 {
        out.push(ScoutValue {
            label: "Post-70' decay".into(),
            value: format!("{v:+.0}%").into(),
            note: note.into(),
        });
    }
    out
}
