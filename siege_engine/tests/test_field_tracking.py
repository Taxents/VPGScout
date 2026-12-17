"""Geometric and temporal controls for anonymous, shot-local player tracking."""
from __future__ import annotations

import unittest

import numpy as np

from siege_engine.tracking import anonymous, field, geometry, optics, players, registration
from siege_engine.tracking.timeline import (
    BRIDGE, CAMERA_OK, CUT, LIVE, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def fixture(n):
    x = Timeline.empty(17, np.arange(n), (1, 6))
    x.flags[:] = LIVE
    o = Observations.empty(17, n, (1, 30))
    o.live[:] = True
    return x, o


def screen(segments, centre, scale=.084, k=.0145, ratio=.43):
    """Analytic inverse of a broadcast camera, quantised to image pixels."""
    points = (np.array(segments).reshape(-1, 2)-centre)*[1., ratio]/(scale*SCALE)
    pixels = np.array([480., 270.])+points/(1-k*scale*points[:, 1:2])
    lines = np.zeros((1, 24, 4), np.int16)
    lines[0, :len(segments)] = np.rint(pixels.reshape(-1, 4)).astype(np.int16)
    return lines, np.array([[k, ratio, scale]])


class Camera(unittest.TestCase):
    def test_circle_needs_two_opposite_arcs_and_curvature(self):
        segments = [[52.5, 18, 52.5, 52]]
        for sign in (-1, 1):
            for a, b in ((-5, -1), (1, 5)):
                segments.append([52.5+a, 34+sign*np.sqrt(9.15**2-a*a),
                                 52.5+b, 34+sign*np.sqrt(9.15**2-b*b)])
        lines, priors = screen(segments, (45, 34))
        pose = optics.landmarks(lines, priors)[0]
        np.testing.assert_allclose(pose[:2], [45, 34], atol=.15)
        lines[:, 3:] = 0
        self.assertTrue(np.isnan(optics.landmarks(lines, priors)).all())
        bars = [segments[0], [48, 24.84, 55, 24.84], [48, 43.16, 55, 43.16]]
        self.assertTrue(np.isnan(optics.landmarks(*screen(bars, (45, 34)))).all())

    def test_opposite_penalty_boxes_and_ambiguous_pair(self):
        segments = np.array([[0, 11, 0, 57.5], [5.5, 25, 5.5, 43], [16.5, 15, 16.5, 53],
                             [1, 13.84, 16.5, 13.84], [2, 54.16, 16.5, 54.16],
                             [0, 24.84, 5.5, 24.84], [0, 43.16, 5.5, 43.16]])
        for x in (10, 95):
            lines, priors = screen(segments, (x, 34))
            pose = optics.landmarks(lines, priors)[0]
            np.testing.assert_allclose(pose[:2], [x, 34], atol=.15)
            self.assertAlmostEqual(pose[2], .084, places=3)
            lines[:, 3:] = 0
            self.assertTrue(np.isnan(optics.landmarks(lines, priors)).all())
            segments[:, [0, 2]] = 105-segments[:, [0, 2]]

    def test_sustained_flow_without_absolute_origin_is_not_a_camera(self):
        x, o = fixture(12)
        o.motion = np.tile(np.array([4., 1., 32., .5], np.float32), (12, 1))
        geometry.register(x, o)
        self.assertFalse((x.flags & CAMERA_OK).any())
        self.assertTrue(np.isnan(x.camera).all())

    def test_reregister_clears_stale_pose_and_quarantine(self):
        x, o = fixture(2)
        x.camera[:] = [52., 34., .084, .7, .001218, .43]
        x.flags[:] |= CAMERA_OK
        x.meta["misregistered_hud"] = [[0, 2]]
        geometry.register(x, o)
        self.assertNotIn("misregistered_hud", x.meta)
        self.assertTrue(np.isnan(x.camera).all())
        self.assertFalse((x.flags & CAMERA_OK).any())

    def test_sparse_landmarks_require_motion_and_one_shot(self):
        n = 18
        x, _ = fixture(n)
        x.camera[:, :3] = [32., 40., .084]
        visible = np.zeros(n, bool)
        visible[[0, -1]] = True
        flow = np.zeros((n, 2))
        reliable = np.ones(n)
        def verify(optical):
            return registration.field_chain(x.camera, visible, x.boundaries, flow,
                                            reliable, optical)
        self.assertFalse(verify(np.zeros(n, bool)).any())
        np.testing.assert_array_equal(verify(np.ones(n, bool)), visible)
        x.flags[12] |= CUT
        self.assertFalse(verify(np.ones(n, bool)).any())

    def test_static_motion_validity_and_direction(self):
        x, o = fixture(7)
        x.camera[:] = [52., 34., .084, .7, .001218, .43]
        x.flags[2] |= CUT
        priors = np.tile([.0145, .43, .084], (7, 1))
        o.motion = np.tile(np.array([12., 0., 30., .5], np.float32), (7, 1))
        o.motion[3, 2] = 7
        o.motion[4, 3] = 6.
        o.motion[5, 0] = 230.
        flow = np.zeros((7, 2))
        quality = np.zeros(7)
        quality[6], flow[6, 0] = .94, 4.
        used = registration.static_motion(o, x.camera, x.live, x.boundaries,
                                          priors, flow, quality)
        np.testing.assert_array_equal(np.flatnonzero(used), [1])
        self.assertAlmostEqual(flow[1, 0], -12*SCALE[0]*.084, places=5)
        self.assertEqual(flow[6, 0], 4.)

    def test_single_false_hough_fit_cannot_quarantine_a_shot(self):
        x, o = fixture(15)
        x.camera[:] = [36., 35., .085, .7, .0012, .43]
        fixed = x.camera.copy()
        fixed[4, 1] = 5.
        flow = np.zeros((15, 2))
        def marked():
            return registration.displaced_hud(o, x.camera, fixed, x.live, x.boundaries, flow)
        self.assertFalse(marked().any())
        x.flags[5] |= CUT
        fixed[5, 1] = 5.
        self.assertFalse(marked().any())
        x.flags[5] = LIVE
        np.testing.assert_array_equal(np.flatnonzero(marked()), [4, 5])
        o.radar[:, 2] = [90, 45, 210, 0, 0]
        x.meta["misregistered_hud"] = [[4, 6]]
        filtered = registration.trusted_radar(x, o.radar)
        self.assertFalse(filtered[4:6].any())
        self.assertTrue(filtered[6].any())
        self.assertTrue(o.radar[4].any())


class Continuity(unittest.TestCase):
    def test_legacy_recovery_does_not_borrow_velocity_from_another_shot(self):
        x, _ = fixture(6)
        x.flags[2] |= CUT
        x.source[1:3, 0] = RADAR
        x.xy[1:3, 0] = [[15., 30.], [16., 30.]]
        available = {(3, 0): np.array([[16., 30., .94], [17., 30., .94]])}
        hits = players._extend(x, 0, 3, 4, 1, available, 2, x.boundaries)
        np.testing.assert_array_equal(hits[3][0], [16., 30.])

    def test_contradictory_shirt_disputes_anonymous_body_on_both_paths(self):
        x, _ = fixture(3)
        p = np.array([[12., 22., .96, 4., 1.]])
        rows = [(p, np.empty((0, 5))) for _ in x.pts]
        players._assign(x, 0, 0, rows)
        self.assertTrue((x.disputes & 1).all())
        x.disputes[:] = 0
        slots = np.zeros(3, np.int32)
        field.emit(x, 0, 0, (np.arange(3), slots, slots, np.repeat(p, 3, axis=0)))
        self.assertTrue((x.disputes & 1).all())
        self.assertTrue(x.direct[:, 0].all())

    def test_isolated_hit_cannot_relay_identity_between_gaps(self):
        from siege_engine.scouting.attribution import tracklets
        x, _ = fixture(16)
        # A player disappears. One plausible hit precedes an independently
        # measured teammate moving into range. No physical jump is required.
        x.source[[0, 1, 2, 3, 4, 9], 0] = RADAR
        x.source[11:, 0] = RADAR
        x.xy[:5, 0] = [19.6, 37.8]
        x.xy[9, 0] = [23.9, 37.5]
        x.xy[11:, 0] = np.column_stack((26.+np.arange(5), np.full(5, 37.)))
        anonymous.complete(x)
        self.assertTrue(x.supported[:, 0].all())
        self.assertEqual(x.summary()["player_jumps"], 0)
        fragments = tracklets(x)
        self.assertNotEqual(fragments[4, 0], fragments[11, 0])
        self.assertTrue(np.all(fragments[5:9, 0] == -1))
        self.assertFalse(x.direct[5:9, 0].any())

    def test_two_consistent_direct_flanks_allow_short_continuity(self):
        from siege_engine.scouting.attribution import tracklets
        x, _ = fixture(9)
        x.source[:, 0] = RADAR
        x.xy[:, 0] = np.column_stack((10.+np.arange(9)*.35, np.full(9, 23.)))
        x.source[3:5, 0] = 0
        x.xy[3:5, 0] = np.nan
        anonymous.complete(x)
        self.assertTrue(np.all(x.source[3:5, 0] == BRIDGE))
        fragments = tracklets(x)
        self.assertGreaterEqual(fragments[0, 0], 0)
        self.assertEqual(fragments[0, 0], fragments[-1, 0])

    def test_disputed_ball_splits_both_flanks_only(self):
        x, _ = fixture(9)
        for j in (0, 22):
            x.source[[0, 2, 6, 8], j] = RADAR
            x.xy[[0, 2, 6, 8], j] = [12., 31.]
        x.disputes[4] |= 1 << 22
        anonymous.complete(x)
        self.assertTrue(x.supported[:, 0].all())
        self.assertFalse(x.supported[3:6, 22].any())
        self.assertTrue(np.all(x.source[[1, 7], 22] == BRIDGE))
        self.assertEqual(x.direct[:, 22].sum(), 4)

    def test_play_state_cannot_supply_endpoint_or_velocity(self):
        for phase in (STOP, RESTART, PHASE):
            x, _ = fixture(10)
            x.flags[3:6] |= phase
            x.source[[1, 2, 6, 7], 22] = RADAR
            x.xy[[1, 2, 6, 7], 22] = [23., 38.]
            anonymous.complete(x)
            self.assertFalse(x.supported[3:6, 22].any())
            x, _ = fixture(5)
            x.source[:2, 22] = RADAR
            x.xy[:2, 22] = [21., 29.]
            x.flags[1:] |= phase
            anonymous.complete(x)
            self.assertFalse(x.supported[2:, 22].any())

    def test_opposite_dispute_bits_survive_separate_side_assignments(self):
        if field.native() is None:
            self.skipTest("build the native field solver")
        x, _ = fixture(68)
        rows = [([[12., 17., .97, 4., 3.]], [[83., 45., .97, 4., 3.]]) for _ in x.pts]
        choices = [field.select(rows, side) for side in (0, 1)]
        for side in (1, 0):
            field.emit(x, 0, side, choices[side])
        self.assertTrue(np.all(x.disputes == ((1 << 11) | 1)))
        self.assertTrue(np.all(x.direct.sum(1) == 2))
