"""One-pass shirt veto, protected camera ownership and crossing barriers."""
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import anonymous, officials
from siege_engine.tracking.timeline import CAMERA, CUT, ORIGIN, RADAR, SCALE


class RecurringShirt(unittest.TestCase):
    def setUp(self):
        n = 127
        track, obs = fixture(n)
        track.camera[:] = [52, 34, .0845, .52, .001225, .43]
        obs.markers = np.zeros_like(obs.bodies)
        # Both teams complete. The unmarked body at midfield has no dot.
        for side in (0, 1):
            ids = side*11+np.arange(11)
            x = 15.+7.*np.arange(11)
            y = np.full_like(x, 15.+38.*side)
            obs.radar[:, ids, :2] = np.rint(np.c_[x,y]/SCALE+ORIGIN)
            obs.radar[:, ids, side+2] = 240
        foot = np.zeros((n, 32, 2), np.float32)
        foot[:, 0] = np.c_[39.+.1*np.arange(n), np.full(n, 34.)]
        foot[:, 1] = [22., 15.]
        obs.bodies[:, :2, 3] = .94
        good = obs.bodies[:, :, 3] > .34
        shirt = np.where(good, 0, -1).astype(np.int8)
        kit = shirt.copy()
        colour = np.zeros((n, 32, 3), np.float32)
        colour[:, 0] = [120., 150., 111.]
        colour[:, 1] = [80., 110., 123.]
        self.track, self.obs = track, obs
        self.xy, self.good = foot, good
        self.shirt, self.kit, self.lab = shirt, kit, colour

    def detect(self):
        result = officials.measured(self.track, self.obs, self.xy, self.good,
                                    self.obs.radar, self.shirt, self.kit, self.lab)
        return [] if result is None else result[0].tolist()

    def test_only_earlier_colours_vote(self):
        colour = self.lab.copy()
        self.assertEqual(self.detect(), list(range(120, 127)))
        np.testing.assert_array_equal(self.lab, colour)
        self.good[:120, 0] = False
        self.assertFalse(self.detect())

    def test_player_colour_and_missing_positive_atlas_abstain(self):
        self.lab[:, 1] = self.lab[:, 0]
        self.assertFalse(self.detect())
        self.good[:, 1] = False
        self.assertFalse(self.detect())

    def test_pointer_and_even_a_faint_radar_witness_interrupt_the_run(self):
        self.obs.markers[123, 0, 3] = .72
        self.assertFalse(self.detect())
        self.obs.markers[123, 0, 3] = .0
        self.obs.radar[123, 24, :2] = np.rint(self.xy[123, 0]/SCALE+ORIGIN)
        self.obs.radar[123, 24, 2] = 99
        self.assertFalse(self.detect())

    def test_a_cut_or_crowded_body_breaks_the_track(self):
        self.track.flags[123] |= CUT
        self.assertFalse(self.detect())
        self.track.flags[123] &= np.uint8(255-CUT)
        self.good[123, 2] = True
        self.xy[123, 2] = self.xy[123, 0]+[1., .2]
        self.assertFalse(self.detect())

    def test_protect_goalkeeper_and_require_distinct_team_symbols(self):
        self.kit[:, 0] = 2
        self.assertFalse(self.detect())
        self.kit[:, 0] = 0
        self.obs.radar[:, 2, :2] = self.obs.radar[:, 1, :2]
        self.assertFalse(self.detect())

    def test_no_markers_sensor_does_not_imply_absence_of_pointers(self):
        self.obs.markers = None
        self.assertFalse(self.detect())


class ExactVeto(unittest.TestCase):
    def setUp(self):
        self.track, _ = fixture(12)
        self.track.xy[:, 0] = np.c_[20.+.2*np.arange(12), np.full(12, 31.)]
        self.track.source[:, 0] = CAMERA
        self.track.sigma[:, 0] = 5

    def veto(self, slot, ticks, side):
        t = np.asarray(ticks)
        return officials.quarantine(self.track, (t, self.track.xy[t,slot],
                                                  np.full(len(t), side)))

    def test_no_team_or_sensor_substitution(self):
        self.track.source[4, 0] = RADAR
        self.assertIsNone(self.veto(0, [4], 0))
        self.assertIsNone(self.veto(0, [5], 1))
        self.track.xy[6, 1] = self.track.xy[6, 0]
        self.track.source[6, 1] = CAMERA
        self.assertIsNone(self.veto(0, [6], 0))
        self.assertTrue(self.track.direct[:, 0].all())

    def test_interpolation_and_extrapolation_cannot_recreate_an_official(self):
        self.track.source[3, 0] = 0
        self.track.xy[3, 0] = np.nan
        self.track.source[10:, 0] = 0
        self.track.xy[10:, 0] = np.nan
        self.track.source[:, 22] = RADAR
        self.track.xy[:, 22] = [20., 30.]
        self.track.sigma[:, 22] = 4
        dropped = self.veto(0, [4, 9], 0)
        anonymous.complete(self.track, withheld=dropped)
        self.assertFalse(self.track.supported[[3, 4, 9, 10, 11], 0].any())
        self.assertTrue(self.track.direct[:, 22].all())
        self.assertTrue(np.all(self.track.disputes[[4, 9]] & 1))
        self.assertEqual(self.track.summary()['player_jumps'], 0)

    def test_nearby_teammate_reentry_remains_anonymous_inside_one_shot(self):
        self.track.xy[[3, 7], 1] = self.track.xy[[3, 7], 0]+[.4, .2]
        self.track.source[[3, 7], 1] = RADAR
        self.track.flags[8] |= CUT
        self.veto(0, [3, 4, 5, 6, 7], 0)
        self.assertTrue(self.track.disputes[3] & 2)
        self.assertTrue(self.track.disputes[2] & 1)
        self.assertFalse(self.track.disputes[7] & 2)
        self.assertFalse(self.track.disputes[8] & 1)


if __name__ == '__main__':
    unittest.main()
