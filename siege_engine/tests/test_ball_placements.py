"""An observed hold needs a formation break, approach and release."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.tracking import ball, ball_flight, ball_placements
from siege_engine.tracking.timeline import (
    AIR, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(*, far=False, high=False, lateral=False, spot=None):
    n = 52
    obs = Observations.empty(901, n, [1, 30000], clock="presentation", origin_pts=0)
    obs.live[:] = True
    q = np.arange(5*n)
    obs.pts[:] = q*1000+np.rint(np.sin(q*.41)*80).astype(np.int64)
    t = Timeline.empty(901, obs.pts[2::5].copy(), [1, 30000], origin_pts=0)
    t.flags[:] = LIVE | CAMERA_OK
    t.flags[6] |= CUT
    t.meta["formation_resets"] = [[4, 6, 8]]
    sign = -1 if far else 1
    if spot is None:
        spot = np.array([100.67 if far else 4.33, 44.91])
    t.camera[:] = [spot[0]+sign*9., spot[1]-.5, .105, .52, .0011, .49]
    flight = ball_flight.Flights.empty(n)
    out = np.maximum(0., (obs.pts-obs.pts[31*5+2])/5000.)
    velocity = np.array([.95*sign, -1.5]) if lateral else np.array([4.3*sign, -.9])
    position = spot+out[:, None]*velocity
    z = np.maximum(0., out*(1.9-.11*out)) if high else np.zeros(len(q))
    bank = np.repeat(t.camera, 5, 0)
    visible = (q >= 40) & (q <= 38*5)
    obs.ball[visible, 2, :2] = ball_flight.project(position[visible], z[visible], bank[visible])
    obs.ball[visible, 2, 2] = .94
    ticks = np.arange(8, 39)
    obs.radar[ticks, 3, :2] = np.rint(position[5*ticks+2]/SCALE+ORIGIN)
    obs.radar[ticks, 3, 4] = 252
    player = np.repeat(spot[None], len(ticks), 0)
    player[:, 0] -= sign*np.clip(.7*(31-ticks)+.52, .52, 4.5)
    t.xy[ticks, 2] = player
    t.source[ticks, 2] = RADAR
    obs.bodies[ticks, 1, :2] = ball_flight.project(player, np.zeros(len(ticks)), t.pose(ticks))
    obs.bodies[ticks, 1, 2:4] = [32., .94]
    return t, obs, flight


def _solve(track, obs, flight):
    c = ball.candidates(obs, track)
    scores = np.column_stack((c.quality, np.zeros(len(track.pts))))
    holds = ball_placements.constrain(track, obs, c, flight, scores)
    ball_placements.recover(track, holds)
    return holds, scores


class BallPlacementTests(unittest.TestCase):
    def test_long_both_ends_and_short_outlets_give_no_ground_contact(self):
        for far in (False, True):
            for high, lateral in ((True, False), (False, True)):
                with self.subTest(far=far, high=high):
                    t, s, g = _scene(far=far, high=high, lateral=lateral)
                    players = t.xy[:, :22].copy()
                    mask = t.live
                    holds, _ = _solve(t, s, g)
                    self.assertEqual(len(holds), 1)
                    self.assertEqual((holds[0].start, holds[0].end), (8, 31))
                    self.assertTrue(((t.flags[8:32] & (STOP|RESTART)) == STOP|RESTART).all())
                    self.assertFalse((t.flags[32:] & (STOP|RESTART)).any())
                    self.assertFalse(t.supported[:8, 22].any())
                    self.assertTrue((t.source[8:32, 22] == ESTIMATE).all())
                    self.assertTrue(t.ball_disputed[8:32].all())
                    self.assertTrue(t.contact_blocked[8:32].all())
                    self.assertFalse(t.direct[:, 22].any())
                    np.testing.assert_array_equal(t.xy[:, :22], players)
                    np.testing.assert_array_equal(t.live, mask)
                    np.testing.assert_allclose(t.xy[8:32, 22],
                                               (s.radar[8:32, 3, :2]-ORIGIN)*SCALE, atol=.001)
                    self.assertTrue(all(r[-1] == 13 for r in t.repairs))
                    self.assertFalse(t.summary()["ball_jumps"])

    def test_remote_detour_removed_without_filling_a_missing_exposure(self):
        t, s, g = _scene()
        s.radar[15:19] = 0
        s.radar[17, 7] = [67, 81, 0, 0, 163]
        s.radar[19, 7] = [82, 81, 0, 0, 235]
        holds, scores = _solve(t, s, g)
        self.assertEqual(len(holds), 1)
        self.assertFalse(t.supported[15:19, 22].any())
        self.assertTrue(t.ball_disputed[15:19].all())
        self.assertEqual(scores[17, 8], 0.)
        self.assertGreater(scores[19, 9], .9)
        self.assertTrue(t.supported[19, 22])
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/"hold.npz"
            digest = t.save(file)
            actual = Timeline.load(file, digest)
            self.assertEqual(actual.repairs, t.repairs)
            np.testing.assert_array_equal(actual.supported, t.supported)
            np.testing.assert_array_equal(actual.flags, t.flags)
            np.testing.assert_array_equal(actual.disputes, t.disputes)

    def test_repeated_peak_below_four_false_icons_is_still_measured(self):
        t, s, g = _scene()
        s.radar[15, 3, 4] = 222
        s.radar[15, 5:9] = [[80, 66, 0, 0, 252], [110, 30, 0, 0, 246],
                              [130, 73, 0, 0, 250], [160, 92, 0, 0, 239]]
        _solve(t, s, g)
        self.assertTrue(t.supported[15, 22])
        np.testing.assert_allclose(t.xy[15, 22], (s.radar[15, 3, :2]-ORIGIN)*SCALE, atol=.001)

    def test_free_kick_reset_and_replay_barriers(self):
        for case in ("box", "absent", "late", "early", "no_cut", "recut", "inactive",
                     "other_restart", "quarantine", "unknown", "bad_clock", "bad_metadata"):
            with self.subTest(case=case):
                spot = np.array([14.5, 26.]) if case == "box" else None
                t, s, g = _scene(spot=spot)
                if case == "absent":
                    t.meta.pop("formation_resets")
                if case == "late":
                    t.meta["formation_resets"] = [[5, 6, 13]]
                if case == "early":
                    t.flags[6] &= 255-CUT
                    t.flags[1] |= CUT
                    t.meta["formation_resets"] = [[0, 1, 1]]
                if case == "no_cut":
                    t.flags[6] &= 255-CUT
                if case == "recut":
                    t.flags[32] |= CUT
                if case == "inactive":
                    s.live[13] = False
                if case == "other_restart":
                    t.flags[21] |= PHASE
                if case == "quarantine":
                    t.meta["misregistered_hud"] = [[15, 18]]
                if case == "unknown":
                    s.pts[97] = np.iinfo(np.int64).min
                if case == "bad_clock":
                    s.pts[:] = np.repeat(t.pts, 5)
                if case == "bad_metadata":
                    s.meta["match_id"] += 1
                holds, _ = _solve(t, s, g)
                self.assertFalse(holds)
                self.assertFalse(t.supported[:, 22].any())

    def test_only_new_clear_side_of_the_dissolve_can_vote(self):
        for clear in (8, 10, 12):
            with self.subTest(clear=clear):
                t, s, g = _scene()
                t.meta["formation_resets"] = [[4, 6, clear]]
                s.radar[6:clear, 3] = [202, 44, 0, 0, 255]
                holds, _ = _solve(t, s, g)
                self.assertEqual(len(holds), 1)
                self.assertEqual(holds[0].start, clear)
                self.assertFalse(t.supported[:clear, 22].any())
                self.assertFalse((t.flags[:clear] & (STOP|RESTART)).any())
                self.assertTrue(t.supported[clear:32, 22].all())

    def test_confirmed_lift_is_anonymous_even_when_the_approach_is_obscured(self):
        for fault in ("none", "wrong_ray", "flash", "missing_boot", "occlusion"):
            with self.subTest(fault=fault):
                t, s, g = _scene(high=True)
                # The waiting body vanishes before a single measured foot
                # at release. The intervening steps cannot be assigned.
                t.source[8:39] = 0
                t.source[31, 2] = RADAR
                s.bodies[26:39] = 0
                rows = np.arange(32, 35)
                c = ball.candidates(s, t)
                g.slot[rows] = 8
                g.ray[rows] = 2
                g.z[rows] = c.height[rows, 0, 2]
                g.xy[rows] = c.xy[rows, 8]
                if fault == "wrong_ray":
                    g.ray[33] = 1
                if fault == "flash":
                    g.slot[33:] = -1
                if fault == "missing_boot":
                    t.source[31, 2] = 0
                if fault == "occlusion":
                    g.radar_veto[33] = True
                holds, _ = _solve(t, s, g)
                if fault == "none":
                    self.assertEqual(len(holds), 1)
                    self.assertEqual((holds[0].approach, holds[0].departure), ("waiting", "lift"))
                    self.assertTrue(t.ball_disputed[8:32].all())
                else:
                    self.assertFalse(holds)
                    self.assertFalse(t.supported[:, 22].any())

    def test_stationary_icon_not_enough_or_previous_solution_conflicts(self):
        for case in ("no_camera", "no_hud", "no_body", "no_approach", "wrong_side",
                     "no_departure", "teleport", "flight", "veto", "depth", "air_flag", "prior"):
            with self.subTest(case=case):
                t, s, g = _scene()
                if case == "no_camera":
                    s.ball[:] = 0.
                if case == "no_hud":
                    s.radar[:] = 0
                if case == "no_body":
                    t.source[:, 2] = 0
                    s.bodies[:] = 0.
                if case == "no_approach":
                    t.xy[8:39, 2] = t.xy[8, 2]
                    s.bodies[8:39] = s.bodies[8]
                if case == "wrong_side":
                    s.bodies[:] = 0.
                    t.xy[8:39, 2, 0] = 8.66-t.xy[8:39, 2, 0]
                if case == "no_departure":
                    s.radar[32:] = 0
                    s.ball[160:] = 0.
                if case == "teleport":
                    s.radar[32:, 3, 0] += 65
                    s.ball[160:] = 0.
                if case == "flight":
                    g.slot[19] = 8
                if case == "veto":
                    g.radar_veto[19] = True
                if case == "depth":
                    g.depth_gap[19] = True
                if case == "air_flag":
                    t.flags[22] |= AIR
                if case == "prior":
                    t.source[18, 22] = RADAR
                    t.xy[18, 22] = [69., 18.]
                prior = t.xy.copy()
                _solve(t, s, g)
                self.assertFalse(t.repairs)
                np.testing.assert_array_equal(t.xy, prior)


if __name__ == "__main__":
    unittest.main()
