"""End-to-end automated verification suite for Siege Engine v5 accuracy upgrades."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
import numpy as np


class TestV5Accuracy(unittest.TestCase):
    def test_daemon_context_import_present(self):
        from siege_engine import daemon
        self.assertTrue(callable(getattr(daemon, "context", None)))

    def test_orientation_5way_consensus_and_swatches(self):
        from siege_engine.scouting.orientation import resolve_orientation_5way, swatch_orientation

        # LAB swatch matching: Home=Red (0,0,220 BGR), Away=Blue (220,0,0 BGR)
        swatches = (np.array([0, 0, 220], np.uint8), np.array([220, 0, 0], np.uint8))
        radar_direct = (np.array([10, 10, 210], np.uint8), np.array([210, 10, 10], np.uint8))
        radar_swap = (np.array([210, 10, 10], np.uint8), np.array([10, 10, 210], np.uint8))
        self.assertEqual(swatch_orientation(swatches, radar_direct)[0], 0)
        self.assertEqual(swatch_orientation(swatches, radar_swap)[0], 1)

        # Pure goal-direction proof (>=2 goals, zero opposing)
        dec = resolve_orientation_5way(votes=[0, 0], conflicts=0, present_teams=0, score_sides=[2, 0])
        self.assertEqual(dec.winner, 0)
        self.assertEqual(dec.basis, "goal_direction_proof")

        # Multi-source consensus: 1 OCR vote + Swatch match
        dec2 = resolve_orientation_5way(
            votes=[1, 0], conflicts=0, present_teams=1, score_sides=[0, 0], swatch_vote=0
        )
        self.assertEqual(dec2.winner, 0)
        self.assertIn("swatch", dec2.basis)

        # Conflict abstains
        dec3 = resolve_orientation_5way(
            votes=[1, 0], conflicts=0, present_teams=1, score_sides=[0, 0], swatch_vote=1
        )
        self.assertIsNone(dec3.winner)

    def test_scoreboard_goal_oracle(self):
        from siege_engine.scouting.goal_oracle import detect_scoreboard_goals

        T = 120
        xy = np.full((T, 23, 2), np.nan, dtype=np.float32)
        live = np.ones(T, dtype=bool)
        # Home attacker (slot 9) at (90, 34), assister (slot 8) at (78, 30), Away GK (slot 11) at (103, 36)
        xy[:, 8, :] = [78.0, 30.0]
        xy[:, 9, :] = [90.0, 34.0]
        xy[:, 11, :] = [103.0, 36.0]
        # Ball travels from assister (t=40) to shooter (t=50) to goal (t=56)
        for t in range(40, 50):
            alpha = (t - 40) / 10.0
            xy[t, 22, :] = [78.0 + 12.0 * alpha, 30.0 + 4.0 * alpha]
        for t in range(50, 57):
            alpha = (t - 50) / 6.0
            xy[t, 22, :] = [90.0 + 15.0 * alpha, 34.0]
        live[57:75] = False  # celebration cut

        track = SimpleNamespace(
            xy=xy,
            live=live,
            meta={"board": {"changes": [{"team": "HOME", "timestamp_s": 11.0, "score": "1-0"}]}},
        )
        goals = detect_scoreboard_goals(track, orientation=0, existing_events=[])
        self.assertEqual(len(goals), 1)
        self.assertEqual(goals[0]["side"], 0)
        self.assertEqual(goals[0]["shooter_slot"], 9)
        self.assertEqual(goals[0]["assist_slot"], 8)
        self.assertGreater(goals[0]["data"]["xg"], 0.08)

        # Does not duplicate if already present within +-10s
        dup = detect_scoreboard_goals(
            track, orientation=0, existing_events=[SimpleNamespace(kind="shot", outcome="success", start=52)]
        )
        self.assertEqual(len(dup), 0)

    def test_corner_hud_lexicon_matching(self):
        from siege_engine.vision.corner_hud import match_lexicon

        lex = {
            855527: ["itznien", "NienPSN", "Kante 99"],
            1001: ["ShadowStriker"],
            1002: ["ShadowKeeper"],
        }
        self.assertEqual(match_lexicon("KANTE 99", lex)[0], 855527)
        self.assertEqual(match_lexicon("znien", lex)[0], 855527)
        self.assertIsNone(match_lexicon("Shadow", lex)[0])  # ambiguous

    def test_global_11v11_identity_solver_and_stat_sudoku(self):
        from siege_engine.scouting.global_identity import solve_team_global_identity

        roster = [
            {"uid": 1, "role": "GK", "goals": 0, "passes": 12},
            {"uid": 2, "role": "CB", "goals": 0, "passes": 30},
            {"uid": 3, "role": "CDM", "goals": 0, "passes": 45},
            {"uid": 4, "role": "ST", "goals": 2, "passes": 14},
        ]
        centroids = {
            0: (0.04, 0.50),  # GK
            1: (0.24, 0.48),  # CB
            2: (0.43, 0.50),  # CDM
            3: (0.81, 0.50),  # ST
        }
        bindings = solve_team_global_identity(
            slots=[0, 1, 2, 3],
            slot_centroids=centroids,
            roster=roster,
            lobby_locks={2: (3, "partial_unique")},
            hud_votes={(1, 2): 2.0},
            slot_stats={3: {"goals": 2, "passes": 13}},
            min_margin=1.4,
        )
        self.assertEqual(bindings[0].vpg_user_id, 1)
        self.assertEqual(bindings[1].vpg_user_id, 2)
        self.assertEqual(bindings[2].vpg_user_id, 3)
        self.assertEqual(bindings[3].vpg_user_id, 4)

    def test_burst_handoff_pass_and_shot_recovery(self):
        from siege_engine.scouting.reconcile_events import flag_impulse_windows, recover_missed_passes_and_shots

        T = 80
        xy = np.full((T, 23, 2), np.nan, dtype=np.float32)
        live = np.ones(T, dtype=bool)
        # Two teammates: slot 2 at (60, 34), slot 9 at (84, 34), plus opponent at (50, 50)
        xy[:, 2, :] = [60.0, 34.0]
        xy[:, 9, :] = [84.0, 34.0]
        xy[:, 12, :] = [50.0, 50.0]

        # Pass from slot 2 (t=10..15) to slot 9 (t=24..30)
        xy[10:16, 22, :] = [60.5, 34.0]
        for t in range(16, 24):
            alpha = (t - 15) / 9.0
            xy[t, 22, :] = [60.5 + 23.0 * alpha, 34.0]
        xy[24:31, 22, :] = [84.0, 34.0]
        # Shot from slot 9 at t=30 toward goal (105, 34) at 24 m/s
        xy[31, 22, :] = [88.0, 34.2]
        xy[32, 22, :] = [92.0, 34.4]
        xy[33, 22, :] = [96.0, 34.6]

        track = SimpleNamespace(xy=xy, live=live)
        wins = flag_impulse_windows(track)
        self.assertGreaterEqual(len(wins), 1)
        recs = recover_missed_passes_and_shots(track, existing_events=[], orientation=0)
        kinds = [r["kind"] for r in recs]
        self.assertIn("pass", kinds)
        self.assertIn("shot", kinds)

    def test_radar_overlay_mask_and_3d_ball_smoother(self):
        from siege_engine.tracking.radar_mask import compute_static_overlay_mask, enhance_dark_kit_contrast
        from siege_engine.tracking.ball_3d import smooth_ball_trajectory_3d

        rng = np.random.default_rng(7)
        # 10 radar frames with dark green turf + moving noise + static red webcam box in top-left
        frames = np.full((10, 60, 100, 3), [35, 70, 35], dtype=np.uint8)
        frames += rng.integers(0, 6, size=frames.shape, dtype=np.uint8)
        frames[:, 0:20, 0:25, :] = [20, 20, 220]  # static red webcam overlay
        res = compute_static_overlay_mask(frames)
        self.assertTrue(res.occluded_mask[10, 10])
        self.assertFalse(res.occluded_mask[40, 60])
        self.assertGreater(res.occluded_ratio, 0.05)

        enh = enhance_dark_kit_contrast(frames[0])
        self.assertEqual(enh.shape, frames[0].shape)

        # 3D ball smoother bridges a 6-tick (1.0s) lofted pass gap
        ball = np.full((30, 2), np.nan, dtype=np.float32)
        live = np.ones(30, dtype=bool)
        ball[10] = [40.0, 34.0]
        ball[17] = [62.0, 34.0]
        sm = smooth_ball_trajectory_3d(ball, live, fps=6.0)
        self.assertEqual(sm.gaps_bridged, 1)
        self.assertEqual(sm.ticks_bridged, 6)
        self.assertTrue(np.isfinite(sm.xy[13]).all())
        self.assertGreater(float(sm.z[13]), 0.5)

    def test_multi_pov_alignment_and_fusion(self):
        from siege_engine.media.multi_pov import align_pov_clocks, fuse_pov_tracks, merge_pov_identity_votes

        anchors_a = [(100 + i * 6, 10 + i) for i in range(15)]
        anchors_b = [(130 + i * 6, 10 + i) for i in range(15)]  # +30 tick offset
        aln = align_pov_clocks(anchors_a, anchors_b)
        self.assertTrue(aln.valid)
        self.assertEqual(aln.offset_ticks, 30)

        xy_a = np.full((50, 23, 2), np.nan, dtype=np.float32)
        sup_a = np.zeros((50, 23), dtype=bool)
        xy_b = np.full((80, 23, 2), 50.0, dtype=np.float32)
        sup_b = np.ones((80, 23), dtype=bool)
        fused_xy, fused_sup, filled = fuse_pov_tracks(xy_a, sup_a, xy_b, sup_b, offset_ticks=30)
        self.assertEqual(filled, 50 * 23)
        self.assertTrue(fused_sup.all())

        merged = merge_pov_identity_votes({(1, 100): 2.0}, {(12, 100): 3.0}, flip_b_sides=True)
        self.assertEqual(merged[(1, 100)], 5.0)

    def test_cross_cut_track_stitcher(self):
        from siege_engine.tracking.track_stitcher import propagate_segment_bindings

        T = 60
        xy = np.full((T, 23, 2), np.nan, dtype=np.float32)
        sup = np.zeros((T, 23), dtype=bool)
        live = np.ones(T, dtype=bool)
        # Segment 0: ticks 0..20 (slot 0 at (20,30), slot 1 at (60,40))
        xy[0:20, 0] = [20.0, 30.0]; sup[0:20, 0] = True
        xy[0:20, 1] = [60.0, 40.0]; sup[0:20, 1] = True
        # 4-tick micro-cut (ticks 20..24), then Segment 1: ticks 24..50 with SWAPPED slot indices!
        live[20:24] = False
        xy[24:50, 5] = [21.0, 30.5]; sup[24:50, 5] = True  # was slot 0!
        xy[24:50, 8] = [61.0, 40.2]; sup[24:50, 8] = True  # was slot 1!

        seg_edges = [(0, 20), (20, 24), (24, 50)]
        seg_ids = np.zeros(T, dtype=np.int32)
        seg_ids[20:24] = 1
        seg_ids[24:50] = 2
        track = SimpleNamespace(xy=xy, identity_supported=sup, live=live)

        prop = propagate_segment_bindings(
            track, seg_edges, seg_ids, {(0, 0): (101, 0.95), (0, 1): (102, 0.92)}
        )
        self.assertEqual(prop[(2, 5)][0], 101)
        self.assertEqual(prop[(2, 8)][0], 102)

    def test_radar_v5_onnx_runtime_inference(self):
        from siege_engine.vision.radar_v5_runtime import predict_radar_5f

        frames = [np.full((96, 144, 3), (35, 70, 35), dtype=np.uint8) for _ in range(5)]
        det = predict_radar_5f(frames)
        self.assertIsNotNone(det)
        self.assertEqual(len(det.corners), 8)

    def test_asymmetric_partial_roster_allowed(self):
        import sqlite3
        from siege_engine.store import context

        c = sqlite3.connect(":memory:")
        c.execute(
            "CREATE TABLE fixtures(match_id INT, season TEXT, league_slug TEXT, kickoff_utc TEXT, "
            "home_team TEXT, away_team TEXT, home_slug TEXT, away_slug TEXT, home_score INT, "
            "away_score INT, status TEXT, is_forfeit INT)"
        )
        c.execute(
            "CREATE TABLE player_matches(match_id INT, vpg_user_id INT, username TEXT, team_name TEXT, "
            "team_slug TEXT, position TEXT, position_idx INT, team_formation TEXT, goals INT, "
            "assists INT, shots INT, tackles_made INT, saves INT, match_rating REAL, is_forfeit INT)"
        )
        c.execute("INSERT INTO fixtures VALUES(999,'S20','L','2026-12-01T20:00:00+00:00','Siege','Opp','siege','opp',2,0,'complete',0)")
        # 11 Siege players + 10 Opponent players (21 total — previously rejected!)
        for i in range(1, 12):
            c.execute("INSERT INTO player_matches VALUES(999,?,?, 'Siege','siege','CM',?,'4-3-3',0,0,0,0,0,7.0,0)", (i, f"s{i}", i))
        for i in range(12, 22):
            c.execute("INSERT INTO player_matches VALUES(999,?,?, 'Opp','opp','CM',?,'4-3-3',0,0,0,0,0,6.5,0)", (i, f"o{i}", i))
        ctx = context(c, 999)
        self.assertEqual(len(ctx["roster"]), 21)


if __name__ == "__main__":
    unittest.main()
