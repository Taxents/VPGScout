"""End-to-end verification suite for Siege Engine v4 modules & real-timeline tactical backfill."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import numpy as np
import torch


class TestVodV4(unittest.TestCase):
    def test_schema_v4_additive_install(self):
        from siege_engine.store import connect, install, table, version

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.sqlite"
            con = sqlite3.connect(db)
            con.close()
            with closing(connect(db)) as c:
                install(c)
                self.assertEqual(version(c, "video_schema"), 3)
                self.assertEqual(version(c, "vod_v4_schema"), 1)
                for tbl in (
                    "player_avatar_aliases", "match_hud_facts", "match_valid_intervals",
                    "player_tactical_match", "team_match_tactics", "club_tactical_profiles",
                    "validation_windows",
                ):
                    self.assertTrue(table(c, tbl), f"Missing v4 table {tbl}")

    def test_value_prior_gating(self):
        from siege_engine.scouting.value import Models

        m = Models({1: {"chances": [[95.0, 34.0, 1]], "controls": [[50.0, 34.0, 0]]}})
        self.assertFalse(m.is_calibrated("chances"))
        self.assertEqual(m.amounts(1, "shot", "success", {"origin": [95.0, 34.0]}), {})
        prior = m.amounts(1, "shot", "success", {"origin": [95.0, 34.0]}, allow_prior=True)
        self.assertTrue(prior.get("is_prior_estimate"))
        self.assertGreater(prior["xg"], 0.05)

    def test_hud_power_bar_and_screens_and_audio_and_playstyle(self):
        from siege_engine.vision.hud_bars import detect_power_releases
        from siege_engine.vision.screens import parse_match_facts_text, parse_live_stat_banner, parse_lobby_builds
        from siege_engine.vision.audio_cues import extract_audio_cues
        from siege_engine.vision.playstyle_icons import detect_overhead_flash

        # Power bar ramp -> sharp release
        pf = np.zeros((30, 2), dtype=np.float16)
        pf[5:11, 0] = [0.08, 0.22, 0.40, 0.58, 0.72, 0.0]
        rels = detect_power_releases(pf)
        self.assertEqual(len(rels), 1)
        self.assertEqual(rels[0].frame_idx, 10)
        self.assertAlmostEqual(rels[0].peak_fill, 0.72, delta=0.02)

        # Match Facts screen parser
        fact = parse_match_facts_text([
            "54% POSSESSION 46%",
            "11 SHOTS 7",
            "2.14 EXPECTED GOALS 0.95",
            "142 PASSES 119",
            "83% PASS ACCURACY 77%",
        ], 1020.0)
        self.assertIsNotNone(fact)
        self.assertEqual(fact.team_stats["shots"], [11, 7])
        self.assertEqual(fact.team_stats["xg"], [2.14, 0.95])

        banner = parse_live_stat_banner(["TRANSFORMERS CF 137 PASSES AT 80%"], 810.0)
        self.assertIsNotNone(banner)
        self.assertEqual(banner.team_stats["passes"], 137)

        lobby = parse_lobby_builds([
            {"position": "CM", "handle": "99inmortal", "avatar_name": "MUSIALA", "archetype": "Maestro", "height_cm": 182}
        ], 12.0)
        self.assertIsNotNone(lobby)
        self.assertEqual(lobby.builds[0]["archetype"], "MAESTRO")

        # Audio whistle synthetic 3.4 kHz tone burst
        sr = 16000
        t = np.arange(sr * 2, dtype=np.float32) / sr
        pcm = 0.05 * np.random.default_rng(0).standard_normal(len(t)).astype(np.float32)
        pcm[sr // 2:sr] += 0.9 * np.sin(2 * np.pi * 3400.0 * t[sr // 2:sr])
        cues = extract_audio_cues(pcm, sr)
        self.assertTrue(cues.available)
        self.assertGreater(float(cues.whistle_prob.max()), 0.5)

        # PlayStyle+ gold diamond flash
        patch = np.full((48, 48, 3), 60, dtype=np.uint8)
        patch[14:26, 18:30] = [235, 195, 40]
        flash = detect_overhead_flash(patch)
        self.assertIsNotNone(flash)
        self.assertEqual(flash[0], "plus_gold")

    def test_tracklet_ctc_and_avatar_aliases_and_identity_graph(self):
        from siege_engine.vision.ocr_gpu import TOKENS, scores_with_null, accumulate_tracklet_ctc
        from siege_engine.scouting.avatar_aliases import load_avatar_aliases, resolve_from_hud_facts, resolve_cross_match_roles
        from siege_engine.scouting.identity_graph import TrackletNode, solve_identity_graph
        from siege_engine.vision.screens import ScreenFact
        from siege_engine.store import connect, install, write

        # Tracklet CTC accumulation: 5 frames favoring "SIEGE" over "OTHER"
        table_map = {"SIEGE": 101, "OTHER": 202}
        logits = torch.full((5, 16, 38), -4.0)
        for step, ch in enumerate("SIEGE"):
            logits[:, step * 2 + 1, TOKENS[ch]] = 6.0
        for step in range(16):
            if step not in (1, 3, 5, 7, 9):
                logits[:, step, 0] = 5.0
        accounts, llr = scores_with_null(logits, table_map)
        acc = accumulate_tracklet_ctc(llr, accounts)
        self.assertIsNotNone(acc)
        self.assertEqual(acc[0], 101)

        # Avatar alias DB proofs
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "alias.sqlite"
            sqlite3.connect(db).close()
            with closing(connect(db)) as c:
                install(c)
                ctx = {
                    "season": "S20",
                    "roster": [
                        (101, "sensui", "TRF", "trf", "RM", 0, "3-1-4-2", 1, 0, 1, 0, 0, 7.8),
                        (102, "99inmortal", "TRF", "trf", "CM", 1, "3-1-4-2", 0, 2, 1, 0, 0, 8.2),
                    ],
                }
                facts = [ScreenFact("lobby", 10.0, 0, {}, [
                    {"position": "CM", "handle": "99inmortal", "avatar_name": "MUSIALA"},
                    {"position": "RM", "handle": "", "avatar_name": "TOKUGAWA", "goals": 1, "assists": 0},
                ])]
                with write(c):
                    n_added = resolve_from_hud_facts(c, 999, ctx, facts)
                    n_cross = resolve_cross_match_roles(c, "trf", "S20", [
                        (1, "SENDEROS", "CB", 103),
                        (2, "SENDEROS", "CB", 103),
                    ])
                self.assertEqual(n_added, 2)
                self.assertEqual(n_cross, 1)
                loaded = load_avatar_aliases(c, club_slug="trf", season="S20")
                self.assertEqual(loaded["MUSIALA"], 102)
                self.assertEqual(loaded["TOKUGAWA"], 101)
                self.assertEqual(loaded["SENDEROS"], 103)

        # Identity Graph: unique GK + Re-ID cross-cut transfer + abstain on ambiguous
        rng = np.random.default_rng(7)
        emb_a = rng.standard_normal(64).astype(np.float32); emb_a /= np.linalg.norm(emb_a)
        emb_b = -emb_a
        nodes = [
            TrackletNode(1, 0, 0, 0, 100, (0.04, 0.50), is_gk_box=True),
            TrackletNode(2, 0, 1, 0, 100, (0.82, 0.38), direct_uid=201, direct_conf=0.96, reid_embed=emb_a),
            TrackletNode(3, 0, 1, 150, 250, (0.80, 0.40), reid_embed=emb_a),  # cross-cut same player
            TrackletNode(4, 0, 2, 150, 250, (0.50, 0.50), reid_embed=emb_b),  # no matching prototype
        ]
        res = solve_identity_graph(nodes, [(200, "GK"), (201, "LST"), (202, "CM")])
        self.assertEqual(res[1].vpg_user_id, 200)
        self.assertEqual(res[1].tier, 1)
        self.assertEqual(res[3].vpg_user_id, 201)
        self.assertEqual(res[3].tier, 2)
        self.assertEqual(res[4].tier, 3)

    def test_v4_models_and_spotter_forward_and_ingest(self):
        from siege_engine.vision.models_v4 import RadarNetV4, PitchNetV4, BallNetV4, HudNetV4
        from siege_engine.scouting.spotter import EventSpotterV4, ACTION_CLASSES
        from siege_engine.media.ingest import StreamingRingBuffer, is_youtube_url

        # Models forward pass (small batch CPU smoke check)
        h, c = RadarNetV4().eval()(torch.zeros(1, 15, 144, 256))
        self.assertEqual(tuple(h.shape), (1, 4, 144, 256))
        self.assertEqual(tuple(c.shape), (1, 8))

        cls, geom, reid, act = PitchNetV4().eval()(torch.zeros(1, 3, 128, 128))
        self.assertEqual(cls.shape[1], 5)
        self.assertEqual(reid.shape[1], 64)
        self.assertEqual(act.shape[1], 5)

        b_out = BallNetV4().eval()(torch.zeros(1, 18, 160, 160))
        self.assertEqual(tuple(b_out.shape), (1, 3, 80, 80))

        hud_out = HudNetV4().eval()(torch.zeros(2, 3, 32, 192))
        self.assertEqual(hud_out.shape[1], 48)

        spot = EventSpotterV4().eval()
        out = spot(torch.zeros(1, 30, 10), torch.zeros(1, 30, 8, 12))
        self.assertEqual(tuple(out["action_logits"].shape), (1, 30, len(ACTION_CLASSES)))
        self.assertEqual(tuple(out["actor_logits"].shape), (1, 30, 8))

        # Ring buffer
        rb = StreamingRingBuffer(max_bytes=1024, prefill_chunks=2)
        rb.write(b"abc")
        rb.write(b"def")
        rb.close()
        self.assertEqual(rb.read_chunk(), b"abc")
        self.assertEqual(rb.read_chunk(), b"def")
        self.assertIsNone(rb.read_chunk())
        self.assertTrue(is_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_real_vpg_timelines_tactical_backfill(self):
        """Run full 5-layer tactical backfill on an isolated copy of the real v3 DB + 12 real .npz timelines."""
        from siege_engine.store import connect, install
        from siege_engine.tactics.backfill import backfill_all_active
        from siege_engine.tactics.dossiers import fc27_displacement_xg, verify_llm_prose_facts

        src_dir = Path("siege-studio/v3/data")
        src_db = src_dir / "vpg_intelligence.sqlite"
        if not src_db.is_file():
            self.skipTest("v3 test DB not present")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "vpg_intelligence.sqlite"
            shutil.copy2(src_db, tmp_db)
            with closing(connect(tmp_db)) as c:
                install(c)
                summary = backfill_all_active(c, src_dir)
                self.assertEqual(summary["matches_processed"], 12)
                self.assertEqual(summary["team_rows"], 24)
                self.assertGreater(summary["player_rows"], 100)
                self.assertGreater(summary["club_profiles"], 10)
                # Inspect one generated club opponent brief
                row = c.execute(
                    "SELECT club_name, matches_observed, opponent_brief_json FROM club_tactical_profiles WHERE league_slug='' LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(row)
                import json
                brief = json.loads(row[2])
                self.assertIn("role_sheet_text", brief)
                self.assertTrue(brief["ip_shape"])
                self.assertTrue(verify_llm_prose_facts(brief["role_sheet_text"], brief))

        # Displacement xG check: cutback / displaced GK > central set GK
        xg_set = fc27_displacement_xg((93.0, 34.0), gk_xy=(102.0, 34.0), is_cutback=False)
        xg_disp = fc27_displacement_xg((93.0, 34.0), gk_xy=(102.0, 30.0), pre_shot_lateral_m=12.0, is_cutback=True)
        self.assertGreater(xg_disp, xg_set + 0.15)

    def test_ea_proclubs_member_binding(self):
        from siege_engine.store import connect, install
        from siege_engine.vpg.ea_proclubs import EaMember, bind_ea_members_to_db
        from siege_engine.scouting.avatar_aliases import load_avatar_aliases

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "ea.sqlite"
            con = sqlite3.connect(db)
            con.close()
            with closing(connect(db)) as c:
                install(c)
                c.execute("CREATE TABLE vod_gaming_handles(vpg_user_id INTEGER, username TEXT, xbox TEXT, psn TEXT, origin TEXT)")
                c.execute("CREATE TABLE player_matches(vpg_user_id INTEGER, username TEXT)")
                c.execute("INSERT INTO vod_gaming_handles VALUES (855527, 'itznien', '', 'NienPSN', '')")
                c.execute("INSERT INTO vod_gaming_handles VALUES (1001, 'alpha', 'alpha_xb', '', '')")
                c.execute("INSERT INTO vod_gaming_handles VALUES (1002, 'dup1', 'shared_id', '', '')")
                c.execute("INSERT INTO vod_gaming_handles VALUES (1003, 'dup2', 'shared_id', '', '')")

                members = [
                    EaMember(ea_handle="NienPSN", pro_name="Kante 99", pro_pos="CDM", pro_height_cm=178, pro_overall=91),
                    EaMember(ea_handle="alpha_xb", pro_name="alpha_xb", pro_pos="ST", pro_height_cm=185, pro_overall=90),
                    EaMember(ea_handle="shared_id", pro_name="AmbiguousPro", pro_pos="CB", pro_height_cm=191, pro_overall=89),
                ]
                res = bind_ea_members_to_db(c, members, club_slug="siege", season="2026-27")
                self.assertEqual(res["members_seen"], 3)
                self.assertEqual(res["matched_handles"], 2)  # NienPSN + alpha_xb (shared_id skipped)
                self.assertEqual(res["pro_names_bound"], 1)  # only Kante 99 differs from handle

                aliases = load_avatar_aliases(c, club_slug="siege", season="2026-27")
                self.assertEqual(aliases.get("KANTE99"), 855527)
                self.assertNotIn("AMBIGUOUSPRO", aliases)

    def test_lobby_scrolling_partial_and_role_tiebreak(self):
        from siege_ai_v2.lobby import match_slot, resolve

        roster = [
            dict(uid=1, name="xX_ShadowStriker_99", side=0, role="ST"),
            dict(uid=2, name="xX_ShadowKeeper_99", side=0, role="GK"),
            dict(uid=3, name="itznien_fc", side=0, role="CDM"),
            dict(uid=4, name="VelvetPasser", side=0, role="CAM"),
        ]
        # Shared prefix 'xX_Shadow' is ambiguous without role, resolved with role tie-breaker
        self.assertIsNone(match_slot("xX_Shadow", roster))
        self.assertEqual(match_slot("xX_Shadow", roster, slot_role="ST"), 1)
        self.assertEqual(match_slot("xX_Shadow", roster, slot_role="GK"), 2)
        # Unique middle fragment from scrolling nameplate
        self.assertEqual(match_slot("znien_", roster, slot_role="CDM"), 3)

        cards_t1 = [
            dict(role="ST", x=640, y=200, tag="xX_Shadow", quality=0.9),
            dict(role="GK", x=640, y=600, tag="xX_Shadow", quality=0.9),
            dict(role="CDM", x=640, y=420, tag="znien_", quality=0.9),
            dict(role="CAM", x=640, y=310, tag="VelvetPasser", quality=0.9),
        ]
        cards_t2 = [
            dict(role="ST", x=640, y=200, tag="dowStriker", quality=0.9),
            dict(role="GK", x=640, y=600, tag="dowKeeper", quality=0.9),
            dict(role="CDM", x=640, y=420, tag="itznien_", quality=0.9),
            dict(role="CAM", x=640, y=310, tag="VelvetPasser", quality=0.9),
        ]
        out = resolve([(10, cards_t1), (13, cards_t2)], roster)
        self.assertIsNotNone(out)
        by_role = {s["role"]: s for s in out["slots"]}
        self.assertEqual(by_role["ST"]["uid"], 1)
        self.assertEqual(by_role["ST"]["match_mode"], "partial_unique")
        self.assertEqual(by_role["GK"]["uid"], 2)
        self.assertEqual(by_role["GK"]["match_mode"], "partial_unique")
        self.assertEqual(by_role["CDM"]["uid"], 3)
        self.assertEqual(by_role["CDM"]["match_mode"], "partial_unique")
        self.assertEqual(by_role["CAM"]["uid"], 4)
        self.assertEqual(by_role["CAM"]["match_mode"], "exact")


if __name__ == "__main__":
    unittest.main()
