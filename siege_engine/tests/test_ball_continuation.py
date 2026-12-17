"""An air-to-floor splice needs evidence on both sides of the transition."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_continuation as continuation, ball_flight as f
from siege_engine.tracking.timeline import CUT, ORIGIN, SCALE


def ascent(case):
    obs, track, truth, z = scene(n=18, airborne=True)
    obs.radar[9:] = 0
    if case in ("supported", "cut", "no_history", "no_native"):
        obs.radar[11, 0, :2] = np.rint(truth[11]/SCALE+ORIGIN)
        obs.radar[11, 0, 4] = 252
    if case == "cut":
        track.flags[9] |= CUT
    if case == "no_native":
        obs.pts[1::5] = obs.pts[3::5] = np.iinfo(np.int64).min
    if case == "flat":
        point = ball.ground(obs.ball[9*5+2, 0, :2], track.camera[9])
        obs.radar[9, 0, :2] = np.rint(point/SCALE+ORIGIN)
        obs.radar[9, 0, 4] = 255
    c = ball.candidates(obs, track)
    held = f._clock_and_pose(track, obs, c.group)
    seed = f._seeds(c, track)
    result = f.Flights.empty(18)
    seen = np.arange(2, 9)
    result.xy[seen] = truth[seen]
    result.z[seen] = z[seen]
    result.ray[seen] = seed[0][seen]
    result.slot[seen] = ball.N_RADAR+ball.N_IMAGE
    if case != "no_history":
        result.slot[[2, 8]] = ball.N_IMAGE
    continuation.extend(track, obs, c, seed, held, result)
    continuation.question(track, c, result)
    return result, z


class FlightContinuationTests(unittest.TestCase):
    def test_graph_cannot_skip_a_confirmed_height_and_insert_a_chord(self):
        points = np.array([[[0., 0.]], [[1., 0.]], [[25., 0.]], [[3., 0.]], [[4., 0.]]])
        q = np.ones((5, 1))
        free = ball.paths(points, q)
        self.assertTrue(any(path[0][0] < 2 < path[-1][0] for path in free))
        required = np.array([False, False, True, False, False])
        guarded = ball.paths(points, q, protected=required)
        self.assertEqual(len(guarded), 2)
        self.assertFalse(any(path[0][0] < 2 < path[-1][0] for path in guarded))

    def test_extension_needs_an_observed_depth_on_each_side(self):
        result, z = ascent("supported")
        self.assertTrue((result.slot[9:11] == ball.N_RADAR+ball.N_IMAGE).all())
        self.assertEqual(result.slot[11], ball.N_IMAGE)
        np.testing.assert_allclose(result.z[9:12], z[9:12], atol=.5)
        for case in ("cut", "no_history", "no_native", "no_next"):
            with self.subTest(case=case):
                result, _ = ascent(case)
                self.assertTrue((result.slot[9:] < 0).all())
                self.assertTrue(np.isnan(result.z[9:]).all())

    def test_depth_veto_never_generates_a_location_or_crosses_a_real_landing(self):
        lost, _ = ascent("no_next")
        self.assertTrue(lost.depth_gap[9:11].all())
        self.assertTrue(lost.uncertainty[9:11].all())
        self.assertTrue(np.isnan(lost.xy[9:]).all())
        for case in ("cut", "flat"):
            with self.subTest(case=case):
                result, _ = ascent(case)
                self.assertFalse(result.depth_gap[9:].any())

    def test_isolated_depth_spike_inside_a_longer_loft_is_withheld(self):
        o, t, xy, z = scene(airborne=True)
        c = ball.candidates(o, t)
        result = f.Flights.empty(len(z))
        result.slot[3:15] = ball.N_IMAGE
        result.xy[3:15] = xy[3:15]
        result.z[3:15] = z[3:15]
        result.anchors[3:15] = [3, 14]
        result.anchors[8] = [8, 14]
        result.xy[8, 1] += 7.5
        result.z[8] += 2.4
        continuation.reconcile(t, c, result)
        self.assertEqual(result.slot[8], -1)
        self.assertTrue(result.depth_gap[8] and result.uncertainty[8].all())
        self.assertTrue(np.isnan(result.z[8]))
        self.assertEqual(result.slot[7], ball.N_IMAGE)
        self.assertEqual(result.slot[9], ball.N_IMAGE)

    def test_a_partial_hud_outage_cannot_turn_three_depth_pairs_into_flat_ground(self):
        for fault in ("none", "cut", "matched", "too_few"):
            with self.subTest(fault=fault):
                o, t, _, _ = scene(airborne=True)
                o.radar[:3] = 0
                o.radar[6:] = 0
                if fault == "cut":
                    t.flags[6] |= CUT
                if fault == "too_few":
                    o.radar[3] = 0
                if fault == "matched":
                    flat = ball.ground(o.ball[5*6+2, 0, :2], t.camera[6])
                    o.radar[6, 0, :2] = np.rint(flat/SCALE+ORIGIN)
                    o.radar[6, 0, 4] = 255
                c = ball.candidates(o, t)
                result = f.Flights.empty(18)
                continuation.unresolved_depth(t, c, f._seeds(c, t), result)
                self.assertEqual(bool(result.depth_gap[6:9].all()), fault == "none")
                self.assertTrue(np.isnan(result.z).all())

    def test_two_independent_ground_matches_contradict_a_high_projection(self):
        o, t, _, _ = scene(airborne=True)
        o.radar[5:13] = 0
        for k in (7, 9):
            flat = ball.ground(o.ball[5*k+2, 0, :2], t.camera[k])
            o.radar[k, 0, :2] = np.rint(flat/SCALE+ORIGIN)
            o.radar[k, 0, 4] = 255
        c = ball.candidates(o, t)
        result = f.Flights.empty(18)
        f._sparse(t, o, c, f._seeds(c, t), f._clock_and_pose(t, o, c.group), 10, result)
        self.assertTrue((result.slot[5:13] < 0).all())

    def test_isolated_hud_has_no_landing_or_height_credit_between_two_high_points(self):
        for fault in ("none", "cut", "matched", "weak", "different_clock"):
            with self.subTest(fault=fault):
                o, t, xy, z = scene(airborne=True)
                o.ball[5*8+2] = 0.
                if fault == "matched":
                    flat = ball.ground(o.ball[5*8+1, 0, :2], t.camera[8])
                    o.ball[5*8+2, 0] = o.ball[5*8+1, 0]
                    o.radar[8, 0, :2] = np.rint(flat/SCALE+ORIGIN)
                    o.radar[8, 0, 4] = 255
                if fault == "cut":
                    t.flags[8] |= CUT
                if fault == "weak":
                    o.radar[10:] = 0
                if fault == "different_clock":
                    t.pts[:] = np.arange(len(t.pts))*100
                c = ball.candidates(o, t)
                result = f.Flights.empty(18)
                result.slot[7] = ball.N_IMAGE
                result.xy[7] = xy[7]
                result.z[7] = z[7]
                continuation.between(t, c, f._seeds(c, t), result)
                self.assertEqual(bool(result.uncertainty[8].all()), fault == "none")
                self.assertEqual(result.slot[8], -1)
                self.assertTrue(np.isnan(result.z[8]))
                self.assertTrue(np.isnan(result.xy[8]).all())
