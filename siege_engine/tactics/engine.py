"""Unified 5-layer FC 27 11v11 tactical engine orchestration & SQLite persistence."""
from __future__ import annotations

from collections import defaultdict
import json
import numpy as np

from siege_engine.scouting.attribution import directions
from siege_engine.scouting.intervals import compute_valid_intervals
from siege_engine.store import canonical
from .shape import analyze_team_shape, infer_ball_possession_side
from .offball import analyze_offball_players
from .tempo_press import analyze_tempo_and_press
from .gk_setpiece_fatigue import analyze_gk_and_set_pieces
from .dossiers import build_opponent_brief, derive_player_playstyle_tags


def analyze_match_tactics(
    track,
    *,
    events: list | None = None,
    slot_to_uid: dict[int, int] | None = None,
    slot_to_role: dict[int, str] | None = None,
    slot_to_label: dict[int, str] | None = None,
    teams: tuple[str, str] = ("Home", "Away"),
    orientation: int = 0,
    clocks: dict[int, int] | None = None,
    valid_mask: np.ndarray | None = None,
) -> dict:
    """Run all 5 tactical layers symmetrically for both teams and all 22 slots (<1.5s CPU)."""
    events = events or []
    slot_to_uid = slot_to_uid or {}
    slot_to_role = slot_to_role or {}
    slot_to_label = slot_to_label or {}

    if valid_mask is None:
        valid_mask, _ = compute_valid_intervals(track)
    direction = directions(track)
    poss_side = infer_ball_possession_side(track, valid_mask)
    offball = analyze_offball_players(track, direction, valid_mask, poss_side, events)

    team_results = []
    player_results = []

    for side in (0, 1):
        club_idx = side ^ (orientation if orientation in (0, 1) else 0)
        club_name = teams[club_idx] if club_idx < len(teams) else f"Side {side}"
        shape = analyze_team_shape(track, side, direction, valid_mask, poss_side, clocks)
        tempo_press, player_tempo = analyze_tempo_and_press(
            track, side, direction, valid_mask, events, slot_to_label
        )
        gk_metrics, set_pieces, stamina_map = analyze_gk_and_set_pieces(
            track, side, direction, valid_mask, clocks
        )

        team_results.append({
            "side": side,
            "club_name": club_name,
            "observed_mins": shape.observed_mins,
            "ip_shape": shape.ip_shape,
            "oop_shape": shape.oop_shape,
            "morph_532_pct": shape.morph_532_pct,
            "line_height_m": shape.line_height_m,
            "compact_v_m": shape.compact_v_m,
            "compact_h_m": shape.compact_h_m,
            "rest_def_avg": shape.rest_def_avg,
            "rest_def_under4_pct": shape.rest_def_under4_pct,
            "ppda": tempo_press.ppda,
            "press_trigger_rate": tempo_press.press_trigger_rate,
            "short_gk_loss_pct": tempo_press.short_gk_loss_pct,
            "field_tilt": shape.field_tilt,
            "tempo_s": tempo_press.tempo_s,
            "lateral_disp_shot_pct": tempo_press.lateral_disp_shot_pct,
            "set_pieces": set_pieces,
            "pass_network": tempo_press.pass_network,
            "game_state_splits": shape.period_splits,
            "motifs": tempo_press.motifs,
        })

        for slot in range(side * 11, (side + 1) * 11):
            uid = slot_to_uid.get(slot, 0)
            role = slot_to_role.get(slot, "GK" if slot == gk_metrics.slot else "CM")
            ob = offball.get(slot)
            tp = player_tempo.get(slot)
            st = stamina_map.get(slot)
            gk_dict = {}
            if slot == gk_metrics.slot:
                gk_dict = {
                    "mean_depth_m": gk_metrics.mean_depth_m,
                    "sweep_depth_m": gk_metrics.sweep_depth_m,
                    "bisector_error_m": gk_metrics.bisector_error_m,
                    "corner_stance_m": gk_metrics.corner_stance_m,
                }
            is_gk = (role.upper() == "GK") or (slot == gk_metrics.slot)
            is_fwd = role.upper() in ("ST", "FW", "CF", "CAM", "W", "WM")
            is_mid_def = role.upper() in ("CDM", "CM", "CB", "FB", "WB", "CAM")
            is_wide = role.upper() in ("WM", "LM", "RM", "WB", "FB", "W")
            row_metrics = {
                "observed_mins": ob.observed_mins if ob else shape.observed_mins,
                "dwell_mean_s": tp.dwell_mean_s if tp else None,
                "one_touch_pct": tp.one_touch_pct if tp else None,
                "decision_val": ob.decision_val if ob else None,
                "exec_val": None,
                "obv_offball": None if is_gk else (ob.obv_offball if ob else None),
                "pinning_score": (ob.pinning_score if ob and is_fwd else None),
                "lane_screen_score": (ob.lane_screen_score if ob and is_mid_def else None),
                "width_score": (ob.width_score if ob and is_wide else None),
                "stamina_drop_70": None if is_gk else (st.stamina_drop_70 if st else None),
            }
            tags, pros, cons, qs = derive_player_playstyle_tags(role, row_metrics)
            player_results.append({
                "slot": slot,
                "vpg_user_id": uid,
                "side": side,
                "role_code": role,
                **row_metrics,
                "gk_metrics": gk_dict,
                "ps_activations": {},
                "playstyle_tags": tags,
                "pros": pros,
                "cons": cons,
                "trial_questions": qs,
            })

    return {"teams": team_results, "players": player_results}


def persist_match_tactics(conn, match_id: int, revision_sha: str, result: dict) -> tuple[int, int]:
    """Write symmetric team & player tactical intelligence into v4 SQLite tables."""
    t_rows = []
    for t in result.get("teams", ()):
        t_rows.append((
            int(match_id),
            revision_sha,
            int(t["side"]),
            str(t["club_name"]),
            float(t["observed_mins"]),
            str(t["ip_shape"]),
            str(t["oop_shape"]),
            t["morph_532_pct"],
            t["line_height_m"],
            t["compact_v_m"],
            t["compact_h_m"],
            t["rest_def_avg"],
            t["rest_def_under4_pct"],
            t["ppda"],
            t["press_trigger_rate"],
            t["short_gk_loss_pct"],
            t["field_tilt"],
            t["tempo_s"],
            t["lateral_disp_shot_pct"],
            canonical(t["set_pieces"]),
            canonical(t["pass_network"]),
            canonical(t["game_state_splits"]),
            canonical(t["motifs"]),
        ))
    conn.executemany(
        """INSERT INTO team_match_tactics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(match_id,revision_sha,side) DO UPDATE SET
             club_name=excluded.club_name, observed_mins=excluded.observed_mins,
             ip_shape=excluded.ip_shape, oop_shape=excluded.oop_shape,
             morph_532_pct=excluded.morph_532_pct, line_height_m=excluded.line_height_m,
             compact_v_m=excluded.compact_v_m, compact_h_m=excluded.compact_h_m,
             rest_def_avg=excluded.rest_def_avg, rest_def_under4_pct=excluded.rest_def_under4_pct,
             ppda=excluded.ppda, press_trigger_rate=excluded.press_trigger_rate,
             short_gk_loss_pct=excluded.short_gk_loss_pct, field_tilt=excluded.field_tilt,
             tempo_s=excluded.tempo_s, lateral_disp_shot_pct=excluded.lateral_disp_shot_pct,
             set_piece_json=excluded.set_piece_json, pass_network_json=excluded.pass_network_json,
             game_state_splits_json=excluded.game_state_splits_json, motifs_json=excluded.motifs_json""",
        t_rows,
    )

    p_rows = []
    for p in result.get("players", ()):
        uid = int(p.get("vpg_user_id") or 0)
        if uid <= 0:
            continue
        p_rows.append((
            int(match_id),
            revision_sha,
            uid,
            str(p["role_code"]),
            float(p["observed_mins"]),
            p["dwell_mean_s"],
            p["one_touch_pct"],
            p["decision_val"],
            p["exec_val"],
            p["obv_offball"],
            p["pinning_score"],
            p["lane_screen_score"],
            p["width_score"],
            p["stamina_drop_70"],
            canonical(p["gk_metrics"]),
            canonical(p["ps_activations"]),
            0,
        ))
    if p_rows:
        conn.executemany(
            """INSERT INTO player_tactical_match VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(match_id,revision_sha,vpg_user_id) DO UPDATE SET
                 role_code=excluded.role_code, observed_mins=excluded.observed_mins,
                 dwell_mean_s=excluded.dwell_mean_s, one_touch_pct=excluded.one_touch_pct,
                 decision_val=excluded.decision_val, exec_val=excluded.exec_val,
                 obv_offball=excluded.obv_offball, pinning_score=excluded.pinning_score,
                 lane_screen_score=excluded.lane_screen_score, width_score=excluded.width_score,
                 stamina_drop_70=excluded.stamina_drop_70, gk_metrics_json=excluded.gk_metrics_json,
                 ps_activations_json=excluded.ps_activations_json""",
            p_rows,
        )
    return len(t_rows), len(p_rows)


def rebuild_club_profiles(conn, *, revision: int = 1) -> int:
    """Aggregate active `team_match_tactics` rows into `club_tactical_profiles` with opponent briefs."""
    rows = conn.execute(
        """SELECT t.club_name, r.season, r.league_slug, t.ip_shape, t.oop_shape,
                  t.morph_532_pct, t.line_height_m, t.compact_v_m, t.compact_h_m,
                  t.rest_def_avg, t.rest_def_under4_pct, t.ppda, t.press_trigger_rate,
                  t.short_gk_loss_pct, t.field_tilt, t.tempo_s, t.lateral_disp_shot_pct,
                  t.motifs_json
           FROM team_match_tactics t
           JOIN video_active a USING(match_id, revision_sha)
           JOIN match_video_runs r USING(match_id, revision_sha)
           WHERE t.club_name <> ''"""
    ).fetchall()

    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        club, season, league = row[0], row[1], row[2]
        rec = {
            "ip_shape": row[3], "oop_shape": row[4], "morph_532_pct": row[5],
            "line_height_m": row[6], "compact_v_m": row[7], "compact_h_m": row[8],
            "rest_def_avg": row[9], "rest_def_under4_pct": row[10], "ppda": row[11],
            "press_trigger_rate": row[12], "short_gk_loss_pct": row[13],
            "field_tilt": row[14], "tempo_s": row[15], "lateral_disp_shot_pct": row[16],
            "motifs": json.loads(row[17] or "[]"),
        }
        grouped[(club, season, league)].append(rec)
        grouped[(club, season, "")].append(rec)

    upserts = []
    for (club, season, league), mrows in grouped.items():
        brief = build_opponent_brief(club, mrows)
        upserts.append((
            club,
            season,
            league,
            len(mrows),
            None,
            canonical(brief.get("metrics", {})),
            canonical(brief.get("motifs", [])),
            canonical(brief),
            int(revision),
        ))

    if upserts:
        conn.executemany(
            """INSERT INTO club_tactical_profiles VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(club_name,season,league_slug) DO UPDATE SET
                 matches_observed=excluded.matches_observed,
                 core_continuity_pct=excluded.core_continuity_pct,
                 summary_json=excluded.summary_json,
                 motifs_json=excluded.motifs_json,
                 opponent_brief_json=excluded.opponent_brief_json,
                 updated_revision=excluded.updated_revision""",
            upserts,
        )
    return len(upserts)
