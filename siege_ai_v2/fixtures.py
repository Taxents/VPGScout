"""VPG fixture inventory and exact match lineups. Network calls never hold SQLite writes."""
from datetime import datetime, timezone
import re
from hashlib import sha256
import json
from .lineups import hydrate, check_existing, schema


def kickoff(m):
    return m.get("datetime") or m.get("kickoff") or ""


def pages(get, slug, status, limit, *, checkpoint=None):
    """Page by complete kickoff groups. VPG's sort within a group is unstable."""
    if limit < 1:
        raise ValueError("Invalid fixture page size")
    seen = set()
    offset = 0
    expected = None
    while True:
        response = get(f"leagues/{slug}/matches/?status={status}&limit={limit}&offset={offset}")
        if not isinstance(response, (list, dict)):
            raise ConnectionError(f"VPG unavailable for {slug} at offset {offset}")
        batch = response if isinstance(response, list) else response.get("data", response.get("results"))
        if not isinstance(batch, list) or not all(isinstance(m, dict) and m.get("id") for m in batch):
            raise ValueError(f"Invalid fixture page for {slug}")
        total = None if isinstance(response, list) else response.get("count")
        total = int(total) if total is not None else None
        if offset == 0:
            expected = total
        if total != expected or (total is not None and offset + len(batch) > total):
            raise ConnectionError(f"Fixture list changed while checking {slug}")
        if not batch:
            if total is not None and len(seen) != total:
                raise ConnectionError(f"Incomplete fixture list for {slug} ({len(seen)}/{total})")
            return total

        last = offset + len(batch) >= total if total is not None else len(batch) < limit
        take = len(batch)
        if not last and kickoff(batch[-1]):
            # Start the next page at the beginning of the last group, even if
            # that group happens to end at this page boundary.
            boundary = take - 1
            while boundary and kickoff(batch[boundary-1]) == kickoff(batch[-1]):
                boundary -= 1
            if boundary:
                take = boundary
        fresh = []
        for m in batch[:take]:
            mid = int(m["id"])
            if mid <= 0 or mid in seen:
                raise ConnectionError(f"Repeated or invalid fixture for {slug} at offset {offset}")
            seen.add(mid)
            fresh.append(m)
        if offset == 0 and not last and total is not None and checkpoint and checkpoint(total, fresh):
            yield fresh
            return
        yield fresh
        offset += take
        if last:
            if expected is not None and len(seen) != expected:
                raise ConnectionError(f"Incomplete fixture list for {slug}")
            return expected


def inventory(conn, get, slug, season, status, limit, now, *, force=False, counts=None):
    """Recheck the newest fixtures each poll. Reconcile older results at least every six hours."""
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_fixture_sync(
        slug TEXT,season TEXT,status TEXT,total INTEGER,head TEXT,checked TEXT,
        PRIMARY KEY(slug,season,status))""")
    key = slug, season, status
    marker = None
    current = False

    def checkpoint(total, batch):
        nonlocal marker, current
        # Ignore decorative fields and ordering within simultaneous fixtures.
        head = [(int(m["id"]), kickoff(m), m.get("home_name"), m.get("away_name"),
                 m.get("home_score"), m.get("away_score"), m.get("match_day"),
                 bool(m.get("is_forfeit") or m.get("forfeit"))) for m in batch]
        marker = total, sha256(json.dumps(sorted(head)).encode()).hexdigest()
        current = not force and bool(conn.execute("""SELECT 1 FROM studio_fixture_sync
            WHERE slug=? AND season=? AND status=? AND total=? AND head=?
            AND julianday(?) - julianday(checked) BETWEEN 0 AND 0.25""",
            (*key, *marker, now.isoformat())).fetchone())
        return current

    # A failed page never advances the checkpoint. Consume the entire iterator
    # only after the caller has committed the corresponding upserts.
    total = yield from pages(get, slug, status, limit, checkpoint=checkpoint)
    if counts is not None and total is not None:
        counts[status] = total
    if marker and not current:
        with conn:
            conn.execute("INSERT OR REPLACE INTO studio_fixture_sync VALUES(?,?,?,?,?,?)",
                         (*key, *marker, now.isoformat()))


# SQL is shared by the queue and scanner so a video lookup does not repeat the scan.
# New matches receive a short reporting grace period. Transient errors retry next poll.
DUE = """(c.checked_utc IS NULL OR julianday(c.checked_utc) IS NULL OR
    julianday(c.checked_utc)<=julianday(:now)-CASE
      WHEN h.state IN ('unavailable','invalid_data','revision_conflict') THEN 15.0/1440
      WHEN julianday(f.kickoff_utc)>=julianday(:now)-1 AND h.state IN ('empty','partial') THEN 1.0/24
      ELSE 1 END)"""


def needs_lineup(conn,mid,now):
    if conn.execute("""SELECT count(*) FROM sqlite_master WHERE type='table'
                       AND name IN ('lineup_checks','lineup_health')""").fetchone()[0]!=2:
        return True
    row=conn.execute(f"""SELECT {DUE} FROM fixtures f LEFT JOIN lineup_checks c USING(match_id)
        LEFT JOIN lineup_health h USING(match_id) WHERE f.match_id=:mid""",
        dict(mid=mid,now=now.isoformat())).fetchone()
    return bool(row and row[0])


def pending_lineups(conn,now,limit=20, *, league=None):
    """Share each league's turns between new fixtures and time-sensitive retries."""
    return conn.execute(f"""WITH due AS (
        SELECT f.match_id,f.league_slug,f.kickoff_utc,c.checked_utc,
               CASE WHEN lower(f.home_team)='siege' OR lower(f.away_team)='siege' THEN -1
                    WHEN c.checked_utc IS NULL THEN 0
                    WHEN h.state IN ('unavailable','invalid_data','revision_conflict')
                    OR julianday(f.kickoff_utc)>=julianday(:now)-1 THEN 1 ELSE 2 END AS kind
        FROM fixtures f JOIN leagues l USING(league_slug)
        LEFT JOIN lineup_checks c USING(match_id)
        LEFT JOIN lineup_health h USING(match_id)
        WHERE (:league IS NULL OR f.league_slug=:league) AND f.status='complete' AND f.data_synced=0 AND l.sync_mode IN ('stats_only','full_vod')
        AND f.season=l.season AND f.is_forfeit=0 AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
        AND julianday(f.kickoff_utc)<=julianday(:now) AND {DUE}),
        lanes AS (SELECT *,row_number() OVER (PARTITION BY league_slug,kind
            ORDER BY checked_utc,kickoff_utc DESC,match_id) AS n FROM due),
        turns AS (SELECT *,row_number() OVER (PARTITION BY league_slug
            ORDER BY kind=2,n,kind) AS turn FROM lanes)
        SELECT match_id FROM turns ORDER BY turn,kind,checked_utc,kickoff_utc DESC,league_slug,match_id
        LIMIT :limit""",dict(now=now.isoformat(),limit=limit,league=league)).fetchall()


def publish_batch(conn, slug, season, mode, status, batch, clubs, extract):
    """Apply one observed page only to the same season and tracking mode."""
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        active=conn.execute("SELECT season,sync_mode FROM leagues WHERE league_slug=?",(slug,)).fetchone()
        if not active or tuple(active)!=(season,mode):
            return False
        for m in batch:
            mid = int(m["id"])
            existing=conn.execute("SELECT league_slug,season FROM fixtures WHERE match_id=?",(mid,)).fetchone()
            if existing and tuple(existing)!=(slug,season):
                raise ValueError(f"Fixture {mid} belongs to another season or competition")
            home,hs = extract(m,"home")
            away,aws = extract(m,"away")
            ko = kickoff(m)
            if not home or not away or not ko:
                raise ValueError(f"Incomplete fixture {mid} in {slug}")
            hs,aws = clubs.get(home.casefold(),hs),clubs.get(away.casefold(),aws)
            hg,ag = m.get("home_score"),m.get("away_score")
            is_default_score = (hg, ag) in ((3, 0), (0, 3), (0, 0), (None, None))
            admin = bool(m.get("is_forfeit") or m.get("forfeit")
                         or (is_default_score and re.search(r"\b(FOLD|BYE)\b", home+" "+away, re.I)))
            saved=conn.execute("""INSERT INTO fixtures(match_id,league_slug,season,matchday,kickoff_utc,status,
                home_team,home_slug,away_team,away_slug,home_score,away_score,is_forfeit)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(match_id) DO UPDATE SET
                data_synced=CASE WHEN fixtures.home_score IS NOT excluded.home_score OR
                fixtures.away_score IS NOT excluded.away_score OR fixtures.status!=excluded.status OR
                fixtures.home_team!=excluded.home_team OR fixtures.away_team!=excluded.away_team
                THEN 0 ELSE fixtures.data_synced END, status=excluded.status, kickoff_utc=excluded.kickoff_utc,
                matchday=coalesce(excluded.matchday,fixtures.matchday),
                home_team=excluded.home_team,away_team=excluded.away_team, home_score=excluded.home_score,
                away_score=excluded.away_score, is_forfeit=excluded.is_forfeit,
                home_slug=CASE WHEN fixtures.home_team!=excluded.home_team THEN excluded.home_slug ELSE fixtures.home_slug END,
                away_slug=CASE WHEN fixtures.away_team!=excluded.away_team THEN excluded.away_slug ELSE fixtures.away_slug END
                WHERE fixtures.status!=excluded.status OR fixtures.kickoff_utc!=excluded.kickoff_utc OR
                fixtures.home_score IS NOT excluded.home_score OR fixtures.away_score IS NOT excluded.away_score
                OR fixtures.home_team!=excluded.home_team OR fixtures.away_team!=excluded.away_team
                OR (excluded.matchday IS NOT NULL AND fixtures.matchday IS NOT excluded.matchday)
                OR (excluded.is_forfeit=1 AND fixtures.is_forfeit=0)""",
                (mid,slug,season,m.get("match_day"),ko,status,home,hs,away,aws,hg,ag,int(admin)))
            if saved.rowcount:
                # A rescheduled or corrected fixture must be eligible immediately.
                conn.execute("DELETE FROM lineup_checks WHERE match_id=?", (mid,))
    return True


def reconcile_queue(conn,now,summary, *, ids=None):
    """Include older completed matches that were missing from earlier scans."""
    opponents = {away if home.lower()=="siege" else home for home,away in conn.execute(
        """SELECT home_team,away_team FROM fixtures WHERE status='scheduled' AND
        (lower(home_team)='siege' OR lower(away_team)='siege') AND julianday(kickoff_utc)>=julianday(?)
        ORDER BY kickoff_utc LIMIT 6""",(now.isoformat(),))}
    selected = None if ids is None else json.dumps(list(ids))
    with conn:
        for mid,slug,home,away,hs,aws,hg,ag,ko,admin in conn.execute("""SELECT f.match_id,f.league_slug,
                f.home_team,f.away_team,f.home_slug,f.away_slug,f.home_score,f.away_score,f.kickoff_utc,f.is_forfeit
                FROM fixtures f JOIN leagues l USING(league_slug)
                WHERE l.sync_mode='full_vod' AND f.season=l.season AND f.status='complete'
                AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL
                AND julianday(f.kickoff_utc)<=julianday(?1)
                AND (?2 IS NOT NULL OR julianday(?1)-julianday(f.kickoff_utc)<=14.0)
                AND (?2 IS NULL OR f.match_id IN (SELECT value FROM json_each(?2)))
                AND (
                    f.is_forfeit=1
                    OR julianday(?1)-julianday(f.kickoff_utc)<=1.0
                    OR EXISTS (
                        SELECT 1 FROM player_matches p
                        WHERE p.match_id=f.match_id AND p.vpg_user_id>0
                        GROUP BY p.match_id
                        HAVING COUNT(*)=22 AND COUNT(DISTINCT p.vpg_user_id)=22
                    )
                )""",
                (now.isoformat(),selected)):
            priority = 180 if "siege" in (home.lower(),away.lower()) else 85 if {home,away}&opponents else 55
            state = "SKIPPED_DEFAULT" if admin else "QUEUED"
            result = conn.execute("""INSERT OR IGNORE INTO vod_processing_queue
               (match_id,league_slug,home_team,away_team,home_slug,away_slug,score_str,kickoff_utc,status,priority,
                stage_msg,updated_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
               (mid,slug,home,away,hs,aws,f"{hg}-{ag}",ko,state,priority,
                "Administrative fixture" if admin else "Awaiting public footage",now.isoformat()))
            if result.rowcount:
                summary["skipped_default" if admin else "enqueued"] += 1
            else:
                summary["already_known"] += 1
                conn.execute("""UPDATE vod_processing_queue SET home_team=?,away_team=?,home_slug=?,
                    away_slug=?,score_str=?,kickoff_utc=?,priority=CASE WHEN priority>=190 THEN priority ELSE ? END,
                    status=CASE WHEN ? THEN 'SKIPPED_DEFAULT' ELSE status END
                    WHERE match_id=? AND status IN ('QUEUED','WAITING_VOD')
                    AND (home_team!=? OR away_team!=? OR home_slug IS NOT ? OR away_slug IS NOT ?
                         OR score_str!=? OR kickoff_utc!=? OR (priority<190 AND priority!=?) OR ?)""",
                    (home,away,hs or "",aws or "",f"{hg}-{ag}",ko,priority,admin,mid,
                     home,away,hs or "",aws or "",f"{hg}-{ag}",ko,priority,admin))
        conn.execute("""UPDATE vod_processing_queue AS q SET status='QUEUED',stage_msg='Recheck missing lineup'
            WHERE status='SKIPPED_DEFAULT' AND (?1 IS NULL OR q.match_id IN (SELECT value FROM json_each(?1)))
            AND stage_msg LIKE 'Default win (%' AND EXISTS
            (SELECT 1 FROM fixtures f WHERE f.match_id=q.match_id AND f.is_forfeit=0)""",(selected,))


def scan(conn,get,extract,now,limit, *, force=False, paused=lambda: False, league=None, lineup_limit=20, queue=True):
    leagues = conn.execute("""SELECT league_slug,season,sync_mode FROM leagues
                           WHERE sync_mode IN ('full_vod','stats_only') ORDER BY sync_mode""").fetchall()
    if league is not None:
        leagues = [row for row in leagues if row[0] == league]
    clubs = {name.casefold():slug for name,slug in conn.execute("SELECT team_name,team_slug FROM clubs")}
    conn.execute("""CREATE TABLE IF NOT EXISTS lineup_checks(
        match_id INTEGER PRIMARY KEY, checked_utc TEXT NOT NULL)""")
    summary = dict(scanned_leagues=0,enqueued=0,skipped_default=0,already_known=0,errors=[],lineups=0,fixtures=0)
    for slug,season,mode in leagues:
        found, counts = set(), {}
        for status in ("complete","scheduled"):
            if paused():
                return summary
            try:
                for batch in inventory(conn,get,slug,season,status,limit,now,force=force,counts=counts):
                    if paused():
                        return summary
                    if any(int(m["id"]) in found for m in batch):
                        raise ValueError(f"Fixture status changed while checking {slug}")
                    found.update(int(m["id"]) for m in batch)
                    if not publish_batch(conn, slug, season, mode, status, batch, clubs, extract):
                        break
                    summary["fixtures"] += len(batch)
            except (ConnectionError,ValueError,TypeError) as err:
                summary["errors"].append(str(err))
        if len(counts) == 2 and sum(counts.values()) == len(found) and found:
            # Only a full, count-verified pass across BOTH lists can retire a
            # scheduled fixture. Keep its ID and any saved reports intact.
            with conn:
                missing = [(mid,) for (mid,) in conn.execute("""
                    SELECT match_id FROM fixtures WHERE league_slug=? AND season=?
                    AND status='scheduled'""", (slug,season)) if mid not in found]
                conn.executemany("""UPDATE fixtures SET status='unlisted'
                    WHERE match_id=? AND status='scheduled'""", missing)
        summary["scanned_leagues"] += 1
    if queue:
        reconcile_queue(conn,now,summary)
    with conn:
        schema(conn)
        check_existing(conn)
    # Limit new lineup requests per poll. A missing box score can arrive later.
    pending = pending_lineups(conn,now,limit=lineup_limit,league=league)
    failures = 0
    for (mid,) in pending:
        if paused():
            break
        try:
            summary["lineups"] += int(hydrate(conn,mid,get,at=now))
            observation = conn.execute('SELECT state FROM lineup_health WHERE match_id=?',(mid,)).fetchone()
            failures = failures+1 if observation and observation[0]=='unavailable' else 0
        except (ValueError,TypeError,AttributeError) as err:
            summary["errors"].append(f"Invalid lineup for {mid} ({type(err).__name__})")
            failures += 1
        if failures >= 3:
            summary["errors"].append("Lineup checks paused after three consecutive failures")
            break
    # The migration is explicitly rehearsed against a copy first. Older installations
    # continue to sync their fixtures without implicitly migrating user data.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_migrations'").fetchone():
        from .preservation import VERSION, reconcile
        installed=conn.execute("SELECT version FROM studio_migrations WHERE name='references'").fetchone()
        if installed and installed[0]==VERSION:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                summary['references']=reconcile(conn)
    return summary
