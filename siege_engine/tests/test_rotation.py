"""Rotation is part of the verified optical pose, including at replay seams."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import warnings
import zipfile

import numpy as np

from siege_engine.tracking import pitch, rotation
from siege_engine.tracking.revision import splice
from siege_engine.tracking.solver import preserve_prefix
from siege_engine.tracking.timeline import CAMERA_OK, LIVE, Timeline


def camera(count=12):
    result = Timeline.empty(3, np.arange(count), (1, 6))
    result.flags[:] = LIVE | CAMERA_OK
    result.camera[:] = [52.5, 34., .074, .62, .00157, .505]
    return result


class RotationStorage(unittest.TestCase):
    def test_unchanged_legacy_archive_and_fast_pose_view(self):
        track = camera()
        self.assertIs(track.pose(), track.camera)
        self.assertTrue(np.shares_memory(track.pose(slice(4, 9)), track.camera))
        with TemporaryDirectory() as folder:
            name = Path(folder)/"normal.npz"
            receipt = track.save(name)
            with zipfile.ZipFile(name) as archive:
                self.assertEqual(len(archive.namelist()), 10)
            other = Timeline.load(name, receipt)
            self.assertIsNone(other.yaw)
            other.yaw = np.zeros(len(other.pts), np.float32)
            self.assertEqual(other.save(Path(folder)/"zero.npz"), receipt)

    def test_sparse_clock_above_16_bits_and_both_limits(self):
        track = camera(65_540)
        track.yaw = np.zeros(len(track.pts), np.float32)
        track.yaw[[0, 9, 65_538]] = [-.24, .0934564, .24]
        with TemporaryDirectory() as folder:
            name = Path(folder)/"rotated.npz"
            receipt = track.save(name)
            with np.load(name, allow_pickle=False) as data:
                self.assertEqual(data["yaw"].dtype, np.dtype("<i4"))
                np.testing.assert_array_equal(data["yaw"], [[0, -240000], [9, 93456], [65538, 240000]])
                self.assertEqual(data["camera"].shape, (6, len(track.pts)))
            back = Timeline.load(name, receipt)
            np.testing.assert_allclose(back.yaw, track.yaw, atol=5.1e-7, rtol=0.)
            self.assertEqual(back.save(Path(folder)/"second.npz"), receipt)
            self.assertEqual(back.pose(9).shape, (8,))
            self.assertEqual(back.pose(np.array([[1], [2]])).shape, (2, 1, 8))
            self.assertEqual(back.pose(slice(1, 4)).shape, (3, 8))

    def test_invalid_sparse_data_is_rejected(self):
        for rows in ([], [[0, 0]], [[0, 1], [0, 2]], [[3, 1], [1, 1]], [[-1, 10]],
                     [[12, 4]], [[1, 240001]], [[2, -240001]], [[5, -2147483648]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                rotation.decode(np.asarray(rows, np.int32).reshape(-1, 2), 12)
        for array in (np.ones((2, 2), np.float32), np.zeros((2, 3), np.int32),
                      np.ones((1, 2), ">i4"), np.ones(2, np.int32)):
            with self.assertRaises(ValueError):
                rotation.decode(array, 12)

    def test_unexpected_and_duplicate_zip_members_are_rejected(self):
        with TemporaryDirectory() as folder:
            for name in ("extra", "pts"):
                path = Path(folder)/(name+".npz")
                camera().save(path)
                with warnings.catch_warnings(), zipfile.ZipFile(path, "a") as z:
                    warnings.simplefilter("ignore", UserWarning)
                    z.writestr(name+".npy", b"unbound")
                with self.assertRaises(ValueError):
                    Timeline.load(path)

    def test_no_angles_on_invalid_or_unregistered_camera(self):
        for invalid in ("length", "huge", "nonfinite", "unregistered", "inactive", "intrinsics"):
            x = camera()
            x.yaw = np.full(len(x.pts), .1, np.float32)
            if invalid == "length":
                x.yaw = x.yaw[:-1]
            elif invalid == "huge":
                x.yaw[-1] = -.26
            elif invalid == "nonfinite":
                x.yaw[4] = np.inf
            elif invalid == "unregistered":
                x.flags[1] = LIVE
            elif invalid == "inactive":
                x.flags[5] = CAMERA_OK
            elif invalid == "intrinsics":
                x.camera[0, 5] = 0.
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                x.validate()

    def test_suffix_and_two_sided_edits_keep_camera_and_yaw_together(self):
        for before, after in ((.05, -.13), (.07, 0.), (0., -.09)):
            old, changed = camera(), camera()
            changed.camera[:, 0] += 3.
            if before:
                old.yaw = np.full(12, before, np.float32)
            if after:
                changed.yaw = np.full(12, after, np.float32)
            first = preserve_prefix(deepcopy(changed), old, 3)
            np.testing.assert_allclose(first.yaw, [before]*3+[after]*9)
            mid = splice(changed, old, 3, 8)
            np.testing.assert_allclose(mid.yaw, [before]*3+[after]*5+[before]*4)
            np.testing.assert_allclose(mid.camera[:, 0], [52.5]*3+[55.5]*5+[52.5]*4)
            if not before:
                mid.copy_camera(old, 3, 8)
                self.assertIsNone(mid.yaw)
            old.validate()

    def test_asymmetric_pitch_calibration_and_inverse(self):
        raw = camera()
        raw.yaw = np.linspace(-.19, .23, 12).astype(np.float32)
        pose = raw.pose()
        raw.meta["pitch_metric"] = [[2, 10, .971, .940, .36, 1.21, .958, .924, .56, 1.43, 8, 10]]
        model = pitch.coefficients(12, raw.meta["pitch_metric"])
        raw.camera[:, :2] = raw.camera[:, :2]*model[:, :2]+model[:, 2:]
        raw.camera[:, 2] *= model[:, 0]
        raw.camera[:, 5] *= model[:, 0]/model[:, 1]
        fixed = raw.pose()
        rng = np.random.default_rng(108)
        d = rng.uniform(-34., 34., (12, 40, 2))
        expected = rotation.rotate(d, pose[:, None, :])*model[:, None, :2]
        scaled = d*model[:, None, :2]
        actual = rotation.rotate(scaled, fixed[:, None, :])
        np.testing.assert_allclose(actual, expected, rtol=0., atol=8e-6)
        np.testing.assert_allclose(rotation.rotate(actual, fixed[:, None, :], inverse=True),
                                   scaled, rtol=0., atol=1e-5)
        np.testing.assert_allclose(pitch.raw_pose(raw), pose, rtol=0., atol=7e-6)
        np.testing.assert_array_equal(raw.pose(4), fixed[4])
        np.testing.assert_array_equal(raw.pose([0, 4, 8]), fixed[[0, 4, 8]])
        self.assertIs(rotation.rotate(d, raw.camera[:, None, :]), d)
