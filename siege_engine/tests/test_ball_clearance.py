"""A high bracket disqualifies ground contact but cannot supply altitude."""
import copy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.scouting import contact
from siege_engine.tracking import ball, ball_clearance
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    ABSENT, AIR, CAMERA, CAMERA_OK, CUT, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(*, paint=False, yaw=0.):
    n, tick = 17, 8
    q = np.arange(n*5)
    o = Observations.empty(125, n, [1, 30000], clock="presentation", origin_pts=0)
    o.live[:] = True
    o.pts[:] = q*1000 + np.rint(55*np.sin(.62*q)).astype(np.int64)
    t = Timeline.empty(125, o.pts[2::5].copy(), [1, 30000], origin_pts=0)
    t.flags[:] = LIVE | CAMERA_OK
    t.camera[:] = [52.5, 35., .095, .48, .001225, .43]
    if yaw:
        t.yaw = np.full(n, yaw, np.float32)

    centre = np.array([188 if paint else 111, 64])
    hud = np.tile(centre, (n, 1))
    hud[:, 0] += 4*(np.arange(n)-tick)
    point = (centre-ORIGIN)*SCALE
    t.camera[:, 0] = point[0] + (np.arange(n)-tick)*.72
    t.xy[:, 22] = (hud-ORIGIN)*SCALE
    t.source[:, 22] = RADAR
    t.sigma[:, 22] = 9
    # The actual selected footprint coincides exactly with a tracked
    # player's boot, despite being in the middle of a measured high pass.
    t.xy[:, 5] = point
    t.source[:, 5] = CAMERA
    o.radar[:, 0, :2] = hud
    o.radar[:, 0, 4] = 249
    clock = (o.pts-t.pts[tick])/30000.
    poses = np.repeat(t.pose(), 5, axis=0)
    poses[:, 0] = point[0] + .72*6.*clock
    position = np.tile(point, (len(q), 1))
    position[:, 0] += 4*SCALE[0]*6.*clock
    altitude = 3.2 - .5*7.65*clock**2
    o.ball[:, 1, :2] = project(position, altitude, poses)
    o.ball[:, 1, 2] = .96
    delta = q//5-tick
    if not paint:
        o.ball[(abs(delta) > 2) | (delta == 0)] = 0.
    else:
        o.ball[(abs(delta) > 3) | (abs(delta) == 1)] = 0.
        # A competing stationary spot on the turf moves on screen.
        spot = project(np.tile(point, (len(q), 1)), np.zeros(len(q)), poses)
        o.ball[:, 0, :2] = spot
        o.ball[:, 0, 2] = .99
    return t, o, tick


def _apply(t, o, locked=None):
    if locked is None:
        locked = np.zeros(len(t.pts), bool)
    c = ball.candidates(o, t)
    ball_clearance.apply(t, o, c, locked)


class BallClearanceTests(unittest.TestCase):
    def test_keep_observed_hud_only_veto_contact(self):
        for yaw in (0., .14):
            with self.subTest(yaw=yaw):
                t, o, tick = _scene(yaw=yaw)
                original = copy.deepcopy(t)
                before, _ = contact.grounded(t, t.direct, t.contact_blocked, t.boundaries)
                self.assertEqual(before[tick], 5)
                _apply(t, o)
                after, _ = contact.grounded(t, t.direct, t.contact_blocked, t.boundaries)
                self.assertEqual(after[tick], -1)
                self.assertTrue(t.flags[tick] & AIR)
                self.assertTrue(t.contact_blocked[tick])
                self.assertTrue(t.direct[tick, 22])
                self.assertTrue(np.isnan(t.z).all())
                for field in ("xy", "pts", "camera", "source", "sigma", "z", "disputes"):
                    np.testing.assert_array_equal(getattr(t, field), getattr(original, field))
                np.testing.assert_array_equal(t.flags & (255 ^ AIR), original.flags)
                self.assertEqual(t.repairs, [])
                with tempfile.TemporaryDirectory() as folder:
                    file = Path(folder) / "air.npz"
                    t.save(file)
                    saved = Timeline.load(file)
                    self.assertTrue(saved.flags[tick] & AIR)
                    self.assertTrue(np.isnan(saved.z[tick]))
                    self.assertTrue(saved.contact_blocked[tick])

    def test_both_measured_flanks_and_clock_required(self):
        for fault in ("incoming", "outgoing", "flanks", "no_held", "clock", "offset",
                      "held_timing", "no_left_check", "no_right_check", "ratio", "camera",
                      "wipe", "dispute", "cut", "match", "legacy",
                      "inactive", CUT, PHASE, STOP, RESTART):
            with self.subTest(fault=fault):
                t, o, i = _scene()
                if fault == "incoming":
                    o.ball[:5*i] = 0.
                elif fault == "outgoing":
                    o.ball[5*i:] = 0.
                elif fault == "flanks":
                    o.ball[5*(i-2):5*(i-1)] = 0.
                    o.ball[5*(i+2):] = 0.
                elif fault == "no_held":
                    o.ball[1::5] = o.ball[3::5] = 0.
                elif fault == "no_left_check":
                    o.ball[1:5*i:5] = o.ball[3:5*i:5] = 0.
                elif fault == "no_right_check":
                    o.ball[5*i+1::5] = o.ball[5*i+3::5] = 0.
                elif fault == "match":
                    o.meta["match_id"] += 1
                elif fault == "legacy":
                    o.meta["clock"] = "legacy"
                elif fault == "clock":
                    t.pts[i] += 1
                elif fault == "offset":
                    t.meta["timebase"] = [1, 30001]
                elif fault == "held_timing":
                    o.pts[1::5] = t.pts-1
                    o.pts[3::5] = t.pts+1
                elif fault == "ratio":
                    t.camera[i, 5] = 0.
                elif fault == "camera":
                    t.flags[i] = LIVE
                elif fault == "wipe":
                    t.meta["formation_resets"] = [[i-1, i, i+1]]
                elif fault == "dispute":
                    t.disputes[i] |= ball.BALL_BIT
                elif fault == "cut":
                    o.cut[i] = True
                elif fault == "inactive":
                    o.live[i] = False
                else:
                    t.flags[i] |= fault
                with np.errstate(divide="ignore", invalid="ignore"):
                    _apply(t, o)
                self.assertFalse((t.flags & AIR).any())

    def test_moving_ground_evidence_or_incompatible_hud_defeats_veto(self):
        for fault in ("ground", "missing", "jump", "competing", "class", "turn"):
            with self.subTest(fault=fault):
                t, o, i = _scene()
                if fault == "ground":
                    o.ball[5*i+2, 0, :2] = project(t.xy[i, 22], np.array(0.), t.pose(i))
                    o.ball[5*i+2, 0, 2] = .99
                elif fault == "missing":
                    o.radar[i] = 0
                elif fault == "jump":
                    o.radar[i, 0, 1] += 5
                elif fault == "competing":
                    o.radar[i, 1] = o.radar[i, 0]
                    o.radar[i, 1, 0] += 20
                elif fault == "class":
                    o.radar[i, 0, 2] = 224
                elif fault == "turn":
                    o.radar[i+1, 0, 1] += 6
                _apply(t, o)
                self.assertFalse((t.flags & AIR).any())

    def test_no_new_measurements_or_change_to_a_different_selection(self):
        for variant in ("locked", "absent", "other", "height", "camera"):
            with self.subTest(variant=variant):
                t, o, i = _scene()
                locked = np.zeros(len(t.pts), bool)
                if variant == "locked":
                    locked[i] = True
                if variant == "absent":
                    t.source[i, 22] = ABSENT
                    t.xy[i, 22] = np.nan
                if variant == "other":
                    t.xy[i, 22] += [4., 1.]
                if variant == "height":
                    t.z[i] = .21
                if variant == "camera":
                    t.source[i, 22] = CAMERA
                source = t.source.copy()
                value = t.z.copy()
                _apply(t, o, locked)
                self.assertFalse(t.flags[i] & AIR)
                np.testing.assert_array_equal(t.source, source)
                np.testing.assert_array_equal(t.z, value)

    def test_crossing_penalty_mark_requires_separate_high_interior_bearing(self):
        t, o, i = _scene(paint=True)
        _apply(t, o)
        self.assertTrue(t.flags[i] & AIR)
        t, o, i = _scene(paint=True)
        o.ball[5*i:5*i+5, 1] = 0.
        _apply(t, o)
        self.assertFalse(t.flags[i] & AIR)

    def test_reverse_vertical_velocity_on_either_outer_flank_vetoes_air(self):
        for direction in (-1, 1):
            with self.subTest(direction=direction):
                t, o, i = _scene()
                j = i + 2*direction
                # A convincing descent before the hidden tick, followed by
                # an ascent, can also be the ground impact of a bouncing ball.
                ray = project(t.xy[j, 22], np.array(5.5), t.pose(j))
                o.ball[5*j:5*j+5, 1, :2] = ray
                _apply(t, o)
                self.assertFalse(t.flags[i] & AIR)
