"""Public VPG player and club imports. All requests precede the write lock.

The full fixture is authoritative. A player history may fill a missing
appearance, but cannot undo a lineup correction or give a renamed account a
second appearance. Only public gaming fields cross the SQL/IPC boundary.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from urllib.parse import quote

from ..store import table, write
from .taxonomy import norm_pos_group

COUNTERS = ("goals", "assists", "shots", "passes_made", "tackles_made", "interceptions",
            "possession_won", "saves", "clean_sheet", "red_card")


def clean(x, size=160):
    if not isinstance(x, str):
        return ""
    x = x.strip()
    return x if len(x) <= size and x.isprintable() else ""


def identifier(x):
    if isinstance(x, str) and x.isascii() and x.isdecimal() and len(x) <= 19:
        x = int(x)
    return x if type(x) is int and 0 < x < 2**63 else None


def count(x, key=""):
    if isinstance(x, bool):
        return int(x) if key in ("clean_sheet", "red_card") else None
    if isinstance(x, str) and x.isascii() and x.isdecimal() and len(x) <= 10:
        x = int(x)
    if type(x) is float and x.is_integer():
        x = int(x)
    return x if type(x) is int and 0 <= x < 2**31 else None


def rating(x):
    if type(x) not in (str, float, int):
        return None
    try:
        n = float(x)
        return n if math.isfinite(n) and 0 <= n <= 10 else None
    except (ValueError, OverflowError):
        return None


def segment(x):
    text = clean(x)
    if not text or text in (".", "..") or any(c in text for c in "/\\"):
        raise ValueError("Invalid public VPG identifier")
    return quote(text, safe="")


def complete(raw):
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("results"), list):
        rows = raw["results"]
        if (raw.get("next") is None and raw.get("previous") is None
                and count(raw.get("count", len(rows))) == len(rows)):
            return rows
    raise ValueError("Incomplete VPG response")


def now():
    return datetime.now(timezone.utc).isoformat()


def owners(c, handle):
    return {r[0] for r in c.execute("""SELECT vpg_user_id FROM player_meta
        WHERE username=?1 COLLATE NOCASE UNION SELECT vpg_user_id FROM player_matches
        WHERE username=?1 COLLATE NOCASE UNION SELECT vpg_user_id FROM studio_aliases
        WHERE handle=?1 COLLATE NOCASE""", (handle,)) if r[0] and r[0] > 0}


def alias(c, uid, name, slug, stamp, origin):
    c.execute("""INSERT INTO studio_aliases VALUES(?1,?2,?3,?4,?4,?5)
        ON CONFLICT(vpg_user_id,handle,team_slug,origin) DO UPDATE SET
        last_seen=coalesce(max(last_seen,excluded.last_seen),excluded.last_seen)""",
        (uid, name, slug, stamp, origin))


def public_handles(raw):
    """Ignore partial profiles. A missing field is not an explicit unlink."""
    from siege_ai_v2.vpg_handles import FIELDS, clean as gaming_name
    if not isinstance(raw, dict) or not all(k in raw for k in FIELDS):
        return None
    fields = {}
    for key in FIELDS:
        value = raw[key]
        # A null or empty field is an explicit unlink. A malformed response
        # must not erase the other cached platforms or reset their age.
        if value is not None and not isinstance(value, str):
            return None
        fields[key] = gaming_name(value)
        if value and value.strip() and fields[key] is None:
            return None
    return fields


def current_handles(c, roster):
    """Return only fresh cache entries bound to both fields of the fixture account.

    An old username can be recycled, including after an unavailable refresh.
    Keep the old row on disk while withholding it from this match's reader.
    """
    users = {p[0]: p[1].casefold() for p in roster if p[1]}
    if not users or not table(c, "vod_gaming_handles"):
        return {}
    marks = ",".join("?" for _ in users)
    rows = c.execute(f"""SELECT vpg_user_id,username,xbox,psn,origin
        FROM vod_gaming_handles WHERE vpg_user_id IN ({marks})
        AND datetime(checked_utc)>datetime('now','-7 days')
        AND datetime(checked_utc)<=datetime('now')""", list(users))
    return {uid: names for uid, name, *names in rows
            if isinstance(name, str) and name.casefold() == users[uid]
            and not owners(c,name)-{uid}}


def save_handles(c,uid,name,fields):
    if fields is None:
        return
    from siege_ai_v2.vpg_handles import install,cache_profile
    install(c)
    cache_profile(c,uid,name,dict(fields,id=uid,username=name))


def fixture_handles(c, get, mid, revision):
    """Warm the fixture's public gaming handles during source transfer.

    Do not merge a validation database, guess a login from a display name,
    or store unrelated fields from a profile. Failed reads leave the previous
    cache unchanged. All successful reads share a short roster-checked commit.
    """
    from ..store import context
    ctx = context(c,mid)
    if ctx["sha"]!=revision:
        raise ValueError("Stale VPG roster")
    recent = current_handles(c, ctx["roster"])
    pending = []
    failures = 0
    for uid,name,*_ in ctx["roster"]:
        if not name or uid in recent or owners(c,name)-{uid}:
            continue
        if failures>=2:
            break
        try:
            route = "users/" + segment(name) + "/"
        except ValueError:
            continue
        try:
            raw = get(route)
        except InterruptedError:
            raise
        except OSError:
            # The profile is optional. Preserve successful, independent
            # responses and stop asking after the normal failure budget.
            raw = None
        fields = public_handles(raw)
        if fields is None:
            failures += 1
            continue
        if identifier(raw.get("id"))!=uid or clean(raw.get("username")).casefold()!=name.casefold():
            continue
        pending.append((uid,name,fields))
    updated = 0
    if pending:
        with write(c):
            if context(c,mid)["sha"]!=revision:
                raise ValueError("VPG roster changed before saving gaming handles")
            for uid,name,fields in pending:
                if not owners(c,name)-{uid}:
                    save_handles(c,uid,name,fields)
                    updated+=1
    return updated


def metadata(c, uid, handle, stamp, *, nationality="", position="", image="", gaming=None,
             club=None, joined="", twitch="", seasons=None, medals=None):
    if owners(c, handle) - {uid}:
        raise ValueError("This handle has conflicting VPG account IDs")
    current = c.execute("""SELECT username FROM player_meta WHERE username=? COLLATE NOCASE""",
                        (handle,)).fetchall()
    if len(current) > 1:
        raise ValueError("Ambiguous VPG account casing")
    key = current[0][0] if current else handle
    save_handles(c,uid,handle,gaming)
    c.execute("""INSERT INTO player_meta(username,vpg_user_id,hydrated_utc)
        VALUES(?,?,?) ON CONFLICT(username) DO UPDATE SET vpg_user_id=excluded.vpg_user_id""",
        (key, uid, stamp))
    fields = dict(nationality=nationality, image_id=image, declared_pos=position,
                  date_joined=joined, twitch_login=twitch)
    fields = {k: v for k, v in fields.items() if v}
    if club is not None:
        fields.update(active_club=club[0], active_club_slug=club[1])
    if seasons is not None:
        fields.update(seasons_json=json.dumps(seasons))
    if medals is not None:
        fields.update(medals_json=json.dumps(medals, ensure_ascii=False))
    if seasons is not None or club is not None:
        fields.update(hydrated_utc=stamp)
    if fields:
        assignments = ",".join(k + "=?" for k in fields)
        c.execute(f"UPDATE player_meta SET {assignments} WHERE username=?", (*fields.values(), key))
    if nationality and table(c, "player_ratings"):
        c.execute("""UPDATE player_ratings SET nationality=? WHERE username=? COLLATE NOCASE
            AND coalesce(nationality,'')=''""", (nationality, key))


def store_contracts(c, slug, name, raw):
    signed, teams, users, handles = [], set(), set(), set()
    for row in complete(raw):
        if not isinstance(row, dict) or not clean(row.get("status")):
            raise ValueError("Unconfirmed contract state")
        if clean(row.get("status")).casefold() != "active":
            continue
        uid, tid = identifier(row.get("user_id")), identifier(row.get("team_id"))
        handle, reported_slug = clean(row.get("username")), clean(row.get("team_slug"))
        if (not uid or not tid or not handle or uid in users or handle.casefold() in handles
                or reported_slug and reported_slug.casefold() != slug.casefold()):
            raise ValueError("Inconsistent VPG roster")
        signed.append((uid, handle, norm_pos_group(clean(row.get("position"))),
                       clean(row.get("nationality"), 32).upper(), clean(row.get("avatar"))))
        teams.add(tid)
        users.add(uid)
        handles.add(handle.casefold())
    if not slug or not name or len(teams) != 1:
        raise ValueError("No complete active roster")
    tid, stamp = teams.pop(), now()
    with write(c):
        prior = c.execute("""SELECT team_slug,vpg_team_id FROM studio_club_ids
             WHERE team_slug=? COLLATE NOCASE OR vpg_team_id=?""", (slug, tid)).fetchall()
        if prior and (len(prior) != 1 or prior[0][0].casefold() != slug.casefold() or prior[0][1] != tid):
            raise ValueError("VPG club ID conflict")
        if not prior:
            c.execute("INSERT INTO studio_club_ids VALUES(?,?)", (slug, tid))
        c.execute("DELETE FROM studio_references WHERE kind='contract' AND owner=? COLLATE NOCASE", (slug,))
        c.execute("DELETE FROM club_contracts WHERE team_slug=? COLLATE NOCASE", (slug,))
        for uid, handle, pos, nat, image in signed:
            c.execute("""INSERT INTO club_contracts
                (team_slug,team_name,username,status,position,nationality,avatar_id,updated_utc)
                VALUES(?,?,?,'active',?,?,?,?)""", (slug, name, handle, pos, nat, image, stamp))
            alias(c, uid, handle, slug, stamp, "contract")
            c.execute("INSERT INTO studio_references VALUES('contract',?1,?2,?2,?3,'linked')",
                      (slug, handle, uid))
            if owners(c, handle) == {uid}:
                metadata(c, uid, handle, stamp, nationality=nat, position=pos,
                         image=image, club=(name, slug))
    return [(u, name) for u, name, *_ in signed]


def appearance(c, uid, handle, season, row):
    mid = identifier(row.get("match_id"))
    if not mid or ("user_id" in row and identifier(row["user_id"]) != uid):
        return 0
    if c.execute("""SELECT 1 FROM player_matches WHERE match_id=?
            AND (username=? COLLATE NOCASE OR vpg_user_id=?)""", (mid, handle, uid)).fetchone():
        return 0
    fixture = c.execute("""SELECT season,league_slug,kickoff_utc,data_synced,is_forfeit,
        home_team,away_team,home_slug,away_slug,home_score,away_score,home_formation,away_formation,status
        FROM fixtures WHERE match_id=?""", (mid,)).fetchone()
    team, slug = clean(row.get("team_name")), clean(row.get("team_slug"))
    stamp, league, opp, formation, result = "", "", "", "", ""
    gf = ga = None
    forfeit = any(str(row.get(k)).lower() in ("1", "true") for k in ("forfeit", "is_forfeit"))
    if fixture:
        if (fixture[3] or fixture[13] != "complete"
                or fixture[0] and fixture[0].upper() != season):
            return 0
        sides = [i for i in (0, 1) if team and team.casefold() == clean(fixture[5+i]).casefold()]
        if len(sides) != 1:
            return 0
        i = sides[0]
        if slug and fixture[7+i] and slug.casefold() != fixture[7+i].casefold():
            return 0
        league, stamp = fixture[1] or "", (fixture[2] or "")[:10]
        team, slug, opp, formation = fixture[5+i], fixture[7+i] or slug, fixture[6-i], fixture[11+i] or ""
        gf, ga = count(fixture[9+i]), count(fixture[10-i])
        forfeit |= bool(fixture[4])
        if gf is not None and ga is not None:
            result = "W" if gf > ga else "L" if ga > gf else "D"
    pos = clean(row.get("position"))
    idx = count(row.get("position_idx"))
    values = (mid, handle, uid, season, league, stamp, team, slug, opp, formation,
              gf, ga, result, pos, idx if idx is not None else -1, norm_pos_group(pos),
              rating(row.get("match_rating")), *(count(row.get(k), k) for k in COUNTERS), int(forfeit))
    return c.execute("""INSERT INTO player_matches(
        match_id,username,vpg_user_id,season,league_slug,match_date,team_name,team_slug,opponent,
        team_formation,team_gf,team_ga,team_result,position,position_idx,position_group,match_rating,
        goals,assists,shots,passes_made,tackles_made,interceptions,possession_won,saves,clean_sheet,
        red_card,is_forfeit) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT DO NOTHING""", values).rowcount


def read_user(c, get, name, expected=None):
    raw = get("users/" + segment(name) + "/")
    if not isinstance(raw, dict):
        raise ValueError("VPG profile unavailable")
    uid, handle = identifier(raw.get("id")), clean(raw.get("username"))
    if not uid or not handle or expected and expected != uid:
        raise ValueError("Cannot verify VPG account")
    prior = owners(c, name)
    if prior - {uid} or (name.casefold() != handle.casefold() and prior != {uid}):
        raise ValueError("Unconfirmed VPG rename")
    if owners(c, handle) - {uid}:
        raise ValueError("VPG handle is ambiguous")
    fields = dict(nationality=clean(raw.get("nationality"), 32).upper(),
                  position=norm_pos_group(clean(raw.get("position"))), image=clean(raw.get("image_id")),
                  joined=clean(raw.get("date_joined"))[:10], twitch=clean(raw.get("twitch")),
                  gaming=public_handles(raw))
    return uid, handle, fields


def read_history(get, path, uid, limit):
    raw = get(path + "seasons/")
    if raw is None:
        return None, []
    seasons = complete(raw)
    ids = {identifier(s) for s in seasons}
    if any(n is None or n > 9999 for n in ids):
        raise ValueError("Cannot verify VPG seasons")
    seasons = sorted(ids, reverse=True)
    by_mid = {}
    for number in seasons[:limit]:
        raw = get(path + f"match_data/?season={number}")
        if raw is None:
            continue
        for row in complete(raw):
            if not isinstance(row, dict):
                raise ValueError("Malformed appearance")
            mid = identifier(row.get("match_id"))
            if not mid:
                continue
            if "user_id" in row and identifier(row["user_id"]) != uid:
                raise ValueError("Appearance belongs to another account")
            label = f"S{number}"
            if row.get("season") is not None and str(row["season"]).upper() not in (str(number), label):
                raise ValueError("Season mismatch")
            if mid in by_mid and by_mid[mid] != (label, row):
                raise ValueError("Conflicting appearance rows")
            by_mid[mid] = (label, row)
    return seasons, list(by_mid.values())


def active_team(raw, uid):
    if raw is None:
        return None
    teams = set()
    for ct in complete(raw):
        if not isinstance(ct, dict) or not clean(ct.get("status")):
            return None
        if "user_id" in ct and identifier(ct["user_id"]) != uid:
            raise ValueError("Contract belongs to another account")
        if clean(ct["status"]).casefold() == "active":
            name, slug = clean(ct.get("team_name")), clean(ct.get("team_slug"))
            if not name or not slug:
                return None
            teams.add((name, slug))
    # A multi-league player may have several active contracts. Never pick the first.
    return ("", "") if not teams else next(iter(teams)) if len(teams) == 1 else None


def profile(c, get, name, limit, expected=None):
    uid, handle, fields = read_user(c, get, name, expected)
    path = "users/" + segment(handle) + "/"
    club = active_team(get(path + "contracts/"), uid)
    seasons, games = read_history(get, path, uid, limit)
    stamp = now()
    with write(c):
        if owners(c, name) - {uid}:
            raise ValueError("VPG account changed during refresh")
        metadata(c, uid, handle, stamp, **fields, club=club, seasons=seasons)
        alias(c, uid, handle, club[1] if club else "", stamp, "player_meta")
        saved = sum(appearance(c, uid, handle, season, row) for season, row in games)
    return handle, saved


def public_medals(raw, uid):
    medals = []
    for m in complete(raw):
        if not isinstance(m, dict) or not clean(m.get("name")):
            continue
        if "user_id" in m and identifier(m["user_id"]) != uid:
            raise ValueError("Medal belongs to another account")
        medals.append(dict(id=identifier(m.get("id")) or 0, name=clean(m["name"]),
                           image_id=clean(m.get("image_id")), awarded_at=clean(m.get("awarded_at"))[:10],
                           **{key: count(m.get(key)) or 0 for key in ("season", "wins", "draws", "losses")}))
    return medals


def dispatch(c, params, get):
    if c.in_transaction:
        raise RuntimeError("Cannot contact VPG while holding a transaction")
    action = params.get("action")
    name = clean(params.get("username"))
    if action == "fixture_handles":
        return fixture_handles(c,get,identifier(params.get("mid")),params.get("roster_sha"))
    if action == "profile":
        return profile(c, get, name, min(count(params.get("max_seasons", 4)) or 0, 20))
    if action in ("contracts", "roster", "logo"):
        slug = clean(params.get("slug"))
        path = "teams/" + segment(slug) + "/"
        if action == "logo":
            raw = get(path)
            if not isinstance(raw, dict):
                return ""
            logo, reported = clean(raw.get("logo_id")), clean(raw.get("slug") or raw.get("team_slug"))
            if not logo or reported and reported.casefold() != slug.casefold():
                return ""
            with write(c):
                known = c.execute("SELECT vpg_team_id FROM studio_club_ids WHERE team_slug=?", (slug,)).fetchone()
                if known and "id" in raw and identifier(raw["id"]) != known[0]:
                    raise ValueError("VPG club ID conflict")
                c.execute("UPDATE clubs SET logo_id=? WHERE team_slug=? COLLATE NOCASE", (logo, slug))
            return logo
        row = c.execute("SELECT team_name FROM clubs WHERE team_slug=? COLLATE NOCASE", (slug,)).fetchone()
        club = clean(row[0] if row else None) or clean(params.get("name")) or slug
        signed = store_contracts(c, slug, club, get(path + "contracts/"))
        if action == "contracts":
            return [handle for _, handle in signed]
        saved = 0
        for uid, handle in signed[:min(50, count(params.get("max_players", 22)) or 0)]:
            try:
                profile(c, get, handle, 3, uid)
            except ValueError:
                continue
            saved += 1
        return saved
    if action == "enrich":
        names = params.get("players")
        if not isinstance(names, list):
            raise ValueError("Expected player list")
        updated = []
        for handle in dict.fromkeys(clean(x) for x in names[:100]):
            try:
                uid, canonical, fields = read_user(c, get, handle)
                nat, image = fields["nationality"], fields["image"]
                if not nat and not image:
                    continue
                with write(c):
                    metadata(c, uid, canonical, now(), nationality=nat, image=image, gaming=fields['gaming'])
                updated.append(nat)
            except ValueError:
                continue
        return updated
    if action in ("avatar", "medals"):
        uid, handle, fields = read_user(c, get, name)
        medals = None
        if action == "medals":
            medals = public_medals(get("users/" + segment(handle) + "/medals/"), uid)
        with write(c):
            metadata(c, uid, handle, now(), image=fields["image"], medals=medals, gaming=fields["gaming"])
        return fields["image"] if medals is None else medals[:12]
    raise ValueError("Unknown VPG operation")


class Provider:
    """One HTTP session per worker, serialized with matchday sync and scans."""
    def __init__(self):
        from siege_ai_v2 import auto_queue, scouting_feed
        self.session = scouting_feed.Session(None, auto_queue.VPG_HEADERS, auto_queue.vpg_get)

    def close(self):
        self.session.close()

    def request(self, c, params, paused):
        from siege_ai_v2.scouting_feed import cooling
        def get(path):
            if paused.is_set():
                raise RuntimeError("VPG sync is paused")
            if c.in_transaction:
                raise RuntimeError("Unexpected transaction during VPG request")
            result = self.session(path)
            if result is None and cooling(c):
                raise RuntimeError("VPG is cooling down. Try again later.")
            if paused.is_set():
                raise RuntimeError("VPG sync is paused")
            return result
        self.session.db = c
        try:
            return dispatch(c, params, get)
        finally:
            self.session.db = None
