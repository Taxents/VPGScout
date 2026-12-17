"""Visible ball peaks and pitch marks must remain independent of attribution."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine import benchmark_ball
from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight as f, ball_motion, ball_panel
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CUT, ESTIMATE, ORIGIN, SCALE, STOP,
)


def crossing(fault=None, reverse=False):
    n = 18
    o, t, _, _ = scene(n, radar=0.)
    o.radar[:] = 0
    ticks = np.arange(n)
    if reverse:
        ticks = ticks[::-1]
    p = np.column_stack((345.+15.*ticks, 438.+4.*np.sin(ticks*.7)))
    o.ball[:, 0, :2] = np.repeat(p, 5, axis=0)
    if fault == "overlay":
        p[ticks > 0] = [360., 438.]
        o.ball[:, 0, :2] = np.repeat(p, 5, axis=0)
        t.camera[:, 0] += .55*ticks
    o.bodies[:, 0, :2] = p+[-9., 2.]
    o.bodies[:, 0, 2:4] = [37., .86]
    xy = ball.ground(p, t.camera)
    at = int(np.argmin(ticks))
    if fault != "no_exposed":
        t.xy[at, 22] = xy[at]
        t.source[at, 22] = CAMERA
    if fault == "no_feet":
        o.bodies[:] = 0.
    if fault == "shirt":
        o.bodies[:, 0, 1] += 29.
    if fault == "clock":
        t.pts[:] = np.arange(n)
    if fault == "missing":
        o.ball[5*8+2] = 0.
    if fault == "other_ball":
        point = np.array([43., 32.])
        o.ball[:, 1, :2] = f.project(point, np.array(0.), t.camera[0])
        o.ball[:, 1, 2] = .99
        o.radar[:, 0, :2] = np.rint(point/SCALE+ORIGIN)
        o.radar[:, 0, 4] = 255
    if fault == "cut":
        t.flags[7] |= CUT
    if fault == "pause":
        t.flags[7] |= STOP
    if fault == "loft":
        t.flags[7] |= AIR
    if fault == "unclear":
        t.disputes[7] |= ball.BALL_BIT
    if fault == "pose":
        t.camera[7, 3] = 2.
    if fault == "shifted":
        t.meta["misregistered_hud"] = [[7, 9]]
    c = ball.candidates(o, t)
    if fault == "other_ball":
        # The static synthetic reference is deliberately corroborated.
        c.quality[:, 1] = .93
    flight = f.Flights.empty(n)
    ball_panel.recover(t, o, c, flight)
    return t, xy, ticks


class OcclusionTests(unittest.TestCase):
    def test_only_exposed_end_is_direct_and_positions_belong_to_peak(self):
        for flip in (False, True):
            with self.subTest(reverse=flip):
                t, xy, ticks = crossing(reverse=flip)
                self.assertEqual(int(t.direct[:, 22].sum()), 1)
                self.assertTrue((t.source[ticks > 0, 22] == ESTIMATE).all())
                np.testing.assert_allclose(t.xy[:, 22], xy, atol=1e-4)
                self.assertTrue(t.ball_disputed[ticks > 0].all())
                self.assertTrue(t.contact_blocked[ticks > 0].all())
                self.assertTrue(np.isnan(t.z).all())
                self.assertEqual(t.repairs[-1][-1], 9)

    def test_a_missing_exposure_cannot_create_a_direct_sample(self):
        t, _, _ = crossing("missing")
        self.assertTrue(t.supported[8, 22])
        self.assertFalse(t.direct[8, 22])
        self.assertTrue(t.contact_blocked[8])

    def test_body_motion_cannot_validate_screen_graphics_or_shirt_peaks(self):
        for fault in ("no_exposed", "overlay", "shirt", "no_feet", "other_ball", "clock"):
            with self.subTest(fault=fault):
                t, _, _ = crossing(fault)
                self.assertFalse(t.supported[1:, 22].any())

    def test_only_an_independently_anchored_flank_can_survive_a_boundary(self):
        for fault in ("pause", "loft", "unclear", "cut", "pose", "shifted"):
            with self.subTest(fault=fault):
                t, _, _ = crossing(fault)
                self.assertFalse(t.supported[7:, 22].any())


def painted(*, one=False, static=False):
    n = 180
    o, t, _, _ = scene(n, radar=0.)
    t.camera[:, 0] = 95. if static else 95.+6.*np.sin(np.arange(n)*.13)
    t.camera[:, 1] = 36.
    xy = np.broadcast_to(np.array([95., 35.8]), (n, 2))
    p = f.project(xy, np.zeros(n), t.camera)
    o.ball[:, 0, :2] = np.repeat(p, 5, axis=0)
    o.ball[:, 0, 2] = 0.
    for a, b in ((8, 36), (66, 104), (131, 167)):
        if not one or a == 66:
            o.ball[a*5:b*5, 0, 2] = .96
    o.radar[:] = 0
    o.radar[82, 0, :2] = np.rint(xy[0]/SCALE+ORIGIN)
    o.radar[82, 0, 4] = 255
    c = ball.candidates(o, t)
    scores = np.ones_like(c.quality)
    ball_motion.reject_pitch_marks(c, scores, o)
    return c, scores


class DisplacedMarkTests(unittest.TestCase):
    def test_multiple_independent_pans_exclude_a_displaced_mark(self):
        c, scores = painted()
        self.assertEqual(float(scores[80, 0]), 0.)
        self.assertEqual(float(c.ray_q[80, 0]), 0.)
        self.assertGreater(float(scores[82, 0]), .9)
        self.assertGreater(float(c.ray_q[82, 0]), .8)

    def test_a_single_hold_or_static_view_cannot_recalibrate_a_pitch(self):
        for options in (dict(one=True), dict(static=True)):
            with self.subTest(options=options):
                _, scores = painted(**options)
                self.assertGreater(float(scores[80, 0]), .9)


def competition(kind=None):
    """A moving lower-screen ball and an unrelated, uncovered camera peak."""
    n = 18
    o, t, _, _ = scene(n, radar=0.)
    o.radar[:] = 0
    ticks = np.arange(n)
    p = np.column_stack((350.+14.*ticks, 439.+3.5*np.sin(ticks*.7)))
    o.ball[:, 0, :2] = np.repeat(p, 5, axis=0)
    o.bodies[:, 0, :2] = p+[-9., 2.]
    o.bodies[:, 0, 2:4] = [37., .86]
    second = np.column_stack((246.+17.*ticks, 227.+1.2*ticks))
    o.ball[:, 1, :2] = np.repeat(second, 5, axis=0)
    o.ball[2::5, 1, 2] = .86
    if kind == "open":
        o.ball[:, 1, 2] = .97
    if kind in ("paired", "challenge"):
        at = p if kind == "challenge" else second
        xy = ball.ground(at, t.camera)
        o.radar[:, 0, :2] = np.rint(xy/SCALE+ORIGIN)
        o.radar[:, 0, 4] = 252
    if kind == "cut":
        t.flags[9] |= CUT
        o.ball[9*5:, 0] = 0.
    if kind == "time":
        o.pts[2::5] = np.iinfo(np.int64).min
    return o, t


class OcclusionVetoTests(unittest.TestCase):
    def test_isolated_shirt_rival_cannot_erase_the_hidden_trajectory(self):
        for kind in (None, "open", "paired", "cut", "time"):
            with self.subTest(kind=kind):
                o, t = competition(kind)
                c = ball.candidates(o, t)
                scores = np.zeros((len(t.pts), c.quality.shape[1]+1))
                scores[:, 1] = .96 if kind == "open" else .85
                flight = f.Flights.empty(len(t.pts))
                veto = ball_panel.contradictions(t, o, c, flight, scores)
                if kind in ("open", "paired", "time"):
                    self.assertTrue((scores[:, 1] >= .85).all())
                    self.assertFalse(veto.any())
                else:
                    self.assertTrue(veto[:8].all())
                    self.assertTrue((scores[:8, 1] == 0.).all())
                if kind == "cut":
                    self.assertFalse(veto[9:].any())
                self.assertFalse(t.supported[:, 22].any())
                self.assertFalse(np.isfinite(t.z).any())

    def test_benchmark_hides_hud_ball_and_edges_without_changing_original(self):
        o, t = competition("challenge")
        o.edge_ball = np.zeros((18, 6, 3), np.float32)
        o.edge_ball[:, 0] = [14., 9., .72]
        o.radar[:, 1, 2] = 140
        target = {}
        original = benchmark_ball.assess(t, o, collect=target, occlusion="panel")
        self.assertEqual(original[0]["masked"], 18)
        with patch.object(benchmark_ball, "_solve", wraps=benchmark_ball._solve) as rerun:
            frozen = benchmark_ball.assess(t, o, reference=target["1"], occlusion="panel")
        self.assertEqual(original, frozen)
        hidden = rerun.call_args_list[-1].args[1]
        self.assertFalse(hidden.radar[:, :, 4].any())
        self.assertFalse(hidden.edge_ball.any())
        self.assertTrue(hidden.radar[:, 1, 2].all())
        self.assertTrue(o.radar[:, 0, 4].all())
        self.assertTrue(o.edge_ball.any())
        o.ball[2, 0, 0] += 1.
        with self.assertRaisesRegex(ValueError, "different measurements"):
            benchmark_ball.assess(t, o, reference=target["1"], occlusion="panel")

    def test_corrected_pitch_registration_replays_in_the_sensor_grid(self):
        o, t = competition("challenge")
        previous = t.camera.copy()
        t.camera[:, :2] = t.camera[:, :2]*[.98, .94]+[.7, 1.5]
        t.camera[:, 2] *= .98
        t.camera[:, 5] *= .98/.94
        t.meta["pitch_metric"] = [[0, 18, .98, .94, .7, 1.5, .98, .94, .7, 1.5, 56, 67]]
        stored = t.camera.copy()
        geom = benchmark_ball.registration(t, o)
        np.testing.assert_allclose(geom.camera, previous, atol=1e-5)
        np.testing.assert_array_equal(t.camera, stored)
        self.assertNotIn("pitch_metric", geom.meta)
