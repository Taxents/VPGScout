"""Only stateless pitch features may run ahead of ordered tracking."""
import threading
import unittest
from unittest.mock import patch
from .stage1_calibration import prepared_frames


class PreparationTests(unittest.TestCase):
    def test_owner_bounded_live_order(self):
        owner = threading.get_ident()
        reads = []
        class Frames:
            def __getitem__(self, i):
                if threading.get_ident() != owner:
                    raise AssertionError('concurrent decoder')
                reads.append(i)
                return i
        with patch('siege_ai_v2.stage1_calibration.pitch_features', side_effect=lambda i: i+10):
            stream = prepared_frames(Frames(), range(9, -1, -1), [True]*8+[False]*2)
            self.assertEqual(next(stream), (0,10))
            self.assertEqual(reads, [0,2,3,4])
            self.assertEqual(list(stream), [(1,None)] + [(i,10+i) for i in range(2,10)])

    def test_worker_failure_at_correct_frame(self):
        def features(i):
            if i == 2:
                raise ValueError('bad frame')
            return i
        with patch('siege_ai_v2.stage1_calibration.pitch_features', side_effect=features):
            stream = prepared_frames(range(8), range(8), [True]*8)
            self.assertEqual([next(stream), next(stream)], [(0,0),(1,1)])
            with self.assertRaisesRegex(ValueError, 'bad frame'):
                next(stream)

    def test_eco_defers_all_reading(self):
        self.assertEqual(list(prepared_frames(None, [1,2], None, 1)), [(0,None),(1,None)])
