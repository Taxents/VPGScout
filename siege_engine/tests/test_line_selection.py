"""Distinct camera strokes are kept without inventing line coordinates."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.vision.line_selection import shortlist
from siege_engine.vision.overlap import _lines


class LineSelection(unittest.TestCase):
    def setUp(self):
        self.strokes = np.array([[x, 180, x, 360] for x in range(120, 600, 20)], np.int16)

    def test_existing_rows_are_unchanged(self):
        for count in (0, 4, 24):
            data = self.strokes[:count].reshape(-1, 1, 4)
            self.assertTrue(np.array_equal(shortlist(data), self.strokes[:count]))
        data = np.vstack((self.strokes, [[674, 316, 786, 318]])).astype(np.int16)
        self.assertTrue(np.array_equal(shortlist(data), self.strokes))

    def test_reversed_duplicate_makes_room_for_independent_stroke(self):
        data = self.strokes.copy()
        data[8] = data[0].reshape(2, 2)[::-1].ravel()
        tail = [[122, 161, 122, 368], [675, 123, 811, 380], [765, 488, 708, 390]]
        data = np.vstack((data, tail)).astype(np.int16)
        prior = data.copy()
        keep = shortlist(data)
        self.assertEqual(keep.shape, (24, 4))
        self.assertEqual(keep.dtype, data.dtype)
        self.assertTrue(np.array_equal(keep[:-1], np.delete(self.strokes, 8, axis=0)))
        self.assertTrue(np.array_equal(keep[-1], data[25]))
        self.assertTrue(np.array_equal(data, prior))

    def test_tail_duplicates_and_scoreboard_do_not_displace_pitch(self):
        data = self.strokes.copy()
        data[5:7] = [[121, 183, 121, 360], [755, 34, 936, 35]]
        tail = [[760, 24, 953, 23], [121, 390, 121, 126], [653, 222, 761, 222],
                [758, 223, 653, 223], [682, 137, 683, 324]]
        data = np.vstack((data, tail)).astype(np.int16)
        result = shortlist(data)
        self.assertTrue(np.array_equal(result[-2:], data[[26, 28]]))
        self.assertTrue(np.array_equal(result[:-2], np.delete(self.strokes, [5, 6], axis=0)))

    def test_shortlist_is_opt_in_for_pixel_reader(self):
        data = self.strokes.copy()
        data[20] = data[1]
        rows = np.vstack((data, [[211, 240, 512, 242]])).astype(np.int32).reshape(-1, 1, 4)
        mask = np.zeros((1, 540, 960), np.uint8)
        with patch("siege_engine.vision.overlap.cv2.HoughLinesP", return_value=rows):
            self.assertTrue(np.array_equal(_lines(mask)[0], data))
            self.assertTrue(np.array_equal(_lines(mask, distinct=True)[0], shortlist(rows)))
        with patch("siege_engine.vision.overlap.cv2.HoughLinesP", return_value=rows[:3]):
            self.assertTrue(np.array_equal(_lines(mask), _lines(mask, distinct=True)))
        with patch("siege_engine.vision.overlap.cv2.HoughLinesP", return_value=None):
            self.assertFalse(_lines(mask, distinct=True).any())
