"""Display-only goal-end repairs must never qualify a report or create an actor."""
from collections import Counter
from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting.attribution import Attribution, Cue, directions, keeper_cues, tracklets
from siege_engine.scouting.recognition import _measured, bind, gate
from siege_engine.tests.test_recognition import observation, source
from siege_engine.tracking.timeline import CAMERA, ESTIMATE, GOAL_MARKER, RADAR


def mark(track, slot, a, b, point):
    track.xy[a:b, slot] = point
    track.source[a:b, slot] = RADAR
    track.disputes[a:b] |= 1 << slot
    track.repairs.append((slot, a, b, -1, -1, GOAL_MARKER))
    track.validate()


def ordinary(track):
    # Same disputed cells, without replay-only provenance. Older timelines
    # still count ordinary uncertain positions for anonymous occupancy.
    return replace(track, repairs=[])


class TerminalIdentityTests(unittest.TestCase):
    def test_sixth_vote_cannot_create_a_direction(self):
        track, _ = source(20)
        for j, x in enumerate((30, 35, 40, 45, 50, 0, 0, 0, 0, 0, 0, 55, 60, 65, 75, 85, 100)):
            if x:
                track.xy[:, j] = (x, 30)
                track.source[:, j] = CAMERA
        mark(track, 5, 6, 11, (4, 33))
        self.assertTrue((directions(ordinary(track)) == 1).all())
        self.assertFalse(directions(track).any())
        self.assertFalse(Attribution(track, {}).direction.any())
        self.assertTrue(track.direct[6:11, 5].all())

    def test_ninth_occupant_cannot_identify_a_keeper(self):
        track, _ = source(10)
        track.xy[:, 0, 0] = np.linspace(3.9, 4.5, 10)
        for j in range(1, 8):
            track.xy[:, j] = (20 + 4*j, 30)
            track.source[:, j] = CAMERA
        mark(track, 8, 1, 9, (11, 29))
        roster = {u: dict(side=0, role="GK" if u == 100 else "ST") for u in range(100, 111)}
        signed = np.ones(10, dtype=np.int8)
        self.assertEqual(len(list(keeper_cues(ordinary(track), signed, roster))), 8)
        self.assertFalse(list(keeper_cues(track, signed, roster)))
        track.source[:, 9] = CAMERA
        track.xy[:, 9] = (39, 38)
        self.assertEqual(len(list(keeper_cues(track, signed, roster))), 10)

    def test_replay_cell_cannot_bind_or_veto_a_real_body(self):
        track, obs = source(10)
        obs.reads = [observation(t) for t in (3, 5)]
        mark(track, 1, 3, 6, (52.54, 34))
        ctx = dict(teams=[4, 5], roster=[(100, None, 4)], score=(0, 0))
        def hits(tr):
            return list(_measured(tr, obs, {100: 0}, tracklets(tr), Counter()))
        self.assertFalse(hits(ordinary(track)))
        self.assertEqual([c.slot for c, _, _ in hits(track)], [0, 0])
        self.assertEqual(bind(track, obs, ctx), bind(track.analysis_view(), obs, ctx))
        attempted = [Cue(1, 100, t, "handle") for t in (3, 5)]
        ids = Attribution(track, {100: dict(side=0, role="ST")}, attempted)
        self.assertFalse(ids.credits)
        self.assertTrue((ids.index[3:6, 1] < 0).all())
        self.assertFalse(ids.direct[3:6, 1].any())
        self.assertTrue(track.direct[3:6, 1].all())

    @staticmethod
    def fixture():
        tr, _ = source(3600)
        tr.xy[:, :] = (5, 33)
        tr.source[:, :] = CAMERA
        return tr

    @staticmethod
    def issues(tr):
        board = dict(qualified=True, observed_score="0-0", anchors=list(enumerate(range(0, 5401, 60))))
        return gate(tr, dict(score=(0, 0)), 0, dict(board=board))

    def test_replay_cannot_complete_eighty_percent_simultaneous_support(self):
        tr = self.fixture()
        tr.source[:1440, 5] = 0
        mark(tr, 5, 1440, 1441, (5, 33))
        self.assertEqual(self.issues(ordinary(tr)), [])
        self.assertEqual(self.issues(tr), ["Insufficient simultaneous support"])

    def test_replay_cannot_complete_seventy_percent_direct_coverage(self):
        tr = self.fixture()
        tr.source[:, 11:22] = ESTIMATE
        tr.source[:1, 10] = ESTIMATE
        tr.source[0, 11] = CAMERA
        mark(tr, 11, 0, 1, (5, 33))
        self.assertEqual(self.issues(ordinary(tr)), [])
        self.assertEqual(self.issues(tr), ["Too few direct measurements"])

    def test_full_replay_player_and_ball_jumps_still_veto(self):
        tr = self.fixture()
        mark(tr, 0, 40, 41, (9, 33))
        self.assertEqual(self.issues(tr.analysis_view()), [])
        self.assertEqual(self.issues(tr), ["Motion discontinuity"])
        tr.xy[40, 0] = (5, 33)
        tr.xy[300, 22] = (14, 33)
        self.assertEqual(self.issues(tr), ["Motion discontinuity"])
