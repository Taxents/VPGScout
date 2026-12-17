//! Build the native scouting catalogue inside one read transaction.
//! Fixture and roster digests are computed with the same ordered fields as
//! siege_engine.store.context. Publication and identity changes are atomic.
use super::super::{hex, sha, Catalog, Entry, Manifest, Participant, Summary, Team};
use super::{Clip, Index, Player, Profile};
use rusqlite::{types::ValueRef, Connection, Result, Row};
use serde_json::Value;
use std::collections::{BTreeMap, HashMap};
use std::path::Path;

fn list(row: &Row<'_>, n: usize) -> Result<Value> {
    let mut fields = Vec::with_capacity(n);
    for i in 0..n {
        fields.push(match row.get_ref(i)? {
            ValueRef::Null => Value::Null,
            ValueRef::Integer(v) => Value::from(v),
            ValueRef::Real(v) if v.is_finite() => Value::from(v),
            ValueRef::Text(s) => {
                Value::from(std::str::from_utf8(s).map_err(|_| rusqlite::Error::InvalidQuery)?)
            }
            _ => return Err(rusqlite::Error::InvalidQuery),
        })
    }
    Ok(Value::Array(fields))
}

pub(in crate::scouting_videos) fn valid_roster(
    c: &Connection,
    mid: i32,
    expected: &str,
) -> Result<bool> {
    let mut fixture=c.prepare_cached("SELECT f.match_id,f.season,f.league_slug,f.kickoff_utc,
        f.home_team,f.away_team,f.home_slug,f.away_slug,f.home_score,f.away_score
        FROM fixtures f WHERE match_id=?1 AND status='complete' AND is_forfeit=0
        AND home_team<>away_team AND home_score>=0 AND away_score>=0 AND julianday(kickoff_utc)<julianday('now')")?;
    let Some(row) = fixture
        .query_map([mid], |r| list(r, 10))?
        .next()
        .transpose()?
    else {
        return Ok(false);
    };
    let mut players = c.prepare_cached(
        "SELECT vpg_user_id,username,team_name,team_slug,
        position,position_idx,team_formation,goals,assists,shots,tackles_made,saves,match_rating
        FROM player_matches WHERE match_id=?1 AND is_forfeit=0 ORDER BY vpg_user_id",
    )?;
    let rows = players
        .query_map([mid], |r| list(r, 13))?
        .collect::<Result<Vec<_>>>()?;
    let source = Value::Array(vec![row, Value::Array(rows)]);
    Ok(source[1].as_array().is_some_and(|p| p.len() == 22)
        && sha(&serde_json::to_vec(&source).map_err(|_| rusqlite::Error::InvalidQuery)?)
            == expected)
}

fn reports(c: &Connection, db: &Path) -> Result<Catalog> {
    let mut book = Catalog { current_season: crate::scouting_season::current(c), ..Default::default() };
    let mut q=c.prepare("SELECT a.match_id,a.revision_sha,r.report_key,r.season,r.league_slug,r.played,
        f.home_team,f.away_team,f.home_score,f.away_score,r.live_ticks,r.supported_ticks,r.roster_sha,r.timeline_path
        FROM video_active a JOIN match_video_runs r USING(match_id,revision_sha) JOIN fixtures f USING(match_id)
        WHERE r.status='PUBLISHED' AND f.season=r.season AND f.league_slug=r.league_slug
        AND f.status='complete' AND f.is_forfeit=0 AND r.live_ticks>0")?;
    let mut rows = q.query([])?;
    while let Some(r) = rows.next()? {
        let mid: i32 = r.get(0)?;
        let revision: String = r.get(1)?;
        let key: String = r.get(2)?;
        let relative: String = r.get(13)?;
        if mid <= 0
            || !hex(&revision)
            || !hex(&key)
            || relative != format!("timelines/{mid}/{revision}.npz")
            || !valid_roster(c, mid, &r.get::<_, String>(12)?)?
        {
            continue;
        }
        let mut clubs = [
            Team {
                name: r.get(6)?,
                count: 0,
            },
            Team {
                name: r.get(7)?,
                count: 0,
            },
        ];
        let mut players = BTreeMap::new();
        let mut pp=c.prepare_cached("SELECT p.vpg_user_id,p.side,p.role_code,m.position,m.username,m.team_name,
           EXISTS(SELECT 1 FROM video_suppressed h WHERE h.fixture=p.match_id AND h.uid=p.vpg_user_id)
           FROM video_participants p JOIN player_matches m ON m.match_id=p.match_id AND m.vpg_user_id=p.vpg_user_id
           WHERE p.match_id=?1 AND p.revision_sha=?2 AND m.is_forfeit=0")?;
        let mut group = pp.query(rusqlite::params![mid, revision])?;
        while let Some(p) = group.next()? {
            let uid: i64 = p.get(0)?;
            let side: usize = p.get(1)?;
            let role: String = p.get(2)?;
            let actual: String = p.get(3)?;
            if uid <= 0
                || side > 1
                || clubs[side].name != p.get::<_, String>(5)?
                || crate::scouting_stats::position(&actual) != role
            {
                continue;
            }
            players.insert(
                uid,
                Participant {
                    side,
                    role,
                    name: p.get(4)?,
                    count: 0,
                    top: vec![],
                    aliases: vec![],
                    withdrawn: p.get(6)?,
                    focus: None,
                    detail: None,
                },
            );
        }
        if players.len() != 22 || players.values().filter(|p| p.side == 0).count() != 11 {
            continue;
        }
        let mut events = c.prepare_cached(
            "SELECT e.side,count(*)
             FROM video_events e WHERE e.match_id=?1 AND e.revision_sha=?2
             AND e.event_type<>'control' GROUP BY e.side",
        )?;
        let mut counts = events.query(rusqlite::params![mid, revision])?;
        let mut moments = 0;
        while let Some(row) = counts.next()? {
            let n: u32 = row.get(1)?;
            if let Some(side) = row.get::<_, Option<usize>>(0)?.filter(|s| *s <= 1) {
                clubs[side].count = n;
            }
            moments += n;
        }
        let summary = Summary {
            fixture: mid,
            schema: 3,
            revision: revision.clone(),
            date: r.get(5)?,
            score: [r.get(8)?, r.get(9)?],
            clubs,
            players,
            moments,
            with_player: 0,
            publication: false,
            live: r.get(10)?,
            complete: r.get(11)?,
            fps: 6,
        };
        book.reports.insert(
            mid,
            Entry {
                league: r.get(4)?,
                season: r.get(3)?,
                folder: db.with_file_name("timelines").join(mid.to_string()),
                manifest: Manifest {
                    fixture: mid,
                    revision,
                    key,
                    files: HashMap::new(),
                },
                summary: Some(summary),
            },
        );
    }
    let mut actions = c.prepare(
        "SELECT match_id,vpg_user_id,count(DISTINCT event_id)
        FROM active_video_credits WHERE event_type<>'control' GROUP BY match_id,vpg_user_id",
    )?;
    let mut rows = actions.query([])?;
    while let Some(r) = rows.next()? {
        let uid: i64 = r.get(1)?;
        let mid: i32 = r.get(0)?;
        let Some(s) = book.reports.get_mut(&mid).and_then(|e| e.summary.as_mut()) else {
            continue;
        };
        let Some(p) = s.players.get_mut(&uid).filter(|p| !p.withdrawn) else {
            continue;
        };
        p.count = r.get(2)?;
        s.with_player += p.count;
        *book.coverage.entry(uid).or_default() += p.count;
        *book
            .role_counts
            .entry(p.role.clone())
            .or_default()
            .entry(uid)
            .or_default() += p.count;
    }
    Ok(book)
}

pub(in crate::scouting_videos) fn read(c: &Connection, db: &Path) -> Result<Catalog> {
    let mut book = reports(c, db)?;
    let mut index = Index {
        schema: 3,
        ..Default::default()
    };
    let total: i64 = c.query_row("SELECT COUNT(*) FROM video_active", [], |row| row.get(0))?;
    let complete = total == book.reports.len() as i64;
    let mut stmt=c.prepare("SELECT vpg_user_id,season,league_slug,role_code,profile_json,matches_observed
        FROM player_video_observations WHERE matches_observed>0 ORDER BY CAST(substr(season,2) AS INTEGER) DESC, season DESC")?;
    let mut rows = stmt.query([])?;
    while let Some(r) = rows.next()? {
        let uid: i64 = r.get(0)?;
        let season: String = r.get(1)?;
        let Ok(mut p) = serde_json::from_str::<Profile>(&r.get::<_, String>(4)?) else {
            continue;
        };
        if p.league != r.get::<_, String>(2)?
            || p.role != r.get::<_, String>(3)?
            || p.source.is_empty()
            || p.source.len() != r.get::<_, usize>(5)?
            || p.source.iter().collect::<std::collections::BTreeSet<_>>().len()!=p.source.len()
        {
            continue;
        }
        if !p.source.iter().all(|mid| {
            book.reports.get(mid).is_some_and(|entry| {
                entry.season == season
                    && (p.league.is_empty() || p.league == entry.league)
                    && entry
                        .summary
                        .as_ref()
                        .and_then(|s| s.players.get(&uid))
                        .is_some_and(|actor| {
                            !actor.withdrawn && (p.role == "ALL" || p.role == actor.role)
                        })
            })
        }) {
            continue;
        }
        if !complete {
            for key in ["xg", "xa", "xt", "xt_created", "xt_conceded"] {
                p.values.remove(key);
                p.stats.remove(key);
            }
        }
        index
            .players
            .entry(uid)
            .or_insert_with(|| Player {
                profiles: vec![],
                clips: vec![],
            })
            .profiles
            .push(p);
    }
    let mut clips=c.prepare("SELECT h.vpg_user_id,h.match_id,h.event_id,h.detail_json,h.local_mp4_path,
        h.category,h.bytes FROM player_highlights h JOIN active_video_credits a ON a.event_id=h.event_id
        AND a.vpg_user_id=h.vpg_user_id AND a.match_id=h.match_id AND a.duty='actor'
        WHERE h.local_mp4_path IS NOT NULL AND h.bytes BETWEEN 1 AND 870400
        AND length(h.sha256)=64 ORDER BY h.vpg_user_id,h.priority")?;
    let mut rows = clips.query([])?;
    while let Some(r) = rows.next()? {
        let uid: i64 = r.get(0)?;
        let mid: i32 = r.get(1)?;
        let event: String = r.get(2)?;
        let Ok(clip) = serde_json::from_str::<Clip>(&r.get::<_, String>(3)?) else {
            continue;
        };
        let Some(player) = index.players.get_mut(&uid) else {
            continue;
        };
        let Some(entry) = book.reports.get(&mid) else {
            continue;
        };
        let Some(s) = entry.summary.as_ref() else {
            continue;
        };
        let Some(p) = s.players.get(&uid) else {
            continue;
        };
        if p.withdrawn
            || player.clips.len() >= 3
            || event.len() != 32
            || !event.bytes().all(|b| b.is_ascii_hexdigit())
            || clip.mid != mid
            || clip.key != entry.manifest.key
            || clip.date != s.date
            || clip.versus != s.clubs[1 - p.side].name
            || clip.role != p.role
            || clip.league != entry.league
            || clip.kind != r.get::<_, String>(5)?
        {
            continue;
        }
        let file = format!("highlights/{uid}/{event}.mp4");
        let bytes: u64 = r.get(6)?;
        if r.get::<_, String>(4)? != file
            || !db
                .parent()
                .unwrap_or(Path::new("."))
                .join(&file)
                .symlink_metadata()
                .is_ok_and(|m| m.is_file() && m.len() == bytes)
        {
            continue;
        }
        player.clips.push(clip);
    }
    book.observed = index;
    Ok(book)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{scouting_videos::catalog, worker_ipc};
    use serde_json::json;
    use std::path::PathBuf;

    #[test]
    #[ignore="requires the isolated design library with its cached 1654168 highlight"]
    fn native_clip_withdrawal() {
        let db=PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(db.is_absolute() && db.components().any(|c|c.as_os_str()=="validation") && worker_ipc::enabled(&db));
        let c=Connection::open_with_flags(&db,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let (mid,uid)=(1654168,945119_i64);
        let book=catalog(&db);
        let revision=&book.reports[&mid].manifest.revision;
        let clips=|book:&Catalog|book.highlights_in(uid,"ST","Esports-Premier-PS5","S20").into_iter()
            .map(|r|(r.mid,r.moment,r.report,r.title)).collect::<Vec<_>>();
        let initial=clips(&book);
        assert!(initial.iter().any(|r|r.0==mid));
        assert!(book.highlights_in(uid,"ST","","S19").is_empty());
        assert!(book.highlights_in(uid,"GK","","S20").is_empty());
        let cached=||c.query_row("SELECT sha256,bytes FROM player_highlights
            WHERE vpg_user_id=?1 AND match_id=?2",rusqlite::params![uid,mid],
            |r|Ok((r.get::<_,String>(0)?,r.get::<_,i64>(1)?))).ok();
        let bytes=cached().unwrap();
        let change=|withheld:bool|{
            let previous=c.query_row("SELECT coalesce(max(id),0) FROM identity_holds WHERE fixture=?1 AND uid=?2",
                rusqlite::params![mid,uid],|r|r.get::<_,i64>(0)).unwrap();
            worker_ipc::call(&db,"decision",json!({"mid":mid,"uid":uid,"revision":revision,
                "previous":previous,"withheld":withheld})).unwrap();
        };
        change(true);
        let hidden=clips(&catalog(&db));
        let suppressed=cached();
        change(false);
        assert!(hidden.iter().all(|r|r.0!=mid) && suppressed.is_none());
        assert_eq!(clips(&catalog(&db)),initial);
        assert_eq!(cached(),Some(bytes));
    }

    #[test]
    #[ignore = "requires isolated imported evidence with fixture 1658000"]
    fn native_projection_and_withdrawal() {
        let db = PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(
            db.is_absolute()
                && db.components().any(|c| c.as_os_str() == "validation")
                && worker_ipc::enabled(&db)
        );
        let c =
            Connection::open_with_flags(&db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let count = |q| c.query_row(q, [], |r| r.get::<_, usize>(0)).unwrap();
        let book = catalog(&db);
        eprintln!(
            "{} fixtures, {} profiles, {} credited",
            book.reports.len(),
            book.observed.players.len(),
            book.matching("ALL").len()
        );
        assert_eq!(
            book.reports.len(),
            count("SELECT count(*) FROM video_active")
        );
        assert_eq!(
            book.observed
                .players
                .values()
                .map(|p| p.profiles.len())
                .sum::<usize>(),
            count("SELECT count(*) FROM player_video_observations")
        );
        assert_eq!(book.matching("ALL").len(),count("SELECT COUNT(DISTINCT vpg_user_id) FROM active_video_credits WHERE event_type<>'control'"));
        let mid = 1658000;
        let uid = 859189;
        let revision = &book.reports[&mid].manifest.revision;
        let links = book.links(uid, "ALL");
        assert!(links > 0 && book.profile(uid, "ALL", "").unwrap().source.contains(&mid));
        let visible = |b:&Catalog| {
            let mut metrics=std::collections::BTreeMap::new();
            b.visit_values("CDM","Championship-B","S20",&["passing","won","observed_matches"],|id,key,n|{
                if id==uid{metrics.insert(key.to_owned(),n);}
                Ok(())
            }).unwrap();
            let search=crate::db::ScoutFilter{
                video_only:true,
                rules:vec![crate::scouting_search::Rule{
                    field:"Observed matches".into(),op:"At least".into(),value:"1".into()
                }],..Default::default()
            };
            let rows=crate::db::search_players_filtered(&db,"#859189","CDM","Championship-B","apps",false,&search,10);
            let found=rows.iter().any(|r|r.stats.account==Some(uid));
            let compare=b.comparison(Some(uid),None,"CDM","S20","Championship-B")
                .into_iter().map(|r|(r.label,r.val_a)).collect::<Vec<_>>();
            (metrics,found,compare)
        };
        let before=visible(&book);
        assert!(before.0.contains_key("won") && before.1 && !before.2.is_empty());
        assert!(book.profile_in(uid,"CDM","Championship-B","S19").is_none());
        assert!(book.profile_in(uid,"CDM","English-Championship-B","S20").is_none());
        let team=|| crate::scouting_videos::club(&db,"Siege").map(|(n,_,stats)|(n,stats));
        let team_before=team().unwrap();
        let events = || count("SELECT count(*) FROM video_events WHERE match_id=1658000");
        let initial = events();
        let change = |withheld: bool| {
            let previous=count("SELECT coalesce(max(id),0) FROM identity_holds WHERE fixture=1658000 AND uid=859189");
            let inputs = json!({"mid":mid,"uid":uid,"revision":revision,"previous":previous,"withheld":withheld});
            worker_ipc::call(&db, "decision", inputs.clone()).unwrap();
            assert!(
                worker_ipc::call(&db, "decision", inputs).is_err(),
                "replayed decision accepted"
            );
        };
        change(true);
        let hidden = catalog(&db);
        let during=visible(&hidden);
        let team_during=team();
        change(false);
        let restored = catalog(&db);
        assert!(hidden
            .profile(uid, "ALL", "")
            .is_none_or(|p| !p.source.contains(&mid)));
        assert!(hidden.links(uid, "ALL") < links);
        assert!(hidden
            .highlights(uid, "ALL", "")
            .iter()
            .all(|m| m.mid != mid));
        assert_eq!(restored.links(uid, "ALL"), links);
        assert!(during.0.is_empty() && !during.1 && during.2.is_empty());
        assert_eq!(visible(&restored),before);
        assert_eq!(team_during.as_ref(),Some(&team_before));
        assert_eq!(team(),Some(team_before));
        assert_eq!(events(), initial);
        assert_eq!(
            book.profile(uid, "ALL", "").unwrap().source,
            restored.profile(uid, "ALL", "").unwrap().source
        );
    }
}
