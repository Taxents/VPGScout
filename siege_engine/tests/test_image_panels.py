"""Only supported, opaque and static frame interiors can suppress camera feet."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.media.halves import assemble, _part
from siege_engine.tests.test_halves import recording
from siege_engine.tracking import revision, occlusions, solver
from siege_engine.tracking.timeline import CUT, LIVE, PHASE, Timeline
from siege_engine.vision import panels
from siege_engine.vision.observations import Observations


def evidence(n=24, tick=10):
    obs = Observations.empty(82, n, [1, 30], origin_pts=0, clock="presentation")
    obs.pts[:] = np.arange(n*5)
    obs.live[:] = True
    obs.motion = np.zeros((n, 4), np.float32)
    obs.markers = np.zeros_like(obs.bodies)
    obs.bodies[tick, :7, :4] = [
        [810, 159, 38, .68], [679, 165, 40, .9], [687, 170, 35, .9],
        [730, 190, 145, .6], [850, 196, 50, .8], [862, 210, 45, .8],
        [876, 176, 120, .9],
    ]
    obs.bodies[tick+1] = obs.bodies[tick]
    obs.markers[tick:tick+2, :7, 3] = .8
    add_panel(obs, tick)
    return obs


def add_panel(obs, tick):
    n = len(obs.live)
    if obs.motion is None:
        obs.motion = np.zeros((n, 4), np.float32)
    obs.image_panels = np.zeros((n, 4), np.uint16)
    obs.image_panels[tick] = [680, 48, 936, 196]
    obs.meta["image_panels"] = {"reader": panels.VERSION}
    obs.seal_image_panels()


def strips(frame):
    samples = frame[2::4, 2::4].astype(np.int16)
    x = np.abs(np.diff(samples, axis=1, prepend=samples[:, :1])).max(2) >= 34
    y = np.abs(np.diff(samples, axis=0, prepend=samples[:1])).max(2) >= 34
    dx = x.reshape(9, 15, 240).sum(1, dtype=np.uint8)
    dy = y.reshape(135, 16, 15).sum(2, dtype=np.uint8)
    counts = np.r_[dx.ravel(), dy.ravel()]
    return counts[0::2] | (counts[1::2] << 4)


def sample(textured=True, missing=False):
    frame = np.zeros((540, 960, 3), np.uint8)
    frame[:, :, 1] = 92
    frame[48:196, 680:936] = 232
    if textured:
        pixels = np.random.default_rng(16).random((27, 54)) < .07
        frame[70:178:4, 702:918:4][pixels] = 16
    if missing:
        frame[:48, 680:936] = 232
    return frame


class ImagePanels(unittest.TestCase):
    def test_batched_device_probe_matches_independent_edge_counts(self):
        import torch
        raw = np.stack((sample(), sample(False), sample(True, True)))
        packed = panels.probe(torch.from_numpy(raw)).numpy()
        self.assertEqual(packed.shape, (3, 2160))
        self.assertEqual(packed.dtype, np.uint8)
        np.testing.assert_array_equal(packed, np.stack(list(map(strips, raw))))
        with self.assertRaises(ValueError):
            panels.probe(torch.from_numpy(raw[:, :539]))

    def test_static_interior_needs_finite_edges_and_relative_motion(self):
        n = 48
        live = np.ones(n, bool)
        cuts = np.zeros(n, bool)
        motion = np.tile(np.array([5, 0, 7, .3], np.float32), (n, 1))
        rows = np.tile(strips(sample()), (n, 1))
        boxes = panels.detect(rows, live, cuts, motion)
        np.testing.assert_array_equal(boxes, np.tile([680, 48, 936, 196], (n, 1)))
        self.assertFalse(panels.detect(rows, live, cuts, motion*0).any())
        self.assertFalse(panels.detect(rows, live, cuts, None).any())
        for frame in (sample(False), sample(missing=True)):
            blank = np.tile(strips(frame), (n, 1))
            self.assertFalse(panels.detect(blank, live, cuts, motion).any())
        # A banner may have two nested rims. Only the measured inner
        # rectangle can exclude a body. A lone textured strip is weaker.
        with_bar = sample()
        with_bar[24:48, 680:936] = 62
        bracket = np.tile(strips(with_bar), (n, 1))
        np.testing.assert_array_equal(panels.detect(bracket, live, cuts, motion), boxes)
        strip = sample()
        strip[48:132, 680:936] = 232
        self.assertFalse(panels.detect(np.tile(strips(strip), (n, 1)), live, cuts, motion).any())
        cuts[::10] = True
        self.assertFalse(panels.detect(rows, live, cuts, motion).any())
        cuts[:] = False
        rows[6] = 0
        rows[9] = strips(sample(False))
        boxes = panels.detect(rows, live, cuts, motion)
        np.testing.assert_array_equal(np.flatnonzero(~boxes.any(1)), [6, 9])

    def test_no_partial_body_or_adjacent_time_suppression(self):
        o = evidence()
        prior = revision.fingerprints(o)
        view = occlusions.screened(o)
        self.assertIsNot(view, o)
        self.assertIs(view, occlusions.screened(view))
        with self.assertRaisesRegex(ValueError, "screened"):
            view.save(None)
        self.assertEqual(np.argwhere(occlusions.hidden(o.image_panels, o.bodies)).tolist(),
                         [[10, 0], [10, 6]])
        self.assertFalse(view.bodies[10, [0, 6]].any())
        self.assertFalse(view.markers[10, [0, 6]].any())
        np.testing.assert_array_equal(view.bodies[10, 1:6], o.bodies[10, 1:6])
        np.testing.assert_array_equal(view.bodies[11], o.bodies[11])
        self.assertIs(view.ball, o.ball)
        self.assertIs(view.radar, o.radar)
        self.assertEqual(prior, revision.fingerprints(o))
        with self.assertRaisesRegex(ValueError, "image panel"):
            revision.fingerprints(view)

    def test_legacy_and_no_panel_do_not_allocate_player_views(self):
        o = Observations.empty(82, 24, [1, 30])
        self.assertIs(occlusions.screened(o), o)
        o = evidence()
        o.image_panels[:] = 0
        add_panel(o, 5)
        self.assertIs(occlusions.screened(o), o)
        o.image_panels[:] = 0
        o.meta["image_panels"] = {"reader": panels.VERSION}
        o.seal_image_panels()
        self.assertIs(occlusions.screened(o), o)

    def test_fully_visible_feet_do_not_validate_covered_indicators(self):
        o = evidence()
        o.markers[10, 5] = [862, 144, 2, .92, 0, 0, 0]
        self.assertTrue(occlusions.in_panel(o.image_panels[10], 862., 144.))
        self.assertFalse(occlusions.in_panel(o.image_panels[10], 911., 194.))
        view = occlusions.screened(o)
        self.assertFalse(view.markers[10, 5].any())
        self.assertGreater(o.markers[10, 5, 3], .9)
        np.testing.assert_array_equal(view.bodies[10, 5], o.bodies[10, 5])

    def test_secondary_feet_need_two_identical_anchors_and_a_continuous_clock(self):
        def setup():
            o = evidence()
            o.image_panels[11] = o.image_panels[10]
            o.contact_feet = np.zeros((len(o.pts), 8, 4), np.float32)
            o.contact_feet[50:58:2, 0] = [810., 152., 40., .7]
            o.contact_feet[52] = 0  # central exposure
            o.contact_feet[54, 1] = [685., 152., 40., .9]  # partial arm
            t = Timeline.empty(o.meta["match_id"], o.pts[2::5].copy(), o.meta["timebase"])
            t.flags[:] = LIVE
            return o, t

        for case in ("exact", "gap", "jump", "angle", "absent", "cut", "phase", "missing", "edit"):
            o, t = setup()
            if case == "gap":
                o.pts[55] = np.iinfo(np.int64).min
            elif case == "jump":
                o.pts[55] += 2
            elif case == "angle":
                o.image_panels[11, 0] += 4
            elif case == "absent":
                o.image_panels[11] = 0
            elif case == "cut":
                t.flags[11] |= CUT
            elif case == "phase":
                t.flags[10] |= PHASE
            elif case == "missing":
                t.flags[11] = 0
            elif case == "edit":
                o.cut[11] = True
            o.meta["image_panels"] = {"reader": panels.VERSION}
            o.seal_image_panels()
            original = revision.fingerprints(o)
            plain = occlusions.screened(o)
            applied = occlusions.screened(plain, t)
            self.assertIs(applied, occlusions.screened(applied, t))
            copied = replace(applied, reads=list(applied.reads))
            self.assertIs(copied, occlusions.screened(copied, t))
            refreshed = occlusions.screened(replace(plain), t)
            np.testing.assert_array_equal(refreshed.contact_feet, applied.contact_feet)
            self.assertIs(plain.contact_feet, o.contact_feet)
            expected = o.contact_feet.copy()
            if case == "exact":
                expected[[54, 56], 0] = 0
            np.testing.assert_array_equal(applied.contact_feet, expected, err_msg=case)
            self.assertEqual(original, revision.fingerprints(o))

    def test_stale_and_swapped_banks_cannot_reach_the_solver(self):
        obs = evidence()
        for key in ("pts", "motion", "ball", "bodies", "image_panels", "live", "cut"):
            o = deepcopy(obs)
            array = getattr(o, key)
            array.flat[3] = not array.flat[3]
            with self.assertRaisesRegex(ValueError, "image panel", msg=key):
                solver.solve(o)
        o = deepcopy(obs)
        o.image_panels = None
        with self.assertRaisesRegex(ValueError, "image panel"):
            revision.fingerprints(o)
        with self.assertRaisesRegex(ValueError, "reseal"):
            obs.seal_image_panels()

    def test_boundary_validation_and_local_replay(self):
        o = evidence()
        x = revision.fingerprints(o)
        o.image_panels[10, 2] -= 4
        o.meta["image_panels"] = {"reader": panels.VERSION}
        o.seal_image_panels()
        y = revision.fingerprints(o)
        self.assertEqual([i//12 for i in range(0, len(x), 12) if x[i:i+12] != y[i:i+12]], [10])
        for bad in ([679, 48, 936, 196], [680, 0, 936, 196], [700, 48, 1096, 196],
                    [200, 80, 464, 212], [464, 20, 696, 168], [684, 176, 912, 300]):
            o.image_panels[10] = bad
            o.meta["image_panels"] = {"reader": panels.VERSION}
            with self.assertRaisesRegex(ValueError, "image panel"):
                o.seal_image_panels()

    def test_independent_half_bindings_and_roundtrip(self):
        a, b = recording(), recording(True)
        raw = [("a"*64, a), ("b"*64, b)]
        ctx = dict(mid=36, score=[1, 1], sha="roster")
        b.motion = np.zeros((len(b.live), 4), np.float32)
        add_panel(a, 21)
        with self.assertRaisesRegex(ValueError, "image.panel"):
            assemble(raw, ctx)
        add_panel(b, 23)
        merged = assemble(raw, ctx)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"paired.npz"
            merged.save(path)
            restored = Observations.load(path)
        self.assertEqual(np.flatnonzero(restored.image_panels.any(1)).tolist(), [21, len(a.live)+23])
        for (_, original), segment in zip(raw, restored.meta["segments"], strict=True):
            part = _part(restored, segment)
            part._check_image_panels()
            np.testing.assert_array_equal(part.image_panels, original.image_panels)
