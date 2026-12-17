"""Performance paths must preserve the measured probabilities and state."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import association, ball
from siege_engine.tracking.timeline import CUT, RESTART, STOP


def scalar(x, model):
    prior, feature, threshold, values = model
    out = []
    for row in x:
        scores = []
        for j, nodes in enumerate(feature):
            k = 0
            while k < len(nodes):
                k = k*2+1+int(row[nodes[k]] > threshold[j, k])
            scores.append(values[j, k-len(nodes)])
        out.append(np.asarray(scores, dtype=np.float32).sum()+prior)
    return 1/(1+np.exp(-np.clip(out, -24, 24)))


class NumericalKernels(unittest.TestCase):
    def test_packed_tree_addresses_equal_scalar_evaluation(self):
        model = association.read()
        rng = np.random.default_rng(83)
        a = rng.normal(size=(64, association.FEATURE_COUNT)).astype(np.float32)
        a[0] = 0.
        for j in range(1, min(32, len(model[1]))):
            a[j, model[1][j, 0]] = model[2][j, 0]
        np.testing.assert_array_equal(association.probability(a, model), scalar(a, model))

    def test_restarts_update_only_cross_boundary_frozen_pairs(self):
        o, t, _, _ = scene(n=42)
        rng = np.random.default_rng(81)
        o.ball[2::5, :, :2] = rng.integers(224, 230, size=(42, 8, 2))
        o.ball[2::5, :, 2] = rng.random(size=(42, 8))
        t.flags[25] |= CUT
        c = ball.candidates(o, t)
        t.flags[4:11] |= STOP | RESTART
        t.flags[21:23] |= STOP | RESTART
        t.flags[34:36] |= STOP | RESTART
        ball._isolate_setups(t, o, c)
        reference = ball.candidates(o, t)
        for key in ("group", "frozen", "ray_q", "quality"):
            np.testing.assert_array_equal(getattr(c, key), getattr(reference, key))

    def test_lift_matches_two_dimensional_vector_definition(self):
        rng = np.random.default_rng(14)
        _, t, _, _ = scene(n=20)
        pts = rng.normal(36, 16, (20, 4, 8, 2)).astype(np.float32)
        feet = rng.normal(36, 16, (20, 4, 1, 2)).astype(np.float32)
        pose = t.camera[:, None, None]
        origin, height = ball.camera_origin(pose)
        ray = origin-pts
        z = ((feet-pts)*ray).sum(-1)/np.maximum((ray*ray).sum(-1), 1e-4)
        transverse = np.linalg.norm(feet-pts-ray*z[..., None], axis=-1)
        got = ball.lift(pts, pose, feet)
        np.testing.assert_array_equal(got[0], z*height)
        np.testing.assert_array_equal(got[1], transverse)
