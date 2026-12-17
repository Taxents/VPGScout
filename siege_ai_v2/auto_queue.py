"""Siege Studio Automated VPG League Scanner, Twitch GraphQL VOD Resolver & Zero-Upload Queue Worker.

CLI actions (invoked cleanly by siege-studio.exe with zero orphan background daemons):
  python -m siege_ai_v2.auto_queue --action scan
  python -m siege_ai_v2.auto_queue --action process-next --throttle balanced
  python -m siege_ai_v2.auto_queue --action status
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Set, Tuple

from .config import DEFAULT_DB_PATH, DEFAULT_RUNS_DIR
from .hls_streamer import (
    SubOnlyVodError,
    download_clipped_temp_fallback,
    is_fc27_running,
    probe_live_kickoff_offset_hls,
    resolve_twitch_hls_url,
    stream_hls_slice_to_memory,
)
from . import fixtures,queue_lease,scheduling,source_history,scouting_feed
from contextlib import closing

VPG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json",
}
TWITCH_GQL_HEADERS = {
    "Client-ID": "kimne78kx3ncx6brgo4mv6wki5h1ko",
    "User-Agent": VPG_HEADERS["User-Agent"],
    "Content-Type": "application/json",
}

# Exponential backoff delays (minutes) for WAITING_VOD before final NO_VOD
BACKOFF_MINUTES = [30, 120, 480, 1440]

# Seed verified Siege & UK/EU channels (supplemented dynamically by teams/{slug}/streams & player_meta)
KNOWN_CLUB_TWITCH_SEEDS: Dict[str, List[str]] = {
    "siege": ["ryan2vx", "itznien", "anas70j", "cnrd15", "taxents", "vepznr1gk"],
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def parse_twitch_login(val: Optional[str]) -> Optional[str]:
    if not val or not isinstance(val, str):
        return None
    s = val.strip().rstrip("/")
    if not s:
        return None
    m = re.fullmatch(r"(?:(?:https?://)?(?:www\.|m\.)?twitch\.tv/)([A-Za-z0-9_]{3,25})(?:[?#].*)?", s, re.I)
    if m:
        login = m.group(1).lower()
        return login if login not in ("videos", "directory", "downloads", "settings", "clip") else None
    if re.fullmatch(r"[A-Za-z0-9_]{3,25}", s):
        return s.lower()
    return None


def vpg_get(path: str, timeout: int = 18, *, conn=None) -> Optional[object]:
    if scouting_feed.cooling(conn):
        return None
    url = f"https://api.virtualprogaming.com/public/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers=VPG_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        err.close()
        if err.code in (429,503):
            scouting_feed.retry_after(conn, err.headers)
        return None
    except (OSError,ValueError):
        return None


def twitch_user_vods(login: str, first: int = 10) -> List[Dict]:
    """Fetch recent Twitch ARCHIVE VODs via public GraphQL (~120ms)."""
    query = {
        "query": """
        query($login: String!, $first: Int!) {
          user(login: $login) {
            login
            videos(first: $first, type: ARCHIVE, sort: TIME) {
              edges {
                node {
                  id
                  title
                  createdAt
                  lengthSeconds
                  game { name }
                }
              }
            }
          }
        }
        """,
        "variables": {"login": login.lower(), "first": first},
    }
    req = urllib.request.Request(
        "https://gql.twitch.tv/gql",
        data=json.dumps(query).encode("utf-8"),
        headers=TWITCH_GQL_HEADERS,
    )
    try:
        with urllib.request.urlopen(req, timeout=14) as r:
            data = json.loads(r.read().decode("utf-8"))
        if not isinstance(data,dict) or data.get('errors'):
            raise RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE')
        user = data['data']['user']
        if user is None:
            return []
        edges = user['videos']['edges']
        if not isinstance(edges,list) or any(not isinstance(e.get('node'),dict) for e in edges):
            raise RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE')
        return [e['node'] for e in edges]
    except urllib.error.HTTPError as he:
        he.close()
        if he.code == 429:
            raise RuntimeError("TWITCH_RATE_LIMIT") from he
        raise RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE') from he
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as err:
        raise RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE') from err


# ==================== 1. SQLITE SCHEMA BOOTSTRAP ====================

def ensure_auto_queue_schema(conn: sqlite3.Connection) -> None:
    from . import vpg_handles
    vpg_handles.install(conn)
    cur = conn.cursor()
    cur.execute(
        """CREATE TABLE IF NOT EXISTS league_tracking_settings (
            league_slug TEXT PRIMARY KEY,
            detail_level TEXT NOT NULL DEFAULT 'stats_only',
            club_scope TEXT NOT NULL DEFAULT 'all',
            backfill_days INTEGER NOT NULL DEFAULT 7,
            keep_vod_frames INTEGER NOT NULL DEFAULT 0,
            updated_utc TEXT DEFAULT ''
        )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS vod_processing_queue (
            match_id INTEGER PRIMARY KEY,
            league_slug TEXT NOT NULL DEFAULT '',
            home_team TEXT NOT NULL DEFAULT '',
            away_team TEXT NOT NULL DEFAULT '',
            home_slug TEXT NOT NULL DEFAULT '',
            away_slug TEXT NOT NULL DEFAULT '',
            score_str TEXT NOT NULL DEFAULT '',
            kickoff_utc TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'QUEUED',
            priority INTEGER NOT NULL DEFAULT 50,
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_id TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            seek_offset_s INTEGER DEFAULT 0,
            stream_mode TEXT DEFAULT '',
            run_id TEXT DEFAULT '',
            progress_pct INTEGER DEFAULT 0,
            stage_msg TEXT DEFAULT '',
            error_msg TEXT DEFAULT '',
            updated_utc TEXT DEFAULT ''
        )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS twitch_channels (
            entity_type TEXT NOT NULL,
            entity_key TEXT NOT NULL,
            twitch_login TEXT NOT NULL,
            club_name TEXT DEFAULT '',
            vod_hits INTEGER NOT NULL DEFAULT 0,
            vod_misses INTEGER NOT NULL DEFAULT 0,
            sub_only_until_utc TEXT DEFAULT '',
            updated_utc TEXT DEFAULT '',
            PRIMARY KEY (entity_type, entity_key, twitch_login)
        )"""
    )
    cur.execute(
        """CREATE TABLE IF NOT EXISTS vod_runs_meta (
            run_id TEXT PRIMARY KEY,
            match_id INTEGER,
            league_slug TEXT DEFAULT '',
            home_team TEXT DEFAULT '',
            away_team TEXT DEFAULT '',
            score_str TEXT DEFAULT '',
            kickoff_utc TEXT DEFAULT '',
            twitch_channel TEXT DEFAULT '',
            vod_url TEXT DEFAULT '',
            home_xg REAL DEFAULT 0.0,
            away_xg REAL DEFAULT 0.0,
            home_vaep REAL DEFAULT 0.0,
            away_vaep REAL DEFAULT 0.0,
            home_ppda REAL DEFAULT 0.0,
            away_ppda REAL DEFAULT 0.0,
            tactical_brief TEXT DEFAULT '',
            has_frames INTEGER DEFAULT 1,
            created_utc TEXT DEFAULT ''
        )"""
    )

    # Seed league_tracking_settings from verified leagues.sync_mode if empty
    now = _iso(_now_utc())
    try:
        rows = cur.execute("SELECT league_slug, COALESCE(sync_mode, 'stats_only') FROM leagues").fetchall()
        for slug, mode in rows:
            cur.execute(
                """INSERT OR IGNORE INTO league_tracking_settings
                   (league_slug, detail_level, club_scope, backfill_days, keep_vod_frames, updated_utc)
                   VALUES (?, ?, 'all', 7, 0, ?)""",
                (slug, mode, now),
            )
    except Exception:
        pass

    queue_lease.install(conn)
    source_history.install(conn)
    cur.execute("CREATE TABLE IF NOT EXISTS vod_restricted(vod_id TEXT PRIMARY KEY,until_utc TEXT NOT NULL)")
    cur.execute("CREATE INDEX IF NOT EXISTS queue_ready ON vod_processing_queue(status,next_retry_utc,priority)")
    cur.execute("""CREATE TABLE IF NOT EXISTS vod_catalogue (
        login TEXT PRIMARY KEY, fetched TEXT NOT NULL, payload TEXT NOT NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS match_windows(
        match_id INTEGER, vod_id TEXT, start_s INTEGER NOT NULL, end_s INTEGER NOT NULL,
        home_tag TEXT, away_tag TEXT, score TEXT, evidence TEXT, PRIMARY KEY(match_id,vod_id))""")
    if not any(r[1]=="coverage_json" for r in cur.execute("PRAGMA table_info(vod_runs_meta)")):
        cur.execute("ALTER TABLE vod_runs_meta ADD COLUMN coverage_json TEXT")
    cur.execute("""UPDATE vod_processing_queue SET status='REVIEW',stage_msg='Legacy clip without coverage checks'
                   WHERE status='DONE' AND run_id IN (SELECT run_id FROM vod_runs_meta WHERE coverage_json IS NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS stream_checks (
        slug TEXT PRIMARY KEY, fetched TEXT NOT NULL)""")
    cur.execute("CREATE TABLE IF NOT EXISTS vpg_cooldown(id INTEGER PRIMARY KEY,retry_after REAL NOT NULL)")
    cur.execute("""CREATE TABLE IF NOT EXISTS player_stream_checks(
        vpg_user_id INTEGER PRIMARY KEY, twitch_login TEXT, fetched TEXT NOT NULL)""")
    # Seed known Siege Twitch channels
    for club_key, logins in KNOWN_CLUB_TWITCH_SEEDS.items():
        for login in logins:
            cur.execute(
                """INSERT OR IGNORE INTO twitch_channels
                   (entity_type, entity_key, twitch_login, club_name, vod_hits, updated_utc)
                   VALUES ('CLUB', ?, ?, 'Siege', 2, ?)""",
                (club_key, login, now),
            )
    conn.commit()


# ==================== 2. 4-LAYER DEFAULT WIN / FORFEIT GATE ====================

def _extract_club_name_slug(match_obj: Dict, side: str) -> Tuple[str, str]:
    obj = match_obj.get(f"{side}_team") or match_obj.get(side)
    if isinstance(obj, dict):
        name = str(obj.get("name") or obj.get("club_name") or "").strip()
        slug = str(obj.get("slug") or name.lower().replace(" ", "-")).strip()
        return name, slug
    name = str(match_obj.get(f"{side}_name") or match_obj.get(f"{side}_team_name") or obj or "").strip()
    slug = str(match_obj.get(f"{side}_slug") or match_obj.get(f"{side}_team_slug") or name.replace(" ", "-")).strip()
    return name, slug


def scan_tracked_leagues(db_path: Path = DEFAULT_DB_PATH, limit_per_league: int = 30, *, manual=False, matchday=False) -> Dict:
    with closing(sqlite3.connect(str(db_path),timeout=20)) as conn, \
            closing(scouting_feed.Session(conn, VPG_HEADERS, vpg_get)) as get:
        ensure_auto_queue_schema(conn)
        from . import scouting_boards, scouting_standings
        def paused():
            return scouting_feed.cooling(conn) or is_fc27_running()
        if paused():
            return dict(paused=True, scanned_leagues=0, lineups=0, errors=[], enqueued=0)
        if matchday:
            from .scouting_matchday import drain
            return drain(conn,get,_extract_club_name_slug,_now_utc(),paused)
        result = fixtures.scan(conn,get,_extract_club_name_slug,_now_utc(),limit_per_league,
                               force=manual,paused=paused)
        result["standings"] = scouting_standings.sync_due(conn, get, paused=paused, force=manual)
        result["boards"] = scouting_boards.sync_due(conn, get, paused=paused)
        result["paused"] = paused()
        return result


# ==================== 4. LINKED TWITCH CHANNEL GRAPH & GRAPHQL VOD RESOLVER ====================

def gather_linked_twitch_channels(
    conn: sqlite3.Connection,
    match_id: int,
    home_team: str,
    home_slug: str,
    away_team: str,
    away_slug: str,
    enrich_api_limit: int = 4,
    *, only_team: Optional[str] = None, attempt: int = 0,
) -> List[str]:
    """Resolve ordered candidate Twitch logins for BOTH clubs & players who played this exact match.

    Priority order:
      1. Channels with highest historical `vod_hits` in `twitch_channels` (skipping sub-only cooldown channels!)
      2. Official club streams from `GET teams/{slug}/streams/`
      3. Linked Twitch accounts of the exact 22 players from `player_matches` -> `player_meta.twitch_login`
      4. Signed club players (`club_contracts` -> `player_meta.twitch_login`)
      5. Polite live lookup (`GET users/{username}/`) for up to `enrich_api_limit` uncached match players (only `twitch` field!)
    """
    cur = conn.cursor()
    now = _now_utc()
    now_iso = _iso(now)

    # Track cooldowns for sub-only channels
    sub_blocked: Set[str] = set()
    hit_scores: Dict[str, int] = {}
    for login, hits, misses, sub_until in cur.execute(
        "SELECT twitch_login, vod_hits, vod_misses, COALESCE(sub_only_until_utc,'') FROM twitch_channels"
    ).fetchall():
        l = str(login).lower()
        hit_scores[l] = max(hit_scores.get(l, 0), int(hits or 0) * 3 - int(misses or 0))
        su = _parse_iso(sub_until)
        if su is not None and su > now:
            sub_blocked.add(l)

    candidates: Dict[str, int] = {}
    represented={home_team:set(),away_team:set()}

    def add_cand(raw_val: Optional[str], base_boost: int, entity_type: str = "", entity_key: str = "", club_nm: str = "") -> None:
        login = parse_twitch_login(raw_val)
        if not login or login in sub_blocked:
            return
        if club_nm in represented and base_boost>=30:
            represented[club_nm].add(login)
        sc = base_boost + hit_scores.get(login, 0)
        if login not in candidates or sc > candidates[login]:
            candidates[login] = sc
        if entity_type and entity_key:
            try:
                cur.execute(
                    """INSERT OR IGNORE INTO twitch_channels
                       (entity_type, entity_key, twitch_login, club_name, updated_utc)
                       VALUES (?,?,?,?,?)""",
                    (entity_type, entity_key.lower(), login, club_nm, now_iso),
                )
            except Exception:
                pass

    clubs=[(home_team,home_slug),(away_team,away_slug)]
    if only_team is not None:
        clubs=[pair for pair in clubs if pair[0]==only_team]
        if len(clubs)!=1:raise ValueError('Ambiguous perspective')
    # Source 1: Cached club channels
    for nm, sl in clubs:
        for key in {nm.lower(), sl.lower()}:
            if not key:
                continue
            for (lg,) in cur.execute(
                """SELECT twitch_login FROM twitch_channels WHERE entity_type='CLUB'
                   AND (LOWER(entity_key)=? OR LOWER(club_name)=?)""",
                (key, nm.lower()),
            ).fetchall():
                add_cand(lg, 30,club_nm=nm)

    # Source 2: Official Club Streams (`GET teams/{slug}/streams/`) — cached 24h once per club
    for nm, sl in clubs:
        if not sl or cur.execute("SELECT 1 FROM stream_checks WHERE slug=? AND fetched>=?",
                (sl,_iso(now-timedelta(hours=24)))).fetchone():
            continue
        conn.commit()
        streams = vpg_get(f"teams/{urllib.request.quote(sl,safe='')}/streams/",conn=conn)
        if isinstance(streams,(list,dict)):
            cur.execute("INSERT OR REPLACE INTO stream_checks VALUES(?,?)",(sl,now_iso))
        slist = streams if isinstance(streams, list) else (streams.get("results") or streams.get("streams") or [] if isinstance(streams, dict) else [])
        for s in slist:
            if isinstance(s, dict):
                for k in ("url", "link", "twitch", "channel", "name"):
                    if s.get(k):
                        add_cand(str(s[k]), 40, "CLUB", sl, nm)
                        break

    # Source 2b: If club has NO linked club Twitch, fall back to other signed players' cached Twitch
    # (and run live lookup at most once per club per 24h via stream_checks, never per match).
    for nm, sl in clubs:
        if represented.get(nm) or not sl:
            continue
        for (lg,) in cur.execute(
            """SELECT DISTINCT pm.twitch_login FROM club_contracts cc
               JOIN player_meta pm ON LOWER(pm.username)=LOWER(cc.username)
               WHERE cc.team_slug=? COLLATE NOCASE AND cc.status='active'
                 AND COALESCE(pm.twitch_login,'')!=''""",
            (sl,),
        ).fetchall():
            add_cand(lg, 28, club_nm=nm)
        if represented.get(nm):
            continue
        signed_key = f"{sl.lower()}:signed"
        if cur.execute("SELECT 1 FROM stream_checks WHERE slug=? AND fetched>=?",
                       (signed_key, _iso(now - timedelta(hours=24)))).fetchone():
            continue
        cur.execute("INSERT OR REPLACE INTO stream_checks VALUES(?,?)", (signed_key, now_iso))
        if enrich_api_limit > 0:
            signed_names = [r[0] for r in cur.execute(
                """SELECT DISTINCT cc.username FROM club_contracts cc
                   LEFT JOIN player_meta pm ON LOWER(pm.username)=LOWER(cc.username)
                   WHERE cc.team_slug=? COLLATE NOCASE AND cc.status='active'
                     AND (pm.username IS NULL OR COALESCE(pm.twitch_login,'')='')
                   LIMIT ?""",
                (sl, min(3, enrich_api_limit)),
            ).fetchall()]
            for su in signed_names:
                conn.commit()
                time.sleep(.15)
                data = vpg_get(f"users/{urllib.request.quote(su, safe='')}/", conn=conn)
                if not isinstance(data, dict) or 'twitch' not in data:
                    continue
                lg = parse_twitch_login(data.get('twitch'))
                uid_val = data.get('id')
                if isinstance(uid_val, int) and uid_val > 0:
                    cur.execute("INSERT OR REPLACE INTO player_stream_checks VALUES(?,?,?)", (uid_val, lg, now_iso))
                if lg:
                    add_cand(lg, 28, "PLAYER_ID" if isinstance(uid_val, int) and uid_val > 0 else "CLUB",
                             str(uid_val) if isinstance(uid_val, int) and uid_val > 0 else sl, nm)
                    break

    # A name may have been reassigned since kickoff. Use provider IDs even
    # when the current player profile or contract uses a different handle.
    members = cur.execute("""SELECT p.vpg_user_id,min(p.username),min(p.team_name)
        FROM player_matches p WHERE p.match_id=? AND p.vpg_user_id>0
        AND p.team_name IN (?,?) GROUP BY p.vpg_user_id HAVING count(*)=1
        ORDER BY p.vpg_user_id""",(match_id,home_team,away_team)).fetchall()
    if only_team is not None:
        members=[p for p in members if p[2]==only_team]
    active = {uid for uid,_,_ in members}
    reserves = []
    if only_team is None and cur.execute("SELECT 1 FROM sqlite_master WHERE name='studio_references'").fetchone():
        for nm,sl in [(home_team,home_slug),(away_team,away_slug)]:
            if sl:
                reserves.extend((uid,nm) for uid, in cur.execute("""
                    SELECT DISTINCT b.vpg_user_id FROM club_contracts cc JOIN studio_references b
                    ON b.kind='contract' AND b.owner=cc.team_slug AND b.slot=cc.username
                    AND b.original_name=cc.username AND b.state='linked'
                    WHERE cc.team_slug=? COLLATE NOCASE AND cc.status='active' AND b.vpg_user_id>0""",
                    (sl,)) if uid not in active)
    missing = {home_team:[],away_team:[]}
    cutoff = _iso(now-timedelta(hours=24))
    for uid,u,nm in [*members,*((uid,None,nm) for uid,nm in reserves)]:
        cached = cur.execute("SELECT twitch_login,fetched FROM player_stream_checks WHERE vpg_user_id=?",
                             (uid,)).fetchone()
        login = None
        if cached and cached[1]>=cutoff:
            login = cached[0]
        else:
            profile = cur.execute("""SELECT username,twitch_login,hydrated_utc FROM player_meta
                WHERE vpg_user_id=? ORDER BY hydrated_utc DESC,username LIMIT 1""",(uid,)).fetchone()
            if profile:
                login = parse_twitch_login(profile[1])
            if u and (cached or not login or (profile[2] or '')<cutoff):
                missing[nm].append((cached[1] if cached else '',uid,profile[0] if profile else u,nm))
        if login and (not cached or cached[1]>=cutoff):
            add_cand(login,35 if u else 25,"PLAYER_ID",str(uid),nm)

    # Spread the bounded enrichment budget over both elevens on successive checks.
    # An empty contract-derived profile has never been checked for a Twitch link.
    # Only current participants and club streams count as representation.
    # Rotate unresolved lookups on retry so renamed accounts cannot consume every turn.
    ranked=[]
    for nm,team in missing.items():
        if not team:continue
        if only_team is None and not attempt and len(candidates)>=3 and represented[nm]:continue
        ordered=sorted(team)
        offset=(max(0,attempt)*max(1,enrich_api_limit//2))%len(ordered)
        for i,item in enumerate(ordered[offset:]+ordered[:offset]):
            ranked.append((i,len(represented[nm]),item))
    if ranked:
        for _,_,(_,uid,u,nm) in sorted(ranked)[:max(0,enrich_api_limit)]:
            conn.commit()
            time.sleep(.15)
            data = vpg_get(f"users/{urllib.request.quote(u,safe='')}/",conn=conn)
            if not isinstance(data,dict) or type(data.get('id')) is not int or data['id']!=uid or 'twitch' not in data:
                continue
            login = parse_twitch_login(data['twitch'])
            if data['twitch'] and not login:
                continue
            from . import vpg_handles
            if any(k in data for k in vpg_handles.FIELDS):
                vpg_handles.cache_profile(conn,uid,u,data)
            cur.execute("INSERT OR REPLACE INTO player_stream_checks VALUES(?,?,?)",(uid,login,now_iso))
            if login:
                add_cand(login,35,"PLAYER_ID",str(uid),nm)

    conn.commit()
    ordered = sorted(candidates.items(), key=lambda kv: kv[1], reverse=True)
    return [k for k, _ in ordered]


def find_matching_twitch_vod(
    conn: sqlite3.Connection,
    channels: List[str],
    kickoff_utc_str: str,
    skip_vods=(),
    *, exclude_vods=(),
) -> Optional[Dict]:
    """Prefer a new perspective over a recently unsuccessful window on this fixture."""
    ko = _parse_iso(kickoff_utc_str)
    if ko is None:
        return None
    now = _now_utc()
    stamp = _iso(now)
    failed = False
    deferred = []
    seen = {str(v) for v in exclude_vods}

    def playable(login,vod_id,offset,duration,title):
        nonlocal failed
        try:
            url,height = resolve_twitch_hls_url(vod_id, prefer_height=1080)
            return dict(channel=login,vod_id=vod_id,vod_url=f'https://www.twitch.tv/videos/{vod_id}',
                        hls_url=url,hls_height=height,vod_length_s=duration,est_offset_s=offset,title=title)
        except SubOnlyVodError:
            # One locked archive is not evidence that every replay is restricted.
            with conn:
                conn.execute("INSERT OR REPLACE INTO vod_restricted VALUES(?,?)",
                             (vod_id,_iso(now+timedelta(days=7))))
        except (RuntimeError,ValueError,OSError) as exc:
            if "TWITCH_RATE_LIMIT" in str(exc):
                raise
            failed=True

    for login in dict.fromkeys(channels):
        cached = conn.execute("SELECT payload FROM vod_catalogue WHERE login=? AND fetched>=?",
            (login,_iso(now-timedelta(minutes=20)))).fetchone()
        try:
            vods=json.loads(cached[0]) if cached else None
        except (ValueError,TypeError):
            vods=None
        if not isinstance(vods,list):
            time.sleep(.45)
            try:
                vods=twitch_user_vods(login,first=50)
            except RuntimeError as err:
                if str(err)!='TWITCH_CATALOGUE_UNAVAILABLE':
                    raise
                failed=True
                continue
            with conn:
                conn.execute("INSERT OR REPLACE INTO vod_catalogue VALUES(?,?,?)",(login,stamp,json.dumps(vods)))
        for v in vods:
            if not isinstance(v,dict):
                continue
            start=_parse_iso(v.get('createdAt'))
            duration=v.get('lengthSeconds')
            if start is None or type(duration) is not int or not 480<=duration<=7*86400:
                continue
            game=v.get('game') or {}
            name=str(game.get('name') or '').lower() if isinstance(game,dict) else ''
            if name and not any(tok in name for tok in ("fc","fifa","football","soccer","sports")):
                continue
            if not start-timedelta(minutes=15)<=ko<=start+timedelta(seconds=duration,minutes=10):
                continue
            vod_id=str(v.get('id',''))
            if not re.fullmatch('[0-9]+',vod_id) or vod_id in seen:
                continue
            seen.add(vod_id)
            if conn.execute("SELECT 1 FROM vod_restricted WHERE vod_id=? AND until_utc>?",(vod_id,stamp)).fetchone():
                continue
            offset=int(max(0,min(duration-600,(ko-start).total_seconds()-120)))
            candidate=(login,vod_id,offset,duration,str(v.get('title') or ''))
            if vod_id in skip_vods:
                deferred.append(candidate)
            elif result:=playable(*candidate):
                return result
    for candidate in deferred:
        if result:=playable(*candidate):
            return result
    if failed:
        raise RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE')
    return None


# ==================== 5. SINGLE-JOB BACKGROUND WORKER ====================

def _update_job(conn: sqlite3.Connection, match_id: int, **fields) -> None:
    fields["updated_utc"] = _iso(_now_utc())
    cols = ", ".join(f"{k}=?" for k in fields.keys())
    vals = list(fields.values()) + [match_id]
    conn.execute(f"UPDATE vod_processing_queue SET {cols} WHERE match_id=?", vals)
    conn.commit()


def process_next_queued_match(
    db_path: Path = DEFAULT_DB_PATH,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    throttle: str = "balanced",
    max_duration_s: int = 1140,
    target_fps: float = 10.0,
    screen_only: bool = False,
) -> Dict:
    """Claim one ready job, decode a bounded slice, run the local review and persist."""
    if is_fc27_running():
        return {"status": "PAUSED_GAMING", "message": "GPU queue paused while FC is running or process visibility is unavailable"}

    with queue_lease.worker_lock(db_path) as lock_id, closing(sqlite3.connect(str(db_path),timeout=20)) as conn:
        if not lock_id:return {"status":"IDLE","message":"Another local analysis worker is active"}
        try:
            return _process(conn,db_path,runs_dir,throttle,max_duration_s,target_fps,screen_only,lock_id)
        except queue_lease.LostLease:
            return {"status":"CANCELLED","message":"Job ownership changed"}


def _process(conn,db_path,runs_dir,throttle,max_duration_s,target_fps,screen_only,lock_id):
    ensure_auto_queue_schema(conn)
    cur = conn.cursor()
    now = _now_utc()

    conn.execute('BEGIN IMMEDIATE')
    queue_lease.recover_interrupted(conn,lock_id)
    # Older workers have no sidecar registration. Keep the existing expiry for those.
    stale_cut = _iso(now - timedelta(minutes=45))
    cur.execute(
        "UPDATE vod_processing_queue SET status='QUEUED', stage_msg='Recovered after app restart' WHERE status='PROCESSING' AND (julianday(updated_utc)<julianday(?) OR match_id IN (SELECT match_id FROM vod_job_leases WHERE julianday(expires_utc)<=julianday('now')))",
        (stale_cut,),
    )
    conn.commit()

    conn.execute("BEGIN IMMEDIATE")
    row = scheduling.next_ready(conn,screen_only)

    if not row:
        return {"status": "IDLE", "message": "No ready matches in queue"}

    mid, lslug, hteam, ateam, hslug, aslug, score_str, ko_utc, attempts, priority,prior = row
    attempts = int(attempts or 0)

    # Limit bulk storage. Retain frames for explicit requests and recent priority games.
    set_row = cur.execute(
        "SELECT COALESCE(keep_vod_frames, 0) FROM league_tracking_settings WHERE league_slug=?",
        (lslug,),
    ).fetchone()
    recent = (_parse_iso(ko_utc) or now) >= now-timedelta(days=7)
    keep_frames = (priority>=190 or (priority>=85 and recent)
                   or (set_row is not None and int(set_row[0]) == 1))

    job=queue_lease.Lease(mid,runs_dir)
    job.claim(conn,lock_id)
    conn.commit()

    def schedule(reason):
        return _schedule_backoff_or_stop(conn,mid,attempts,ko_utc,reason,job=job)


    try:
        target_fps = min(target_fps, {"eco":4., "balanced":6., "full":10.}[throttle])
        lineup = cur.execute("""SELECT count(*),count(DISTINCT CASE WHEN vpg_user_id>0 THEN vpg_user_id END),
                sum(team_name=?),sum(team_name=?) FROM player_matches WHERE match_id=?""",(hteam,ateam,mid)).fetchone()
        if tuple(lineup)!=(22,22,11,11) and fixtures.needs_lineup(conn,mid,now):
            fixtures.hydrate(conn,mid,lambda path:vpg_get(path,conn=conn),job=job)
            if cur.execute("SELECT status FROM vod_processing_queue WHERE match_id=?",(mid,)).fetchone()[0] != "PROCESSING":
                return {"status":"SKIPPED_DEFAULT","match_id":mid}
            slugs = cur.execute("SELECT home_slug,away_slug FROM fixtures WHERE match_id=?",(mid,)).fetchone()
            if slugs:
                hslug,aslug=slugs
        bound=conn.execute(f"""SELECT w.vod_id,q.twitch_channel,w.start_s,w.end_s
            FROM match_windows w JOIN vod_processing_queue q ON q.match_id=w.match_id AND q.vod_id=w.vod_id
            WHERE w.match_id=? AND w.score=? AND {scheduling.CURRENT_WINDOW}""",(mid,score_str)).fetchone()
        vod=None
        if bound and re.fullmatch(r"[0-9]+",bound[0]):
            try:
                url,height=resolve_twitch_hls_url(bound[0],prefer_height=1080)
                vod=dict(vod_id=bound[0],channel=bound[1],hls_url=url,hls_height=height,
                         vod_url=f"https://www.twitch.tv/videos/{bound[0]}",est_offset_s=bound[2],
                         vod_length_s=bound[3])
            except (SubOnlyVodError,OSError,RuntimeError,ValueError):
                # The indexed archive may have expired. Keep other perspectives eligible.
                pass
        if screen_only and not vod:
            raise RuntimeError('Bound replay unavailable')
        channels = [] if vod else gather_linked_twitch_channels(conn, mid, hteam, hslug, ateam, aslug,attempt=attempts)
        if not channels and not vod:
            status = schedule("No linked Twitch channels found for either club")
            return {"status": status, "match_id": mid, "reason": "no_channels"}

        if not vod:
            job.update(conn,progress_pct=5, stage_msg=f"Searching {len(channels)} linked Twitch channels...")
            pivot = attempts % len(channels)
            ordered = channels[pivot:]+channels[:pivot]
            excluded = source_history.recent_failures(conn,mid)
            vod = find_matching_twitch_vod(conn, ordered, ko_utc, excluded)

        if vod is None:
            status = schedule(f"No public VOD yet across {len(channels)} linked channels")
            return {"status": status, "match_id": mid, "reason": "no_vod_yet"}

        job.update(conn,twitch_channel=vod["channel"],
            vod_id=vod["vod_id"],
            vod_url=vod["vod_url"],
            progress_pct=8,
            stage_msg=f"Found @{vod['channel']} VOD — locating exact kickoff window...",
        )

        from . import lobby,pair_worker,vpg_handles
        def roster_now():
            try:return lobby.roster(conn,mid,[hteam,ateam])
            except (ValueError,sqlite3.Error):return []
        participants=roster_now()
        proposed={}
        def check_lobby(start):
            if len(proposed)>=2 or len(participants)!=22 or start<8:return False
            if start not in proposed:
                proposed[start]=None
                def notify():
                    if is_fc27_running():raise InterruptedError('Game running')
                    job.update(conn,progress_pct=9,stage_msg='Checking lineup before unfamiliar scoreboard')
                try:
                    card=lobby.probe(vod['hls_url'],start,participants,notify,
                        lambda:vpg_handles.lookup(conn,participants,lambda path,timeout:vpg_get(path,timeout,conn=conn),notify))
                    if pair_worker.strong(card):proposed[start]=card
                except InterruptedError:raise
                except Exception:return False
            return bool(proposed[start])

        cached_window=conn.execute(f"""SELECT w.start_s,w.end_s,w.home_tag,w.away_tag
                FROM match_windows w JOIN vod_processing_queue q ON q.match_id=w.match_id
                WHERE w.match_id=? AND w.vod_id=? AND w.score=? AND {scheduling.CURRENT_WINDOW}""",
                (mid,vod["vod_id"],score_str)).fetchone()
        if screen_only and not cached_window:raise RuntimeError('Window changed during claim')
        if cached_window:
            exact_offset_s=max(0,cached_window[0]-20)
            max_duration_s=min(max_duration_s,cached_window[1]+35-exact_offset_s)
        else:
            abbr=dict(conn.execute("SELECT team_name,team_abbr FROM clubs WHERE team_name IN (?,?)",(hteam,ateam)))
            exact_offset_s = probe_live_kickoff_offset_hls(
                vod["hls_url"],est_offset_s=vod["est_offset_s"],vod_length_s=vod["vod_length_s"],
                teams=(hteam,ateam),abbreviations=(abbr.get(hteam),abbr.get(ateam)),
                check_lobby=check_lobby if len(participants)==22 and not screen_only else None)
        run_id = f"auto_{mid}_{re.sub(r'[^a-z0-9]+', '_', hteam.lower()).strip('_')}_vs_{re.sub(r'[^a-z0-9]+', '_', ateam.lower()).strip('_')}"[:56]
        if cached_window:
            run_id += f"_at_{exact_offset_s}"

        job.update(conn,seek_offset_s=exact_offset_s,
            stream_mode="hls_pipe",
            progress_pct=10,
            stage_msg=f"Streaming 720p HLS from @{vod['channel']} @ {exact_offset_s}s...",
        )

        from .pipeline import run_v2_pipeline, InsufficientCoverage
        # Primary: compressed indexed frame store with bounded RAM
        pre_streamed = None
        temp_wav_to_delete: Optional[str] = None
        temp_mp4_to_delete: Optional[Path] = None
        stream_mode = "hls_pipe"
        job.bind_inputs(conn)
        original=participants
        participants=roster_now()
        lobby_data=proposed.get(exact_offset_s) if original==participants else None

        try:
            last_check = 0.
            def _p_cb(st,pct,msg):
                nonlocal last_check
                if time.monotonic()-last_check < 3 and pct<94:
                    return
                last_check = time.monotonic()
                if is_fc27_running():
                    raise InterruptedError("Game running")
                row = conn.execute("SELECT status FROM vod_processing_queue WHERE match_id=?", (mid,)).fetchone()
                if not row or row[0]!="PROCESSING":
                    raise InterruptedError("Job cancelled")
                job.update(conn,progress_pct=pct,stage_msg=msg)

            if participants and exact_offset_s>=8 and vod["hls_url"].startswith("https://"):
                try:
                    from . import vpg_handles
                    def gaming_handles():
                        return vpg_handles.lookup(conn,participants,lambda path,timeout:vpg_get(path,timeout,conn=conn),
                            lambda:_p_cb("LOBBY",10,"Checking VPG gaming handles..."))
                    lobby_data=lobby_data or lobby.probe(vod["hls_url"],exact_offset_s,participants,
                        lambda:_p_cb("LOBBY",10,"Reading pre-match lineup..."),gaming_handles)
                except InterruptedError:
                    raise
                except Exception:
                    # The verified match can still use the fixture roster without lobby OCR.
                    lobby_data=None
            pre_streamed = stream_hls_slice_to_memory(
                hls_url=vod["hls_url"],
                start_s=exact_offset_s,
                duration_s=max_duration_s,
                target_fps=target_fps,
                extract_audio=not screen_only,
                progress_cb=_p_cb,
                track_symbols=bool(participants),
                native_height=vod.get("hls_height") if participants and not screen_only else None,
                interleaved=True,  # Active only for eligible paired radar jobs below.
                radar_pairs=bool(participants and lobby_data and not screen_only and
                                 throttle=='balanced' and target_fps==6 and
                                 sum(bool(s.get('uid')) and s.get('exact_reads',0)>=2
                                     for s in lobby_data.get('slots',[]))>=4),
            )
            temp_wav_to_delete = pre_streamed.get("audio_16k_path")
            if len(pre_streamed["frames"]) < int(target_fps * min(480,max_duration_s*.85)):
                raise RuntimeError(f"HLS stream short ({len(pre_streamed['frames'])} frames) — triggering temp fallback")
        except InterruptedError:
            raise
        except Exception as hls_err:
            if screen_only:
                if pre_streamed:pre_streamed['frames'].close()
                raise
            # Automatic fallback: clipped temp MP4 in %TEMP% with guaranteed finally: unlink()!
            stream_mode = "temp_mp4"
            job.update(conn,stream_mode=stream_mode, progress_pct=12, stage_msg="HLS dropped — downloading temp match slice (auto-deletes)...")
            if pre_streamed:
                pre_streamed["frames"].close()
            if temp_wav_to_delete:
                Path(temp_wav_to_delete).unlink(missing_ok=True)
            pre_streamed = None
            temp_mp4_to_delete = download_clipped_temp_fallback(vod["vod_url"], exact_offset_s, max_duration_s)

        try:
            job.update(conn,progress_pct=15, stage_msg="Checking match coverage...")
            if screen_only:
                from .camera_screen import screen
                import cv2,torch
                torch.set_num_threads(3)
                cv2.setNumThreads(2)
                folder=job.root/'.screens'/job.token
                result=screen(pre_streamed['frames'],(),pre_streamed['eff_fps'],mid,[hteam,ateam],
                    tuple(cached_window[2:]),score_str,participants,'auto',folder,
                    exact_offset_s,vod['vod_url'],lobby_data,pre_streamed.get('symbols'),_p_cb)
                _p_cb('SCREEN',98,'Saving provisional review')
                job.publish_screen(conn,result,vod['vod_id'],exact_offset_s,score_str,prior)
                return dict(status='SCREENED',match_id=mid,folder=str(folder),report=result)
            def compare_views(board,frames,fps,folder):
                with conn:
                    return pair_worker.run(conn,job,vod,exact_offset_s,lobby_data,participants,
                                           board,frames,fps,folder,_p_cb,gaming_handles,symbols=(pre_streamed or {}).get("symbols"))
            result = run_v2_pipeline(
                video_source=str(temp_mp4_to_delete) if temp_mp4_to_delete else vod["vod_url"],
                run_id=run_id,
                home_team=hteam,
                away_team=ateam,
                target_fps=target_fps,
                max_seconds=float(max_duration_s),
                runs_dir=job.stage,queue_job=job,
                db_path=db_path,
                match_id=mid,
                league_slug=lslug,
                score_str=score_str,
                kickoff_utc=ko_utc,
                twitch_channel=vod["channel"],
                vod_url=vod["vod_url"],
                keep_frames=keep_frames,
                throttle=throttle,
                pre_streamed=pre_streamed, automatic=True, seek_offset_s=exact_offset_s, progress_cb=_p_cb,
                verified_tags=tuple(cached_window[2:]) if cached_window else None,
                lobby_data=lobby_data,
                compare_views=compare_views if (stream_mode=='hls_pipe' and target_fps>=6
                    and vod['hls_url'].startswith('https://') and pair_worker.strong(lobby_data)) else None,
            )
            verified = result["coverage"]["verified"]
            status = "DONE" if verified else "REVIEW"
            if not job.completed:raise RuntimeError('Worker returned without committing the queue result')
            return {"status": status, "match_id": mid, "run_id": run_id, "stream_mode": stream_mode}
        except InsufficientCoverage as err:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                source_history.record(conn,job,{})
            schedule(str(err))
            status = conn.execute("SELECT status FROM vod_processing_queue WHERE match_id=?",(mid,)).fetchone()[0]
            return {"status":status,"match_id":mid,"reason":str(err)}
        finally:
            if pre_streamed:
                pre_streamed["frames"].close()
            # Guaranteed cleanup of ANY transient temp audio or fallback MP4!
            if temp_wav_to_delete:
                try:
                    Path(temp_wav_to_delete).unlink(missing_ok=True)
                except Exception:
                    pass
            if temp_mp4_to_delete:
                try:
                    temp_mp4_to_delete.unlink(missing_ok=True)
                except Exception:
                    pass

    except queue_lease.LostLease:
        raise
    except InterruptedError:
        job.update(conn,status=prior,progress_pct=0,stage_msg='Paused for game' if is_fc27_running() else 'Interrupted')
        return {"status":"PAUSED_GAMING" if is_fc27_running() else "CANCELLED","match_id":mid}
    except Exception as ex:
        if screen_only:
            job.update(conn,status=prior,progress_pct=0,stage_msg='First pass unavailable, full analysis pending')
            return dict(status='SCREEN_UNAVAILABLE',match_id=mid,reason=type(ex).__name__,message=str(ex)[:140] if isinstance(ex,ValueError) else '')
        err_s = str(ex)[:260]
        if "TWITCH_RATE_LIMIT" in err_s:
            nxt = _iso(_now_utc() + timedelta(minutes=15))
            job.update(conn,status="WAITING_VOD", next_retry_utc=nxt, stage_msg="Twitch rate-limit cooldown (15m)", error_msg=err_s)
        elif "TWITCH_CATALOGUE_UNAVAILABLE" in err_s:
            nxt = _iso(_now_utc() + timedelta(minutes=15))
            job.update(conn,status="WAITING_VOD",next_retry_utc=nxt,
                       stage_msg="Twitch unavailable. Retrying in 15 minutes.",error_msg=err_s)
        elif attempts < 2:
            schedule(err_s)
        else:
            job.update(conn,status="FAILED", error_msg=err_s, stage_msg=f"Failed: {err_s[:80]}")
        status = conn.execute("SELECT status FROM vod_processing_queue WHERE match_id=?",(mid,)).fetchone()[0]
        return {"status": status, "match_id": mid, "error": err_s}


def _schedule_backoff_or_stop(conn: sqlite3.Connection, match_id: int, attempts: int, ko_utc: str, reason: str,job=None) -> str:
    def update(**fields):
        if job is not None:job.update(conn,**fields)
        else:_update_job(conn,match_id,**fields)
    now = _now_utc()
    if attempts >= 1 and (_parse_iso(ko_utc) or now) < now-timedelta(days=30):
        attempts = len(BACKOFF_MINUTES)
    if attempts >= len(BACKOFF_MINUTES):
        update(
            status="NO_VOD",
            attempts=attempts + 1,
            next_retry_utc="",
            stage_msg="No usable match footage after retries",
            error_msg=reason,
        )
        return "NO_VOD"

    delay_min = BACKOFF_MINUTES[attempts] + random.randint(0, 5)
    nxt = _iso(now + timedelta(minutes=delay_min))
    label = f"{delay_min}m" if delay_min < 120 else f"{delay_min // 60}h"
    update(
        status="WAITING_VOD",
        attempts=attempts + 1,
        next_retry_utc=nxt,
        stage_msg=f"Retry in {label} ({reason[:55]})",
        error_msg="",
    )
    return "WAITING_VOD"


def queue_status_summary(db_path: Path = DEFAULT_DB_PATH) -> Dict:
    conn = sqlite3.connect(str(db_path))
    ensure_auto_queue_schema(conn)
    cur = conn.cursor()
    counts = dict(cur.execute("SELECT status, COUNT(*) FROM vod_processing_queue GROUP BY status").fetchall())
    tracked = [r[0] for r in cur.execute("SELECT league_slug FROM leagues WHERE sync_mode='full_vod'").fetchall()]
    conn.close()
    return {
        "fc27_running": is_fc27_running(),
        "full_vod_leagues": tracked,
        "counts": counts,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Siege Studio Automated League Scanner & Local Twitch VOD Queue")
    ap.add_argument("--action", choices=["scan", "sync", "matchday", "process-next", "scout-next", "screen-next", "status"], required=True)
    ap.add_argument("--db-path", type=str, default=str(DEFAULT_DB_PATH))
    ap.add_argument("--runs-dir", type=str, default=str(DEFAULT_RUNS_DIR))
    ap.add_argument("--throttle", choices=["full", "balanced", "eco"], default="balanced")
    ap.add_argument("--max-seconds", type=int, default=1140)
    ap.add_argument("--fps", type=float, default=10.0)
    args = ap.parse_args()

    db_p = Path(args.db_path)
    runs_p = Path(args.runs_dir)

    if args.action in ("scan", "sync", "matchday"):
        out = scan_tracked_leagues(db_p, manual=args.action == "sync", matchday=args.action == "matchday")
    elif args.action == "scout-next":
        from .scouting_dispatch import process_next
        out = process_next(db_p, runs_p, args.throttle)
    elif args.action in ("process-next","screen-next"):
        out = process_next_queued_match(
            db_path=db_p,
            runs_dir=runs_p,
            throttle=args.throttle,
            max_duration_s=args.max_seconds,
            target_fps=args.fps,screen_only=args.action=="screen-next",
        )
    else:
        out = queue_status_summary(db_p)
    if args.action == "scout-next":
        print("SCOUT_RESULT " + json.dumps(out, separators=(",",":")), flush=True)
    else:
        print(json.dumps(out, indent=2), flush=True)


if __name__ == "__main__":
    main()
