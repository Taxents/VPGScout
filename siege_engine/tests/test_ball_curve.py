"""An airborne solve needs camera timing and spatially consistent footprints."""
import unittest

import numpy as np

from siege_engine import benchmark_ball
from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_curve, ball_flight
from siege_engine.tracking.timeline import AIR, CUT, ORIGIN, SCALE


def sample(case="clean"):
    obs, track, xy, z = scene(airborne=True)
    # No adjacent measured depth pair in the central interval.
    obs.radar[1::2] = 0
    if case == "single":
        obs.radar[:8] = 0
        obs.radar[9:] = 0
    if case == "clock":
        obs.pts[1::5] = obs.pts[3::5] = np.iinfo(np.int64).min
    if case == "reversed":
        obs.radar[:] = obs.radar[::-1].copy()
    if case == "unseen":
        obs.ball[5*8+1] = obs.ball[5*8+3] = 0
    if case == "split":
        track.flags[[5, 10, 15]] |= CUT
    if case == "two_rays":
        other, _, _, _ = scene(airborne=True, extra_ray=True)
        obs.ball[:] = other.ball
    if case == "floor":
        # A visible unambiguous footprint at that ray defeats an
        # extrapolated elevated interpretation of the same observation.
        rows = np.array([5, 7, 9, 11])
        p = ball.ground(obs.ball[5*rows+2, 0, :2], track.pose(rows))
        obs.radar[rows, 0, :2] = np.rint(p/SCALE+ORIGIN)
        obs.radar[rows, 0, 4] = 255
    return obs, track, xy, z


def propose(obs, track):
    c = ball.candidates(obs, track)
    flight = ball_flight.Flights.empty(len(track.pts))
    fresh = ball_curve.apply(track, obs, c, flight)
    return c, flight, fresh


class BallCurveTests(unittest.TestCase):
    def test_not_every_camera_contour_has_identifiable_depth(self):
        for case in ("single", "clock", "reversed", "split", "two_rays", "floor"):
            with self.subTest(case=case):
                obs, track, _, _ = sample(case)
                _, result, changed = propose(obs, track)
                self.assertFalse(changed.any())
                self.assertFalse(np.isfinite(result.z).any())

    def test_competing_footprints_on_one_ray_do_not_identify_a_path(self):
        obs, t, xy, _ = sample()
        rows = np.arange(2, 17, 2)
        floor = ball.ground(obs.ball[5*rows+2, 0, :2], t.pose(rows))
        lower = floor+.76*(xy[rows]-floor)
        obs.radar[rows, 1, :2] = np.rint(lower/SCALE+ORIGIN)
        obs.radar[rows, 1, 4] = obs.radar[rows, 0, 4]
        _, result, changed = propose(obs, t)
        self.assertFalse(changed.any())
        self.assertFalse(np.isfinite(result.z).any())

    def test_radar_support_between_held_frames_is_an_estimate(self):
        obs, track, xy, z = sample()
        c, result, changed = propose(obs, track)
        self.assertGreaterEqual(changed.sum(), 7)
        self.assertTrue((result.slot[changed] == ball.N_IMAGE+ball.N_RADAR).all())
        self.assertTrue((result.score[changed] < .72).all())
        self.assertLess(np.linalg.norm(result.xy[changed]-xy[changed], axis=1).max(), .9)
        self.assertLess(abs(result.z[changed]-z[changed]).max(), .4)
        rows = np.flatnonzero(changed)
        h, cross = ball.lift(c.ray_world[rows, result.ray[rows]],
                             track.pose(rows), result.xy[rows])
        np.testing.assert_allclose(h, result.z[rows], atol=2e-5)
        self.assertLess(cross.max(), 1e-4)
        ball.recover(track, obs, fresh=True)
        hidden = (np.arange(len(track.pts)) % 2 == 1) & ((track.flags & AIR) != 0)
        self.assertGreaterEqual(hidden.sum(), 4)
        self.assertFalse(track.direct[hidden, 22].any())
        self.assertEqual(track.summary()["ball_jumps"], 0)

    def test_missing_native_phases_do_not_acquire_a_height(self):
        obs, track, _, _ = sample("unseen")
        _, result, changed = propose(obs, track)
        self.assertGreater(changed.sum(), 4)
        self.assertFalse(changed[8])
        self.assertTrue(result.depth_gap[8])
        self.assertTrue(np.isnan(result.z[8]))

    def test_a_lone_displaced_peak_cannot_control_both_flanks(self):
        obs, track, xy, z = sample()
        i = 8
        floor = ball.ground(obs.ball[5*i+2, 0, :2], track.pose(i))
        decoy = floor+.4*(xy[i]-floor)
        obs.radar[i, 0, :2] = np.rint(decoy/SCALE+ORIGIN)
        obs.radar[i, 0, 4] = 205
        c = ball.candidates(obs, track)
        for ambiguous in (False, True):
            with self.subTest(ambiguous=ambiguous):
                out = ball_flight.Flights.empty(len(track.pts))
                slot = ball.N_IMAGE
                out.slot[i] = slot
                out.ray[i] = int(ambiguous)
                out.xy[i] = c.xy[i, slot]
                out.z[i] = c.height[i, 0, 0]
                out.score[i] = .83
                changed = ball_curve.apply(track, obs, c, out)
                if ambiguous:
                    self.assertFalse(changed[i])
                    self.assertEqual(out.slot[i], slot)
                else:
                    self.assertTrue(changed[i])
                    self.assertGreaterEqual(out.slot[i], ball.N_IMAGE+ball.N_RADAR)
                    self.assertLess(np.linalg.norm(out.xy[i]-xy[i]), .8)
                    self.assertLess(abs(out.z[i]-z[i]), .4)

    def test_frozen_alternating_challenge_masks_an_entire_phase(self):
        obs, track, _, _ = scene(airborne=True)
        record = {}
        original = benchmark_ball.assess(track, obs, occlusion="alternating", collect=record)
        repeat = benchmark_ball.assess(track, obs, occlusion="alternating", reference=record["1"])
        self.assertEqual(original, repeat)
        self.assertEqual(original[0]["hidden_hud"], len(track.pts)//2)
        self.assertEqual(original[0]["masked"], 4)
        self.assertEqual(original[0]["within_2_5m"], 4)
        self.assertEqual(original[0]["wrong_flat_direct"], 0)
