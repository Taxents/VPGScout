"""Camera arrows and team colours can overlap a registered HUD tile."""
import unittest

import numpy as np
import torch

from siege_engine.vision import ball_cross


def tile(colour=(16, 179, 232), kind="cross", x=116, y=58, alpha=1.):
    v, u = np.mgrid[:128, :224]
    u, v = u-x, v-y
    dx, dy = abs(u), abs(v)
    major, minor = np.maximum(dx, dy), np.minimum(dx, dy)
    if kind == "cross":
        a = (minor <= 1) & (major <= 4)
    elif kind == "disc":
        a = dx*dx+dy*dy <= 10
    elif kind == "ring":
        a = ((dx*dx+dy*dy <= 19) & (dx*dx+dy*dy >= 6))
    elif kind == "triangle":
        a = (v >= -3) & (v <= 5) & (2*dx <= 6-v)
    elif kind == "arrow":
        a = (v >= -1) & (v <= 5) & (2*dx <= 7-v)
    elif kind == "reticle":
        a = ((dx < 8) & (dy < 2)) | ((dy < 4) & (dx < 3))
    else:
        raise ValueError(kind)
    background = np.array([59, 140, 94.])
    out = background+(colour-background)*a[:, :, None]*alpha
    return torch.as_tensor(np.rint(out).astype(np.uint8))


def measure(images):
    batch = torch.stack(images)
    with torch.inference_mode():
        out = ball_cross.read(batch)
    if out.dtype != torch.uint8 or out.device != batch.device:
        raise AssertionError("A HUD feature escaped its source device or precision")
    return out.numpy()


class CrossDetectorTests(unittest.TestCase):
    def test_isolated_amber_marker_and_both_limits(self):
        points = [(116, 58), (9, 4), (214, 123)]
        peaks = measure([tile(x=x, y=y) for x, y in points])
        self.assertEqual(peaks.shape, (3, 6, 6))
        np.testing.assert_array_equal(peaks[:, 0, :2], points)
        self.assertTrue((ball_cross.strength(peaks)[:, 0] > .58).all())
        self.assertFalse(peaks[peaks[:, :, 2] == 0].any())

    def test_dim_and_two_competing_crosses_remain_distinct(self):
        left = tile(x=72, alpha=.28)
        right = tile(x=165, alpha=.28)
        combined = left.clone()
        combined[:, 112:] = right[:, 112:]
        peaks = measure([combined])[0]
        self.assertEqual(set(peaks[:2, 0].tolist()), {72, 165})
        self.assertTrue((peaks[:2, 2] > 100).all())
        self.assertAlmostEqual(int(peaks[0, 2]), int(peaks[1, 2]), delta=1)

    def test_no_stale_points_and_no_palette_assumption(self):
        palette = [(244, 244, 244), (18, 25, 250), (220, 76, 15), (90, 160, 95)]
        peaks = measure([tile(alpha=0.), tile(colour=(0, 250, 250), kind="reticle")]
                        + [tile(colour=c) for c in palette])
        self.assertFalse(peaks.any())

    def test_not_a_ring_disc_or_filled_indicator(self):
        shapes = ["disc", "ring", "triangle", "arrow"]
        alternatives = measure([tile(kind=s) for s in shapes])
        self.assertLess(ball_cross.strength(alternatives).max(), .50)

    def test_separate_native_exposures_and_repeated_batches(self):
        points = [(81, 76), (90, 76), (93, 82), (98, 79), (103, 74)]
        frames = [tile(x=x, y=y) for x, y in points]
        bank = measure(frames)
        np.testing.assert_array_equal(bank[:, 0, :2], points)
        np.testing.assert_array_equal(measure(frames[::-1]), bank[::-1])

    def test_banks_are_validated_early(self):
        self.assertEqual(tuple(ball_cross.read(torch.empty(
            (0, 128, 224, 3), dtype=torch.uint8)).shape), (0, 6, 6))
        for bad in (torch.zeros((1, 128, 224, 3)), tile(), tile()[None, :100]):
            with self.assertRaises(ValueError):
                ball_cross.read(bad)
        for bad in (np.zeros((2, 6, 5), np.uint8), np.zeros((2, 6, 6), np.float32)):
            with self.assertRaises(ValueError):
                ball_cross.strength(bad)
