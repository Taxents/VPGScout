import sqlite3
import unittest

from .scouting_release_audit import check_fixture, interruptions, screen


def tick(player=1, ball=1, **options):
    return dict(live=True, team=[[1, 0, 0, player]], other=[[2, 0, 0, 1]],
                ball=[0, 0, ball], **options)


class InterruptionTests(unittest.TestCase):
    def test_change_of_cause_does_not_end_the_gap(self):
        run = [tick(7), tick(7, 7), tick(ball=7)] * 2
        report = interruptions([tick(), *run, tick()])
        self.assertEqual(report["count"], 1)
        self.assertEqual(report["at_least_one_second"], 1)
        self.assertEqual(report["samples"], 6)
        self.assertEqual((report["ball_only"], report["both"], report["players_only"]), (2, 2, 2))
        span = report["longest"][0]
        self.assertEqual((span["start"], span["end"]), (1, 7))

    def test_stop_at_cut_and_out_of_play(self):
        fs = [tick(7), tick(7, cut=True), dict(live=False), tick(7), tick(7, review_phase="corner"), tick(7)]
        self.assertEqual(interruptions(fs)["count"], 3)
        brief = interruptions(fs, open_only=True)
        self.assertEqual((brief["samples"], brief["count"]), (4, 4))

    def test_no_error_for_complete_but_estimated(self):
        q = interruptions([tick(5, 6), tick(3, 1)])
        self.assertEqual((q["samples"], q["count"], q["longest"]), (0, 0, []))

    def test_count_all_gaps_even_when_only_five_examples_are_saved(self):
        q = interruptions([tick(), tick(7, camera_pose=[1])] * 8)
        self.assertEqual((q["samples"], q["no_projection"], len(q["longest"])), (8, 0, 5))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.doc = dict(id=19, players=[dict(uid=i, club="A" if i < 11 else "B",
                                              position="ST") for i in range(22)],
                        match=dict(home_team="A", away_team="B", home_score=1, away_score=2),
                        tactics=dict(publication=False, moments=[], finishes=[], profiles={}), frames=[{}])

    def test_missing_score_window_is_reported_as_missing(self):
        data = screen(self.doc)
        self.assertEqual((data["score_windows"], data["fixture_goals"]), (0, 3))

    def test_reject_invented_scorer(self):
        self.doc["tactics"]["moments"].append(dict(id=0, kind="finish", start=0, at=0, end=1,
                                                  person=dict(uid=2)))
        with self.assertRaisesRegex(ValueError, "attribution"):
            screen(self.doc)

    def test_reject_false_zero(self):
        self.doc["players"][0].update(grade_only=True, reported=True, passes=0)
        with self.assertRaisesRegex(ValueError, "grade-only"):
            screen(self.doc)

    def test_role_changes_and_reversed_results(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE fixtures (match_id, home_team, away_team, home_score, away_score, status, is_forfeit);
            CREATE TABLE player_matches (match_id, vpg_user_id, team_name, position);
            INSERT INTO fixtures VALUES (19, 'A', 'B', 1, 2, 'complete', 0);
        """)
        db.executemany("INSERT INTO player_matches VALUES (19,?,?,?)",
                       [(p["uid"], p["club"], p["position"]) for p in self.doc["players"]])
        check_fixture(db, self.doc)
        self.doc["players"][1]["position"] = "GK"
        with self.assertRaisesRegex(ValueError, "role"):
            check_fixture(db, self.doc)
        self.doc["match"].update(home_score=2, away_score=1)
        with self.assertRaisesRegex(ValueError, "score"):
            check_fixture(db, self.doc)
