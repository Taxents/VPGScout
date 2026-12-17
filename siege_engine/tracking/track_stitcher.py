"""Cross-Cut Persistent Track Stitcher (Phase B1).

Bridges short radar/cut interruptions (<= 3.0s) where `solver.py` re-indexes slot IDs
0..10 by solving velocity-extrapolated 1-to-1 Hungarian position matching per team.
Propagates verified `(seg_id, slot) -> (uid, conf)` bindings forward & backward across
short micro-cuts without ever leaking across long replays or halftime resets.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment


def _edge_state(xy: np.ndarray, sup: np.ndarray, a: int, b: int, side_slot: int, *, at_end: bool, fps: float = 6.0):
    """Return `(pos_map, vel_map)` for slots on `side_slot` at the start or end of `[a, b)`."""
    slots = range(side_slot * 11, (side_slot + 1) * 11)
    pos: dict[int, np.ndarray] = {}
    vel: dict[int, np.ndarray] = {}
    rng = range(b - 1, a - 1, -1) if at_end else range(a, b)
    for sl in slots:
        found = []
        for t in rng:
            if sup[t, sl] and np.isfinite(xy[t, sl]).all():
                found.append(t)
                if len(found) == 2:
                    break
        if not found:
            continue
        t0 = found[0]
        pos[sl] = xy[t0, sl].astype(np.float64)
        if len(found) == 2:
            t1 = found[1]
            dt = (t0 - t1) / fps
            if abs(dt) > 1e-3:
                v = (xy[t0, sl] - xy[t1, sl]).astype(np.float64) / dt
                spd = float(np.linalg.norm(v))
                if spd > 10.5:
                    v = v * (10.5 / spd)
                vel[sl] = v
                continue
        vel[sl] = np.zeros(2, dtype=np.float64)
    return pos, vel


def _match_across_gap(
    pos_a: dict[int, np.ndarray],
    vel_a: dict[int, np.ndarray],
    pos_b: dict[int, np.ndarray],
    dt_sec: float,
    *,
    max_dist_m: float = 6.5,
    min_margin_m: float = 1.6,
) -> dict[int, int]:
    """Match slot_a -> slot_b across a short gap using velocity-extrapolated Hungarian matching."""
    sa = sorted(pos_a.keys())
    sb = sorted(pos_b.keys())
    if not sa or not sb:
        return {}
    cost = np.full((len(sa), len(sb)), 1e4, dtype=np.float64)
    for i, sl_a in enumerate(sa):
        pred = pos_a[sl_a] + vel_a.get(sl_a, 0.0) * (0.45 * dt_sec)
        for j, sl_b in enumerate(sb):
            d = float(np.linalg.norm(pred - pos_b[sl_b]))
            cost[i, j] = d
    ri, ci = linear_sum_assignment(cost)
    matches: dict[int, int] = {}
    for i, j in zip(ri.tolist(), ci.tolist()):
        d = float(cost[i, j])
        if d > max_dist_m:
            continue
        # Require runner-up separation so crowded box scrambles never swap identities
        row_sorted = np.sort(cost[i])
        col_sorted = np.sort(cost[:, j])
        r_margin = (float(row_sorted[1]) - d) if len(row_sorted) > 1 else 99.0
        c_margin = (float(col_sorted[1]) - d) if len(col_sorted) > 1 else 99.0
        if min(r_margin, c_margin) >= min_margin_m:
            matches[sa[i]] = sb[j]
    return matches


def propagate_segment_bindings(
    track,
    seg_edges: list[tuple[int, int]],
    seg_ids: np.ndarray,
    initial_bindings: dict[tuple[int, int], tuple[int, float]],
    *,
    max_gap_ticks: int = 18,
    fps: float = 6.0,
    decay: float = 0.97,
    min_conf: float = 0.65,
) -> dict[tuple[int, int], tuple[int, float]]:
    """Propagate `(seg_id, slot) -> (uid, conf)` forward & backward across short micro-cuts."""
    xy = np.asarray(track.xy, dtype=np.float32)
    sup = np.asarray(track.identity_supported, dtype=bool)
    live = np.asarray(track.live, dtype=bool)

    live_segs = [(a, b, int(seg_ids[a])) for a, b in seg_edges if b - a >= 3 and live[a:b].any()]
    if len(live_segs) < 2 or not initial_bindings:
        return dict(initial_bindings)

    out = dict(initial_bindings)

    # Precompute forward slot maps for every consecutive pair separated by <= max_gap_ticks
    pair_maps: list[tuple[int, int, dict[int, int]]] = []
    for (a1, b1, sid1), (a2, b2, sid2) in zip(live_segs, live_segs[1:]):
        gap = a2 - b1
        if gap < 0 or gap > max_gap_ticks:
            continue
        dt_sec = max(1.0, float(gap + 1)) / fps
        fwd: dict[int, int] = {}
        for side_slot in (0, 1):
            p1, v1 = _edge_state(xy, sup, a1, b1, side_slot, at_end=True, fps=fps)
            p2, _ = _edge_state(xy, sup, a2, b2, side_slot, at_end=False, fps=fps)
            fwd.update(_match_across_gap(p1, v1, p2, dt_sec))
        if fwd:
            pair_maps.append((sid1, sid2, fwd))

    # Forward pass
    for sid1, sid2, fwd in pair_maps:
        used_uids = {u for (s, _), (u, _) in out.items() if s == sid2}
        for sl1, sl2 in fwd.items():
            if (sid2, sl2) in out or (sid1, sl1) not in out:
                continue
            uid, conf = out[sid1, sl1]
            new_conf = round(conf * decay, 4)
            if new_conf >= min_conf and uid not in used_uids:
                out[sid2, sl2] = (uid, new_conf)
                used_uids.add(uid)

    # Backward pass
    for sid1, sid2, fwd in reversed(pair_maps):
        used_uids = {u for (s, _), (u, _) in out.items() if s == sid1}
        for sl1, sl2 in fwd.items():
            if (sid1, sl1) in out or (sid2, sl2) not in out:
                continue
            uid, conf = out[sid2, sl2]
            new_conf = round(conf * decay, 4)
            if new_conf >= min_conf and uid not in used_uids:
                out[sid1, sl1] = (uid, new_conf)
                used_uids.add(uid)

    return out


def extract_appearance_embedding_64d(crop_bgr: np.ndarray) -> np.ndarray:
    """Compute a fast, L2-normalized 64-d Pro Clubs appearance embedding from a player crop.

    Splits the player body into 4 vertical anatomical bands (head/hair, jersey/sleeves,
    shorts, socks/boots) x 16 LAB/HSV histogram bins so unique Pro Clubs builds & boots
    disambiguate teammates across long goal replays and halftime cuts.
    """
    import cv2

    if crop_bgr is None or crop_bgr.size == 0 or crop_bgr.ndim != 3:
        return np.zeros(64, dtype=np.float32)
    h, w = crop_bgr.shape[:2]
    if h < 8 or w < 4:
        return np.zeros(64, dtype=np.float32)
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    bands = [
        hsv[0 : max(1, h // 4), :],              # hair / head
        hsv[h // 4 : max(2, h // 2), :],         # jersey / sleeves
        hsv[h // 2 : max(3, (3 * h) // 4), :],   # shorts
        hsv[(3 * h) // 4 : h, :],                # socks / boots
    ]
    parts = []
    for b in bands:
        h_hist = np.histogram(b[:, :, 0], bins=8, range=(0, 180))[0].astype(np.float32)
        s_hist = np.histogram(b[:, :, 1], bins=4, range=(0, 256))[0].astype(np.float32)
        v_hist = np.histogram(b[:, :, 2], bins=4, range=(0, 256))[0].astype(np.float32)
        parts.append(np.concatenate([h_hist, s_hist, v_hist]))
    vec = np.concatenate(parts)
    norm = float(np.linalg.norm(vec))
    return (vec / norm) if norm > 1e-6 else vec


def propagate_across_long_cuts(
    track,
    seg_edges: list[tuple[int, int]],
    seg_ids: np.ndarray,
    dir_vec: np.ndarray,
    bindings: dict[tuple[int, int], tuple[int, float]],
    *,
    slot_embeddings: dict[tuple[int, int], np.ndarray] | None = None,
    min_seg_ticks: int = 18,
    decay: float = 0.94,
    min_conf: float = 0.68,
) -> dict[tuple[int, int], tuple[int, float]]:
    """Stitch verified bindings across long cuts (>3s replays/halftime) via team-relative topology + 64-d Re-ID."""
    xy = np.asarray(track.xy, dtype=np.float32)
    sup = np.asarray(track.identity_supported, dtype=bool)
    live = np.asarray(track.live, dtype=bool)
    embs = slot_embeddings or {}

    # Compute attacking-right normalized team-relative centroids for substantial live segments
    seg_rel: dict[tuple[int, int], dict[int, tuple[float, float]]] = {}
    ordered_sids: list[int] = []
    for a, b in seg_edges:
        if b - a < min_seg_ticks or not live[a:b].any():
            continue
        sid = int(seg_ids[a])
        ordered_sids.append(sid)
        for side_slot in (0, 1):
            slots = list(range(side_slot * 11, (side_slot + 1) * 11))
            sign = dir_vec[a:b] * (1 - 2 * side_slot)
            rel_t = np.flatnonzero(live[a:b] & (sign != 0))
            if len(rel_t) < 10:
                continue
            vt = a + rel_t
            raw_c = {}
            for sl in slots:
                t_sl = vt[sup[vt, sl]]
                if len(t_sl) < 6:
                    continue
                s_sl = dir_vec[t_sl] * (1 - 2 * side_slot)
                px = np.where(s_sl > 0, xy[t_sl, sl, 0], 105.0 - xy[t_sl, sl, 0])
                py = np.where(s_sl > 0, xy[t_sl, sl, 1], 68.0 - xy[t_sl, sl, 1])
                raw_c[sl] = (float(np.nanmedian(px)) / 105.0, float(np.nanmedian(py)) / 68.0)
            if len(raw_c) >= 6:
                seg_rel[sid, side_slot] = raw_c

    out = dict(bindings)
    if len(ordered_sids) < 2:
        return out

    def _stitch_pair(sid_src: int, sid_dst: int, side_slot: int):
        c_src = seg_rel.get((sid_src, side_slot))
        c_dst = seg_rel.get((sid_dst, side_slot))
        if not c_src or not c_dst:
            return
        sa = sorted(c_src.keys())
        sb = sorted(c_dst.keys())
        cost = np.full((len(sa), len(sb)), 10.0, dtype=np.float64)
        for i, sl_a in enumerate(sa):
            ax, ay = c_src[sl_a]
            ea = embs.get((sid_src, sl_a))
            for j, sl_b in enumerate(sb):
                bx, by = c_dst[sl_b]
                d_topo = float(np.hypot(ax - bx, ay - by))
                eb = embs.get((sid_dst, sl_b))
                if ea is not None and eb is not None and np.linalg.norm(ea) > 0 and np.linalg.norm(eb) > 0:
                    cos_dist = 1.0 - float(np.dot(ea, eb))
                    cost[i, j] = 0.55 * d_topo + 0.45 * cos_dist
                else:
                    cost[i, j] = d_topo
        ri, ci = linear_sum_assignment(cost)
        used_dst = {u for (s, _), (u, _) in out.items() if s == sid_dst}
        for i, j in zip(ri.tolist(), ci.tolist()):
            sl_a, sl_b = sa[i], sb[j]
            if (sid_src, sl_a) not in out or (sid_dst, sl_b) in out:
                continue
            d = float(cost[i, j])
            if d > 0.14:
                continue
            row_s = np.sort(cost[i])
            col_s = np.sort(cost[:, j])
            margin = min(
                (float(row_s[1]) - d) if len(row_s) > 1 else 1.0,
                (float(col_s[1]) - d) if len(col_s) > 1 else 1.0,
            )
            if margin < 0.08:
                continue
            uid, conf = out[sid_src, sl_a]
            nc = round(conf * decay, 4)
            if nc >= min_conf and uid not in used_dst:
                out[sid_dst, sl_b] = (uid, nc)
                used_dst.add(uid)

    for s1, s2 in zip(ordered_sids, ordered_sids[1:]):
        for side_slot in (0, 1):
            _stitch_pair(s1, s2, side_slot)
    for s1, s2 in reversed(list(zip(ordered_sids, ordered_sids[1:]))):
        for side_slot in (0, 1):
            _stitch_pair(s2, s1, side_slot)
    return out
