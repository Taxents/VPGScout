"""Short atomic publication transactions, with restart-safe migration.

Only a worker holding the same database's exclusive permit can repair a
lease. An SQL writer transaction must never span video work or a network call.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import json
import sqlite3

from . import SCHEMA

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
# Bump when projections derived from the same immutable reports change.
# Keep this independent of the SQL layout and the evidence revision.
PROJECTION_VERSION = 1


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def connect(path, *, read_only=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if read_only else "?mode=rw")
    c = sqlite3.connect(uri, uri=True, timeout=10)
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA temp_store=MEMORY")
    c.execute("PRAGMA mmap_size=268435456")
    if read_only:
        c.execute("PRAGMA query_only=ON")
    else:
        c.execute("PRAGMA synchronous=NORMAL")
    return c


@contextmanager
def write(c):
    if c.in_transaction:
        raise RuntimeError("Publication requires a fresh transaction")
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise


def table(c, name):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def version(c, key="video_rev"):
    row = c.execute("SELECT val FROM studio_data_version WHERE key=?", (key,)).fetchone()
    if not row:
        raise ValueError(f"Missing database revision {key}")
    return int(row[0])


def advance(c, key="video_rev"):
    if not c.in_transaction:
        raise RuntimeError("Revision advance outside publication")
    c.execute("UPDATE studio_data_version SET val=val+1,updated_utc=CURRENT_TIMESTAMP WHERE key=?", (key,))
    return version(c, key)


def _statements(sql):
    # executescript would implicitly commit an already active transaction.
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete migration SQL")


def _carry_sidecars(c, path):
    # Retain old files for rollback. Never copy the long-lived worker mutex
    # into the primary database. The old warehouse is not an input.
    sources = (
        (path.parent / "scouting-dossiers" / "identity-holds.sqlite", "identity_holds", "identity_holds", "id,fixture,uid,report,revision,withheld,author,reason,previous,created"),
        (path.parent / "scouting-requests.sqlite", "report_jobs", "report_jobs",
         "id,folder,revision,broadcast,state,detail,submitted,updated"),
        (path.parent / "scouting-jobs.sqlite", "attempts", "studio_analysis_attempts",
         "id,revision,stage,started,status,free_before,free_after,elapsed,reason"),
        (path.parent / "scouting-jobs.sqlite", "stages", "studio_analysis_stages",
         "revision,stage,status,elapsed,reason,updated"),
    )
    for source, old, new, fields in sources:
        if not source.is_file():
            continue
        with closing(connect(source, read_only=True)) as src:
            if not table(src, old):
                continue
            rows = src.execute(f"SELECT {fields} FROM {old} ORDER BY 1").fetchall()
            if not rows:
                continue
            # Refuse a conflicting two-sided migration instead of dropping
            # duplicate IDs or accidentally overriding a newer withdrawal.
            dest = fields.replace("revision,", "job,", 1) if old == "stages" else fields
            prior = c.execute(f"SELECT {dest} FROM {new} ORDER BY 1").fetchall()
            if prior:
                if set(prior) != set(rows):
                    raise ValueError(f"Conflicting {old} history")
                continue
            marks = ",".join("?" for _ in fields.split(","))
            c.executemany(f"INSERT INTO {new}({dest}) VALUES({marks})", rows)


def enabled(path):
    if not Path(path).is_file():
        return False
    with closing(connect(path,read_only=True)) as c:
        return bool(table(c,"studio_data_version") and c.execute(
            "SELECT 1 FROM studio_data_version WHERE key='video_schema' AND val=?",(SCHEMA,)).fetchone())


def _projection_version(c):
    row = c.execute("SELECT val FROM studio_data_version WHERE key='video_projection'").fetchone()
    if row is not None and (type(row[0]) is not int or not 0 <= row[0] <= PROJECTION_VERSION):
        raise ValueError("Incompatible video projection")
    return 0 if row is None else row[0]


def _mark_projection(c):
    _projection_version(c)
    c.execute("""INSERT INTO studio_data_version VALUES('video_projection',?,CURRENT_TIMESTAMP)
                 ON CONFLICT(key) DO UPDATE SET val=excluded.val,updated_utc=excluded.updated_utc""",
              (PROJECTION_VERSION,))


def install(c, path=None):
    if c.in_transaction:
        raise ValueError("A migration requires an idle connection")
    if c.execute("PRAGMA journal_mode").fetchone()[0] not in ("memory", "wal"):
        c.execute("PRAGMA journal_mode=WAL")
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    with write(c):
        for statement in _statements(sql):
            c.execute(statement)
        from .media.retries import SCHEMA as RETRIES
        c.execute(RETRIES)
        if version(c, "video_schema") != SCHEMA:
            raise ValueError("Incompatible video schema")
        # On an older library Rust installs an empty compatibility view.
        # Replace it only when migrating, never during ordinary reads.
        prior=c.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='studio_video_apps'").fetchone()
        if prior and "player_video_observations" not in prior[0]:
            c.execute("DROP VIEW studio_video_apps")
        c.execute("""CREATE VIEW IF NOT EXISTS studio_video_apps AS
            SELECT vpg_user_id uid,league_slug slug,role_code role,matches_observed apps
            FROM player_video_observations WHERE season=(
              SELECT season FROM leagues WHERE season<>'' GROUP BY season
              ORDER BY count(*) DESC,cast(substr(season,2) AS integer) DESC LIMIT 1)""")
        if path is not None and not c.execute(
                "SELECT 1 FROM studio_data_version WHERE key='sidecars_imported'").fetchone():
            _carry_sidecars(c, Path(path))
            c.execute("INSERT INTO studio_data_version VALUES('sidecars_imported',1,CURRENT_TIMESTAMP)")
        refresh = _projection_version(c) != PROJECTION_VERSION
        if refresh and not c.execute("SELECT 1 FROM video_active LIMIT 1").fetchone():
            _mark_projection(c)
            refresh = False
    if refresh:
        # Build outside the writer lock. Publish the projection and epoch
        # together so an interrupted upgrade is retryable. Raw evidence and
        # the user's hold history stay in place, including withheld actors.
        from .publication import _publish
        _publish(c, {}, refresh=True, before_commit=_mark_projection)


def recover_expired(c, worker_id):
    """Call inside worker_lock. Recheck expiry under the main write lock.

    The legacy queue has revocation triggers for lease and owner cleanup.
    A future lease remains exclusively owned, even with no stream mode.
    """
    if not worker_id:
        raise RuntimeError("Exclusive worker permit required")
    with write(c):
        count = c.execute("""UPDATE studio_video_jobs SET state='QUEUED',token=NULL,
            expires_utc=NULL,detail='Recovered interrupted job',updated_utc=CURRENT_TIMESTAMP
            WHERE state='PROCESSING' AND julianday(expires_utc)<=julianday('now')""").rowcount
        if table(c, "vod_job_leases") and table(c, "vod_processing_queue"):
            count += c.execute("""UPDATE vod_processing_queue SET status='QUEUED',
                progress_pct=0,stage_msg='Recovered expired analysis',updated_utc=CURRENT_TIMESTAMP
                WHERE status='PROCESSING' AND match_id IN
                (SELECT match_id FROM vod_job_leases WHERE julianday(expires_utc)<=julianday('now'))""").rowcount
    return count


def migrate(path, *, expected=None):
    from siege_ai_v2.preservation import protected, verify
    from siege_ai_v2.queue_lease import worker_lock
    path = Path(path).resolve(strict=True)
    with worker_lock(path) as lock, closing(connect(path)) as c:
        if not lock:
            raise BlockingIOError("Video worker is running")
        before = verify(c, expected) if expected is not None else protected(c)
        install(c, path)
        recovered = recover_expired(c, lock)
        verify(c, before)
        if c.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Migration integrity check failed")
        return {"protected": {k: v["rows"] for k, v in before.items()},
                "recovered": recovered, "schema": version(c, "video_schema")}


def context(c, mid):
    """Fixture and participant binding used for registration and commit."""
    fixture = c.execute("""SELECT f.match_id,f.season,f.league_slug,f.kickoff_utc,
            f.home_team,f.away_team,f.home_slug,f.away_slug,f.home_score,f.away_score
        FROM fixtures f WHERE match_id=? AND status='complete' AND is_forfeit=0
        AND home_team<>away_team AND home_score>=0 AND away_score>=0
        AND julianday(kickoff_utc)<julianday('now')""", (mid,)).fetchone()
    if not fixture:
        raise ValueError("A completed, played fixture is required")
    roster = [tuple(r) for r in c.execute("""SELECT vpg_user_id,username,team_name,team_slug,
        position,position_idx,team_formation,goals,assists,shots,tackles_made,saves,match_rating
        FROM player_matches WHERE match_id=? AND is_forfeit=0 ORDER BY vpg_user_id""", (mid,))]
    # Support asymmetric / partial VPG lineups (e.g., 11 Siege + 10 opponent when an opponent manager
    # misses 1 player on VPG) while strictly enforcing unique positive UIDs and <= 11 per team.
    valid_uids = [p[0] for p in roster if p[0] and p[0] > 0]
    side_counts = [sum(p[2:4] == (fixture[4+i], fixture[6+i]) for p in roster) for i in (0, 1)]
    if (len(valid_uids) != len(roster) or len(set(valid_uids)) != len(roster)
            or max(side_counts) > 11 or max(side_counts) < 8 or sum(side_counts) < 11):
        raise ValueError("A verified 11-a-side roster is required")
    handles = {}
    uids = [int(p[0]) for p in roster if p[0] and p[0] > 0]
    if uids and table(c, "vod_gaming_handles"):
        ph = ",".join("?" * len(uids))
        for uid, uname, xb, ps, orig in c.execute(
            f"SELECT vpg_user_id, username, xbox, psn, origin FROM vod_gaming_handles WHERE vpg_user_id IN ({ph})",
            uids,
        ):
            handles.setdefault(int(uid), []).extend(v for v in (uname, xb, ps, orig) if v)
    if uids and table(c, "player_avatar_aliases"):
        ph = ",".join("?" * len(uids))
        for uid, akey in c.execute(
            f"SELECT vpg_user_id, alias_key FROM player_avatar_aliases WHERE revoked=0 AND vpg_user_id IN ({ph})",
            uids,
        ):
            if akey:
                handles.setdefault(int(uid), []).append(str(akey))
    ea_stats = {}
    if uids and table(c, "ea_match_player_stats"):
        for uid_e, epos, eg, ea, esh, epm, epa, etk, esv in c.execute(
            """SELECT vpg_user_id, ea_pos, goals, assists, shots, passes_made, pass_attempts, tackles_made, saves
               FROM ea_match_player_stats WHERE vpg_match_id=? AND vpg_user_id > 0""",
            (mid,),
        ):
            ea_stats[int(uid_e)] = {
                "ea_pos": str(epos or ""),
                "goals": int(eg or 0),
                "assists": int(ea or 0),
                "shots": int(esh or 0),
                "passes": int(epm or 0),
                "pass_attempts": int(epa or 0),
                "tackles": int(etk or 0),
                "saves": int(esv or 0),
            }
    return dict(mid=mid, season=fixture[1], league=fixture[2], date=fixture[3][:10],
                teams=fixture[4:6], score=fixture[8:10], roster=roster, handles=handles,
                ea_stats=ea_stats, sha=digest([list(fixture),roster]))


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description="Apply additive video schema to a verified Studio database")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    args = parser.parse_args()
    from siege_ai_v2.baseline import digest as file_hash
    manifest = json.loads((args.snapshot / "manifest.json").read_bytes())
    if not manifest.get("protected") or file_hash(args.snapshot / "studio.sqlite") != manifest["sha256"]:
        raise SystemExit("A verified backup is required")
    print(canonical(migrate(args.db, expected=manifest["protected"])))
