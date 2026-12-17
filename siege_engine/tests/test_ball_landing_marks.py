"""An aim reticle and the various controller symbols can share one frame."""
import unittest

import numpy as np
import torch

from siege_engine.vision import landing_marks


def exposure():
    return np.broadcast_to(np.array([88, 123, 51], np.uint8), (540, 960, 3)).copy()


def stamp(frame, kind, x=405, y=270, colour=(234, 255, 24)):
    v, u = np.mgrid[-9:9:.25, -12:12:.25]
    dx, dy = abs(u - .1), abs(v - .3)
    r = np.hypot(u, v)
    if kind == "plus":
        shape = ((dx < 6.) & (dy < .86)) | ((dy < 2.8) & (dx < 1.65))
    elif kind == "star":
        shape = (r < 4.5) & (r > 1.75 + .8 * np.cos(5 * np.arctan2(v, u)))
    elif kind == "controller":
        shape = (v > -3) & (v < 5) & (2 * dx < 5 - v)
    elif kind == "ring":
        shape = (r < 4.5) & (r > 3.1)
    elif kind == "dot":
        shape = r < 4.
    elif kind == "bar":
        shape = (dx < 6.) & (dy < 1.5)
    elif kind == "oval":
        shape = (dx / 6.) ** 2 + (dy / 2.5) ** 2 < 1.
    elif kind == "hud":
        shape = (np.minimum(dx, dy) <= 1.5) & (np.maximum(dx, dy) < 4.)
    else:
        raise ValueError(kind)
    alpha = shape.reshape(18, 4, 24, 4).mean((1, 3))[:, :, None]
    patch = frame[y-9:y+9, x-12:x+12]
    patch[:] = np.rint(patch * (1 - alpha) + np.asarray(colour) * alpha).astype(np.uint8)


def detect(frames):
    batch = torch.from_numpy(np.stack(frames))
    snapshot = batch.clone()
    result = landing_marks.read(batch)
    if not torch.equal(batch, snapshot):
        raise AssertionError("Reader mutated shared image storage")
    if result.dtype != torch.float32 or result.device != batch.device:
        raise AssertionError("Reader changed precision or device")
    return result.numpy()


class LandingMarksTests(unittest.TestCase):
    def test_isolated_and_empty_no_bodies_required(self):
        positive = exposure()
        stamp(positive, "plus")
        points = detect([positive, exposure()])
        self.assertEqual(points.shape, (2, 3, 3))
        np.testing.assert_allclose(points[0, 0, :2], [405., 270.], atol=.9)
        self.assertGreater(points[0, 0, 2], .86)
        self.assertLessEqual(points[0, 0, 2], 1.)
        self.assertFalse(points[0, 1:].any())
        self.assertFalse(points[1].any())

    def test_distinct_peaks_and_duplicate_seeds(self):
        frame = exposure()
        for x, y in ((285, 430), (612, 128)):
            stamp(frame, "plus", x, y)
        stamp(frame, "star")
        points = detect([frame])[0]
        self.assertEqual(np.count_nonzero(points[:, 2]), 2)
        ordered = points[:2][points[:2, 0].argsort()]
        np.testing.assert_allclose(ordered[:, :2], [[285., 430.], [612., 128.]], atol=.9)
        self.assertFalse(points[2].any())

    def test_pointers_ellipses_bars_and_rings(self):
        frame = exposure()
        for i, shape in enumerate(("controller", "star", "ring", "dot", "bar", "oval", "hud")):
            stamp(frame, shape, 150 + 95 * i, 175 + 17 * i)
        for i, colour in enumerate(((255, 240, 212), (240, 147, 11), (23, 222, 243))):
            stamp(frame, "plus", 230 + i * 95, 360, colour)
        self.assertFalse(detect([frame]).any())

    def test_channels_extent_and_empty_batches(self):
        empty = torch.empty((0, 540, 960, 3), dtype=torch.uint8)
        self.assertEqual(tuple(landing_marks.read(empty).shape), (0, 3, 3))
        for bad in (empty.float(), empty[:, :, :-1], empty.permute(0, 3, 1, 2)):
            with self.assertRaises(ValueError):
                landing_marks.read(bad)
