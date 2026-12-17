"""Only separately measured corner takers can invalidate a complete set."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.media.halves import _flip
from siege_engine.tests.test_ball_corners import _measure, _scene
from siege_engine.tracking import (
    ball, ball_flight, corner_audit, corner_players, corner_sites, kits, revision, solver,
)
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CORNER_FOOT, CUT, LIVE, ORIGIN, PHASE, RADAR, REFERENCE,
    RESTART, SCALE, STOP, Timeline,
)


SLOT = 6
HOLD = slice(8, 32)


def scene(*, vacant=False, left=False):
    x, o, flight = _scene(left)
    row, = _measure(x, o, flight)
    n = len(o.live)
    x.camera[:, 1] = 51.
    x.camera[:, 2] = .15
    x.camera[:, 5] = .65
    o.markers = np.zeros(o.bodies.shape[:2]+(7,), np.float32)
    sign = 1. if left else -1.
    defender = int(left)
    o.radar[:] = 0
    o.radar[:, 0, :2] = np.rint([4., 34.]/SCALE+ORIGIN)
    o.radar[:, 0, 2+defender] = 245
    site = np.array(row[3:])
    p = np.tile(site, (n, 1))
    p[:, 0] += sign*np.clip(3.-(np.arange(n)-26.)*.45, .75, 3.)
    p[:, 1] += .35
    o.bodies[:, 1, :2] = ball_flight.project(p, np.zeros(n), x.pose())
    o.bodies[:, 1, 2:4] = [33., .8]
    o.markers[:, 1, :2] = o.bodies[:, 1, :2]-[0., 44.]
    o.markers[:, 1, 2:4] = [5., .83]
    for k in (2, 3, 4, 5, 7):
        x.source[:, k] = CAMERA
        o.bodies[:, k, :2] = ball_flight.project(x.xy[:, k], np.zeros(n), x.pose())
        o.bodies[:, k, 2:4] = [32., .8]
    app = kits.Appearance(o)
    app.outfield = np.full(app.side.shape, -1, np.int8)
    app.side[:, 1] = 0
    app.outfield[:, 1] = 0
    app.certain[:, 1] = True
    if vacant:
        x.source[:32, SLOT] = REFERENCE
        x.xy[:32, SLOT] = p[32]
        x.sigma[:32, SLOT] = 255
        x.source[32:, SLOT] = CAMERA
        x.xy[32:, SLOT] = p[32:]
    return x, o, app


class CornerCoverageTests(unittest.TestCase):
    def test_quality_diagnostics_respect_measured_omissions(self):
        from siege_engine.benchmark_fresh import disagreements
        from siege_engine.benchmark_rescore import compare

        x, o, app = scene()
        x.meta.update(start_us=0, vod="synthetic")
        # Some actual setup samples may have direct ball measurements.
        x.source[12:16, 22] = RADAR
        x.repairs = [[22, 8, 12, 8, 39, 14], [22, 16, 32, 8, 39, 14]]
        old = deepcopy(x)
        corner_players.audit(x, o, app)
        self.assertEqual(old.summary()["direct"], 4)
        self.assertEqual(x.summary()["direct"], 0)
        self.assertEqual(compare(old, x)["lost"], 24)
        results = disagreements(x, old)
        self.assertEqual(results["supported"], x.summary()["supported"])
        self.assertEqual(results["direct"], x.summary()["direct"])
        self.assertEqual(results["unordered_compared"], 24*22)

    def test_confirmed_omission_reduces_the_summary_without_dropping_evidence(self):
        for left in (True, False):
            with self.subTest(left=left):
                x, o, app = scene(left=left)
                before = deepcopy(x)
                self.assertNotIn("corner_conflicts", before.summary())
                self.assertEqual(corner_players.audit(x, o, app), 0)
                self.assertEqual(x.meta["corner_conflicts"], [[8, 31, 39, 8, 31]])
                self.assertEqual(x.summary()["corner_conflicts"], 24)
                self.assertEqual(x.summary()["players"], before.summary()["players"]-24)
                self.assertEqual(x.summary()["supported"], before.summary()["supported"]-24)
                self.assertEqual(x.summary()["ball"], before.summary()["ball"])
                self.assertEqual(x.summary()["longest"], len(x.pts))
                self.assertTrue(x.missing_kicker[HOLD].all())
                self.assertFalse(x.terminal_players.any())
                for field in ("flags", "source", "xy", "pts", "camera", "disputes", "sigma", "z"):
                    np.testing.assert_array_equal(getattr(x, field), getattr(before, field))
                x.validate()

    def test_single_player_vacancy_uses_only_camera_boot_and_has_no_analysis_credit(self):
        for left in (False, True):
            with self.subTest(left=left):
                x, o, app = scene(vacant=True, left=left)
                old = deepcopy(x)
                self.assertEqual(corner_players.audit(x, o, app), 24)
                self.assertEqual(x.terminal_players.sum(), 24)
                self.assertEqual(x.repairs[-1], [SLOT, 8, 32, -1, -1, CORNER_FOOT])
                self.assertTrue((x.source[HOLD, SLOT] == CAMERA).all())
                self.assertTrue(((x.disputes[HOLD] >> SLOT) & 1).all())
                self.assertFalse(x.missing_kicker.any())
                points = ball.ground(o.bodies[HOLD, 1, :2], x.pose(HOLD))
                np.testing.assert_allclose(x.xy[HOLD, SLOT], points, atol=.001)
                self.assertTrue((np.linalg.norm(points-x.xy[HOLD, 22], axis=1) > .5).all())
                self.assertFalse(x.summary()["player_jumps"])
                np.testing.assert_array_equal(x.identity_supported, old.supported)
                hidden = x.analysis_view()
                for field in ("source", "xy", "disputes", "sigma", "flags"):
                    np.testing.assert_array_equal(getattr(old, field), getattr(hidden, field))
                self.assertEqual(old.summary(), hidden.summary())
                self.assertEqual(corner_players.audit(x, o, app), 0)
                x.validate()

    def test_no_insertion_without_unique_return_and_a_measured_run_up(self):
        for condition in ("same_side_missing", "wrong_side", "no_run_up", "dispute",
                          "no_return", "official", "quarantine", "barrier", "bad_clock",
                          "wrong_exposure", "same_return", "lost_return",
                          "no_controller", "wandering_controller"):
            with self.subTest(condition=condition):
                x, o, app = scene(vacant=True)
                if condition == "same_side_missing":
                    x.source[HOLD, 3] = REFERENCE
                elif condition == "wrong_side":
                    app.side[:] = 1
                elif condition == "no_run_up":
                    o.bodies[HOLD, 1] = o.bodies[8, 1]
                elif condition == "dispute":
                    x.disputes[HOLD] |= 1 << SLOT
                elif condition == "no_return":
                    x.source[32:, SLOT] = RADAR
                elif condition == "official":
                    app.side[:, 1] = -1
                    app.outfield[:, 1] = -1
                elif condition == "quarantine":
                    x.meta["misregistered_hud"] = [[8, 32]]
                elif condition == "barrier":
                    x.flags[HOLD] |= PHASE
                elif condition == "bad_clock":
                    o.pts[2::5] += 1
                elif condition == "wrong_exposure":
                    o.bodies[HOLD, 2:, 0] += 80.
                elif condition == "same_return":
                    x.source[32:, 17] = CAMERA
                    x.xy[32:, 17] = x.xy[32:, SLOT]
                elif condition == "lost_return":
                    x.disputes[32:] |= 1 << SLOT
                elif condition == "no_controller":
                    o.markers[:] = 0
                elif condition == "wandering_controller":
                    o.markers[:, 1, 0] += 80.
                self.assertEqual(corner_players.audit(x, o, app), 0)
                self.assertFalse(x.missing_kicker.any())
                self.assertFalse(x.terminal_players.any())

    def test_occupied_site_spare_foot_or_competing_camera_points_do_not_veto(self):
        for condition in ("occupied", "vacant", "nearby", "several", "bad_colour",
                          "missing_camera", "no_markers", "no_ball", "brief", "objection"):
            with self.subTest(condition=condition):
                x, o, app = scene()
                if condition == "occupied":
                    x.xy[HOLD, 5] = x.xy[HOLD, 22]
                elif condition == "vacant":
                    x.source[HOLD, 17] = REFERENCE
                elif condition == "nearby":
                    x.xy[HOLD, 3] = x.xy[HOLD, 22]+[-6., 0.]
                elif condition == "several":
                    o.bodies[:, 2] = o.bodies[:, 1]
                    o.bodies[:, 2, 0] -= 18
                    app.outfield[:, 2] = 0
                elif condition == "bad_colour":
                    app.side[:, 1] = 1
                elif condition == "missing_camera":
                    x.flags[HOLD] &= np.uint8(255 ^ CAMERA_OK)
                elif condition == "no_markers":
                    o.markers = None
                elif condition == "no_ball":
                    x.meta.pop("corner_setups")
                elif condition == "brief":
                    o.bodies[11:32, 1, 3] = 0
                elif condition == "objection":
                    withheld = ball.ground(o.bodies[HOLD, 1, :2], x.pose(HOLD))
                    app.objections = (np.arange(8, 32), withheld, np.zeros(24))
                self.assertEqual(corner_players.audit(x, o, app), 0)
                self.assertFalse(x.missing_kicker.any())
                self.assertNotIn("corner_conflicts", x.summary())

    def test_signed_conflict_survives_storage_and_full_seams(self):
        old, o, app = scene()
        adjusted = deepcopy(old)
        corner_players.audit(adjusted, o, app)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"corner.npz"
            x = Timeline.load(path, adjusted.save(path))
            self.assertEqual(x.summary(), adjusted.summary())
            np.testing.assert_array_equal(x.missing_kicker, adjusted.missing_kicker)
            _flip(x)
            self.assertEqual(x.summary(), adjusted.summary())
            parts = [(x,), (adjusted,)]
            shifted = corner_audit.joined(parts, [{"tick": 0}, {"tick": 48}])
            self.assertEqual(shifted, [[8, 31, 39, 8, 31], [56, 79, 87, 56, 79]])
        kept = solver.preserve_prefix(deepcopy(old), adjusted, 41)
        np.testing.assert_array_equal(kept.missing_kicker, adjusted.missing_kicker)
        replaced = revision.splice(deepcopy(adjusted), old, 6, 42)
        np.testing.assert_array_equal(replaced.missing_kicker, adjusted.missing_kicker)
        renewed = revision.splice(deepcopy(old), adjusted, 6, 42)
        self.assertNotIn("corner_conflicts", renewed.summary())
        partial = revision.splice(deepcopy(old), adjusted, 16, 22)
        expected = adjusted.missing_kicker.copy()
        expected[16:22] = False
        np.testing.assert_array_equal(partial.missing_kicker, expected)
        patched = revision.splice(deepcopy(adjusted), old, 16, 22)
        np.testing.assert_array_equal(patched.missing_kicker, adjusted.missing_kicker & ~expected)

    def test_terminal_boot_storage_flip_and_unsupported_reclassification(self):
        x, o, app = scene(vacant=True)
        self.assertEqual(corner_players.audit(x, o, app), 24)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"foot.npz"
            t = Timeline.load(path, x.save(path))
            self.assertEqual(x.summary(), t.summary())
            _flip(t)
            self.assertTrue(t.terminal_players[HOLD, SLOT+11].all())
            self.assertFalse(t.identity_supported[HOLD, SLOT+11].any())
            t.validate()
        for condition in ("type", "dispute", "camera"):
            bad = deepcopy(x)
            if condition == "type":
                bad.source[12, SLOT] = RADAR
            elif condition == "dispute":
                bad.disputes[15] = 0
            elif condition == "camera":
                bad.flags[17] &= np.uint8(255 ^ CAMERA_OK)
            with self.assertRaises(ValueError):
                bad.validate()

    def test_return_boot_reprojects_with_camera_yaw_and_anisotropic_pitch(self):
        x, o, app = scene(vacant=True)
        occupied = (o.bodies[:, :, 3] > .55)
        world = ball.ground(o.bodies[:, :, :2], x.pose()[:, None])
        x.yaw = np.full(len(o.live), .12, np.float32)
        pixels = ball_flight.project(world, np.zeros(occupied.shape), x.pose()[:, None])
        o.bodies[occupied, :2] = pixels[occupied]
        o.markers[:, 1, :2] = o.bodies[:, 1, :2]-[0., 44.]
        # A nonuniform pitch mapping changes both directional tangents.
        n = len(o.live)
        metric = [.942, .991, 3.045, .306]
        x.meta["pitch_metric"] = [[0, n, *metric, *metric, 8, 8]]
        x.xy[:] = x.xy*metric[:2]+metric[2:]
        x.camera[:, :2] = x.camera[:, :2]*metric[:2]+metric[2:]
        x.camera[:, 2] *= metric[0]
        x.camera[:, 5] *= metric[0]/metric[1]
        self.assertEqual(corner_players.audit(x, o, app), 24)
        projected = ball_flight.project(x.xy[HOLD, SLOT], np.zeros(24), x.pose(HOLD))
        np.testing.assert_allclose(projected, o.bodies[HOLD, 1, :2], atol=.002)
        x.validate()

    def test_malformed_stale_or_overlapping_conflicts_are_not_quality_evidence(self):
        for condition in ("time", "overlap", "type", "slot", "site", "truncated"):
            with self.subTest(condition=condition):
                x, o, app = scene()
                corner_players.audit(x, o, app)
                rows = x.meta["corner_conflicts"]
                if condition == "time":
                    rows[0][4] += 1
                elif condition == "overlap":
                    rows.append(rows[0].copy())
                elif condition == "type":
                    rows[0][3] = True
                elif condition == "slot":
                    x.source[11, 0] = REFERENCE
                elif condition == "site":
                    x.xy[12, 0] = x.xy[12, 22]
                elif condition == "truncated":
                    x.meta.pop("corner_setups")
                with self.assertRaises(ValueError):
                    x.validate()


if __name__ == "__main__":
    unittest.main()
