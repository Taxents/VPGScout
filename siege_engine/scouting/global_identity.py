"""Closed-World 11v11 Global Identity Solver (Hungarian / Factor-Graph Assignment).

Instead of discarding 200-350+ identity reads per match as single-frame 'tie'/'single'
rejects, solves the optimal 1-to-1 bijection between the 11 radar tracklet slots and the
11 known VPG roster players per team by fusing 5 orthogonal potentials:
  1. Pre-match Lobby lock (exact or unique partial-scroll match)
  2. Bottom-corner active-player HUD nameplate accumulations
  3. Overhead nameplate OCR accumulations (including soft-resolved tie frames)
  4. 90-minute spatial formation centroid priors (GK, LB, LCB, RCB, RB, CDM, CAM, ST...)
  5. Exact VPG/EA end-of-match stat-vector reconciliation ('Sudoku' constraint)
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np
from scipy.optimize import linear_sum_assignment


# Canonical attacking-right normalized pitch centroids (x in [0,1], y in [0,1]) for FC 27 VPG roles
ROLE_CENTROIDS: dict[str, tuple[float, float]] = {
    "GK": (0.04, 0.50),
    "LB": (0.28, 0.14),
    "LWB": (0.38, 0.12),
    "LCB": (0.24, 0.34),
    "CB": (0.23, 0.50),
    "RCB": (0.24, 0.66),
    "RB": (0.28, 0.86),
    "RWB": (0.38, 0.88),
    "LDM": (0.43, 0.36),
    "CDM": (0.42, 0.50),
    "RDM": (0.43, 0.64),
    "LM": (0.56, 0.14),
    "LCM": (0.52, 0.34),
    "CM": (0.52, 0.50),
    "RCM": (0.52, 0.66),
    "RM": (0.56, 0.86),
    "LAM": (0.67, 0.25),
    "CAM": (0.66, 0.50),
    "RAM": (0.67, 0.75),
    "LW": (0.76, 0.15),
    "LF": (0.77, 0.32),
    "LST": (0.80, 0.36),
    "CF": (0.76, 0.50),
    "ST": (0.82, 0.50),
    "RST": (0.80, 0.64),
    "RF": (0.77, 0.68),
    "RW": (0.76, 0.85),
}


@dataclass(frozen=True)
class GlobalSlotBinding:
    slot: int
    vpg_user_id: int
    role: str
    score: float
    margin: float
    confidence: float
    evidence: tuple[str, ...]


def solve_team_global_identity(
    *,
    slots: list[int],
    slot_centroids: dict[int, tuple[float, float]],
    roster: list[dict],
    lobby_locks: dict[int, tuple[int, str]] | None = None,
    hud_votes: dict[tuple[int, int], float] | None = None,
    ocr_votes: dict[tuple[int, int], float] | None = None,
    slot_stats: dict[int, dict[str, float]] | None = None,
    min_margin: float = 1.4,
    allow_spatial_only: bool = False,
) -> dict[int, GlobalSlotBinding]:
    """Solve 1-to-1 optimal assignment between radar `slots` and `roster` players for one team.

    Args:
        slots: radar slot indices (up to 11) belonging to one team.
        slot_centroids: `slot -> (norm_x, norm_y)` in attacking-right `[0,1]x[0,1]` coordinates.
        roster: list of dicts with keys `uid`, `role`, and optional `goals`, `shots`, `passes`, `saves`.
        lobby_locks: `slot -> (uid, 'exact' | 'partial_unique')`.
        hud_votes: `(slot, uid) -> accumulated log-likelihood` from bottom-corner HUD.
        ocr_votes: `(slot, uid) -> accumulated log-likelihood` from overhead OCR.
        slot_stats: `slot -> {'goals': ..., 'shots': ..., 'passes': ..., 'saves': ...}`.
        min_margin: minimum score advantage over runner-up assignment to emit a binding.
        allow_spatial_only: if False (default), requires at least one non-spatial anchor or
            GK-box uniqueness or strong stat-vector proof before binding an outfield slot.
    """
    if not slots or not roster:
        return {}
    n_s = len(slots)
    n_r = len(roster)
    lobby_locks = lobby_locks or {}
    hud_votes = hud_votes or {}
    ocr_votes = ocr_votes or {}
    slot_stats = slot_stats or {}

    # Score matrix S[i, j] = higher is better match for (slots[i], roster[j])
    from collections import Counter
    role_counts = Counter(str(p.get("role") or "").upper() for p in roster)
    S = np.zeros((n_s, n_r), dtype=np.float64)
    ev_tags: dict[tuple[int, int], list[str]] = {}

    # Precompute team-relative rank coordinates (0..1) for outfield slots & roster roles so
    # high-press / deep-block team shifts never distort formation geometry!
    outfield_slots = [sl for sl in slots if slot_centroids.get(sl, (0.5, 0.5))[0] > 0.14]
    slot_rel: dict[int, tuple[float, float]] = {}
    if len(outfield_slots) >= 4:
        xs_s = np.array([slot_centroids[sl][0] for sl in outfield_slots], dtype=np.float64)
        ys_s = np.array([slot_centroids[sl][1] for sl in outfield_slots], dtype=np.float64)
        rx_s = np.argsort(np.argsort(xs_s)) / max(1, len(outfield_slots) - 1)
        ry_s = np.argsort(np.argsort(ys_s)) / max(1, len(outfield_slots) - 1)
        for sl, rxv, ryv in zip(outfield_slots, rx_s.tolist(), ry_s.tolist()):
            slot_rel[sl] = (0.18 + 0.68 * rxv, 0.12 + 0.76 * ryv)

    outfield_roster = [j for j, p in enumerate(roster) if str(p.get("role") or "").upper() != "GK"]
    role_rel: dict[int, tuple[float, float]] = {}
    if len(outfield_roster) >= 4:
        xs_r = np.array([ROLE_CENTROIDS.get(str(roster[j].get("role") or "").upper(), (0.5, 0.5))[0] for j in outfield_roster])
        ys_r = np.array([ROLE_CENTROIDS.get(str(roster[j].get("role") or "").upper(), (0.5, 0.5))[1] for j in outfield_roster])
        rx_r = np.argsort(np.argsort(xs_r)) / max(1, len(outfield_roster) - 1)
        ry_r = np.argsort(np.argsort(ys_r)) / max(1, len(outfield_roster) - 1)
        for j_idx, rxv, ryv in zip(outfield_roster, rx_r.tolist(), ry_r.tolist()):
            role_rel[j_idx] = (0.18 + 0.68 * rxv, 0.12 + 0.76 * ryv)

    for i, sl in enumerate(slots):
        cx, cy = slot_centroids.get(sl, (0.5, 0.5))
        s_st = slot_stats.get(sl, {})
        for j, p in enumerate(roster):
            uid = int(p["uid"])
            role = str(p.get("role") or "").upper()
            is_unique_role = (role_counts.get(role, 0) == 1)
            tags: list[str] = []
            score = 0.0

            # 1. Pre-match Lobby Lock
            lk = lobby_locks.get(sl)
            if lk is not None and int(lk[0]) == uid:
                score += 12.0 if lk[1] == "exact" else 6.0
                tags.append(f"lobby:{lk[1]}")

            # 2. Bottom-Corner HUD Nameplate Accumulation
            hv = float(hud_votes.get((sl, uid), 0.0))
            if hv > 0.0:
                score += min(14.0, 2.2 * hv)
                tags.append("corner_hud")

            # 3. Overhead Nameplate OCR Accumulation (including soft-resolved ties)
            ov = float(ocr_votes.get((sl, uid), 0.0))
            if ov > 0.0:
                score += min(14.0, 2.0 * ov)
                tags.append("overhead_ocr")

            # 4. Spatial Formation Centroid Prior (blends absolute + team-relative topology!)
            rx, ry = ROLE_CENTROIDS.get(role, (0.50, 0.50))
            abs_dist = math.hypot(cx - rx, cy - ry)
            if sl in slot_rel and j in role_rel:
                rel_dist = math.hypot(slot_rel[sl][0] - role_rel[j][0], slot_rel[sl][1] - role_rel[j][1])
                dist = 0.45 * abs_dist + 0.55 * rel_dist
            else:
                dist = abs_dist
            if role == "GK":
                # GK is uniquely anchored to x < 0.14
                spatial = 6.0 if cx <= 0.14 else -8.0
                if cx <= 0.14:
                    tags.append("gk_spatial")
            else:
                # Outfield player cannot be deep in own 6-yard box as GK
                spatial = -6.0 if cx <= 0.10 else max(-2.5, 3.2 - 6.2 * dist)
                lmode = p.get("lobby_mode")
                if lmode in ("exact", "partial_unique") and dist <= 0.24:
                    spatial += 2.4 if lmode == "exact" else 1.6
                    tags.append(f"lobby:{lmode}")
                elif is_unique_role and dist <= 0.20:
                    tags.append("unique_role_spatial")
                elif dist <= 0.14:
                    tags.append("role_spatial")
            score += spatial

            # 5. Exact VPG/EA Stat-Vector 'Sudoku' Reconciliation
            stat_bonus = 0.0
            vpg_g = int(p.get("goals") or 0)
            obs_g = int(s_st.get("goals") or 0)
            if obs_g > 0 and vpg_g > 0:
                # If this player is the ONLY scorer on the team, that's a deterministic Sudoku lock!
                team_scorers = sum(1 for rp in roster if int(rp.get("goals") or 0) > 0)
                stat_bonus += 8.0 if team_scorers == 1 else (4.0 * min(obs_g, vpg_g))
                tags.append("vpg_goals")
            elif obs_g > 0 and vpg_g == 0:
                stat_bonus -= 5.0  # Impossible: player scored 0 goals in VPG!

            vpg_p = int(p.get("passes") or 0)
            obs_p = float(s_st.get("passes") or 0.0)
            if vpg_p >= 5 and obs_p >= 3:
                rel_err = abs(obs_p - vpg_p) / max(10.0, float(vpg_p))
                stat_bonus += max(-1.0, 1.0 - 1.5 * rel_err)
            score += stat_bonus

            S[i, j] = score
            ev_tags[(i, j)] = tags

    # Solve exact maximum-weight 1-to-1 assignment via Hungarian algorithm
    row_ind, col_ind = linear_sum_assignment(-S)
    best_total = float(S[row_ind, col_ind].sum())

    out: dict[int, GlobalSlotBinding] = {}
    for i, j in zip(row_ind.tolist(), col_ind.tolist()):
        sl = slots[i]
        p = roster[j]
        uid = int(p["uid"])
        role = str(p.get("role") or "").upper()
        tags = ev_tags[(i, j)]
        has_direct = any(
            t.startswith("lobby:")
            or t in ("corner_hud", "overhead_ocr", "gk_spatial", "vpg_goals", "unique_role_spatial")
            for t in tags
        )
        if not allow_spatial_only and not has_direct:
            continue

        # Compute exact global runner-up margin by forbidding (i, j) and re-solving
        if n_s >= 2 and n_r >= 2:
            S_alt = S.copy()
            S_alt[i, j] = -1e6
            r2, c2 = linear_sum_assignment(-S_alt)
            alt_total = float(S_alt[r2, c2].sum())
            margin = max(0.0, best_total - alt_total)
        else:
            margin = float(S[i, j])

        if margin < min_margin:
            continue
        conf = round(1.0 / (1.0 + math.exp(-0.65 * margin)), 3)
        out[sl] = GlobalSlotBinding(
            slot=sl,
            vpg_user_id=uid,
            role=role,
            score=round(float(S[i, j]), 3),
            margin=round(float(margin), 3),
            confidence=conf,
            evidence=tuple(tags),
        )
    return out
