"""Automatic pre-match Clubs lobby probe for Siege Engine (48-73s before kickoff).

Extracts the streamer's Pick Position lobby (exact + scrolling partial-substring matches)
so generic VPG roles ('CDM', 'ST', 'CB') are upgraded into exact unique sub-positions
('LDM' vs 'RDM', 'LST' vs 'RST', 'LCB' vs 'CB' vs 'RCB') for the Global 11v11 Identity Solver.
"""
from __future__ import annotations

import logging
from pathlib import Path

LOG = logging.getLogger("studio")


def probe_prematch_lobby(
    c,
    ctx: dict,
    *,
    kind: str,
    source_key: str,
    start_s: float,
    local_path: str | Path | None = None,
    pulse=None,
) -> dict | None:
    """Probe 48-73s before kickoff for the FC 27 Pick Position lobby screen.

    Returns `{"side": 0|1, "role_locks": {role: (uid, match_mode)}, "distinct_matches": int}`
    or `None` if no lobby screen is visible before kickoff. Never raises.
    """
    if start_s < 15:
        return None
    try:
        from siege_ai_v2 import lobby as v2_lobby

        if kind == "local_file":
            if not local_path or not Path(local_path).is_file():
                return None
            url = str(local_path)
        elif kind == "twitch_vod" and source_key:
            from siege_ai_v2.hls_streamer import resolve_twitch_hls_url
            url, _ = resolve_twitch_hls_url(str(source_key), prefer_height=720)
        else:
            return None

        teams = list(ctx["teams"])
        players = []
        for p in ctx["roster"]:
            uid = int(p[0])
            name = str(p[1] or "")
            team = p[2]
            if team not in teams or uid <= 0 or not name:
                continue
            players.append(
                dict(
                    uid=uid,
                    name=name,
                    role=str(p[4] or ""),
                    idx=int(p[5] or 0) if len(p) > 5 else 0,
                    formation=str(p[6] or "") if len(p) > 6 else "",
                    side=teams.index(team),
                )
            )
        if len(players) < 6:
            return None

        # Build handles map (psn/xbox/origin + verified avatar aliases)
        handles: dict[int, dict[str, str]] = {}
        extra = ctx.get("handles") or {}
        for uid_k, vals in extra.items():
            hmap = {}
            for i, v in enumerate(vals):
                if v:
                    hmap[f"h{i}"] = str(v)
            if hmap:
                handles[int(uid_k)] = hmap

        res = v2_lobby.probe(
            url,
            int(round(start_s)),
            players,
            progress=pulse,
            load_handles=lambda: handles,
        )
        if not res or res.get("side") not in (0, 1):
            return None

        role_locks: dict[str, tuple[int, str]] = {}
        for sl in res.get("slots") or []:
            uid = sl.get("uid")
            role = str(sl.get("role") or "").upper()
            mode = str(sl.get("match_mode") or "exact")
            if uid and role:
                role_locks[role] = (int(uid), mode)

        if not role_locks:
            return None
        LOG.info(
            "prematch_lobby mid=%s side=%s locked=%d roles=%s",
            ctx.get("mid"),
            res["side"],
            len(role_locks),
            sorted(role_locks.keys()),
        )
        return {
            "side": int(res["side"]),
            "role_locks": role_locks,
            "distinct_matches": int(res.get("distinct_matches") or len(role_locks)),
        }
    except Exception as exc:
        LOG.info("prematch_lobby skipped mid=%s err=%s", ctx.get("mid"), type(exc).__name__)
        return None


def probe_dual_side_lobbies(
    db_path,
    ctx: dict,
    *,
    primary_kind: str,
    primary_key: str,
    primary_start_s: float,
    local_path: str | Path | None = None,
    pulse=None,
) -> dict | None:
    """Probe the primary stream's pre-match lobby AND an opponent stream's 60s lobby if available.

    Locks exact sub-positions (LDM/RDM, LST/RST, LCB/CB/RCB) for BOTH teams when two POVs exist.
    """
    primary = probe_prematch_lobby(
        None,
        ctx,
        kind=primary_kind,
        source_key=primary_key,
        start_s=primary_start_s,
        local_path=local_path,
        pulse=pulse,
    )
    sides_map: dict[int, dict[str, tuple[int, str]]] = {}
    primary_side: int | None = None
    if primary:
        primary_side = int(primary["side"])
        sides_map[primary_side] = dict(primary["role_locks"])

    # Opportunistically probe up to 2 alternate public VODs for the OPPOSITE team's lobby
    try:
        from siege_ai_v2 import scouting_discovery as discovery
        views = discovery.ranked_views(Path(db_path), int(ctx["mid"]))
        checked = 0
        for v in views:
            alt_vod = str(v.get("vod") or "")
            est = float(v.get("estimate") or 0.0)
            if not alt_vod or alt_vod == str(primary_key) or est < 45.0:
                continue
            checked += 1
            alt = probe_prematch_lobby(
                None,
                ctx,
                kind="twitch_vod",
                source_key=alt_vod,
                start_s=est,
                pulse=pulse,
            )
            if alt and int(alt["side"]) not in sides_map:
                sides_map[int(alt["side"])] = dict(alt["role_locks"])
                LOG.info(
                    "prematch_lobby_dual mid=%s alt_vod=%s opp_side=%s locked=%d",
                    ctx.get("mid"), alt_vod, alt["side"], len(alt["role_locks"]),
                )
                break
            if checked >= 2:
                break
    except Exception:
        pass

    if not sides_map:
        return None
    if primary_side is None:
        primary_side = next(iter(sides_map.keys()))
    return {
        "side": primary_side,
        "role_locks": sides_map[primary_side],
        "sides_map": {str(k): v for k, v in sides_map.items()},
    }
