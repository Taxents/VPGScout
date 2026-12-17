"""An airborne arc through a missing apex needs independent supports."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight as flight
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE, ORIGIN, RESTART, SCALE, STOP


def clipped():
    o, t, xy, z = scene(n=18, airborne=True)
    o.ball[5*6:5*12] = 0
    peak = o.radar[9, 0].copy()
    o.radar[6:12] = 0
    o.radar[9, 0] = peak
    o.radar[9, 1, :2] = np.rint(np.array([33., 19.])/SCALE+ORIGIN)
    o.radar[9, 1, 4] = 255
    return o, t, xy, z


def fitted(o, t):
    c = ball.candidates(o, t)
    result = flight.Flights.empty(len(t.pts))
    flight._split_lofts(t, o, c, flight._seeds(c, t),
                        flight._clock_and_pose(t, o, c.group), result)
    return result


class LongLoftTests(unittest.TestCase):
    def test_decoy_at_missing_apex_cannot_be_a_direct_ground_contact(self):
        o, t, xy, z = clipped()
        f = fitted(o, t)
        self.assertTrue(f.depth_gap[6:12].all())
        self.assertTrue((f.slot[6:12] < 0).all())
        self.assertTrue(np.isnan(f.z[6:12]).all())
        self.assertTrue(np.allclose(f.z[[4, 5, 12, 13]], z[[4, 5, 12, 13]], atol=.5))
        ball.recover(t, o, fresh=True)
        self.assertTrue(np.all(t.source[6:12, 22] == ESTIMATE))
        self.assertTrue(np.all((t.disputes[6:12] & (1 << 22)) != 0))
        self.assertTrue(np.all(np.isnan(t.z[6:12])))
        self.assertFalse(np.any(t.flags[6:12] & AIR))
        self.assertLess(np.linalg.norm(t.xy[6:12, 22]-xy[6:12], axis=1).max(), .65)
        self.assertEqual(t.summary()["ball_jumps"], 0)

    def test_no_interior_or_one_sided_witness_means_no_join(self):
        for fault in ("no_interior", "cut", "no_left", "no_right", "missing_clock", "bad_height"):
            o, t, _, _ = clipped()
            if fault == "no_interior":
                o.radar[9, 0] = 0
            if fault == "cut":
                t.flags[8] |= CUT
            if fault == "no_left":
                o.radar[:5] = 0
            if fault == "no_right":
                o.radar[13:] = 0
            if fault == "missing_clock":
                o.pts[1::5] = o.pts[3::5] = np.iinfo(np.int64).min
            if fault == "bad_height":
                o.radar[12:, 0, 1] -= 18
            with self.subTest(fault=fault):
                f = fitted(o, t)
                self.assertFalse(f.depth_gap.any())
                self.assertFalse((f.slot >= 0).any())

    def test_an_independent_flat_ball_contradicts_the_curve(self):
        o, t, _, _ = clipped()
        ground, _, _, _ = scene(n=18, airborne=False)
        o.ball[9*5:10*5] = ground.ball[9*5:10*5]
        f = fitted(o, t)
        self.assertFalse(f.depth_gap.any())
        self.assertFalse((f.slot >= 0).any())

    def test_release_ray_extends_a_measured_arc_but_never_manufactures_contact(self):
        def launch(case):
            o, t, _, z = scene(n=18, airborne=True)
            o.ball[:] = np.roll(o.ball, 15, axis=0)
            o.radar[:] = np.roll(o.radar, 3, axis=0)
            o.ball[:15] = 0
            o.radar[:3] = o.radar[3]
            o.radar[3:7] = 0
            t.flags[:3] |= STOP | RESTART
            if case == "no_setup":
                t.flags[:3] &= 255-STOP-RESTART
            if case == "cut":
                t.flags[3] |= CUT
            if case == "missing":
                o.radar[:3] = 0
            if case == "competing":
                o.ball[5*3+2, 1] = o.ball[5*3+2, 0]
                o.ball[5*3+2, 1, 0] += 14.
            if case == "one_depth":
                o.radar[8:] = 0
            c = ball.candidates(o, t)
            result = flight.Flights.empty(len(t.pts))
            flight._placed_launches(t, o, c, flight._seeds(c, t),
                                    flight._clock_and_pose(t, o, c.group), result)
            return result, z

        f, z = launch("recorded")
        self.assertTrue((f.slot[:4] < 0).all())
        self.assertTrue((f.slot[4:7] == ball.N_IMAGE+ball.N_RADAR).all())
        self.assertTrue(np.allclose(f.z[4:7], z[1:4], atol=.5))
        for fault in ("no_setup", "cut", "missing", "competing", "one_depth"):
            with self.subTest(fault=fault):
                f, _ = launch(fault)
                self.assertFalse((f.slot >= 0).any())


    def test_sparse_fit_can_follow_a_ray_without_adjusting_direct_endpoints(self):
        for cells in (-1, 2, 3):
            with self.subTest(cells=cells):
                o, t, xy, z = scene(n=18, airborne=True)
                o.radar[4, 0, 0] = int(o.radar[4, 0, 0])+cells
                o.radar[13, 0, 0] = int(o.radar[13, 0, 0])-cells
                o.radar[5:13] = 0
                c = ball.candidates(o, t)
                seed = flight._seeds(c, t)
                result = flight.Flights.empty(18)
                flight._sparse(t, o, c, seed, flight._clock_and_pose(t, o, c.group), 10, result)
                if cells == 3:
                    self.assertFalse((result.slot >= 0).any())
                    continue
                ends = np.array([4, 13])
                np.testing.assert_array_equal(result.xy[ends], seed[2][ends, :2])
                np.testing.assert_allclose(result.z[ends], seed[2][ends, 2], atol=2e-6)
                self.assertTrue((result.slot[5:13] == ball.N_IMAGE+ball.N_RADAR).all())
                self.assertLess(float(np.max(abs(result.z[5:13]-z[5:13]))), .12)
                self.assertLess(np.linalg.norm(result.xy[5:13]-xy[5:13], axis=1).max(), .6)
