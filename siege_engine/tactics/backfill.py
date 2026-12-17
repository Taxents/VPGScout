"""Backfill 5-layer FC 27 11v11 tactical intelligence & club opponent briefs from active .npz timelines."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from siege_engine.scouting.intervals import compute_valid_intervals
from siege_engine.store import advance, table, version, write
from siege_engine.tracking.timeline import Timeline
from .engine import analyze_match_tactics, persist_match_tactics, rebuild_club_profiles


@dataclass(frozen=True)
class _DbEvent:
    kind: str
    start: int
    end: int
    side: int | None
    slot: int | None
    outcome: str
    data: dict


def backfill_all_active(conn, data_root: str | Path, *, only_mids: set[int] | None = None) -> dict:
    """Compute & persist v4 tactical tables + club opponent briefs for active published timelines."""
    root = Path(data_root)
    if not table(conn, "team_match_tactics"):
        raise RuntimeError("v4 schema tables not installed; run store.install() first")

    runs = conn.execute(
        """SELECT r.match_id, r.revision_sha, r.timeline_path, r.evidence_json
           FROM video_active a
           JOIN match_video_runs r USING(match_id, revision_sha)
           WHERE r.timeline_path IS NOT NULL"""
    ).fetchall()
    if only_mids is not None:
        runs = [r for r in runs if int(r[0]) in only_mids]

    processed = 0
    team_rows_total = 0
    player_rows_total = 0

    for mid, rev, rel_path, ev_json in runs:
        tpath = root / rel_path
        if not tpath.is_file():
            continue
        track = Timeline.load(tpath)
        meta = json.loads(ev_json or "{}")
        teams = tuple(meta.get("teams") or ("Home", "Away"))
        orientation = int(meta.get("orientation") or 0)

        # Build 1-to-1 slot <-> uid mapping (dominant slot per UID) and per-event actor/receiver slots
        uid_role = {
            int(u): str(role)
            for u, role in conn.execute(
                "SELECT vpg_user_id, role_code FROM video_participants WHERE match_id=? AND revision_sha=?",
                (mid, rev),
            )
        }
        uid_slot_votes: dict[int, dict[int, int]] = {}
        ev_actor_slot: dict[str, int] = {}
        ev_recv_slot: dict[str, int] = {}
        for eid, duty, slot, uid in conn.execute(
            """SELECT e.event_id, c.duty, c.slot, c.vpg_user_id
               FROM video_events e JOIN video_credits c USING(event_id)
               WHERE e.match_id=? AND e.revision_sha=? AND c.withheld=0""",
            (mid, rev),
        ):
            s_int, u_int = int(slot), int(uid)
            uid_slot_votes.setdefault(u_int, {})[s_int] = uid_slot_votes.get(u_int, {}).get(s_int, 0) + 1
            if duty == "actor":
                ev_actor_slot[eid] = s_int
            elif duty == "receiver":
                ev_recv_slot[eid] = s_int

        # Assign each UID to its dominant slot without overwriting a higher-vote UID on the same slot
        slot_best: dict[int, tuple[int, int]] = {}
        for u_int, s_map in uid_slot_votes.items():
            best_s = max(s_map, key=s_map.get)
            votes = s_map[best_s]
            if best_s not in slot_best or votes > slot_best[best_s][1]:
                slot_best[best_s] = (u_int, votes)
        slot_to_uid = {s: u for s, (u, _) in slot_best.items()}
        slot_to_role = {s: uid_role.get(u, "CM") for s, u in slot_to_uid.items()}

        # Load DB events with actor/receiver slots and clock anchors
        db_events = []
        clock_anchors: list[tuple[int, int]] = []
        for eid, etype, t0, t1, clk, side, out, djson in conn.execute(
            """SELECT event_id, event_type, tick_start, tick_end, clock_sec, side, outcome, data_json
               FROM video_events WHERE match_id=? AND revision_sha=? ORDER BY tick_start""",
            (mid, rev),
        ):
            data = json.loads(djson or "{}")
            slot = ev_actor_slot.get(eid, data.get("slot"))
            if eid in ev_recv_slot and "receiver_slot" not in data:
                data["receiver_slot"] = ev_recv_slot[eid]
            if clk is not None and int(clk) >= 0:
                clock_anchors.append((int(t0), int(clk)))
            db_events.append(_DbEvent(etype, int(t0), int(t1), side, slot, str(out), data))

        # Interpolate match clocks across all ticks when anchors exist
        clocks: dict[int, int] | None = None
        if len(clock_anchors) >= 6:
            clock_anchors.sort()
            at = [a[0] for a in clock_anchors]
            ac = [a[1] for a in clock_anchors]
            import numpy as _np
            interp = _np.interp(_np.arange(len(track.pts)), at, ac)
            clocks = {i: int(round(float(interp[i]))) for i in range(len(track.pts))}

        valid_mask, intervals = compute_valid_intervals(track)
        result = analyze_match_tactics(
            track,
            events=db_events,
            slot_to_uid=slot_to_uid,
            slot_to_role=slot_to_role,
            teams=teams,
            orientation=orientation,
            clocks=clocks,
            valid_mask=valid_mask,
        )

        with write(conn):
            conn.executemany(
                """INSERT INTO match_valid_intervals VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(match_id,revision_sha,tick_start) DO UPDATE SET
                     tick_end=excluded.tick_end, pts_start=excluded.pts_start,
                     pts_end=excluded.pts_end, quality_tier=excluded.quality_tier,
                     excluded_reason=excluded.excluded_reason""",
                [
                    (int(mid), rev, iv.tick_start, iv.tick_end, iv.pts_start, iv.pts_end, iv.quality_tier, iv.excluded_reason)
                    for iv in intervals
                ],
            )
            nt, np_rows = persist_match_tactics(conn, mid, rev, result)
            team_rows_total += nt
            player_rows_total += np_rows
            processed += 1

    with write(conn):
        rev_num = advance(conn, "video_rev")
        clubs = rebuild_club_profiles(conn, revision=rev_num)

    return {
        "matches_processed": processed,
        "team_rows": team_rows_total,
        "player_rows": player_rows_total,
        "club_profiles": clubs,
        "video_rev": rev_num,
    }
