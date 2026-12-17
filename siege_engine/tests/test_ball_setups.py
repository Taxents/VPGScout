"""Cross-sensor evidence for a placement following a formation reset."""
import unittest

import numpy as np

from siege_engine.tracking import ball, ball_flight, ball_restarts, ball_setups
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def setup(corner=True):
    n = 30
    obs = Observations.empty(4, n, [1, 30], clock="presentation", origin_pts=0)
    obs.pts[:] = np.arange(5*n)
    obs.live[:] = True
    obs.edge_ball = np.zeros((n, 6, 3), np.float32)
    t = Timeline.empty(4, obs.pts[2::5], [1, 30], origin_pts=0, formation_resets=[[1, 2, 3]])
    t.flags[:] = LIVE | CAMERA_OK
    t.flags[2] |= CUT
    t.camera[:] = [95, 55 if corner else 40, .1, .6, .0002, .8]
    t.xy[:, :22, 0] = np.tile(np.linspace(80, 95, 11), 2)
    t.xy[:, :22, 1] = np.tile(np.linspace(24, 39, 11), 2)
    t.source[:, :22] = CAMERA
    if corner:
        obs.edge_ball[3:20, 0, :2] = [207., 118.]
        obs.edge_ball[3:20, 0, 2] = .98
        trajectory = np.array([[103., 65.], [101., 62.], [99., 59.], [97., 56.], [95., 53.]])
        height = np.array([1., 2., 2.8, 3.2, 3.5])
    else:
        t.xy[3:20, 3] = [104.4, 43.5]
        t.xy[17:20, 3] = [[103., 43.5], [101.6, 43.5], [100., 43.5]]
        obs.radar[3:20, 0, :2] = [198, 79]
        obs.radar[3:20, 0, 4] = 252
        point = np.array([99.5, 43.5])
        obs.ball[15:100, 0, :2] = ball_flight.project(point, np.array(0.), t.camera[3])
        obs.ball[15:100, 0, 2] = .95
        trajectory = np.array([[97., 42.], [94., 41.], [91., 40.], [88., 39.], [85., 38.]])
        height = np.zeros(5)
    obs.radar[20:25, 0, :2] = np.rint(trajectory/SCALE+ORIGIN)
    obs.radar[20:25, 0, 4] = 250
    image = ball_flight.project(trajectory, height, t.camera[20:25])
    obs.ball[100:125, 0, :2] = np.repeat(image, 5, axis=0)
    obs.ball[100:125, 0, 2] = .98
    return obs, t


def holds(o, t):
    return list(ball_setups.resets(t, o, ball.candidates(o, t)))


class SetupTests(unittest.TestCase):
    def test_sustained_exterior_glyph_requires_reset_shape_and_visible_departure(self):
        o, t = setup()
        hold, = holds(o, t)
        self.assertEqual((hold.first, hold.last, hold.kind), (3, 19, "edge_setup"))
        self.assertLess(np.linalg.norm(hold.xy[0]-[105., 68.]), 1.0)
        ball_restarts.apply(t, o, ball.candidates(o, t))
        self.assertTrue(np.all(t.source[3:20, 22] == ESTIMATE))
        self.assertTrue(np.all(t.flags[3:20] & STOP))
        self.assertTrue(np.all(t.flags[3:20] & RESTART))
        self.assertFalse(np.any(t.flags[20:] & (STOP | RESTART)))
        self.assertTrue(t.live.all())
        for conflict in ("no_reset", "no_cut", "empty_box", "no_exit", "no_camera", "cut"):
            o, t = setup()
            if conflict == "no_reset":
                t.meta.pop("formation_resets")
            if conflict == "no_cut":
                t.flags[2] = LIVE | CAMERA_OK
            if conflict == "empty_box":
                t.xy[:, :11, 0] = 27.
            if conflict == "no_exit":
                o.radar[20:] = 0
            if conflict == "no_camera":
                o.ball[:] = 0
            if conflict == "cut":
                t.flags[20] |= CUT
            with self.subTest(conflict=conflict):
                self.assertEqual(holds(o, t), [])

    def test_a_real_gap_and_existing_ball_evidence_stay_untouched(self):
        o, t = setup()
        o.edge_ball[9:13] = 0
        self.assertEqual([(h.first, h.last) for h in holds(o, t)], [(3, 8), (13, 19)])
        t.xy[16, 22] = [95., 33.]
        t.source[16, 22] = RADAR
        self.assertEqual(ball_restarts.apply(t, o, ball.candidates(o, t)), [])
        self.assertEqual(t.source[16, 22], RADAR)
        self.assertEqual(t.xy[16, 22].tolist(), [95., 33.])

    def test_a_stationary_goal_area_requires_a_run_up_and_independent_camera(self):
        o, t = setup(False)
        hold, = holds(o, t)
        self.assertEqual((hold.first, hold.last, hold.kind), (3, 19, "placement"))
        t.xy[3:20, 3] = [100., 43.5]
        self.assertEqual(holds(o, t), [])
        o, t = setup(False)
        o.ball[:100] = 0
        self.assertEqual(holds(o, t), [])
        o, t = setup(False)
        t.disputes[3:20] = 1 << 3
        self.assertEqual(holds(o, t), [])

    def test_a_separate_live_ball_vetoes_a_corner_decoy(self):
        o, t = setup()
        points = np.column_stack((np.linspace(91., 99., 17), np.full(17, 47.)))
        pix = ball_flight.project(points, np.zeros(17), t.camera[3:20])
        o.ball[15:100, 0, :2] = np.repeat(pix, 5, axis=0)
        o.ball[15:100, 0, 2] = .99
        o.radar[3:20, 0, :2] = np.rint(points/SCALE+ORIGIN)
        o.radar[3:20, 0, 4] = 250
        self.assertEqual(holds(o, t), [])

    def test_regular_placement_keeps_actual_radar_positions_and_excludes_control(self):
        o, t = setup(False)
        o.radar[5:19:2, 0, 0] += 1
        ball.recover(t, o, fresh=True)
        measured = np.flatnonzero((t.source[:, 22] == RADAR) & ((t.flags & RESTART) != 0))
        self.assertGreaterEqual(len(measured), 10)
        np.testing.assert_allclose(t.xy[measured, 22], (o.radar[measured, 0, :2]-ORIGIN)*SCALE,
                                   atol=1e-4)
        self.assertTrue(t.contact_blocked[measured].all())
