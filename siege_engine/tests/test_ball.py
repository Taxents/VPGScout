"""Known trajectories for ball association, projection and phase boundaries."""
import unittest
import numpy as np

from siege_engine.tracking import ball, ball_flight
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def scene(n=18, *, airborne=False, radar=.94, camera=.96, decoy=False, extra_ray=False):
    """Fixed pose and exact 30 Hz clock. Only the image peaks retain height."""
    obs = Observations.empty(1, n, [1, 30], clock="presentation", origin_pts=0)
    obs.live[:] = True
    obs.pts[:] = np.arange(n*5)
    track = Timeline.empty(1, obs.pts[2::5], [1, 30], origin_pts=0)
    track.flags[:] = LIVE | CAMERA_OK
    track.camera[:] = [52.5, 35., .095, .48, .001225, .43]
    times = (obs.pts-2)/30.
    span = (n-1)/6
    xy = np.column_stack((39.+24*times/span, 36.+3.*times/span))
    height = np.maximum(0., 4.*times*(span-times)) if airborne else np.zeros(n*5)
    pose = np.repeat(track.camera, 5, axis=0)
    obs.ball[:, 0, :2] = ball_flight.project(xy, height, pose)
    obs.ball[:, 0, 2] = camera
    if extra_ray:
        alt = np.maximum(0., 3.2*times*(span-times))
        obs.ball[:, 1, :2] = ball_flight.project(xy, alt, pose)
        obs.ball[:, 1, 2] = .94
    centres = xy[2::5]
    obs.radar[:, 0, :2] = np.rint(centres/SCALE + ORIGIN)
    obs.radar[:, 0, 4] = round(255*radar)
    if decoy:
        obs.radar[:, 1, :2] = np.rint(np.array([23., 11.])/SCALE + ORIGIN)
        obs.radar[:, 1, 4] = 255
    return obs, track, centres, height[2::5]



def margin_scene(side=-1):
    obs, track, _, _ = scene(n=20, camera=0., radar=0.)
    obs.radar[:] = 0
    line = 68. if side == 1 else 0.
    foot = np.array([45., line+side*1.3])
    obs.edge_ball = np.zeros((20, 6, 3), np.float32)
    obs.edge_ball[:13, 0, :2] = np.rint(foot/SCALE+ORIGIN)
    obs.edge_ball[:13, 0, 2] = .94
    obs.edge_ball[:, 3] = obs.edge_ball[:, 0]
    obs.bodies[:13, 0, :2] = ball_flight.project(foot, np.array(0.), track.camera[0])
    obs.bodies[:13, 0, 2:4] = [30., .65]
    movement = np.column_stack((46.+np.arange(7), line-side*(.7+1.3*np.arange(7))))
    obs.radar[13:, 0, :2] = np.rint(movement/SCALE+ORIGIN)
    obs.radar[13:, 0, 4] = 250
    return obs, track


def optical_throw(side):
    obs, track, _, _ = scene(n=20, camera=0., radar=0.)
    obs.radar[:] = 0
    feet = np.array([492., 465. if side == 1 else 90.])
    y = ball.ground(feet, track.camera[0])[1]
    track.camera[:, 1] += (68. if side == 1 else 0.)+side*1.3-y
    obs.bodies[:13, 0] = [*feet, 38., .78, 0, 0, 0]
    u = np.maximum(0., (obs.pts-2)/5.-12)
    obs.ball[:, 0, :2] = feet-[0., 32.] + u[:, None]*np.array([12., -side*16.])
    obs.ball[:, 0, 2] = .94
    return obs, track


def visual_arc(offset=0):
    obs, track, _, _ = scene(n=24, radar=0.)
    start, stop = 3, 20
    duration = (stop-start)/6.
    u = np.clip((obs.pts-2)/30.-start/6., 0., duration)
    xy = np.column_stack((39.+24.*u/duration, 36.+3.*u/duration))
    z = 4.*u*(duration-u)
    pose = np.repeat(track.camera, 5, axis=0)
    obs.ball[:, 0, :2] = ball_flight.project(xy, z, pose)
    for t in (start+offset, stop-offset):
        obs.bodies[t, 0, :4] = [*obs.ball[5*t+2, 0, :2], 38., .85]
    return obs, track, xy[2::5], z[2::5]


class BallAssociation(unittest.TestCase):
    def test_perspective_round_trip(self):
        obs, track, xy, z = scene(airborne=True)
        floor = ball.ground(obs.ball[2::5, 0, :2], track.camera)
        height, error = ball.lift(floor, track.camera, xy)
        np.testing.assert_allclose(z, height, atol=1e-4)
        self.assertLess(float(np.max(error)), 1e-4)

    def test_distinct_hud_peaks(self):
        obs, track, *_ = scene()
        obs.radar[:, :6, 0] = [55, 56, 70, 90, 110, 150]
        obs.radar[:, :6, 1] = 78
        obs.radar[:, :6, 4] = [255, 253, 250, 240, 230, 220]
        obs.radar[:, 1, 2] = 192
        c = ball.candidates(obs, track)
        x = c.xy[0, 8:, 0]/SCALE[0]+ORIGIN[0]
        np.testing.assert_allclose(x, [55, 70, 90, 110], atol=.01)
        self.assertAlmostEqual(float(c.conflict[0, 0]), 192/255, places=5)

    def test_numeric_calibration_layout_and_corruption(self):
        from unittest.mock import patch
        from siege_engine.tracking import association as model

        obs, track, *_ = scene()
        _, features = model.features(obs, track, ball.candidates(obs, track))
        p = model.probability(features, model.read())
        self.assertTrue(((p > 0) & (p < 1)).all())
        with self.assertRaises(ValueError):
            model.probability(features[:, :-1], model.read())
        bad = dict(format=2, objective="local-2.5m", features=model.FEATURE_VERSION,
                   layout=[8, 4], baseline=0., feature=[[0]],
                   threshold=[[0.]], values=[[.2, float("nan")]])
        model.read.cache_clear()
        with patch.object(model.json, "loads", return_value=bad):
            with self.assertRaises(ValueError):
                model.read()
        model.read.cache_clear()

    def test_outside_peak_cannot_poison_long_path(self):
        obs, track, expected, _ = scene(n=100, radar=0.)
        track.camera[:, 1] = 26.
        # Put a high-scoring competing ray well outside the feasible field.
        obs.ball[5*50+2, 0, :2] = [480., 46.]
        c = ball.candidates(obs, track)
        self.assertLess(c.xy[50, 0, 1], -2.5)
        self.assertEqual(c.quality[50, 0], 0.)
        ball.recover(track, obs, fresh=True)
        self.assertTrue(track.supported[:, 22].all())
        self.assertFalse(track.direct[50, 22])
        expected[:, 1] -= 9.
        np.testing.assert_allclose(track.xy[:, 22], expected, atol=.02)

    def test_two_sided_flanks_resolve_alternate_hud_path_as_estimates(self):
        obs, track, xy, _ = scene(decoy=True, radar=.86)
        obs.ball[15:80] = 0.
        ball.recover(track, obs, fresh=True)
        self.assertTrue((track.source[3:16, 22] == ESTIMATE).all())
        np.testing.assert_allclose(track.xy[:, 22], xy, atol=.4)

    def test_unresolved_rivals_have_neither_direct_nor_bridge(self):
        obs, track, *_ = scene(decoy=True, radar=.86, camera=0.)
        ball.recover(track, obs, fresh=True)
        self.assertFalse(track.supported[:, 22].any())
        self.assertTrue(((track.disputes & (1 << 22)) != 0).all())

    def test_hud_quarantine_and_absent_exposures(self):
        obs, track, *_ = scene(camera=0.)
        track.meta["misregistered_hud"] = [[0, 10]]
        obs.pts[52] = np.iinfo(np.int64).min
        c = ball.candidates(obs, track)
        self.assertFalse(c.quality[:11].any())
        self.assertTrue((c.quality[11:, 8] > .8).all())
        track.meta["misregistered_hud"] = [[-1, 7]]
        with self.assertRaises(ValueError):
            ball.candidates(obs, track)

    def test_clock_and_phase_barriers(self):
        _, track, *_ = scene()
        track.flags[4:7] |= STOP
        track.flags[7:10] |= RESTART
        track.flags[12] |= CUT
        track.flags[14] = 0
        track.disputes[16] = 1 << 22
        self.assertEqual(list(ball.components(track)), [
            (0, 4), (4, 7), (7, 10), (10, 12), (12, 14), (15, 16), (16, 17), (17, 18)])
        xy = np.array([[[1., 1.]], [[6., 1.]]], np.float32)
        q = np.ones((2, 1))
        self.assertTrue(ball.paths(xy, q, time=np.array([.0, .17])))
        self.assertFalse(ball.paths(xy, q, time=np.array([.0, .05])))

    def test_irregular_gap_cannot_force_infeasible_interpolation(self):
        points = np.array([[[0., 0.]], [[0., 0.]], [[12., 0.]]])
        quality = np.array([[.99], [0.], [.99]])
        self.assertTrue(ball.paths(points, quality, time=[0., .166, .333]))
        self.assertFalse(ball.paths(points, quality, time=[0., .07, .333]))
        with self.assertRaises(ValueError):
            ball.paths(points, quality, time=[0., .2, .2])

    def test_panning_penalty_mark_is_not_a_stationary_ball(self):
        obs, track, *_ = scene(radar=0.)
        track.camera[:, 0] = np.linspace(80., 92., len(track.pts))
        pose = np.repeat(track.camera, 5, axis=0)
        mark = np.tile([94., 34.], (len(obs.pts), 1))
        obs.ball[:, 0, :2] = ball_flight.project(mark, np.zeros(len(obs.pts)), pose)
        ball.recover(track, obs, fresh=True)
        self.assertFalse(track.supported[:, 22].any())

    def test_translucent_panel_needs_actual_motion_and_clear_flanks(self):
        for mode in ("through", "cut", "stationary"):
            with self.subTest(mode=mode):
                obs, track, *_ = scene(radar=0.)
                y = [325, 338, 352, 368, 384, 395, 406, 416, 423,
                     428, 430, 424, 415, 408, 396, 385, 370, 350]
                grid = (obs.pts-2)/5.
                obs.ball[:, 0, 0] = 440+5*grid
                obs.ball[:, 0, 1] = np.interp(grid, np.arange(len(y)), y)
                obs.ball[:, 0, 2] = .99
                if mode == "cut":
                    track.flags[10] |= CUT
                elif mode == "stationary":
                    obs.ball[:, 0, :2] = [480., 430.]
                ball.recover(track, obs, fresh=True)
                if mode == "through":
                    self.assertTrue((track.source[8:12, 22] == ESTIMATE).all())
                    truth = ball.ground(obs.ball[2::5, 0, :2], track.camera)
                    np.testing.assert_allclose(track.xy[:, 22], truth, atol=.1)
                else:
                    self.assertFalse(track.supported[8:12, 22].any())

    def test_archive_recovery_preserves_fixed_evidence(self):
        obs, track, xy, _ = scene()
        keep = np.r_[0:5, 12:18]
        track.source[keep, 22] = CAMERA
        track.xy[keep, 22] = xy[keep]
        before = track.xy.copy()
        ball.recover(track, obs)
        np.testing.assert_array_equal(track.xy[keep], before[keep])
        self.assertFalse(track.direct[5:12, 22].any())
        self.assertTrue(track.supported[5:12, 22].all())
        self.assertFalse((track.flags & (STOP | RESTART)).any())


class BallRepair(unittest.TestCase):
    def test_existing_height_and_sensor_geometry_are_immutable(self):
        from copy import deepcopy
        from siege_engine.tracking.repair import stable

        obs, base, *_ = scene(airborne=True)
        ball.recover(base, obs, fresh=True)
        for field in ("z", "air", "camera", "sigma"):
            with self.subTest(field=field):
                other = deepcopy(base)
                if field == "z":
                    other.z[8] += .5
                elif field == "air":
                    other.flags[8] &= 255-AIR
                elif field == "camera":
                    other.camera[8, 0] += 1.
                else:
                    other.sigma[8, 22] += 1
                with self.assertRaises(ValueError):
                    stable(base, other)

    def test_rollback_of_a_disputed_estimate_also_restores_height(self):
        from copy import deepcopy
        from siege_engine.tracking.repair import stable

        _, base, xy, _ = scene()
        base.disputes[8] |= np.uint32(1 << 22)
        other = deepcopy(base)
        other.xy[7:10, 22] = xy[7:10]
        other.source[7:10, 22] = ESTIMATE
        other.z[7:10] = 2.
        other.flags[7:10] |= AIR
        other.repairs.append([22, 7, 10, 6, 10, 2])
        stable(base, other)
        self.assertFalse(other.supported[:, 22].any())
        self.assertTrue(np.isnan(other.z).all())
        np.testing.assert_array_equal(other.flags, base.flags)
        np.testing.assert_array_equal(other.disputes, base.disputes)
        self.assertEqual(other.repairs, [])


class BallFlight(unittest.TestCase):
    def test_second_hud_peak_matches_selected_ray_and_landing(self):
        obs, track, xy, z = scene(airborne=True, decoy=True)
        c = ball.candidates(obs, track)
        result = ball_flight.proposals(track, obs, c)
        self.assertTrue((result.slot[1:-1] == 9).all())
        ball.recover(track, obs, fresh=True)
        self.assertTrue((track.flags[1:-1] & AIR).all())
        self.assertTrue(np.isnan(track.z[[0, -1]]).all())
        self.assertFalse((track.flags[[0, -1]] & AIR).any())
        np.testing.assert_allclose(track.z[1:-1], z[1:-1], atol=.25)
        np.testing.assert_allclose(track.xy[:, 22], xy, atol=.4)
        self.assertEqual(track.summary()["ball_jumps"], 0)

    def test_different_legacy_track_and_native_exposure_clocks(self):
        obs, track, *_ = scene(airborne=True)
        track.pts = np.arange(len(track.pts), dtype=np.int64)
        track.meta["timebase"] = [1, 6]
        c = ball.candidates(obs, track)
        at, _, available, _ = ball_flight._clock_and_pose(track, obs, c.group)
        self.assertTrue(available[1:-1].all())
        np.testing.assert_allclose(at[7]-track.time[7], [-1/30, 1/30])
        ball.recover(track, obs, fresh=True)
        self.assertGreater(track.z[8], 7.)

    def test_masked_depth_requires_two_real_flanks_and_held_out_phases(self):
        obs, track, xy, z = scene(airborne=True)
        obs.radar[3:15] = 0
        ball.recover(track, obs, fresh=True)
        self.assertTrue((track.source[3:15, 22] == ESTIMATE).all())
        np.testing.assert_allclose(track.xy[3:15, 22], xy[3:15], atol=.45)
        np.testing.assert_allclose(track.z[3:15], z[3:15], atol=.3)
        for missing in ("clock", "image", "cut"):
            with self.subTest(missing=missing):
                obs, track, *_ = scene(airborne=True)
                obs.radar[3:15] = 0
                other = np.arange(len(obs.pts)) % 5 != 2
                if missing == "clock":
                    obs.pts[other] = np.iinfo(np.int64).min
                elif missing == "image":
                    obs.ball[other] = 0
                else:
                    track.flags[9] |= CUT
                ball.recover(track, obs, fresh=True)
                self.assertTrue(np.isnan(track.z[3:15]).all())

    def test_missing_radar_and_failed_arc_cannot_revert_to_camera_floor(self):
        obs, track, *_ = scene(airborne=True)
        obs.radar[5:12] = 0
        # The intervening exposures are absent, so the high-camera arc
        # deliberately cannot pass independent validation.
        obs.ball[np.arange(len(obs.pts)) % 5 != 2] = 0.
        ball.recover(track, obs, fresh=True)
        self.assertFalse(track.direct[5:12, 22].any())
        self.assertTrue(np.isnan(track.z[5:12]).all())
        self.assertTrue((track.disputes[5:12] & (1 << 22)).all())

    def test_unmeasured_height_is_not_a_landing(self):
        obs, track, *_ = scene(airborne=True)
        obs.ball[5*8+2] = 0.
        ball.recover(track, obs, fresh=True)
        self.assertTrue(np.isnan(track.z[8]))
        self.assertFalse(track.flags[8] & AIR)
        self.assertFalse(track.direct[8, 22])
        self.assertTrue(track.disputes[8] & (1 << 22))

    def test_height_gap_with_no_sensors_cannot_enable_contact(self):
        obs, track, *_ = scene(airborne=True)
        obs.ball[5*8+2] = 0.
        obs.radar[8] = 0
        ball.recover(track, obs, fresh=True)
        self.assertFalse(track.direct[8, 22])
        self.assertTrue(np.isnan(track.z[8]))
        self.assertTrue(track.disputes[8] & (1 << 22))

    def test_visible_kick_and_landing_bound_an_estimated_arc(self):
        obs, track, xy, z = visual_arc()
        ball.recover(track, obs, fresh=True)
        middle = slice(4, 20)
        self.assertTrue((track.source[middle, 22] == ESTIMATE).all())
        np.testing.assert_allclose(track.xy[middle, 22], xy[middle], atol=.2)
        np.testing.assert_allclose(track.z[middle], z[middle], atol=.2)
        # Image overlap with a player's foot during smooth flight is not
        # a measured release or landing. There is deliberately no HUD.
        obs, track, *_ = visual_arc(offset=1)
        ball.recover(track, obs, fresh=True)
        self.assertTrue(np.isnan(track.z).all())
        self.assertFalse(track.direct[middle, 22].any())

    def test_alternate_ray_cannot_assign_height_to_ground(self):
        obs, track, xy, _ = scene()
        z = np.sin(np.linspace(0., np.pi, len(xy)))*8.
        obs.ball[2::5, 1, :2] = ball_flight.project(xy, z, track.camera)
        obs.ball[2::5, 1, 2] = .86
        ball.recover(track, obs, fresh=True)
        self.assertTrue(np.isnan(track.z).all())
        np.testing.assert_allclose(track.xy[:, 22], xy, atol=.4)

    def test_tied_depth_and_monocular_arc_are_not_ground_contacts(self):
        for config in (dict(extra_ray=True), dict(radar=0.)):
            with self.subTest(config=config):
                obs, track, *_ = scene(airborne=True, **config)
                ball.recover(track, obs, fresh=True)
                self.assertFalse(track.direct[6:12, 22].any())
                self.assertTrue(np.isnan(track.z[6:12]).all())
                self.assertTrue((track.disputes[6:12] & (1 << 22)).all())


class BallRestart(unittest.TestCase):
    def test_touchline_hold_requires_body_and_inward_release(self):
        for side in (-1, 1):
            with self.subTest(side=side):
                obs, track = margin_scene(side)
                old = track.live.copy()
                ball.recover(track, obs, fresh=True)
                self.assertTrue((track.flags[:13] & STOP).all())
                self.assertTrue((track.flags[:13] & RESTART).all())
                self.assertFalse((track.flags[13:] & (STOP | RESTART)).any())
                self.assertTrue((track.source[:13, 22] == ESTIMATE).all())
                np.testing.assert_array_equal(track.live, old)
        for failure in ("body", "release", "shift", "already_supported"):
            with self.subTest(failure=failure):
                obs, track = margin_scene()
                if failure == "body":
                    obs.bodies[:] = 0
                elif failure == "release":
                    obs.radar[:] = 0
                elif failure == "shift":
                    track.meta["misregistered_hud"] = [[0, 13]]
                else:
                    track.source[5, 22] = RADAR
                    track.xy[5, 22] = [59., 32.]
                ball.recover(track, obs, fresh=True)
                self.assertFalse((track.flags & (STOP | RESTART)).any())
                if failure == "already_supported":
                    self.assertEqual(track.source[5, 22], RADAR)
                    np.testing.assert_array_equal(track.xy[5, 22], [59., 32.])

    def test_offset_margin_uses_observed_feet_instead_of_clipping(self):
        for body in (True, False):
            with self.subTest(body=body):
                obs, track = margin_scene(-1)
                obs.edge_ball[:13, [0, 3], 1] = 6.
                if not body:
                    obs.bodies[:] = 0.
                ball.recover(track, obs, fresh=True)
                self.assertEqual(bool((track.flags[:13] & RESTART).all()), body)
                if body:
                    np.testing.assert_allclose(track.xy[:13, 22, 1], -1.3, atol=.05)

    def test_optical_release_needs_real_native_exposures(self):
        for side in (-1, 1):
            for native in (True, False):
                with self.subTest(side=side, native=native):
                    obs, track = optical_throw(side)
                    if not native:
                        obs.ball[np.arange(len(obs.pts)) % 5 != 2] = 0.
                    ball.recover(track, obs, fresh=True)
                    self.assertEqual(bool((track.flags[:13] & RESTART).all()), native)
                    if native:
                        self.assertTrue((track.source[:13, 22] == ESTIMATE).all())

    def test_shielding_is_not_a_set_piece(self):
        for distance in (.5, 3.):
            with self.subTest(distance=distance):
                obs, track, *_ = scene(n=19, camera=0.)
                placed = np.tile([47., 34.], (19, 1))
                placed[13:, 0] += 1.4*np.arange(1, 7)
                obs.radar[:, 0, :2] = np.rint(placed/SCALE+ORIGIN)
                track.source[:, 0] = CAMERA
                track.xy[:, 0] = [47.-distance, 34.]
                track.xy[13:, 0] = [46.4, 34.]
                ball.recover(track, obs, fresh=True)
                self.assertEqual(bool((track.flags[:13] & STOP).all()), distance > 2.)


if __name__ == "__main__":
    unittest.main()

