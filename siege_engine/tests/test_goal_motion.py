"""Source-clock controls for anonymous optical goal-area motion."""
from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting import goal_motion as motion
from siege_engine.scouting.archive_motion import ArchivePeaks
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    CAMERA_OK, CUT, LIVE, ORIGIN, PHASE, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def approach(sign=1, *, end=102., after=None, y=34., z=0., vx=26., vy=0., n=12,
             first=11, last=27, body=False, clock=None):
    """Known metric rays, goals, moving bodies and synchronized 6 Hz peaks."""
    obs = Observations.empty(1, n, [1, 30000], clock="presentation", origin_pts=0)
    obs.live[:] = True
    obs.pts[:] = np.arange(n*5)*1000 if clock is None else clock
    tr = Timeline.empty(1, obs.pts[2::5], [1, 30000], origin_pts=0, clock="presentation")
    tr.flags[:] = LIVE | CAMERA_OK
    tr.camera[:] = [92. if sign > 0 else 13., 34., .095, .38, .001225, .43]
    i = np.arange(n*5)
    dt = (obs.pts-obs.pts[last])/30000.
    x = end+np.minimum(dt, 0.)*vx+np.maximum(dt, 0.)*(after or 0.)
    xy = np.column_stack((x if sign > 0 else 105.-x, y+vy*dt))
    seen = (i >= first) & (i <= last+(9 if after is not None else 0))
    pose = np.repeat(tr.camera, 5, axis=0)
    obs.ball[seen, 1, :2] = project(xy[seen], np.full(seen.sum(), z), pose[seen])
    obs.ball[seen, 1, 2] = .94
    centres = seen[2::5]
    obs.radar[centres, 1, :2] = np.rint(xy[2::5][centres]/SCALE+ORIGIN)
    obs.radar[centres, 1, 4] = 241
    feet = np.array([[82., 26.], [84., 41.], [90., 29.], [93., 40.], [96., 25.]])
    if sign < 0:
        feet[:, 0] = 105.-feet[:, 0]
    obs.radar[:, 2:7, :2] = np.rint(feet/SCALE+ORIGIN)
    obs.radar[:, 2:7, 2] = 235
    obs.bodies[:, 2:7, :2] = project(feet, np.zeros(5), tr.camera[0])
    obs.bodies[:, 2:7, 2:4] = [32., .93]
    if body:
        foot = xy[last]
        obs.bodies[:, 1, :2] = project(foot, np.array(0.), tr.camera[0])
        obs.bodies[:, 1, 2:4] = [34., .92]
    return tr, obs


def archive(tr, obs):
    n = len(tr.flags)
    info = dict(tr.meta, clock="legacy_grid", timebase=[1, 6])
    timeline = replace(tr, pts=np.arange(n), meta=info)
    bank = ArchivePeaks.empty(1, "a"*64, (np.arange(5*n)-2)/30.)
    bank.ball[:] = obs.ball
    bank.radar[2::5] = obs.radar
    bank.bodies[:] = obs.bodies[0]
    return timeline, bank


class GoalMotionTests(unittest.TestCase):
    def one(self, tr, obs):
        results = motion.detect(tr, obs)
        self.assertEqual(len(results), 1, results)
        return results[0]

    def test_strict_line_passage_on_either_goal(self):
        for sign in (-1, 1):
            tr, obs = approach(sign, end=108.8)
            a = self.one(tr, obs)
            self.assertEqual((a.sign, a.kind, a.line_clear), (sign, "line_passage", True))
            self.assertTrue(a.registered)
            self.assertGreaterEqual(a.depth_samples, 2)
            self.assertEqual((a.end_tick, a.end_exposure), (5, 27))
            self.assertAlmostEqual(a.incoming[0], sign*26., places=3)
            self.assertLess(a.held_error, .001)
            self.assertEqual(a.samples, len(a.references))
            self.assertEqual(a.depth[-1].radar_slot, 1)

    def test_clamped_or_missing_footprints_do_not_prove_exit(self):
        tr, obs = approach(end=108.8)
        obs.radar[:, 1, 0] = np.minimum(obs.radar[:, 1, 0], 208)
        self.assertFalse(self.one(tr, obs).line_clear)
        obs.radar[...] = 0
        a = self.one(tr, obs)
        self.assertFalse(a.line_clear)
        self.assertEqual(a.depth_samples, 0)
        self.assertFalse(a.registered)

    def test_high_ball_bearing_alone_never_proves_crossing(self):
        tr, obs = approach(end=104.9, z=2.1)
        a = self.one(tr, obs)
        self.assertGreater(a.end_xy[0], 105.)
        self.assertFalse(a.line_clear)
        self.assertAlmostEqual(a.end_z, 2.1, delta=.25)

    def test_keeper_motion_is_only_anonymous_optical_evidence(self):
        for after, kind in [(-14., "reversal"), (0., "arrested")]:
            tr, obs = approach(after=after, body=True)
            a = self.one(tr, obs)
            self.assertEqual(a.kind, kind)
            self.assertEqual(a.end_exposure, 27)
            self.assertAlmostEqual(a.outgoing[0], after, places=3)
            self.assertGreaterEqual(len(a.after), 5)
            self.assertEqual(a.body_samples, 1)
            self.assertTrue(all(i > a.end_exposure for i, j in a.after))
            self.assertFalse(hasattr(a, "slot"))
            self.assertFalse(hasattr(a, "goal"))
            self.assertFalse(hasattr(a, "save"))

    def test_real_even_exposures_and_no_legacy_owner(self):
        tr, bank = archive(*approach(after=-14., body=True))
        bank.freeze()
        a = self.one(tr, bank)
        self.assertEqual(a.kind, "reversal")
        self.assertAlmostEqual(a.end_time, (a.end_exposure-2)/30.)
        self.assertGreater(a.body_samples, 0)
        self.assertLessEqual(a.body_samples, sum(i%2 == 0 for i, _ in a.references+a.after
                                                 if abs(i-a.end_exposure) <= 3))
        self.assertFalse(bank.ball.flags.writeable)

    def test_dead_boundary_and_ambiguous_clocks_split_short_approach(self):
        for barrier in (CUT, STOP, RESTART, PHASE, LIVE, CAMERA_OK):
            tr, obs = approach(first=19, end=101.)
            if barrier in (LIVE, CAMERA_OK):
                tr.flags[5] ^= barrier
            else:
                tr.flags[5] |= barrier
            self.assertEqual(motion.detect(tr, obs), (), barrier)
        tr, obs = approach(first=19, end=101.)
        obs.pts[23] = obs.pts[22]
        self.assertEqual(motion.detect(tr, obs), ())
        obs.pts[23] = np.iinfo(np.int64).min
        self.assertEqual(motion.detect(tr, obs), ())

    def test_slow_carry_lateral_cross_and_wide_path_rejected(self):
        for setting in (dict(vx=6.), dict(vx=8., vy=23.), dict(y=12.), dict(y=42.)):
            self.assertEqual(motion.detect(*approach(**setting)), (), setting)

    def test_overlay_following_a_pan_is_rejected(self):
        tr, obs = approach()
        obs.ball[:, 1, :2] = [560., 253.]
        tr.camera[:, 0] = np.arange(len(tr.flags))*4.2+76.
        self.assertEqual(motion.detect(tr, obs), ())

    def test_source_alignment_is_checked(self):
        tr, obs = approach()
        self.assertEqual(motion.detect(tr, None), ())
        with self.assertRaises(ValueError):
            motion.detect(tr, replace(obs, meta=dict(obs.meta, match_id=2)))
        with self.assertRaises(ValueError):
            motion.detect(tr, replace(obs, pts=obs.pts+1000))
        tr, bank = archive(tr, obs)
        with self.assertRaises(ValueError):
            motion.detect(tr, replace(bank, timestamps=bank.timestamps+.001))
        with self.assertRaises(ValueError):
            motion.detect(tr, replace(bank, revision=""))
        with self.assertRaises(ValueError):
            motion.detect(tr, replace(bank, bodies=bank.bodies[1:]))

    def test_footprint_quarantine_competition_and_pose_bias(self):
        tr, obs = approach(end=108.8)
        tr.meta["misregistered_hud"] = [[0, 10]]
        a = self.one(tr, obs)
        self.assertFalse(a.registered or a.line_clear or a.depth_samples)
        tr.meta.pop("misregistered_hud")
        obs.radar[:, 0] = [155, 75, 0, 0, 245]
        self.assertEqual(self.one(tr, obs).depth_samples, 0)
        obs.radar[:, 0] = 0
        obs.bodies[:, :, 0] += 150.
        a = self.one(tr, obs)
        self.assertFalse(a.registered or a.line_clear)

    def test_no_track_or_identity_dependency_and_exact_variable_clock(self):
        ticks = np.arange(60)*1000+120*(np.arange(60)%3)
        tr, obs = approach(clock=ticks)
        a = self.one(tr, obs)
        self.assertAlmostEqual(a.end_time, ticks[a.end_exposure]/30000.)
        self.assertAlmostEqual(a.incoming[0], 26., places=3)
        tr.xy[:] = [80., 17.]
        tr.source[:] = 1
        tr.disputes[:] = (1 << 23)-1
        self.assertEqual(a, self.one(tr, obs))
        self.assertTrue((tr.source == 1).all())

    def test_repeated_peak_cannot_outvote_measured_flight(self):
        tr, obs = approach()
        obs.ball[:, 0] = [537., 222., .999]
        obs.ball[21, 1, :] = 0.
        a = self.one(tr, obs)
        self.assertTrue(all(j == 1 and i != 21 for i, j in a.references))
        self.assertEqual(a.kind, "lost")

    def test_competing_trajectories_are_not_reconciled_by_detector_rank(self):
        tr, obs = approach()
        _, rival = approach(y=30.5)
        obs.radar[:] = 0
        obs.ball[:, 0] = rival.ball[:, 1]
        self.assertEqual(motion.detect(tr, obs), ())

    def test_ambiguous_return_with_a_continuing_path_is_not_a_catch(self):
        tr, obs = approach(after=-14.)
        _, onward = approach(after=7.)
        obs.ball[28:, 0] = onward.ball[28:, 1]
        a = self.one(tr, obs)
        self.assertNotIn(a.kind, ("reversal", "arrested"))
        self.assertEqual(a.after, ())

    def test_single_dropped_exposure_on_short_fast_approach(self):
        tr, obs = approach(first=21, last=27, end=102.)
        obs.ball[23] = 0.
        a = self.one(tr, obs)
        self.assertEqual(a.samples, 6)
        self.assertNotIn(23, dict(a.references))
        obs.ball[24] = 0.
        self.assertEqual(motion.detect(tr, obs), ())

    def test_raised_line_without_good_registration_cannot_be_a_measured_passage(self):
        tr, obs = approach(end=108.8)
        tr.camera[:, 0] += 6.
        result = motion.detect(tr, obs)
        self.assertFalse(any(c.line_clear for c in result))
