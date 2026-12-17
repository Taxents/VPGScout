//! A read-only briefing from the same tracked fixtures and checked windows as the library.
use super::{model, reader, BASE, SAME, WINDOW};
use crate::{AppWindow, FixtureCard};
use rusqlite::Connection;
use slint::ComponentHandle;
use std::path::Path;

fn local(value: &str) -> String {
    chrono::DateTime::parse_from_rfc3339(value)
        .map(|d| {
            d.with_timezone(&chrono::Local)
                .format("%a %d %b    %H:%M local")
                .to_string()
        })
        .unwrap_or_else(|_| {
            if value.is_empty() {
                "Unknown".into()
            } else {
                value.to_owned()
            }
        })
}

fn recent(c: &Connection, club: &str) -> rusqlite::Result<Vec<FixtureCard>> {
    if club.is_empty() {
        return Ok(vec![]);
    }
    let sql=format!("SELECT f.match_id,f.home_team||'   '||f.home_score||' – '||f.away_score||'   '||f.away_team,
       f.kickoff_utc, f.league_slug,
       (EXISTS(SELECT 1 FROM video_active a WHERE a.match_id=f.match_id) OR
        EXISTS(SELECT 1 FROM match_windows w WHERE {SAME} AND {WINDOW}
        AND length(w.vod_id)>0 AND w.vod_id NOT GLOB '*[^0-9]*')),coalesce(f.data_synced,0)
        {BASE} AND (f.home_slug=?1 OR f.away_slug=?1)
        ORDER BY julianday(f.kickoff_utc) DESC, f.match_id DESC LIMIT 4");
    let mut stmt = c.prepare(&sql)?;
    let rows = stmt
        .query_map([club], |r| {
            let reviewed = r.get::<_, bool>(4)?;
            let state = if reviewed {
                "Replay checked"
            } else if r.get::<_, bool>(5)? {
                "Lineup synced"
            } else {
                "Lineup pending"
            };
            Ok(FixtureCard {
                mid: r.get(0)?,
                title: r.get::<_, String>(1)?.into(),
                reviewed,
                detail: format!(
                    "{}    {}    {}",
                    local(&r.get::<_, String>(2)?),
                    r.get::<_, String>(3)?,
                    state
                )
                .into(),
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(rows)
}

fn refresh(u: &AppWindow, c: &Connection) -> rusqlite::Result<()> {
    let club = u.get_club_slug().to_string();
    if club.is_empty() {
        u.set_today_sync("".into());
        u.set_today_prep("Search and select a club to view upcoming fixtures and match prep".into());
        u.set_today_slug("".into());
        u.set_today_schedule(model(vec![]));
        u.set_today_ours(model(vec![]));
        u.set_today_theirs(model(vec![]));
        return Ok(());
    }
    let mut st=c.prepare("SELECT f.match_id, f.home_team, f.away_team, f.kickoff_utc,l.name,
        CASE WHEN f.home_slug=?1 THEN f.away_slug ELSE f.home_slug END,coalesce(l.last_synced_utc,'')
        FROM fixtures f JOIN leagues l USING(league_slug)
        WHERE (f.home_slug=?1 OR f.away_slug=?1) AND f.is_forfeit=0 AND l.season=f.season
        AND l.sync_mode IN ('full_vod','stats_only') AND f.status='scheduled'
        AND julianday(f.kickoff_utc)>julianday('now')
        ORDER BY julianday(f.kickoff_utc),f.match_id LIMIT 3")?;
    let mut schedule = vec![];
    let mut slug = String::new();
    let mut sync = String::new();
    let mut rows = st.query([&club])?;
    while let Some(r) = rows.next()? {
        if schedule.is_empty() {
            slug = r.get::<_, Option<String>>(5)?.unwrap_or_default();
            sync = local(&r.get::<_, String>(6)?);
        }
        schedule.push(FixtureCard {
            mid: r.get(0)?,
            reviewed: false,
            title: format!(
                "{}   v   {}",
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?
            )
            .into(),
            detail: format!(
                "{}    {}",
                local(&r.get::<_, String>(3)?),
                r.get::<_, String>(4)?
            )
            .into(),
        });
    }
    let ours = recent(c, &club)?;
    let theirs = recent(c, &slug)?;
    let checked = theirs.iter().filter(|r| r.reviewed).count();
    let prep = if schedule.is_empty() {
        "No scheduled match in tracked seasons".to_string()
    } else if theirs.is_empty() {
        "No earlier opponent fixtures available".into()
    } else {
        format!(
            "{} of {} recent opponent fixtures have a checked replay",
            checked,
            theirs.len()
        )
    };
    u.set_today_sync(sync.into());
    u.set_today_prep(prep.into());
    u.set_today_slug(slug.into());
    u.set_today_schedule(model(schedule));
    u.set_today_ours(model(ours));
    u.set_today_theirs(model(theirs));
    Ok(())
}

pub(super) fn install(u: &AppWindow, path: &Path) {
    let weak = u.as_weak();
    let path = path.to_owned();
    u.on_today_refresh(move || {
        let Some(u) = weak.upgrade() else { return };
        if reader(&path).and_then(|c| refresh(&u, &c)).is_err() {
            u.set_today_prep("Could not refresh the schedule. Try again after sync.".into());
            u.set_today_sync("".into());
            u.set_today_slug("".into());
            u.set_today_schedule(model(vec![]));
            u.set_today_ours(model(vec![]));
            u.set_today_theirs(model(vec![]));
        }
    });
    u.invoke_today_refresh();
}
