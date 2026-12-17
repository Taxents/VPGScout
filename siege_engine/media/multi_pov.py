"""Multi-POV Synchronized Fusion for 11v11 VPG Matches (Phase 5).

When 2+ players stream the same FC 27 Clubs match, fuses their timelines:
  1. Sub-second alignment via shared HUD match-clock anchors (robust median + MAD check).
  2. Complementary radar/pitch trajectory fusion (fills webcam occlusions & Pro-Cam drops).
  3. Joint identity vote pooling (combines both lobbies, corner HUDs, and overhead views).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class PovAlignment:
    offset_ticks: int       # t_b ≈ t_a + offset_ticks
    matched_anchors: int
    mad_ticks: float
    valid: bool


def align_pov_clocks(
    anchors_a: list[tuple[int, int]],
    anchors_b: list[tuple[int, int]],
    *,
    min_shared: int = 8,
    max_mad_ticks: float = 3.0,
) -> PovAlignment:
    """Align two streams' `(tick, match_clock_sec)` anchor lists via shared clock seconds."""
    map_a: dict[int, list[int]] = defaultdict(list)
    for t, sec in anchors_a:
        map_a[int(sec)].append(int(t))
    diffs: list[int] = []
    for t_b, sec in anchors_b:
        ts_a = map_a.get(int(sec))
        if ts_a:
            # Use median tick for this match second in stream A
            diffs.append(int(t_b) - int(round(float(np.median(ts_a)))))
    if len(diffs) < min_shared:
        return PovAlignment(0, len(diffs), 999.0, False)
    arr = np.asarray(diffs, dtype=np.float64)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    return PovAlignment(
        offset_ticks=int(round(med)),
        matched_anchors=len(diffs),
        mad_ticks=round(mad, 3),
        valid=(mad <= max_mad_ticks),
    )


def fuse_pov_tracks(
    xy_a: np.ndarray,
    sup_a: np.ndarray,
    xy_b: np.ndarray,
    sup_b: np.ndarray,
    offset_ticks: int,
    *,
    flip_b_sides: bool = False,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Fuse two `(T, 23, 2)` pitch tracks using `t_b = t_a + offset_ticks`.

    Returns `(fused_xy, fused_sup, filled_cells)` where `filled_cells` is the number of
    `(tick, entity)` cells rescued from POV B where POV A was unobserved.
    """
    out_xy = np.asarray(xy_a, dtype=np.float32).copy()
    out_sup = np.asarray(sup_a, dtype=bool).copy()
    xb = np.asarray(xy_b, dtype=np.float32)
    sb = np.asarray(sup_b, dtype=bool)

    if flip_b_sides and xb.shape[1] == 23:
        perm = list(range(11, 22)) + list(range(0, 11)) + [22]
        xb = xb[:, perm, :]
        sb = sb[:, perm]

    t_a_len = len(out_xy)
    t_b_len = len(xb)
    filled = 0

    for ta in range(t_a_len):
        tb = ta + int(offset_ticks)
        if not (0 <= tb < t_b_len):
            continue
        b_ok = sb[tb] & np.isfinite(xb[tb, :, 0]) & np.isfinite(xb[tb, :, 1])
        a_ok = out_sup[ta] & np.isfinite(out_xy[ta, :, 0]) & np.isfinite(out_xy[ta, :, 1])

        rescue = (~a_ok) & b_ok
        if rescue.any():
            out_xy[ta, rescue] = xb[tb, rescue]
            out_sup[ta, rescue] = True
            filled += int(rescue.sum())

        both = a_ok & b_ok
        if both.any():
            # Only blend when both views agree spatially (<= 4.0m) to avoid slot-swap blur
            dist = np.linalg.norm(out_xy[ta, both] - xb[tb, both], axis=1)
            agree_idx = np.flatnonzero(both)[dist <= 4.0]
            if len(agree_idx):
                out_xy[ta, agree_idx] = 0.5 * (out_xy[ta, agree_idx] + xb[tb, agree_idx])

    return out_xy, out_sup, filled


def merge_pov_identity_votes(
    votes_a: dict[tuple[int, int], float],
    votes_b: dict[tuple[int, int], float],
    *,
    flip_b_sides: bool = False,
) -> dict[tuple[int, int], float]:
    """Pool `(slot, uid) -> score` identity evidence from two synchronized POVs."""
    merged: dict[tuple[int, int], float] = defaultdict(float)
    for (sl, uid), val in votes_a.items():
        merged[(int(sl), int(uid))] += float(val)
    for (sl, uid), val in votes_b.items():
        sl_m = int(sl)
        if flip_b_sides and 0 <= sl_m < 22:
            sl_m = (sl_m + 11) % 22
        merged[(sl_m, int(uid))] += float(val)
    return dict(merged)


def fuse_stored_match_runs(conn, data_root, match_id: int) -> dict:
    """Align and fuse two stored `match_video_runs` timelines for the same fixture."""
    import json
    from pathlib import Path
    from siege_engine.tracking.timeline import Timeline

    rows = conn.execute(
        """SELECT revision_sha, timeline_path, evidence_json
           FROM match_video_runs
           WHERE match_id = ? AND timeline_path != ''
           ORDER BY supported_ticks DESC, created_utc DESC LIMIT 2""",
        (int(match_id),),
    ).fetchall()
    if len(rows) < 2:
        return {"match_id": int(match_id), "fused": False, "reason": "fewer_than_2_runs"}

    root = Path(data_root)
    p_a, p_b = root / rows[0][1], root / rows[1][1]
    if not (p_a.is_file() and p_b.is_file()):
        return {"match_id": int(match_id), "fused": False, "reason": "missing_timeline_file"}

    t_a, t_b = Timeline.load(p_a), Timeline.load(p_b)
    ev_a = json.loads(rows[0][2] or "{}")
    ev_b = json.loads(rows[1][2] or "{}")
    anc_a = ((t_a.meta or {}).get("board") or {}).get("anchors") or []
    anc_b = ((t_b.meta or {}).get("board") or {}).get("anchors") or []
    aln = align_pov_clocks(anc_a, anc_b)
    if not aln.valid:
        return {"match_id": int(match_id), "fused": False, "reason": "clock_alignment_failed", "mad_ticks": aln.mad_ticks}

    flip = (
        ev_a.get("orientation") in (0, 1)
        and ev_b.get("orientation") in (0, 1)
        and ev_a["orientation"] != ev_b["orientation"]
    )
    fused_xy, fused_sup, filled = fuse_pov_tracks(
        t_a.xy, t_a.supported, t_b.xy, t_b.supported, aln.offset_ticks, flip_b_sides=flip
    )
    return {
        "match_id": int(match_id),
        "fused": True,
        "offset_ticks": aln.offset_ticks,
        "matched_anchors": aln.matched_anchors,
        "mad_ticks": aln.mad_ticks,
        "filled_cells": int(filled),
        "before_supported_cells": int(t_a.supported.sum()),
        "after_supported_cells": int(fused_sup.sum()),
    }
