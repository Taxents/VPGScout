"""Layer 1: Macro Team Shape, Live IP/OOP Formation Classifier, Rest Defence & Line Height.

Computes symmetric both-teams structural metrics from 6 Hz all-22 + ball coordinates:
  - Live In-Possession (IP) and Out-of-Possession (OOP) formation classification
    (3-1-4-2, 5-3-2, 3-5-2, 4-3-2-1, 4-3-3, 3-4-2-1, 4-4-2, 4-2-3-1)
  - 5-3-2 OOP wingback morph compliance %
  - Rest-defence floor (exact defenders behind ball; % of attacks with <4 behind ball)
  - Defensive line height, vertical & horizontal compactness (20-25m OOP vs 35-40m IP)
  - Field tilt (final-third share) & period splits (0-45', 46-70', 70-90')
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from scipy.optimize import linear_sum_assignment


# Normalized [0..1, 0..1] 10-outfield-player templates (attacking right)
FORMATION_TEMPLATES: dict[str, np.ndarray] = {
    "3-1-4-2": np.array([
        [0.18, 0.24], [0.16, 0.50], [0.18, 0.76],  # 3 CBs
        [0.36, 0.50],                              # 1 CDM
        [0.54, 0.10], [0.52, 0.36], [0.52, 0.64], [0.54, 0.90],  # LM, LCM, RCM, RM
        [0.82, 0.36], [0.82, 0.64],                # 2 STs
    ], dtype=np.float32),
    "5-3-2": np.array([
        [0.16, 0.10], [0.15, 0.30], [0.14, 0.50], [0.15, 0.70], [0.16, 0.90],  # Back 5
        [0.44, 0.28], [0.42, 0.50], [0.44, 0.72],  # 3 MFs
        [0.78, 0.36], [0.78, 0.64],                # 2 STs
    ], dtype=np.float32),
    "3-5-2": np.array([
        [0.18, 0.24], [0.16, 0.50], [0.18, 0.76],
        [0.38, 0.36], [0.38, 0.64],                # 2 CDMs
        [0.56, 0.10], [0.60, 0.50], [0.56, 0.90],  # LM, CAM, RM
        [0.82, 0.36], [0.82, 0.64],
    ], dtype=np.float32),
    "4-3-2-1": np.array([
        [0.20, 0.12], [0.18, 0.38], [0.18, 0.62], [0.20, 0.88],  # Back 4
        [0.46, 0.26], [0.44, 0.50], [0.46, 0.74],  # 3 CMs
        [0.70, 0.28], [0.70, 0.72],                # LF, RF
        [0.84, 0.50],                              # ST
    ], dtype=np.float32),
    "4-3-3": np.array([
        [0.20, 0.12], [0.18, 0.38], [0.18, 0.62], [0.20, 0.88],
        [0.46, 0.28], [0.42, 0.50], [0.46, 0.72],
        [0.76, 0.14], [0.84, 0.50], [0.76, 0.86],
    ], dtype=np.float32),
    "3-4-2-1": np.array([
        [0.18, 0.24], [0.16, 0.50], [0.18, 0.76],
        [0.48, 0.10], [0.46, 0.38], [0.46, 0.62], [0.48, 0.90],
        [0.72, 0.32], [0.72, 0.68],
        [0.86, 0.50],
    ], dtype=np.float32),
    "4-4-2": np.array([
        [0.20, 0.12], [0.18, 0.38], [0.18, 0.62], [0.20, 0.88],
        [0.52, 0.12], [0.48, 0.38], [0.48, 0.62], [0.52, 0.88],
        [0.82, 0.36], [0.82, 0.64],
    ], dtype=np.float32),
    "4-2-3-1": np.array([
        [0.20, 0.12], [0.18, 0.38], [0.18, 0.62], [0.20, 0.88],
        [0.40, 0.36], [0.40, 0.64],
        [0.66, 0.14], [0.66, 0.50], [0.66, 0.86],
        [0.85, 0.50],
    ], dtype=np.float32),
}


@dataclass(frozen=True)
class TeamShapeSummary:
    side: int
    observed_mins: float
    ip_shape: str
    oop_shape: str
    morph_532_pct: float | None
    line_height_m: float | None
    compact_v_m: float | None
    compact_h_m: float | None
    rest_def_avg: float | None
    rest_def_under4_pct: float | None
    field_tilt: float | None
    period_splits: dict


def classify_formation(outfield_xy: np.ndarray) -> str:
    """Match 10 outfield player mean coordinates [10, 2] to the closest Clubs formation template."""
    if len(outfield_xy) < 8:
        return ""
    pts = outfield_xy.astype(np.float32)
    x_min, x_max = float(pts[:, 0].min()), float(pts[:, 0].max())
    y_min, y_max = float(pts[:, 1].min()), float(pts[:, 1].max())
    norm = np.column_stack([
        (pts[:, 0] - x_min) / max(x_max - x_min, 8.0),
        (pts[:, 1] - y_min) / max(y_max - y_min, 8.0),
    ])
    best_name, best_cost = "", 1e9
    for name, tmpl in FORMATION_TEMPLATES.items():
        cost_mat = np.linalg.norm(norm[:, None, :] - tmpl[None, :, :], axis=-1)
        r, c = linear_sum_assignment(cost_mat)
        cost = float(cost_mat[r, c].mean())
        if cost < best_cost:
            best_cost = cost
            best_name = name
    return best_name


def infer_ball_possession_side(track, valid_mask: np.ndarray) -> np.ndarray:
    """Fast per-tick possession side (-1=unknown, 0=side0, 1=side1) from ball proximity + persistence."""
    n = len(track.pts)
    poss = np.full(n, -1, dtype=np.int8)
    xy = track.xy
    sup = track.supported
    for t in np.flatnonzero(valid_mask):
        if not sup[t, 22]:
            continue
        b = xy[t, 22]
        d0 = np.where(sup[t, :11], np.linalg.norm(xy[t, :11] - b, axis=1), 999.0).min()
        d1 = np.where(sup[t, 11:22], np.linalg.norm(xy[t, 11:22] - b, axis=1), 999.0).min()
        if d0 < 2.6 and d0 + 0.6 < d1:
            poss[t] = 0
        elif d1 < 2.6 and d1 + 0.6 < d0:
            poss[t] = 1
    # Forward-fill short flights up to 18 ticks (3 s) inside continuous live segments
    cuts = track.boundaries
    last = -1
    gap = 0
    for t in range(n):
        if cuts[t] or not valid_mask[t]:
            last = -1
            gap = 0
            continue
        if poss[t] >= 0:
            last = int(poss[t])
            gap = 0
        elif last >= 0 and gap < 18:
            poss[t] = last
            gap += 1
        else:
            last = -1
    return poss


def analyze_team_shape(
    track,
    side: int,
    direction: np.ndarray,
    valid_mask: np.ndarray,
    poss_side: np.ndarray,
    clocks: dict[int, int] | None = None,
) -> TeamShapeSummary:
    """Compute complete Layer-1 structural & shape metrics for one team (`side` in 0, 1)."""
    slots = np.arange(side * 11, (side + 1) * 11)
    xy = track.xy
    sup = track.supported
    sign = direction * (1 - 2 * side)  # +1 means this team attacks toward x=105

    active = valid_mask & (sign != 0)
    obs_mins = round(float(active.sum()) / 360.0, 2)
    if active.sum() < 30:
        return TeamShapeSummary(side, obs_mins, "", "", None, None, None, None, None, None, None, {})

    # Orient all positions into attacking-right frame [0..105, 0..68]
    idx = np.flatnonzero(active)
    s_vec = sign[idx]
    px = np.where(s_vec[:, None] > 0, xy[idx][:, slots, 0], 105.0 - xy[idx][:, slots, 0])
    py = np.where(s_vec[:, None] > 0, xy[idx][:, slots, 1], 68.0 - xy[idx][:, slots, 1])
    bx = np.where(s_vec > 0, xy[idx, 22, 0], 105.0 - xy[idx, 22, 0])
    psup = sup[idx][:, slots]

    # Identify deepest slot (GK) per tick to separate outfield 10
    deep_x = np.where(psup, px, 999.0)
    gk_col = deep_x.argmin(axis=1)
    outfield_mask = psup.copy()
    outfield_mask[np.arange(len(idx)), gk_col] = False

    ip_mask = poss_side[idx] == side
    oop_mask = poss_side[idx] == (1 - side)

    def _mean_outfield(phase_mask: np.ndarray) -> np.ndarray:
        sub = np.flatnonzero(phase_mask & (outfield_mask.sum(axis=1) >= 9))
        if len(sub) < 12:
            return np.empty((0, 2), dtype=np.float32)
        # Exclude the modal GK slot across this phase
        modal_gk = int(np.bincount(gk_col[sub], minlength=11).argmax())
        cols = [c for c in range(11) if c != modal_gk]
        pts = []
        for c in cols:
            ok = psup[sub, c]
            if ok.sum() >= 6:
                pts.append([float(px[sub[ok], c].mean()), float(py[sub[ok], c].mean())])
        return np.array(pts, dtype=np.float32)

    ip_shape = classify_formation(_mean_outfield(ip_mask))
    oop_shape = classify_formation(_mean_outfield(oop_mask))

    # 5-3-2 OOP morph compliance: when OOP and ball is in own/mid half (bx < 60),
    # are >=5 outfield players within 7m of the deepest outfield defensive line?
    oop_deep_idx = np.flatnonzero(oop_mask & (bx < 62.0) & (outfield_mask.sum(axis=1) >= 9))
    morph_532 = None
    line_heights = []
    compact_vs = []
    compact_hs = []
    if len(oop_deep_idx) >= 12:
        back5_hits = 0
        for k in oop_deep_idx:
            xs = np.sort(px[k, outfield_mask[k]])
            ys = py[k, outfield_mask[k]]
            if len(xs) >= 8:
                back_line = float(np.median(xs[:3]))
                line_heights.append(back_line)
                compact_vs.append(float(xs[-1] - xs[0]))
                compact_hs.append(float(ys.max() - ys.min()))
                if int((xs <= back_line + 7.0).sum()) >= 5:
                    back5_hits += 1
        morph_532 = round(100.0 * back5_hits / len(oop_deep_idx), 1)

    # Rest-defence floor: when IP and ball is in opponent half (bx >= 52.5),
    # count outfield players + GK behind ball (x <= bx - 2.0)
    att_idx = np.flatnonzero(ip_mask & (bx >= 52.5) & (outfield_mask.sum(axis=1) >= 9))
    rest_avg = None
    rest_under4 = None
    if len(att_idx) >= 12:
        behind = (outfield_mask[att_idx] & (px[att_idx] <= (bx[att_idx, None] - 2.0))).sum(axis=1)
        rest_avg = round(float(behind.mean()), 2)
        rest_under4 = round(100.0 * float((behind < 4).mean()), 1)

    # Field tilt: share of final-third possession ticks (bx >= 70 for IP vs bx <= 35 for OOP)
    own_f3 = int((ip_mask & (bx >= 70.0)).sum())
    opp_f3 = int((oop_mask & (bx <= 35.0)).sum())
    field_tilt = round(100.0 * own_f3 / (own_f3 + opp_f3), 1) if (own_f3 + opp_f3) >= 20 else None

    # Period splits (0-45', 46-70', 70-90')
    period_splits = {}
    if clocks:
        sec_arr = np.array([clocks.get(int(t), -1) for t in idx], dtype=np.int32)
        for label, lo, hi in (("0_45", 0, 2700), ("46_70", 2700, 4200), ("70_90", 4200, 7200)):
            pm = (sec_arr >= lo) & (sec_arr < hi)
            if pm.sum() < 18:
                continue
            sub_oop = np.flatnonzero(pm & oop_mask & (outfield_mask.sum(axis=1) >= 9))
            lh = None
            if len(sub_oop) >= 6:
                lh = round(float(np.mean([np.sort(px[k, outfield_mask[k]])[:3].mean() for k in sub_oop])), 1)
            period_splits[label] = {
                "ticks": int(pm.sum()),
                "poss_pct": round(100.0 * float((pm & ip_mask).sum()) / max(1, int((pm & (ip_mask | oop_mask)).sum())), 1),
                "line_height_m": lh,
            }

    return TeamShapeSummary(
        side=side,
        observed_mins=obs_mins,
        ip_shape=ip_shape,
        oop_shape=oop_shape,
        morph_532_pct=morph_532,
        line_height_m=round(float(np.mean(line_heights)), 1) if line_heights else None,
        compact_v_m=round(float(np.mean(compact_vs)), 1) if compact_vs else None,
        compact_h_m=round(float(np.mean(compact_hs)), 1) if compact_hs else None,
        rest_def_avg=rest_avg,
        rest_def_under4_pct=rest_under4,
        field_tilt=field_tilt,
        period_splits=period_splits,
    )
