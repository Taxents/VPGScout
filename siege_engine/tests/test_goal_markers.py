"""Only timestamped, uncontested goal-end silhouettes reach the shortlist."""
import unittest
import numpy as np

from siege_engine.vision.keeper_marks import select


class GoalMarkerReadout(unittest.TestCase):
    def setUp(self):
        self.p = np.zeros((12, 48, 5), np.uint8)
        self.r = np.zeros_like(self.p)
        self.live = np.ones(12, bool)
        self.cut = np.zeros(12, bool)
        self.p[:, 0] = [22, 62, 4, 255, 0]
        self.p[:, 1] = [200, 70, 1, 191, 8]

    def read(self):
        return select(self.r, self.p, self.live, self.cut)

    def test_exact_both_ends_and_no_primary_mutation(self):
        copies = [a.copy() for a in (self.r, self.p, self.live, self.cut)]
        marks, stats = self.read()
        self.assertEqual(stats, {"seen": 24, "kept": 24})
        self.assertEqual(marks.dtype, np.uint8)
        np.testing.assert_array_equal(marks, self.p[:, :2])
        for old, current in zip(copies, (self.r, self.p, self.live, self.cut), strict=True):
            np.testing.assert_array_equal(old, current)

    def test_a_shape_is_not_an_orientation_or_a_role(self):
        self.p[:, 1, 2] = 4
        self.p[:, 1, 0] = 197
        marks, _ = self.read()
        np.testing.assert_array_equal(marks, self.p[:, :2])
        self.assertTrue(np.all(marks[:, :, 2] == 4))

    def test_reject_crowding_opposition_and_ball(self):
        self.r[2, 0] = [22, 62, 220, 4, 0]
        self.r[3, 0] = [22, 62, 0, 0, 98]
        self.p[4, 2] = [24, 62, 3, 192, 4]
        self.p[5, 0, 3] = 189
        self.p[6, 0, 4] = 37
        marks, _ = self.read()
        self.assertFalse(marks[2:7, 0].any())
        np.testing.assert_array_equal(marks[:, 1], self.p[:, 1])

    def test_never_admit_alone_over_a_break_or_copy_into_an_empty_frame(self):
        self.live[1] = False
        self.cut[3] = True
        self.p[5:7, 1] = 0
        self.p[7, 1, 2] = 4
        self.p[9, 0, 0] = 37
        marks, _ = self.read()
        self.assertFalse(marks[:3].any())
        self.assertFalse(marks[5:8, 1].any())
        self.assertFalse(marks[9, 0].any())
        np.testing.assert_array_equal(marks[10:], self.p[10:, :2])

    def test_malformed_bank_rejected(self):
        for r, p in ((self.r[:, :-1], self.p), (self.r, self.p.astype(float))):
            with self.assertRaises(ValueError):
                select(r, p, self.live, self.cut)
