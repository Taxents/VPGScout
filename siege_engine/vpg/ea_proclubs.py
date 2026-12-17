"""EA SPORTS FC Pro Clubs public API adapter (positions, proName aliases, official match stats).

Queries `https://proclubs.ea.com/api/fc/` (common-gen5) on demand to fetch:
  1. Club members' exact `name` (EA/PSN/Xbox handle) <-> `proName` (in-game Pro avatar/shirt name),
     `proPos` (exact position), `proHeight`, and `proOverall`.
  2. Official EA match telemetry (`clubs/matches` friendlyMatch/leagueMatch): exact passes,
     pass accuracy, shots, tackles, saves, positions, and ratings per player.

Automatically binds verified `proName -> vpg_user_id` entries into `player_avatar_aliases`
(with `proof_type='lobby_ht_ft'` / `ea_api` provenance) so custom-shirt-name broadcasts
resolve automatically without manual entry. Strictly optional; offline mode unaffected.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import time
import urllib.parse
import httpx

from siege_engine.scouting.avatar_aliases import normalize_alias, upsert_alias


EA_BASE = "https://proclubs.ea.com/api/fc"
EA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.ea.com/",
    "Origin": "https://www.ea.com",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site",
}


@dataclass(frozen=True)
class EaMember:
    ea_handle: str
    pro_name: str
    pro_pos: str
    pro_height_cm: int | None
    pro_overall: int | None


def _get_json(path: str, params: dict, *, timeout: float = 12.0):
    url = f"{EA_BASE}/{path}?{urllib.parse.urlencode(params)}"
    # Prefer Chrome TLS impersonation (curl_cffi) when available to pass Akamai checks cleanly
    try:
        from curl_cffi import requests as cffi_req
        r = cffi_req.get(url, headers=EA_HEADERS, impersonate="chrome131", timeout=timeout)
        r.raise_for_status()
        return r.json()
    except ImportError:
        pass
    with httpx.Client(headers=EA_HEADERS, timeout=timeout, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.json()


def search_club_id(club_name: str, *, platform: str = "common-gen5") -> int | None:
    """Resolve an EA Pro Clubs `clubId` by club name (with common suffix fallbacks)."""
    variants = [club_name.strip()]
    stripped = re.sub(r"\b(esports?|e-sports?|fc|cf|sc|united|utd|club)\b", "", club_name, flags=re.I).strip()
    if stripped and stripped.lower() != club_name.strip().lower() and len(stripped) >= 3:
        variants.append(stripped)
    for query in variants:
        data = _get_json("allTimeLeaderboard/search", {"platform": platform, "clubName": query})
        if not isinstance(data, list) or not data:
            continue
        target = re.sub(r"[^a-z0-9]", "", query.lower())
        best = None
        for row in data:
            cname = str(row.get("clubName") or row.get("name") or "")
            cid = row.get("clubId")
            if not cid:
                continue
            norm = re.sub(r"[^a-z0-9]", "", cname.lower())
            if norm == target:
                return int(cid)
            if best is None and target in norm:
                best = int(cid)
        if best is not None:
            return best
    return None


def fetch_club_members(club_id: int, *, platform: str = "common-gen5") -> list[EaMember]:
    """Fetch all club members with their EA handle, custom Pro avatar name, and position."""
    data = _get_json("members/stats", {"platform": platform, "clubId": int(club_id)})
    members = data.get("members", []) if isinstance(data, dict) else []
    out: list[EaMember] = []
    for m in members:
        handle = str(m.get("name") or "").strip()
        pro_name = str(m.get("proName") or "").strip()
        pro_pos = str(m.get("proPos") or "").strip().upper()
        h = m.get("proHeight")
        ovr = m.get("proOverall")
        if handle:
            out.append(
                EaMember(
                    ea_handle=handle,
                    pro_name=pro_name,
                    pro_pos=pro_pos,
                    pro_height_cm=int(h) if str(h or "").isdigit() else None,
                    pro_overall=int(ovr) if str(ovr or "").isdigit() else None,
                )
            )
    return out


def fetch_club_matches(
    club_id: int,
    *,
    match_type: str = "friendlyMatch",
    platform: str = "common-gen5",
    max_results: int = 10,
) -> list[dict]:
    """Fetch recent EA Pro Clubs matches (with per-player positions, passes, shots, tackles, saves)."""
    data = _get_json(
        "clubs/matches",
        {
            "matchType": match_type,
            "platform": platform,
            "clubIds": int(club_id),
            "maxResultCount": int(max_results),
        },
    )
    return data if isinstance(data, list) else []


def bind_ea_members_to_db(
    conn,
    members: list[EaMember],
    *,
    club_slug: str = "",
    season: str = "",
) -> dict:
    """Match EA `ea_handle` against `vod_gaming_handles` / `player_matches` and persist `proName` aliases."""
    handle_to_uid: dict[str, set[int]] = {}
    for uid, uname, xbox, psn, origin in conn.execute(
        "SELECT vpg_user_id, username, xbox, psn, origin FROM vod_gaming_handles"
    ):
        for raw in (uname, xbox, psn, origin):
            k = normalize_alias(raw)
            if k:
                handle_to_uid.setdefault(k, set()).add(int(uid))
    for uid, uname in conn.execute(
        "SELECT DISTINCT vpg_user_id, username FROM player_matches WHERE vpg_user_id > 0"
    ):
        k = normalize_alias(uname)
        if k:
            handle_to_uid.setdefault(k, set()).add(int(uid))

    bound = 0
    matched_handles = 0
    for m in members:
        hk = normalize_alias(m.ea_handle)
        pk = normalize_alias(m.pro_name)
        uids = handle_to_uid.get(hk, set())
        if len(uids) != 1:
            continue
        uid = next(iter(uids))
        matched_handles += 1
        if pk and pk != hk:
            if upsert_alias(
                conn,
                m.pro_name,
                uid,
                club_slug=club_slug,
                season=season,
                proof_type="lobby_ht_ft",
                proof_match_id=0,
                confidence=0.99,
                user_confirmed=False,
            ):
                bound += 1
    return {"members_seen": len(members), "matched_handles": matched_handles, "pro_names_bound": bound}


def sync_club_matches_ea(
    conn,
    club_id: int,
    club_name: str,
    *,
    platform: str = "common-gen5",
    match_types: tuple[str, ...] = ("friendlyMatch", "leagueMatch"),
    max_results: int = 10,
) -> dict:
    """Fetch official EA Pro Clubs matches & store per-player stats in `ea_match_player_stats`.

    Matches each EA match to a VPG `fixtures.match_id` by club + timestamp (+-90 min) + score,
    providing exact passes, pass attempts, shots, tackles, saves, and EA positions even on NO_VOD matches.
    """
    from datetime import datetime, timezone

    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ea_match_player_stats'"
    ).fetchone()
    if not has_tbl:
        return {"ea_matches_seen": 0, "player_rows_saved": 0}

    # Build handle -> unique vpg_user_id lookup
    handle_to_uid: dict[str, set[int]] = {}
    for uid, uname, xbox, psn, origin in conn.execute(
        "SELECT vpg_user_id, username, xbox, psn, origin FROM vod_gaming_handles"
    ):
        for raw in (uname, xbox, psn, origin):
            k = normalize_alias(raw)
            if k:
                handle_to_uid.setdefault(k, set()).add(int(uid))
    for uid, uname in conn.execute(
        "SELECT DISTINCT vpg_user_id, username FROM player_matches WHERE vpg_user_id > 0"
    ):
        k = normalize_alias(uname)
        if k:
            handle_to_uid.setdefault(k, set()).add(int(uid))

    # Preload recent completed fixtures involving this club
    cname_norm = re.sub(r"[^a-z0-9]", "", club_name.lower())
    cand_fixtures = []
    for mid, ht, at, hsc, asc, ko in conn.execute(
        "SELECT match_id, home_team, away_team, home_score, away_score, kickoff_utc "
        "FROM fixtures WHERE status='complete' AND is_forfeit=0 ORDER BY kickoff_utc DESC LIMIT 400"
    ):
        hn = re.sub(r"[^a-z0-9]", "", (ht or "").lower())
        an = re.sub(r"[^a-z0-9]", "", (at or "").lower())
        if cname_norm and (cname_norm in hn or hn in cname_norm or cname_norm in an or an in cname_norm):
            try:
                dt = datetime.fromisoformat((ko or "").replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                cand_fixtures.append((int(mid), int(dt.timestamp()), int(hsc or 0), int(asc or 0)))
            except Exception:
                continue

    matches_seen = 0
    rows_saved = 0
    for mtype in match_types:
        try:
            mlist = fetch_club_matches(club_id, match_type=mtype, platform=platform, max_results=max_results)
        except Exception:
            continue
        for m in mlist:
            ea_mid = str(m.get("matchId") or "")
            ts = int(m.get("timestamp") or 0)
            if not ea_mid or ts <= 0:
                continue
            matches_seen += 1
            clubs_dict = m.get("clubs") or {}
            scores = sorted([int(cv.get("goals") or 0) for cv in clubs_dict.values() if isinstance(cv, dict)])
            # Find matching VPG fixture within +-90 min and matching score multiset
            vpg_mid = 0
            best_dt = 999999
            for f_mid, f_ts, f_hs, f_as in cand_fixtures:
                dt_abs = abs(ts - f_ts)
                if dt_abs <= 5400 and (not scores or sorted([f_hs, f_as]) == scores):
                    if dt_abs < best_dt:
                        best_dt = dt_abs
                        vpg_mid = f_mid

            players_by_club = m.get("players") or {}
            for cid_str, pmap in players_by_club.items():
                if not isinstance(pmap, dict):
                    continue
                for _pid, pdata in pmap.items():
                    if not isinstance(pdata, dict):
                        continue
                    pname = str(pdata.get("playername") or pdata.get("name") or "").strip()
                    if not pname:
                        continue
                    uids = handle_to_uid.get(normalize_alias(pname), set())
                    uid = next(iter(uids)) if len(uids) == 1 else 0
                    conn.execute(
                        """INSERT INTO ea_match_player_stats(
                               ea_match_id, vpg_match_id, ea_club_id, vpg_user_id, ea_handle,
                               ea_pos, goals, assists, shots, passes_made, pass_attempts,
                               tackles_made, tackle_attempts, saves, rating, match_ts
                           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(ea_match_id, ea_handle) DO UPDATE SET
                               vpg_match_id = CASE WHEN excluded.vpg_match_id > 0 THEN excluded.vpg_match_id ELSE ea_match_player_stats.vpg_match_id END,
                               vpg_user_id = CASE WHEN excluded.vpg_user_id > 0 THEN excluded.vpg_user_id ELSE ea_match_player_stats.vpg_user_id END""",
                        (
                            ea_mid,
                            vpg_mid,
                            int(cid_str) if str(cid_str).isdigit() else int(club_id),
                            uid,
                            pname,
                            str(pdata.get("pos") or "").upper(),
                            int(pdata.get("goals") or 0),
                            int(pdata.get("assists") or 0),
                            int(pdata.get("shots") or 0),
                            int(pdata.get("passesmade") or 0),
                            int(pdata.get("passattempts") or 0),
                            int(pdata.get("tacklesmade") or 0),
                            int(pdata.get("tackleattempts") or 0),
                            int(pdata.get("saves") or 0),
                            float(pdata.get("rating") or 0.0),
                            ts,
                        ),
                    )
                    rows_saved += 1
        time.sleep(0.15)
    return {"ea_matches_seen": matches_seen, "player_rows_saved": rows_saved}


def sync_club_ea(conn, club_name: str, *, club_slug: str = "", season: str = "", platform: str = "common-gen5") -> dict:
    """End-to-end paced EA Pro Clubs lookup for one club (resolves clubId -> members + recent matches)."""
    cid = search_club_id(club_name, platform=platform)
    if cid is None:
        return {"club_name": club_name, "ea_club_id": None, "pro_names_bound": 0}
    time.sleep(0.25)
    members = fetch_club_members(cid, platform=platform)
    res = bind_ea_members_to_db(conn, members, club_slug=club_slug, season=season)
    mres = sync_club_matches_ea(conn, cid, club_name, platform=platform)
    res.update(club_name=club_name, ea_club_id=cid, **mres)
    return res


_EA_SYNC_CACHE: dict[str, float] = {}


def ensure_ea_club_aliases(conn, clubs: list[tuple[str, str]], *, season: str = "", ttl_sec: float = 86400.0) -> int:
    """Opportunistically sync EA Pro Clubs `proName` aliases for clubs (24h cached, non-blocking).

    Never raises on network/offline errors so local VOD analysis is never impeded.
    """
    now = time.monotonic()
    total_bound = 0
    for club_name, club_slug in clubs:
        key = normalize_alias(club_slug or club_name)
        if not key:
            continue
        last = _EA_SYNC_CACHE.get(key)
        if last is not None and (now - last) < ttl_sec:
            continue
        _EA_SYNC_CACHE[key] = now
        try:
            res = sync_club_ea(conn, club_name, club_slug=club_slug, season=season)
            bound = int(res.get("pro_names_bound", 0))
            total_bound += bound
            import logging
            logging.getLogger("studio").info(
                "ea_sync club=%s ea_club_id=%s matched=%s bound=%s",
                club_name, res.get("ea_club_id"), res.get("matched_handles", 0), bound,
            )
        except Exception as exc:
            import logging
            logging.getLogger("studio").info("ea_sync skipped club=%s err=%s", club_name, type(exc).__name__)
            continue
    return total_bound
