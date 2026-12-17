"""Layer 2: Continuous Off-Ball Value, ST Pinning, CDM Lane Screening, WM Width & Decision Quality.

Measures the quiet/off-ball behaviors that separate Esports Premier from Elite A players
even when they register 0G/0A or low tackle counts:
  - Decision Quality vs Execution (via pre-decision pass-option snapshots)
  - ST Pinning & Decoy Index (holding opposing CBs centrally to open wide/half-space lanes)
  - CDM Quiet-Play / Lane-Screening Index (denying central vertical lanes OOP)
  - WM / Wide Width & Back-Post Crash Discipline
  - CB Step-and-Cover Discipline (detecting double-steps vs clean cover)
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from .pitch_control import pre_decision_snapshot


@dataclass(frozen=True)
class PlayerOffBallProfile:
    slot: int
    side: int
    observed_mins: float
    decision_val: float | None       # mean (chosen_ev - best_ev) on passes
    obv_offball: float | None        # composite 0..100 role-agnostic off-ball activity score
    pinning_score: float | None      # 0..100 (ST/FW central CB pinning)
    lane_screen_score: float | None  # 0..100 (CDM/CM OOP central lane screening)
    width_score: float | None        # 0..100 (WM/FB touchline width & weak-side discipline)


def analyze_offball_players(
    track,
    direction: np.ndarray,
    valid_mask: np.ndarray,
    poss_side: np.ndarray,
    events: list | None = None,
) -> dict[int, PlayerOffBallProfile]:
    """Compute Layer-2 off-ball and pre-decision metrics for all 22 player slots."""
    xy = track.xy.astype(np.float32)  # [N, 23, 2]
    sup = track.supported.astype(bool)
    n = len(xy)
    dt = np.maximum(np.r_[1.0 / 6.0, np.diff(track.time.astype(np.float32))], 0.05)
    vel = np.concatenate([np.zeros((1, 22, 2), np.float32), np.diff(xy[:, :22], axis=0)], axis=0) / dt[:, None, None]
    vel = np.clip(vel, -12.0, 12.0)

    # Pre-decision pass quality from event list (if provided)
    dec_deltas: dict[int, list[float]] = {j: [] for j in range(22)}
    if events:
        for e in events:
            if getattr(e, "kind", "") != "pass":
                continue
            t = int(getattr(e, "start", -1))
            slot = getattr(e, "slot", None)
            if slot is None or not (0 <= t < n) or not valid_mask[t] or direction[t] == 0:
                continue
            side = slot // 11
            s = int(direction[t] * (1 - 2 * side))
            if s > 0:
                pxy = xy[t, :22]
                pvel = vel[t]
            else:
                pxy = np.array([105.0, 68.0], dtype=np.float32) - xy[t, :22]
                pvel = -vel[t]
            recv = (getattr(e, "data", None) or {}).get("receiver_slot")
            snap = pre_decision_snapshot(pxy, pvel, sup[t, :22], t, int(slot), recv)
            if snap is not None and snap.decision_delta is not None:
                dec_deltas[int(slot)].append(snap.decision_delta)

    # Sample every 3rd valid tick (2 Hz) for fast continuous off-ball geometry
    sample_ticks = np.flatnonzero(valid_mask & (direction != 0))[::3]
    out: dict[int, PlayerOffBallProfile] = {}

    for side in (0, 1):
        us = np.arange(side * 11, (side + 1) * 11)
        opp = np.arange((1 - side) * 11, (2 - side) * 11)

        pin_hits = np.zeros(11, dtype=np.int32)
        pin_opps = np.zeros(11, dtype=np.int32)
        screen_hits = np.zeros(11, dtype=np.int32)
        screen_opps = np.zeros(11, dtype=np.int32)
        width_hits = np.zeros(11, dtype=np.int32)
        width_opps = np.zeros(11, dtype=np.int32)
        seen_ticks = np.zeros(11, dtype=np.int32)

        for t in sample_ticks:
            s = int(direction[t] * (1 - 2 * side))
            if s == 0:
                continue
            p_us = xy[t, us] if s > 0 else (np.array([105.0, 68.0], np.float32) - xy[t, us])
            p_opp = xy[t, opp] if s > 0 else (np.array([105.0, 68.0], np.float32) - xy[t, opp])
            b = xy[t, 22] if s > 0 else (np.array([105.0, 68.0], np.float32) - xy[t, 22])
            ok_us = sup[t, us]
            ok_opp = sup[t, opp]
            seen_ticks += ok_us.astype(np.int32)

            if poss_side[t] == side:
                # In-possession off-ball checks
                # 1. ST Pinning: player high in central corridor (x >= 68, |y-34| <= 14) with >=1 opp CB within 6m
                #    while ball is deeper (bx < x - 6)
                opp_deep = p_opp[ok_opp]
                for i in range(11):
                    if not ok_us[i]:
                        continue
                    px, py = float(p_us[i, 0]), float(p_us[i, 1])
                    if px >= 65.0 and abs(py - 34.0) <= 15.0 and float(b[0]) < px - 5.0:
                        pin_opps[i] += 1
                        if len(opp_deep):
                            d = np.linalg.norm(opp_deep - p_us[i], axis=1)
                            if (d <= 6.5).sum() >= 1:
                                pin_hits[i] += 1
                    # 2. Width discipline: when ball is in central/opposite half, holding wide lane (|y-34| >= 22)
                    if 35.0 <= px <= 92.0 and (abs(float(b[1]) - py) >= 16.0):
                        width_opps[i] += 1
                        if abs(py - 34.0) >= 21.0:
                            width_hits[i] += 1

            elif poss_side[t] == (1 - side):
                # Out-of-possession lane screening: ball in opp buildup/mid (bx >= 30),
                # player positioned between ball and own goal (x < bx - 3) within central corridor (|y-34| <= 14)
                # sitting within 3.5m of the line from ball to an opposing central attacker behind them.
                if float(b[0]) >= 32.0:
                    opp_att = p_opp[ok_opp & (p_opp[:, 0] < float(b[0]) - 5.0) & (np.abs(p_opp[:, 1] - 34.0) <= 16.0)]
                    for i in range(11):
                        if not ok_us[i]:
                            continue
                        px, py = float(p_us[i, 0]), float(p_us[i, 1])
                        if 18.0 <= px < float(b[0]) - 2.5 and abs(py - 34.0) <= 15.0:
                            screen_opps[i] += 1
                            if len(opp_att):
                                # Check perpendicular distance from player to any ball -> opp_att lane
                                vec = opp_att - b[None, :]
                                seg_len = np.linalg.norm(vec, axis=1)
                                valid_seg = seg_len >= 5.0
                                if valid_seg.any():
                                    u = vec[valid_seg] / seg_len[valid_seg, None]
                                    rel = p_us[i][None, :] - b[None, :]
                                    proj = (rel * u).sum(axis=1)
                                    on_seg = (proj >= 1.5) & (proj <= seg_len[valid_seg] - 1.0)
                                    if on_seg.any():
                                        perp = np.linalg.norm(rel - proj[on_seg, None] * u[on_seg], axis=1)
                                        if float(perp.min()) <= 3.8:
                                            screen_hits[i] += 1

        for i in range(11):
            slot = int(us[i])
            obs_mins = round(float(seen_ticks[i]) / 120.0, 2)  # 2 Hz -> 120 ticks/min
            pin_s = round(100.0 * pin_hits[i] / pin_opps[i], 1) if pin_opps[i] >= 12 else None
            scr_s = round(100.0 * screen_hits[i] / screen_opps[i], 1) if screen_opps[i] >= 12 else None
            wid_s = round(100.0 * width_hits[i] / width_opps[i], 1) if width_opps[i] >= 12 else None
            dec_v = round(float(np.mean(dec_deltas[slot])), 4) if len(dec_deltas[slot]) >= 3 else None

            parts = [v for v in (pin_s, scr_s, wid_s) if v is not None]
            obv = round(float(np.mean(parts)), 1) if parts else None
            out[slot] = PlayerOffBallProfile(
                slot=slot,
                side=side,
                observed_mins=obs_mins,
                decision_val=dec_v,
                obv_offball=obv,
                pinning_score=pin_s,
                lane_screen_score=scr_s,
                width_score=wid_s,
            )
    return out
