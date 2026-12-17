"""Independent goal surveys, single-pass angular registration and genuine resets."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import ball, field, formations, geometry, pan, registration, survey
from siege_engine.tracking.timeline import CAMERA_OK, CUT, LIVE, ORIGIN, SCALE


def view(sign=-1, *, angle=None):
    """Project the two nested pitch rectangles with an independent pinhole inverse."""
    centre = np.array([52.5+42*sign, 38.5])
    angle = sign*.078 if angle is None else angle
    scale, ratio, k = .071, .505, .023
    lines = np.array([[0, 9.5, 0, 54.5], [5.5, 24.84, 5.5, 43.16],
                      [16.5, 13.84, 16.5, 54.16],
                      [1, 13.84, 16.5, 13.84], [1, 54.16, 16.5, 54.16],
                      [0, 24.84, 5.5, 24.84], [0, 43.16, 5.5, 43.16]])
    xy = lines.reshape(-1, 2).copy()
    if sign > 0:
        xy[:, 0] = 105.-xy[:, 0]
    dx, dy = (xy-centre).T
    c, s = np.cos(angle), np.sin(angle)
    ray = np.c_[c*dx+s*dy, c*dy-s*dx]*[1., ratio]/(scale*SCALE)
    pixels = ray/(1.-k*scale*ray[:, 1:2])+[480., 270.]
    measured = np.zeros((24, 4), np.int16)
    measured[:len(lines)] = np.rint(pixels.reshape(-1, 4))
    return measured, centre, angle


class AngularCalibration(unittest.TestCase):
    def test_signed_goal_areas_and_orientation_veto(self):
        for sign in (-1, 1):
            lines, centre, angle = view(sign)
            fitted = survey.fit(lines)
            self.assertIsNotNone(fitted)
            np.testing.assert_allclose(fitted[:2], centre, atol=.22)
            np.testing.assert_allclose(fitted[[2, 5, 6]], [.071, .505, angle], atol=.009)
            live = np.ones(12, bool)
            profile = survey.identify(np.tile(lines, (12, 1, 1)), live)
            self.assertTrue(profile.active.all())
            mirrored, _, _ = view(sign, angle=-angle)
            self.assertIsNone(survey.identify(np.tile(mirrored, (12, 1, 1)), live))

    def test_duplicate_strokes_missing_box_and_ordinary_camera_abstain(self):
        lines, _, _ = view()
        other, _, _ = view(angle=0.)
        live = np.ones(16, bool)
        self.assertIsNone(survey.identify(np.tile(other, (16, 1, 1)), live))
        copied = lines.copy()
        copied[1] = copied[0]+[1, 0, 1, 0]
        self.assertIsNone(survey.fit(copied))
        lines[3:] = 0
        self.assertIsNone(survey.fit(lines))
        live[4:] = False
        full, _, _ = view()
        self.assertIsNone(survey.identify(np.tile(full, (16, 1, 1)), live))

    def test_rectified_rays_match_ground_rotation_even_at_screen_edges(self):
        rng = np.random.default_rng(42)
        model = np.array([[.021, .565, .077], [.023, .505, .071]])
        k, ratio, scale = model.T
        angles = np.array([-.112, .087])
        corners = np.array([[0., 0.], [960., 0.], [960., 540.], [0., 540.]])
        pixels = np.concatenate((np.tile(corners, (2, 1, 1)), rng.uniform(
            [0., 0.], [960., 540.], size=(2, 120, 2))), axis=1)
        pose = np.c_[[10., 95.], [37., 32.], scale, [1., 1.], k*scale, ratio]
        rotated = np.c_[pose, np.tan(angles), np.tan(angles)]
        expected = ball.ground(pixels, rotated[:, None])
        actual = ball.ground(pan.rectify(pixels, model, angles), pose[:, None])
        np.testing.assert_allclose(actual, expected, atol=1e-10)
        np.testing.assert_allclose(geometry.footprint(rotated[0].tolist()), expected[0, :4])

    def test_no_interpolation_through_boundary_and_no_sensor_mutation(self):
        track, obs = fixture(35)
        lines, _, _ = view()
        obs.lines[:10] = lines
        track.flags[10] |= CUT
        model = np.tile([.0145, .43, .0845], (35, 1))
        obj = pan.prepare(obs.lines, track.live, track.boundaries, model)
        self.assertTrue(obj.nearby[:10].all())
        self.assertFalse(obj.nearby[10:].any())
        before = (obs.bodies.copy(), obs.lines.copy(), obs.radar.copy())
        obs.motion = np.tile([1., -2., 32., 1.], (35, 1)).astype(np.float32)
        motion = obs.motion.copy()
        warped = obj.warp(obs, model, track.live)
        self.assertFalse(np.shares_memory(warped.bodies, obs.bodies))
        self.assertFalse(np.shares_memory(warped.lines, obs.lines))
        self.assertIs(warped.radar, obs.radar)
        for actual, expected in zip((obs.bodies, obs.lines, obs.radar, obs.motion),
                                    (*before, motion), strict=True):
            np.testing.assert_array_equal(actual, expected)

    def test_surveyed_camera_runs_once_and_remains_uncertain(self):
        track, obs = fixture(14)
        lines, centre, _ = view(1)
        obs.lines[:] = lines
        with patch.object(field, 'camera', wraps=field.camera) as first:
            geometry.register(track, obs)
        self.assertEqual(first.call_count, 1)
        self.assertTrue(np.all(track.flags & CAMERA_OK))
        self.assertIsNotNone(track.yaw)
        self.assertTrue(np.all(track.camera[:, 3] >= 1.51))
        np.testing.assert_allclose(track.camera[:, :2], np.tile(centre, (14, 1)), atol=.3)
        self.assertFalse(track.direct.any())

    def test_ordinary_goal_and_isolated_pair_cannot_rotate_a_shot(self):
        track, obs = fixture(22)
        lines, _, _ = view(angle=0.)
        angled, _, _ = view()
        obs.lines[:] = lines
        obs.lines[10:12] = angled
        geometry.register(track, obs)
        self.assertIsNone(track.yaw)

    def test_no_camera_registration_from_direction_alone(self):
        track, obs = fixture(18)
        lines, _, _ = view()
        obs.lines[::2] = lines
        track.flags[:] |= CUT
        geometry.register(track, obs)
        self.assertIsNone(track.yaw)
        self.assertFalse(np.any(track.flags & CAMERA_OK))

    def test_competing_bodies_cannot_supply_a_direction(self):
        track, obs = fixture(6)
        track.camera[:] = [52.5, 34., .071, .55, .0015, .505]
        pixels = np.array([[120., 140.], [230., 380.], [290., 230.],
                           [525., 330.], [744., 160.], [830., 260.]])
        obs.bodies[:, :6, :2] = pixels
        obs.bodies[:, :6, 3] = .94
        world = ball.ground(pixels, track.camera[0])
        obs.radar[:, :6, :2] = np.rint(world/SCALE+ORIGIN)
        obs.radar[:, :6, 2] = 246
        hits = np.full(6, 6)
        args = (obs, track.camera, hits, track.live, np.zeros(6))
        self.assertTrue((pan._inliers(*args)[1] > 0).all())
        obs.bodies[:, 6:12] = obs.bodies[:, :6]
        self.assertFalse(pan._inliers(*args)[1].any())


class FieldTransitions(unittest.TestCase):
    def test_three_field_fits_each_side_and_physical_contradiction_required(self):
        xy = np.array([[11., 39.]]*6+[[52.5, 39.]]*7)
        n = len(xy)
        optical = np.ones(n, bool)
        trusted = np.ones(n, bool)
        cuts = np.zeros(n, bool)
        flow = np.zeros((n, 2))
        def evaluate(surveyed):
            return registration.camera_breaks(xy, trusted, surveyed, cuts, flow, optical)
        mask, pairs = evaluate(trusted)
        self.assertEqual(np.flatnonzero(mask).tolist(), [6])
        self.assertEqual(pairs, [(5, 6)])
        self.assertFalse(cuts.any())
        self.assertFalse(evaluate(np.zeros(n, bool))[1])
        self.assertFalse(evaluate(np.arange(n) >= 4)[1])
        flow[6] = xy[6]-xy[5]
        self.assertFalse(evaluate(trusted)[1])
        flow[6] = 0.
        cuts[6] = True
        self.assertFalse(evaluate(trusted)[1])

    @staticmethod
    def transition():
        track, obs = fixture(40)
        track.camera[:] = [52.5, 38.5, .071, 1.51, .0016, .505]
        track.camera[:11, 0] = 94.
        m = np.arange(20)
        obs.radar[:, :20, 0] = 25+m%5*7
        obs.radar[:, :20, 1] = 28+m//5*14
        obs.radar[:, :10, 2] = 244
        obs.radar[:, 10:20, 3] = 244
        obs.radar[11:18] = 0
        obs.radar[18:, :20, 0] += 91
        obs.bodies[:, :10, 0] = 140.+70*np.arange(10)
        obs.bodies[:, :10, 1] = 220.
        obs.bodies[:, :10, 3] = .83
        return track, obs

    def test_reset_requires_independent_minimap_and_camera_formation(self):
        track, obs = self.transition()
        def identify():
            return formations.kickoff_wipes(track, obs, track.camera, [(10, 14)])
        self.assertEqual(identify(), [[11, 14, 14]])
        obs.radar[18:, :20, 0] -= 91
        self.assertFalse(identify())
        obs.radar[18:, :20, 0] += 91
        track.meta['misregistered_hud'] = [[0, 11]]
        self.assertFalse(identify())
        track.meta.pop('misregistered_hud')
        track.flags[12] |= CUT
        self.assertFalse(identify())
        track.flags[12] = LIVE
        obs.bodies[:, :10, 0] = 140.
        self.assertFalse(identify())

    def test_reset_is_one_cut_and_preserves_every_live_tick_and_clock(self):
        track, obs = self.transition()
        before = track.pts.copy()
        track.meta['field_resets'] = formations.kickoff_wipes(track, obs, track.camera, [(10, 14)])
        self.assertEqual(formations.apply(track, obs), [[11, 14, 14]])
        self.assertEqual(np.flatnonzero(track.flags & CUT).tolist(), [14])
        self.assertNotIn('field_resets', track.meta)
        self.assertTrue(track.live.all())
        np.testing.assert_array_equal(track.pts, before)
        self.assertTrue(np.all(track.disputes[11:14] == (1 << 22)-1))
        self.assertFalse(track.disputes[14:].any())
        self.assertFalse(track.direct.any())
