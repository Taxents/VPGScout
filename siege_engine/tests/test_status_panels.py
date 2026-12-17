"""An optional status panel can contribute evidence, never choose an alias split."""
import unittest
from unittest.mock import patch

import numpy as np
import torch

from siege_engine.vision.name_reader import NameReader, status_reads
from siege_engine.vision import status
from siege_engine.vision.observations import status_rows


class Engine:
    def __init__(self, panels):
        self.panels = panels
        self.calls = []

    def text_recognizer(self, images):
        self.calls.append([p.shape for p in images])
        if images[0].shape[0] == 54:
            return self.panels, 0.
        return [("STONE", .93)] * len(images), 0.


class StatusTests(unittest.TestCase):
    def test_digits_are_not_chosen_from_the_overhead_prediction(self):
        book = status._dictionary({"STONE": 10, "STONE1": 11, "S_ONES": 15}, {"STONE", "S_ONES"})
        self.assertIsNone(status._resolve("STONE17", 1, book))
        self.assertIsNone(status._resolve("STONE1 7", 1, book))
        self.assertEqual(status._resolve("STONE 8", 1, book), (10, 8))
        self.assertEqual(status._resolve("17 STONE", 0, book), (10, 17))
        self.assertEqual(status._resolve("9 S-Ones", 0, book), (15, 9))
        self.assertIsNone(status._resolve("9 STONE1", 0, book))
        self.assertIsNone(status._resolve("00 STONE", 0, book))
        self.assertIsNone(status._resolve("STONE17", 0, book))
        collision = status._dictionary({"S_ONE_S": 10, "SONES": 11}, {"SONES"})
        self.assertIsNone(status._resolve("SONES7", 1, collision))

    def test_disagreeing_panels_abstain_without_leaking_letters(self):
        base = dict(tick=6, side=1, uid=10, number=7, q=.87)
        left = dict(base, side=0)
        self.assertEqual(status.unique([base, dict(base, q=.84)]), [base])
        self.assertEqual(status.unique([base, dict(base, uid=11), left]), [left])
        self.assertEqual(status.unique([base, dict(base, number=17)]), [])
        self.assertEqual(status_reads(None), [])
        self.assertEqual(status_reads(object()), [])

    def test_queries_are_gated_by_confirmed_head_pixels_and_preserve_exact_primary_reads(self):
        rgb = torch.zeros((2, 720, 1280, 3), dtype=torch.uint8)
        rgb[1, 647:674, 64:239] = torch.tensor([1, 17, 127], dtype=torch.uint8)
        positions = [((4, 480, 200), np.zeros((32, 90, 3), np.uint8))]
        actors = torch.zeros((2, 32, 7))
        def sample(enabled):
            engine = Engine([("17 STONE", .86), ("BRICK 22", .89)])
            reader = NameReader({"STONE": 10, "BRICK": 11}, {"STONE", "BRICK"},
                                device="cpu", engine=engine, status=enabled)
            with patch("siege_engine.vision.name_reader.heads", return_value=positions):
                try:
                    reader.add(rgb, actors, np.array([3, 4]))
                    if enabled:
                        self.assertEqual(list(reader.panels), [4])
                        self.assertEqual(reader.panels[4][0][0, 0].tolist(), [127, 17, 1])
                    readings = reader.finish()
                    rows = status_reads(reader)
                    status_rows(rows, 5)
                    self.assertEqual(reader.panel_crops, 2 if enabled else 0)
                    return readings, rows, engine.calls
                finally:
                    reader.close()
        primary, absent, calls = sample(False)
        measured, extra, calls2 = sample(True)
        self.assertEqual(primary, measured)
        self.assertEqual(absent, [])
        self.assertEqual(calls, calls2[:-1])
        self.assertEqual(calls2[-1], [(54, 350, 3), (54, 354, 3)])
        self.assertEqual(extra, [dict(tick=4, side=0, uid=10, number=17, q=.86),
                                 dict(tick=4, side=1, uid=11, number=22, q=.89)])

    def test_failed_or_uncertified_candidates_create_no_panel_queries(self):
        engine = Engine([])
        dictionary = status._dictionary({"STONE": 10, "BRICK": 11}, {"STONE"})
        panels = {10: (None, None)}
        hit = dict(tick=10, uid=10, votes=2)
        for readings in ([], [dict(hit, conflict=True)], [dict(hit, votes=1)],
                         [dict(hit, uid=11)], [dict(hit, tick=9)]):
            self.assertEqual(status.read(engine, panels, readings, dictionary), [])
        self.assertEqual(engine.calls, [])
        self.assertEqual(status.capture(torch.zeros((1, 50, 80, 3)), [10], [((), None)]), {})


if __name__ == "__main__":
    unittest.main()
