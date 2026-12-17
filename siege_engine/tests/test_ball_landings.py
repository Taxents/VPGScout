"""A reticle, a body silhouette or a smooth bearing alone is not a flight."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.tracking import ball, ball_flight, ball_landings
from siege_engine.tracking.timeline import (
    AIR, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(*, yaw=False, pitch_static=False, continued=False, low=False):
    n, start, end = 24, 5, 17
    source = Observations.empty(125, n, [1, 30000], clock="presentation", origin_pts=0)
    q = np.arange(n * 5)
    source.live[:] = True
    source.pts[:] = q * 1000 + np.rint(np.sin(q * .81) * 55).astype(np.int64)
    track = Timeline.empty(125, source.pts[2::5].copy(), [1, 30000], origin_pts=0)
    track.flags[:] = LIVE | CAMERA_OK
    track.camera[:] = [48., 36., .095, .48, .001225, .43]
    if not pitch_static:
        track.camera[:, 0] += 3. * (track.time - track.time[start])
    if yaw:
        track.yaw = np.full(n, -.095, np.float32)

    # A two-second, mildly curving ball. Cameras see the trajectory and a
    # pair of anonymous header silhouettes, without a HUD ball or player IDs.
    duration = track.time[end] - track.time[start]
    u = (source.pts - track.pts[start]) / (30000. * duration)
    fit = np.array([[41., 31., 1.8], [62., 44., 2.], [1.45, .90, 3.9]])
    if low:
        fit[:, 2] = [.15, .12, .48]
    point = ball_flight._basis(u) @ fit
    camera = np.repeat(track.pose(), 5, axis=0)
    if not pitch_static:
        camera[:, 0] = track.camera[start, 0] + 3. * duration * u
    projected = ball_flight.project(point[:, :2], point[:, 2], camera)
    visible = ((q >= 5 * start + 2) & (q <= 5 * end + 2)) | continued
    source.ball[visible, 2, :2] = projected[visible]
    source.ball[visible, 2, 2] = .97
    ticks = np.array([start, end])
    feet = ball_flight.project(fit[:2, :2], np.zeros(2), track.pose(ticks))
    source.bodies[ticks, 7, :4] = np.column_stack((feet, [36., 40.], [.96, .94]))

    # Hold the last reticle in one turf patch. Interception precedes the
    # intended landing. The mark must never be copied in as the ball.
    z0, z1, bend = fit[:, 2]
    impact = np.roots([-4 * bend, 4 * bend + z1 - z0, z0]).max()
    site = (ball_flight._basis(np.array(impact)) @ fit)[:2]
    painted = np.arange(10, end)
    source.landing_marks = np.zeros((n, 3, 3), np.float32)
    source.meta["landing_marks"] = {"reader": "pitch-cross-v1"}
    markers = np.broadcast_to(site, (len(painted), 2))
    source.landing_marks[painted, 0, :2] = ball_flight.project(
        markers, np.zeros(len(painted)), track.pose(painted))
    source.landing_marks[painted, 0, 2] = .96
    return track, source, point[2::5]


def _solve(track, source, flight=None, *, seal=True):
    if seal:
        source.seal_landing()
    if flight is None:
        flight = ball_flight.Flights.empty(len(track.pts))
    candidates = ball.candidates(source, track)
    ball_landings.recover(track, source, candidates, flight)


class BallLandingTests(unittest.TestCase):
    def test_real_bearings_only_anonymous_and_clocked(self):
        for yaw in (False, True):
            with self.subTest(yaw=yaw):
                t, o, path = _scene(yaw=yaw)
                _solve(t, o)
                observed = np.flatnonzero(t.supported[:, 22])
                self.assertGreaterEqual(len(observed), 8)
                self.assertTrue(((observed > 5) & (observed < 17)).all())
                self.assertTrue((t.flags[observed] & AIR).all())
                self.assertTrue(t.ball_disputed[observed].all())
                self.assertTrue(t.contact_blocked[observed].all())
                self.assertTrue((t.source[observed, 22] == ESTIMATE).all())
                self.assertTrue((t.sigma[observed, 22] >= 27).all())
                self.assertFalse(t.direct[:, 22].any())
                self.assertTrue(all(entry[-1] == 15 for entry in t.repairs))
                np.testing.assert_allclose(t.xy[observed, 22], path[observed, :2], atol=.45)
                np.testing.assert_allclose(t.z[observed], path[observed, 2], atol=.22)
                reprojection = ball_flight.project(t.xy[observed, 22], t.z[observed], t.pose(observed))
                np.testing.assert_allclose(reprojection, o.ball[5*observed+2, 2, :2], atol=.002)
                with tempfile.TemporaryDirectory() as folder:
                    file = Path(folder) / "trajectory.npz"
                    t.save(file)
                    loaded = Timeline.load(file)
                    np.testing.assert_array_equal(t.disputes, loaded.disputes)
                    self.assertEqual(t.repairs, loaded.repairs)

    def test_no_mark_only_contact_or_fitted_fill(self):
        for variant in ("empty", "no_start", "no_finish", "single", "wrong", "constant",
                        "no_bearings", "no_witness", "low", "continued", "static"):
            with self.subTest(variant=variant):
                t, o, _ = _scene(pitch_static=variant == "static", low=variant == "low",
                                 continued=variant == "continued")
                if variant == "empty":
                    o.landing_marks.fill(0)
                if variant == "no_start":
                    o.bodies[5] = 0
                if variant == "no_finish":
                    o.bodies[17] = 0
                if variant == "single":
                    o.landing_marks[:16] = 0
                if variant == "wrong":
                    o.landing_marks[10:17, 0, 0] -= 115
                if variant == "constant":
                    o.landing_marks[10:17] = o.landing_marks[13]
                if variant == "no_bearings":
                    o.ball[2::5] = 0
                if variant == "no_witness":
                    o.ball[1::5] = 0
                    o.ball[3::5] = 0
                _solve(t, o)
                self.assertFalse(t.supported[:, 22].any())

    def test_missing_centre_with_real_subframes_cannot_create_a_sample(self):
        t, o, _ = _scene()
        o.ball[5*11+2] = 0
        _solve(t, o)
        self.assertFalse(t.supported[11, 22])
        self.assertTrue(np.isnan(t.z[11]))

    def test_cut_uncertainty_clock_and_formation_boundaries(self):
        for flag in (CUT, STOP, RESTART, PHASE, "inactive", "clock", "body", "dispute", "wipe"):
            with self.subTest(flag=flag):
                t, o, _ = _scene()
                if flag == "inactive":
                    t.flags[11] = 0
                    o.live[11] = False
                    o.landing_marks[11] = 0
                elif flag == "clock":
                    t.pts[11] += 1
                elif flag == "body":
                    t.flags[11] = LIVE
                elif flag == "dispute":
                    t.disputes[11] |= ball.BALL_BIT
                elif flag == "wipe":
                    t.meta["formation_resets"] = [[10, 11, 12]]
                else:
                    t.flags[11] |= flag
                _solve(t, o)
                self.assertFalse(t.supported[:, 22].any())

    def test_bound_reader_and_existing_track_are_immutable(self):
        t, o, _ = _scene()
        o.seal_landing()
        o.ball[53, 2, 0] += 1.
        with self.assertRaises(ValueError):
            _solve(t, o, seal=False)
        t, o, _ = _scene()
        t.source[11, 22] = RADAR
        t.xy[11, 22] = [50.5, 22.2]
        t.sigma[11, 22] = 15
        snapshot = t.xy.copy()
        _solve(t, o)
        np.testing.assert_array_equal(t.xy, snapshot)
        self.assertFalse(t.repairs)


    def test_out_of_order_subframes_and_competing_forecasts(self):
        for variant in ("reversed", "absent", "competing", "between", "invalid_pose", "offset"):
            with self.subTest(variant=variant):
                t, o, _ = _scene()
                if variant == "reversed":
                    o.ball[1::5], o.ball[3::5] = o.ball[3::5].copy(), o.ball[1::5].copy()
                if variant == "absent":
                    o.pts[1::5] = o.pts[3::5] = np.iinfo(np.int64).min
                if variant == "competing":
                    o.landing_marks[11, 1] = o.landing_marks[11, 0]
                    o.landing_marks[11, 1, 0] -= 200.
                if variant == "between":
                    o.landing_marks[7:10, 0] = o.landing_marks[10:13, 0]
                    o.landing_marks[7:10, 0, 0] -= 200.
                if variant == "invalid_pose":
                    t.camera[12, 2] = 0.
                if variant == "offset":
                    t.meta["timebase"] = [1, 30001]
                _solve(t, o)
                self.assertFalse(t.supported[:, 22].any())

    def test_incompatible_independent_footprint_or_altitude_vetoes_path(self):
        for variant in ("height", "footprint", "radar", "launch", "landing"):
            with self.subTest(variant=variant):
                t, o, path = _scene()
                o.seal_landing()
                f = ball_flight.Flights.empty(len(t.pts))
                c = ball.candidates(o, t)
                if variant == "radar":
                    i, j, ray = 10, 0, 2
                    c.quality[i, ball.N_IMAGE+j] = .95
                    c.conflict[i, j] = .06
                    c.error[i, j, ray] = .12
                    c.height[i, j, ray] = 2.
                    c.xy[i, ball.N_IMAGE+j] = path[i, :2] - [0., 4.]
                else:
                    i = {"launch": 5, "landing": 17}.get(variant, 10)
                    f.slot[i] = ball.N_IMAGE
                    f.xy[i] = path[i, :2]
                    f.z[i] = path[i, 2]
                    if variant == "height":
                        f.z[i] -= 2.
                    else:
                        f.xy[i, 1] -= 4.
                ball_landings.recover(t, o, c, f)
                self.assertFalse(t.supported[:, 22].any())

    def test_static_distractor_and_primary_peak_swap(self):
        t, o, path = _scene(yaw=True)
        o.ball[:, 0] = [360., 230., .995]
        o.ball[57, 7] = o.ball[57, 2]
        o.ball[57, 2] = 0.
        _solve(t, o)
        self.assertTrue(t.supported[11, 22])
        np.testing.assert_allclose(t.xy[11, 22], path[11, :2], atol=.45)
        np.testing.assert_allclose(t.z[11], path[11, 2], atol=.20)

    def test_full_solver_leaves_airborne_evidence_disputed(self):
        t, o, _ = _scene()
        o.seal_landing()
        ball.recover(t, o, fresh=True)
        repairs = [entry for entry in t.repairs if entry[-1] == 15]
        self.assertTrue(repairs)
        for slot, a, b, _, _, _ in repairs:
            self.assertEqual(slot, 22)
            self.assertTrue(t.ball_disputed[a:b].all())
            self.assertFalse(t.direct[a:b, 22].any())
            self.assertTrue(t.contact_blocked[a:b].all())
