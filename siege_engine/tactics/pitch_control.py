"""Vectorized FC 27 Pitch Control, passing-lane feasibility & pre-decision snapshots.

Tuned to FC 27 Clubs 11v11 movement/ball physics (max sprint ~8.4 m/s, reaction ~0.25 s,
driven/ground pass speed ~18-24 m/s). Evaluates feasible options strictly BEFORE ball
release so Decision Quality is separated from Execution and Outcome.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np


V_PLAYER_MAX = 8.4   # m/s (182 cm meta outfield sprint)
T_REACT = 0.25       # s human reaction + turn delay
V_PASS_AVG = 20.0    # m/s ground/driven pass speed


def smooth_xt_prior(x: float, y: float) -> float:
    """Smooth attacking-right pitch threat value in [0.003, 0.35] for option ranking."""
    nx = max(0.0, min(1.0, x / 105.0))
    cy = abs(y - 34.0) / 34.0
    base = 0.004 + 0.022 * (nx ** 2.4)
    box = 0.22 * math.exp(-(((105.0 - x) / 14.0) ** 2) - ((cy / 0.38) ** 2))
    halfspace = 0.045 * math.exp(-(((88.0 - x) / 16.0) ** 2) - ((cy / 0.55) ** 2))
    return max(0.003, min(0.35, base + box + halfspace))


@dataclass(frozen=True)
class PassOption:
    target_slot: int
    dist_m: float
    interception_margin_s: float  # >0 means receiver beats nearest opponent to lane
    open_prob: float              # sigmoid(margin)
    expected_value: float         # open_prob * xt(target) - (1-open_prob) * counter_risk
    is_open: bool


@dataclass(frozen=True)
class DecisionSnapshot:
    tick: int
    actor_slot: int
    chosen_slot: int | None
    open_count: int
    best_ev: float
    chosen_ev: float | None
    decision_delta: float | None  # chosen_ev - best_ev (<= 0, closer to 0 = optimal choice)


def evaluate_pass_options(
    xy_attack_right: np.ndarray,   # [22, 2] attacking-right coords
    vel_attack_right: np.ndarray,  # [22, 2] velocities m/s
    valid: np.ndarray,             # [22] bool
    actor_slot: int,
) -> list[PassOption]:
    """Compute interception margin & expected value for every valid teammate pass option."""
    side = actor_slot // 11
    mates = [j for j in range(side * 11, (side + 1) * 11) if j != actor_slot and valid[j]]
    opps = [j for j in range((1 - side) * 11, (2 - side) * 11) if valid[j]]
    if not mates:
        return []

    origin = xy_attack_right[actor_slot]
    opp_xy = xy_attack_right[opps] if opps else np.empty((0, 2), dtype=np.float32)
    opp_v = vel_attack_right[opps] if opps else np.empty((0, 2), dtype=np.float32)

    options: list[PassOption] = []
    for m in mates:
        target = xy_attack_right[m]
        vec = target - origin
        dist = float(np.hypot(vec[0], vec[1]))
        if dist < 2.5 or dist > 58.0:
            continue
        t_ball = dist / V_PASS_AVG
        # Check nearest opponent interception along the pass corridor (t in [0.25..1.0] * t_ball)
        min_margin = 1.5
        if len(opp_xy):
            u = vec / dist
            rel = opp_xy - origin[None, :]
            along = rel @ u
            # Only opponents between passer and receiver (+2m) can intercept
            in_corridor = (along >= 1.0) & (along <= dist + 2.0)
            if in_corridor.any():
                proj = origin[None, :] + np.clip(along[in_corridor], 0.0, dist)[:, None] * u[None, :]
                t_at_proj = np.clip(along[in_corridor], 0.0, dist) / V_PASS_AVG
                opp_future = opp_xy[in_corridor] + opp_v[in_corridor] * T_REACT
                d_opp = np.linalg.norm(proj - opp_future, axis=1)
                t_opp = T_REACT + d_opp / V_PLAYER_MAX
                margins = t_opp - t_at_proj
                min_margin = float(margins.min())

        open_prob = 1.0 / (1.0 + math.exp(-3.2 * min_margin))
        xt_dest = smooth_xt_prior(float(target[0]), float(target[1]))
        counter_risk = smooth_xt_prior(105.0 - float(target[0]), 68.0 - float(target[1]))
        ev = open_prob * xt_dest - (1.0 - open_prob) * counter_risk * 0.65
        options.append(
            PassOption(
                target_slot=m,
                dist_m=round(dist, 2),
                interception_margin_s=round(min_margin, 3),
                open_prob=round(open_prob, 3),
                expected_value=round(ev, 4),
                is_open=min_margin >= 0.12,
            )
        )
    options.sort(key=lambda o: o.expected_value, reverse=True)
    return options


def pre_decision_snapshot(
    xy_attack_right: np.ndarray,
    vel_attack_right: np.ndarray,
    valid: np.ndarray,
    tick: int,
    actor_slot: int,
    chosen_slot: int | None = None,
) -> DecisionSnapshot | None:
    """Freeze pre-release pass options and score chosen decision vs best feasible option."""
    opts = evaluate_pass_options(xy_attack_right, vel_attack_right, valid, actor_slot)
    if not opts:
        return None
    best_ev = opts[0].expected_value
    open_count = sum(1 for o in opts if o.is_open)
    chosen_ev = None
    delta = None
    if chosen_slot is not None:
        match = next((o for o in opts if o.target_slot == chosen_slot), None)
        if match is not None:
            chosen_ev = match.expected_value
            delta = round(chosen_ev - best_ev, 4)
    return DecisionSnapshot(
        tick=int(tick),
        actor_slot=int(actor_slot),
        chosen_slot=chosen_slot,
        open_count=open_count,
        best_ev=best_ev,
        chosen_ev=chosen_ev,
        decision_delta=delta,
    )
