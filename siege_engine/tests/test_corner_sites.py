"""Persist corner witnesses in the original sensor coordinate system."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.media import halves
from siege_engine.store import digest
from siege_engine.tests.test_halves import recording
from siege_engine.tracking import corner_sites, revision, solver
from siege_engine.tracking.timeline import (
    AIR, CUT, ESTIMATE, LIVE, RADAR, RESTART, STOP, Timeline,
)


def _track(sites=(), obs=None):
    if obs is None:
        pts = np.arange(90, dtype=np.int64)*5000
        base = [1, 30000]
        origin = 0
    else:
        pts = obs.pts[2::5].copy()
        base = obs.meta["timebase"]
        origin = obs.meta["origin_pts"]
    t = Timeline.empty(36, pts, base, origin_pts=origin, pose_ticks=0)
    t.flags[:] = LIVE
    t.source[:, :22] = RADAR
    t.xy[:, :22] = [52.5, 34.]
    for first, last, release, x, y in sites:
        sl = slice(first, last+1)
        t.flags[sl] |= STOP | RESTART
        t.source[sl, 22] = ESTIMATE
        t.xy[sl, 22] = [x, y]
        t.sigma[sl, 22] = 26
        t.disputes[sl] |= np.uint32(1 << 22)
        t.repairs.append([22, first, last+1, first, release, 14])
    if sites:
        t.meta["corner_setups"] = [list(r) for r in sites]
    return t.validate()


A = [8, 15, 20, 105.54, 68.]
B = [35, 44, 49, .54, -.64]
C = [64, 77, 82, 105., .64]


class CornerSiteTests(unittest.TestCase):
    def test_reject_ill_typed_or_stale_witnesses(self):
        for other in (None, {}, [A, A], [B, A], [A[:-1]], [[8., *A[1:]]],
                      [[True, *A[1:]]], [[-1, *A[1:]]], [[8, 15, 16, *A[3:]]],
                      [[*A[:3], "105.54", 68.]], [[*A[:3], np.nan, 68.]],
                      [[*A[:3], 105.57, 68.]], [[*A[:3], 10.1, 3.]],
                      [[8, 15, 91, *A[3:]]], [[8, 15, 11, *A[3:]]]):
            with self.subTest(other=other):
                t = _track([A, B])
                t.meta["corner_setups"] = other
                with self.assertRaises(ValueError):
                    t.validate()
        for case in ("no_anchor", "other_method", "no_flag", "new_cut", "air", "moved",
                     "no_dispute", "overwritten", "time_jump"):
            with self.subTest(case=case):
                t = _track([A])
                if case == "no_anchor":
                    t.repairs.clear()
                if case == "other_method":
                    t.repairs[0][-1] = 2
                if case == "no_flag":
                    t.flags[11] = LIVE
                if case == "new_cut":
                    t.flags[18] |= CUT
                if case == "air":
                    t.flags[11] |= AIR
                if case == "moved":
                    t.xy[9, 22] = [33., 27.]
                if case == "no_dispute":
                    t.disputes[12] = 0
                if case == "overwritten":
                    t.source[13, 22] = RADAR
                if case == "time_jump":
                    t.pts[18:] += 30000
                with self.assertRaises(ValueError):
                    t.validate()

    def test_site_is_bound_before_pitch_calibration_and_checked_after_storage(self):
        t = _track([A])
        t.meta["pitch_metric"] = [[0, 90, .985, .987, .46, .22, .985, .987, .46, .22, 10, 8]]
        t.xy[:] = t.xy*[.985, .987]+[.46, .22]
        self.assertEqual(corner_sites.holds(t), [A])
        edit = corner_sites.holds(t)
        edit[0][3] = 42.
        self.assertEqual(corner_sites.holds(t), [A])
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"site.npz"
            result = Timeline.load(p, t.save(p))
        self.assertEqual(corner_sites.holds(result), [A])
        result.meta.pop("pitch_metric")
        with self.assertRaises(ValueError):
            result.validate()

    def test_two_clocks_and_an_orientation_flip_change_only_times(self):
        raw = [("a"*64, recording()), ("b"*64, recording(True))]
        ctx = dict(mid=36, score=[1, 1], sha="roster")
        source = digest(["local-halves-v1", *[sha for sha, _ in raw]])
        obs = halves.assemble(raw, ctx)
        pieces = [_track([A], raw[0][1]), _track([B], raw[1][1])]
        orientations = [(0, [], {}), (1, [], {})]
        with patch("siege_engine.tracking.revision.reconstruct",
                   side_effect=[(v, {}) for v in pieces]), \
             patch("siege_engine.scouting.recognition.bind", side_effect=orientations):
            joined, *_ = halves.solve_pair(obs, ctx, source, lambda: None)
        split = len(raw[0][1].live)
        shifted = [t+split for t in B[:3]]+B[3:]
        self.assertTrue(joined.flags[split] & CUT)
        self.assertEqual(corner_sites.holds(joined), [A, shifted])
        self.assertEqual(joined.repairs[1], [22, split+35, split+45, split+35, split+49, 14])
        self.assertEqual(corner_sites.holds(pieces[1]), [B])

    def test_a_partial_edit_is_not_allowed_to_steal_a_witness(self):
        old = _track([A, B, C])
        newer = [32, 46, 50, 105.54, 68.]
        kept = revision.splice(_track([newer]), old, 27, 55)
        self.assertEqual(corner_sites.holds(kept), [A, newer, C])
        self.assertEqual(corner_sites.holds(old), [A, B, C])
        suffix = solver.preserve_prefix(_track([newer]), old, 27)
        self.assertEqual(corner_sites.holds(suffix), [A, newer])
        # Only the later evidence can confirm a release spanning this seam.
        unchanged = revision.splice(copy.deepcopy(old), old, 38, 40)
        self.assertEqual(corner_sites.holds(unchanged), [A, B, C])
        cleared = revision.splice(_track(), old, 48, 50)
        self.assertEqual(corner_sites.holds(cleared), [A, C])
        broken = revision.splice(_track(), old, 39, 43)
        self.assertEqual(corner_sites.holds(broken), [A, C])
        none = revision.splice(_track(), old, 1, 89)
        self.assertNotIn("corner_setups", none.meta)

    def test_splice_rejects_malformed_input_before_rebinding(self):
        old = _track([A])
        changed = _track([B])
        changed.meta["corner_setups"][0][3] = 6.
        with self.assertRaises(ValueError):
            revision.splice(changed, old, 24, 55)
        self.assertEqual(corner_sites.holds(old), [A])


if __name__ == "__main__":
    unittest.main()
