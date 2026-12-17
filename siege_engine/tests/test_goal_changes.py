"""Falsification controls for a same-pose dissolve into a measured goal kick."""
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import formations, goal_changes
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import CAMERA_OK, CUT, ORIGIN, SCALE


def sample(right=True, yaw=0.):
    x, o = fixture(42)
    x.flags[:] |= CAMERA_OK
    x.camera[:] = [95. if right else 10., 41., .083, .55, .0011, .44]
    if yaw:
        x.yaw = np.full(len(x.flags), yaw, np.float32)
    o.pts[:] = np.arange(len(o.pts))
    pivot = 14
    def pitch(points):
        values = np.asarray(points, np.float32)
        if not right:
            values[:, 0] = 105.-values[:, 0]
        return values
    def place(points):
        return project(pitch(points), np.zeros(len(points)), x.pose(0))
    old = [(x0, y0) for x0 in [92., 96., 100.] for y0 in [30., 34., 38., 42.]]
    new = [(80., 25.), (81., 32.), (80., 43.), (82., 51.), (104., 43.)]
    for period, points in ((slice(0, pivot), old), (slice(pivot, None), new)):
        o.bodies[period, :len(points), :2] = place(points)
        o.bodies[period, :len(points), 2:4] = [40., .87]
    o.radar[pivot:pivot+16, 0, :2] = np.rint(pitch([(100., 43.)])[0]/SCALE+ORIGIN)
    o.radar[pivot:pivot+16, 0, 4] = 241
    screen = o.ball[2::5]
    screen[pivot:pivot+16, 0, :2] = place([(100., 43.)])[0]
    screen[pivot:pivot+16, 0, 2] = .94
    screen[pivot-4:pivot, 1, :2] = place([(108., 45.)])[0]
    screen[pivot-4:pivot, 1, 2] = .90
    return x, o


class PlacementChanges(unittest.TestCase):
    def test_confirmed_on_both_sides_and_yaw(self):
        for right in (False, True):
            for yaw in (0., -.19, .19):
                with self.subTest(right=right, yaw=yaw):
                    x, o = sample(right, yaw)
                    proof = []
                    self.assertEqual(goal_changes.detect(x, o, audit=proof), [[12, 14, 14]])
                    self.assertTrue(proof[0][2])
                    self.assertEqual(proof[0][4], 14)
                    self.assertFalse(x.source.any() or x.disputes.any())

    def test_quarantine_blend_no_fabricated_position_or_repeated_cut(self):
        x, o = sample()
        old = [v.copy() for v in (x.pts, x.live, o.radar, o.ball, o.bodies)]
        guard = formations.apply(x, o)
        self.assertEqual(guard, [[12, 14, 14]])
        self.assertEqual(x.meta["formation_resets"], guard)
        np.testing.assert_array_equal(np.flatnonzero(x.flags & CUT), [14])
        np.testing.assert_array_equal(np.flatnonzero(x.disputes), [12, 13])
        self.assertTrue(np.all(x.disputes[12:14] == (1 << 22)-1))
        self.assertFalse(x.source.any())
        self.assertFalse(goal_changes.detect(x, o))
        for a,b in zip(old, (x.pts, x.live, o.radar, o.ball, o.bodies), strict=True):
            np.testing.assert_array_equal(a, b)

    def test_camera_only_or_minimap_only_cannot_reset(self):
        for field in ("ball", "radar", "bodies"):
            with self.subTest(field=field):
                x, o = sample()
                getattr(o, field)[:] = 0
                self.assertFalse(goal_changes.detect(x, o))

    def test_no_reset_across_missing_clock_live_or_existing_boundary(self):
        for issue in ("time", "missing", "cut", "not_live", "quarantine"):
            with self.subTest(issue=issue):
                x, o = sample()
                if issue == "time":
                    x.pts[14:] += 1
                if issue == "missing":
                    o.pts[5*13+2] = np.iinfo(np.int64).min
                if issue == "cut":
                    x.flags[12] |= CUT
                if issue == "not_live":
                    x.flags[13] = 0
                if issue == "quarantine":
                    x.meta["misregistered_hud"] = [[13, 30]]
                self.assertFalse(goal_changes.detect(x, o))

    def test_no_static_logo_radar_overlap_or_delayed_placement(self):
        for issue in ("late", "overlap", "logo", "competing", "separate"):
            with self.subTest(issue=issue):
                x, o = sample()
                if issue == "late":
                    o.radar = np.roll(o.radar, 11, axis=0)
                if issue == "overlap":
                    o.radar[:, 0, 3] = 214
                if issue == "logo":
                    o.ball[:, 0] = o.ball[5*15+2, 0]
                if issue == "competing":
                    o.radar[:, 1] = o.radar[:, 0]
                    o.radar[:, 1, 0] -= 3
                if issue == "separate":
                    o.ball[2::5, 0, 0] -= 144
                self.assertFalse(goal_changes.detect(x, o))

    def test_no_counting_duplicate_or_unconfirmed_measurements(self):
        for issue in ("one", "copies", "duplicate_dot", "duplicate_foot", "occluded"):
            with self.subTest(issue=issue):
                x, o = sample()
                if issue == "one":
                    o.ball[5*15:, 0] = 0
                if issue == "copies":
                    o.bodies[:14, :12] = o.bodies[2, 0]
                if issue == "duplicate_dot":
                    o.radar[15:] = 0
                    o.radar[14, 1:15] = o.radar[14, 0]
                if issue == "duplicate_foot":
                    o.bodies[10, 1:] = 0
                if issue == "occluded":
                    o.bodies[14:, 6:18] = o.bodies[12, :12]
                    o.bodies[14:, 6:18, 3] = .31
                self.assertFalse(goal_changes.detect(x, o))

    def test_frame_pan_and_unchanged_formation_rejected(self):
        x, o = sample()
        o.bodies[14:] = o.bodies[10]
        self.assertFalse(goal_changes.detect(x, o))
        x, o = sample()
        x.camera[:14, 0] -= 12.
        self.assertFalse(goal_changes.detect(x, o))
