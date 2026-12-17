"""An impossible endpoint cannot license or suppress unrelated ball geometry."""
import unittest

import numpy as np

from siege_engine.tracking import ball, ball_flight, ball_segments
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(*, left=True, right=False, high=False):
    n = 22
    source = Observations.empty(125, n, [1, 30000], clock="presentation", origin_pts=0)
    source.live[:] = True
    q = np.arange(n*5)
    source.pts[:] = q*1000+np.rint(np.sin(q*.8)*95).astype(np.int64)
    track = Timeline.empty(125, source.pts[2::5], [1, 30000], origin_pts=0)
    track.flags[:] = LIVE | CAMERA_OK
    track.camera[:] = [52.5, 35., .095, .48, .001225, .43]
    at = np.arange(5, 17)
    dt = (source.pts-source.pts[5*at[0]+2])/30000.
    positions = np.column_stack((43.+8.*dt, 31.+1.8*dt))
    z = 1.8+3.3*dt-1.6*dt**2 if high else np.zeros(len(q))
    exposed = (q >= at[0]*5) & (q < (at[-1]+1)*5)
    pose = np.repeat(track.camera, 5, axis=0)
    source.ball[exposed, 2, :2] = ball_flight.project(positions[exposed], z[exposed], pose[exposed])
    source.ball[exposed, 2, 2] = .98
    source.radar[at, 3, :2] = np.rint(positions[5*at+2]/SCALE+ORIGIN)
    source.radar[at, 3, 4] = 250
    for index, valid, code in ((at[0]-1, left, RADAR), (at[-1]+1, right, CAMERA)):
        if valid:
            track.source[index, 22] = code
            track.xy[index, 22] = positions[5*index+2]+[0., 15.]
            track.sigma[index, 22] = 11
    return track, source, at


def _recheck(track, source, rows, *, air=False, unmeasured=False):
    n = len(track.flags)
    c = ball.candidates(source, track)
    flight = ball_flight.Flights.empty(n)
    scores = np.zeros((n, 13))
    j = np.full(len(rows), 8 if air else 2)
    if air:
        flight.ray[rows] = 2
        flight.slot[rows] = 8
        flight.z[rows] = c.height[rows, 0, 2]
        flight.xy[rows] = c.xy[rows, 8]
        if unmeasured:
            j[:] = 12
            flight.slot[rows] = 12
    scores[rows, j] = .98
    ball_segments.recover(track, source, c, flight, scores, [(rows, j)], np.zeros(n, bool))


class BallSegmentTests(unittest.TestCase):
    def test_conflicting_edges_leave_both_ends_untouched(self):
        for left, right in ((True, False), (False, True), (True, True)):
            with self.subTest(left=left, right=right):
                track, source, rows = _scene(left=left, right=right)
                original = track.xy.copy()
                direct = track.direct
                _recheck(track, source, rows)
                selected = track.source[:, 22] == ESTIMATE
                self.assertGreaterEqual(selected.sum(), 4)
                self.assertTrue(track.ball_disputed[selected].all())
                self.assertTrue(track.contact_blocked[selected].all())
                self.assertTrue((track.sigma[selected, 22] >= 26).all())
                self.assertTrue(all(item[-1] == 11 for item in track.repairs))
                np.testing.assert_array_equal(track.xy[direct], original[direct])
                np.testing.assert_array_equal(track.direct, direct)
                if left:
                    self.assertFalse(selected[rows[0]])
                if right:
                    self.assertFalse(selected[rows[-1]])
                self.assertFalse(track.summary()["ball_jumps"])

    def test_live_ball_association_recovers_only_a_measured_interior(self):
        track, source, rows = _scene()
        ball.recover(track, source, fresh=True)
        recovered = [repair for repair in track.repairs if repair[-1] == 11]
        self.assertTrue(recovered)
        self.assertFalse(track.supported[rows[0], 22])
        self.assertTrue(track.direct[rows[0]-1, 22])
        for _, start, stop, _, _, _ in recovered:
            self.assertTrue(track.ball_disputed[start:stop].all())
            self.assertFalse(track.direct[start:stop, 22].any())

    def test_cuts_setups_teleports_and_old_evidence_are_barriers(self):
        for flag in (CUT, RESTART, STOP, PHASE):
            with self.subTest(flag=flag):
                t, s, rows = _scene()
                t.flags[11] |= flag
                _recheck(t, s, rows)
                self.assertFalse(t.supported[rows, 22].any())
        t, s, rows = _scene()
        t.meta["formation_resets"] = [[8, 10, 12]]
        _recheck(t, s, rows)
        self.assertFalse(t.supported[7:13, 22].any())
        t, s, rows = _scene()
        t.xy[11, 22] = [66., 29.]
        t.source[11, 22] = CAMERA
        _recheck(t, s, rows)
        self.assertEqual(t.supported[rows, 22].sum(), 1)
        np.testing.assert_array_equal(t.xy[11, 22], [66., 29.])

    def test_no_independent_measurements_no_recovery(self):
        for fault in ("no_anchor", "clock", "centre", "repeat", "shuffle", "no_hud", "no_ray"):
            with self.subTest(fault=fault):
                t, s, rows = _scene(left=fault != "no_anchor")
                parts = np.arange(len(s.pts))%5
                if fault == "clock":
                    s.pts[:] = np.repeat(s.pts[2::5], 5)
                if fault == "centre":
                    s.ball[parts != 2] = 0.
                if fault == "repeat":
                    s.ball[:] = np.repeat(s.ball[2::5], 5, axis=0)
                if fault == "shuffle":
                    grid = s.ball.reshape((-1, 5, 8, 3))
                    grid[:] = grid[:, [3, 0, 2, 4, 1]]
                if fault == "no_hud":
                    s.radar[:] = 0
                if fault == "no_ray":
                    s.ball[:] = 0.
                _recheck(t, s, rows)
                self.assertFalse(t.supported[rows, 22].any())

    def test_bad_match_or_substituted_ray_cannot_support_a_segment(self):
        for fault in ("match", "timebase", "reference", "substituted"):
            with self.subTest(fault=fault):
                track, source, rows = _scene()
                if fault == "match":
                    source.meta["match_id"] += 1
                if fault == "timebase":
                    source.meta["timebase"] = [1, 20000]
                if fault == "reference":
                    source.live[rows] = False
                if fault == "substituted":
                    source.ball[:, 1] = source.ball[:, 2]
                    source.ball[:, 2, 2] = .10
                _recheck(track, source, rows)
                self.assertFalse(track.supported[rows, 22].any())

    def test_visible_interior_without_a_sensor_has_a_hole(self):
        t, s, rows = _scene()
        s.ball[5*11+2] = 0.
        _recheck(t, s, rows)
        self.assertFalse(t.supported[11, 22])
        self.assertTrue(t.supported[12:17, 22].all())

    def test_height_needs_real_selected_footprints_and_ordered_native_rays(self):
        for fault in ("none", "virtual", "flat", "missing", "repeat"):
            with self.subTest(fault=fault):
                t, s, rows = _scene(high=fault != "flat")
                if fault == "missing":
                    s.ball[np.arange(len(s.pts))%5 != 2] = 0.
                if fault == "repeat":
                    s.ball[:] = np.repeat(s.ball[2::5], 5, axis=0)
                _recheck(t, s, rows, air=True, unmeasured=fault == "virtual")
                air = (t.flags & AIR) != 0
                if fault != "none":
                    self.assertFalse(air.any())
                    self.assertFalse(t.supported[rows, 22].any())
                    continue
                self.assertGreaterEqual(air.sum(), 3)
                self.assertTrue(np.all(t.z[air] > 1.1))
                self.assertTrue(t.ball_disputed[air].all())
                self.assertFalse(t.direct[air, 22].any())


if __name__ == "__main__":
    unittest.main()
