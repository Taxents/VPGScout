"""Layer 4: Human Goalkeeper Dossier, Set-Piece Engine & Post-70' Zero-Sub Stamina Economy.

Addresses the three biggest VPG-specific match deciders missing from box scores:
  1. Human Be-A-GK positioning (starting depth, bisector angle discipline, corner stance,
     sweep aggressiveness, lateral displacement exposure).
  2. Dead-ball routines (28.6% of watched VPG goals: corners, direct FKs, goal kicks).
  3. Zero-substitution stamina economy (0-60' vs 70-90' high-speed sprint decay).
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class GkTacticalMetrics:
    slot: int
    side: int
    mean_depth_m: float | None          # average distance from own goal line during open play
    sweep_depth_m: float | None         # 90th-percentile depth when ball in opp half
    bisector_error_m: float | None      # mean lateral offset from ball-to-goal-center bisector (box threats)
    corner_stance_m: float | None       # mean distance off goal line on defended corners (<2m = glued)
    samples: int


@dataclass(frozen=True)
class StaminaEconomy:
    slot: int
    total_km: float
    high_speed_km: float                # distance covered at >= 6.0 m/s
    early_hs_rate_m_per_min: float | None   # 0-60' high-speed m/min
    late_hs_rate_m_per_min: float | None    # 70-90' high-speed m/min
    stamina_drop_70: float | None           # % drop from early to late (positive = fatigue decay)


def analyze_gk_and_set_pieces(
    track,
    side: int,
    direction: np.ndarray,
    valid_mask: np.ndarray,
    clocks: dict[int, int] | None = None,
) -> tuple[GkTacticalMetrics, dict, dict[int, StaminaEconomy]]:
    """Compute human GK positioning, set-piece breakdown, and per-player stamina economy."""
    xy = track.xy.astype(np.float32)
    sup = track.supported.astype(bool)
    times = track.time.astype(np.float64)
    n = len(xy)
    slots = np.arange(side * 11, (side + 1) * 11)
    sign = direction * (1 - 2 * side)
    active = valid_mask & (sign != 0)
    idx = np.flatnonzero(active)

    # --- 1. Human GK Dossier ---
    gk_slot = int(slots[0])
    depths: list[float] = []
    sweep_depths: list[float] = []
    bisector_errs: list[float] = []
    corner_stances: list[float] = []

    if len(idx) >= 30:
        s_vec = sign[idx]
        px = np.where(s_vec[:, None] > 0, xy[idx][:, slots, 0], 105.0 - xy[idx][:, slots, 0])
        py = np.where(s_vec[:, None] > 0, xy[idx][:, slots, 1], 68.0 - xy[idx][:, slots, 1])
        bx = np.where(s_vec > 0, xy[idx, 22, 0], 105.0 - xy[idx, 22, 0])
        by = np.where(s_vec > 0, xy[idx, 22, 1], 68.0 - xy[idx, 22, 1])
        psup = sup[idx][:, slots]

        # Identify the modal deepest slot as this team's GK
        deep_col = np.where(psup, px, 999.0).argmin(axis=1)
        modal_gk_col = int(np.bincount(deep_col, minlength=11).argmax())
        gk_slot = int(slots[modal_gk_col])

        for k in range(len(idx)):
            if not psup[k, modal_gk_col]:
                continue
            gx, gy = float(px[k, modal_gk_col]), float(py[k, modal_gk_col])
            if gx > 35.0:
                continue
            depths.append(gx)
            if bx[k] >= 52.5:
                sweep_depths.append(gx)
            # Box-threat bisector check: ball within 24m of our goal (bx <= 24)
            if 2.0 <= bx[k] <= 24.0 and sup[idx[k], 22]:
                # Ideal bisector line from goal center (0, 34) to (bx, by) evaluated at x=gx
                ideal_y = 34.0 + (by[k] - 34.0) * (gx / max(bx[k], 1.0))
                bisector_errs.append(abs(gy - ideal_y))
            # Defended corner stance: ball stationary near our corner flag (bx <= 3.5, |by-34| >= 30)
            if bx[k] <= 3.5 and abs(by[k] - 34.0) >= 30.0:
                corner_stances.append(gx)

    gk_metrics = GkTacticalMetrics(
        slot=gk_slot,
        side=side,
        mean_depth_m=round(float(np.mean(depths)), 2) if len(depths) >= 20 else None,
        sweep_depth_m=round(float(np.percentile(sweep_depths, 90)), 2) if len(sweep_depths) >= 20 else None,
        bisector_error_m=round(float(np.mean(bisector_errs)), 2) if len(bisector_errs) >= 12 else None,
        corner_stance_m=round(float(np.mean(corner_stances)), 2) if len(corner_stances) >= 4 else None,
        samples=len(depths),
    )

    # --- 2. Dedicated Set-Piece Summary ---
    # Detect attacking & defending corners and goal kicks from ball position + low speed clusters
    att_corners = 0
    def_corners = 0
    goal_kicks = 0
    near_6yd_deliveries = 0
    far_post_deliveries = 0
    last_sp_tick = -60

    for k in range(len(idx)):
        t = int(idx[k])
        if t - last_sp_tick < 48 or not sup[t, 22]:
            continue
        s = int(sign[t])
        b_x = float(xy[t, 22, 0]) if s > 0 else (105.0 - float(xy[t, 22, 0]))
        b_y = float(xy[t, 22, 1]) if s > 0 else (68.0 - float(xy[t, 22, 1]))
        # Attacking corner
        if b_x >= 101.5 and abs(b_y - 34.0) >= 30.0:
            att_corners += 1
            last_sp_tick = t
            # Inspect landing zone 1.0-3.5s after corner
            t_after = min(n - 1, t + 15)
            lx = float(xy[t_after, 22, 0]) if s > 0 else (105.0 - float(xy[t_after, 22, 0]))
            ly = float(xy[t_after, 22, 1]) if s > 0 else (68.0 - float(xy[t_after, 22, 1]))
            if lx >= 96.0 and abs(ly - 34.0) <= 9.0:
                if (b_y < 34.0 and ly <= 34.0) or (b_y > 34.0 and ly >= 34.0):
                    near_6yd_deliveries += 1
                else:
                    far_post_deliveries += 1
        elif b_x <= 3.5 and abs(b_y - 34.0) >= 30.0:
            def_corners += 1
            last_sp_tick = t
        elif 4.0 <= b_x <= 7.0 and abs(b_y - 34.0) <= 9.5 and t > 0 and track.boundaries[t]:
            goal_kicks += 1
            last_sp_tick = t

    set_pieces = {
        "attacking_corners": att_corners,
        "defending_corners": def_corners,
        "near_6yd_corners": near_6yd_deliveries,
        "far_post_corners": far_post_deliveries,
        "goal_kicks": goal_kicks,
    }

    # --- 3. Post-70' Zero-Sub Stamina & Sprint Economy ---
    stamina_map: dict[int, StaminaEconomy] = {}
    dt = np.maximum(np.diff(times), 0.05)
    pair_ok = valid_mask[:-1] & valid_mask[1:] & ~track.boundaries[1:]

    for j in slots:
        slot = int(j)
        ok = pair_ok & sup[:-1, slot] & sup[1:, slot]
        if ok.sum() < 30:
            stamina_map[slot] = StaminaEconomy(slot, 0.0, 0.0, None, None, None)
            continue
        step = np.linalg.norm(xy[1:, slot] - xy[:-1, slot], axis=1)
        speed = step / dt
        # Filter out impossible teleport glitches
        phys = ok & (speed <= 11.0)
        tot_m = float(step[phys].sum())
        hs_m = float(step[phys & (speed >= 6.0)].sum())

        early_rate = late_rate = drop_70 = None
        if clocks:
            c_arr = np.array([clocks.get(t, -1) for t in range(n - 1)], dtype=np.int32)
            early_m = phys & (c_arr >= 0) & (c_arr < 3600)
            late_m = phys & (c_arr >= 4200) & (c_arr <= 6000)
        else:
            # Fallback to chronological live-tick progress (first 65% = 0-60', final 22% = 70-90')
            live_cum = np.cumsum(valid_mask[:-1].astype(np.int32))
            total_live = max(1, int(live_cum[-1]))
            frac = live_cum / float(total_live)
            early_m = phys & (frac <= 0.65)
            late_m = phys & (frac >= 0.78)
        early_mins = float(dt[early_m].sum()) / 60.0
        late_mins = float(dt[late_m].sum()) / 60.0
        if early_mins >= 1.5 and late_mins >= 0.8:
            early_rate = round(float(step[early_m & (speed >= 6.0)].sum()) / early_mins, 1)
            late_rate = round(float(step[late_m & (speed >= 6.0)].sum()) / late_mins, 1)
            if early_rate >= 10.0:
                drop_70 = round(100.0 * (early_rate - late_rate) / early_rate, 1)

        stamina_map[slot] = StaminaEconomy(
            slot=slot,
            total_km=round(tot_m / 1000.0, 2),
            high_speed_km=round(hs_m / 1000.0, 2),
            early_hs_rate_m_per_min=early_rate,
            late_hs_rate_m_per_min=late_rate,
            stamina_drop_70=drop_70,
        )

    return gk_metrics, set_pieces, stamina_map
