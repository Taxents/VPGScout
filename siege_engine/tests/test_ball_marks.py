"""An isolated painted spot cannot reverse a dribble in one exposure."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight, ball_motion
from siege_engine.tracking.timeline import CUT, ORIGIN, SCALE


def sample(case="mark", goal=94.):
    obs, t, _, _ = scene()
    centre = goal-20 if goal > 50 else goal+20
    t.camera[:, 0] = centre
    obs.radar[:] = 0
    c = ball.candidates(obs, t)
    n = len(t.flags)
    mark = np.array([goal, 34.])
    c.xy[:, 0] = np.column_stack((centre+.4*(np.arange(n)-8), np.full(n, 29.)))
    c.ray_world[:, 0] = c.xy[:, 0]
    c.ray_world[5:12, 1] = mark
    c.confidence[5:12, 1] = .86
    c.xy[8, 0] = c.ray_world[8, 0] = mark
    c.quality[:, 0] = .88
    scores = np.full_like(c.quality, .82)
    f = ball_flight.Flights.empty(n)
    if case == "single":
        c.confidence[:, 1] = 0
    elif case == "cut":
        t.flags[8] |= CUT
        c.group[8:] += 1
    elif case == "keeper":
        obs.bodies[8, 0, :2] = ball_flight.project(mark, np.array(0.), t.pose(8))
        obs.bodies[8, 0, 3] = .7
    elif case == "air":
        f.slot[8] = ball.N_IMAGE
    elif case == "radar":
        c.xy[8, ball.N_IMAGE] = (np.rint(mark/SCALE+ORIGIN)-ORIGIN)*SCALE
        c.quality[8, ball.N_IMAGE] = .83
        c.conflict[8, 0] = 0.
    elif case == "through":
        c.xy[9:, 0, 0] = goal+10
    elif case == "weak":
        scores[9:, 0] = .61
    elif case == "inaccurate":
        t.camera[:, 3] = 2.
    ball_motion.reject_mark_excursions(t, obs, c, f, scores)
    return np.argwhere(scores == 0).tolist()


class PaintedSpotTests(unittest.TestCase):
    def test_only_the_isolated_repeated_mark_is_removed(self):
        for goal in (11., 94.):
            with self.subTest(goal=goal):
                self.assertEqual(sample(goal=goal), [[8, 0]])

    def test_contact_flight_or_a_real_footprint_protects_the_peak(self):
        for case in ("keeper", "air", "radar"):
            with self.subTest(case=case):
                self.assertEqual(sample(case), [])

    def test_cut_uncertain_pose_or_one_sided_motion_bars_suppression(self):
        for case in ("cut", "inaccurate", "weak", "through", "single"):
            with self.subTest(case=case):
                self.assertEqual(sample(case), [])
