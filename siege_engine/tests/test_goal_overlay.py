"""Only timestamped, uncontested goal-end measurements can add a position."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.media.halves import _flip
from siege_engine.tracking import kits, pitch, revision, solver
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CUT, ESTIMATE, GOAL_MARKER, ORIGIN, PHASE, RADAR, REFERENCE,
    RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.goal_aperture import VERSION
from siege_engine.tracking import goal_markers


GAP = slice(16, 22)
SLOT = 14


def scene(*, paired=True):
    n = 48
    x, o = fixture(n)
    o.pts[:] = np.arange(5*n)
    x.pts[:] = o.pts[2::5]
    x.meta["timebase"] = [1, 30]
    x.camera[:] = [52.5, 34., .084, .62, .0012, .43]
    x.flags |= CAMERA_OK
    x.source[:, :22] = CAMERA
    x.sigma[:, :22] = 7
    for j in range(22):
        x.xy[:, j] = [30.+3*(j % 11), 9.+30*(j//11)]
    x.source[:, 22] = REFERENCE
    x.xy[:, 22] = [45., 23.]
    x.sigma[:, 22] = 255
    x.source[:, SLOT] = RADAR
    x.xy[:, SLOT] = ([22, 62]-ORIGIN)*SCALE
    x.source[GAP, SLOT] = REFERENCE
    x.xy[GAP, SLOT] = x.xy[15, SLOT]
    x.sigma[GAP, SLOT] = 255
    o.radar[:, 0] = [22, 62, 0, 205, 0]
    o.radar[GAP, 0, 3] = 91 if paired else 0
    o.keeper_marks = np.zeros((n, 2, 5), np.uint8)
    o.keeper_marks[:, 0] = [22, 62, 4, 254, 0]
    o.glyphs = np.zeros((n, 16, 4), np.uint8)
    o.meta["keeper_marks"] = {"aperture": VERSION}
    return x, o


class TerminalGoalMarkers(unittest.TestCase):
    def test_only_exact_witnesses_fill_their_own_reference(self):
        for paired in (True, False):
            with self.subTest(paired=paired):
                x, o = scene(paired=paired)
                prior = deepcopy(x)
                o.seal_keeper_marks()
                source = o.keeper_marks.copy()
                self.assertEqual(goal_markers.recover(x, o, None), 6)
                more = x.direct & ~prior.direct
                self.assertTrue(more[GAP, SLOT].all())
                self.assertEqual(more.sum(), 6)
                self.assertTrue(((x.disputes[GAP] >> SLOT) & 1).all())
                self.assertTrue((x.sigma[GAP, SLOT] >= 15).all())
                np.testing.assert_array_equal(o.keeper_marks, source)
                np.testing.assert_array_equal(x.xy[~more], prior.xy[~more])
                np.testing.assert_array_equal(x.source[~more], prior.source[~more])
                np.testing.assert_array_equal(x.sigma[~more], prior.sigma[~more])
                np.testing.assert_array_equal(x.flags, prior.flags)
                np.testing.assert_array_equal(x.camera, prior.camera)
                self.assertEqual(x.repairs, [[SLOT, 16, 22, -1, -1, GOAL_MARKER]])
                hidden = x.analysis_view()
                np.testing.assert_array_equal(hidden.source, prior.source)
                np.testing.assert_array_equal(hidden.xy, prior.xy)
                np.testing.assert_array_equal(hidden.disputes, prior.disputes)
                np.testing.assert_array_equal(hidden.sigma, prior.sigma)
                np.testing.assert_array_equal(x.terminal_players, more[:, :22])
                np.testing.assert_array_equal(x.identity_supported, prior.supported)
                self.assertEqual(hidden.repairs, prior.repairs)
                self.assertIs(hidden.analysis_view(), hidden)
                self.assertEqual(x.meta, prior.meta)
                self.assertEqual(goal_markers.recover(x, o, None), 0)
                self.assertEqual(x.summary()["player_jumps"], 0)

    def test_missing_image_is_never_filled_from_a_measured_neighbour(self):
        x, o = scene()
        o.keeper_marks[18:20] = 0
        self.assertEqual(goal_markers.recover(x, o, None), 2)
        self.assertTrue((x.source[17:21, SLOT] == REFERENCE).all())
        self.assertTrue((x.source[[16, 21], SLOT] == RADAR).all())

    def test_unversioned_old_payload_and_forged_binding_fail_closed(self):
        x, o = scene()
        o.meta.pop("keeper_marks")
        self.assertEqual(goal_markers.recover(x, o, None), 0)
        x, o = scene()
        o.seal_keeper_marks()
        o.keeper_marks[19, 0, 0] += 1
        with self.assertRaises(ValueError):
            solver.solve(o)

    def test_official_withholding_and_existing_feet_cannot_be_overwritten(self):
        for reason in ("estimated", "own", "opponent", "other vacancy", "official", "withheld"):
            with self.subTest(reason=reason):
                x, o = scene()
                appearance = kits.Appearance(o)
                if reason == "estimated":
                    x.source[GAP, SLOT] = ESTIMATE
                elif reason == "own":
                    x.xy[GAP, 16] = [11., 33.]
                elif reason == "opponent":
                    x.xy[GAP, 5] = x.xy[15, SLOT]
                elif reason == "other vacancy":
                    x.source[GAP, 5] = REFERENCE
                elif reason == "official":
                    ticks = np.arange(16, 22)
                    locations = np.repeat(x.xy[15:16, SLOT], 6, axis=0)
                    appearance.objections = (ticks, locations, np.zeros(6))
                else:
                    appearance.withheld = np.ones_like(x.source[:, :22], bool)
                self.assertEqual(goal_markers.recover(x, o, appearance), 0)

    def test_centre_camera_and_independent_rival_or_ball_veto(self):
        for reason in ("camera", "unreliable", "no pose", "rival", "ball", "contact",
                       "strong fork", "weak fork", "weak offset", "second marker", "opposite shape", "penalty spot"):
            with self.subTest(reason=reason):
                x, o = scene()
                if reason == "camera":
                    x.camera[GAP, 0] = 9.
                elif reason == "unreliable":
                    x.camera[GAP, 3] = 1.65
                elif reason == "no pose":
                    x.flags[GAP] &= np.uint8(255-CAMERA_OK)
                elif reason == "rival":
                    o.radar[GAP, 1] = [22, 62, 128, 0, 0]
                elif reason == "ball":
                    o.radar[GAP, 1] = [22, 62, 0, 0, 95]
                elif reason == "contact":
                    x.source[GAP, 22] = ESTIMATE
                    x.xy[GAP, 22] = x.xy[15, SLOT]
                elif reason == "strong fork":
                    o.radar[GAP, 1] = [26, 62, 0, 180, 0]
                elif reason == "weak fork":
                    o.radar[GAP, 1] = [21, 62, 0, 88, 0]
                elif reason == "weak offset":
                    o.radar[GAP, 0] = [22, 60, 0, 72, 0]
                elif reason == "second marker":
                    o.glyphs[GAP, 1] = [25, 62, 1, 160]
                elif reason == "opposite shape":
                    o.keeper_marks[:, 0, 2] = 1
                else:
                    o.keeper_marks[:, 0, :2] = [34, 64]
                    o.radar[:, 0, :2] = [34, 64]
                self.assertEqual(goal_markers.recover(x, o, None), 0)

    def test_holdout_requires_true_two_sided_undisputed_motion(self):
        for reason in ("bad return", "one flank", "no independent centres", "old estimates",
                       "slot dispute", "wrong clock", "live", "quarantine", "formation"):
            with self.subTest(reason=reason):
                x, o = scene(paired=False)
                if reason == "bad return":
                    x.xy[22, SLOT] = [50., 28.]
                elif reason == "one flank":
                    x.disputes[:16] |= 1 << SLOT
                elif reason == "no independent centres":
                    o.radar[:] = 0
                elif reason == "old estimates":
                    x.source[22:, SLOT] = ESTIMATE
                elif reason == "slot dispute":
                    x.disputes[GAP] |= 1 << SLOT
                elif reason == "wrong clock":
                    o.pts[2::5][GAP] += 1
                elif reason == "live":
                    o.live[GAP] = False
                elif reason == "quarantine":
                    x.meta["misregistered_hud"] = [[16, 22]]
                else:
                    x.meta["formation_resets"] = [[16, 19, 22]]
                self.assertEqual(goal_markers.recover(x, o, None), 0)

    def test_no_bridge_and_no_camera_or_scale_drift(self):
        for state in (CUT, STOP, PHASE, RESTART):
            with self.subTest(state=state):
                x, o = scene(paired=False)
                x.flags[19] |= state
                self.assertEqual(goal_markers.recover(x, o, None), 0)
        x, o = scene()
        x.meta["pitch_metric"] = [[0, 48, .98, .97, .5, 1., .98, .97, .5, 1., 8, 8]]
        x.xy[:] = x.xy*[.98, .97]+[.5, 1.]
        x.camera[:, :2] = x.camera[:, :2]*[.98, .97]+[.5, 1.]
        x.camera[:, 2] *= .98
        x.camera[:, 5] *= .98/.97
        prior = deepcopy(x)
        self.assertEqual(goal_markers.recover(x, o, None), 6)
        np.testing.assert_array_equal(x.camera, prior.camera)
        np.testing.assert_allclose(x.xy[GAP, SLOT], pitch.radar_xy(x, o.radar[GAP, 0],
                                   ticks=np.arange(16, 22)), atol=.001)


    def test_strong_rings_on_separate_paths_are_not_dense_evidence(self):
        x, o = scene(paired=False)
        o.keeper_marks[18:20, 0, 0] = 38
        self.assertEqual(goal_markers.recover(x, o, None), 0)

    def test_icon_shoulder_cannot_create_a_reversing_excursion(self):
        x, o = scene()
        # A weak second response on the other edge of the player icon
        # aligns with the shape, but lies away from both real endpoints.
        x.xy[:, SLOT] = ([18, 62]-ORIGIN)*SCALE
        o.radar[:16, 0, 0] = 18
        o.radar[22:, 0, 0] = 18
        o.radar[GAP, 0, 3] = 125
        self.assertEqual(goal_markers.recover(x, o, None), 0)

    def test_provenance_round_trip_half_flip_and_prior_disputes(self):
        x, o = scene()
        x.disputes[19] = 1 << 8
        x.repairs = [[8, 24, 25, 23, 25, 4]]
        self.assertEqual(goal_markers.recover(x, o, None), 6)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"record.npz"
            stored = Timeline.load(path, x.save(path))
            self.assertEqual(stored.repairs, x.repairs)
            np.testing.assert_array_equal(stored.terminal_players, x.terminal_players)
            self.assertEqual(stored.analysis_view().disputes[19], 1 << 8)
            self.assertEqual(stored.analysis_view().repairs, x.repairs[:1])
            _flip(stored)
            np.testing.assert_array_equal(stored.terminal_players[:, SLOT-11], x.terminal_players[:, SLOT])
            self.assertEqual(stored.analysis_view().disputes[19], 1 << 19)
            stored.validate()

    def test_only_the_changed_middle_can_replace_late_measurements(self):
        original, o = scene()
        candidate = deepcopy(original)
        self.assertEqual(goal_markers.recover(candidate, o, None), 6)
        published = deepcopy(candidate)
        revision.splice(candidate, original, 18, 20)
        self.assertEqual(candidate.repairs, [[SLOT, 18, 20, -1, -1, GOAL_MARKER]])
        self.assertEqual(candidate.terminal_players.sum(), 2)
        np.testing.assert_array_equal(candidate.analysis_view().source, original.source)
        replacement = deepcopy(original)
        revision.splice(replacement, published, 18, 20)
        self.assertEqual(replacement.terminal_players.sum(), 4)
        self.assertFalse(replacement.terminal_players[18:20].any())
        np.testing.assert_array_equal(replacement.analysis_view().xy, original.xy)
        np.testing.assert_array_equal(replacement.identity_supported, original.supported)
        np.testing.assert_array_equal(published.terminal_players[GAP, SLOT], np.ones(6, bool))

    def test_invalid_or_misplaced_provenance_fails_closed(self):
        for reason in ("undisputed", "camera", "duplicate", "ball", "bounds", "anchor"):
            with self.subTest(reason=reason):
                x, o = scene()
                self.assertEqual(goal_markers.recover(x, o, None), 6)
                if reason == "undisputed":
                    x.disputes[18] = 0
                elif reason == "camera":
                    x.source[18, SLOT] = CAMERA
                elif reason == "duplicate":
                    x.repairs.append(x.repairs[0].copy())
                elif reason == "ball":
                    x.repairs[0][0] = 22
                elif reason == "bounds":
                    x.repairs[0][1] = -1
                else:
                    x.repairs[0][3] = 1
                with self.assertRaises(ValueError):
                    x.validate()
