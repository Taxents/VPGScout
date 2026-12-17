"""An isolated ground projection is not a measured flight or a rebound."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_bounces, ball_flight as f, ball_motion as m
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE


def kick():
    o, t, _, _ = scene(n=33, camera=.99, radar=0.)
    a, b, d = 5, 17, 22
    u = (o.pts-2)/5.
    x = np.interp(u, [-1., a, b, d, 34.], [35., 38., 62., 70., 82.])
    y = np.interp(u, [-1., a, b, d, 34.], [46., 46., 43., 42., 41.])
    xy = np.column_stack((x, y))
    z = np.zeros_like(u)
    for start, end in ((a, b), (b, d), (d, d+3)):
        live = (u > start) & (u < end)
        z[live] = 4.9*(u[live]-start)*(end-u[live])/36.
    pose = np.repeat(t.camera, 5, axis=0)
    o.ball[:, 0, :2] = f.project(xy, z, pose)
    o.bodies[:a+1, 0, :2] = o.ball[2::5, 0, :2][:a+1]
    o.bodies[:a+1, 0, 2:4] = [41., .85]
    return o, t, xy[2::5], z[2::5], a, b, d


def events(o, t):
    c = ball.candidates(o, t)
    held = f._clock_and_pose(t, o, c.group)
    curved = m._curved_camera(t, c, f.Flights.empty(len(t.pts)))
    return list(ball_bounces._events(t, o, c, held, curved))


class ReboundTests(unittest.TestCase):
    def test_release_and_repeated_bounces_bound_an_estimated_flight(self):
        o, t, xy, z, a, b, d = kick()
        self.assertEqual(events(o, t), [(a, b, d, 0, 0)])
        ball.recover(t, o, fresh=True)
        recovered = np.flatnonzero((t.flags & AIR) != 0)
        self.assertGreaterEqual(len(recovered), 8)
        self.assertTrue((t.source[recovered, 22] == ESTIMATE).all())
        self.assertTrue(t.contact_blocked[recovered].all())
        self.assertLess(float(np.max(abs(t.z[recovered]-z[recovered]))), .3)
        self.assertLess(np.linalg.norm(t.xy[recovered, 22]-xy[recovered], axis=1).max(), .6)
        self.assertTrue(t.ball_disputed[b:d].all())

    def test_no_single_or_unwitnessed_bounce_can_establish_a_flight(self):
        for fault in ("release", "late_cut", "single", "native", "cut"):
            with self.subTest(fault=fault):
                o, t, _, _, a, b, d = kick()
                if fault == "release":
                    o.bodies[:] = 0
                if fault == "late_cut":
                    t.flags[d-1] |= CUT
                if fault == "single":
                    o.ball[d*5:] = 0
                if fault == "native":
                    o.ball[1::5] = o.ball[3::5] = 0
                if fault == "cut":
                    t.flags[b-1] |= CUT
                self.assertEqual(events(o, t), [])

    def test_between_exposure_release_uses_actual_velocity_break(self):
        o, t, _, _, a, _, _ = kick()
        point = np.array([45., 45.])
        previous = point-np.array([.5, 0.])
        incoming = point-previous
        outgoing = np.array([3., -2.])
        phase = .6
        first = point+phase*incoming+(1.-phase)*outgoing
        c = ball.candidates(o, t)
        c.quality[a-1:a+3, 0] = .9
        c.xy[[a-1, a+1, a+2], 0] = [previous, first, first+outgoing]
        c.ray_world[[a-1, a+1, a+2], 0] = [previous, first, first+outgoing]
        c.ray_q[a+1, 0] = .9
        self.assertAlmostEqual(ball_bounces._launch_delay(t, c, a, point), phase, places=4)
        c.group[a-1] += 1
        self.assertEqual(ball_bounces._launch_delay(t, c, a, point), 0.)
