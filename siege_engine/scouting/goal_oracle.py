"""Deterministic Scoreboard & Goal-Banner Oracle for 100% Goal Recall.

In FC 27 Clubs, every goal increments the top-left HUD scoreboard (`board["changes"]`).
Rather than dropping ~94% of goals when 6 Hz geometric goal-line rays miss a fast
finish or net deflection, this oracle anchors every verified scoreboard increment to
the preceding live ball impulse / attacker release, recovering shot origin, GK
displacement xG, shooter slot, and potential assister slot.
"""
from __future__ import annotations

import numpy as np

from siege_engine.tactics.dossiers import fc27_displacement_xg


def detect_scoreboard_goals(
    track,
    orientation: int | None,
    existing_events: list,
    *,
    fps: float = 6.0,
) -> list[dict]:
    """Synthesize verified goal shot records for scoreboard deltas missed by geometric shots."""
    board = (track.meta or {}).get("board") or {}
    changes = board.get("changes") or []
    if not changes or orientation not in (0, 1):
        return []

    n_ticks = len(track.live)
    # Existing geometric goal ticks (avoid duplicating any goal already caught within +-10s)
    existing_goal_ticks: list[int] = []
    for ev in existing_events:
        kind = getattr(ev, "kind", None) or (ev.get("kind") if isinstance(ev, dict) else None)
        outcome = getattr(ev, "outcome", None) or (ev.get("outcome") if isinstance(ev, dict) else None)
        if kind == "shot" and outcome == "success":
            t0 = getattr(ev, "start", None) if not isinstance(ev, dict) else ev.get("start")
            if t0 is not None:
                existing_goal_ticks.append(int(t0))

    xy = np.asarray(track.xy, dtype=np.float32)  # (T, 23, 2)
    live = np.asarray(track.live, dtype=bool)
    ball_xy = xy[:, 22, :]
    ball_ok = live & np.isfinite(ball_xy[:, 0]) & np.isfinite(ball_xy[:, 1])

    recovered: list[dict] = []
    for ch in changes:
        team_str = str(ch.get("team") or "").upper()
        if team_str not in ("HOME", "AWAY"):
            continue
        ts_s = ch.get("timestamp_s")
        if ts_s is None:
            continue
        change_tick = int(round(float(ts_s) * fps))
        if change_tick < 0 or change_tick >= n_ticks + int(12 * fps):
            continue
        change_tick = min(n_ticks - 1, max(0, change_tick))

        # Skip if geometric shot detector already captured a goal within +-25s,
        # or if total goals already equal the verified scoreboard goal count.
        if len(existing_goal_ticks) >= len(changes):
            break
        if any(abs(change_tick - gt) <= int(25 * fps) for gt in existing_goal_ticks):
            continue

        # Team index (0=Home, 1=Away) and corresponding radar slot half
        team_idx = 0 if team_str == "HOME" else 1
        radar_side = team_idx ^ int(orientation)
        atk_slots = np.arange(radar_side * 11, (radar_side + 1) * 11)
        def_slots = np.arange((1 - radar_side) * 11, (2 - radar_side) * 11)

        # Backtrack [change_tick - 12s, change_tick] to find the last live play before celebration/cut
        w_start = max(0, change_tick - int(12 * fps))
        w_end = min(n_ticks, change_tick + 1)
        live_win = np.flatnonzero(ball_ok[w_start:w_end]) + w_start

        if len(live_win) == 0:
            # Goal occurred during a brief stream freeze/cut — still record the deterministic goal
            recovered.append(
                {
                    "start": change_tick,
                    "end": change_tick,
                    "side": team_idx,
                    "kind": "shot",
                    "outcome": "success",
                    "reason": "scoreboard_goal_unobserved",
                    "shooter_slot": None,
                    "assist_slot": None,
                    "data": {
                        "oracle": "scoreboard_delta",
                        "score": str(ch.get("score") or ""),
                        "unobserved_buildup": True,
                    },
                }
            )
            existing_goal_ticks.append(change_tick)
            continue

        # Find the final ball impulse (peak acceleration/speed) in the last 6s of live play
        goal_end = int(live_win[-1])
        imp_start = max(w_start, goal_end - int(6 * fps))
        sub = live_win[(live_win >= imp_start) & (live_win <= goal_end)]
        shot_tick = int(sub[0])
        if len(sub) >= 3:
            b_sub = ball_xy[sub]
            vel = np.linalg.norm(np.diff(b_sub, axis=0), axis=1) * fps
            # Pick the sharpest velocity spike where an attacking player is within 4.5m of the ball
            best_score = -1.0
            for idx_k in range(len(vel)):
                tk = int(sub[idx_k])
                px = xy[tk, atk_slots, :]
                ok_p = np.isfinite(px[:, 0]) & np.isfinite(px[:, 1])
                if not ok_p.any():
                    continue
                dists = np.linalg.norm(px[ok_p] - ball_xy[tk], axis=1)
                min_d = float(dists.min())
                if min_d <= 5.0 and float(vel[idx_k]) > best_score:
                    best_score = float(vel[idx_k])
                    shot_tick = tk

        origin = ball_xy[shot_tick]
        # Identify shooter slot (closest attacker at shot_tick)
        shooter_slot: int | None = None
        atk_xy = xy[shot_tick, atk_slots, :]
        ok_a = np.isfinite(atk_xy[:, 0]) & np.isfinite(atk_xy[:, 1])
        if ok_a.any():
            d_a = np.where(ok_a, np.linalg.norm(atk_xy - origin, axis=1), 999.0)
            best_i = int(np.argmin(d_a))
            if d_a[best_i] <= 6.5:
                shooter_slot = int(atk_slots[best_i])

        # Identify GK position on defending side (deepest defender near goal)
        gk_xy = None
        def_xy = xy[shot_tick, def_slots, :]
        ok_d = np.isfinite(def_xy[:, 0]) & np.isfinite(def_xy[:, 1])
        if ok_d.any():
            # Goal being attacked is whichever endline (0 or 105) is closer to shot origin
            goal_x = 105.0 if float(origin[0]) >= 52.5 else 0.0
            d_goal = np.where(ok_d, np.abs(def_xy[:, 0] - goal_x), 999.0)
            gk_i = int(np.argmin(d_goal))
            gk_xy = (float(def_xy[gk_i, 0]), float(def_xy[gk_i, 1]))

        # Normalize origin into attacking-right coordinates (left=0 own goal, right=105 attacking goal)
        flipped = float(origin[0]) < 52.5
        ox = (105.0 - float(origin[0])) if flipped else float(origin[0])
        oy = (68.0 - float(origin[1])) if flipped else float(origin[1])
        gk_norm = None
        if gk_xy is not None:
            gx = (105.0 - gk_xy[0]) if flipped else gk_xy[0]
            gy = (68.0 - gk_xy[1]) if flipped else gk_xy[1]
            gk_norm = (gx, gy)
        xg = fc27_displacement_xg((ox, oy), gk_xy=gk_norm)

        # Look 1-4 seconds earlier for a different attacking teammate near the ball (potential assister)
        assist_slot: int | None = None
        if shooter_slot is not None:
            a_win = live_win[(live_win >= max(0, shot_tick - int(4 * fps))) & (live_win < shot_tick)]
            for ta in reversed(a_win):
                b_ta = ball_xy[int(ta)]
                a_xy = xy[int(ta), atk_slots, :]
                ok_aa = np.isfinite(a_xy[:, 0]) & np.isfinite(a_xy[:, 1])
                if not ok_aa.any():
                    continue
                d_aa = np.where(ok_aa, np.linalg.norm(a_xy - b_ta, axis=1), 999.0)
                cand_i = int(np.argmin(d_aa))
                cand_slot = int(atk_slots[cand_i])
                if cand_slot != shooter_slot and d_aa[cand_i] <= 3.5:
                    assist_slot = cand_slot
                    break

        recovered.append(
            {
                "start": shot_tick,
                "end": goal_end,
                "side": team_idx,
                "kind": "shot",
                "outcome": "success",
                "reason": "scoreboard_goal_oracle",
                "shooter_slot": shooter_slot,
                "assist_slot": assist_slot,
                "data": {
                    "oracle": "scoreboard_delta",
                    "score": str(ch.get("score") or ""),
                    "origin": [round(float(ox), 2), round(float(oy), 2)],
                    "xg": round(float(xg), 4),
                    "shooter_slot": shooter_slot,
                    "assist_slot": assist_slot,
                    "oriented": True,
                },
            }
        )
        existing_goal_ticks.append(shot_tick)

    return recovered
