"""An untracked corner taker and a visible cross do not justify named credit."""
import copy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.tracking import (
    ball, ball_chroma, ball_corners, ball_flight, ball_placements, corner_sites,
)
from siege_engine.tracking.timeline import (
    AIR, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(left=False):
    n = 48
    obs = Observations.empty(901, n, [1, 30000], clock="presentation", origin_pts=0)
    obs.live[:] = True
    obs.cross_ball = np.zeros((5*n, 6, 6), np.uint8)
    q = np.arange(5*n)
    obs.pts[:] = q*1000+np.rint(np.sin(q*.41)*55).astype(np.int64)
    t = Timeline.empty(901, obs.pts[2::5].copy(), [1, 30000], origin_pts=0)
    t.flags[:] = LIVE | CAMERA_OK
    sign = 1 if left else -1
    spot = np.array([-.54 if left else 105.54, 68.])
    t.camera[:] = [spot[0]+sign*9., 47., .12, .52, .0009, .49]
    flight = ball_flight.Flights.empty(n)
    # Both teams cluster inside the area and extend towards midfield.
    for j in range(22):
        team, slot = divmod(j, 11)
        p = np.array([spot[0]+sign*(4+2.5*slot), 20+slot*2.7+team*1.35])
        t.xy[:, j] = p
        t.source[:, j] = RADAR
        obs.radar[:, j, :2] = np.rint(p/SCALE+ORIGIN)
        obs.radar[:, j, 2+team] = 250
    bank = obs.cross_ball.reshape(n, 5, 6, 6)
    bank[8:32, :, 1, :2] = np.rint(spot/SCALE+ORIGIN)
    bank[8:32, :, 1, 2:] = [103, 47, 105, 78]
    bank[18, :, 1, 0] += 1
    foot = spot+[sign*2.55, .4]
    ticks = np.arange(8, 32)
    obs.bodies[ticks, 1, :2] = ball_flight.project(foot, np.zeros(len(ticks)), t.pose(ticks))
    obs.bodies[ticks, 1, 2:4] = [32., .75]
    out = (obs.pts-obs.pts[31*5+2])/30000.
    position = spot+out[:, None]*np.array([9.5*sign, -18.])
    height = np.maximum(0., out*(6.9-4.9*out))
    after = (out > 0) & (out < 1.55)
    camera = np.repeat(t.camera, 5, 0)
    obs.ball[after, 2, :2] = ball_flight.project(position[after], height[after], camera[after])
    obs.ball[after, 2, 2] = .94
    return t, obs, flight


def _measure(t, obs, flight):
    c = ball.candidates(obs, t)
    cross = ball_chroma.measure(t, obs)
    corners = list(ball_corners.find(t, obs, c, cross, flight))
    ball_placements.recover(t, corners, method=14)
    corner_sites.record(t, [], corners)
    return corner_sites.holds(t)


class CornerMeasurementTests(unittest.TestCase):
    def test_isolated_launch_applies_only_to_a_real_stationary_site(self):
        for left in (True, False):
            with self.subTest(left=left):
                t, o, g = _scene(left)
                players = t.xy[:, :22].copy()
                info = _measure(t, o, g)
                self.assertEqual(len(info), 1)
                self.assertEqual(info[0][:3], [8, 31, 39])
                self.assertTrue(((t.flags[8:32] & (STOP|RESTART)) == STOP|RESTART).all())
                self.assertFalse((t.flags[32:] & (STOP|RESTART|AIR)).any())
                self.assertFalse(t.supported[:8, 22].any())
                self.assertFalse(t.supported[32:, 22].any())
                self.assertTrue((t.source[8:32, 22] == ESTIMATE).all())
                self.assertTrue(t.ball_disputed[8:32].all())
                self.assertTrue(t.contact_blocked[8:32].all())
                self.assertFalse(t.direct[:, 22].any())
                self.assertTrue(np.all(t.sigma[8:32, 22] >= 26))
                np.testing.assert_array_equal(t.xy[:, :22], players)
                raw = o.cross_ball[2::5, 1, :2]
                np.testing.assert_allclose(t.xy[8:32, 22], (raw[8:32]-ORIGIN)*SCALE, atol=.001)
                self.assertTrue(all(r[-1] == 14 for r in t.repairs))
                self.assertFalse(t.summary()["ball_jumps"])
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder)/"corner.npz"
                    saved = Timeline.load(path, t.save(path))
                    self.assertEqual(corner_sites.holds(saved), info)

    def test_no_endpoint_or_camera_projection_can_fill_a_missing_footprint(self):
        for sensor in ("all", "off_phase", "missing_pts"):
            with self.subTest(sensor=sensor):
                t, o, g = _scene()
                if sensor == "all":
                    o.cross_ball[90:95] = 0
                elif sensor == "off_phase":
                    o.cross_ball[[90, 93]] = 0
                else:
                    o.pts[[90, 93]] = np.iinfo(np.int64).min
                self.assertTrue(_measure(t, o, g))
                self.assertFalse(t.supported[18, 22])
                self.assertTrue(t.ball_disputed[18])
                self.assertTrue(t.supported[[17, 19], 22].all())

    def test_no_restart_from_an_interface_decoy_or_an_unmeasured_release(self):
        for case in ("no_cross", "off_phase", "opposite", "no_release", "camera_only_centres",
                     "camera_flash", "delayed_camera", "repeated", "no_crowd", "no_foot",
                     "stale", "mixed", "quarantine", "late_cut", "pause", "height",
                     "competing", "conflict", "displaced", "in_motion", "stay", "other_path",
                     "other_direct"):
            with self.subTest(case=case):
                t, o, g = _scene()
                if case == "no_cross":
                    o.cross_ball = None
                if case == "off_phase":
                    o.cross_ball[np.arange(len(o.pts)) % 5 != 2] = 0
                if case == "opposite":
                    o.ball[:, :, 0] = 960.-o.ball[:, :, 0]
                if case == "no_release":
                    o.ball[:] = 0
                if case == "camera_only_centres":
                    o.ball[np.arange(len(o.pts)) % 5 != 2] = 0
                if case == "camera_flash":
                    o.ball[170:] = 0
                if case == "delayed_camera":
                    o.ball[:] = np.roll(o.ball, 15, 0)
                if case == "repeated":
                    o.pts[:] = np.repeat(t.pts, 5)
                if case == "no_crowd":
                    t.source[:, 11:22] = 0
                if case == "no_foot":
                    o.bodies[:] = 0
                if case == "stale":
                    o.pts[157] += 3
                if case == "mixed":
                    t.meta["formation_resets"] = [[13, 14, 16]]
                if case == "quarantine":
                    t.meta["misregistered_hud"] = [[21, 22]]
                if case == "late_cut":
                    t.flags[36] |= CUT
                if case == "pause":
                    t.flags[35] |= STOP
                if case == "height":
                    t.flags[24] |= AIR
                if case == "competing":
                    o.cross_ball[40:160, 4] = [107, 56, 114, 43, 107, 76]
                if case == "conflict":
                    g.slot[19] = 9
                if case == "displaced":
                    t.source[19, 22] = RADAR
                    t.xy[19, 22] = [63., 21.]
                if case == "other_direct":
                    t.source[36, 22] = RADAR
                    t.xy[36, 22] = [62., 32.]
                if case == "other_path":
                    # A second launch has a plausible departure at the
                    # same time and site, then separates horizontally.
                    tail = np.arange(5*32, 5*40)
                    dt = (o.pts[tail]-o.pts[157])/30000.
                    p = np.array([105.54, 68.])+dt[:, None]*[-17., -18.]
                    pose = np.repeat(t.camera, 5, 0)
                    o.ball[tail, 5, :2] = ball_flight.project(p, dt*(6.9-4.9*dt), pose[tail])
                    o.ball[tail, 5, 2] = .94
                if case == "in_motion":
                    o.cross_ball[40:160, 1, 0] -= np.arange(120, dtype=np.uint8)//5
                if case == "stay":
                    o.cross_ball[160:205] = o.cross_ball[150]
                before = copy.deepcopy(t)
                self.assertFalse(_measure(t, o, g))
                self.assertEqual(t.repairs, [])
                np.testing.assert_array_equal(t.xy, before.xy)
                np.testing.assert_array_equal(t.flags, before.flags)


if __name__ == "__main__":
    unittest.main()
