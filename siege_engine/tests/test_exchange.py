"""Controlled exchanges on the measured FC 27 Clubs camera clock."""
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

import numpy as np

from siege_engine.scouting import contact, contact_motion, exchange, goal_motion
from siege_engine.tests.test_contact_motion import _legacy_trace, _scene
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import AIR, CAMERA, CUT, ESTIMATE, RESTART


def _change(kind="exchange", legacy=True):
    """Two observed boots converge and separate. No scoreboard or name."""
    track, source, start = _scene("release", legacy=legacy, depth=False)
    grid = np.arange(len(source.ball))
    end = start+10
    u = (grid-start-5)/30.
    origin = np.array([52., 34.])
    ball = origin+u[:, None]*np.where((u < 0.)[:, None], [4., 0.], [-3., 3.])
    j = origin+u[:, None]*[4., 0.]+[0., .42]
    k = origin+u[:, None]*[-3., 3.]-[0., .52]
    if kind == "coast":
        ball = origin+u[:, None]*[4., 0.]
        j = ball-np.maximum(0., u)[:, None]*[8., 0.]+[0., .44]
        k = ball-np.minimum(0., u)[:, None]*[8., 0.]-[0., .44]
    if kind == "release":
        sec = (grid-start)/30.
        j = origin+sec[:, None]*[1., 0.]
        k = np.broadcast_to(origin+[4.20, .0], j.shape)
        ball = np.where((sec < .0)[:, None], j, origin+[12.6, 0.]*np.minimum(sec, 1./3)[:, None])
    poses = np.repeat(track.camera, 5, axis=0)
    zeros = np.zeros(len(grid))
    source.ball[:] = 0.
    use = (grid >= start-11) & (grid <= end+11)
    source.ball[use, 3, :2] = project(ball[use], zeros[use], poses[use])
    source.ball[use, 3, 2] = .98
    track.xy[:, 22] = ball[2::5]
    if not legacy:
        source.contact_feet = np.zeros((len(grid), 8, 4), np.float32)

    def put(slot, index, foot):
        track.xy[:, slot] = foot[2::5]
        track.source[:, slot] = CAMERA
        xy = project(foot, zeros, poses)
        top = project(foot, zeros+1.85, poses)
        data = np.column_stack((xy, xy[:, 1]-top[:, 1], zeros+.96))
        if legacy:
            source.bodies[:, index, :4] = data[::2]
        else:
            source.bodies[:, index, :4] = data[2::5]
            keep = (grid%2 == 0) & (grid%5 != 2) & use
            source.contact_feet[keep, index] = data[keep]

    put(6, 0, j)
    put(13, 6, k)
    if kind == "third":
        put(8, 7, np.broadcast_to(origin+[.68, .58], j.shape))
    trace = _legacy_trace(source) if legacy else contact.trace(track, source)
    return track, source, trace


class ExchangeTests(unittest.TestCase):
    def test_release_separates_before_opposition_contact(self):
        for legacy in (True, False):
            with self.subTest(legacy=legacy):
                t, s, trace = _change("release", legacy)
                view = goal_motion._view(t, s)
                evidence = exchange.assess(t, s, trace, view=view)
                found = evidence.between(8, 10, 6, 13)
                self.assertIsNotNone(found)
                self.assertEqual((found.kind, found.code), ("release", exchange.SEPARATED))
                self.assertEqual(found.pivot, found.references[0][0])
                self.assertGreater(found.velocity[0], 10.5)
                self.assertGreaterEqual(len(found.references), 6)
                self.assertTrue(all(j == 3 for _, j in found.references))
                self.assertEqual({6, 13}, {j for _, _, j, _ in found.boots})
                self.assertIsNone(evidence.between(8, 10, 13, 6))
                self.assertIsNone(evidence.between(8, 10, 6, 8))
                self.assertTrue(json.dumps(found.audit(), allow_nan=False))

    def test_exchange_needs_control_change_and_simultaneous_opposing_boots(self):
        for legacy in (True, False):
            with self.subTest(legacy=legacy):
                track, source, trace = _change(legacy=legacy)
                probe = exchange.assess(track, source, trace)
                found = probe.between(8, 10, 6, 13)
                self.assertIsNotNone(found)
                self.assertEqual((found.kind, found.code), ("exchange", exchange.PAIRED))
                self.assertTrue(found.challenge)
                self.assertEqual(len(found.velocity), 4)
                self.assertIn(found.pivot, dict(found.references))
                for q, x, y, ray in found.challenge:
                    self.assertNotEqual(x, y)
                    self.assertIsNotNone(contact_motion.exposure_feet(source, q, legacy))
                    self.assertGreater(source.ball[q, ray, 2], .6)
                self.assertTrue(json.dumps(found.audit(), allow_nan=False))

    def test_positive_departure_in_paired_window_vetoes_a_tackle(self):
        track, source, trace = _change()
        release = SimpleNamespace(kind="release", slot=6, exposure=47)
        interval = SimpleNamespace(slot=6, departure=release)
        for pivots, intervals in (((release,), ()), ((), (interval,)), ((release,), (interval,))):
            evidence = exchange.assess(track, source, trace, pivots=pivots, intervals=intervals)
            found = evidence.between(8, 10, 6, 13)
            self.assertEqual((found.kind, found.code), ("conflict", exchange.INCOMPATIBLE))
            self.assertEqual(found.conflicts, (47,))
            self.assertTrue(json.dumps(found.audit(), allow_nan=False))
        release.exposure = 25
        evidence = exchange.assess(track, source, trace, pivots=(release,))
        self.assertEqual(evidence.between(8, 10, 6, 13).kind, "exchange")

    def test_nearby_runner_cannot_acquire_a_coasting_ball(self):
        for legacy in (True, False):
            track, source, trace = _change("coast", legacy)
            probe = exchange.assess(track, source, trace)
            self.assertIsNone(probe.between(8, 10, 6, 13))

    def test_a_third_measured_boot_can_only_veto_attribution(self):
        track, source, trace = _change("third")
        probe = exchange.assess(track, source, trace)
        value = probe.between(8, 10, 6, 13)
        self.assertIsNotNone(value)
        self.assertEqual((value.kind, value.code), ("conflict", exchange.THIRD_BOOT))
        self.assertTrue(all(j == 8 for _, _, j, _ in value.boots))

    def test_invalid_or_unrelated_actor_cannot_acquire_a_pair(self):
        for error in ("height", "air", "cut", "stop", "uncertain", "absent", "clock"):
            with self.subTest(error=error):
                t, s, trace = _change()
                if error == "height":
                    t.z[9] = 2.
                if error == "air":
                    t.flags[9] |= AIR
                if error == "cut":
                    t.flags[9] |= CUT
                if error == "stop":
                    t.flags[9] |= RESTART
                if error == "uncertain":
                    t.disputes[8] |= 1 << 6
                if error == "absent":
                    t.source[10, 13] = ESTIMATE
                if error == "clock":
                    s.timestamps[46] = np.nan
                value = exchange.assess(t, s, trace).between(8, 10, 6, 13)
                self.assertIsNone(value)

    def test_absence_or_malformed_stream_cannot_supply_evidence(self):
        t, s, tr = _change(legacy=False)
        for source, trace in ((None, tr), (s, None), (replace(s, contact_feet=None), tr)):
            self.assertIsNone(exchange.assess(t, source, trace).between(8, 10, 6, 13))
        view = goal_motion._view(t, s)
        s.pts[44] += 350
        with self.assertRaisesRegex(ValueError, "exposure clock"):
            exchange.assess(t, s, tr, view=view)

    def test_empty_or_mirrored_supplement_cannot_prove_a_two_boot_change(self):
        track, source, trace = _change("exchange", legacy=False)
        mirrored = source.contact_feet.copy()
        mirrored[..., 0] = np.where(mirrored[..., 3] > 0., 960.-mirrored[..., 0], 0.)
        regular = np.zeros_like(mirrored)
        for bank in (regular, mirrored):
            evidence = exchange.assess(track, replace(source, contact_feet=bank), trace)
            self.assertIsNone(evidence.between(8, 10, 6, 13))

    def test_ungated_camera_challenge_counts_all_adjacent_opposite_slots(self):
        from siege_engine import benchmark_exchange
        for kind in ("exchange", "release", "coast", "third"):
            for legacy in (True, False):
                t, s, trace = _change(kind, legacy)
                original = s.ball.copy()
                counts, rows, controls, errors, _ = benchmark_exchange.assess(t, s, trace)
                self.assertEqual(counts["cases"], 1)
                self.assertEqual(int(t.live.sum()), counts["live"])
                self.assertEqual(len(rows), int(kind != "coast"))
                self.assertEqual(counts["recovered"], len(rows))
                self.assertTrue(all(error < 1e-4 for error in errors))
                for label in ("only_centres", "repeat_centres", "reordered", "shift_ball"):
                    self.assertEqual(controls[label]["unknown"], counts["cases"])
                np.testing.assert_array_equal(s.ball, original)

    def test_swapped_camera_clock_or_repeated_ball_is_not_a_release(self):
        for kind in ("exchange", "release"):
            t, s, tr = _change(kind)
            rows = s.ball.reshape((-1, 5, 8, 3))
            tests = [np.repeat(s.ball[2::5], 5, axis=0),
                     rows[:, [3, 0, 2, 4, 1]].reshape(s.ball.shape),
                     np.roll(s.ball, 37, axis=0)]
            for trial in tests:
                changed = replace(s, ball=trial)
                self.assertIsNone(exchange.assess(t, changed, tr).between(8, 10, 6, 13))


if __name__ == "__main__":
    unittest.main()
