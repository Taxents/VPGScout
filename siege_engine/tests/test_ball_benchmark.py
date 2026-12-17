"""An optical improvement must reproduce the same withheld measurements."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine import benchmark_ball as benchmark
from siege_engine.tests.test_ball import scene
from siege_engine.tracking.timeline import CUT


class FrozenBallTests(unittest.TestCase):
    def test_challenges_replay_with_identical_rows_without_reselecting(self):
        obs, t, _, _ = scene(airborne=True)
        record = {}
        original = benchmark.assess(t, obs, collect=record)
        reference = json.loads(json.dumps(record["1"]))
        self.assertEqual(len(reference["rows"]), 8)
        with patch.object(benchmark, "_challenge", side_effect=AssertionError):
            replay = benchmark.assess(t, obs, reference=reference)
        self.assertEqual(original, replay)
        self.assertEqual(original[0]["masked"], 8)
        self.assertEqual(original[0]["recovered"], 8)
        self.assertEqual(original[0]["wrong_flat_direct"], 0)

    def test_different_camera_clock_mask_or_detector_rejects_reuse(self):
        obs, t, _, _ = scene(airborne=True)
        geom = benchmark.registration(t, obs)
        reference = benchmark._challenge(geom, obs)
        for key in ("camera", "clock", "cut", "peak", "body", "radar", "quarantine"):
            with self.subTest(key=key):
                g, o = deepcopy(geom), deepcopy(obs)
                if key == "camera":
                    g.camera[5, 0] += .1
                if key == "clock":
                    o.pts[4] += 1
                if key == "cut":
                    g.flags[5] |= CUT
                if key == "peak":
                    o.ball[9, 0, 0] += 1.
                if key == "body":
                    o.bodies[1, 0, 0] += 1.
                if key == "radar":
                    o.radar[8, 0, 0] += 1
                if key == "quarantine":
                    g.meta["misregistered_hud"] = [[2, 5]]
                with self.assertRaisesRegex(ValueError, "different measurements"):
                    benchmark._reference(g, o, reference)

    def test_only_ordered_bounded_finite_challenges_are_valid(self):
        obs, t, _, _ = scene(airborne=True)
        geom = benchmark.registration(t, obs)
        expected = benchmark._challenge(geom, obs)
        for key, value in (("rows", [-1]), ("rows", [4, 4]), ("rows", [1.5]),
                           ("xyz", []), ("windows", 2), ("measured", 1)):
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    benchmark._reference(geom, obs, dict(expected, **{key: value}))
        for invalid in ([np.nan, 0., 1.], [120., 60., 4.], [3., 12., 20.]):
            challenge = deepcopy(expected)
            challenge["xyz"][0] = invalid
            with self.assertRaisesRegex(ValueError, "challenge coordinates"):
                benchmark._reference(geom, obs, challenge)

    def test_empty_challenge_replays_without_fabricated_rows(self):
        obs, t, _, _ = scene(airborne=False)
        record = {}
        result = benchmark.assess(t, obs, collect=record)
        self.assertEqual(result[0]["masked"], 0)
        self.assertEqual(result, benchmark.assess(t, obs, reference=record["1"]))

    def test_one_sided_mask_keeps_original_heldout_targets_in_order(self):
        obs, t, _, _ = scene(n=80, airborne=False)
        geom = benchmark.registration(t, obs)
        hold = np.zeros(80, bool)
        hold[10:18] = True
        hold[55:63] = True
        xyz = np.repeat(np.flatnonzero(hold)[:, None], 3, axis=1)
        hidden, probe, target = benchmark._occlude(geom, hold, xyz, "flank")
        self.assertEqual(list(np.flatnonzero(probe)), [15, 16, 17, 55, 56, 57])
        self.assertEqual(list(np.flatnonzero(hidden)), list(range(15, 30))+list(range(43, 58)))
        np.testing.assert_array_equal(target[:, 0], np.flatnonzero(probe))
        geom.flags[20] |= CUT
        hidden, probe, _ = benchmark._occlude(geom, hold, xyz, "flank")
        self.assertEqual(list(np.flatnonzero(probe)), [55, 56, 57])
        self.assertFalse(hidden[:43].any())
        with self.assertRaises(ValueError):
            benchmark._occlude(geom, hold, xyz, "partial")

    def test_one_sided_replay_hides_the_full_radar_field(self):
        obs, t, _, _ = scene(airborne=True)
        obs.edge_ball = np.zeros((18, 6, 3), np.float32)
        obs.edge_ball[:, 0] = [14., 9., .72]
        target = {}
        original = benchmark.assess(t, obs, collect=target, occlusion="flank")
        with patch.object(benchmark, "_solve", wraps=benchmark._solve) as rerun:
            frozen = benchmark.assess(t, obs, reference=target["1"], occlusion="flank")
        self.assertEqual(original, frozen)
        self.assertEqual(original[0]["masked"], 3)
        self.assertGreater(original[0]["hidden_hud"], original[0]["masked"])
        hidden = rerun.call_args_list[-1].args[1]
        self.assertFalse(hidden.radar[-4:].any())
        self.assertFalse(hidden.edge_ball[-4:].any())
        self.assertTrue(obs.radar[-4:].any())
        self.assertTrue(obs.edge_ball[-4:].any())
