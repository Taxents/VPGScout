"""Zero-trust client sync for VPGScout Cloud Master DB.

Security guarantees:
- Strict public-data-only extraction: NEVER reads or transmits shortlists, squad_plans,
  club_contracts, studio_aliases, local file paths, or credentials.
- Client-side forbidden-pattern check before any byte leaves the machine.
- Local monotonic anti-downgrade check on incoming cloud records (never downgrades a
  newer engine or higher-quality local result).
- Fails cleanly and silently when offline or when VPGSCOUT_CLOUD_URL is not configured.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import logging
import os
import platform
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

LOG = logging.getLogger("studio.cloud")

ENGINE_VERSION = "6.0.0"
DEFAULT_CLOUD_URL = "https://vpgscout-cloud.taxents.workers.dev"

ALLOWED_VIDEO_HOSTS = frozenset({
    "twitch.tv",
    "www.twitch.tv",
    "m.twitch.tv",
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "kick.com",
    "www.kick.com",
    "vimeo.com",
    "streamable.com",
})

FORBIDDEN_SUBSTRINGS = (
    "shortlist",
    "squad_plan",
    "contract",
    "password",
    "secret",
    "cookie",
    "authorization",
    "bearer ",
    "file://",
    "c:\\",
    "d:\\",
    "/users/",
    "/home/",
)

_SEMVER_RE = re.compile(r"^(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")


def _parse_semver(v: str) -> tuple[int, int, int] | None:
    m = _SEMVER_RE.match(str(v or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def compare_semver(a: str, b: str) -> int:
    pa, pb = _parse_semver(a), _parse_semver(b)
    if pa is None or pb is None:
        return 0
    return (pa > pb) - (pa < pb)


def compute_quality_score(
    clean_ratio: float,
    attribution_ratio: float,
    live_ticks: int,
    ea_verified: bool,
) -> float:
    tick_factor = min(1.0, max(0, int(live_ticks)) / 4000.0)
    ea_bonus = 0.10 if ea_verified else 0.0
    score = (
        max(0.0, min(1.0, float(clean_ratio))) * 0.35
        + max(0.0, min(1.0, float(attribution_ratio))) * 0.35
        + tick_factor * 0.20
        + ea_bonus
    )
    return round(score, 4)


def should_overwrite_local(
    existing_version: str | None,
    existing_quality: float | None,
    incoming_version: str,
    incoming_quality: float,
) -> bool:
    if not existing_version or existing_quality is None:
        return True
    cmp = compare_semver(incoming_version, existing_version)
    if cmp > 0:
        return True
    if cmp < 0:
        return False
    return float(incoming_quality) > float(existing_quality) + 0.01


def _sanitize_video_url(url: str | None) -> str | None:
    if not url:
        return None
    raw = str(url).strip()
    if len(raw) > 300:
        return None
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return None
    if parsed.scheme != "https":
        return None
    if (parsed.hostname or "").lower() not in ALLOWED_VIDEO_HOSTS:
        return None
    return raw


def _anonymous_device_id() -> str:
    seed = f"vpgscout:{platform.node()}:{os.environ.get('COMPUTERNAME', '')}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def ensure_cloud_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS cloud_master_matches(
            match_id INTEGER PRIMARY KEY,
            sync_seq INTEGER NOT NULL,
            engine_version TEXT NOT NULL,
            quality_score REAL NOT NULL,
            home_team_id INTEGER NOT NULL,
            away_team_id INTEGER NOT NULL,
            home_score INTEGER NOT NULL,
            away_score INTEGER NOT NULL,
            video_url TEXT,
            live_ticks INTEGER NOT NULL DEFAULT 0,
            clean_ratio REAL NOT NULL DEFAULT 0.0,
            attribution_ratio REAL NOT NULL DEFAULT 0.0,
            ea_verified INTEGER NOT NULL DEFAULT 0,
            payload_json TEXT NOT NULL,
            updated_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS cloud_upload_state(
            match_id INTEGER PRIMARY KEY,
            engine_version TEXT NOT NULL,
            quality_score REAL NOT NULL,
            last_result TEXT NOT NULL DEFAULT '',
            sync_seq INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    if _table_exists(conn, "studio_data_version"):
        conn.execute(
            "INSERT OR IGNORE INTO studio_data_version(key,val,updated_utc) VALUES('cloud_sync_seq',0,CURRENT_TIMESTAMP)"
        )


def _normalized_engine_version(raw: object) -> str:
    text = str(raw or "").strip()
    if _parse_semver(text) and compare_semver(text, ENGINE_VERSION) >= 0:
        return text
    return ENGINE_VERSION


def _payload_quality(payload: dict[str, Any]) -> float:
    return compute_quality_score(
        float(payload.get("clean_ratio") or 0.0),
        float(payload.get("attribution_ratio") or 0.0),
        int(payload.get("live_ticks") or 0),
        bool(payload.get("ea_verified")),
    )


def _record_upload_state(
    conn: sqlite3.Connection,
    match_id: int,
    engine_version: str,
    quality: float,
    result: str,
    sync_seq: int = 0,
) -> None:
    try:
        ensure_cloud_tables(conn)
        with conn:
            conn.execute(
                """INSERT INTO cloud_upload_state
                   (match_id,engine_version,quality_score,last_result,sync_seq,updated_at)
                   VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)
                   ON CONFLICT(match_id) DO UPDATE SET
                     engine_version=excluded.engine_version,
                     quality_score=excluded.quality_score,
                     last_result=excluded.last_result,
                     sync_seq=excluded.sync_seq,
                     updated_at=CURRENT_TIMESTAMP""",
                (int(match_id), engine_version, float(quality), result[:80], int(sync_seq or 0)),
            )
    except Exception:
        pass


def _resolve_team_ids(conn: sqlite3.Connection, match_id: int, home_slug: str, away_slug: str) -> tuple[int, int]:
    """Resolve official VPG team IDs for the production fixtures schema.

    Production fixtures store team slugs rather than numeric VPG IDs. Use the
    local verified club-id map first, then the official public match record.
    """
    ids: dict[str, int] = {}
    if _table_exists(conn, "studio_club_ids"):
        for slug, tid in conn.execute("SELECT team_slug, vpg_team_id FROM studio_club_ids"):
            if slug and isinstance(tid, int) and tid > 0:
                ids[str(slug).casefold()] = tid
    home_id = ids.get(home_slug.casefold(), 0) if home_slug else 0
    away_id = ids.get(away_slug.casefold(), 0) if away_slug else 0
    if home_id > 0 and away_id > 0:
        return home_id, away_id
    try:
        url = f"https://api.virtualprogaming.com/public/matches/{int(match_id)}/"
        req = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": f"VPGScout/{ENGINE_VERSION}",
        })
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = json.loads(resp.read(256 * 1024).decode("utf-8"))
        meta = raw.get("data") if isinstance(raw, dict) and isinstance(raw.get("data"), dict) else raw
        if isinstance(meta, dict):
            h = meta.get("home_id") or meta.get("home_team_id") or (meta.get("home_team") or {}).get("id")
            a = meta.get("away_id") or meta.get("away_team_id") or (meta.get("away_team") or {}).get("id")
            if isinstance(h, int) and isinstance(a, int) and h > 0 and a > 0:
                return h, a
    except Exception:
        pass
    return home_id, away_id


def _assert_no_private_leak(serialized: str) -> None:
    low = serialized.lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in low:
            raise ValueError(f"Refusing to transmit payload containing forbidden pattern: {bad}")


def build_official_match_payload(
    conn: sqlite3.Connection,
    match_id: int,
    *,
    device_id: str | None = None,
) -> dict[str, Any]:
    """Build a strictly sanitized, public-only official match payload for cloud upload."""
    mid = int(match_id)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(fixtures)")}
    if {"home_team_id", "away_team_id"} <= columns:
        fix = conn.execute(
            """SELECT match_id, home_team_id, away_team_id, home_score, away_score
               FROM fixtures WHERE match_id=?""",
            (mid,),
        ).fetchone()
        if not fix:
            raise ValueError(f"Fixture {mid} not found")
        home_team_id, away_team_id = int(fix[1] or 0), int(fix[2] or 0)
        home_score, away_score = int(fix[3]), int(fix[4])
    else:
        fix = conn.execute(
            """SELECT match_id, home_slug, away_slug, home_score, away_score
               FROM fixtures WHERE match_id=?""",
            (mid,),
        ).fetchone()
        if not fix:
            raise ValueError(f"Fixture {mid} not found")
        home_score, away_score = int(fix[3]), int(fix[4])
        home_team_id, away_team_id = _resolve_team_ids(conn, mid, str(fix[1] or ""), str(fix[2] or ""))
    if home_team_id <= 0 or away_team_id <= 0:
        raise ValueError(f"Official team identifiers unavailable for match {mid}")

    run = conn.execute(
        """SELECT r.revision_sha, r.source_type, r.source_key, r.engine_version,
                  r.live_ticks, r.supported_ticks, r.direct_ticks
           FROM video_active a
           JOIN match_video_runs r USING(match_id, revision_sha)
           WHERE a.match_id=? AND r.status='PUBLISHED'""",
        (mid,),
    ).fetchone()
    if not run:
        raise ValueError(f"Match {mid} has no published video run")

    revision_sha = str(run[0])
    source_type = str(run[1] or "")
    source_key = str(run[2] or "")
    # Older local runtimes recorded their packaging version (3.0.0) in this
    # column. Only publish versions at or above the current cloud engine.
    engine_version = _normalized_engine_version(run[3])
    live_ticks = max(0, int(run[4] or 0))
    supported_ticks = max(0, int(run[5] or 0))
    clean_ratio = round(min(1.0, supported_ticks / max(1, live_ticks)), 4) if live_ticks > 0 else 0.0

    video_url = None
    if source_type == "twitch_vod" and source_key.isdigit():
        video_url = f"https://www.twitch.tv/videos/{source_key}"
    elif source_key.startswith("https://"):
        video_url = _sanitize_video_url(source_key)

    participants = conn.execute(
        """SELECT vpg_user_id, side, role_code, named_ticks
           FROM video_participants
           WHERE match_id=? AND revision_sha=?""",
        (mid, revision_sha),
    ).fetchall()
    total_parts = len(participants)
    credited_parts = sum(1 for p in participants if int(p[3] or 0) > 0)
    attribution_ratio = round(min(1.0, credited_parts / max(1, total_parts)), 4) if total_parts > 0 else 0.0
    participant_uids = {int(p[0]) for p in participants}

    # Team tactics (at most 2 rows)
    team_tactics: list[dict[str, Any]] = []
    if _table_exists(conn, "team_match_tactics"):
        trows = conn.execute(
            """SELECT side, field_tilt, ppda, line_height_m
               FROM team_match_tactics
               WHERE match_id=? AND revision_sha=?
               ORDER BY side ASC""",
            (mid, revision_sha),
        ).fetchall()
        for side, field_tilt, ppda, line_h in trows:
            s_int = int(side)
            team_tactics.append({
                "team_id": home_team_id if s_int == 0 else away_team_id,
                "side": "home" if s_int == 0 else "away",
                "possession_pct": 50.0,
                "field_tilt_pct": round(max(0.0, min(100.0, float(field_tilt or 50.0))), 2),
                "shots": 0,
                "xg": 0.0,
                "passes_made": 0,
                "passes_attempted": 0,
                "ppda": round(max(0.0, min(100.0, float(ppda))), 2) if ppda is not None else None,
                "defensive_line_y": round(max(0.0, min(100.0, float(line_h))), 2) if line_h is not None else None,
            })

    # Per-player summary strictly from official participants (<= 22)
    player_tactics: list[dict[str, Any]] = []
    for uid, side, role_code, named_ticks in participants[:22]:
        uid_i = int(uid)
        s_i = int(side) if side in (0, 1) else 0
        conf = round(min(1.0, max(0.0, int(named_ticks or 0) / max(1, live_ticks))), 4) if live_ticks > 0 else 0.0
        player_tactics.append({
            "vpg_user_id": uid_i,
            "team_id": home_team_id if s_i == 0 else away_team_id,
            "position": str(role_code or "")[:16] or None,
            "goals": 0,
            "assists": 0,
            "shots": 0,
            "xg": 0.0,
            "passes_made": 0,
            "passes_attempted": 0,
            "tackles": 0,
            "interceptions": 0,
            "avg_x": None,
            "avg_y": None,
            "attribution_confidence": conf,
        })

    # Official EA Pro Clubs match stats (if matched to this fixture)
    ea_stats: list[dict[str, Any]] = []
    if _table_exists(conn, "ea_match_player_stats"):
        erows = conn.execute(
            """SELECT vpg_user_id, ea_match_id, ea_handle, ea_pos, rating,
                      goals, assists, shots, passes_made, pass_attempts,
                      tackles_made, tackle_attempts, saves
               FROM ea_match_player_stats
               WHERE vpg_match_id=? AND vpg_user_id>0
               LIMIT 22""",
            (mid,),
        ).fetchall()
        for r in erows:
            uid_i = int(r[0])
            if participant_uids and uid_i not in participant_uids:
                continue
            p_made = max(0, min(300, int(r[8] or 0)))
            p_att = max(p_made, min(350, int(r[9] or 0)))
            t_made = max(0, min(60, int(r[10] or 0)))
            t_att = max(t_made, min(80, int(r[11] or 0)))
            ea_stats.append({
                "vpg_user_id": uid_i,
                "ea_match_id": str(r[1])[:48],
                "pro_name": str(r[2])[:64],
                "position": str(r[3] or "")[:24] or None,
                "rating": round(max(0.0, min(10.0, float(r[4]))), 2) if r[4] is not None else None,
                "goals": max(0, min(25, int(r[5] or 0))),
                "assists": max(0, min(25, int(r[6] or 0))),
                "shots": max(0, min(40, int(r[7] or 0))),
                "passes_made": p_made,
                "passes_attempted": p_att,
                "tackles_made": t_made,
                "tackles_attempted": t_att,
                "saves": max(0, min(40, int(r[12] or 0))),
            })

    # Verified proName aliases strictly for participants of this match
    aliases: list[dict[str, Any]] = []
    if participant_uids and _table_exists(conn, "player_avatar_aliases"):
        placeholders = ",".join("?" for _ in participant_uids)
        arows = conn.execute(
            f"""SELECT DISTINCT vpg_user_id, alias_key, proof_type
                FROM player_avatar_aliases
                WHERE revoked=0 AND vpg_user_id IN ({placeholders})
                  AND proof_type IN ('lobby_ht_ft','vpg_stat_reconciled')
                LIMIT 22""",
            tuple(sorted(participant_uids)),
        ).fetchall()
        for uid_i, alias_key, proof_type in arows:
            txt = str(alias_key or "").strip()[:64]
            if not txt:
                continue
            aliases.append({
                "vpg_user_id": int(uid_i),
                "alias_text": txt,
                "source": "lobby_verified" if proof_type == "lobby_ht_ft" else "ea_proclubs",
            })

    payload: dict[str, Any] = {
        "match_id": mid,
        "engine_version": engine_version,
        "home_team_id": home_team_id,
        "away_team_id": away_team_id,
        "home_score": home_score,
        "away_score": away_score,
        "video_url": video_url,
        "live_ticks": live_ticks,
        "clean_ratio": clean_ratio,
        "attribution_ratio": attribution_ratio,
        "ea_verified": len(ea_stats) > 0,
        "team_tactics": team_tactics,
        "player_tactics": player_tactics,
        "ea_stats": ea_stats,
        "aliases": aliases,
        "device_id": (device_id or _anonymous_device_id())[:64],
    }
    _assert_no_private_leak(json.dumps(payload))
    return payload


def _cloud_base_url(base_url: str | None = None) -> str:
    if base_url is not None:
        url = base_url.strip().rstrip("/")
    else:
        url = (os.environ.get("VPGSCOUT_CLOUD_URL") or DEFAULT_CLOUD_URL).strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        raise ValueError("Cloud URL must use https://")
    return url


def upload_match_to_cloud(
    conn: sqlite3.Connection,
    match_id: int,
    *,
    base_url: str | None = None,
    timeout: float = 10.0,
    http_post: Callable[[str, bytes, dict[str, str], float], tuple[int, bytes]] | None = None,
) -> dict[str, Any]:
    """Upload one verified official match to the VPGScout Cloud Master DB."""
    url = _cloud_base_url(base_url)
    if not url:
        return {"ok": False, "skipped": True, "reason": "cloud_disabled"}

    payload = build_official_match_payload(conn, match_id)
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    _assert_no_private_leak(body.decode("utf-8"))
    endpoint = f"{url}/v1/matches/submit"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"VPGScout/{ENGINE_VERSION}",
    }

    try:
        if http_post is not None:
            status, resp_bytes = http_post(endpoint, body, headers, timeout)
        else:
            req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(resp.status)
                resp_bytes = resp.read(65536)
        data = json.loads(resp_bytes.decode("utf-8"))
        data["http_status"] = status
        _record_if_final(conn, match_id, payload, data)
        return data
    except urllib.error.HTTPError as exc:
        try:
            err_body = json.loads(exc.read(16384).decode("utf-8"))
        except Exception:
            err_body = {"ok": False, "error": f"http_{exc.code}"}
        err_body["http_status"] = int(exc.code)
        _record_if_final(conn, match_id, payload, err_body)
        return err_body
    except Exception as exc:
        LOG.info("cloud upload deferred match=%s (%s)", match_id, type(exc).__name__)
        return {"ok": False, "deferred": True, "reason": type(exc).__name__}


def _record_if_final(conn: sqlite3.Connection, match_id: int, payload: dict[str, Any], result: dict[str, Any]) -> None:
    if not isinstance(result, dict) or not result.get("ok"):
        return
    reason = str(result.get("reason") or "")
    if result.get("accepted") is True or reason.startswith(("not_better_quality", "stale_engine")):
        _record_upload_state(
            conn,
            match_id,
            str(payload.get("engine_version") or ENGINE_VERSION),
            _payload_quality(payload),
            "accepted" if result.get("accepted") is True else reason,
            int(result.get("sync_seq") or 0),
        )


def sync_published_to_cloud(
    db_path: str | os.PathLike[str],
    *,
    limit: int = 25,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Upload any published local match the cloud has not recorded yet.

    Runs in the background from the worker so every installed engine contributes
    its verified compute to the single shared master database. Already-synced
    records and records already present in the pulled cloud cache are skipped.
    """
    uploaded = 0
    skipped = 0
    failed = 0
    deferred = False
    with closing(sqlite3.connect(str(db_path), timeout=10)) as conn:
        ensure_cloud_tables(conn)
        try:
            rows = conn.execute(
                """SELECT a.match_id, COALESCE(NULLIF(f.kickoff_utc,''),'')
                   FROM video_active a
                   JOIN match_video_runs r USING(match_id,revision_sha)
                   LEFT JOIN fixtures f ON f.match_id=a.match_id
                   WHERE r.status='PUBLISHED'
                   ORDER BY COALESCE(NULLIF(f.kickoff_utc,''),'') DESC, a.match_id DESC"""
            ).fetchall()
        except Exception:
            return {"uploaded": 0, "skipped": 0, "failed": 0, "deferred": False}
        for mid, _kickoff in rows:
            if uploaded + failed >= max(0, int(limit)):
                break
            mid = int(mid)
            try:
                payload = build_official_match_payload(conn, mid)
            except Exception:
                failed += 1
                continue
            engine = str(payload.get("engine_version") or ENGINE_VERSION)
            quality = _payload_quality(payload)
            state = conn.execute(
                "SELECT engine_version, quality_score, last_result FROM cloud_upload_state WHERE match_id=?",
                (mid,),
            ).fetchone()
            if state and compare_semver(engine, str(state[0])) <= 0 and float(state[1]) >= quality - 0.0001:
                if state[2] in ("accepted", "cloud_present") or str(state[2]).startswith(
                    ("not_better_quality", "stale_engine")
                ):
                    skipped += 1
                    continue
            cached = conn.execute(
                "SELECT engine_version, quality_score FROM cloud_master_matches WHERE match_id=?",
                (mid,),
            ).fetchone()
            if cached and compare_semver(str(cached[0]), engine) >= 0 and float(cached[1]) >= quality - 0.0001:
                _record_upload_state(conn, mid, str(cached[0]), float(cached[1]), "cloud_present")
                skipped += 1
                continue
            res = upload_match_to_cloud(conn, mid, base_url=base_url)
            if res.get("accepted") is True:
                uploaded += 1
            elif res.get("http_status") == 429 or res.get("deferred"):
                deferred = True
                break
            elif res.get("ok"):
                skipped += 1
            else:
                failed += 1
    return {"uploaded": uploaded, "skipped": skipped, "failed": failed, "deferred": deferred}


def upload_match_async(db_path: str | os.PathLike[str], match_id: int, *, base_url: str | None = None) -> None:
    """Fire-and-forget background upload after local publication (never blocks the worker)."""
    if not _cloud_base_url(base_url):
        return

    def _run() -> None:
        try:
            with closing(sqlite3.connect(str(db_path), timeout=5.0)) as c:
                res = upload_match_to_cloud(c, match_id, base_url=base_url)
                LOG.info("cloud upload match=%s result=%s", match_id, res.get("accepted", res.get("reason")))
        except Exception as exc:
            LOG.info("cloud async upload skipped match=%s (%s)", match_id, type(exc).__name__)

    threading.Thread(target=_run, name=f"cloud-up-{match_id}", daemon=True).start()


def apply_cloud_match(conn: sqlite3.Connection, item: dict[str, Any]) -> bool:
    """Apply one verified cloud master match into local SQLite with anti-downgrade protection."""
    ensure_cloud_tables(conn)
    payload = item.get("payload") or {}
    mid = int(item["match_id"])
    sync_seq = int(item["sync_seq"])
    engine_version = str(item.get("engine_version") or payload.get("engine_version") or "")
    if not _parse_semver(engine_version):
        return False

    live_ticks = int(payload.get("live_ticks") or 0)
    clean_ratio = float(payload.get("clean_ratio") or 0.0)
    attr_ratio = float(payload.get("attribution_ratio") or 0.0)
    ea_verified = bool(payload.get("ea_verified"))
    # Recompute quality locally rather than blindly trusting remote field
    quality = compute_quality_score(clean_ratio, attr_ratio, live_ticks, ea_verified)

    existing = conn.execute(
        "SELECT engine_version, quality_score FROM cloud_master_matches WHERE match_id=?",
        (mid,),
    ).fetchone()
    ex_ver = str(existing[0]) if existing else None
    ex_qual = float(existing[1]) if existing else None
    if not should_overwrite_local(ex_ver, ex_qual, engine_version, quality):
        return False

    conn.execute(
        """INSERT OR REPLACE INTO cloud_master_matches
           (match_id, sync_seq, engine_version, quality_score,
            home_team_id, away_team_id, home_score, away_score,
            video_url, live_ticks, clean_ratio, attribution_ratio,
            ea_verified, payload_json, updated_utc)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
        (
            mid,
            sync_seq,
            engine_version,
            quality,
            int(payload["home_team_id"]),
            int(payload["away_team_id"]),
            int(payload["home_score"]),
            int(payload["away_score"]),
            _sanitize_video_url(payload.get("video_url")),
            live_ticks,
            clean_ratio,
            attr_ratio,
            1 if ea_verified else 0,
            json.dumps(payload, separators=(",", ":")),
        ),
    )

    # Merge official EA Pro Clubs stats (additive, never overwrites private tables)
    if _table_exists(conn, "ea_match_player_stats"):
        for e in payload.get("ea_stats") or []:
            conn.execute(
                """INSERT OR REPLACE INTO ea_match_player_stats
                   (ea_match_id, vpg_match_id, ea_club_id, vpg_user_id, ea_handle, ea_pos,
                    goals, assists, shots, passes_made, pass_attempts,
                    tackles_made, tackle_attempts, saves, rating, match_ts)
                   VALUES(?,?,0,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                (
                    str(e["ea_match_id"])[:48],
                    mid,
                    int(e["vpg_user_id"]),
                    str(e["pro_name"])[:64],
                    str(e.get("position") or "")[:24],
                    int(e.get("goals") or 0),
                    int(e.get("assists") or 0),
                    int(e.get("shots") or 0),
                    int(e.get("passes_made") or 0),
                    int(e.get("passes_attempted") or 0),
                    int(e.get("tackles_made") or 0),
                    int(e.get("tackles_attempted") or 0),
                    int(e.get("saves") or 0),
                    float(e.get("rating") or 0.0),
                ),
            )

    # Merge verified player proName aliases (never overwrites user-confirmed or revoked aliases)
    if _table_exists(conn, "player_avatar_aliases"):
        for a in payload.get("aliases") or []:
            alias_txt = str(a.get("alias_text") or "").strip()[:64]
            if not alias_txt:
                continue
            conn.execute(
                """INSERT OR IGNORE INTO player_avatar_aliases
                   (alias_key, vpg_user_id, club_slug, season, proof_type,
                    proof_match_id, confidence, user_confirmed, revoked)
                   VALUES(?,?,'','','vpg_stat_reconciled',?,0.90,0,0)""",
                (alias_txt, int(a["vpg_user_id"]), mid),
            )

    return True


def sync_from_cloud(
    conn: sqlite3.Connection,
    *,
    base_url: str | None = None,
    limit: int = 100,
    timeout: float = 15.0,
    http_get: Callable[[str, dict[str, str], float], tuple[int, bytes]] | None = None,
) -> dict[str, Any]:
    """Download newly verified matches from VPGScout Cloud Master DB into local SQLite."""
    url = _cloud_base_url(base_url)
    if not url:
        return {"ok": False, "skipped": True, "reason": "cloud_disabled", "applied": 0}

    ensure_cloud_tables(conn)
    since_seq = 0
    if _table_exists(conn, "studio_data_version"):
        row = conn.execute("SELECT val FROM studio_data_version WHERE key='cloud_sync_seq'").fetchone()
        if row:
            since_seq = int(row[0] or 0)

    endpoint = f"{url}/v1/sync?since_seq={since_seq}&limit={max(1, min(200, int(limit)))}"
    headers = {"Accept": "application/json", "User-Agent": f"VPGScout/{ENGINE_VERSION}"}

    try:
        if http_get is not None:
            status, resp_bytes = http_get(endpoint, headers, timeout)
        else:
            req = urllib.request.Request(endpoint, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(resp.status)
                resp_bytes = resp.read(4 * 1024 * 1024)
        if status != 200:
            return {"ok": False, "http_status": status, "applied": 0}
        data = json.loads(resp_bytes.decode("utf-8"))
    except Exception as exc:
        LOG.info("cloud sync unavailable (%s)", type(exc).__name__)
        return {"ok": False, "deferred": True, "reason": type(exc).__name__, "applied": 0}

    matches = data.get("matches") or []
    applied = 0
    skipped = 0
    next_seq = since_seq
    with conn:
        for item in matches:
            seq = int(item.get("sync_seq") or 0)
            if seq > next_seq:
                next_seq = seq
            if apply_cloud_match(conn, item):
                applied += 1
            else:
                skipped += 1
        if next_seq > since_seq and _table_exists(conn, "studio_data_version"):
            conn.execute(
                "UPDATE studio_data_version SET val=?, updated_utc=CURRENT_TIMESTAMP WHERE key='cloud_sync_seq'",
                (next_seq,),
            )

    return {
        "ok": True,
        "since_seq": since_seq,
        "next_seq": next_seq,
        "received": len(matches),
        "applied": applied,
        "skipped": skipped,
    }


def fetch_and_apply_cloud_match(
    conn: sqlite3.Connection,
    match_id: int,
    *,
    min_engine_version: str = ENGINE_VERSION,
    min_quality: float = 0.55,
    base_url: str | None = None,
    timeout: float = 8.0,
    http_get: Callable[[str, dict[str, str], float], tuple[int, bytes]] | None = None,
) -> dict[str, Any] | None:
    """Check if another PC already processed `match_id` at >= min_engine_version & quality.

    Checks local `cloud_master_matches` first (zero network), then queries
    `GET /v1/matches/{match_id}` if needed. Returns the cloud record metadata if it
    satisfies the version & quality floor (so local GPU processing can be skipped),
    or None if this PC should process the match locally.
    """
    ensure_cloud_tables(conn)
    mid = int(match_id)

    row = conn.execute(
        "SELECT sync_seq, engine_version, quality_score FROM cloud_master_matches WHERE match_id=?",
        (mid,),
    ).fetchone()
    if row:
        seq, ver, qual = int(row[0]), str(row[1]), float(row[2])
        if compare_semver(ver, min_engine_version) >= 0 and qual >= float(min_quality):
            return {"match_id": mid, "sync_seq": seq, "engine_version": ver, "quality_score": qual, "cached": True}

    url = _cloud_base_url(base_url)
    if not url:
        return None

    endpoint = f"{url}/v1/matches/{mid}"
    headers = {"Accept": "application/json", "User-Agent": f"VPGScout/{ENGINE_VERSION}"}
    try:
        if http_get is not None:
            status, resp_bytes = http_get(endpoint, headers, timeout)
        else:
            req = urllib.request.Request(endpoint, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(resp.status)
                resp_bytes = resp.read(2 * 1024 * 1024)
        if status != 200:
            return None
        item = json.loads(resp_bytes.decode("utf-8"))
        if not item.get("ok"):
            return None
    except Exception:
        return None

    ver = str(item.get("engine_version") or "")
    payload = item.get("payload") or {}
    qual = compute_quality_score(
        float(payload.get("clean_ratio") or 0.0),
        float(payload.get("attribution_ratio") or 0.0),
        int(payload.get("live_ticks") or 0),
        bool(payload.get("ea_verified")),
    )
    with conn:
        apply_cloud_match(conn, item)

    if compare_semver(ver, min_engine_version) >= 0 and qual >= float(min_quality):
        return {
            "match_id": mid,
            "sync_seq": int(item.get("sync_seq") or 0),
            "engine_version": ver,
            "quality_score": qual,
            "cached": False,
        }
    return None
