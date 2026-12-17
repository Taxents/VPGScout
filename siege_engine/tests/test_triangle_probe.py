"""Independent triangle shape and clock controls for the optional HUD reader."""
import unittest

import numpy as np

from siege_engine.tests.test_goal_aperture import sample
from siege_engine.vision.goal_aperture import VERSION as PRIOR, aperture
from siege_engine.vision.keeper_marks import select
from siege_engine.vision.triangle_probe import VERSION, _stencils


def open_ends():
    r, p, live, cuts = sample()
    # Keep the independent moving players clear of both end apertures.
    r[:, 2:20, 0] = p[:, 2:20, 0] = 62+p[:, 2:20, 0]//2
    return r, p, live, cuts


def tile(colour, shape, shift=(0., 0.)):
    """Render a supersampled icon with a ramp background at the measured point."""
    vector = (np.arange(90)+.5)/10.-4.5
    u, v = np.meshgrid(vector-shift[0], vector-shift[1])
    background = np.stack((87.+u, 104.+v, 77.-u), axis=-1)
    if shape == "triangle":
        rim = (v < 2.45) & (v > -3.68+1.74*abs(u))
        core = (v < 1.65) & (v > -2.20+1.74*abs(u))
    elif shape == "ring":
        rim = u*u+v*v < 11.6
        core = u*u+v*v < 6.
    elif shape == "spot":
        core = rim = u*u+v*v < 5.
    else:
        rim = abs(u) < .7
        core = abs(u) < .3
    if colour == "dark":
        outer, inner = (185., 198., 190.), (27., 34., 30.)
    else:
        outer, inner = (215., 117., 61.), (34., 140., 204.)
    img = np.where(core[:, :, None], inner, np.where(rim[:, :, None], outer, background))
    return np.rint(img.reshape(9, 10, 9, 10, 3).mean((1, 3))).astype(np.uint8)


class OptionalShapeProbe(unittest.TestCase):
    def test_subpixel_colour_and_silhouette_are_required_without_recentring(self):
        import torch
        images = torch.full((8, 128, 224, 3), 91, dtype=torch.uint8)
        peaks = torch.zeros((8, 48, 5), dtype=torch.uint8)
        examples = [("triangle", (0., 0.)), ("triangle", (-.6, .4)), ("triangle", (.5, -.8)),
                    ("ring", (0., 0.)), ("spot", (0., 0.)), ("line", (0., 0.)),
                    ("triangle", (0., 0.)), ("triangle", (0., 0.))]
        for i, (shape, offset) in enumerate(examples):
            for k, (tint, column, kind) in enumerate((("dark", 21, 3), ("amber", 173, 1))):
                panel = tile(tint, shape, offset)
                if i == 6:
                    panel = panel[::-1].copy()
                if i == 7:
                    panel = np.full_like(panel, 86)
                images[i, 60:69, column-4:column+5] = torch.from_numpy(panel)
                peaks[i, k] = torch.tensor([column, 64, kind, 252, 1])
        a, b = images.clone(), peaks.clone()
        measured = aperture(images, peaks, extended=True)
        self.assertTrue(measured[:3].equal(peaks[:3]))
        self.assertFalse(measured[3:].any())
        self.assertFalse(aperture(images, peaks)[:, 0].any())
        self.assertTrue(a.equal(images) and b.equal(peaks))
        self.assertTrue(measured.equal(torch.cat([
            aperture(images[i:i+1], peaks[i:i+1], extended=True) for i in range(len(images))])))

    def test_integer_dot_products_fit_exact_float32(self):
        luma, hue, _ = _stencils()
        for basis, bound in ((luma, 636), (hue, 255)):
            np.testing.assert_array_equal(basis, np.rint(basis))
            self.assertLess(float(np.max(bound*np.abs(basis).sum(0))), 2**24)

    def test_legacy_and_new_shortlists_use_independent_repeat_filters(self):
        r, p, live, cuts = open_ends()
        p[:16, 0] = [22, 64, 4, 250, 1]
        p[16:, 0] = [22, 64, 3, 250, 1]
        p[16:, 1] = [173, 66, 1, 251, 0]
        old = p.copy()
        old[16:, :2] = 0
        baseline, meta = select(r, p, live, cuts, aperture=old)
        self.assertEqual(meta["aperture"], PRIOR)
        v2, audit = select(r, p, live, cuts, aperture=p.copy(), extended=True)
        self.assertEqual(audit["aperture"], VERSION)
        x = v2[:, :, 0]
        extra = (v2[:, :, 2] == 3) | ((x > 46) & (x < 176))
        self.assertEqual(audit["extended"], int(extra.sum()))
        self.assertGreater(audit["extended"], 0)
        np.testing.assert_array_equal(np.where(extra[:, :, None], 0, v2), baseline)
        self.assertTrue(v2[12, 0].any())
        self.assertTrue(v2[34, 0].any())
        self.assertTrue(v2[34, 1].any())
        p[17:, 0] = 0
        lonely, _ = select(r, p, live, cuts, aperture=p.copy(), extended=True)
        self.assertFalse(lonely[16, 0].any())

    def test_missing_shape_wrong_time_and_neighbouring_rivals_fail_closed(self):
        r, p, live, cuts = open_ends()
        p[:, 0] = [22, 64, 3, 250, 1]
        p[:, 1] = [173, 66, 1, 251, 0]
        with self.assertRaises(ValueError):
            select(r, p, live, cuts, extended=True)
        measured = p.copy()
        measured[15, 0] = 0
        r[19, 0] = [22, 64, 65, 0, 0]
        r[22, 1] = [173, 66, 0, 0, 61]
        p[25, 20] = [23, 64, 1, 245, 0]
        for offset in (-1, 1):
            moved = np.roll(p, offset, axis=0)
            marks, _ = select(r, moved, live, cuts, aperture=moved.copy(), extended=True)
            self.assertFalse(marks.any())
        v2, _ = select(r, p, live, cuts, aperture=measured, extended=True)
        self.assertFalse(v2[[15, 19, 25], 0].any())
        self.assertFalse(v2[22, 1].any())
        self.assertTrue(v2[12, 0].any())
