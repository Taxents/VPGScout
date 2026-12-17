"""Select public recording candidates from completed FC 27 lineups.

A registered stream makes a VOD eligible for screening. Neither a channel,
a scheduled kickoff nor an old club abbreviation proves that a game is on it.
"""
import argparse
from collections import defaultdict, Counter
from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import quote

from . import auto_queue as queue, vpg_handles
from .scouting_audit import DB, reader
from .scouting_form import GROUP, ROLES
from .scouting_sources import candidates


SQL = (Path(__file__).resolve().parents[1]/"siege-studio"/"src"/"scouting_sources.sql").read_text(encoding="utf8")


def eligible(c, ids=None):
    """Reuse the desktop's complete-fixture and unique-participant rules."""
    if ids is None:
        ids = [row[0] for row in c.execute("SELECT match_id FROM fixtures WHERE status='complete' AND is_forfeit=0")]
    return sorted({row[0] for row in c.execute(SQL, (json.dumps(list(ids)),))})


def lineup(c, ids):
    """Select by account and actual match side, including former clubs."""
    return list(c.execute("""
        SELECT p.match_id,p.vpg_user_id,p.username,p.team_name,p.position,f.kickoff_utc
        FROM player_matches p JOIN fixtures f USING(match_id)
        WHERE p.match_id IN (SELECT value FROM json_each(?))
          AND p.is_forfeit=0 AND p.team_name IN (f.home_team,f.away_team)
          AND f.is_forfeit=0 AND f.status='complete' AND julianday(f.kickoff_utc)<julianday('now')
        ORDER BY julianday(f.kickoff_utc) DESC, p.match_id DESC, p.vpg_user_id
    """, (json.dumps(list(ids)),)))


def lookups(c, ready, roles=("GK", "CDM"), *, max_age=24):
    """Prefer under-represented roles while rotating all 22 through the cache."""
    people = {}
    counts = Counter()
    preferred = set()
    for mid, uid, name, team, role, stamp in lineup(c, ready):
        if not name or type(uid) is not int or uid <= 0:
            continue
        people.setdefault(uid, (name, team))
        counts[uid] += 1
        if GROUP.get(role, role) in roles:
            preferred.add(uid)
    history = dict(c.execute("SELECT vpg_user_id, julianday('now')-julianday(fetched) FROM player_stream_checks"))
    due = (uid for uid in people if history.get(uid) is None or history[uid]*24 >= max_age)
    # A previously attempted, stale lookup follows an unseen account.
    order = sorted(due, key=lambda uid: (uid in history, uid not in preferred, -counts[uid], -(history.get(uid) or 0), uid))
    return [(u, *people[u]) for u in order]


def remember(c, actor, response, stamp):
    """Reject handles, redirects and renamed accounts that fail either ID check."""
    uid, name, team = actor
    if (type(uid) is not int or uid <= 0 or not name or not team
            or not isinstance(response, dict) or type(response.get("id")) is not int
            or response["id"] != uid or not isinstance(response.get("username"), str)
            or response["username"].strip().casefold() != name.strip().casefold()
            or "twitch" not in response):
        return "unmatched"
    raw = response["twitch"]
    login = queue.parse_twitch_login(raw)
    if raw not in (None, "") and not login:
        return "invalid"
    with c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        if not c.execute("""SELECT 1 FROM player_matches p JOIN fixtures f USING(match_id)
                WHERE p.vpg_user_id=? AND p.username=? AND p.team_name=? AND p.is_forfeit=0
                  AND p.team_name IN (f.home_team,f.away_team) AND f.status='complete' AND f.is_forfeit=0
                  AND julianday(f.kickoff_utc)<julianday('now')""", (uid, name, team)).fetchone():
            return "unmatched"
        # A scan may finish after another worker has already refreshed this account.
        saved = c.execute("""INSERT INTO player_stream_checks(vpg_user_id,twitch_login,fetched)
            VALUES(?,?,?) ON CONFLICT(vpg_user_id) DO UPDATE SET
            twitch_login=excluded.twitch_login,fetched=excluded.fetched
            WHERE coalesce(julianday(fetched),0)<=julianday(excluded.fetched)""", (uid, login, stamp))
        if not saved.rowcount:
            return "newer"
        if any(response.get(key) for key in vpg_handles.FIELDS):
            vpg_handles.cache_profile(c, uid, name, response)
        if login:
            c.execute("""INSERT OR IGNORE INTO twitch_channels
                (entity_type,entity_key,twitch_login,club_name,updated_utc) VALUES('PLAYER_ID',?,?,?,?)""",
                      (str(uid), login, team, stamp))
    return "linked" if login else "unlinked"


def refresh_profiles(c, ready, budget, guard, *, roles=("GK", "CDM"), fetch=None, wait=time.sleep):
    """Respect the provider's cooldown, including when a second process set it."""
    stats = Counter()
    fetch = fetch or queue.vpg_get
    for actor in lookups(c, ready, roles)[:max(0, budget)]:
        guard()
        if c.execute("SELECT 1 FROM vpg_cooldown WHERE id=1 AND retry_after>?", (time.time(),)).fetchone():
            stats["cooldown"] += 1
            break
        wait(.7)
        stamp = queue._iso(queue._now_utc())
        data = fetch("users/"+quote(actor[1], safe="")+"/", timeout=8, conn=c)
        if data is None:
            stats["unavailable"] += 1
            if stats["unavailable"] >= 4:
                break
            continue
        stats[remember(c, actor, data, stamp)] += 1
    return dict(stats)


def channels(c, ready):
    """Only confirmed lineup members or clubs may propose a broadcast."""
    return [r[0] for r in c.execute("""
        WITH games AS (SELECT * FROM fixtures WHERE match_id IN (SELECT value FROM json_each(?))),
        linked AS (
            SELECT t.twitch_login AS login FROM twitch_channels t JOIN games f
              ON ((t.entity_key=f.home_slug COLLATE NOCASE AND t.club_name=f.home_team) OR
                  (t.entity_key=f.away_slug COLLATE NOCASE AND t.club_name=f.away_team))
            WHERE t.entity_type='CLUB'
            UNION
            SELECT t.twitch_login FROM twitch_channels t
              JOIN player_matches p ON p.vpg_user_id=CAST(t.entity_key AS INTEGER)
              JOIN games f USING(match_id)
              LEFT JOIN player_stream_checks a ON a.vpg_user_id=p.vpg_user_id
            WHERE t.entity_type='PLAYER_ID' AND CAST(p.vpg_user_id AS TEXT)=t.entity_key
              AND p.is_forfeit=0 AND p.team_name=t.club_name AND p.team_name IN (f.home_team,f.away_team)
              AND (a.vpg_user_id IS NULL OR a.twitch_login=t.twitch_login COLLATE NOCASE)
            UNION
            SELECT t.twitch_login FROM twitch_channels t
              JOIN games f ON (t.club_name=f.home_team OR t.club_name=f.away_team)
              LEFT JOIN player_stream_checks a ON CAST(a.vpg_user_id AS TEXT)=t.entity_key
            WHERE t.entity_type='PLAYER_ID'
              AND (a.vpg_user_id IS NULL OR a.twitch_login=t.twitch_login COLLATE NOCASE)
              AND NOT EXISTS (
                  SELECT 1 FROM twitch_channels c2
                  WHERE c2.entity_type='CLUB' AND c2.club_name=t.club_name
              )
        )
        SELECT lower(login) FROM linked l
        WHERE NOT EXISTS (SELECT 1 FROM twitch_channels s WHERE s.twitch_login=l.login COLLATE NOCASE
                          AND julianday(s.sub_only_until_utc)>julianday('now'))
        GROUP BY lower(login) ORDER BY lower(login)""", (json.dumps(list(ready)),))]


def refresh_catalogue(c, logins, budget, guard, *, max_age=6, fetch=None, wait=time.sleep):
    """Store only public archive metadata. Preserve prior evidence on a failed fetch."""
    stats = Counter()
    fetch = fetch or queue.twitch_user_vods
    if not budget:
        return {}
    history = dict(c.execute("SELECT lower(login),julianday('now')-julianday(fetched) FROM vod_catalogue"))
    pending = {login for login in logins if login and queue.parse_twitch_login(login) == login
               and (history.get(login) is None or history[login]*24 >= max_age)}
    order = sorted(pending, key=lambda login: (login in history, -(history.get(login) or 0), login))
    for login in order[:max(0, budget)]:
        guard()
        if c.execute("""SELECT 1 FROM twitch_channels WHERE twitch_login=? COLLATE NOCASE
                      AND julianday(sub_only_until_utc)>julianday('now')""", (login,)).fetchone():
            continue
        wait(.95)
        stamp = queue._iso(queue._now_utc())
        try:
            videos = fetch(login, first=50)
        except RuntimeError as err:
            if str(err) == "TWITCH_RATE_LIMIT":
                stats["limited"] += 1
                break
            stats["unavailable"] += 1
            if stats["unavailable"] >= 4:
                break
            continue
        if (not isinstance(videos, list) or any(not isinstance(v, dict) or
                not re.fullmatch(r"[0-9]{1,16}", str(v.get("id"))) or
                not isinstance(v.get("createdAt"), str) or type(v.get("lengthSeconds")) is not int
                for v in videos)):
            stats["invalid"] += 1
            continue
        payload = [{k: v.get(k) for k in ("id", "title", "createdAt", "lengthSeconds", "game")} for v in videos]
        with c:
            changed = c.execute("""INSERT INTO vod_catalogue(login,fetched,payload) VALUES(?,?,?)
                ON CONFLICT(login) DO UPDATE SET fetched=excluded.fetched,payload=excluded.payload
                WHERE coalesce(julianday(fetched),0)<=julianday(excluded.fetched)""",
                                (login, stamp, json.dumps(payload, allow_nan=False)))
            stats["refreshed" if changed.rowcount else "newer"] += 1
    return dict(stats)


def supporters(c, mid):
    """A channel can be shared. Ambiguous owners get no role preference."""
    owners = defaultdict(set)
    for login, uid, position in c.execute("""
        SELECT lower(t.twitch_login),p.vpg_user_id,p.position
        FROM player_matches p JOIN twitch_channels t
          ON t.entity_type='PLAYER_ID' AND CAST(p.vpg_user_id AS TEXT)=t.entity_key
        LEFT JOIN player_stream_checks a ON a.vpg_user_id=p.vpg_user_id
        WHERE p.match_id=? AND p.is_forfeit=0 AND p.team_name=t.club_name
          AND (a.vpg_user_id IS NULL OR a.twitch_login=t.twitch_login COLLATE NOCASE)""", (mid,)):
        owners[login].add((uid, GROUP.get(position, position)))
    return {login: next(iter(items)) for login, items in owners.items() if len(items) == 1}


def ranked_views(db, mid, roles=("GK", "CDM")):
    with closing(reader(db)) as c:
        owners = supporters(c, mid)
        permissible = set(channels(c, [mid]))
    views = []
    for item in candidates(db, mid):
        login = item["login"].lower()
        if login not in permissible:
            continue
        uid, role = owners.get(login, (None, None))
        views.append(dict(item, owner=uid, role=role))
    return sorted(views, key=lambda x: (x["length"]-x["estimate"] < 900,
                   x["role"] not in roles, x["owner"] is None, x["vod"]))


def proposals(db, roles=("GK", "CDM")):
    """Coverage planning, never an identity feature or player assessment."""
    from .scouting_refresh import digest
    registered = {}
    seen = Counter()
    for path in (db.parent/"scouting-evidence").glob("*/refresh.json"):
        try:
            rec = json.loads(path.read_bytes())
            stats = path.parent/"insights.json"
            if rec.get("staging_only") or digest(stats) != rec["files"]["insights.json"]:
                continue
            data = json.loads(stats.read_bytes())
            mid = data["fixture"]
            if (rec["fixture"] != mid or str(mid) != path.parent.name
                    or data["revision"] != rec["revision"] or len(data["players"]) != 22):
                continue
            group = {(int(k), GROUP.get(p["role"], p["role"])) for k, p in data["players"].items()}
            seen.update(group)
            registered[mid] = str(data["vod"])
        except (OSError, KeyError, TypeError, ValueError):
            continue
    report = []
    with closing(reader(db)) as c:
        ids = eligible(c)
        members = defaultdict(list)
        for mid, uid, _, _, role, _ in lineup(c, ids):
            members[mid].append((uid, GROUP.get(role, role)))
        linked = {row["match_id"] for row in c.execute(SQL, (json.dumps(ids),)) if row["vod"]}
    for mid in sorted(linked):
        known = [(uid, role) for uid, role in members[mid] if seen[uid, role] > int(mid in registered)]
        target = [u for u, role in known if role in roles]
        for view in ranked_views(db, mid, roles):
            if view["vod"] == registered.get(mid):
                continue
            report.append(dict(fixture=mid, alternative=mid in registered, repeat=len(known),
                               target=sorted(target), **view))
    return sorted(report, key=lambda x: (x["alternative"], x["role"] not in roles,
                  -len(x["target"]), -x["repeat"], x["fixture"], x["vod"]))


def discover(c, ids, guard, accounts=6, archives=6, roles=("GK", "CDM")):
    ready = eligible(c, ids)
    profiles = refresh_profiles(c, ready, accounts, guard, roles=roles)
    # A cached channel can predate today's archive or cover only its opening.
    # Check fresh matchdays again after five minutes. Older VODs keep the
    # normal six-hour cache. All requests still share the rate-limit guard.
    recent = bool(ready and c.execute("""SELECT 1 FROM fixtures
        WHERE match_id IN (SELECT value FROM json_each(?))
          AND julianday(kickoff_utc) BETWEEN julianday('now','-4 hours') AND julianday('now')
        LIMIT 1""", (json.dumps(ready),)).fetchone())
    inventory = refresh_catalogue(c, channels(c, ready), archives, guard, max_age=5/60 if recent else 6)
    return dict(eligible=len(ready), profiles=profiles, catalogue=inventory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--role", action="append", choices=sorted(ROLES))
    parser.add_argument("--accounts", type=int, default=0, choices=range(501), metavar="N")
    parser.add_argument("--archives", type=int, default=0, choices=range(201), metavar="N")
    parser.add_argument("--fixture", type=int, action="append")
    parser.add_argument("--limit", type=int, default=20)
    options = parser.parse_args()
    roles = tuple(options.role or ("GK", "CDM"))
    summary = {}
    if not options.db.is_file():
        parser.error("no scouting database")
    if options.accounts or options.archives:
        from .scouting_name_scan import guard
        guard()
        with closing(sqlite3.connect(options.db, timeout=10)) as c:
            queue.ensure_auto_queue_schema(c)
            summary = discover(c, options.fixture, guard, options.accounts, options.archives, roles)
    plan = [r for r in proposals(options.db, roles) if not options.fixture or r["fixture"] in options.fixture]
    print(json.dumps(dict(**summary, views=len(plan), fixtures=len({r["fixture"] for r in plan}),
                          plan=plan[:max(0, options.limit)]), indent=2))


if __name__ == "__main__":
    main()
