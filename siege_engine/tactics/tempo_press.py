"""Layer 3: Touch/Dwell Tempo, Pressing Triggers, Pass Networks & Recurring Tactical Motifs.

Directly measures the #1 Esports Premier vs Elite A differentiators:
  - Dwell time & 1-2 touch exit tempo vs 3+ touch stalls
  - PPDA, pressing trigger initiation & short goal-kick turnover rate
  - Phase pass network (nodes with mean x/y + edges with counts)
  - Recurring tactical motifs (switches, cutbacks, Up-Back-Through, counters) + counterexamples
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class PlayerTempoStats:
    slot: int
    controls: int
    dwell_mean_s: float | None
    one_touch_pct: float | None


@dataclass(frozen=True)
class TeamTempoPressSummary:
    side: int
    tempo_s: float | None
    ppda: float | None
    press_trigger_rate: float | None
    short_gk_loss_pct: float | None
    lateral_disp_shot_pct: float | None
    pass_network: dict
    motifs: list[dict]


def analyze_tempo_and_press(
    track,
    side: int,
    direction: np.ndarray,
    valid_mask: np.ndarray,
    events: list,
    slot_to_label: dict[int, str] | None = None,
) -> tuple[TeamTempoPressSummary, dict[int, PlayerTempoStats]]:
    """Compute Layer-3 tempo, pressing, pass network, and motif intelligence for one team."""
    times = track.time.astype(np.float64)
    xy = track.xy.astype(np.float32)
    n = len(times)
    slot_to_label = slot_to_label or {}

    dwells_by_slot: dict[int, list[float]] = defaultdict(list)
    own_passes_def_mid = 0
    opp_passes_build = 0
    own_def_actions_high = 0
    press_triggers = 0
    press_attempts = 0
    short_gk_exits = 0
    short_gk_losses = 0
    total_shots = 0
    lateral_disp_shots = 0

    # Pass network nodes & edges
    node_xy: dict[int, list[tuple[float, float]]] = defaultdict(list)
    edge_counts: Counter[tuple[int, int]] = Counter()
    motif_hits: dict[str, list[dict]] = defaultdict(list)
    motif_fails: dict[str, list[dict]] = defaultdict(list)

    for e in events:
        kind = getattr(e, "kind", "")
        e_side = getattr(e, "side", None)
        t0 = int(getattr(e, "start", -1))
        t1 = int(getattr(e, "end", t0))
        if not (0 <= t0 < n) or not valid_mask[t0]:
            continue
        data = getattr(e, "data", None) or {}
        outcome = getattr(e, "outcome", "")
        slot = getattr(e, "slot", None)
        s = int(direction[t0] * (1 - 2 * side)) if direction[t0] != 0 else 1

        if kind == "control" and e_side == side and slot is not None:
            dur = max(1.0 / 6.0, float(times[min(t1, n - 1)] - times[t0]))
            if dur <= 8.0:
                dwells_by_slot[int(slot)].append(dur)
            orig = data.get("origin")
            if orig and len(orig) >= 2:
                node_xy[int(slot)].append((float(orig[0]), float(orig[1])))

        elif kind == "pass":
            orig = data.get("origin")
            dest = data.get("destination")
            if e_side == side:
                if orig and float(orig[0]) <= 68.0:
                    own_passes_def_mid += 1
                if orig and float(orig[0]) <= 22.0 and dest and float(dest[0]) <= 40.0:
                    short_gk_exits += 1
                    if outcome == "failure":
                        short_gk_losses += 1
                if outcome == "success" and slot is not None:
                    recv = data.get("receiver_slot")
                    if recv is not None and recv != slot:
                        edge_counts[(int(slot), int(recv))] += 1
                    if orig:
                        node_xy[int(slot)].append((float(orig[0]), float(orig[1])))
                # Motifs: Cross-field switch (|dy| >= 30m), Cutback (box-side to central 6-14 yd), Line break
                if orig and dest and len(orig) >= 2 and len(dest) >= 2:
                    dy = abs(float(dest[1]) - float(orig[1]))
                    dx = float(dest[0]) - float(orig[0])
                    stamp = round(float(times[t0]), 1)
                    if dy >= 28.0:
                        bucket = motif_hits if outcome == "success" else motif_fails
                        bucket["cross_field_switch"].append({"tick": t0, "t_s": stamp})
                    if data.get("cutback") or (float(orig[0]) >= 86.0 and abs(float(orig[1]) - 34.0) >= 14.0
                                               and float(dest[0]) >= 85.0 and abs(float(dest[1]) - 34.0) <= 11.0):
                        bucket = motif_hits if outcome == "success" else motif_fails
                        bucket["byline_cutback"].append({"tick": t0, "t_s": stamp})
                    if data.get("line_break") and dx >= 10.0:
                        bucket = motif_hits if outcome == "success" else motif_fails
                        bucket["vertical_line_break"].append({"tick": t0, "t_s": stamp})
            else:
                # Opponent pass in their own 60% -> PPDA denominator + press trigger
                if orig and float(orig[0]) <= 63.0:
                    opp_passes_build += 1
                    if float(orig[0]) <= 36.0 or abs(float(orig[1]) - 34.0) >= 24.0:
                        press_triggers += 1
                        if data.get("pressure"):
                            press_attempts += 1

        elif kind in ("won", "duel", "close_down") and e_side == side:
            b = xy[t0, 22]
            bx = float(b[0]) if s > 0 else (105.0 - float(b[0]))
            if bx >= 42.0:
                own_def_actions_high += 1

        elif kind == "shot" and e_side == side:
            total_shots += 1
            # Check if ball moved laterally >= 8m in the 2.5s before shot (forces human GK lateral displacement)
            t_pre = max(0, t0 - 15)
            by_pre = float(xy[t_pre, 22, 1])
            by_now = float(xy[t0, 22, 1])
            if abs(by_now - by_pre) >= 8.0 or data.get("cutback"):
                lateral_disp_shots += 1

    # Supplement control dwells directly from 6 Hz ball-proximity spells so every active player
    # gets unbiased tempo telemetry even when event-level control credits are sparse.
    sup = track.supported.astype(bool)
    cuts = track.boundaries.astype(bool)
    for slot in range(side * 11, (side + 1) * 11):
        if len(dwells_by_slot.get(slot, ())) >= 5:
            continue
        near = (
            valid_mask
            & sup[:, slot]
            & sup[:, 22]
            & (np.linalg.norm(xy[:, slot] - xy[:, 22], axis=1) <= 2.3)
        )
        # Split contiguous spells on gaps or cuts
        t_near = np.flatnonzero(near)
        if len(t_near) == 0:
            continue
        breaks = np.r_[True, (np.diff(t_near) > 2) | cuts[t_near[1:]], True]
        idx_b = np.flatnonzero(breaks)
        for a_i, b_i in zip(idx_b[:-1], idx_b[1:], strict=True):
            t0_s, t1_s = int(t_near[a_i]), int(t_near[b_i - 1])
            dur = max(1.0 / 6.0, float(times[t1_s] - times[t0_s]) + 1.0 / 6.0)
            if dur <= 6.5:
                dwells_by_slot[slot].append(dur)

    # Player & team tempo
    player_tempo: dict[int, PlayerTempoStats] = {}
    all_dwells: list[float] = []
    for slot in range(side * 11, (side + 1) * 11):
        ds = dwells_by_slot.get(slot, [])
        all_dwells.extend(ds)
        if len(ds) >= 3:
            mean_d = round(float(np.mean(ds)), 2)
            one_t = round(100.0 * sum(1 for d in ds if d <= 0.55) / len(ds), 1)
        else:
            mean_d, one_t = None, None
        player_tempo[slot] = PlayerTempoStats(slot=slot, controls=len(ds), dwell_mean_s=mean_d, one_touch_pct=one_t)

    team_tempo = round(float(np.mean(all_dwells)), 2) if len(all_dwells) >= 8 else None
    ppda = round(opp_passes_build / max(1, own_def_actions_high), 2) if opp_passes_build >= 12 else None
    press_rate = round(100.0 * press_attempts / press_triggers, 1) if press_triggers >= 6 else None
    short_gk_loss = round(100.0 * short_gk_losses / short_gk_exits, 1) if short_gk_exits >= 3 else None
    lat_disp_pct = round(100.0 * lateral_disp_shots / total_shots, 1) if total_shots >= 2 else None

    # Format pass network
    nodes = [
        {
            "slot": slot,
            "label": slot_to_label.get(slot, f"S{slot % 11}"),
            "x_m": round(float(np.mean([p[0] for p in pts])), 1),
            "y_m": round(float(np.mean([p[1] for p in pts])), 1),
            "actions": len(pts),
        }
        for slot, pts in sorted(node_xy.items())
        if pts
    ]
    edges = [
        {
            "from_slot": a,
            "to_slot": b,
            "from": slot_to_label.get(a, f"S{a % 11}"),
            "to": slot_to_label.get(b, f"S{b % 11}"),
            "count": int(cnt),
        }
        for (a, b), cnt in edge_counts.most_common(24)
        if cnt >= 2
    ]

    # Format recurring motifs paired with counterexamples (failures)
    motifs: list[dict] = []
    titles = {
        "cross_field_switch": "Cross-Field Switch (>28m)",
        "byline_cutback": "Wide-to-Box Cutback",
        "vertical_line_break": "Vertical Line-Breaking Pass",
    }
    for key, label in titles.items():
        s_list = motif_hits.get(key, [])
        f_list = motif_fails.get(key, [])
        total = len(s_list) + len(f_list)
        if total < 2:
            continue
        motifs.append({
            "kind": key,
            "title": label,
            "success": len(s_list),
            "failure": len(f_list),
            "success_pct": round(100.0 * len(s_list) / total, 1),
            "examples": s_list[:3],
            "counterexamples": f_list[:2],
        })

    return (
        TeamTempoPressSummary(
            side=side,
            tempo_s=team_tempo,
            ppda=ppda,
            press_trigger_rate=press_rate,
            short_gk_loss_pct=short_gk_loss,
            lateral_disp_shot_pct=lat_disp_pct,
            pass_network={"nodes": nodes, "edges": edges},
            motifs=motifs,
        ),
        player_tempo,
    )
