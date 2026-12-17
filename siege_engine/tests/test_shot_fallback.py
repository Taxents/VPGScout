"""Regression checks where short arrivals and control spells disagree."""
import unittest

from siege_engine.scouting.events import Spell
from siege_engine.scouting.shots import Attempt, block_contact, controlled, first_approach
from siege_engine.tests.test_shot_diagnostics import scenario
from siege_engine.tests.test_shots import fixture
from siege_engine.tracking.timeline import AIR, ESTIMATE


class FallbackTests(unittest.TestCase):
    kick = Spell(0, 4, 4, 5)
    held = Spell(8, 19, 17, 12)

    def test_release_does_not_depend_on_the_score_or_terminal_player(self):
        baseline=controlled(scenario(fixture()),self.kick,1,19)
        self.assertEqual((baseline.witnesses,baseline.aim),((5,6),34.))
        self.assertAlmostEqual(baseline.speed,21.)
        for end,goals in (("goal",(10,)),("save",()),("rebound",(15,))):
            play=scenario(fixture(end),goals)
            self.assertEqual(controlled(play,self.kick,1,8),baseline)
            self.assertIsNone(controlled(play,self.kick,1,5))
            play.xy[7:,22,1]=64.
            self.assertEqual(controlled(play,self.kick,1,19),baseline)

    def test_score_never_widens_the_aim_or_relaxes_the_speed(self):
        from unittest.mock import patch
        for x,y in ((1.2,0.),(3.5,1.8)):
            for goals in ((),(10,)):
                a=fixture()
                a.xy[5,22]=[86+x,34+y]
                a.xy[6,22]=[86+2*x,34+2*y]
                play=scenario(a,goals)
                play.arrivals=[]
                with patch.object(play,"_scored",side_effect=AssertionError("premature score read")):
                    self.assertIsNone(play._shot(self.kick,None,1))
                self.assertEqual(play.events,[])

    def test_motion_veto_precedes_all_credits(self):
        for outcome, end, reason, holder in (
                ("save", 8, "possible_receiver", self.held),
                ("save", 8, "trajectory_change", self.held),
                ("goal", 10, "height_uncertain", None),
                ("goal", 10, "intervening_touch", None)):
            with self.subTest(reason=reason):
                play = scenario(fixture(outcome), (10,) if holder is None else ())
                play.arrivals = [Attempt(4, end, 0, None, "unresolved", reason, {})]
                self.assertIsNone(play._shot(self.kick, holder, 1))
                self.assertEqual(play.events, [])
                self.assertEqual(play.goals, set())

    def test_older_reader_alone_needs_an_observed_goal_or_exit(self):
        for failure in ("high", "unknown_height", "estimated", "different_end", "duplicate"):
            with self.subTest(failure=failure):
                a = fixture()
                if failure == "high":
                    a.z[10] = 3.1
                if failure == "unknown_height":
                    a.flags[10] |= AIR
                if failure == "estimated":
                    a.source[10, 22] = ESTIMATE
                play = scenario(a, (10, 10) if failure == "duplicate" else (10,))
                if failure == "different_end":
                    play.finishes[0]["direction"] = -1
                play.arrivals = []
                play._shot(self.kick, None, 1)
                self.assertFalse(any(e.outcome == "success" for e in play.events))
                self.assertEqual(play.goals, set())
        for last in (104.7, 105., 106.):
            a = fixture()
            a.xy[10:, 22, 0] = last
            a.xy[:, [4, 22], 1] += 5.2
            play = scenario(a)
            play.arrivals = []
            play._shot(self.kick, None, 1)
            self.assertEqual(any(e.reason == "wide_of_goal" for e in play.events), last > 105.15)

    def test_older_reader_needs_a_second_keeper_contact(self):
        for valid in (True, False):
            a = fixture("save")
            if not valid:
                a.source[9, 17] = ESTIMATE
            play = scenario(a)
            play.arrivals = []
            play._shot(self.kick, self.held, 1)
            self.assertEqual(sum(e.kind == "save" for e in play.events), int(valid))

    def test_receiving_lane_is_frozen_before_observing_the_interception(self):
        for ending in ("save","goal"):
            for mirror in (1,-1):
                a=fixture(ending)
                a.xy[4,3]=[97.,35.]
                if mirror==-1:
                    a.xy[:]=[105.,68.]-a.xy
                play=scenario(a, (10,))
                play.identity.direction[:]=mirror
                self.assertIsNone(controlled(play,self.kick,mirror,8))
                # The receiver's name and the endpoint cannot change intent.
                a.source[4,3]=ESTIMATE
                play=scenario(a)
                self.assertIsNone(controlled(play,self.kick,mirror,8))

    def test_a_relay_cannot_make_the_first_player_the_shooter(self):
        a=fixture()
        a.xy[7,3]=[96.2,34.2]
        play=scenario(a,(10,))
        play.arrivals=[]
        self.assertIsNotNone(controlled(play,self.kick,1,10))
        self.assertIsNone(play._shot(self.kick,None,1))
        self.assertEqual((play.events,play.goals),([],set()))

    def test_approach_ends_on_turn_before_a_second_arrival(self):
        a=fixture()
        a.xy[7:10,22]=[[91.,34.],[96.,34.],[101.,34.]]
        play=scenario(a,(10,))
        play.arrivals=[]
        intent=controlled(play,self.kick,1,10)
        self.assertEqual(first_approach(play,self.kick,1,intent,10),(5,6))
        self.assertIsNone(play._shot(self.kick,None,1))
        self.assertEqual((play.events,play.goals),([],set()))

    def test_far_slow_pass_does_not_become_a_long_range_shot(self):
        a=fixture()
        a.xy[:,[4,22],0]-=14.
        a.xy[5:7,22,0]=[75.,78.]
        for goals in ((),(10,)):
            self.assertIsNone(controlled(scenario(a,goals),self.kick,1,8))

    def test_a_block_requires_contact_and_deceleration_before_the_next_spell(self):
        for problem in ("clean","flown_past","later","disputed","unconfirmed","keeper"):
            a=fixture()
            a.xy[5:7,22]=[[89.8,34.],[93.4,34.]]
            a.xy[7:,22]=[96.5,34.]
            a.xy[:,15]=[96.2,34.2]
            a.xy[:,17]=[102.5,34.]
            if problem=="flown_past":
                a.xy[8,22]=[99.8,34.]
            if problem=="disputed":
                a.disputes[7]|=1<<15
            play=scenario(a)
            play.arrivals=[]
            play.trace.owner[36:39]=15
            play.owner[7]=15
            if problem=="unconfirmed":
                play.trace.owner[36:38]=-1
            if problem=="keeper":
                play.keeper=lambda t,side:15
            foot=Spell(8 if problem=="later" else 7,12,15,4)
            intent=controlled(play,self.kick,1,foot.first)
            path=first_approach(play,self.kick,1,intent,foot.first)
            self.assertEqual(bool(block_contact(play,self.kick,foot,1,intent,path)),
                             problem=="clean",problem)
            if problem=="clean":
                self.assertEqual(play._shot(self.kick,foot,1).reason,"blocked")
                self.assertEqual([e.kind for e in play.events],["block","shot"])


if __name__ == "__main__":
    unittest.main()
