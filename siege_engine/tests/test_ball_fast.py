"""Short rapid ball flight control cases sampled on the original camera clock."""
import unittest

import numpy as np

from siege_engine.tracking import ball, ball_fast, ball_flight
from siege_engine.tracking.timeline import (
    AIR, CAMERA_OK, CUT, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def rapid(*, n=14, start=3, launch=False, tail=0, step=1, variable=False):
    obs = Observations.empty(1, n, [1, 30000], clock="presentation", origin_pts=0)
    obs.live[:] = True
    obs.pts[:] = np.arange(n*5)*1000
    if variable:
        obs.pts[:] += np.round(125*np.sin(np.arange(n*5)*.8)).astype(np.int64)
    tr = Timeline.empty(1, obs.pts[2::5], [1, 30000], origin_pts=0)
    tr.flags[:] = LIVE | CAMERA_OK
    tr.camera[:] = [52.5, 35., .095, .48, .001225, .43]
    i = np.arange(n*5)
    first, last = 5*start+2, 5*(start+2)+2
    dt = (obs.pts-obs.pts[first])/30000.
    x = 47.+22.*dt
    xy = np.column_stack((x, 32.+3.*dt))
    z = 1.5+(9. if launch else 1.8)*dt-4.8*dt**2
    visible = (i >= first) & (i <= last+tail*5+2)
    if not tail:
        visible &= i <= last
    pose = np.repeat(tr.camera, 5, axis=0)
    obs.ball[visible, 2, :2] = ball_flight.project(xy[visible], z[visible], pose[visible])
    obs.ball[visible, 2, 2] = .98
    rows = np.arange(start, start+3, step)
    obs.radar[rows, 3, :2] = np.rint(xy[rows*5+2]/SCALE+ORIGIN)
    obs.radar[rows, 3, 4] = 248
    return tr, obs, rows, xy[2::5], z[2::5]


class RapidBallTests(unittest.TestCase):
    def test_subsecond_flight_needs_both_sensors_and_exact_peak(self):
        for variable in (False, True):
            tr, obs, rows, xy, z = rapid(variable=variable)
            c = ball.candidates(obs, tr)
            t, j, k = ball_fast.windows(tr, obs, c)
            np.testing.assert_array_equal(t, [rows])
            np.testing.assert_array_equal(j, [[2]*3])
            np.testing.assert_array_equal(k, [[8]*3])
            ball.recover(tr, obs, fresh=True)
            actual = tr.xy[rows, 22]
            np.testing.assert_allclose(actual, c.xy[rows, 8], atol=1e-4)
            self.assertTrue(((tr.flags[rows] & AIR) != 0).all())
            self.assertTrue((abs(tr.z[rows]-z[rows]) < .2).all())
            self.assertFalse(tr.summary()["ball_jumps"])

    def test_centre_only_or_one_missing_depth_pair_stays_unconfirmed(self):
        tr, obs, _, _, _ = rapid()
        obs.ball[np.arange(len(obs.ball))%5 != 2] = 0.
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))
        tr, obs, _, _, _ = rapid(step=2)
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))

    def test_candidate_cannot_bridge_cuts_or_restarts(self):
        for barrier in (CUT, STOP, RESTART, PHASE):
            tr, obs, rows, _, _ = rapid()
            tr.flags[rows[1]] |= barrier
            self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))

    def test_competing_measured_depth_and_a_wrong_native_crop_veto(self):
        tr, obs, rows, xy, _ = rapid()
        # A nearby alternative at a materially greater height on the same ray.
        c = ball.candidates(obs, tr)
        ray = c.ray_world[rows, 2]
        centre, height = ball.camera_origin(tr.camera[rows])
        candidate = ray+(centre-ray)*3.2/height[:, None]
        obs.radar[rows, 4, :2] = np.rint(candidate/SCALE+ORIGIN)
        obs.radar[rows, 4, 4] = 248
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))
        tr, obs, rows, xy, _ = rapid()
        phase = np.arange(len(obs.ball))%5 != 2
        obs.ball[phase, 2, 1] += 36.
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))

    def test_existing_evidence_and_overlapping_confirmed_arcs_are_immutable(self):
        tr, obs, rows, xy, _ = rapid()
        c = ball.candidates(obs, tr)
        result = ball_flight.Flights.empty(len(tr.flags))
        result.slot[rows[1]] = 10
        result.xy[rows[1]] = [30., 10.]
        self.assertFalse(ball_fast.seed(tr, obs, c, result).any())
        self.assertEqual(result.slot[rows[1]], 10)
        result = ball_flight.Flights.empty(len(tr.flags))
        tr.source[rows[1], 22] = RADAR
        tr.xy[rows[1], 22] = xy[rows[1]]
        self.assertFalse(ball_fast.seed(tr, obs, c, result).any())

    def test_repeated_timestamps_do_not_supply_independent_witnesses(self):
        tr, obs, rows, _, _ = rapid()
        a = 5*rows[0]+2
        obs.pts[a+1:a+5] = obs.pts[a+1]
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))

    def test_real_following_rays_can_confirm_a_short_optical_tail(self):
        tr, obs, rows, xy, z = rapid(launch=True, tail=4)
        ball.recover(tr, obs, fresh=True)
        after = np.arange(rows[-1]+1, rows[-1]+5)
        self.assertGreaterEqual(np.isfinite(tr.z[after]).sum(), 2)
        high = after[np.isfinite(tr.z[after])]
        self.assertTrue((np.linalg.norm(tr.xy[high, 22]-xy[high], axis=1) < 1.6).all())
        self.assertFalse(tr.direct[high, 22].any())
        self.assertTrue((abs(tr.z[high]-z[high]) < .75).all())
        self.assertTrue(np.isnan(tr.z[after[-1]+1:]).all())

    def test_short_high_speed_departure_never_promotes_a_ground_decoy(self):
        tr, obs, rows, xy, z = rapid()
        far = [312., 245., .99]
        obs.ball[5*rows[-1]+3:5*rows[-1]+8, 0] = far
        ball.recover(tr, obs, fresh=True)
        t = rows[-1]+1
        self.assertFalse(tr.direct[t, 22])
        self.assertTrue(np.isfinite(tr.z[rows]).all())

    def test_blind_side_benchmark_replays_identical_measurements(self):
        from siege_engine import benchmark_ball

        tr, obs, rows, xy, _ = rapid(n=18, launch=True, tail=6)
        after = np.arange(rows[-1]+1, rows[-1]+7)
        obs.radar[after, 3, :2] = np.rint(xy[after]/SCALE+ORIGIN)
        obs.radar[after, 3, 4] = 250
        snapshot = obs.radar.copy()
        collected = {}
        counts, dx, dz = benchmark_ball.assess(tr, obs, collect=collected, occlusion="rapid")
        frozen = collected["1"]
        self.assertGreaterEqual(counts["masked"], 2)
        self.assertGreaterEqual(counts["within_xyz"], 2)
        self.assertFalse(counts["wrong_flat_direct"])
        args = dict(reference=frozen, occlusion="rapid")
        self.assertEqual((counts, dx, dz), benchmark_ball.assess(tr, obs, **args))
        np.testing.assert_array_equal(snapshot, obs.radar)
        for key in ("rows", "hidden", "windows"):
            with self.assertRaises(ValueError):
                benchmark_ball.assess(tr, obs, reference={**frozen, key: []}, occlusion="rapid")
        obs.radar[after[0], 3, 4] = 249
        with self.assertRaisesRegex(ValueError, "different inputs"):
            benchmark_ball.assess(tr, obs, **args)

    def test_a_camera_only_climb_cannot_become_direct_after_three_missing_depths(self):
        tr, obs, rows, _, _ = rapid(launch=True, tail=6)
        c = ball.candidates(obs, tr)
        result = ball_flight.Flights.empty(len(tr.flags))
        result.slot[rows] = 8
        result.ray[rows] = 2
        result.xy[rows] = c.xy[rows, 8]
        result.z[rows] = c.height[rows, 0, 2]
        after = np.arange(rows[-1]+1, rows[-1]+7)
        ball_fast.unresolved(tr, obs, c, result)
        self.assertTrue(result.depth_gap[after[3]])
        self.assertTrue(result.uncertainty[after[3]].all())
        self.assertTrue((result.slot[after] < 0).all())
        self.assertFalse(np.isfinite(result.xy[after]).any())

    def test_inconsistent_source_cadence_rejected_even_when_phases_are_ordered(self):
        tr, obs, *_ = rapid()
        obs.pts *= 2
        self.assertFalse(len(ball_fast.windows(tr, obs, ball.candidates(obs, tr))[0]))

    def test_disagreeing_optical_tails_cannot_settle_depth_by_iteration_order(self):
        from siege_engine.tracking import ball_optical

        tr, obs, rows, *_ = rapid(launch=True, tail=4)
        c = ball.candidates(obs, tr)
        tails = np.array([6, 7])
        z, rays = np.array([3., 4.]), np.array([2, 2])
        paths = [(tails, rows, np.array([[63., 33.], [65., 33.]]), z, rays),
                 (tails, rows, np.array([[64., 37.], [66., 37.]]), z+1., rays)]
        for order in (paths, paths[::-1]):
            result = ball_flight.Flights.empty(len(tr.flags))
            ball_optical.merge(c, result, order)
            self.assertTrue(result.depth_gap[tails].all())
            self.assertTrue((result.slot[tails] < 0).all())
            self.assertFalse(np.isfinite(result.z[tails]).any())
