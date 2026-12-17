"""Prevent accidental geometric locks on a non-broadcast camera."""
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import ball, viewpoint
from siege_engine.tracking.timeline import CAMERA_OK, ORIGIN, SCALE


class Viewpoint(unittest.TestCase):
    def setUp(self):
        track, obs = fixture(145)
        self.at = 83
        camera = np.array([53., 32., .084, .7, .001218, .43])
        track.camera[self.at] = camera
        track.flags[self.at] |= CAMERA_OK
        seven = np.array([[145., 180.], [260., 275.], [400., 340.], [610., 205.],
                          [755., 350.], [840., 145.], [485., 285.]])
        obs.bodies[:, :7, :2] = seven
        obs.bodies[:, :7, 2] = 34.
        obs.bodies[:, :7, 3] = .94
        obs.radar[:, :7, :2] = np.rint(ball.ground(seven, camera)/SCALE+ORIGIN)
        obs.radar[:, :7, 2] = 240
        self.x, self.o = track, obs

    def test_isolated_fit_with_realistic_scale_is_retained(self):
        t = np.array([self.at])
        self.assertEqual(viewpoint.physical_pairs(self.o, self.x.camera, t)[self.at], 7)
        self.assertFalse(viewpoint.quarantine(self.x, self.o).any())
        self.assertTrue(self.x.flags[self.at] & CAMERA_OK)

    def test_implausible_silhouette_alignments_cannot_supply_a_camera(self):
        self.o.bodies[:, :7, 2] = 12.
        radar = self.o.radar.copy()
        bad = viewpoint.quarantine(self.x, self.o)
        self.assertEqual(np.flatnonzero(bad).tolist(), [self.at])
        self.assertFalse(self.x.flags[self.at] & CAMERA_OK)
        self.assertTrue(np.isnan(self.x.camera[self.at]).all())
        np.testing.assert_array_equal(self.o.radar, radar)

    def test_two_feet_sharing_one_dot_cannot_supply_two_matches(self):
        self.o.bodies[:, 1] = self.o.bodies[:, 0]
        self.assertTrue(viewpoint.unsuitable(self.x, self.o)[self.at])

    def test_demand_simultaneous_opportunities_and_preserve_field_evidence(self):
        self.o.bodies[:, :7, 2] = 12.
        field = np.zeros(145, bool)
        field[80:82] = True
        self.assertFalse(viewpoint.unsuitable(self.x, self.o, field).any())
        self.x.meta["misregistered_hud"] = [[0, 60]]
        self.assertFalse(viewpoint.unsuitable(self.x, self.o).any())
        self.x.meta.pop("misregistered_hud")
        self.o.radar[:60] = 0
        self.assertFalse(viewpoint.unsuitable(self.x, self.o).any())

    def static_run(self):
        x, o = self.x, self.o
        # The surrounding broadcast fits are real. The brief fit in the
        # middle cannot explain the many measured feet in the static view.
        x.camera[:55] = x.camera[self.at]
        x.camera[110:] = x.camera[self.at]
        x.camera[self.at:self.at+3] = x.camera[self.at]
        x.flags[np.isfinite(x.camera[:, 0])] |= CAMERA_OK
        o.bodies[self.at:self.at+3, 4:7, 2] = 12.
        o.motion = np.tile(np.array([.1, 0, 24, .3], np.float32), (len(x.pts), 1))
        return x, o

    def test_static_shot_rejects_an_isolated_unsubstantiated_lock(self):
        x, o = self.static_run()
        bad = viewpoint.quarantine(x, o)
        np.testing.assert_array_equal(np.flatnonzero(bad), np.arange(self.at, self.at+3))
        self.assertTrue(np.isnan(x.camera[bad]).all())
        self.assertTrue((x.flags[:55] & CAMERA_OK).all())

    def test_keep_pose_with_independent_support_or_no_temporal_control(self):
        from siege_engine.tracking.timeline import CUT

        x, o = self.static_run()
        field = np.zeros(len(x.pts), bool)
        field[self.at+1] = True
        self.assertFalse(viewpoint.unsuitable(x, o, field).any())
        o.motion[:, 0] = 8.
        self.assertFalse(viewpoint.unsuitable(x, o).any())
        o.motion[:, 0] = .1
        x.flags[self.at] |= CUT
        self.assertFalse(viewpoint.unsuitable(x, o).any())
        x.flags[self.at] &= np.uint8(255-CUT)
        o.bodies[self.at+1, 4, 2] = 34.
        self.assertFalse(viewpoint.unsuitable(x, o).any())

    def test_local_window_has_no_wraparound_or_off_by_one(self):
        votes = np.zeros(11, bool)
        votes[[0, 6, 10]] = True
        np.testing.assert_array_equal(viewpoint.local_count(votes, 2),
                                      [1, 1, 1, 0, 1, 1, 1, 1, 2, 1, 1])


if __name__ == '__main__':
    unittest.main()
