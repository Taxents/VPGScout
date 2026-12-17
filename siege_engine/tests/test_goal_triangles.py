"""Only sealed, independently anchored camera-exterior HUD triangles are usable."""
from copy import deepcopy
import unittest

import numpy as np

from siege_engine.tests.test_goal_overlay import GAP, SLOT, scene
from siege_engine.tracking import goal_markers, solver
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CUT, ESTIMATE, GOAL_MARKER, RADAR, REFERENCE, STOP,
)
from siege_engine.vision.goal_aperture import VERSION as OLD
from siege_engine.vision.triangle_probe import VERSION


def dark():
    track, obs = scene()
    obs.meta["keeper_marks"] = {"aperture": VERSION}
    obs.keeper_marks[:, 0, 2] = 3
    return track, obs


def measured_hold():
    x, o = dark()
    x.source[12:35, SLOT] = REFERENCE
    x.sigma[12:35, SLOT] = 255
    x.camera[11, 0] = 15.
    x.source[11, SLOT] = CAMERA
    o.bodies[11, 0, :2] = project(x.xy[11, SLOT], np.array(0.), x.camera[11])
    o.bodies[11, 0, 2:4] = [32., .94]
    o.radar[11:35, 0] = 0
    o.keeper_marks[21:24, 0, 0] += 1
    o.radar[[15, 22, 30], 0] = [22, 62, 0, 166, 0]
    return x, o


class TerminalTriangles(unittest.TestCase):
    def test_strictly_disputed_dark_rows_and_restorable_analysis_geometry(self):
        x, o = dark()
        o.seal_keeper_marks()
        before = deepcopy(x)
        raw = o.keeper_marks.copy()
        self.assertEqual(goal_markers.recover(x, o, None), 6)
        np.testing.assert_array_equal(raw, o.keeper_marks)
        self.assertTrue(x.terminal_players[GAP, SLOT].all())
        self.assertTrue(((x.disputes[GAP] >> SLOT) & 1).all())
        self.assertTrue((x.source[GAP, SLOT] == RADAR).all())
        self.assertEqual(x.repairs, [[SLOT, 16, 22, -1, -1, GOAL_MARKER]])
        after = x.analysis_view()
        for name in ("source", "sigma", "flags", "xy", "pts", "disputes", "camera"):
            np.testing.assert_array_equal(getattr(before, name), getattr(after, name))
        self.assertEqual(goal_markers.recover(x, o, None), 0)

    def test_old_version_cannot_authorize_a_new_shape(self):
        x, o = dark()
        o.meta["keeper_marks"] = {"aperture": OLD}
        self.assertEqual(goal_markers.recover(x, o, None), 0)
        x, o = dark()
        o.seal_keeper_marks()
        o.meta["keeper_marks"]["aperture"] = OLD
        with self.assertRaises(ValueError):
            solver.solve(o)

    def test_extended_payload_scoring_and_column_limits(self):
        for bad in ([20, 64, 3, 224, 0], [20, 64, 3, 227, 20], [53, 64, 1, 252, 1],
                    [48, 64, 4, 250, 1], [20, 64, 2, 252, 1]):
            with self.subTest(bad=bad):
                _, o = dark()
                o.keeper_marks[15, 0] = bad
                with self.assertRaises(ValueError):
                    o.seal_keeper_marks()

    def test_existing_rows_preserved_including_their_neighbour_constraints(self):
        x, o = scene()
        prior = deepcopy(x)
        self.assertEqual(goal_markers.recover(prior, o, None), 6)
        o.meta["keeper_marks"] = {"aperture": VERSION}
        o.keeper_marks[28:, 0, 2] = 3
        o.seal_keeper_marks()
        self.assertEqual(goal_markers.recover(x, o, None), 6)
        self.assertEqual(x.repairs, prior.repairs)
        np.testing.assert_array_equal(x.xy, prior.xy)
        np.testing.assert_array_equal(x.disputes, prior.disputes)

    def test_holes_are_not_inferred_during_a_measured_camera_to_radar_hold(self):
        x, o = measured_hold()
        before = deepcopy(x)
        o.keeper_marks[25, 0] = 0
        o.seal_keeper_marks()
        self.assertGreater(goal_markers.recover(x, o, None), 0)
        self.assertTrue(x.terminal_players[18, SLOT])
        self.assertTrue(x.terminal_players[28, SLOT])
        self.assertFalse(x.terminal_players[24:27, SLOT].any())
        self.assertTrue((x.source[24:27, SLOT] == REFERENCE).all())
        np.testing.assert_array_equal(x.analysis_view().xy, before.xy)
        self.assertEqual(x.summary()["player_jumps"], 0)

    def test_held_silhouette_rejects_competing_measurements_and_unverified_anchors(self):
        for fault in ("weak foot", "missing foot", "second foot", "broken pose", "weak return",
                      "near ball", "other occupant", "insufficient dots", "fixed shape",
                      "wrong time", "cut", "stop", "far return", "camera dispute"):
            with self.subTest(fault=fault):
                x, o = measured_hold()
                if fault == "weak foot":
                    o.bodies[11, 0, 3] = .45
                elif fault == "missing foot":
                    o.bodies[11] = 0
                elif fault == "second foot":
                    o.bodies[11, 1] = o.bodies[11, 0]
                elif fault == "broken pose":
                    x.flags[11] &= np.uint8(255-CAMERA_OK)
                elif fault == "weak return":
                    o.radar[35, 0, 3] = 120
                elif fault == "near ball":
                    o.radar[27, 1] = [22, 62, 0, 0, 90]
                elif fault == "other occupant":
                    x.xy[26, 9] = x.xy[11, SLOT]
                elif fault == "insufficient dots":
                    o.radar[30, 0] = 0
                elif fault == "fixed shape":
                    o.keeper_marks[:, 0, 0] = 22
                elif fault == "wrong time":
                    o.pts[5*25+2] += 1
                elif fault == "cut":
                    x.flags[25] |= CUT
                elif fault == "stop":
                    x.flags[25] |= STOP
                elif fault == "far return":
                    x.xy[35, SLOT, 0] += 4.
                else:
                    # Do not let a real earlier radar flank supply the
                    # separate, two-primary route in this camera test.
                    x.source[:11, SLOT] = ESTIMATE
                    x.disputes[11] |= (1 << SLOT)
                goal_markers.recover(x, o, None)
                self.assertFalse(x.terminal_players[18, SLOT])
