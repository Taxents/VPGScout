//! A read snapshot binds one file, fixture and ledger revision. Review-only
//! candidates are viewable anonymously but cannot be exported or attributed.
use crate::timeline::{Track, LIVE};
use rusqlite::{params, Connection, OpenFlags, OptionalExtension};
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::Path;

// Enhanced playback is attached to one immutable source run. It cannot
// contribute a credit, change an attribution or invalidate a saved clip.
fn playback(
    c: &Connection,
    db: &Path,
    choice: &Choice,
    relative: &str,
    sha: &str,
    supported: u32,
) -> Result<(Track, u32), String> {
    let present = c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_replays')",
        [], |r| r.get::<_, bool>(0),
    ).map_err(|e| e.to_string())?;
    if present && choice.active {
        let copy: Option<(String, String, u32)> = c.query_row(
            "SELECT track_key, timeline_sha, supported_ticks FROM video_replays
             WHERE match_id=?1 AND revision_sha=?2 AND base_sha=?3 AND state='ready'",
            params![choice.mid, choice.revision, sha],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        ).optional().map_err(|e| e.to_string())?;
        if let Some((key, digest, count)) = copy {
            let upgraded = format!("timelines/{}/{key}.npz", choice.mid);
            if let Ok(t) = Track::load(db, choice.mid, &key, &upgraded, &digest) {
                let actual = t.frames.iter().filter(|f| f.live() &&
                    f.points.iter().all(|p| p.supported())).count();
                if count >= supported && actual == count as usize {
                    return Ok((t, count));
                }
            }
        }
    }
    let track = Track::load(db, choice.mid, &choice.revision, relative, sha)?;
    Ok((track, supported))
}

#[derive(Clone, Debug)]
pub struct Choice {
    pub mid: i32,
    pub revision: String,
    pub label: String,
    pub active: bool,
}
pub struct Person {
    pub uid: i64,
    pub name: String,
    pub position: String,
    pub side: usize,
    pub withheld: bool,
    pub previous: i64,
}
pub struct Credit {
    pub person: usize,
    pub slot: usize,
    pub duty: String,
    pub evidence: String,
    pub values: String,
    pub first: usize,
    pub last: usize,
    pub cue: usize,
}
fn value_label(xg: Option<f64>, xa: Option<f64>, xt: Option<f64>) -> String {
    let mut parts = Vec::new();
    if let Some(v) = xg.filter(|v| (0.0..=1.0).contains(v)) {
        parts.push(format!("xG {v:.3}"));
    }
    if let Some(v) = xa.filter(|v| (0.0..=1.0).contains(v)) {
        parts.push(format!("xA {v:.3}"));
    }
    if let Some(v) = xt.filter(|v| v.is_finite()) {
        parts.push(format!("Net xT {v:+.3}"));
    }
    parts.join("    ")
}

// Older proofs store the physical tracklet, which can run for minutes after
// the last defensible name. Never use that span as a name on the pitch.
fn identity_span(
    count: usize, cue: Option<usize>, begin: Option<usize>, end: Option<usize>,
) -> Option<(usize, usize, usize)> {
    let cue = cue.filter(|&t| t < count)?;
    match (begin, end) {
        (Some(a), Some(b)) if a < b && b <= count => Some((cue, a, b - 1)),
        (None, None) => Some((cue, cue, cue)),
        _ => None,
    }
}
pub struct Event {
    pub start: usize,
    pub end: usize,
    pub clock: Option<u32>,
    pub side: Option<usize>,
    pub kind: String,
    pub outcome: String,
    pub reason: String,
    pub credits: Vec<Credit>,
    pub wide: bool,
}
impl Event {
    pub fn title(&self) -> String {
        let clear = self.outcome != "unresolved";
        let ok = self.outcome == "success";
        let label = match self.kind.as_str() {
            "pass" if clear => {
                if ok {
                    "Completed pass"
                } else {
                    "Incomplete pass"
                }
            }
            "pass" => "Pass",
            "tracked" if clear => {
                if ok {
                    "Run tracked"
                } else {
                    "Runner got behind"
                }
            }
            "tracked" => "Run in behind",
            "run" => "Run in behind",
            "duel" => {
                let name = if self.wide { "Wide 1v1" } else { "1v1" };
                return format!(
                    "{name}    {}",
                    if !clear {
                        "Unclear"
                    } else if ok {
                        "Won"
                    } else {
                        "Lost"
                    }
                );
            }
            "won" if self.reason == "intercepted pass" => "Interception",
            "won" => "Possession won",
            "lost" => "Possession lost",
            "save" => "Save",
            "claim" => "Claim",
            "catch" => "Keeper catch",
            "shot" if ok => "Goal",
            "shot" => "Shot",
            "goal" => "Team goal",
            "control" if self.reason == "first time redirect" => "First-time touch",
            "control" => "Control",
            "clearance" => "Clearance",
            "block" => "Block",
            "sweep" => "Sweep",
            "interception" => "Interception",
            "carry" => "Carry",
            _ => self.kind.as_str(),
        };
        if clear {
            label.to_owned()
        } else {
            format!("{label}    Unclear")
        }
    }
    pub fn matches(&self, filter: i32, person: Option<usize>) -> bool {
        if person.is_some_and(|p| !self.credits.iter().any(|c| c.person == p)) {
            return false;
        }
        match filter {
            1 => matches!(self.kind.as_str(), "pass" | "won" | "lost" | "carry"),
            2 => matches!(
                self.kind.as_str(),
                "duel" | "tracked" | "block" | "interception" | "clearance"
            ) || (self.kind == "won" && self.reason == "intercepted pass"),
            3 => {
                matches!(self.kind.as_str(), "claim" | "catch" | "sweep" | "save")
                    || self.credits.iter().any(|c| c.duty == "keeper")
            }
            4 => matches!(self.kind.as_str(), "shot" | "goal"),
            5 => self.outcome == "unresolved",
            6 => self.kind == "control",
            7 => matches!(self.kind.as_str(), "run" | "tracked"),
            _ => self.kind != "control",
        }
    }
}

pub struct Fixture {
    pub mid: i32,
    pub revision: String,
    pub home: String,
    pub away: String,
    pub status: String,
    pub date: String,
    pub orientation: usize,
    pub published: bool,
    pub people: Vec<Person>,
    pub events: Vec<Event>,
    pub track: Track,
    pub coverage: String,
}

impl Fixture {
    pub fn club(&self, side: usize) -> &str {
        if side == 0 {
            &self.home
        } else {
            &self.away
        }
    }
    pub fn opening(&self) -> (f64, Option<usize>) {
        let first = self
            .events
            .iter()
            .enumerate()
            .find(|(_, e)| e.kind != "control" && !e.credits.is_empty())
            .or_else(|| {
                self.events
                    .iter()
                    .enumerate()
                    .find(|(_, e)| e.kind != "control")
            });
        if let Some((i, event)) = first {
            return (self.track.times[event.start], Some(i));
        }
        let tick = self
            .track
            .frames
            .iter()
            .position(|f| f.flags & LIVE != 0)
            .unwrap_or_default();
        (self.track.times[tick], None)
    }
}

pub struct Loaded {
    pub choices: Vec<Choice>,
    pub selected: usize,
    pub game: Option<Fixture>,
}

fn read_choices(c: &Connection) -> rusqlite::Result<Vec<Choice>> {
    let mut stmt=c.prepare("SELECT r.match_id,r.revision_sha,f.home_team,f.away_team,
            f.home_score,f.away_score,r.played,a.revision_sha IS NOT NULL,r.source_type,r.created_utc
        FROM match_video_runs r JOIN fixtures f USING(match_id)
        LEFT JOIN video_active a ON r.match_id=a.match_id AND r.revision_sha=a.revision_sha
        WHERE (a.revision_sha IS NOT NULL OR r.status='REVIEW') AND r.timeline_path IS NOT NULL
        AND f.status='complete' AND f.is_forfeit=0
        ORDER BY a.revision_sha IS NULL,r.played DESC,r.match_id DESC,r.created_utc DESC,r.revision_sha")?;
    let rows = stmt.query_map([], |r| {
        let mid = r.get::<_, i32>(0)?;
        let revision: String = r.get(1)?;
        let active: bool = r.get(7)?;
        let h: String = r.get(2)?;
        let a: String = r.get(3)?;
        let l: i32 = r.get(4)?;
        let v: i32 = r.get(5)?;
        let date: String = r.get(6)?;
        let suffix = if active {
            String::new()
        } else {
            format!("   Review {}", revision.get(..6).unwrap_or_default())
        };
        Ok(Choice {
            mid,
            revision,
            label: format!("{h}  {l}–{v}  {a}    {date}{suffix}"),
            active,
        })
    })?;
    rows.collect()
}

fn events(
    c: &Connection,
    choice: &Choice,
    people: &[Person],
    count: usize,
) -> rusqlite::Result<Vec<Event>> {
    let mut credits = BTreeMap::<String, Vec<Credit>>::new();
    if choice.active {
        // The anonymous projection can outlive an identity. Read only the
        // active participant's own duty, even on a multi-person action.
        let calibrated = c.query_row(
            "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='view' AND name='active_video_values')",
            [], |r| r.get::<_, bool>(0),
        )?;
        let (values, link) = if calibrated {
            ("v.xg,v.xa,v.xt", "LEFT JOIN active_video_values v
             USING(event_id,match_id,revision_sha,vpg_user_id,duty)")
        } else {
            ("NULL,NULL,NULL", "")
        };
        let mut st = c.prepare(&format!(
            "SELECT c.event_id,c.vpg_user_id,c.slot,c.duty,c.evidence_tier,c.cue_tick,c.cue,
                    json_extract(c.proof_json,'$.identity_start'),json_extract(c.proof_json,'$.identity_end'),
                    {values}
               FROM active_video_credits c {link} WHERE c.match_id=?1 AND c.revision_sha=?2
               ORDER BY c.event_id,c.duty<>'actor',c.duty,c.vpg_user_id"
        ))?;
        let mut rows = st.query(params![choice.mid, choice.revision])?;
        while let Some(row) = rows.next()? {
            let uid: i64 = row.get(1)?;
            let Some(person) = people.iter().position(|p| p.uid == uid && !p.withheld) else {
                continue;
            };
            let slot: usize = row.get(2)?;
            let Some((cue,first,last)) =
                identity_span(count, row.get(5)?, row.get(7)?, row.get(8)?) else { continue };
            if slot >= 22 {
                continue;
            }
            let name: String = row.get::<_, Option<String>>(6)?.unwrap_or_default();
            let cue_name = match name.as_str() {
                "nickname_marker" => "Name marker".to_owned(),
                "gk_box" | "keeper_box" => "Keeper in box".to_owned(),
                "shirt" => "Shirt".to_owned(),
                "overhead" => "Overhead name".to_owned(),
                _ => name.replace('_', " "),
            };
            let tier = if row.get::<_, i32>(4)? == 1 {
                "Direct cue"
            } else {
                "Linked track"
            };
            credits.entry(row.get(0)?).or_default().push(Credit {
                person,
                slot,
                cue,
                first,
                last,
                evidence: format!("{tier}    {cue_name}"),
                values: value_label(row.get(9)?, row.get(10)?, row.get(11)?),
                duty: row.get(3)?,
            });
        }
    }
    let mut st=c.prepare("SELECT event_id,tick_start,tick_end,clock_sec,side,event_type,outcome,
             coalesce(reason,''),coalesce(json_extract(data_json,'$.wide'),0)
          FROM video_events WHERE match_id=?1 AND revision_sha=?2 ORDER BY tick_start,tick_end,event_id")?;
    let mut rows = st.query(params![choice.mid, choice.revision])?;
    let mut items = Vec::new();
    while let Some(row) = rows.next()? {
        let key: String = row.get(0)?;
        let start: usize = row.get(1)?;
        let end: usize = row.get(2)?;
        if end >= count || start > end {
            return Err(rusqlite::Error::InvalidQuery);
        }
        items.push(Event {
            start,
            end,
            clock: row.get(3)?,
            side: row.get(4)?,
            kind: row.get(5)?,
            outcome: row.get(6)?,
            reason: match row.get::<_, String>(7)?.as_str() {
                "keeper_holds_delivery" => "Delivery held".to_owned(),
                value => value.replace('_', " "),
            },
            wide: row.get(8)?,
            credits: credits.remove(&key).unwrap_or_default(),
        });
    }
    Ok(items)
}

fn roster(c: &Connection, choice: &Choice) -> rusqlite::Result<Vec<Person>> {
    let mut st=c.prepare("SELECT p.vpg_user_id,m.username,m.position,p.side,
        coalesce((SELECT max(id) FROM identity_holds WHERE fixture=p.match_id AND uid=p.vpg_user_id),0),
        EXISTS(SELECT 1 FROM video_suppressed WHERE fixture=p.match_id AND uid=p.vpg_user_id)
        FROM video_participants p JOIN player_matches m ON m.match_id=p.match_id AND m.vpg_user_id=p.vpg_user_id
        WHERE p.match_id=?1 AND p.revision_sha=?2 ORDER BY p.side,m.position_idx,m.username")?;
    let data = st.query_map(params![choice.mid, choice.revision], |r| {
        Ok(Person {
            uid: r.get(0)?,
            name: r.get(1)?,
            position: r.get(2)?,
            side: r.get(3)?,
            previous: r.get(4)?,
            withheld: r.get(5)?,
        })
    })?;
    data.collect()
}

fn load_inner(db: &Path, mid: i32, key: Option<&str>) -> Result<Loaded, String> {
    let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)
        .map_err(|e| e.to_string())?;
    if !crate::worker_ipc::migrated(&c) {
        return Err("Use the migrated library to open a fixture".into());
    }
    c.execute_batch("BEGIN").map_err(|e| e.to_string())?;
    let choices = read_choices(&c).map_err(|e| e.to_string())?;
    if choices.is_empty() {
        return Ok(Loaded {
            choices,
            selected: 0,
            game: None,
        });
    }
    let selected = choices
        .iter()
        .position(|v| (mid == 0 || v.mid == mid) && key.is_none_or(|k| k == v.revision))
        .ok_or("This fixture has changed. Reopen the current report.")?;
    let choice = &choices[selected];
    let (path,sha,roster_sha,home,away,_played,live,supported,direct,extra):
        (String,String,String,String,String,String,u32,u32,u32,String)=c.query_row(
        "SELECT r.timeline_path,r.timeline_sha,r.roster_sha,f.home_team,f.away_team,r.played,
                r.live_ticks,r.supported_ticks,r.direct_ticks,r.evidence_json
          FROM match_video_runs r JOIN fixtures f USING(match_id) WHERE match_id=?1 AND revision_sha=?2",
        params![choice.mid,choice.revision],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,
            r.get(5)?,r.get(6)?,r.get(7)?,r.get(8)?,r.get(9)?))).map_err(|e|e.to_string())?;
    if !crate::scouting_videos::roster_matches(&c, choice.mid, &roster_sha) {
        return Err("Lineup changed. Recheck the recording.".into());
    }
    let info: Value = serde_json::from_str(&extra).map_err(|_| "Invalid evidence record")?;
    let orientation = info["orientation"].as_u64().unwrap_or(2) as usize;
    let active = choice.active;
    if active && orientation > 1 {
        return Err("Fixture sides need review".into());
    }
    let people = if active {
        roster(&c, choice).map_err(|e| e.to_string())?
    } else {
        vec![]
    };
    if active && people.len() != 22 {
        return Err("Incomplete participant roster".into());
    }
    let (track, supported) = playback(&c, db, choice, &path, &sha, supported)?;
    let actions = events(&c, choice, &people, track.frames.len()).map_err(|e| e.to_string())?;
    let coverage = if live == 0 {
        "No active play".to_owned()
    } else {
        format!(
            "All 23    {:.1}% supported    {:.1}% measured",
            100. * supported as f64 / live as f64,
            100. * direct as f64 / live as f64
        )
    };
    let status = if active {
        String::new()
    } else {
        let issues = info["diagnostics"]["issues"]
            .as_array()
            .into_iter().flatten().filter_map(Value::as_str)
            .collect::<Vec<_>>().join("  ·  ");
        format!("Review only    {}", if issues.is_empty() { "Evidence withheld" } else { &issues })
    };
    let mid = choice.mid;
    let game = Fixture {
        mid,
        revision: choice.revision.clone(),
        home,
        away,
        orientation,
        status,
        track,
        date: format!("#{mid}"),
        people,
        events: actions,
        published: active,
        coverage,
    };
    Ok(Loaded {
        choices,
        selected,
        game: Some(game),
    })
}

pub fn load(db: &Path, mid: i32, key: Option<&str>) -> Result<Loaded, String> {
    load_inner(db, mid, key).map_err(|e| {
        if e.contains("sqlite") || e.contains("column") || e.contains("table") {
            eprintln!("Fixture read failed ({e})");
            "Fixture data unavailable".to_string()
        } else {
            e
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identity_ends_before_next_slot_occupant() {
        assert_eq!(identity_span(120, Some(40), None, None), Some((40,40,40)));
        assert_eq!(identity_span(120, Some(40), Some(38), Some(120)), Some((40,38,119)));
        assert_eq!(identity_span(120, Some(40), Some(42), Some(44)), Some((40,42,43)));
        assert_eq!(identity_span(120, Some(40), Some(11), Some(11)), None);
        assert_eq!(identity_span(120, None, Some(40), Some(42)), None);
        assert_eq!(identity_span(120, Some(120), None, None), None);
    }

    #[test]
    fn uncalibrated_values_stay_absent() {
        assert_eq!(value_label(None, None, None), "");
        assert_eq!(value_label(Some(0.0), None, Some(-0.02)), "xG 0.000    Net xT -0.020");
        assert_eq!(value_label(None, Some(0.2181), None), "xA 0.218");
        assert_eq!(value_label(Some(2.0), None, Some(f64::NAN)), "");
    }
}
