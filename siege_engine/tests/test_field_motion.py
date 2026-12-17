"""CPU controls for the same static-field estimator used on decoder batches."""
import unittest

import numpy as np

from siege_engine.vision.field_motion import Motion, _consensus, _foreground


class StaticField(unittest.TestCase):
    def test_foreground_mask_covers_both_ends_of_a_run(self):
        boxes = np.zeros((1, 32, 7), np.float32)
        boxes[0, 0] = [228, 250, 48, .9, 0, 0, 0]
        after = boxes.copy()
        after[0, 0, 0] += 64
        keep = _foreground(boxes, after)
        self.assertFalse(keep[0, 22, 38])
        self.assertFalse(keep[0, 22, 49])
        self.assertTrue(keep[0, 22, 67])
        self.assertFalse(keep[0, 58, 84])

    def test_intermediate_exposures_and_spatial_consensus(self):
        peaks = np.zeros((4, 6, 6, 3))
        peaks[:, :, :, 2] = 18.
        peaks[1, 2, :, 2] = 0.       # one corrupt 30 Hz pair
        peaks[2, 5, :, 0] = 15.      # long and short baselines disagree
        peaks[3, :, [1, 2, 4, 5], 2] = 0.  # only one narrow strip
        result = _consensus(peaks)
        self.assertEqual(result[0, 2], 36)
        self.assertFalse(result[1:].any())

    def test_known_camera_translation_missing_pts_and_batch_continuity(self):
        import torch

        old = torch.get_num_threads()
        self.addCleanup(torch.set_num_threads, old)
        torch.set_num_threads(1)
        generator = torch.Generator().manual_seed(7)
        # Build only the samples read by the phase correlator. Unobserved
        # full-frame pixels remain zero and never influence an FFT tile.
        pattern = torch.randint(0, 60, (128, 320), generator=generator, dtype=torch.uint8)
        green = torch.stack((pattern+35, pattern+105, pattern+27), dim=-1)
        frames = torch.zeros((26, 540, 960, 3), dtype=torch.uint8)
        for i in range(len(frames)):
            frames[i, 85:469:3, 1::3] = torch.roll(green, i, 1)
        pts = np.arange(len(frames), dtype=np.int64)*3003
        bodies = np.zeros((2, 32, 7), np.float32)
        live, cuts = np.ones(2, bool), np.zeros(2, bool)
        reader = Motion()
        def batch(tick):
            return reader.add(frames, pts, tick, 2, live, cuts, bodies)
        first = batch(0)
        self.assertFalse(first[0].any())
        self.assertGreaterEqual(first[1, 2], 16)
        np.testing.assert_allclose(first[1, :2], [15., 0.], atol=.5)
        second = batch(2)
        self.assertGreaterEqual(second[0, 2], 16)
        bank=np.zeros((4,4),np.float32)
        compact=Motion(deferred=bank)
        for i in (0,2):
            compact.add(frames,pts,i,2,live,cuts,bodies)
        self.assertFalse(bank.any())
        compact.finish()
        compact.finish()
        np.testing.assert_array_equal(bank,np.vstack((first,second)))
        self.assertFalse(batch(8)[0].any())
        cuts[0] = True
        pts[13] = np.iinfo(np.int64).min
        self.assertFalse(batch(10).any())
        cuts[0] = False
        pts[13] = pts[12]
        self.assertFalse(batch(12)[1].any())
