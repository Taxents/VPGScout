"""An amber indicator needs an independent thrower and measured release."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine import benchmark_ball
from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_chroma, ball_flight
from siege_engine.tracking.timeline import (
    AIR, CUT, ESTIMATE, ORIGIN, RESTART, SCALE, STOP, Timeline,
)


def sideline(side=-1, *, hand=True, overhead=False):
    obs, track, _, _ = scene(n=27)
    n = len(track.pts)
    obs.ball[:] = 0.
    obs.radar[:] = 0
    track.camera[:, :2] = [45., 15. if side < 0 else 53.]
    # Registered independent player glyphs. None coincides with the ball.
    obs.radar[:, 2:22, 0] = 15+np.arange(20)*10
    obs.radar[:, 2:22, 1] = 48+np.arange(20)*2
    obs.radar[:, 2:12, 2] = 230
    obs.radar[:, 12:22, 3] = 230
    obs.cross_ball = np.zeros((5*n, 6, 6), np.uint8)
    first, last = 4, 13
    base = np.rint(np.array([45., 68. if side > 0 else 0.])/SCALE+ORIGIN)
    base[1] += 3*side
    held = (base-ORIGIN)*SCALE
    age = np.maximum(0., (np.arange(5*n)-2)/5.-last)
    xy = np.rint(base+age[:, None]*np.array([2., -3.*side]))
    obs.cross_ball[5*first:, 0, :2] = xy[5*first:]
    obs.cross_ball[5*first:, 0, 2:] = [218, 172, 115, 145]
    outgoing = np.arange(last+2, n)
    obs.radar[outgoing, 0, :2] = xy[outgoing*5+2]
    obs.radar[outgoing, 0, 4] = 247
    if hand:
        p = ball_flight.project(held, np.array(0.), track.pose(0))
        obs.bodies[first:last+1, 0, :4] = [*p, 34., .84]
    if overhead:
        pixel = ball_flight.project(held, np.array(2.), track.pose(0))
        obs.ball[5*first:5*(last+1), 0] = [*pixel, .72]
    return obs, track, first, last, held


def proposals(obs, track):
    cr = ball_chroma.measure(track, obs)
    return list(ball_chroma.throws(track, obs, ball.candidates(obs, track), cr))


class ChromaTests(unittest.TestCase):
    def test_direct_evidence_of_a_thrower_and_actual_release(self):
        for side in (-1, 1):
            with self.subTest(side=side):
                o, t, a, b, point = sideline(side)
                holds = proposals(o, t)
                self.assertEqual(len(holds), 1)
                self.assertEqual((holds[0].first, holds[0].last), (a, b))
                np.testing.assert_allclose(holds[0].xy[0], point, atol=.01)
                live = t.live.copy()
                primary = o.radar.copy()
                ball.recover(t, o, fresh=True)
                np.testing.assert_array_equal(t.live, live)
                np.testing.assert_array_equal(o.radar, primary)
                self.assertTrue(((t.flags[a:b+1] & (STOP | RESTART)) == STOP | RESTART).all())
                self.assertFalse((t.flags[b+1:] & (STOP | RESTART)).any())
                self.assertTrue((t.source[a:b+1, 22] == ESTIMATE).all())
                self.assertFalse(t.direct[a:b+1, 22].any())
                self.assertFalse((t.flags[a:b+1] & AIR).any())
                self.assertEqual(t.summary()["ball_jumps"], 0)
                self.assertEqual(t.repairs[0][-1], 10)
                # A released icon has no independent height. No event may
                # credit this 2-D sample as an undisputed ground touch.
                self.assertTrue(t.supported[b+1, 22])
                self.assertTrue(t.ball_disputed[b+1])
                self.assertFalse(t.direct[b+1, 22])

    def test_absence_ambiguity_or_another_player_is_not_a_throw(self):
        for case in ("player", "blank", "duplicate", "clock", "absent", "competing", "no_exit",
                     "no_body", "shift", "quarantine", "off", "cut", "infield"):
            with self.subTest(case=case):
                o, t, a, b, _ = sideline(hand=case != "no_body")
                if case == "player":
                    o.radar[a:b+1, 1, :2] = o.cross_ball[5*a+2, 0, :2]
                    o.radar[a:b+1, 1, 2] = 230
                elif case == "blank":
                    o.radar[:, :, 2:4] = 0
                elif case == "duplicate":
                    o.radar[:, 2:22, :2] = [55, 55]
                elif case == "clock":
                    o.pts[1::5] = o.pts[2::5]
                    o.pts[3::5] = o.pts[2::5]
                elif case == "absent":
                    o.cross_ball[2::5] = 0
                elif case == "competing":
                    o.cross_ball[:, 1] = o.cross_ball[:, 0]
                    o.cross_ball[5*a:, 1, 0] += 27
                elif case == "no_exit":
                    o.radar[:, :, 4] = 0
                elif case == "shift":
                    o.cross_ball = np.roll(o.cross_ball, 35, axis=0)
                elif case == "quarantine":
                    t.meta["misregistered_hud"] = [[a, b+1]]
                elif case == "off":
                    t.flags[b] = 0
                elif case == "cut":
                    t.flags[b+1] |= CUT
                elif case == "infield":
                    o.cross_ball[5*a:, 0, 1] += 18
                self.assertFalse(proposals(o, t))

    def test_a_raised_camera_ray_needs_real_subframes_too(self):
        o, t, a, b, _ = sideline(hand=False, overhead=True)
        self.assertEqual(len(proposals(o, t)), 1)
        o.ball[np.arange(len(o.ball)) % 5 != 2] = 0.
        self.assertFalse(proposals(o, t))
        o, t, a, b, p = sideline(hand=False, overhead=True)
        o.ball[5*a:5*(b+1), 0, :2] = ball_flight.project(p, np.array(0.), t.pose(0))
        self.assertFalse(proposals(o, t))

    def test_boundaries_do_not_depend_on_the_chunk_size(self):
        o, _, _, _, _ = sideline()
        n = len(o.live)
        copies = 64
        result = ball_chroma.trace(np.tile(o.cross_ball, (copies, 1, 1)),
                                   np.arange(copies*n*5, dtype=np.int64),
                                   o.meta["timebase"], np.tile(o.radar, (copies, 1, 1)))
        for row in (result.xy, result.motion, result.separated, result.visible):
            np.testing.assert_array_equal(row[:n], row[-n:])

    def test_durable_method_is_preserved_in_the_archive(self):
        o, t, _, _, _ = sideline()
        ball.recover(t, o, fresh=True)
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory)/"track.npz"
            proof = t.save(filename)
            recovered = Timeline.load(filename, proof)
        self.assertEqual(t.repairs, recovered.repairs)
        self.assertIn(10, [row[-1] for row in recovered.repairs])
        np.testing.assert_array_equal(t.disputes, recovered.disputes)
        np.testing.assert_array_equal(t.flags, recovered.flags)

    def test_a_separate_paired_ground_or_aerial_path_blocks_the_hold(self):
        for height in (0., 3.):
            with self.subTest(height=height):
                o, t, a, b, _ = sideline()
                rows = np.arange(a, b+1)
                other = np.column_stack((39.+rows, np.full(len(rows), 20.)))
                o.ball[5*rows+2, 0, :2] = ball_flight.project(
                    other, np.full(len(rows), height), t.pose(rows))
                o.ball[5*rows+2, 0, 2] = .98
                o.radar[rows, 0, :2] = np.rint(other/SCALE+ORIGIN)
                o.radar[rows, 0, 4] = 249
                for delta in (-2, -1, 1, 2):
                    o.ball[5*rows+2+delta] = o.ball[5*rows+2]
                self.assertFalse(proposals(o, t))

    def test_missing_early_launch_cannot_be_replaced_by_a_projection(self):
        o, t, a, b, p = sideline()
        c = ball.candidates(o, t)
        cr = ball_chroma.measure(t, o)
        hold = proposals(o, t)[0]
        hold.departure = b+5
        # The first moving sample is absent, but the measured tail is sound.
        cr.motion[b+1] = 0.
        t.source[hold.departure, 22] = ball.RADAR
        t.xy[hold.departure, 22] = c.xy[hold.departure, ball.N_IMAGE]
        ball_chroma.launches(t, o, c, cr, [hold])
        self.assertFalse(t.supported[b+1, 22])
        self.assertTrue(t.supported[b+2:hold.departure, 22].all())
        self.assertTrue(t.ball_disputed[b+2:hold.departure].all())
        self.assertTrue(t.direct[hold.departure, 22])

    def test_alignment_and_clock_must_match(self):
        o, t, _, _, _ = sideline()
        with self.assertRaises(ValueError):
            ball_chroma.measure(t, replace(o, cross_ball=o.cross_ball[:-1]))
        o.meta["timebase"] = [1, 60]
        with self.assertRaises(ValueError):
            ball_chroma.measure(t, o)
        o.meta["timebase"] = [1, 30]
        o.pts[2::5] += 1
        self.assertFalse(proposals(o, t))

    def test_preexisting_observation_and_legacy_solve_remain_fixed(self):
        o, t, a, b, _ = sideline()
        t.xy[a, 22] = [40., 4.]
        t.sigma[a, 22] = 14
        t.source[a, 22] = ESTIMATE
        ball.recover(t, o, fresh=True)
        np.testing.assert_array_equal(t.xy[a, 22], [40., 4.])
        self.assertFalse(any(row[-1] == 10 for row in t.repairs))
        o, t, _, _, _ = sideline()
        ball.recover(t, o, fresh=False)
        self.assertFalse(any(row[-1] == 10 for row in t.repairs))
        self.assertFalse((t.flags & RESTART).any())

    def test_frozen_audit_conceals_all_views_of_the_same_glyph(self):
        o, t, a, b, _ = sideline()
        o.edge_ball = np.ones((len(o.live), 6, 3), np.float32)
        before = benchmark_ball._fingerprint(t, o)
        hidden = np.arange(a, b+1)
        blind = benchmark_ball._blind_hud(o, hidden, keep_players=True)
        self.assertFalse(blind.cross_ball[5*a:5*(b+1)].any())
        self.assertFalse(blind.edge_ball[hidden].any())
        np.testing.assert_array_equal(blind.radar[:, :, :4], o.radar[:, :, :4])
        self.assertTrue(o.cross_ball[5*a:5*(b+1)].any())
        self.assertNotEqual(benchmark_ball._fingerprint(t, blind), before)
        o.cross_ball[5*a, 0, 2] -= 1
        self.assertNotEqual(benchmark_ball._fingerprint(t, o), before)
        self.assertFalse(proposals(blind, t))
