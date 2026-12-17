"""An existing flight may validate nearby, individually measured heights."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from siege_engine.tracking import ball, ball_flight, ball_depth
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CAMERA_OK, CUT, ESTIMATE, PHASE, RADAR, RESTART, STOP, Timeline,
)
from siege_engine.tests.test_ball_segments import _scene


def _launch():
    track, source, _ = _scene(left=False, high=True)
    # Cached solve and sensor clocks are independently owned arrays.
    track.pts = track.pts.copy()
    c = ball.candidates(source, track)
    flight = ball_flight.Flights.empty(len(track.pts))
    anchors = np.arange(10, 12)
    track.xy[anchors, 22] = c.xy[anchors, 8]
    track.source[anchors, 22] = RADAR
    track.sigma[anchors, 22] = 13
    track.z[anchors] = c.height[anchors, 0, 2]
    track.flags[anchors] |= AIR
    return track, source, flight


def _run(track, source, flight):
    c = ball.candidates(source, track)
    ball_depth.recover(track, source, c, flight)


def _low_arc(track, source):
    dt = (source.pts-source.pts[27])/30000.
    positions = np.column_stack((43.+8.*dt, 31.+1.8*dt))
    z = 1.15+1.6*dt-.5*dt**2
    poses = np.repeat(track.camera, 5, axis=0)
    source.ball[:, 2, :2] = ball_flight.project(positions, z, poses)
    c = ball.candidates(source, track)
    track.z[10:12] = c.height[10:12, 0, 2]
    return c


class BallDepthTests(unittest.TestCase):
    def test_only_selected_pairs_are_added_and_stay_disputed_after_roundtrip(self):
        track, source, flight = _launch()
        direct = track.direct
        before = track.xy.copy()
        _run(track, source, flight)
        anchors = np.arange(10, 12)
        added = np.r_[7:10, 12:15]
        np.testing.assert_array_equal(np.flatnonzero(track.ball_disputed), added)
        self.assertTrue((track.source[added, 22] == ESTIMATE).all())
        self.assertTrue((track.sigma[added, 22] >= 26).all())
        self.assertTrue(track.contact_blocked[added].all())
        self.assertTrue((track.flags[added] & AIR).all())
        np.testing.assert_array_equal(track.direct, direct)
        np.testing.assert_array_equal(track.xy[anchors], before[anchors])
        c = ball.candidates(source, track)
        np.testing.assert_array_equal(track.xy[added, 22], c.xy[added, 8])
        np.testing.assert_array_equal(track.z[added], c.height[added, 0, 2])
        self.assertTrue(all(item[-1] == 12 for item in track.repairs))
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder)/"arc.npz"
            digest = track.save(filename)
            recovered = Timeline.load(filename, digest)
            self.assertEqual(recovered.repairs, track.repairs)
            np.testing.assert_array_equal(recovered.flags, track.flags)
            np.testing.assert_array_equal(recovered.source, track.source)
            np.testing.assert_allclose(recovered.z, track.z, atol=.0051)
        _run(recovered, source, flight)
        np.testing.assert_array_equal(recovered.supported, track.supported)
        self.assertFalse(recovered.summary()["ball_jumps"])

    def test_disputed_exact_footprint_can_gain_only_height(self):
        for kind in ("disputed", "direct", "trusted", "offset", "prior_z"):
            with self.subTest(kind=kind):
                t, s, g = _launch()
                c = ball.candidates(s, t)
                t.xy[9, 22] = c.xy[9, 8]
                t.source[9, 22] = RADAR if kind == "direct" else ESTIMATE
                t.sigma[9, 22] = 27
                if kind != "trusted":
                    t.disputes[9] |= ball.BALL_BIT
                if kind == "offset":
                    t.xy[9, 22, 0] += .15
                if kind == "prior_z":
                    t.z[9] = .2
                before = [a[9].copy() for a in (t.xy, t.source, t.sigma, t.disputes)]
                # The candidate graph precedes any unresolved-path flags.
                ball_depth.recover(t, s, c, g)
                for a, b in zip(before, (t.xy, t.source, t.sigma, t.disputes)):
                    np.testing.assert_array_equal(a, b[9])
                if kind == "disputed":
                    self.assertEqual(t.z[9], c.height[9, 0, 2])
                    self.assertTrue(t.contact_blocked[9])
                elif kind == "prior_z":
                    self.assertAlmostEqual(t.z[9], .2)
                else:
                    self.assertFalse(np.isfinite(t.z[9]))

    def test_centre_success_without_clock_or_independent_phases_is_insufficient(self):
        faults = ("timebase", "match", "clock", "repeat", "shuffle", "missing_pts",
                  "stale_centres", "missing_ray", "no_hud", "no_motion", "different_anchor")
        for fault in faults:
            with self.subTest(fault=fault):
                t, s, g = _launch()
                if fault == "timebase":
                    s.meta["timebase"] = [1, 29500]
                if fault == "match":
                    s.meta["match_id"] += 1
                if fault == "clock":
                    s.meta["clock"] = "index"
                if fault == "repeat":
                    s.ball[:] = np.repeat(s.ball[2::5], 5, 0)
                if fault == "shuffle":
                    grid = s.ball.reshape((-1, 5, 8, 3))
                    grid[:] = grid[:, [3, 0, 2, 4, 1]]
                if fault == "missing_pts":
                    s.pts[54] = np.iinfo(np.int64).min
                if fault == "stale_centres":
                    s.pts[2::5] += 1
                if fault == "missing_ray":
                    s.ball[5*10+2] = 0.
                if fault == "no_hud":
                    s.radar[10] = 0
                if fault == "no_motion":
                    s.ball[np.arange(len(s.pts))%5 != 2] = 0.
                if fault == "different_anchor":
                    t.z[10] += .12
                _run(t, s, g)
                self.assertEqual(t.supported[:, 22].sum(), 2)
                self.assertFalse(t.repairs)

    def test_mixed_formation_and_phase_transitions_never_extend_the_arc(self):
        for fault in (CUT, RESTART, PHASE, STOP, "mixed", "invisible", "no_pose", "radar_veto"):
            with self.subTest(fault=fault):
                t, s, g = _launch()
                if fault == "mixed":
                    t.meta["formation_resets"] = [[8, 9, 10]]
                elif fault == "invisible":
                    s.live[9] = False
                elif fault == "no_pose":
                    t.flags[9] &= 255-CAMERA_OK
                elif fault == "radar_veto":
                    g.radar_veto[9] = True
                elif fault == CUT:
                    t.flags[10] |= CUT
                else:
                    t.flags[9] |= fault
                _run(t, s, g)
                self.assertFalse(t.supported[:10, 22].any())

    def test_near_boot_low_flash_is_rejected(self):
        for close in (False, True):
            with self.subTest(close=close):
                t, s, g = _launch()
                c = _low_arc(t, s)
                self.assertTrue(1.15 < c.height[7, 0, 2] < 1.9)
                if close:
                    pixel = ball_flight.project(c.xy[7, 8], np.asarray(0.), t.pose(7))
                    s.bodies[7, 0, :4] = [*pixel, 40., .98]
                _run(t, s, g)
                self.assertEqual(t.supported[7, 22], not close)
                self.assertTrue(t.supported[8, 22])

    def test_competing_ground_peak_earlier_ray_and_impossible_rejoin(self):
        for fault in ("flat", "ray", "virtual", "jump", "teleport", "flare"):
            with self.subTest(fault=fault):
                t, s, g = _launch()
                c = ball.candidates(s, t)
                if fault == "flat":
                    q = np.arange(len(s.pts))
                    dt = (s.pts-s.pts[27])/30000.
                    xy = np.column_stack((43.+8.*dt, 31.+1.8*dt))
                    pose = np.repeat(t.camera, 5, axis=0)
                    s.ball[:, 1, :2] = ball_flight.project(xy, np.zeros(len(q)), pose)
                    s.ball[:, 1, 2] = .99
                elif fault in ("ray", "virtual"):
                    g.slot[9] = 8 if fault == "ray" else 12
                    g.ray[9] = 3 if fault == "ray" else 2
                    g.z[9] = c.height[9, 0, 2]
                    g.xy[9] = c.xy[9, 8]
                elif fault == "jump":
                    t.xy[7, 22] = [78., 32.]
                    t.source[7, 22] = CAMERA
                elif fault == "teleport":
                    s.radar[9, 3, 0] += 9
                elif fault == "flare":
                    s.ball[47, 2, 1] -= 50.
                _run(t, s, g)
                self.assertFalse(t.supported[9, 22])
                self.assertFalse(t.summary()["ball_jumps"])


if __name__ == "__main__":
    unittest.main()
