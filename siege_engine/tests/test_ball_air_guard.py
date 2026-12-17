"""An observed airborne footprint need not include a measured height."""
import unittest

from siege_engine.scouting.events import Spell
from siege_engine.tests.test_shot_diagnostics import scenario
from siege_engine.tests.test_shots import fixture, read
from siege_engine.tracking.timeline import AIR


class AirGuardTests(unittest.TestCase):
    def test_partial_shot_reader_refuses_unmeasured_crossing_heights(self):
        for kind in ("goal", "wide", "save"):
            for tick in ((9, 10) if kind != "save" else (8, 9)):
                with self.subTest(kind=kind, tick=tick):
                    a = fixture("save" if kind == "save" else "goal")
                    a.flags[tick] |= AIR
                    if kind == "wide":
                        a.xy[:, [4, 22], 1] += 5.2
                    goals = (10,) if kind == "goal" else ()
                    self.assertFalse(any(item.verified for item in read(a, goals=goals)))
                    play = scenario(a, goals)
                    self.assertEqual(play.owner[tick], -1)
                    self.assertEqual(play.contact[tick], -1)
                    # Exercise independent fallback if no complete arrival
                    # survived. Even a supplied spell cannot supply height.
                    play.arrivals = []
                    holder = Spell(8, 19, 17, 12) if kind == "save" else None
                    play._shot(Spell(0, 4, 4, 5), holder, 1)
                    self.assertFalse(any(item.reason in (
                        "score_change", "wide_of_goal", "shot_controlled", "keeper_stop")
                        for item in play.events))
                    self.assertFalse(play.goals)

    def test_midflight_unknown_does_not_break_a_later_measured_crossing(self):
        a = fixture()
        a.flags[7] |= AIR
        play = scenario(a, (10,))
        play.arrivals = []
        play._shot(Spell(0, 4, 4, 5), None, 1)
        self.assertEqual([(x.kind, x.reason) for x in play.events], [("shot", "score_change")])
        self.assertEqual(play.goals, {10})
