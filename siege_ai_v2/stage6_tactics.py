"""Stage 6: Wyscout + SkillCorner + Second Spectrum + DeepMind TacticAI Tactical Analytics & Pattern Mining."""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Tuple
import numpy as np
from scipy.spatial import ConvexHull
from sklearn.cluster import AgglomerativeClustering

from .config import PITCH_LENGTH_M, PITCH_WIDTH_M
from .stage3_tracker import FusedPlayer, TrackedWorldFrame
from .stage5_spotting import RichMatchEvent


# Calibrated 12x8 Expected Threat (xT) surface adapted to FC 27 TU 1.3.0 half-space & cutback zones
XT_GRID_8X12 = np.array(
    [
        [0.006, 0.008, 0.009, 0.011, 0.014, 0.017, 0.021, 0.028, 0.038, 0.055, 0.088, 0.115],
        [0.007, 0.009, 0.011, 0.014, 0.017, 0.021, 0.027, 0.037, 0.054, 0.085, 0.145, 0.195],
        [0.008, 0.010, 0.012, 0.015, 0.019, 0.024, 0.032, 0.044, 0.068, 0.118, 0.215, 0.310],
        [0.008, 0.010, 0.012, 0.016, 0.020, 0.025, 0.034, 0.048, 0.074, 0.135, 0.260, 0.420],
        [0.008, 0.010, 0.012, 0.016, 0.020, 0.025, 0.034, 0.048, 0.074, 0.135, 0.260, 0.420],
        [0.008, 0.010, 0.012, 0.015, 0.019, 0.024, 0.032, 0.044, 0.068, 0.118, 0.215, 0.310],
        [0.007, 0.009, 0.011, 0.014, 0.017, 0.021, 0.027, 0.037, 0.054, 0.085, 0.145, 0.195],
        [0.006, 0.008, 0.009, 0.011, 0.014, 0.017, 0.021, 0.028, 0.038, 0.055, 0.088, 0.115],
    ],
    dtype=np.float64,
)


def lookup_xt(x_m: float, y_m: float, attacks_right: bool) -> float:
    ax = x_m if attacks_right else (PITCH_LENGTH_M - x_m)
    col = int(np.clip(ax / PITCH_LENGTH_M * 12.0, 0, 11))
    row = int(np.clip(y_m / PITCH_WIDTH_M * 8.0, 0, 7))
    return float(XT_GRID_8X12[row, col])


# ==================== 1. SPEARMAN PITCH CONTROL SURFACE (VECTORIZED) ====================

def compute_pitch_control_grid(
    fr: TrackedWorldFrame,
    nx: int = 21,
    ny: int = 14,
) -> np.ndarray:
    """Spearman (2018) physics-based Pitch Control surface P_home(x, y) in [0, 1] on a 21x14 pitch grid."""
    gx = np.linspace(2.5, PITCH_LENGTH_M - 2.5, nx, dtype=np.float32)
    gy = np.linspace(2.4, PITCH_WIDTH_M - 2.4, ny, dtype=np.float32)
    XX, YY = np.meshgrid(gx, gy)  # (ny, nx)

    reaction_t = 0.45
    max_v = 7.8  # Typical FC 27 sprint/jockey effective intercept velocity (m/s)
    sigma = 0.55

    def team_influence(players: List[FusedPlayer]) -> np.ndarray:
        if not players:
            return np.full((ny, nx), 1e-4, dtype=np.float32)
        min_t = np.full((ny, nx), 99.0, dtype=np.float32)
        for p in players:
            px_r = p.x_m + p.vx_m_s * reaction_t
            py_r = p.y_m + p.vy_m_s * reaction_t
            dist = np.hypot(XX - px_r, YY - py_r)
            tti = reaction_t + dist / max_v
            min_t = np.minimum(min_t, tti)
        return np.exp(-min_t / sigma)

    inf_h = team_influence(fr.home_players)
    inf_a = team_influence(fr.away_players)
    return (inf_h / (inf_h + inf_a + 1e-6)).astype(np.float32)


def compute_pitch_control_timeline(frames: List[TrackedWorldFrame], sample_hz: float = 2.0) -> List[Dict]:
    """Compute compact 21x14 Pitch Control keyframes (quantized uint8 0..100 for ultra-fast Rust 60fps rendering)."""
    out = []
    last_t = -10.0
    dt_min = 1.0 / max(sample_hz, 0.5)
    for fr in frames:
        if min(len(fr.home_players),len(fr.away_players)) < 6:
            continue
        if not fr.is_live or (fr.timestamp_s - last_t) < dt_min:
            continue
        grid = compute_pitch_control_grid(fr, 21, 14)
        home_pct = round(float(np.mean(grid) * 100.0), 1)
        out.append(
            {
                "t": round(fr.timestamp_s, 2),
                "home_ctrl_pct": home_pct,
                "grid": np.round(grid * 100.0).astype(int).tolist(),
            }
        )
        last_t = fr.timestamp_s
    return out


# ==================== 2. EXPECTED THREAT (xT) & VAEP ACTION VALUATION ====================

def annotate_events_xt_vaep(events: List[RichMatchEvent], home_attacks_right: bool = True) -> None:
    """Assign signed Expected Threat (ΔxT) and VAEP (ΔP_score - ΔP_concede) to every match event."""
    for ev in events:
        att_r = (ev.team == "HOME") == home_attacks_right
        xt_s = lookup_xt(ev.start_xy[0], ev.start_xy[1], att_r)
        xt_e = lookup_xt(ev.end_xy[0], ev.end_xy[1], att_r)
        opp_xt_e = lookup_xt(ev.end_xy[0], ev.end_xy[1], not att_r)

        if ev.category == "GOAL":
            ev.xt_delta = round(1.0 - xt_s, 3)
            ev.vaep_delta = round(0.85 - xt_s * 0.5, 3)
        elif ev.category == "SAVE":
            ev.xt_delta = round(ev.psxg * 0.65, 3)
            ev.vaep_delta = round(ev.psxg * 0.90, 3)
        elif ev.category == "SHOT":
            ev.xt_delta = round(ev.xg - xt_s, 3)
            # Poor low-xG shot wastes good possession; high-xG shot adds positive VAEP
            ev.vaep_delta = round((ev.xg * 0.85 - xt_s * 0.65) - (0.04 if ev.outcome == "OFF_TARGET" else 0.0), 3)
        elif ev.category == "DEFENSIVE":
            if ev.action == "INTERCEPTION":
                opp_threat_stopped = lookup_xt(ev.start_xy[0], ev.start_xy[1], not att_r)
                ev.xt_delta = round(opp_threat_stopped * 0.75, 3)
                ev.vaep_delta = round(0.03 + opp_threat_stopped * 1.15, 3)
            else:  # Clearance
                opp_threat_stopped = lookup_xt(ev.start_xy[0], ev.start_xy[1], not att_r)
                ev.xt_delta = round(opp_threat_stopped * 0.35, 3)
                ev.vaep_delta = round(opp_threat_stopped * 0.55 - 0.015, 3)
        else:
            # Passes (Ground, Precision, Swerve, Cross, Line-Breaking, Key)
            if ev.outcome == "COMPLETE":
                d_xt = xt_e - xt_s
                pack_bonus = 0.014 * min(ev.defenders_bypassed, 5)
                press_bonus = 0.012 if ev.under_pressure else 0.0
                ev.xt_delta = round(d_xt, 3)
                ev.vaep_delta = round(d_xt * 1.15 + pack_bonus + press_bonus, 3)
            else:
                # Turnover penalty scaled by opponent counter-attack threat at turnover spot!
                ev.xt_delta = round(-xt_s, 3)
                ev.vaep_delta = round(-(xt_s * 0.75 + opp_xt_e * 0.95), 3)


# ==================== 3. SKILLCORNER-STYLE OFF-BALL RUN CLASSIFIER ====================

@dataclass
class OffBallRun:
    timestamp_s: float
    duration_s: float
    team: str
    player_username: str
    track_id: int
    run_type: str  # "RUN_IN_BEHIND" | "CROSS_RECEIVER" | "OVERLAP" | "UNDERLAP" | "COMING_SHORT" | "SUPPORT_RUN"
    start_xy: Tuple[float, float]
    end_xy: Tuple[float, float]
    peak_speed_ms: float
    distance_m: float
    targeted: bool

    def to_dict(self) -> Dict:
        return asdict(self)


def detect_offball_runs(
    frames: List[TrackedWorldFrame],
    events: List[RichMatchEvent],
    home_attacks_right: bool = True,
    cuts=(),
) -> List[OffBallRun]:
    """Observed high-speed movement while a teammate has a supported control candidate."""
    from .possession import candidate
    from math import hypot
    from bisect import bisect_right
    runs=[]
    active={}
    cuts=set(cuts)
    breaks=sorted(cuts|{f.frame_idx for f in frames if not f.is_live})
    passes=defaultdict(list)
    for event in events:
        if event.category in ('PASS','KEY_PASS','LINE_BREAKING_PASS') and event.end_xy is not None:
            passes[event.team,bisect_right(breaks,event.frame_idx)].append(event)

    def finish(tid):
        seq=active.pop(tid)
        first,p0,start_ball,start_line=seq[0]
        last,p1,end_ball,end_line=seq[-1]
        dur=last.timestamp_s-first.timestamp_s
        distance=hypot(p1.x_m-p0.x_m,p1.y_m-p0.y_m)
        if dur<.70 or len(seq)<4 or distance<4.5:return
        sign=1 if (p0.team=='HOME')==home_attacks_right else -1
        advance=sign*(p1.x_m-p0.x_m)
        wide=abs(end_ball[1]-34)>=18
        box=abs(p1.x_m-(105 if sign>0 else 0))<=19 and abs(p1.y_m-34)<=18
        crossed=(start_line is not None and end_line is not None
                 and sign*(p0.x_m-start_line)<0 and sign*(p1.x_m-end_line)>0)
        passed_carrier=(advance>=3.5 and sign*(p0.x_m-start_ball[0])<0 and sign*(p1.x_m-end_ball[0])>0
                        and (p1.y_m-34)*(end_ball[1]-34)>0 and abs(p1.y_m-end_ball[1])<=18
                        and len({candidate(f).track_id for f,_,_,_ in seq})==1)
        if advance>=4.5 and crossed:kind='RUN_IN_BEHIND'
        elif passed_carrier and abs(p1.y_m-34)>abs(end_ball[1]-34)+4 and abs(p1.y_m-34)>=20:
            kind='OVERLAP'
        elif passed_carrier and abs(p1.y_m-34)<abs(end_ball[1]-34)-4 and wide:
            kind='UNDERLAP'
        elif advance<=-3:kind='COMING_SHORT'
        else:kind='SUPPORT_RUN'
        targeted=any(ev.track_id!=tid and first.timestamp_s<=ev.timestamp_s<=last.timestamp_s+1.2
                     and hypot(ev.end_xy[0]-p1.x_m,ev.end_xy[1]-p1.y_m)<=7.5
                     for ev in passes[p0.team,bisect_right(breaks,first.frame_idx)])
        if kind=='SUPPORT_RUN' and box and wide and targeted:kind='CROSS_RECEIVER'
        name=p1.username if p1.username and all(p.username==p1.username for _,p,_,_ in seq) else f'{p1.team}_{tid}'
        runs.append(OffBallRun(timestamp_s=round(first.timestamp_s,2),duration_s=round(dur,2),
            team=p0.team,player_username=name,track_id=tid,run_type=kind,start_xy=(p0.x_m,p0.y_m),
            end_xy=(p1.x_m,p1.y_m),peak_speed_ms=round(max(p.speed_m_s for _,p,_,_ in seq),2),
            distance_m=round(distance,1),targeted=targeted))

    for fr in frames:
        if fr.frame_idx in cuts:
            for tid in list(active):finish(tid)
        carrier=candidate(fr)
        seen=set()
        if carrier is not None:
            own,rivals=(fr.home_players,fr.away_players) if carrier.team=='HOME' else (fr.away_players,fr.home_players)
            bx,by=fr.ball.x_m,fr.ball.y_m
            att_r=(carrier.team=='HOME')==home_attacks_right
            backs=[p.x_m for p in rivals if not p.is_gk and p.source!='rts_imputed']
            line=(max(backs) if att_r else min(backs)) if len(backs)>=8 else None
            counts=Counter(p.track_id for p in own)
            for p in own:
                tid=p.track_id
                if (counts[tid]!=1 or p.is_gk or tid==carrier.track_id or p.source=='rts_imputed'
                        or p.speed_m_s<5.2 or hypot(p.x_m-bx,p.y_m-by)<5):continue
                if tid in active:
                    prev,q,_,_=active[tid][-1]
                    dt=fr.timestamp_s-prev.timestamp_s
                    if not 0<dt<=.36 or p.team!=q.team or hypot(p.x_m-q.x_m,p.y_m-q.y_m)>1+12*dt:
                        finish(tid)
                active.setdefault(tid,[]).append((fr,p,(bx,by),line))
                seen.add(tid)
        for tid in list(active):
            if tid not in seen:finish(tid)
    for tid in list(active):finish(tid)
    runs.sort(key=lambda r: r.timestamp_s)
    return runs


# ==================== 4. PRESSING 2.0, BLOCK GEOMETRY & PASSING NETWORK ====================

def compute_team_tactical_metrics(
    frames: List[TrackedWorldFrame],
    events: List[RichMatchEvent],
    offball_runs: List[OffBallRun],
    home_attacks_right: bool = True,
) -> Dict:
    """Compute Wyscout/SkillCorner-grade match KPIs: PPDA, Field Tilt, Packing, xG, xT, VAEP, Block Geometry & Pass Network."""
    rest_floors = []
    staggers = []
    hull_areas = []
    home_f3_frames = 0
    away_f3_frames = 0

    for fr in frames:
        if not fr.is_live or fr.ball is None:
            continue
        bx = fr.ball.x_m
        # Field tilt: live frames with ball in attacking final third
        if home_attacks_right:
            if bx >= 70.0:
                home_f3_frames += 1
            elif bx <= 35.0:
                away_f3_frames += 1
        else:
            if bx <= 35.0:
                home_f3_frames += 1
            elif bx >= 70.0:
                away_f3_frames += 1

        # Rest-Defence Floor & Back-3 Stagger for Home team
        outfield_h = [p for p in fr.home_players if not p.is_gk]
        if len(outfield_h) >= 3:
            if home_attacks_right:
                behind = sum(1 for p in outfield_h if p.x_m < bx - 3.0)
                back3 = sorted(outfield_h, key=lambda p: p.x_m)[:3]
            else:
                behind = sum(1 for p in outfield_h if p.x_m > bx + 3.0)
                back3 = sorted(outfield_h, key=lambda p: p.x_m, reverse=True)[:3]
            rest_floors.append(behind)
            staggers.append(float(max(p.x_m for p in back3) - min(p.x_m for p in back3)))

        if len(outfield_h) >= 4:
            pts = np.array([(p.x_m, p.y_m) for p in outfield_h], dtype=np.float64)
            try:
                hull_areas.append(float(ConvexHull(pts).volume))  # 2D volume = area in m²!
            except Exception:
                pass

    # PPDA (Opponent passes in their defensive 60% / Home defensive actions in opponent 60%)
    def calc_ppda(pressing_team: str) -> float:
        opp_team = "AWAY" if pressing_team == "HOME" else "HOME"
        opp_att_r = (opp_team == "HOME") == home_attacks_right
        opp_passes = sum(
            1
            for e in events
            if e.team == opp_team
            and e.category in ("PASS", "KEY_PASS", "LINE_BREAKING_PASS")
            and ((e.start_xy[0] <= 63.0) if opp_att_r else (e.start_xy[0] >= 42.0))
        )
        def_actions = sum(
            1
            for e in events
            if e.team == pressing_team
            and e.category == "DEFENSIVE"
            and ((e.start_xy[0] <= 63.0) if opp_att_r else (e.start_xy[0] >= 42.0))
        )
        return round(opp_passes / max(def_actions, 1), 1)

    home_xg = round(sum(e.xg for e in events if e.team == "HOME"), 2)
    away_xg = round(sum(e.xg for e in events if e.team == "AWAY"), 2)
    home_xt = round(sum(max(0.0, e.xt_delta) for e in events if e.team == "HOME"), 2)
    away_xt = round(sum(max(0.0, e.xt_delta) for e in events if e.team == "AWAY"), 2)
    home_vaep = round(sum(e.vaep_delta for e in events if e.team == "HOME"), 2)
    away_vaep = round(sum(e.vaep_delta for e in events if e.team == "AWAY"), 2)
    home_pack = sum(e.defenders_bypassed for e in events if e.team == "HOME" and e.outcome == "COMPLETE")
    away_pack = sum(e.defenders_bypassed for e in events if e.team == "AWAY" and e.outcome == "COMPLETE")
    home_lbp = sum(1 for e in events if e.team == "HOME" and e.category in ("LINE_BREAKING_PASS", "KEY_PASS") and e.defenders_bypassed >= 2)
    away_lbp = sum(1 for e in events if e.team == "AWAY" and e.category in ("LINE_BREAKING_PASS", "KEY_PASS") and e.defenders_bypassed >= 2)

    tot_f3 = max(1, home_f3_frames + away_f3_frames)
    field_tilt_home = round(home_f3_frames / tot_f3 * 100.0, 1)

    # Passing Network Graph (Home team mean player positions + completed pass links)
    p_pos_acc: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
    p_touches: Counter = Counter()
    for fr in frames:
        if not fr.is_live:
            continue
        for p in fr.home_players:
            u = p.username or f"HOME_{p.track_id}"
            p_pos_acc[u].append((p.x_m, p.y_m))
    edge_acc: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for i, e in enumerate(events):
        if e.team == "HOME":
            p_touches[e.player_username] += 1
        if e.team == "HOME" and e.outcome == "COMPLETE" and e.category in ("PASS", "KEY_PASS", "LINE_BREAKING_PASS"):
            if e.receiver_username and e.receiver_username != e.player_username:
                edge_acc[(e.player_username, e.receiver_username)].append(e.xt_delta)

    pass_net_nodes = [
        {
            "username": u,
            "x_m": round(float(np.mean([p[0] for p in pts])), 1),
            "y_m": round(float(np.mean([p[1] for p in pts])), 1),
            "touches": int(p_touches.get(u, 0)),
        }
        for u, pts in p_pos_acc.items()
        if len(pts) >= 5
    ]
    pass_net_edges = [
        {
            "from": u1,
            "to": u2,
            "count": len(xts),
            "xt": round(float(sum(xts)), 3),
        }
        for (u1, u2), xts in edge_acc.items()
        if len(xts) >= 1
    ]

    return {
        "home_xg": home_xg,
        "away_xg": away_xg,
        "home_xt": home_xt,
        "away_xt": away_xt,
        "home_vaep": home_vaep,
        "away_vaep": away_vaep,
        "home_packing": home_pack,
        "away_packing": away_pack,
        "home_line_breaking_passes": home_lbp,
        "away_line_breaking_passes": away_lbp,
        "home_ppda": calc_ppda("HOME"),
        "away_ppda": calc_ppda("AWAY"),
        "field_tilt_home_pct": field_tilt_home,
        "avg_rest_floor": round(float(np.mean(rest_floors)), 2) if rest_floors else 3.0,
        "avg_back3_stagger_m": round(float(np.mean(staggers)), 2) if staggers else 0.0,
        "avg_compactness_m2": round(float(np.mean(hull_areas)), 0) if hull_areas else 0.0,
        "offball_runs_home": sum(1 for r in offball_runs if r.team == "HOME"),
        "offball_runs_away": sum(1 for r in offball_runs if r.team == "AWAY"),
        "offball_target_rate_pct": round(
            100.0 * sum(1 for r in offball_runs if r.team == "HOME" and r.targeted) / max(1, sum(1 for r in offball_runs if r.team == "HOME")),
            1,
        ),
        "playstyle_triggers": dict(Counter(e.playstyle_plus for e in events if e.playstyle_plus != "NONE")),
        "passing_network": {"nodes": pass_net_nodes, "edges": pass_net_edges},
    }


# ==================== 5. DEEPMIND TACTICAI-STYLE EQUIVARIANT MOTIF MINER ====================

def _zone_label(x_m: float, y_m: float, att_r: bool) -> str:
    ax = x_m if att_r else (PITCH_LENGTH_M - x_m)
    third = "Build-Up" if ax < 35.0 else ("Midfield" if ax < 70.0 else "Final Third")
    lane = "Left Wing" if y_m < 17.0 else ("Left Half-Space" if y_m < 29.0 else ("Central" if y_m <= 39.0 else ("Right Half-Space" if y_m <= 51.0 else "Right Wing")))
    return f"{third} {lane}"


def mine_tactical_motifs(
    frames: List[TrackedWorldFrame],
    events: List[RichMatchEvent],
    home_attacks_right: bool = True,
) -> List[Dict]:
    """DeepMind TacticAI-inspired reflection-equivariant possession-graph clustering to uncover repeating patterns!"""
    if len(events) < 3:
        return []

    # Group contiguous same-team events into possession chains
    chains: List[List[RichMatchEvent]] = []
    cur: List[RichMatchEvent] = []
    for ev in events:
        if ev.category == "SAVE":
            continue
        if not cur or (cur[-1].team == ev.team and (ev.timestamp_s - cur[-1].timestamp_s) <= 8.0):
            cur.append(ev)
        else:
            if len(cur) >= 2 or cur[0].category in ("GOAL", "SHOT", "KEY_PASS"):
                chains.append(cur)
            cur = [ev]
    if cur and (len(cur) >= 2 or cur[0].category in ("GOAL", "SHOT", "KEY_PASS")):
        chains.append(cur)

    if not chains:
        return []

    # Build reflection-equivariant 10-d spatio-temporal pitch-graph embedding per possession chain
    vecs = []
    for ch in chains:
        att_r = (ch[0].team == "HOME") == home_attacks_right
        sx = ch[0].start_xy[0] if att_r else (PITCH_LENGTH_M - ch[0].start_xy[0])
        ex = ch[-1].end_xy[0] if att_r else (PITCH_LENGTH_M - ch[-1].end_xy[0])
        sy_abs = abs(ch[0].start_xy[1] - 34.0) / 34.0  # Left/right mirror equivariant!
        ey_abs = abs(ch[-1].end_xy[1] - 34.0) / 34.0
        switch_y = abs(ch[-1].end_xy[1] - ch[0].start_xy[1]) / 68.0
        has_shot = 1.0 if any(e.category in ("SHOT", "GOAL") for e in ch) else 0.0
        has_prec = 1.0 if any(e.precision_indicator != "NONE" for e in ch) else 0.0
        pack_tot = min(1.0, sum(e.defenders_bypassed for e in ch) / 6.0)
        mean_spd = min(1.0, float(np.mean([e.ball_speed_ms for e in ch])) / 28.0)
        under_p = float(np.mean([1.0 if e.under_pressure else 0.0 for e in ch]))
        vecs.append([sx / 105.0, ex / 105.0, sy_abs, ey_abs, switch_y, has_shot, has_prec, pack_tot, mean_spd, under_p])

    X = np.array(vecs, dtype=np.float64)
    n_clusters = min(4, max(1, len(chains) // 2))
    if len(chains) >= 3 and n_clusters >= 2:
        labels = AgglomerativeClustering(n_clusters=n_clusters).fit_predict(X)
    else:
        labels = np.zeros(len(chains), dtype=int)

    motifs = []
    for cid, side in sorted(set((int(lb),chains[i][0].team) for i,lb in enumerate(labels))):
        idxs = [i for i, lb in enumerate(labels) if lb == cid and chains[i][0].team == side]
        if len(idxs) < 2:
            continue
        c_chains = [chains[i] for i in idxs]
        dom_team = Counter(c[0].team for c in c_chains).most_common(1)[0][0]
        att_r = (dom_team == "HOME") == home_attacks_right
        start_zone = Counter(_zone_label(c[0].start_xy[0], c[0].start_xy[1], att_r) for c in c_chains).most_common(1)[0][0]
        end_zone = Counter(_zone_label(c[-1].end_xy[0], c[-1].end_xy[1], att_r) for c in c_chains).most_common(1)[0][0]
        tot_xg = round(sum(sum(e.xg for e in c) for c in c_chains), 2)
        tot_vaep = round(sum(sum(e.vaep_delta for e in c) for c in c_chains), 2)
        prec_cnt = sum(1 for c in c_chains if any(e.precision_indicator != "NONE" for e in c))
        has_goal = any(any(e.category == "GOAL" for e in c) for c in c_chains)

        if has_goal or tot_xg >= 0.25:
            tag = "CHANCE_PATTERN"
        elif "Build-Up" in start_zone:
            tag = "BUILD_UP_EXIT"
        else:
            tag = "PROGRESSION_MOTIF"

        title = f"{dom_team} {tag.replace('_', ' ').title()}: {start_zone} -> {end_zone}"
        detail = (
            f"{len(c_chains)} sequences · xG {tot_xg:.2f} · VAEP {tot_vaep:+.2f}"
            + (f" · {prec_cnt} Precision" if prec_cnt > 0 else "")
        )
        motifs.append(
            {
                "motif_id": len(motifs)+1,
                "team": dom_team,
                "kind": tag,
                "title": title,
                "detail": detail,
                "count": len(c_chains),
                "xg": tot_xg,
                "vaep": tot_vaep,
                "timestamps_s": [round(c[0].timestamp_s, 1) for c in c_chains[:6]],
            }
        )

    motifs.sort(key=lambda m: (m["xg"], m["count"]), reverse=True)
    return motifs


# ==================== 6. PER-PLAYER VOD TELEMETRY AGGREGATOR (FEEDS SQLITE & SCOUTING!) ====================

def aggregate_player_vod_telemetry(
    frames: List[TrackedWorldFrame],
    events: List[RichMatchEvent],
    offball_runs: List[OffBallRun],
) -> Dict[str, Dict]:
    """Aggregate per-player 21x14 heatmaps, VAEP, xT, xG, Line-Breaking Passes, Press Resistance & PlayStyle+ triggers."""
    players: Dict[str, Dict] = {}

    def ensure_p(u: str, team: str) -> Dict:
        if u not in players:
            players[u] = {
                "username": u,
                "team": team,
                "frames_seen": 0,
                "avg_speed_ms": 0.0,
                "speed_sum": 0.0,
                "heatmap_21x14": np.zeros((14, 21), dtype=np.float64),
                "passes": 0,
                "passes_completed": 0,
                "unknown_pass_outcomes": 0,
                "passes_under_press": 0,
                "passes_under_press_ok": 0,
                "line_breaking_passes": 0,
                "key_passes": 0,
                "defenders_bypassed": 0,
                "shots": 0,
                "goals": 0,
                "saves": 0,
                "interceptions": 0,
                "clearances": 0,
                "xg": 0.0,
                "xt": 0.0,
                "vaep": 0.0,
                "offball_runs": 0,
                "playstyle_triggers": Counter(),
            }
        return players[u]

    for fr in frames:
        if not fr.is_live:
            continue
        observed=[p for p in fr.home_players+fr.away_players if p.source!='rts_imputed']
        counts=Counter(p.track_id for p in observed)
        for p in observed:
            if counts[p.track_id]!=1:continue
            u = p.username or f"{p.team}_{p.track_id}"
            rec = ensure_p(u, p.team)
            rec["frames_seen"] += 1
            rec["speed_sum"] += p.speed_m_s
            gx = int(np.clip(p.x_m / PITCH_LENGTH_M * 21.0, 0, 20))
            gy = int(np.clip(p.y_m / PITCH_WIDTH_M * 14.0, 0, 13))
            rec["heatmap_21x14"][gy, gx] += 1.0

    for ev in events:
        rec = ensure_p(ev.player_username, ev.team)
        rec["xg"] += ev.xg
        rec["xt"] += ev.xt_delta
        rec["vaep"] += ev.vaep_delta
        rec["defenders_bypassed"] += ev.defenders_bypassed
        if ev.playstyle_plus != "NONE":
            rec["playstyle_triggers"][ev.playstyle_plus] += 1
        if ev.category in ("PASS", "KEY_PASS", "LINE_BREAKING_PASS"):
            rec["passes"] += 1
            if ev.outcome == "COMPLETE":
                rec["passes_completed"] += 1
            if ev.outcome == "UNKNOWN":
                rec["unknown_pass_outcomes"] += 1
            if ev.under_pressure and ev.outcome != "UNKNOWN":
                rec["passes_under_press"] += 1
                if ev.outcome == "COMPLETE":
                    rec["passes_under_press_ok"] += 1
            if ev.defenders_bypassed >= 2 and ev.outcome == "COMPLETE":
                rec["line_breaking_passes"] += 1
            if ev.category == "KEY_PASS":
                rec["key_passes"] += 1
        elif ev.category == "SHOT":
            rec["shots"] += 1
        elif ev.category == "GOAL":
            rec["shots"] += 1
            rec["goals"] += 1
        elif ev.category == "SAVE":
            rec["saves"] += 1
        elif ev.category == "DEFENSIVE":
            if ev.action == "INTERCEPTION":
                rec["interceptions"] += 1
            else:
                rec["clearances"] += 1

    for r in offball_runs:
        rec = ensure_p(r.player_username, r.team)
        rec["offball_runs"] += 1

    # Finalize clean JSON-serializable records
    out = {}
    for u, rec in players.items():
        fs = max(1, rec["frames_seen"])
        pr_pct = (
            round(100.0 * rec["passes_under_press_ok"] / rec["passes_under_press"], 1)
            if rec["passes_under_press"] > 0
            else None
        )
        out[u] = {
            "username": u,
            "team": rec["team"],
            "frames_seen": rec["frames_seen"],
            "avg_speed_ms": round(rec["speed_sum"] / fs, 2),
            "passes": rec["passes"],
            "passes_completed": rec["passes_completed"],
            "unknown_pass_outcomes": rec["unknown_pass_outcomes"],
            "pass_acc_pct": (round(100.0 * rec["passes_completed"] / (rec["passes"]-rec["unknown_pass_outcomes"]),1)
                             if rec["passes"]>rec["unknown_pass_outcomes"] else None),
            "press_resistance_pct": pr_pct,
            "line_breaking_passes": rec["line_breaking_passes"],
            "key_passes": rec["key_passes"],
            "defenders_bypassed": rec["defenders_bypassed"],
            "shots": rec["shots"],
            "goals": rec["goals"],
            "saves": rec["saves"],
            "interceptions": rec["interceptions"],
            "clearances": rec["clearances"],
            "xg": round(rec["xg"], 3),
            "xt": round(rec["xt"], 3),
            "vaep": round(rec["vaep"], 3),
            "offball_runs": rec["offball_runs"],
            "playstyle_triggers": dict(rec["playstyle_triggers"]),
            "heatmap_21x14": np.round(rec["heatmap_21x14"], 1).tolist(),
        }
    return out
