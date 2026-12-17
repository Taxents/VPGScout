"""Cross-reader regressions for uncontested, conflicted and duplicate shots."""
import unittest
from unittest.mock import patch

from siege_engine.benchmark_shots import _events, counterfactuals, problems
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.events import Analyse, Event
from siege_engine.tests.test_shots import exposures, fixture


def scenario(a, goals=(), contacts=()):
    identity = Attribution(a, {}, allow_keeper=False)
    identity.direction[:] = 1
    trace = exposures(a, contacts)
    with patch("siege_engine.scouting.events.contact.trace", return_value=trace):
        return Analyse(a, identity, finishes=[dict(at=t, side=0) for t in goals])


class ShotDiagnosticsTests(unittest.TestCase):
    def test_motion_spells_and_board_never_duplicate_a_finish(self):
        for first in (True, False):
            a = scenario(fixture(first_time=first), goals=(10,), contacts=[(4, 4)])
            old, new = _events(a, False), _events(a, True)
            self.assertEqual(problems(a, new), [])
            marked = [e for e in new if e.kind in ("shot", "goal", "pass")]
            self.assertEqual([(e.start, e.end, e.reason) for e in marked], [(4, 10, "score_change")])
            self.assertEqual(sum(e.kind == "goal" for e in old), int(first))
            self.assertEqual(a.events, [])
            self.assertEqual(a.goals, set())

    def test_parry_then_rebound_has_one_save_and_two_distinct_attempts(self):
        a = scenario(fixture("rebound"), goals=(15,), contacts=[(11, 7)])
        result = _events(a, True)
        self.assertEqual(problems(a, result), [])
        self.assertEqual([(e.start, e.slot, e.reason) for e in result
                          if e.kind in ("shot", "goal", "save", "pass")],
                         [(4, 4, "keeper_parry"), (8, 17, "shot_parried"), (11, 7, "score_change")])
        self.assertTrue(all(not leaked for m in a.arrivals if m.verified
                            for name, leaked in counterfactuals(a, m)))

    def test_duplicate_release_and_unpaired_keeper_are_detected(self):
        a = scenario(fixture("save"))
        result = _events(a, True)
        self.assertEqual(problems(a, result), [])
        self.assertTrue(all(not leaked for name, leaked in counterfactuals(a, a.arrivals[0])))
        result.append(Event("pass", 4, 7, 4, "failure", "through_ball"))
        result.append(Event("save", 8, 9, 17, "success", "shot_controlled", {"shot": 99}))
        result.append(next(e for e in result if e.kind == "shot"))
        kinds = {name for name, tick in problems(a, result)}
        self.assertTrue({"duplicate_shot", "duplicate_release", "unpaired_keeper"} <= kinds)

    def test_team_only_stays_unattributed_with_no_timed_impulse(self):
        a = scenario(fixture(first_time=True), goals=(10,))
        result = _events(a, True)
        score, = [e for e in result if e.kind in ("shot", "goal")]
        self.assertEqual((score.reason, score.slot, score.credits), ("team_score_only", None, {}))
        self.assertEqual(problems(a, result), [])

