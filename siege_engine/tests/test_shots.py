"""Motion-based shot evidence. No identity data or provider scores required."""
import json
import unittest

import numpy as np

from siege_engine.scouting.contact import Trace, trace
from siege_engine.scouting.shots import contradicts, detect
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    AIR, BRIDGE, CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, PHASE, REFERENCE, RESTART, STOP,
    Timeline,
)
from siege_engine.vision.observations import Observations


def fixture(end="goal", first_time=False):
    a = Timeline.empty(71, np.arange(20)*5+2, (1, 30), clock="presentation", origin_pts=0)
    a.xy[:, :22, 0] = np.linspace(2, 91, 22)
    a.xy[:, :22, 1] = np.linspace(3, 19, 22)
    a.xy[:, 4] = [86, 34]
    a.xy[:, 17] = [100, 38]
    a.flags[:] = LIVE | CAMERA_OK
    a.camera[:] = [93, 34, .095, .6, .0002, .8]
    a.source[:] = CAMERA
    a.xy[:5, 22] = [86, 34]
    if first_time:
        a.xy[:4, 22] = [[86, 22], [86, 25], [86, 28], [86, 31]]
    a.xy[5:9, 22] = [[89.5, 34], [93, 34], [96.5, 34], [100, 34]]
    if end == "goal":
        a.xy[9, 22] = [103.5, 34]
        a.xy[10:, 22] = [106, 34]
    elif end == "save":
        a.xy[7, 17] = [100.5, 35.6]
        a.xy[8:, 17] = [100.5, 34]
        a.xy[9:, 22] = [100.3, 34]
    elif end == "rebound":
        a.xy[7, 17] = [100.8, 35]
        a.xy[8:, 17] = [100.4, 34]
        a.xy[9:12, 22] = [[97.5, 35.5], [95, 37], [92.5, 38.5]]
        a.xy[:, 7] = [92.5, 38.5]
        a.xy[12:15, 22] = [[96, 37.5], [99.5, 36.5], [103, 35.5]]
        a.xy[15:, 22] = [106, 34.5]
    return a


def exposures(a, hits=()):
    clock = np.arange(len(a.pts)*5)/30.
    xy = np.column_stack([np.interp(clock, a.time, col) for col in a.xy[:, 22].T])
    owner = np.full(len(clock), -1, np.int16)
    for t, j in hits:
        owner[5*t+1:5*t+3] = j
    return Trace(owner, xy, clock)


def read(a, *, goals=(10,), direction=1, **kwargs):
    finishes = [dict(at=i, side=0, direction=direction) for i in goals]
    kwargs.setdefault("keeper", lambda t, side: 17 if side == 1 else None)
    return detect(a, np.full(len(a.pts), direction), finishes=finishes, **kwargs)


class ShotTests(unittest.TestCase):
    def test_deflection_cannot_use_an_unmeasured_or_discontinuous_third_point(self):
        a=fixture("save")
        self.assertTrue(any(r.end==8 for r in read(a,goals=())))
        for fault in ("reference","disputed","estimate","cut","jump","clock"):
            with self.subTest(fault=fault):
                a=fixture("save")
                if fault=="reference": a.source[9,22]=REFERENCE
                if fault=="disputed": a.disputes[9]|=1<<22
                if fault=="estimate": a.source[9,22]=ESTIMATE
                if fault=="cut": a.flags[9]|=CUT
                if fault=="jump": a.xy[9,22]=[51.,27.]
                if fault=="clock": a.pts[9:]+=19
                self.assertFalse(any(r.end==8 for r in read(a,goals=())))
                if fault in ("reference","disputed","estimate"):
                    a.xy[9,22]=[97.,34.]
                    self.assertFalse(any(r.end==8 for r in read(a,goals=())))

    def assertAnonymous(self, rows):
        for row in rows:
            self.assertFalse(row.verified)
            self.assertEqual(row.outcome, "unresolved")
            self.assertEqual((row.slot, row.keeper, row.goal_at, row.save_at, row.save_end),
                             (None, None, None, None, None))

    def test_strike_and_matching_score_are_independent(self):
        a = fixture()
        goal, = read(a)
        self.assertEqual((goal.start, goal.end, goal.slot, goal.side, goal.reason, goal.goal_at),
                         (4, 10, 4, 0, "score_change", 10))
        self.assertTrue(goal.verified)
        self.assertFalse(goal.data["one_touch"])
        self.assertEqual((goal.data["aim"], goal.data["speed"]), (34., 21.))
        json.dumps(goal.data, allow_nan=False)
        self.assertAnonymous(read(a, goals=()))
        self.assertAnonymous(read(a, goals=(6,)))
        self.assertAnonymous(read(a, goals=(10, 10)))
        self.assertAnonymous(detect(a, np.ones(20), finishes=[dict(at=10, side=1)]))
        self.assertAnonymous(detect(a, np.ones(20), finishes=[dict(at=10, side=0, direction=-1)]))
        a.xy[:10, 22, 0] = np.arange(10)*3.5+72
        self.assertAnonymous(read(a))

    def test_one_touch_needs_real_distinct_source_frames_and_a_turn(self):
        a = fixture(first_time=True)
        self.assertAnonymous(read(a))
        s = exposures(a, [(4, 4)])
        self.assertFalse(s.support(4, 4))
        shot, = read(a, trace=s)
        self.assertTrue(shot.verified)
        self.assertTrue(shot.data["one_touch"])
        self.assertEqual(shot.data["native_count"], 2)
        s.timestamps[21] = s.timestamps[22]
        self.assertAnonymous(read(a, trace=s))
        s = exposures(a, [(4, 4)])
        s.ball[17:22] = np.c_[np.arange(5)*.7+82.5, np.full(5, 34)]
        self.assertAnonymous(read(a, trace=s))
        s.ball[21] = np.nan
        self.assertAnonymous(read(a, trace=s))

    def test_real_camera_reader_supports_first_time_release(self):
        a = fixture(first_time=True)
        o = Observations.empty(71, len(a.pts), (1, 30), clock="presentation", origin_pts=0)
        o.pts[:] = np.arange(len(o.pts))
        o.live[:] = True
        o.bodies[:, 0, :2] = project(a.xy[:, 4], np.zeros(len(a.pts)), a.camera)
        o.bodies[:, 0, 2:4] = [36, .96]
        p = exposures(a).ball
        poses = np.repeat(a.camera, 5, axis=0)
        o.ball[:, 0, :2] = project(p, np.zeros(len(p)), poses)
        o.ball[:, 0, 2] = .95
        self.assertTrue(trace(a, o).support(4, 4))
        shot, = read(a, observations=o)
        self.assertTrue(shot.verified)
        self.assertGreaterEqual(shot.data["native_count"], 3)
        o.pts[22] += 1
        with self.assertRaisesRegex(ValueError, "timestamps"):
            read(a, observations=o)

    def test_keeper_stop_is_measured_twice_and_on_target(self):
        a = fixture("save")
        save, = read(a, goals=())
        self.assertEqual((save.start, save.end, save.reason, save.outcome, save.keeper,
                          save.save_at, save.save_end), (4, 8, "keeper_stop", "failure", 17, 8, 9))
        self.assertTrue(save.verified)
        self.assertAnonymous(read(a, goals=(), keeper=None))
        self.assertAnonymous(read(a, goals=(), keeper=lambda t, side: 17 if t == 8 else 16))
        a.source[9, 17] = ESTIMATE
        self.assertAnonymous(read(a, goals=()))
        a = fixture("save")
        a.xy[:, [4, 17, 22], 1] += 5.2
        self.assertAnonymous(read(a, goals=()))
        a = fixture("save")
        a.xy[8, 19] = [100, 34.3]
        self.assertAnonymous(read(a, goals=()))

    def test_keeper_parry_and_separate_rebound_finish(self):
        a = fixture("rebound")
        s = exposures(a, [(11, 7)])
        saved, second = read(a, trace=s, goals=(15,))
        self.assertEqual((saved.slot, saved.end, saved.reason, saved.keeper, saved.goal_at),
                         (4, 8, "keeper_parry", 17, None))
        self.assertTrue(saved.verified and second.verified)
        self.assertEqual((second.start, second.slot, second.reason, second.goal_at),
                         (11, 7, "score_change", 15))
        self.assertTrue(second.data["one_touch"] and second.data["rebound"])
        a.xy[7, 17] = a.xy[8, 17]
        self.assertAnonymous(read(a, goals=()))
        a = fixture("rebound")
        a.xy[:, [4, 17, 22], 0] += 3.8
        self.assertAnonymous(read(a, goals=()))

    def test_actual_exit_is_required_for_a_wide_attempt(self):
        a = fixture()
        a.xy[:, [4, 22], 1] += 5.2
        shot, = read(a, goals=())
        self.assertEqual((shot.verified, shot.reason), (True, "wide_of_goal"))
        a.xy[10:, 22, 0] = 104.7
        self.assertAnonymous(read(a, goals=()))
        self.assertAnonymous(read(a))

    def test_cuts_disputes_missing_foot_and_intervening_touch_break_credit(self):
        for value in (CUT, STOP, PHASE, RESTART):
            a = fixture()
            a.flags[7] |= value
            self.assertAnonymous(read(a))
        for t, j in ((4, 4), (6, 22), (10, 22)):
            a = fixture()
            a.disputes[t] = 1 << j
            self.assertAnonymous(read(a))
        for value in (BRIDGE, ESTIMATE, REFERENCE):
            a = fixture()
            a.source[4, 4] = value
            self.assertAnonymous(read(a))
        a = fixture()
        a.source[6:8, 22] = ESTIMATE
        self.assertAnonymous(read(a))
        a = fixture()
        a.xy[7, 8] = a.xy[7, 22]
        self.assertAnonymous(read(a))
        a = fixture()
        self.assertAnonymous(read(a, trace=exposures(a, [(6, 13)])))
        a.source[4, 14] = 0
        a.xy[5, 14] = a.xy[4, 22]
        self.assertAnonymous(read(a))

    def test_no_launch_in_air_or_goal_above_the_bar(self):
        for t in (4, 10):
            a = fixture()
            a.flags[t] |= AIR
            a.z[t] = 3.1
            self.assertAnonymous(read(a))
        a = fixture()
        a.flags[5:8] |= AIR
        a.z[5:8] = [1.1, 2., 1.]
        shot, = read(a)
        self.assertTrue(shot.verified and shot.data["air"])

    def test_direction_is_per_tick_and_timing_uses_the_actual_clock(self):
        a = fixture()
        a.xy[:] = [105, 68]-a.xy
        shot, = read(a, direction=-1)
        self.assertEqual((shot.slot, shot.data["origin"], shot.side), (4, [86., 34.], 0))
        self.assertAnonymous(read(a, direction=1))
        self.assertAnonymous(read(a, direction=0))
        self.assertAnonymous(detect(a, np.r_[-np.ones(7), np.ones(13)],
                                    finishes=[dict(at=10, side=0)]))
        a.pts[7:] += 8
        self.assertAnonymous(read(a, direction=-1))
        with self.assertRaisesRegex(ValueError, "directions"):
            detect(a, np.ones(4))

    def test_deflection_into_goal_and_onside_receiver_are_not_keeper_saves(self):
        a = fixture("save")
        a.xy[10:, 22] = [105.5, 34]
        self.assertAnonymous(read(a, goals=(10,)))
        a = fixture("save")
        a.xy[:, 8] = [102.2, 34.3]
        self.assertAnonymous(read(a, goals=()))
        a = fixture("save")
        a.xy[7, 17] = [93, 29]
        self.assertAnonymous(read(a, goals=()))

    def test_keeper_cannot_catch_a_cross_above_the_bar_or_a_competing_touch(self):
        a = fixture("save")
        a.flags[8] |= AIR
        a.z[8] = 3.2
        self.assertAnonymous(read(a, goals=()))
        a = fixture("save")
        a.xy[:5, 22] = [90, 50]
        a.xy[:, 4] = [90, 50]
        a.xy[5:9, 22] = [[92.5, 46], [95, 42], [97.5, 38], [100, 34]]
        self.assertAnonymous(read(a, goals=()))

    def test_shot_must_leave_the_foot_and_traverse_a_consistent_path(self):
        a = fixture()
        a.xy[:, 4] = a.xy[:, 22]
        self.assertAnonymous(read(a))
        a = fixture()
        a.xy[7, 22] = [93.1, 34]
        self.assertAnonymous(read(a))
        a = fixture()
        a.z[9:11] = [4.1, 2.2]
        a.flags[9:11] |= AIR
        self.assertAnonymous(read(a))

    def test_close_first_time_finish_requires_a_real_native_flight(self):
        a = fixture(first_time=True)
        a.xy[:5, [4, 22], 0] += 15.5
        a.xy[5:, 22] = [105.5, 34]
        s = exposures(a, [(4, 4)])
        shot, = read(a, trace=s, goals=(5,))
        self.assertTrue(shot.verified)
        self.assertEqual((shot.start, shot.end, shot.slot), (4, 5, 4))
        s.ball[23:26] = np.nan
        self.assertAnonymous(read(a, trace=s, goals=(5,)))

    def test_clamped_radar_edge_versus_an_observed_native_exit(self):
        a = fixture()
        a.xy[:, [4, 22], 1] += 5.2
        a.xy[10:, 22, 0] = 105.
        row, = read(a, goals=())
        self.assertAnonymous([row])
        self.assertEqual(row.data["line_evidence"], "edge_sample")
        self.assertTrue(contradicts([row], 4, 0, "wide_of_goal", 19))
        s = exposures(a)
        s.ball[47:55, 0] = 103.5+.4*np.arange(8)
        row, = read(a, goals=(), trace=s)
        self.assertTrue(row.verified)
        self.assertEqual(row.data["line_evidence"], "native_exit")
        self.assertFalse(contradicts([row], 4, 0, "wide_of_goal", 19))
        s.timestamps[52] = s.timestamps[51]
        self.assertAnonymous(read(a, goals=(), trace=s))

    def test_confirmed_approach_is_not_counted_as_a_measured_exit(self):
        a = fixture()
        a.xy[10:, 22, 0] = 104.7
        a.xy[9, 22, 0] = 102.
        goal, = read(a)
        self.assertTrue(goal.verified)
        self.assertEqual(goal.data["line_evidence"], "approach_only")
        self.assertAnonymous(read(a, goals=()))
        self.assertFalse(contradicts([], 4, 0, "score_change", 10))

    def test_explicit_vetoes_apply_to_the_same_attempt_only(self):
        a = fixture("save")
        a.xy[10:, 22] = [105.5, 34]
        rows = read(a, goals=(10,))
        self.assertTrue(contradicts(rows, 4, 0, "keeper_stop", 8))
        self.assertFalse(contradicts(rows, 4, 1, "keeper_stop", 8))
        self.assertFalse(contradicts(rows, 1, 0, "keeper_stop", 8))
        a = fixture()
        a.xy[7, 22] = [93.1, 34]
        self.assertTrue(contradicts(read(a), 4, 0, "score_change", 10))
        a = fixture()
        a.z[9:11] = [4.1, 2.2]
        a.flags[9:11] |= AIR
        self.assertTrue(contradicts(read(a), 4, 0, "score_change", 10))

