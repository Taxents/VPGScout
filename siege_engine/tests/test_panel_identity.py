"""Only unobscured camera labels can name a corresponding radar observation."""
from collections import Counter
import copy
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.scouting.attribution import tracklets
from siege_engine.scouting.recognition import _measured, bind
from siege_engine.tests.test_recognition import source
from siege_engine.tracking.ball import ground
from siege_engine.tracking.occlusions import screened
from siege_engine.tracking.timeline import RADAR
from siege_engine.vision.panels import VERSION


BOX = (680, 48, 936, 196)
CLUBS = dict(teams=["A", "B"], roster=[(100, "One", "A"), (101, "Two", "A"), (102, "Three", "B")])


def setup(n=64, *, foot=240, height=30):
    tr, obs = source(n)
    tr.source[:, 0] = RADAR
    obs.motion = np.zeros((n, 4), np.float32)
    obs.pts[:] = np.arange(5*n)
    obs.bodies[:, 0, :4] = (800, foot, height, .97)
    obs.markers[:, 0, :2] = (800, foot-height-12)
    tr.camera[:, :2] += tr.xy[:, 0]-ground(obs.bodies[:, 0, :2], tr.pose())
    np.testing.assert_allclose(ground(obs.bodies[:, 0, :2], tr.pose()), tr.xy[:, 0], atol=.01)
    return tr, obs


def label(tick, *, y=188, uid=100, **other):
    return dict(tick=tick, x=800, y=y, q=.98, kind="handle", uid=uid, votes=3, **other)


def obstruct(obs, ticks):
    obs.image_panels = np.zeros((len(obs.live), 4), np.uint16)
    obs.image_panels[ticks] = BOX
    obs.meta["image_panels"] = dict(reader=VERSION)
    obs.seal_image_panels()


def measured(tr, obs, *, paired=False):
    rejected = Counter()
    seen = list(_measured(tr, obs, {100: 0}, tracklets(tr), rejected, paired=paired))
    return [(c.tick, c.uid) for c, _, _ in seen], rejected


class PanelIdentityTests(unittest.TestCase):
    def test_graphic_text_above_a_real_player_cannot_name_an_independent_radar_point(self):
        tr, obs = setup()
        obs.reads = [label(5), label(6), label(7, paired=True)]
        obs.meta["status"] = [dict(tick=6, uid=100, side=0, number=12, q=.97)]
        self.assertEqual(measured(tr, obs)[0], [(5, 100), (6, 100)])
        self.assertEqual(measured(tr, obs, paired=True)[0], [(7, 100)])
        obstruct(obs, [6, 7])
        raw = copy.deepcopy(obs)
        self.assertEqual(measured(tr, obs), ([(5, 100)], Counter(image_panel=1)))
        self.assertEqual(measured(tr, obs, paired=True), ([], Counter(image_panel=1)))
        result = screened(obs)
        # Both genuine camera feet and the game status panel remain available.
        np.testing.assert_array_equal(result.bodies, raw.bodies)
        np.testing.assert_array_equal(result.radar, raw.radar)
        self.assertEqual(result.meta["status"], raw.meta["status"])
        self.assertEqual(obs.reads, raw.reads)
        self.assertEqual(obs.meta, raw.meta)

    def test_hidden_body_cannot_project_an_uncovered_hit_onto_a_radar_only_player(self):
        tr, obs = setup(foot=84, height=24)
        obs.reads = [label(3, y=41), label(4, y=41)]
        self.assertEqual(len(measured(tr, obs)[0]), 2)
        obstruct(obs, [4])
        result = screened(obs)
        self.assertFalse(result.bodies[4, 0].any())
        self.assertTrue(tr.direct[4, 0] and obs.radar[4, 0, 2] > 200)
        self.assertEqual(measured(tr, obs)[0], [(3, 100)])
        self.assertEqual(measured(tr, result)[0], [(3, 100)])
        self.assertTrue(obs.bodies[4, 0, 3] > .90)
        obs._check_image_panels()

    def test_separate_verified_accounts_cannot_vote_for_a_hidden_stream_label(self):
        tr, obs = setup()
        tr.source[:, [1, 11]] = RADAR
        tr.xy[:, 1] = (41., 34.)
        tr.xy[:, 11] = (63., 34.)
        for t, j, uid in ((2, 0, 100), (8, 1, 101), (12, 11, 102)):
            tr.camera[t:t+2, :2] += tr.xy[t, j]-tr.xy[t, 0]
            obs.reads.extend([label(t, uid=uid), label(t+1, uid=uid)])
        self.assertEqual(bind(tr, obs, CLUBS)[0], 0)
        obstruct(obs, [12, 13])
        orientation, cues, audit = bind(tr, obs, CLUBS)
        self.assertIsNone(orientation)
        self.assertFalse(cues)
        self.assertEqual(audit["votes"], [2, 0])
        self.assertEqual(audit["rejected"]["image_panel"], 2)

    def test_visibility_is_applied_before_controller_calibration_and_extension(self):
        tr, obs = setup(1800, foot=225)
        obs.reads = [label(t, y=173) for t in (100, 400, 700, 1000, 1300, 1600)]
        def credited():
            # Supply an independently established side to isolate the pointer check.
            with patch("siege_engine.scouting.recognition._orientation",
                       return_value=(0, [], dict(votes=[4, 0]))):
                return {c.tick for c in bind(tr, obs, CLUBS)[1]}
        self.assertTrue({108, 109, 110} <= credited())
        obstruct(obs, [109])
        result = screened(obs)
        self.assertFalse(result.markers[109, 0].any())
        self.assertTrue(result.bodies[109, 0, 3] > .90)
        self.assertNotIn(109, credited())
        self.assertIn(108, credited())
        self.assertGreater(obs.markers[109, 0, 3], .8)
        obs._check_image_panels()

    def test_stale_geometry_is_rejected_before_it_can_vote(self):
        tr, obs = setup()
        obs.reads = [label(6)]
        obstruct(obs, [6])
        obs.image_panels[6] = 0
        with self.assertRaises(ValueError):
            measured(tr, obs)
        with self.assertRaises(ValueError):
            bind(tr, obs, CLUBS)
