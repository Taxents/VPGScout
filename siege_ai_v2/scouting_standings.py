"""Publish whole, internally consistent VPG tables alongside fixture and player sync."""
from datetime import datetime, timedelta, timezone
from math import isfinite
import sqlite3
import time


def parse(raw):
    rows = raw.get("data") if isinstance(raw, dict) else raw
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("Missing table")
    result, seen = [], set()
    for pos, item in enumerate(rows, 1):
        if not isinstance(item, dict):
            raise ValueError("Invalid team")
        name, slug = item.get("team_name"), item.get("team_slug")
        if not all(isinstance(s, str) and s.strip() for s in (name, slug)):
            raise ValueError("Unknown team")
        key = slug.strip().casefold()
        if key in seen:
            raise ValueError("Repeated team")
        seen.add(key)

        def number(field, alias=None):
            v = item.get(field, item.get(alias))
            if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                raise ValueError(f"Missing {field}")
            value = float(v)
            if not isfinite(value) or not value.is_integer() or abs(value) > 10**6:
                raise ValueError(f"Invalid {field}")
            return int(value)

        played, w, d, losses, pts = map(number, ("played", "wins", "draws", "losses", "points"))
        gf = number("score_for", "goals_for")
        ga = number("score_against", "goals_against")
        if min(played, w, d, losses, gf, ga) < 0 or w + d + losses != played:
            raise ValueError("Inconsistent match counts")
        # Team point deductions are legitimate. Keep VPG's order and points.
        result.append((pos, name.strip(), slug.strip(), str(item.get("team_abbr") or ""),
                       played, w, d, losses, gf, ga, gf-ga, pts))
    if (sum(r[10] for r in result) or sum(r[5]-r[7] for r in result)
            or sum(r[6] for r in result) % 2):
        raise ValueError("Unbalanced standings")
    return result


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS studio_standings_sync(
        slug TEXT, season TEXT, checked TEXT, PRIMARY KEY(slug, season)) WITHOUT ROWID""")


def publish(c, slug, season, raw, now, *, completed=None):
    rows = parse(raw)
    install(c)
    with c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        # Recheck the season and tracking mode after the request returns.
        active = c.execute("""SELECT tier_weight FROM leagues WHERE league_slug=? AND season=?
                         AND sync_mode IN ('full_vod','stats_only')""", (slug, season)).fetchone()
        if active is None:
            return 0
        old = c.execute("SELECT COUNT(*),coalesce(sum(played),0) FROM league_tables WHERE league_slug=? AND season=?",
                        (slug, season)).fetchone()
        # A provider can reverse a result, particularly a future forfeit.
        # Only accept a decrease when the fixture endpoint confirms it.
        played = sum(r[4] for r in rows)
        if len(rows) < old[0] or (played < old[1] and played != 2 * (completed or -1)):
            raise ValueError("Incomplete or older standings")
        # Preserve local club ratings and previous seasons. A changed team slug
        # can be retired only after a complete replacement table passes.
        c.executemany("""INSERT INTO league_tables(league_slug,season,position,team_name,team_slug,
            team_abbr,played,wins,draws,losses,goals_for,goals_against,goal_diff,points,elo_rating)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(league_slug,season,team_slug) DO UPDATE SET
            team_name=excluded.team_name,team_abbr=excluded.team_abbr,position=excluded.position,
            played=excluded.played,wins=excluded.wins,draws=excluded.draws,losses=excluded.losses,
            goals_for=excluded.goals_for,goals_against=excluded.goals_against,
            goal_diff=excluded.goal_diff,points=excluded.points""",
                      [(slug, season, *row, 1150+550*float(active[0] or .75)) for row in rows])
        # A club can be active in several leagues. Preserve the existing
        # default league, scouting links, and local rating on refresh.
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clubs'").fetchone():
            columns = {row[1] for row in c.execute("PRAGMA table_info(clubs)")}
            if {"team_slug", "team_name", "team_abbr", "current_league_slug",
                "elo_rating", "last_synced_utc"} <= columns:
                c.executemany("""INSERT INTO clubs(team_slug,team_name,team_abbr,current_league_slug,
                    elo_rating,last_synced_utc) VALUES(?,?,?,?,?,?)
                    ON CONFLICT(team_slug) DO UPDATE SET team_name=excluded.team_name,
                    team_abbr=coalesce(nullif(excluded.team_abbr,''),clubs.team_abbr),
                    current_league_slug=coalesce(nullif(clubs.current_league_slug,''),excluded.current_league_slug),
                    last_synced_utc=excluded.last_synced_utc""",
                    [(r[2],r[1],r[3],slug,1150+550*float(active[0] or .75),now.isoformat()) for r in rows])
        marks = ",".join("?" for _ in rows)
        c.execute(f"DELETE FROM league_tables WHERE league_slug=? AND season=? AND team_slug NOT IN ({marks})",
                  (slug, season, *(r[2] for r in rows)))
        c.execute("INSERT OR REPLACE INTO studio_standings_sync VALUES(?,?,?)",
                  (slug, season, now.isoformat()))
    return len(rows)


def sync_one(c, get, slug, season, now, *, paused=lambda: False):
    raw = get(f"leagues/{slug}/table/")
    previous = c.execute("SELECT sum(played) FROM league_tables WHERE league_slug=? AND season=?",
                         (slug, season)).fetchone()[0]
    completed = None
    if previous and sum(r[4] for r in parse(raw)) < previous and not paused():
        check = get(f"leagues/{slug}/matches/?status=complete&limit=30&offset=0")
        if isinstance(check, dict) and check.get("count") is not None:
            completed = int(check["count"])
    return publish(c, slug, season, raw, now, completed=completed)


def sync_due(c, get, *, paused=lambda: False, force=False, now=None, delay=.25):
    install(c)
    now = now or datetime.now(timezone.utc)
    result = dict(tables=0, deferred=0, errors=[])
    todo = c.execute("""SELECT l.league_slug,l.season FROM leagues l
        LEFT JOIN studio_standings_sync s ON s.slug=l.league_slug AND s.season=l.season
        WHERE l.sync_mode IN ('full_vod','stats_only') AND l.season<>''
        AND (? OR s.checked IS NULL OR s.checked<?)
        ORDER BY s.checked,l.league_slug""", (force, (now-timedelta(hours=2)).isoformat())).fetchall()
    for i, (slug, season) in enumerate(todo):
        if paused():
            result["deferred"] += len(todo)-i
            break
        if i and delay:
            time.sleep(delay)
        try:
            if sync_one(c, get, slug, season, now, paused=paused):
                result["tables"] += 1
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
            result["errors"].append(f"{slug} ({exc})")
    return result
