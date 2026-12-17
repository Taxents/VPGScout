"""Short, fixture-only polling during a matchday.

Only the affected leagues are queried. The full inventory, tables and boards
have their own cadence. A partial response cannot retire a fixture.
"""
from collections import defaultdict
from datetime import datetime, timezone
import sqlite3

from . import fixtures
from .lineups import hydrate, schema

HOURS = 4
RETRY_MINUTES = 4


def window(c, now):
    return c.execute("""SELECT f.league_slug,f.season,l.sync_mode,f.match_id,
            f.kickoff_utc,f.status,lower(f.home_team)='siege' OR lower(f.away_team)='siege' AS ours
        FROM fixtures f JOIN leagues l USING(league_slug)
        WHERE f.season=l.season AND l.sync_mode IN ('full_vod','stats_only')
          AND julianday(f.kickoff_utc) BETWEEN julianday(?)-?/24. AND julianday(?)-8./1440
          AND (f.status='scheduled' OR (f.status='complete' AND f.is_forfeit=0 AND f.data_synced=0))
        ORDER BY ours DESC,l.sync_mode,f.kickoff_utc DESC,f.match_id""",
        (now.isoformat(),HOURS,now.isoformat())).fetchall()


def scan(c,get,extract,now,paused=lambda: False,*,limit=36):
    result = dict(scanned_leagues=0,enqueued=0,skipped_default=0,already_known=0,
                  errors=[],lineups=0,fixtures=0,checked=0,paused=False,more=False)
    if paused():
        return dict(result,paused=True)
    recent = window(c,now)
    if not recent or limit < 1:
        return result
    affected = {row[3] for row in recent}
    scheduled = defaultdict(dict)
    for slug,season,mode,mid,ko,status,_ in recent:
        if status=="scheduled":
            scheduled[slug,season,mode][mid]=ko
    with c:
        schema(c)
        c.execute("""CREATE TABLE IF NOT EXISTS lineup_checks(
            match_id INTEGER PRIMARY KEY,checked_utc TEXT NOT NULL)""")
    clubs = {name.casefold():key for name,key in c.execute("SELECT team_name,team_slug FROM clubs")}
    for (slug,season,mode),ids in scheduled.items():
        if paused():
            return dict(result,paused=True)
        result["scanned_leagues"]+=1
        # The newest complete fixtures can include future administrative wins.
        # Walk over these pages without hydrating them.
        floor=min(datetime.fromisoformat(x.replace("Z","+00:00")).astimezone(timezone.utc)
                  for x in ids.values())
        try:
            for batch in fixtures.pages(get,slug,"complete",30):
                if paused():
                    return dict(result,paused=True)
                included=[m for m in batch if int(m["id"]) in ids and m.get("status","complete")=="complete"]
                if included:
                    if not fixtures.publish_batch(c,slug,season,mode,"complete",included,clubs,extract):
                        break
                    result["fixtures"]+=len(included)
                    for m in included:
                        ids.pop(int(m["id"]),None)
                oldest=datetime.fromisoformat(fixtures.kickoff(batch[-1]).replace("Z","+00:00"))
                if not ids or oldest.astimezone(timezone.utc)<floor:
                    break
        except (ValueError,TypeError,OSError) as exc:
            result["errors"].append(f"{slug} ({exc})")
    # Claim the newest box scores first. A full roster is required before
    # discovery, even when only one side reported the final score initially.
    todo=c.execute("""SELECT f.match_id
        FROM fixtures f JOIN leagues l USING(league_slug)
        LEFT JOIN lineup_checks c USING(match_id)
        LEFT JOIN lineup_health h USING(match_id)
        WHERE f.season=l.season AND l.sync_mode IN ('stats_only','full_vod')
          AND f.status='complete' AND f.is_forfeit=0 AND f.data_synced=0
          AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
          AND julianday(f.kickoff_utc) BETWEEN julianday(:now)-:hours/24. AND julianday(:now)-8./1440
          AND (c.checked_utc IS NULL OR (h.state IN ('partial','empty') AND
               julianday(c.checked_utc)<=julianday(:now)-:retry/1440.) OR """ + fixtures.DUE + """)
        ORDER BY lower(f.home_team)='siege' OR lower(f.away_team)='siege' DESC,
                 c.checked_utc IS NOT NULL,l.sync_mode,c.checked_utc,f.kickoff_utc DESC,f.match_id LIMIT :limit""",
        dict(now=now.isoformat(),hours=HOURS,retry=RETRY_MINUTES,limit=limit+1)).fetchall()
    failures=0
    for (mid,) in todo[:limit]:
        if paused():
            return dict(result,paused=True)
        result["checked"]+=1
        try:
            complete=hydrate(c,mid,get,at=now)
            if complete:
                result["lineups"]+=1
                with c:
                    c.execute("""UPDATE vod_processing_queue SET next_retry_utc='',status='QUEUED',
                              stage_msg='Lineup available' WHERE match_id=? AND status='WAITING_VOD'
                              AND stage_msg LIKE '%complete, unique lineup%'""",(mid,))
            state=c.execute("SELECT state FROM lineup_health WHERE match_id=?",(mid,)).fetchone()
            failures=failures+1 if state and state[0]=="unavailable" else 0
        except (ValueError,TypeError,AttributeError,OSError,sqlite3.Error) as exc:
            result["errors"].append(f"Lineup {mid} ({type(exc).__name__})")
            failures+=1
        if failures>=3:
            result["errors"].append("Waiting for VPG lineup reports")
            break
    result["more"] = len(todo)>limit and failures<3 and not result["errors"]
    if result["fixtures"] or result["checked"]:
        fixtures.reconcile_queue(c,now,result,ids=affected)
    return result


def drain(c, get, extract, now, paused=lambda: False, *, limit=36, max_batches=8):
    """Use one paced HTTP session and one native publication for a burst.

    Freeze eligibility for the drain. A slow provider must not turn a partial
    result into a retry loop for the same fixtures while newer ones wait.
    Pause, cooldown, lack of progress, errors and a finite ceiling all yield
    back to the desktop.
    """
    if limit <= 0 or max_batches <= 0:
        raise ValueError("Positive batch size and count required")
    total = {"batches": 0, "paused": False, "errors": [], "more": False}
    for _ in range(max_batches):
        batch = scan(c, get, extract, now, paused, limit=limit)
        total["batches"] += 1
        for key in ("scanned_leagues", "enqueued", "skipped_default",
                    "already_known", "lineups", "fixtures", "checked"):
            total[key] = total.get(key, 0) + batch.get(key, 0)
        total["paused"] = bool(batch.get("paused"))
        total["errors"].extend(batch.get("errors", ()))
        total["more"] = bool(batch.get("more") and batch.get("checked")
                             and not total["paused"] and not total["errors"])
        if not total["more"]:
            break
    return total
