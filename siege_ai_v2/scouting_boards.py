"""Fetch complete VPG category tables. A page is never a season total.

The public endpoint caps pages at 30 and supplies different fields on each
leaderboard. Preserve missing fields, team stints, ranks and category scopes.
The legacy table remains a compatibility view of the best row per handle.
"""
import json
import math
from datetime import datetime, timezone
from urllib.parse import quote

POSITION = dict(top_gk="GK", top_cb="CB", top_fb="FB", top_cdm="CDM", top_cam="CAM",
                top_wingers="WM", top_strikers="ST")
COUNTERS = ("goals", "assists", "tackles_made", "passes_made", "interceptions",
            "saves", "clean_sheet", "red_card", "shots", "possession_won",
            "standing_tackles", "sliding_tackles", "yellow_card")
RATES = ("save_success", "pass_accuracy", "dribble_success", "tackle_success")
CATEGORIES = ("highest_rated", "top_scorer", "top_assist", *POSITION)


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS studio_board_snapshots(
        league_slug TEXT, season TEXT, category TEXT, observed TEXT NOT NULL,
        size INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID""")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_board_rows(
        league_slug TEXT, season TEXT, category TEXT, rank_pos INTEGER,
        username TEXT NOT NULL, team_slug TEXT NOT NULL, team_name TEXT NOT NULL,
        nationality TEXT NOT NULL, matches_played INTEGER NOT NULL,
        points REAL NOT NULL, rating_sum REAL, metrics TEXT NOT NULL,
        PRIMARY KEY(league_slug,season,category,rank_pos)) WITHOUT ROWID""")
    c.execute("""CREATE INDEX IF NOT EXISTS studio_board_handle
                 ON studio_board_rows(lower(username),season,league_slug)""")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_board_coverage(
        league_slug TEXT, season TEXT, category TEXT, expected INTEGER NOT NULL,
        observed INTEGER NOT NULL, PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID""")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_board_attempts(
        league_slug TEXT, season TEXT, category TEXT, started TEXT NOT NULL,
        retry_after TEXT NOT NULL, problem TEXT NOT NULL,
        PRIMARY KEY(league_slug,season,category)) WITHOUT ROWID""")


def number(n, *, count=False, optional=False):
    if optional and n is None:
        return None
    if isinstance(n, bool) or not isinstance(n, (int, float, str)):
        raise ValueError("Invalid leaderboard number")
    v = float(n)
    if not math.isfinite(v) or abs(v) > 2147483647 or count and (not v.is_integer() or v < 0):
        raise ValueError("Invalid leaderboard counter")
    return int(v) if count else v


def parse(entry):
    if not isinstance(entry, dict):
        raise ValueError("Invalid leaderboard row")
    def clean(key):
        value = entry.get(key) or ""
        if not isinstance(value, str) or len(value) > 250 or any(ord(ch)<32 for ch in value):
            raise ValueError("Invalid leaderboard label")
        return value.strip()
    username = clean("username")
    if not username:
        raise ValueError("Missing leaderboard account")
    games = number(entry.get("matches_played"), count=True)
    total = number(entry.get("match_rating"), optional=True)
    if total is not None and not 0 <= total <= 10 * games + 0.00001:
        raise ValueError("Invalid cumulative grade")
    metrics = {k: number(entry[k], count=k in COUNTERS)
               for k in (*COUNTERS, *RATES) if entry.get(k) is not None}
    return (username, clean("team_slug"), clean("team_name"), clean("user_nationality"),
            games, number(entry["points"]), total, metrics)


class BoardRows(list):
    """Unique observations and their positions in the provider's ranking."""
    def __init__(self, values, expected, ranks):
        super().__init__(values)
        self.expected, self.ranks = expected, ranks


def fetch(get, slug, category, *, matches=None):
    from collections import Counter, defaultdict
    if category not in CATEGORIES:
        raise ValueError("Unknown board")
    path = f"leagues/{quote(slug,safe='')}/leaderboard/?leaderboard={category}&limit=30"
    ordered, seen, size = [], {}, None
    groups = defaultdict(list)
    ambiguous = set()

    def page(offset, overlap=False):
        nonlocal size
        reply = get(f"{path}&offset={offset}")
        if not isinstance(reply, dict) or not isinstance(reply.get("data"), list):
            raise ValueError("Unavailable leaderboard")
        count = number(reply.get("count"), count=True)
        if count > 100000 or size is not None and size != count:
            raise ValueError("Leaderboard changed during request")
        size = count
        if not reply["data"] and offset < size or offset+len(reply["data"]) > size:
            raise ValueError("Incomplete leaderboard")
        chunk = set()
        for i, entry in enumerate(reply["data"], offset):
            row = parse(entry)
            key, score = (row[0].casefold(), row[1] or row[2]), row[5]
            if key in chunk:
                raise ValueError("Repeated account within a page")
            if key in seen and seen[key] != row:
                old = seen[key]
                # Different cache dates can show the same points with a
                # different game count. Only the matching overall sample
                # may supply a total. A different score invalidates pagination.
                if (category not in ("top_scorer","top_assist") or
                        old[:4] != row[:4] or old[5:] != row[5:]):
                    raise ValueError("Conflicting leaderboard rows")
                official = (matches or {}).get(key)
                if old[4] != official and row[4] != official:
                    ambiguous.add(key)
                elif row[4] == official:
                    groups[score].remove(old)
                    groups[score].append(row)
                    seen[key] = row
                    ambiguous.discard(key)
            chunk.add(key)
            if overlap:
                if ordered[i] != score:
                    raise ValueError("Leaderboard changed during repair")
            else:
                if ordered and score > ordered[-1]:
                    raise ValueError("Leaderboard is not sorted")
                ordered.append(score)
            if key not in seen:
                groups[score].append(row)
                seen[key] = row

    while size is None or len(ordered) < size:
        page(len(ordered))
    # VPG sorts by points with an unstable order within ties. Keep the
    # published rank for the whole tie. An offset centered on the boundary
    # recovers short ties. Large ties can remain partially observed.
    counts = Counter(ordered)
    start, visited = {}, set(range(0, size, 30))
    for i, score in enumerate(ordered):
        start.setdefault(score, i)
    for score, count in counts.items():
        low = start[score]
        if len(groups[score]) < count:
            offsets = [low + (count-30)//2] if count <= 30 else list(range(low, low+count, 23))
            if score == 0 and count > 100:
                offsets = []  # No rank change and no claim about unseen zeros.
            for offset in offsets:
                if len(groups[score]) >= count:
                    break
                offset = max(0, min(size-30, offset))
                if offset not in visited:
                    page(offset, True)
                    visited.add(offset)
        if len(groups[score]) > count:
            raise ValueError("Leaderboard changed within a tie")
    values, ranks = [], []
    for score, count in counts.items():
        if len(groups[score]) > count:
            raise ValueError("Leaderboard changed within a tie")
        if count > 1 and len(groups[score]) == 1 and len(ordered) == count:
            raise ValueError("Repeated leaderboard page")
        batch = [r for r in groups[score] if (r[0].casefold(),r[1] or r[2]) not in ambiguous]
        values.extend(batch)
        ranks.extend([start[score]+1] * len(batch))
    # Never infer a zero for a player hidden by a long tie. All rows here
    # are direct observations. Coverage is recorded beside each snapshot.
    if size and len(values) < min(30, size):
        raise ValueError("Insufficient unique leaderboard rows")
    return BoardRows(values, size, ranks)


def publish(c, slug, season, cat, rows, observed):
    """Atomic replacement. Leave the last complete table on transport failure."""
    key = (slug, season, cat)
    with c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        install(c)
        previous = c.execute("""SELECT observed,size FROM studio_board_snapshots
                    WHERE league_slug=? AND season=? AND category=?""", key).fetchone()
        if previous and previous[0] >= observed:
            return False
        if not rows and (previous and previous[1] or c.execute("""SELECT 1 FROM vpg_leaderboards
                WHERE league_slug=? AND season=? AND category=? LIMIT 1""", key).fetchone()):
            raise ValueError("Empty refresh of a populated table")
        expected = getattr(rows, "expected", len(rows))
        if expected != len(rows) and previous and previous[1] > len(rows):
            raise ValueError("A less complete refresh cannot replace a larger table")
        c.execute("INSERT OR REPLACE INTO studio_board_coverage VALUES(?,?,?,?,?)",
                  (*key, expected, len(rows)))
        for table in ("studio_board_rows", "vpg_leaderboards", "studio_board_attempts"):
            c.execute(f"DELETE FROM {table} WHERE league_slug=? AND season=? AND category=?", key)
        current, legacy = [], {}
        for rank, (name, team, club, nat, n, pts, total, metrics) in enumerate(rows, 1):
            shown = rows.ranks[rank-1] if hasattr(rows, "ranks") else rank
            metrics = {**metrics, "_rank": shown}
            current.append((*key, rank, name, team, club, nat, n, pts, total,
                            json.dumps(metrics, separators=(",", ":"), sort_keys=True, allow_nan=False)))
            legacy.setdefault(name.casefold(), (*key, shown, name, nat, club, team,
                              POSITION.get(cat, ""), pts, n, round(total/n, 2) if n and total else 0,
                              *(metrics.get(k, 0) for k in COUNTERS[:8]), observed))
        c.executemany("INSERT INTO studio_board_rows VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", current)
        c.executemany("""INSERT INTO vpg_leaderboards(league_slug,season,category,rank_pos,
                    username,nationality,team_name,team_slug,position_group,points,
                    matches_played,avg_rating,goals,assists,tackles_made,passes_made,
                    interceptions,saves,clean_sheet,red_card,updated_utc)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", legacy.values())
        c.execute("INSERT OR REPLACE INTO studio_board_snapshots VALUES(?,?,?,?,?)",
                  (*key, observed, len(rows)))
    return True


def due(c, now=None, age=12):
    now = now or datetime.now(timezone.utc)
    with c:
        install(c)
    leagues = c.execute("""SELECT league_slug,season FROM leagues
        WHERE sync_mode IN ('full_vod','stats_only') ORDER BY league_slug""").fetchall()
    active = {(r[0],r[1],r[2]): r[3] for r in c.execute(
        "SELECT * FROM studio_board_snapshots WHERE julianday(observed)>julianday(?)-?/24.",
        (now.isoformat(),age))}
    blocked = {tuple(r) for r in c.execute("""SELECT league_slug,season,category
              FROM studio_board_attempts WHERE julianday(retry_after)>julianday(?)""",
              (now.isoformat(),))}
    return [(slug, season, category) for category in CATEGORIES for slug, season in leagues
            if (slug, season, category) not in active and (slug, season, category) not in blocked]


def sync_one(c, get, key, now=None):
    now = now or datetime.now(timezone.utc)
    slug, season, cat = key
    try:
        with c:
            install(c)
        matches = {}
        if cat in ("top_scorer", "top_assist"):
            matches = {(name.casefold(),team or club): n for name,team,club,n in c.execute(
                """SELECT username,team_slug,team_name,matches_played FROM studio_board_rows
                   WHERE league_slug=? AND season=? AND category='highest_rated'""",(slug,season))}
        table = fetch(get, slug, cat, matches=matches)
        return len(table) if publish(c, *key, table, now.isoformat()) else 0
    except InterruptedError:
        raise
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError) as exc:
        from datetime import timedelta
        with c:
            install(c)
            c.execute("INSERT OR REPLACE INTO studio_board_attempts VALUES(?,?,?,?,?,?)",
                      (*key, now.isoformat(), (now+timedelta(minutes=30)).isoformat(),
                       str(exc) if isinstance(exc, ValueError) else type(exc).__name__))
        return None


def sync_due(c, get, *, limit=4, paused=lambda: False, now=None, delay=0.25):
    """Refresh a slice on each existing league poll, one table transaction at a time."""
    import time
    now = now or datetime.now(timezone.utc)
    result = dict(tables=0, rows=0, deferred=0)
    todo = due(c, now)
    last = 0.0

    def paced(path):
        nonlocal last
        if paused():
            raise InterruptedError
        wait = delay - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        reply = get(path)
        last = time.monotonic()
        return reply

    for key in todo[:limit]:
        if paused():
            break
        try:
            n = sync_one(c, paced, key, now)
        except InterruptedError:
            break
        if n is None:
            result["deferred"] += 1
        else:
            result["tables"] += 1
            result["rows"] += n
    result["remaining"] = max(0, len(todo) - result["tables"])
    return result
