"""Treat directions as graphics without losing real feet at the picture edge."""
import unittest

import torch

from siege_engine.vision.edge_arrows import mask


def scene(count=1, width=3):
    rgb = torch.empty((count, 540, 960, 3), dtype=torch.uint8)
    rgb[:] = torch.tensor([75, 120, 45], dtype=torch.uint8)
    body = torch.zeros((count, width, 7))
    marks = torch.zeros_like(body)
    return rgb, body, marks


def arrow(frame, centre, ordinate, *, right=False, colour=(232, 224, 225)):
    y = torch.arange(-5, 6)[:, None]
    x = torch.arange(-5, 6)[None, :]
    inside = (y.abs() <= (x+5)*.57+.2) & (x <= 4)
    sample = torch.tensor(colour, dtype=torch.uint8)
    xx = 959-(centre+x) if right else centre+x
    i, j = torch.where(inside)
    frame[ordinate+y[i, 0], xx[0, j]] = sample


def stack(frame, centre, *, right=False):
    arrow(frame, centre, 195, right=right)
    arrow(frame, centre, 206, right=right, colour=(124, 26, 188))


class GlyphExclusion(unittest.TestCase):
    def test_stack_needs_a_second_symbol_and_bare_grass(self):
        image, players, marks = scene(4)
        players[:, 0, :4] = torch.tensor([16., 212., 24., .56])
        stack(image[0], 16)
        arrow(image[1], 16, 195)
        stack(image[2], 16)
        image[2, 198:214, 8:11] = torch.tensor([220, 218, 90], dtype=torch.uint8)
        prior = players.clone()
        result = mask(image, players, marks)
        self.assertEqual(result[:, 0].tolist(), [True, False, False, False])
        self.assertEqual(result.sum(), 1)
        self.assertTrue(torch.equal(players, prior))

    def test_right_edge_and_both_indicator_scales(self):
        image, players, marks = scene(2)
        for i, centre in enumerate((16, 20)):
            stack(image[i], centre, right=True)
            players[i, 1, :4] = torch.tensor([960.-centre, 212., 24., .7])
        result = mask(image, players, marks)
        self.assertTrue(result[:, 1].all())
        self.assertEqual(result.sum(), 2)

    def test_high_confidence_marker_and_partial_shirt_veto(self):
        image, players, marks = scene(3)
        players[:, 1, :4] = torch.tensor([16., 212., 24., .65])
        for frame in image:
            stack(frame, 16)
        marks[0, 1, 3] = .70
        players[1, 1, 3] = .88
        image[2, 190:209, 10:17] = torch.tensor([230, 160, 30], dtype=torch.uint8)
        self.assertFalse(mask(image, players, marks).any())

    def test_cap_preserves_additional_rows_at_equal_confidence(self):
        image, players, marks = scene(width=8)
        stack(image[0], 16)
        players[0, :, :4] = torch.tensor([16., 212., 24., .65])
        answer = mask(image, players, marks)[0]
        self.assertEqual(answer.tolist(), [True]*6+[False]*2)

    def test_shape_contract_and_empty_input(self):
        image, players, marks = scene(1, width=0)
        self.assertEqual(tuple(mask(image, players, marks).shape), (1, 0))
        with self.assertRaises(ValueError):
            mask(image[:, :270], players, marks)
        with self.assertRaises(ValueError):
            mask(image, players, marks[:, :, 3])
