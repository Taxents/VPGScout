"""Visual shape, independent clock and non-displacing shortlist controls."""
import unittest

import numpy as np

from siege_engine.vision.goal_aperture import VERSION, _basis, aperture, synchronised
from siege_engine.vision.keeper_marks import select


def sample(n=48):
    radar = np.zeros((n, 48, 5), np.uint8)
    peaks = np.zeros_like(radar)
    live = np.ones(n, bool)
    cuts = np.zeros(n, bool)
    peaks[:, 0] = [22, 64, 4, 254, 0]
    peaks[:, 1] = [200, 66, 1, 251, 0]
    # Two static subjects and unambiguous moving outfield witnesses.
    ticks = np.arange(n)
    for k in range(2, 20):
        u = 40 + 25*(k % 6) + 2*abs(((ticks+k*3) % 16)-8)
        v = 24 + 31*(k//6)
        radar[:, k, :2] = peaks[:, k, :2] = np.column_stack((u, np.full(n, v)))
        radar[:, k, 2+k%2] = 220
        peaks[:, k, 2:] = [1+3*(k % 2), 232, 0]
    return radar, peaks, live, cuts


class IndependentAperture(unittest.TestCase):
    def setUp(self):
        import torch
        self.torch = torch
        self.img = torch.full((4, 128, 224, 3), 70, dtype=torch.uint8)
        self.p = torch.zeros((4, 48, 5), dtype=torch.uint8)
        self.p[:, 0] = torch.tensor([20, 64, 4, 245, 0])
        self.p[:, 1] = torch.tensor([200, 64, 1, 251, 0])
        for y in range(-4, 5):
            for x in range(-4, 5):
                d = x*x + y*y
                if d <= 2:
                    self.img[0, 64+y, 20+x] = 15
                if 7 <= d <= 13:
                    self.img[0, 64+y, 20+x] = 145
                if abs(x) <= 1 and -2 <= y <= 2:
                    self.img[0, 64+y, 200+x] = torch.tensor([30, 120, 173])
                if 2 <= abs(x) <= 3 and abs(y) <= 1:
                    self.img[0, 64+y, 200+x] = torch.tensor([200, 100, 54])
                # Straight pitch lines, an uncoloured bright spot and
                # a dark spot without a rim are not complete silhouettes.
                if x == 0:
                    self.img[1, 64+y, 20+x] = 180
                if d <= 3:
                    self.img[1, 64+y, 200+x] = 180
                    self.img[2, 64+y, 20+x] = 15
        self.img[3] = self.img[0]
        self.p[3, 0, 2] = 1
        self.p[3, 1, 2] = 4

    def test_exact_shape_copied_without_input_or_rank_changes(self):
        a = self.p.clone()
        b = self.img.clone()
        result = aperture(self.img, self.p)
        self.assertTrue(result[0].equal(self.p[0]))
        self.assertFalse(result[1:].any())
        self.assertTrue(a.equal(self.p) and b.equal(self.img))
        self.assertTrue(result.equal(self.torch.cat(
            [aperture(self.img[i:i+1], self.p[i:i+1]) for i in range(len(self.p))])))

    def test_integer_contract_excludes_half_precision_rounding(self):
        kernel, threshold = _basis()
        np.testing.assert_array_equal(kernel, np.rint(kernel))
        np.testing.assert_array_equal(threshold, np.rint(threshold))
        self.assertLess(float(np.max(255*np.abs(kernel).sum(0))), 2**24)
        with self.assertRaises(ValueError):
            aperture(self.img[:, :-1], self.p)
        with self.assertRaises(ValueError):
            aperture(self.img, self.p[:, :-1])
        with self.assertRaises(ValueError):
            aperture(self.img.float(), self.p)


class IndependentGoalClock(unittest.TestCase):
    def test_full_field_motion_confirms_static_positions_inside_shot(self):
        r, p, live, cut = sample()
        old = [a.copy() for a in (r, p, live, cut)]
        enabled, audit = select(r, p, live, cut, aperture=p.copy())
        self.assertEqual(audit["aperture"], VERSION)
        np.testing.assert_array_equal(enabled[2:-2], p[2:-2, :2])
        for a, b in zip(old, (r, p, live, cut), strict=True):
            np.testing.assert_array_equal(a, b)
        for offset in (-3, -1, 1, 3):
            moved = np.roll(p, offset, axis=0)
            marks, _ = select(r, moved, live, cut, aperture=moved.copy())
            self.assertFalse(marks.any())
        r[:] = r[0]
        p[:] = p[0]
        self.assertFalse(synchronised(r, p, live, cut).any())

    def test_mixed_clock_cut_and_missing_shape_are_hard_barriers(self):
        r, p, live, cut = sample()
        observed = p.copy()
        observed[9, 0] = 0
        live[15] = False
        cut[28] = True
        cut[30] = True
        marks, _ = select(r, p, live, cut, aperture=observed)
        self.assertTrue(marks[8, 0].any())
        self.assertFalse(marks[9, 0].any())
        self.assertFalse(marks[14:17].any())
        self.assertFalse(marks[27:31].any())
        self.assertTrue(marks[34].any())

    def test_malformed_or_displaced_measurement_is_rejected(self):
        r, p, live, cut = sample()
        wrong = p.copy()
        wrong[20, 0, 0] += 1
        for other in (wrong, p[:, :-1], p.astype(float)):
            with self.assertRaises(ValueError):
                select(r, p, live, cut, aperture=other)

    def test_unresolved_competing_marker_still_blocks_a_claim(self):
        r, p, live, cut = sample()
        observed = p.copy()
        p[12, 21] = [23, 64, 3, 245, 1]
        marks, _ = select(r, p, live, cut, aperture=observed)
        self.assertTrue(marks[11, 0].any())
        self.assertFalse(marks[12, 0].any())
