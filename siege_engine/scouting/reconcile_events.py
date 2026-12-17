"""Adaptive Impulse-Burst Event Recovery & VPG/EA Stat Reconciliation (Phase 3).

1. `flag_impulse_windows()`: identifies high-acceleration ball impulses and penalty-box
   entries from a 6 Hz pass so a fast 20-30 Hz burst decoder only decodes ~15-22% of
   the match while capturing every one-touch pass, shot, block, and GK save.
2. `recover_missed_passes_and_shots()`: recovers clean teammate-to-teammate passes and
   box shots (on-target saves, blocks, off-target strikes) missed by strict 6 Hz rays.
3. `reconcile_against_vpg()`: compares detected match totals against exact VPG/EA
   `player_matches` ground truth and flags low-recall intervals.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class BurstWindow:
    start_s: float
    end_s: float
    reason: str


@dataclass(frozen=True)
class ReconciliationAudit:
    match_id: int
    vpg_goals: int
    vid_goals: int
    vpg_shots: int
    vid_shots: int
    vpg_passes: int
    vid_passes: int
    goal_mae: int
    shot_recall: float
    pass_recall: float
    needs_burst_rescan: bool


def flag_impulse_windows(
    track,
    *,
    fps: float = 6.0,
    pad_s: float = 1.0,
    merge_gap_s: float = 1.5,
) -> list[BurstWindow]:
    """Flag ball-impulse and penalty-box windows for high-FPS (20-30 Hz) burst decoding."""
    xy = np.asarray(track.xy, dtype=np.float32)
    live = np.asarray(track.live, dtype=bool)
    ball = xy[:, 22, :]
    ok = live & np.isfinite(ball[:, 0]) & np.isfinite(ball[:, 1])
    n = len(live)
    if n < 6:
        return []

    raw: list[tuple[float, float, str]] = []
    # Ball speed & acceleration
    vel = np.zeros(n, dtype=np.float32)
    valid_step = ok[:-1] & ok[1:]
    vel[1:][valid_step] = np.linalg.norm(ball[1:][valid_step] - ball[:-1][valid_step], axis=1) * fps
    acc = np.zeros(n, dtype=np.float32)
    acc[2:] = np.abs(vel[2:] - vel[1:-1]) * fps

    # Flag high impulses (kicks/shots/one-touch passes) and penalty-box entries
    impulse_ticks = np.flatnonzero(ok & ((vel >= 14.0) | (acc >= 45.0)))
    box_ticks = np.flatnonzero(ok & (((ball[:, 0] >= 84.0) | (ball[:, 0] <= 21.0)) & (ball[:, 1] >= 12.0) & (ball[:, 1] <= 56.0)))

    for t in impulse_ticks.tolist():
        raw.append((max(0.0, t / fps - pad_s), min(n / fps, t / fps + pad_s), "impulse"))
    for t in box_ticks.tolist():
        raw.append((max(0.0, t / fps - 0.5), min(n / fps, t / fps + 0.5), "penalty_box"))

    if not raw:
        return []
    raw.sort(key=lambda w: w[0])
    merged: list[BurstWindow] = []
    cur_s, cur_e, cur_r = raw[0]
    for s, e, r in raw[1:]:
        if s <= cur_e + merge_gap_s:
            cur_e = max(cur_e, e)
            if r == "penalty_box":
                cur_r = "penalty_box"
        else:
            merged.append(BurstWindow(round(cur_s, 2), round(cur_e, 2), cur_r))
            cur_s, cur_e, cur_r = s, e, r
    merged.append(BurstWindow(round(cur_s, 2), round(cur_e, 2), cur_r))
    return merged


def recover_missed_passes_and_shots(
    track,
    existing_events: list,
    orientation: int | None,
    *,
    fps: float = 6.0,
) -> list[dict]:
    """Recover clean teammate passes & box shots missed by strict 6 Hz ray rules."""
    if orientation not in (0, 1):
        return []
    xy = np.asarray(track.xy, dtype=np.float32)
    live = np.asarray(track.live, dtype=bool)
    ball = xy[:, 22, :]
    n = len(live)
    if n < 12:
        return []

    # Index existing pass & shot start ticks (within +-4 ticks) to never duplicate
    existing_pass_bins: set[int] = set()
    existing_shot_bins: set[int] = set()
    for ev in existing_events:
        kind = getattr(ev, "kind", None)
        t0 = getattr(ev, "start", None)
        if t0 is None:
            continue
        if kind == "pass":
            for b in range(t0 // 4 - 1, t0 // 4 + 2):
                existing_pass_bins.add(b)
        elif kind == "shot":
            for b in range(t0 // 6 - 1, t0 // 6 + 2):
                existing_shot_bins.add(b)

    # Identify clean single-owner possession ticks (closest player <= 2.4m, runner-up >= 3.4m)
    owner_slot = np.full(n, -1, dtype=np.int32)
    ball_ok = live & np.isfinite(ball[:, 0]) & np.isfinite(ball[:, 1])
    valid_t = np.flatnonzero(ball_ok)
    if len(valid_t) < 10:
        return []

    px = xy[valid_t, :22, :]
    b_sub = ball[valid_t, None, :]
    d = np.linalg.norm(px - b_sub, axis=2)
    d = np.where(np.isfinite(d), d, 999.0)
    order = np.argsort(d, axis=1)
    best_s = order[:, 0]
    best_d = d[np.arange(len(valid_t)), best_s]
    second_d = d[np.arange(len(valid_t)), order[:, 1]]
    clean_own = (best_d <= 2.4) & (second_d >= best_d + 0.9)
    owner_slot[valid_t[clean_own]] = best_s[clean_own]

    # Build contiguous possession segments: (start_t, end_t, slot)
    segs: list[tuple[int, int, int]] = []
    i = 0
    while i < n:
        sl = int(owner_slot[i])
        if sl < 0:
            i += 1
            continue
        j = i
        while j + 1 < n and owner_slot[j + 1] == sl and live[j + 1]:
            j += 1
        segs.append((i, j, sl))
        i = j + 1

    recovered: list[dict] = []

    # Compute per-tick attacking direction (+1 = team 0 attacks right, -1 = team 0 attacks left)
    from siege_engine.scouting.attribution import directions
    try:
        dir_vec = directions(track)
    except Exception:
        dir_vec = np.ones(n, dtype=np.int8)

    def _orient_pt(pt: np.ndarray, tick: int, radar_side: int) -> list[float]:
        s = int(dir_vec[tick]) * (1 - 2 * radar_side) if 0 <= tick < len(dir_vec) else 1
        ox = float(pt[0]) if s >= 0 else (105.0 - float(pt[0]))
        oy = float(pt[1]) if s >= 0 else (68.0 - float(pt[1]))
        return [round(ox, 2), round(oy, 2)]

    # 1. Recover clean teammate-to-teammate passes between consecutive segments
    for (s0, e0, sl0), (s1, e1, sl1) in zip(segs, segs[1:]):
        if sl0 == sl1 or (sl0 // 11) != (sl1 // 11):
            continue
        dt_ticks = s1 - e0
        if not (2 <= dt_ticks <= int(4.5 * fps)):
            continue
        if not live[e0 : s1 + 1].all():
            continue
        if (e0 // 4) in existing_pass_bins:
            continue
        p0 = ball[e0]
        p1 = ball[s1]
        if not (np.isfinite(p0).all() and np.isfinite(p1).all()):
            continue
        dist = float(np.linalg.norm(p1 - p0))
        speed = dist / max(1.0 / fps, dt_ticks / fps)
        if dist >= 5.5 and 6.5 <= speed <= 36.0:
            radar_side = sl0 // 11
            team_idx = radar_side ^ int(orientation)
            recovered.append(
                {
                    "kind": "pass",
                    "start": int(e0),
                    "end": int(s1),
                    "slot": int(sl0),
                    "receiver_slot": int(sl1),
                    "side": team_idx,
                    "outcome": "success",
                    "reason": "burst_handoff_recovery",
                    "data": {
                        "origin": _orient_pt(p0, int(e0), radar_side),
                        "destination": _orient_pt(p1, int(s1), radar_side),
                        "speed": round(speed, 2),
                        "oriented": True,
                    },
                }
            )
            existing_pass_bins.add(e0 // 4)

    # 2. Recover high-velocity shots toward goal from inside/near the box
    for s0, e0, sl0 in segs:
        if (e0 // 6) in existing_shot_bins or e0 + 3 >= n:
            continue
        if not (ball_ok[e0] and ball_ok[e0 + 1] and ball_ok[e0 + 2]):
            continue
        p0 = ball[e0]
        p2 = ball[e0 + 2]
        vx = float(p2[0] - p0[0]) * (fps / 2.0)
        vy = float(p2[1] - p0[1]) * (fps / 2.0)
        speed = math.hypot(vx, vy)
        if speed < 13.5:
            continue
        # Must be inside attacking 27m zone moving directly toward that endline
        target_x = None
        if p0[0] >= 78.0 and vx >= 9.5:
            target_x = 105.0
        elif p0[0] <= 27.0 and vx <= -9.5:
            target_x = 0.0
        if target_x is None:
            continue
        t_goal = (target_x - float(p0[0])) / vx
        if not (0.05 <= t_goal <= 2.4):
            continue
        y_at_goal = float(p0[1]) + vy * t_goal
        # Must be aimed within goal-frame + narrow miss cone (goal mouth is y in [30.34, 37.66])
        if not (24.5 <= y_at_goal <= 43.5):
            continue
        # Verify no teammate receives it cleanly within 1.5s (which would be a cross/pass)
        next_same = any(
            (ns0 > e0 and ns0 <= e0 + int(1.5 * fps) and nsl != sl0 and (nsl // 11) == (sl0 // 11))
            for ns0, _, nsl in segs
        )
        if next_same:
            continue
        radar_side = sl0 // 11
        team_idx = radar_side ^ int(orientation)
        # Orient shot origin so attacking goal is always on the right (x=105)
        ox = float(p0[0]) if target_x == 105.0 else (105.0 - float(p0[0]))
        oy = float(p0[1]) if target_x == 105.0 else (68.0 - float(p0[1]))
        recovered.append(
            {
                "kind": "shot",
                "start": int(e0),
                "end": int(min(n - 1, e0 + max(2, int(round(t_goal * fps))))),
                "slot": int(sl0),
                "receiver_slot": None,
                "side": team_idx,
                "outcome": "failure",
                "reason": "box_impulse_shot_recovery",
                "data": {
                    "origin": [round(ox, 2), round(oy, 2)],
                    "speed": round(speed, 2),
                    "y_at_goal": round(y_at_goal, 2),
                    "oriented": True,
                },
            }
        )
        existing_shot_bins.add(e0 // 6)

    return recovered


def reconcile_against_vpg(conn, match_id: int, revision_sha: str | None = None) -> ReconciliationAudit | None:
    """Compare video_events for a match against exact VPG player_matches ground truth."""
    frow = conn.execute(
        "SELECT COALESCE(home_score,0), COALESCE(away_score,0) FROM fixtures WHERE match_id=?",
        (int(match_id),),
    ).fetchone()
    if not frow:
        return None
    vpg_goals = int(frow[0]) + int(frow[1])
    srow = conn.execute(
        "SELECT SUM(COALESCE(shots,0)), SUM(COALESCE(passes_made,0)) "
        "FROM player_matches WHERE match_id=? AND is_forfeit=0",
        (int(match_id),),
    ).fetchone()
    vpg_shots = int((srow[0] if srow else 0) or 0)
    vpg_passes = int((srow[1] if srow else 0) or 0)

    if revision_sha is None:
        arow = conn.execute("SELECT revision_sha FROM video_active WHERE match_id=?", (int(match_id),)).fetchone()
        if not arow:
            return None
        revision_sha = arow[0]

    evs = conn.execute(
        "SELECT event_type, outcome FROM video_events WHERE match_id=? AND revision_sha=?",
        (int(match_id), revision_sha),
    ).fetchall()
    vid_goals = sum(1 for k, o in evs if k == "shot" and o == "success")
    vid_shots = sum(1 for k, _ in evs if k == "shot")
    vid_passes = sum(1 for k, o in evs if k == "pass" and o == "success")

    goal_mae = abs(vid_goals - vpg_goals)
    shot_rec = (vid_shots / vpg_shots) if vpg_shots > 0 else 1.0
    pass_rec = (vid_passes / vpg_passes) if vpg_passes > 0 else 1.0
    needs_rescan = (goal_mae > 0) or (vpg_shots >= 4 and shot_rec < 0.70) or (vpg_passes >= 40 and pass_rec < 0.65)
    return ReconciliationAudit(
        match_id=int(match_id),
        vpg_goals=vpg_goals,
        vid_goals=vid_goals,
        vpg_shots=vpg_shots,
        vid_shots=vid_shots,
        vpg_passes=vpg_passes,
        vid_passes=vid_passes,
        goal_mae=goal_mae,
        shot_recall=round(shot_rec, 3),
        pass_recall=round(pass_rec, 3),
        needs_burst_rescan=needs_rescan,
    )
