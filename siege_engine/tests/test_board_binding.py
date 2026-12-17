import unittest
from types import SimpleNamespace

from siege_engine.vision.board import confirm_clubs
from siege_engine.benchmark_scouting import audit


class ClubEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.forms=({"CAF","CFC"},{"ABC","BBB"})
        self.board=dict(scoreboard=["CAF","BBB"],scoreboard_votes=90,teams_match=False,verified=False,
                   opening_score="0-0",expected_score="1-1",observed_score="1-1",
                   changes=[dict(timestamp_s=21.,team="AWAY",score="0-1"),
                            dict(timestamp_s=83.,team="HOME",score="1-1")],
                   clock_complete=True,clock_reset=False,anchors=[[j,j*6] for j in range(72)])

    def test_confirm_without_rewriting_source(self):
        out=confirm_clubs(self.board,[1,1],forms=self.forms)
        self.assertTrue(out["qualified"])
        self.assertFalse(self.board["teams_match"])
        self.assertEqual(out["team_evidence"],"fixture")
        self.assertFalse(confirm_clubs(self.board,[1,1],forms=({"CAF"},{"CAF","BBB"}))["qualified"])

    def test_supplied_order_can_veto(self):
        expected=dict(self.board,teams_match=True)
        for tag in (("XYZ","BBB"),("BBB","CAF"),("BBB",""),("CAF","CAF")):
            self.assertFalse(confirm_clubs(expected,[1,1],tags=tag,forms=self.forms)["verified"])
        self.assertTrue(confirm_clubs(expected,[1,1],tags=("CAF","BBB"))["qualified"])

    def test_score_or_clock_conflict_cannot_be_cleared_by_tags(self):
        for options in (dict(observed_score="0-1"),dict(expected_score="0-1"),dict(clock_reset=True),
                        dict(anchors=[]),dict(scoreboard_votes=2),dict(clock_complete=False),
                        dict(opening_score="0-1"),dict(changes=list(reversed(self.board["changes"]))),
                        dict(changes=self.board["changes"][:1]),dict(changes=[
                            dict(timestamp_s=21.,team="HOME",score="0-1"),self.board["changes"][1]])):
            self.assertFalse(confirm_clubs(dict(self.board,**options),[1,1],forms=self.forms)["qualified"])

    def test_scoreless_recording_needs_actual_stable_zero(self):
        observed=dict(self.board,expected_score="0-0",observed_score="0-0",changes=[])
        self.assertTrue(confirm_clubs(observed,[0,0],forms=self.forms)["qualified"])
        observed["opening_score"]=None
        self.assertFalse(confirm_clubs(observed,[0,0],forms=self.forms)["qualified"])


class CountTests(unittest.TestCase):
    def test_unresolved_sides_cannot_drop_the_denominator(self):
        expected={11:{k:"GK" if k%11==0 else "CB" for k in range(1,23)}}
        run=SimpleNamespace(mid=11,participants=[],header=[None]*9+["S",'{"training":{}}'],
                            events=[],credits=[])
        out=audit([run],expected=expected)
        self.assertEqual((out["accounts"],out["gk_appearances"],out["projected_accounts"]),(22,2,0))
        with self.assertRaises(ValueError):
            audit([],expected=expected)
        run.credits=[("unbound",1)]
        with self.assertRaises(ValueError):
            audit([run],expected=expected)
