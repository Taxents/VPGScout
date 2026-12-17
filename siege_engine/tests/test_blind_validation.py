"""Synthetic unit fixtures only. No human attestations or evaluation labels are generated."""
from collections import Counter
import copy
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from siege_engine import __version__
from siege_engine.store import SCHEMA_FILE, canonical, context, digest
from siege_engine.validation import cohort, metrics, protocol, reviews, snapshot
from siege_engine.validation.__main__ import _public, _separate

ENGINE = "e" * 64
PRIOR = "d" * 64
SOURCE = "c" * 64
REVISION = "b" * 64


def event(at, actor="p", *, team="A", outcome="success", kind="pass"):
    return dict(at_ms=at, action=kind, actor=actor, team=team, outcome=outcome, difficulty="clear")


class ScoringTests(unittest.TestCase):
    def test_pairing_is_time_only_and_maximizes_cardinality_first(self):
        pred = [event(100, "x"), event(250, "y"), event(270, kind="duel")]
        truth = [event(101, "y"), event(251, "x")]
        self.assertEqual(reviews.pair(pred, truth), [(0, 0), (1, 1)])
        self.assertEqual(reviews.pair([event(0), event(400)], [event(399), event(900)]),
                         [(0, 0), (1, 1)])
        self.assertFalse(reviews.pair([event(0)], [event(501)]))

    def test_unknowns_side_errors_duplicates_and_misses(self):
        pred = [event(50), event(100), event(1000, "q", team="B"), event(2000, None),
                event(3000, kind="shot"), event(4000, outcome="unresolved")]
        truth = [event(100), event(1000), event(2000), event(3000, None, kind="shot"),
                 event(4000, outcome="unresolved"), event(5000, kind="save")]
        counts = Counter()
        for p, t, duplicate in metrics._parts(pred, truth):
            counts.update(metrics.counts_for(p, t, duplicate))
        self.assertEqual([counts[k] for k in ("predicted", "truth", "paired", "duplicates", "extra", "missed")],
                         [6, 6, 5, 1, 1, 1])
        self.assertEqual([counts[k] for k in ("team_correct", "wrong_side", "actor_abstentions",
                                                "named_unverifiable", "named_predictions", "joint_correct")],
                         [4, 1, 1, 1, 5, 1])
        self.assertEqual(metrics._rates(counts)["named_precision"], 2 / 5)
        self.assertEqual(counts["outcome_correct"], 4)
        self.assertIsNone(metrics._rates(Counter())["team_recall"])

    def test_no_pairing_across_hidden_time_and_no_free_recall(self):
        pred = [event(900), event(1010)]
        truth = dict(hidden_ms=[[1000, 1100]], events=[event(1150)])
        total = Counter()
        for p, t, dup in metrics._visible(pred, truth, total):
            total.update(metrics.counts_for(p, t, dup))
        self.assertEqual([total[k] for k in ("predictions_in_hidden_intervals", "extra", "missed",
                                             "continuous_windows", "visible_ms")], [1, 1, 1, 0, 19900])
        failed = Counter()
        for p, t, dup in metrics._visible([], dict(hidden_ms=[], events=[event(1)]), failed):
            failed.update(metrics.counts_for(p, t, dup))
        self.assertEqual(metrics._rates(failed)["team_recall"], 0)

    def test_unknown_team_affects_only_sensitivity_not_the_release_point_estimate(self):
        unknown = metrics.counts_for(event(100), event(100, None, team=None))
        self.assertEqual(unknown["named_unverifiable"], 1)
        self.assertEqual(unknown["team_unverifiable"], 1)
        self.assertEqual(metrics._rates(unknown)["named_precision"], 0)
        self.assertEqual(metrics._rates(unknown)["team_precision"], 0)
        opposite = metrics.counts_for(event(100), event(100, None, team="B"))
        self.assertEqual(opposite["named_unverifiable"], 0)
        unnamed = metrics.counts_for(event(100, None), event(100, None, team=None))
        self.assertEqual(unnamed["named_unverifiable"], 0)

    def test_paired_baselines_strict_tie_and_abstention(self):
        items = [dict(id=str(i), role="CB", league="L", match_id=i, tactical=6, vpg_only=5,
                      position_mean=6 if i != 3 else None) for i in range(1, 5)]
        sides = {i: dict(match_id=i, clubs=[i, i + 10]) for i in range(1, 5)}
        result = metrics.rating_scores(items, {"1": 7, "2": 7, "3": 5, "4": None}, sides)
        self.assertEqual((result["matched"], result["matched_fixtures"]), (2, 2))
        self.assertEqual(result["missing"], {"position_mean": 1, "human_grade": 1})
        self.assertTrue(result["comparisons"]["vpg_only"]["beats"])
        self.assertFalse(result["comparisons"]["position_mean"]["beats"])
        self.assertEqual(result["comparisons"]["vpg_only"]["worst_leave_one_fixture_out_delta"], -1)
        self.assertLess(metrics._exact(95, 100), .95)
        self.assertIsNone(metrics._exact(0, 0))

    def test_adjudicator_sees_only_disputes_and_never_earlier_answers(self):
        packet = dict(windows=[dict(id="w1"), dict(id="w2")], ratings=[dict(id="r1"), dict(id="r2")],
                      rules=protocol.RULES)
        w1 = dict(events=[event(200)], hidden_ms=[])
        w2 = dict(events=[event(330, "other-synthetic-id")], hidden_ms=[])
        original = dict(w1=w1, w2=w1)
        changed = dict(w1=w1, w2=w2)
        r1 = dict(r1=dict(grade=6), r2=dict(grade=7))
        r2 = dict(r1=dict(grade=6.5), r2=dict(grade=None))
        # Exercise only the pure arbitration step, never manufacture human attestations.
        first, second = ("a", original, r1), ("b", changed, r2)
        with patch.object(reviews, "validate_review", side_effect=[first, second]):
            result = reviews.resolve(packet, None, None)
        self.assertEqual(result["grades"], {"r1": 6.25})
        self.assertEqual(result["pending"]["windows"], [{"id": "w2"}])
        self.assertEqual(result["pending"]["ratings"], [{"id": "r2"}])
        self.assertNotIn("other-synthetic-id", canonical(result["pending"]))
        with patch.object(reviews, "validate_review", side_effect=[first, first]):
            with self.assertRaisesRegex(ValueError, "distinct"):
                reviews.resolve(packet, None, None)
        with patch.object(reviews, "validate_review", side_effect=[first, second, first]):
            with self.assertRaisesRegex(ValueError, "third"):
                reviews.resolve(packet, None, None, third={})
        with patch.object(reviews, "validate_review",
                          side_effect=[first, second, ("c", {"w2": w2}, {"r2": dict(grade=7)})]):
            settled = reviews.resolve(packet, None, None, third={"test": True})
        self.assertIsNone(settled["pending"])
        self.assertEqual(settled["grades"]["r2"], 7)

    def test_schema_refuses_wrong_side_hidden_event_duplicate_key_or_nan(self):
        actors = dict(A=["p"], B=["q"])
        for invalid in [event(200, "q"), event(120), event(20_000), event(-1), event(200, outcome="observed")]:
            with self.assertRaises(ValueError):
                protocol._review_event(invalid, actors, [[100, 150]])
        protocol._review_event(event(200, None), actors, [[100, 150]])
        with tempfile.TemporaryDirectory() as folder:
            for doc in ('{"x":1,"x":1}', '{"x":NaN}', '{"x":1e999}'):
                file = Path(folder) / "invalid.json"
                file.write_text(doc)
                with self.assertRaises(ValueError):
                    protocol.read(file)

    def test_verdict_cannot_enable_tactical_grades(self):
        for result in (metrics.verdict(["independent_review"]), metrics.verdict([], ["rating"]),
                       metrics.verdict([])):
            self.assertIsNone(result["vod_tactical"])
            self.assertFalse(result["ratings_activated"])
        self.assertEqual(metrics.verdict(["x"])["status"], "NOT_READY")
        self.assertEqual(metrics.verdict([], ["x"])["status"], "THRESHOLDS_NOT_MET")
        self.assertEqual(metrics.verdict([])["status"], "ELIGIBLE_FOR_REVIEW")

    def test_exact_gate_boundaries_and_predeclared_abstentions(self):
        primary = dict(counts=dict(continuous_windows=200), rates=metrics.GATES.copy())
        grades = dict(matched=50, matched_fixtures=10, missing={"tactical_abstention": 5},
                      comparisons=dict(position_mean=dict(beats=True), vpg_only=dict(beats=True)))
        def result():
            return metrics.decision(primary, grades, Counter(), forecasts_sealed=True)
        self.assertEqual(result(), ([], []))
        for metric, threshold in metrics.GATES.items():
            primary["rates"][metric] = threshold - .00001
            self.assertEqual(result(), ([], [metric]))
            primary["rates"][metric] = threshold
        primary["counts"]["continuous_windows"] = 199
        grades["missing"]["vpg_only"] = 1
        grades["comparisons"]["position_mean"]["beats"] = False
        missing, failed = result()
        self.assertIn("200_fully_observable_continuous_windows", missing)
        self.assertIn("matched_vpg_only_forecasts", missing)
        self.assertEqual(failed, ["rating_vs_position_mean"])


class RegistrationTests(unittest.TestCase):
    """The fixed historical test clock never changes the real CLI cutoff."""
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        self.db.executescript("""
            CREATE TABLE fixtures(match_id,season,league_slug,kickoff_utc,
                home_team,away_team,home_slug,away_slug,home_score,away_score,status,is_forfeit);
            CREATE TABLE player_matches(match_id,username,vpg_user_id,team_name,team_slug,
                position,position_idx,team_formation,goals,assists,shots,tackles_made,saves,
                match_rating,is_forfeit);
            CREATE TABLE vod_catalogue(login,payload);
            INSERT INTO vod_catalogue VALUES('new_channel','[{"id":"2222"}]');
        """)
        for mid, date in ((1, "2024-12-01"), (2, "2025-01-02")):
            home, away = f"Home-{mid}", f"Away-{mid}"
            self.db.execute("INSERT INTO fixtures VALUES(?,'test','S',?,?,?,?,?,1,0,'complete',0)",
                            (mid, date + "T18:00:00Z", home, away, home.lower(), away.lower()))
            self.db.executemany("INSERT INTO studio_club_ids VALUES(?,?)",
                                [(home.lower(), mid * 2), (away.lower(), mid * 2 + 1)])
            for j in range(22):
                side = home if j < 11 else away
                self.db.execute("""INSERT INTO player_matches(match_id,username,vpg_user_id,team_name,
                        team_slug,position,is_forfeit,match_rating) VALUES(?,?,?,?,?,'CB',0,?)""",
                                (mid, f"Secret-{j}", mid * 100 + j, side, side.lower(), 7 if mid == 1 else 9))
        old = dict(match_id=1, channel="old_channel", channel_id="old-1", source_key="1111", source_sha=PRIOR)
        fresh = dict(match_id=2, channel="new_channel", channel_id="new-2", source_key="2222",
                     source_type="twitch_vod", source_sha=SOURCE, camera="wide",
                     halves_ms=[[100000, 400000], [480000, 780000]],
                     stress_ms=[dict(at_ms=420000, reason="halftime")])
        self.plan = dict(version=protocol.VERSION, start_utc="2025-01-01T00:00:00Z",
                         stop_utc="2025-01-03T00:00:00Z", trained_until_utc="2025-01-01T00:00:00Z",
                         algorithm="test-v3", development=[old], club_ids=[], views=[fresh], unavailable=[],
                         tactical_sha=None, vpg_only_sha=None, complete_inventory=True, sources_verified=True)
        self.clock = patch.object(cohort, "CUTOFF", datetime(2025, 1, 1, tzinfo=timezone.utc))
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def registration(self):
        return cohort.register(self.db, self.plan, ENGINE)

    def test_incomplete_legacy_club_cache_uses_independent_slug_or_linked_ids(self):
        self.db.execute("DELETE FROM studio_club_ids WHERE team_slug IN ('home-1','away-2')")
        draft = cohort.draft(self.db, self.plan["start_utc"], self.plan["stop_utc"], "test-v3")
        self.assertFalse(draft["complete_inventory"] or draft["sources_verified"])
        self.assertEqual(draft["unavailable"], [dict(match_id=2, reason=None)])
        self.assertEqual(draft["club_ids"], [dict(team_slug="home-2", vpg_team_id=4)])
        before = self.registration()["payload"]["frozen"]
        self.plan["club_ids"] = [dict(team_slug="home-1", vpg_team_id=2),
                                 dict(team_slug="away-2", vpg_team_id=5)]
        reg = self.registration()
        self.assertEqual(reg["payload"]["frozen"]["selected"], before["selected"])
        self.assertEqual(before["selected"][0]["clubs"], ["slug:home-2", "slug:away-2"])
        self.plan["club_ids"].append(dict(team_slug="home-2", vpg_team_id=33))
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.registration()

    def test_changed_slug_names_and_reused_provider_ids_cannot_leak_into_holdout(self):
        self.db.execute("DELETE FROM studio_club_ids")
        # A renamed and re-slugged club linked by a historical numeric id.
        self.plan["club_ids"] = [dict(team_slug=s, vpg_team_id=23) for s in ("home-1", "away-2")]
        with self.assertRaisesRegex(ValueError, "No independent"):
            self.registration()
        self.plan["club_ids"] = []
        self.db.executescript("""
            CREATE TABLE clubs(team_slug TEXT PRIMARY KEY,team_name TEXT);
            INSERT INTO clubs VALUES('away-2','Home-1');
        """)
        with self.assertRaisesRegex(ValueError, "No independent"):
            self.registration()
        self.db.executescript("""
            DELETE FROM clubs;
            CREATE TABLE league_tables(team_slug,team_name,season,league_slug);
            INSERT INTO league_tables VALUES('AWAY-2','Another club','test','OTHER');
        """)
        with self.assertRaisesRegex(ValueError, "No independent"):
            self.registration()

    def test_verified_legacy_source_is_development_even_without_an_active_run(self):
        self.db.executescript("""
            CREATE TABLE vod_source_history(match_id,vod_id,kickoff_utc,channel,state);
            INSERT INTO vod_source_history VALUES(1,'3333','2024-12-01T18:00:00Z','old_channel','confirmed');
            INSERT INTO vod_source_history VALUES(1,'4444','2024-12-01T18:00:00Z','other','unconfirmed');
        """)
        with self.assertRaisesRegex(ValueError, "omits prior"):
            self.registration()
        draft = cohort.draft(self.db, self.plan["start_utc"], self.plan["stop_utc"], "test-v3")
        self.assertEqual(len(draft["development"]), 1)
        history = draft["development"][0]
        self.assertEqual((history["channel"], history["source_key"]), ("old_channel", "3333"))
        self.plan["development"].append({**history, "channel_id": "old-1"})
        self.registration()

    def add_run(self, start):
        roster = context(self.db, 2)["sha"]
        info = dict(algorithm="test-v3", diagnostics=dict(origin="presentation"), start_us=100_000_000)
        self.db.execute("""INSERT INTO match_video_runs VALUES(2,?,'2222','twitch_vod',?,?,'report',?,
            'S','test','2025-01-02',100,98,77,2,NULL,NULL,1.1,'PUBLISHED',?,CURRENT_TIMESTAMP)""",
            (REVISION, SOURCE, roster, __version__, canonical(info)))
        self.db.execute("INSERT INTO video_active VALUES(2,?)", (REVISION,))
        self.db.execute("""INSERT INTO vod_match_segments(source_key,match_id,source_type,source_sha,
            stream_index,timebase_num,timebase_den,start_pts,end_pts,boundaries_json,camera_state)
            VALUES('2222',2,'twitch_vod',?,0,1,1000,0,680000,'{}','eligible')""", (SOURCE,))
        self.db.executemany("INSERT INTO video_participants VALUES(2,?,?,?,'CB','CB',4)",
                            [(REVISION, uid, int(uid >= 211)) for uid in range(200, 222)])
        self.db.execute("""INSERT INTO video_events VALUES('event',2,?,1,2,?,10,0,'pass','success',
                            'example','{}')""", (REVISION, start * 1000 + 1_234_123))
        self.db.execute("""INSERT INTO video_credits VALUES('event',200,'actor',1,1,0.9,1,
                            'secret_method','{}',0)""")

    def test_freeze_both_halves_full_population_and_separate_stress(self):
        doc = self.registration()["payload"]["frozen"]
        self.assertEqual(doc["inventory"]["played"], 1)
        self.assertEqual(Counter((w["sample"], w["half"]) for w in doc["windows"]),
                         {("rate", 1): 10, ("rate", 2): 10, ("stress", 0): 1})
        self.assertEqual(doc["windows"], self.registration()["payload"]["frozen"]["windows"])
        self.plan["views"] = []
        with self.assertRaisesRegex(ValueError, "Every played"):
            self.registration()

    def test_no_development_overlap_on_any_view_or_unverified_owner(self):
        for field, value in (("source_sha", PRIOR), ("channel_id", "old-1"),
                             ("channel", "different"), ("source_key", "1111")):
            with self.subTest(field=field):
                plan = copy.deepcopy(self.plan)
                plan["views"][0][field] = value
                with self.assertRaises(ValueError):
                    cohort.register(self.db, plan, ENGINE)
        alternate = {**self.plan["views"][0], "source_key": "1111", "channel": "old_channel",
                     "channel_id": "old-1", "source_sha": None}
        self.plan["views"].append(alternate)
        with self.assertRaisesRegex(ValueError, "No independent"):
            self.registration()
        self.plan["views"].pop()
        self.db.execute("UPDATE fixtures SET home_slug='home-1',home_team='Home-1' WHERE match_id=2")
        self.db.execute("UPDATE player_matches SET team_name='Home-1',team_slug='home-1' WHERE match_id=2 AND vpg_user_id<211")
        with self.assertRaisesRegex(ValueError, "No independent"):
            self.registration()

    def test_refuse_duplicates_changed_configuration_and_forged_registration(self):
        plan = copy.deepcopy(self.plan)
        plan["views"].append(plan["views"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            cohort.register(self.db, plan, ENGINE)
        plan["views"].pop()
        plan["views"][0]["halves_ms"][1][0] = 300000
        with self.assertRaises(ValueError):
            cohort.register(self.db, plan, ENGINE)
        reg = self.registration()
        with self.assertRaisesRegex(ValueError, "Changed engine"):
            snapshot.snapshot(self.db, reg, None, "8" * 64)
        reg["payload"]["frozen"]["windows"].pop()
        with self.assertRaisesRegex(ValueError, "altered"):
            snapshot.snapshot(self.db, reg, None, ENGINE)

    def test_failed_attempts_stay_in_sample_and_only_prior_ratings_enter_baselines(self):
        reg = self.registration()
        spec = dict(vod="2222", roster_sha=context(self.db, 2)["sha"])
        self.db.execute("""INSERT INTO studio_video_jobs(match_id,source_key,source_type,spec_json,state)
                           VALUES(2,'job','twitch_vod',?,'REJECTED_CAMERA')""", (canonical(spec),))
        key, public = snapshot.snapshot(self.db, reg, None, ENGINE)
        data = key["payload"]
        self.assertEqual(len(public["windows"]), 21)
        self.assertEqual(data["candidates"]["2"]["status"], "REJECTED_CAMERA")
        self.assertEqual(data["position_mean"]["means"], {"CB": 7})
        self.assertTrue(all(not w["predictions"] for w in data["windows"]))
        self.assertTrue(all(r["tactical"] is None for r in data["ratings"]))
        self.assertEqual(len(public["ratings"]), 22)

    def test_prediction_seal_original_time_withdrawal_and_roster_tampering(self):
        reg = self.registration()
        first = reg["payload"]["frozen"]["windows"][0]["start_ms"]
        self.add_run(first)
        with self.assertRaisesRegex(ValueError, "already been processed"):
            self.registration()
        key, packet = snapshot.snapshot(self.db, reg, None, ENGINE)
        data, confirmed = snapshot.verify(self.db, key, ENGINE)
        self.assertEqual(confirmed, packet)
        event_row = data["windows"][0]["predictions"][0]
        self.assertEqual(event_row["at_ms"], 1234)
        self.assertIn(event_row["actor"], packet["windows"][0]["actors"]["A"])
        self.db.execute("""INSERT INTO identity_holds(fixture,uid,report,revision,withheld,author,reason,previous)
            VALUES(2,200,'report',?,1,'test','hold',0)""", (REVISION,))
        with self.assertRaisesRegex(ValueError, "withdrawal"):
            snapshot.verify(self.db, key, ENGINE)
        self.db.execute("UPDATE fixtures SET home_score=2 WHERE match_id=2")
        with self.assertRaisesRegex(ValueError, "lineup"):
            snapshot.verify(self.db, key, ENGINE)

    def test_reviewer_packet_excludes_all_predictions_credentials_and_grade_inputs(self):
        reg = self.registration()
        self.add_run(reg["payload"]["frozen"]["windows"][0]["start_ms"])
        key, packet = snapshot.snapshot(self.db, reg, None, ENGINE)
        self.assertEqual(digest(packet), key["payload"]["packet_sha"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            out = root / "public"
            with self.assertRaisesRegex(ValueError, "separate"):
                _separate(out, out / "private")
            _public(out, packet)
            with self.assertRaises(FileExistsError):
                _public(out, packet)
            html = (out / "review.html").read_text(encoding="utf-8")
            self.assertNotIn("/*BLIND_PAYLOAD*/null", html)
            for hidden in ("new_channel", "secret_method", "team_precision", "source_key", "match_id", "Secret-",
                           "Home-2", "vpg_user_id", REVISION, "predictions\":", "position_mean\":"):
                self.assertNotIn(hidden, html)
            draft = protocol.read(out / "response.json")
            with self.assertRaises(ValueError):
                protocol.validate_review(packet, draft)
            self.assertTrue(all(not w["surveyed"] for w in draft["windows"]))
            self.assertTrue(all(not r["surveyed"] for r in draft["ratings"]))

    def test_forecast_missing_rows_duplicate_role_and_holdout_leakage(self):
        self.plan.update(tactical_sha="1" * 64, vpg_only_sha="2" * 64)
        reg = self.registration()
        forecasts = {k: self.plan[k] for k in ("version", "tactical_sha", "vpg_only_sha", "trained_until_utc")}
        forecasts.update(blind_to_test_labels=True, vpg_inputs_only_for_baseline=True,
                         rows=[dict(match_id=2, vpg_user_id=i, role="CB", tactical=6, vpg_only=7)
                               for i in range(200, 222)])
        key, _ = snapshot.snapshot(self.db, reg, forecasts, ENGINE)
        self.assertEqual(key["payload"]["ratings"][0]["vpg_only"], 7)
        for key, value in (("trained_until_utc", "2025-01-03T00:00:00Z"), ("rows", forecasts["rows"][:-1]),
                           ("rows", forecasts["rows"] + [forecasts["rows"][0]]),
                           ("vpg_inputs_only_for_baseline", False)):
            with self.assertRaises(ValueError):
                snapshot.snapshot(self.db, reg, {**forecasts, key: value}, ENGINE)
        forecasts["rows"][0]["role"] = "GK"
        with self.assertRaisesRegex(ValueError, "role"):
            snapshot.snapshot(self.db, reg, forecasts, ENGINE)
