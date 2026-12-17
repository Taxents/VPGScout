"""Display-only ball or player coordinates must never decide a contest."""
import unittest

import numpy as np

from siege_engine.scouting import contact
from siege_engine.scouting.events import controls
from siege_engine.tests.test_contacts import analyser, example
from siege_engine.tracking.timeline import ABSENT, CAMERA, ESTIMATE, REFERENCE


def _read(track):
    return contact.grounded(track, track.direct, track.contact_blocked, track.boundaries)


class ReferenceContactTests(unittest.TestCase):
    def test_reference_crossing_competing_bodies_is_neither_a_touch_nor_a_contest(self):
        for state in (ABSENT, REFERENCE):
            for disputed in (False, True):
                with self.subTest(state=state, disputed=disputed):
                    t, _ = example()
                    t.source[8, 22] = state
                    if disputed:
                        t.disputes[8] = 1
                    else:
                        t.xy[8, 11] = t.xy[8, 0]+[.15, .12]
                    t.xy[8, 22] = t.xy[8, 0]
                    owner, conflict = _read(t)
                    self.assertEqual(owner[8], -1)
                    self.assertFalse(conflict[8])
                    t.xy[8, 22] = [95., 13.]
                    self.assertEqual(tuple(map(tuple, _read(t))), (tuple(owner), tuple(conflict)))
                    # Unsupported time remains a hard break even without
                    # the old false contest marker.
                    self.assertEqual([(s.first, s.last) for s in controls(t, None)], [(0, 7), (9, 23)])

    def test_real_opponent_and_disputed_or_estimated_players_still_veto(self):
        for state in (CAMERA, ESTIMATE, REFERENCE):
            with self.subTest(state=state):
                t, _ = example()
                t.xy[:, 11] = t.xy[:, 0]+[.12, .12]
                t.source[:, 11] = state
                owner, clash = _read(t)
                if state == REFERENCE:
                    self.assertFalse(clash.any())
                    self.assertTrue((owner == 0).all())
                else:
                    self.assertTrue(clash.all())
                    self.assertTrue((owner == -1).all())
        t, _ = example()
        t.disputes[9] = 1
        owner, clash = _read(t)
        self.assertTrue(clash[9])
        self.assertEqual(owner[9], -1)
        # A previous real rival can veto the next contact even while
        # their own current observation is missing.
        t, _ = example()
        t.xy[7, 11] = t.xy[7, 0]+[.25, 0.]
        t.source[8, 11] = REFERENCE
        t.xy[8, 11] = [104., 67.]
        self.assertTrue(_read(t)[1][8])

    def test_anonymous_controls_survive_independent_renderer_choices(self):
        t, _ = example()
        t.xy[8:11, 11] = t.xy[8:11, 0]
        t.source[8:11, 22] = REFERENCE
        t.source[14:18, 8] = REFERENCE
        snapshots = []
        for point in ([52.5, 34.], [3., 59.], [103., 66.]):
            t.xy[t.source == REFERENCE] = point
            view = analyser(t)
            view.build()
            snapshots.append((tuple(_read(t)[1]), tuple(view.owner), tuple(view.path.states),
                              tuple((s.first, s.last, s.slot) for s in view.spells),
                              tuple((e.kind, e.start, e.end, e.slot) for e in view.events)))
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual(snapshots[0], snapshots[2])


if __name__ == "__main__":
    unittest.main()
