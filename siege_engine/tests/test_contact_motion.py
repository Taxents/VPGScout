"""Source-clock controls for measured releases, receptions and deflections."""
from dataclasses import replace
import json
import unittest

import numpy as np

from siege_engine.scouting import contact, contact_motion, goal_motion
from siege_engine.scouting.archive_motion import ArchivePeaks
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP, Timeline,
)
from siege_engine.vision.observations import Observations


def _scene(kind="release", *, legacy=False, shift=0, depth=True, variable=False):
    """The visible camera observations are independent of the stored track."""
    n = 21
    size = 5*n
    centre = 5*8+2+shift
    exposure = np.arange(size)
    if legacy:
        clock = (exposure-2)/30.
        track = Timeline.empty(17, np.arange(n), [1, 6], clock="legacy_grid")
        source = ArchivePeaks.empty(17, "e"*64, clock)
    else:
        source = Observations.empty(17, n, [1, 30000], clock="presentation", origin_pts=0)
        source.live[:] = True
        source.pts[:] = exposure*1000
        if variable:
            source.pts[:] += np.rint(105*np.sin(exposure*.7)).astype(np.int64)
        clock = source.pts/30000.
        track = Timeline.empty(17, source.pts[2::5], [1, 30000], clock="presentation", origin_pts=0)
    track.camera[:] = [52.5, 35., .095, .48, .001225, .43]
    track.flags[:] = LIVE | CAMERA_OK
    a, b = {
        "release": ([3., 1.], [19., 2.]),
        "turn": ([15., 4.], [-3., 16.]),
        "reception": ([17., 2.], [2., 1.]),
        "aerial": ([16., 3.], [-12., 5.]),
        "cross": ([16., 3.], [16., 3.]),
        "stationary": ([0., 0.], [0., 0.]),
    }[kind]
    u = clock-clock[centre]
    point = np.array([52., 34.])
    location = point+np.where((u <= 0.)[:, None], a, b)*u[:, None]
    z = np.full(size, 1.92 if kind == "aerial" else 0.)
    actor = np.repeat(point[None, :], size, axis=0)
    if kind == "release":
        actor += u[:, None]*a
    if kind == "reception":
        actor += u[:, None]*b
    pose = np.repeat(track.camera, 5, axis=0)
    source.ball[:, 3, :2] = project(location, z, pose)
    source.ball[:, 3, 2] = .98
    near = abs(exposure-centre) <= 8
    source.ball[~near] = 0.
    # Independent registration references. The active foot is absent
    # from the HUD player set underneath the separately observed ball.
    extras = np.array([[42., 28.], [42., 42.], [62., 28.], [62., 42.], [57., 41.]])
    positions = np.zeros((size, 6, 2))
    positions[:, 0] = actor
    positions[:, 1:] = extras
    for index, frame in enumerate(range(0 if legacy else 2, size, 2 if legacy else 5)):
        feet = project(positions[frame], np.zeros(6), pose[frame])
        heads = project(positions[frame], np.full(6, 1.85), pose[frame])
        source.bodies[index, :6, :2] = feet
        source.bodies[index, :6, 2] = feet[:, 1]-heads[:, 1]
        source.bodies[index, :6, 3] = .96
    source.radar[:, 2:7, :2] = np.rint(extras/SCALE+ORIGIN)
    source.radar[:, 2:7, 2] = 245
    if depth:
        points = location if legacy else location[2::5]
        source.radar[:, 10, :2] = np.rint(points/SCALE+ORIGIN)
        source.radar[:, 10, 4] = 248
    track.xy[:, 22] = location[2::5]
    track.source[:, 22] = RADAR
    track.xy[:, 6] = actor[2::5]
    track.source[:, 6] = CAMERA
    if kind == "aerial":
        track.z[:] = z[2::5]
        track.flags[:] |= AIR
    return track, source, centre


def _extra_scene(shift=2, *, paired=False):
    """An independent 15 Hz camera with known continuous ground motion."""
    track, source, q = _scene("release", shift=shift, variable=True, depth=False)
    grid = np.arange(len(source.ball))
    phase = grid.copy()
    if paired:
        first = 3
        phase[5*first:] -= 5*first
        source.meta["segments"] = [dict(tick=0, count=first),
                                   dict(tick=first, count=len(track.pts)-first)]
        source.cut[first] = True
        track.flags[first] |= CUT
    use = (phase%2 == 0) & (grid%5 != 2) & (source.ball[:, :, 2].max(1) > 0)
    sec = (source.pts[use]-source.pts[q])/30000.
    foot = [52., 34.]+sec[:, None]*[3., 1.]
    pose = np.repeat(track.camera, 5, axis=0)[use]
    pixels = project(foot, np.zeros(len(foot)), pose)
    heads = project(foot, np.full(len(foot), 1.85), pose)
    source.contact_feet = np.zeros((len(grid), 8, 4), np.float32)
    source.contact_feet[use, 4, :2] = pixels
    source.contact_feet[use, 4, 2] = pixels[:, 1]-heads[:, 1]
    source.contact_feet[use, 4, 3] = .94
    source._check_feet()
    return track, source, q


def _legacy_trace(source):
    return contact.Trace(np.full(len(source.ball), -1, np.int16),
                         np.full((len(source.ball), 2), np.nan, np.float32),
                         source.timestamps, cadence=2, peaks=source)


class ContactMotionTests(unittest.TestCase):
    def test_exact_view_reuses_only_an_unchanged_contact_scan(self):
        from unittest.mock import patch

        t, s, q = _extra_scene()
        view = goal_motion._view(t, s)
        trace = contact.trace(t, s, view=view)
        first = trace.readings
        with patch.object(contact, "measured_feet", side_effect=AssertionError("rescan")):
            pivots = contact_motion.detect(t, s, view=view, trace=trace)
            intervals = contact_motion.transitions(t, s, trace, view=view, pivots=pivots)
            self.assertTrue(intervals)
            self.assertIs(trace.readings, first)
        self.assertFalse(trace.measured.flags.writeable)
        self.assertFalse(trace.readings.verified.flags.writeable)
        changed = goal_motion._view(t, s)
        self.assertEqual(intervals, contact_motion.transitions(t, s, trace, view=changed, pivots=pivots))
        self.assertIsNot(trace.readings, first)
        for array, key in ((s.contact_feet, (q, 4, 3)), (s.ball, (q, 3, 0)),
                           (t.xy, (8, 6, 0)), (t.disputes, 8), (changed.floor, (q, 3, 1))):
            before = array[key]
            array[key] = before+1
            with self.assertRaisesRegex(ValueError, "changed"):
                contact_motion.transitions(t, s, trace, view=changed)
            array[key] = before
        with self.assertRaisesRegex(ValueError, "clock"):
            contact_motion.detect(t, s, view=view, trace=replace(trace, cadence=2))

    def test_legacy_replays_keep_their_own_unmodified_owner_observations(self):
        track, source, q = _scene("reception", legacy=True)
        reference = _legacy_trace(source)
        control = reference.owner.copy()
        view = goal_motion._view(track, source)
        actual = contact_motion.transitions(track, source, reference, view=view)
        first = reference.readings
        self.assertTrue(actual)
        self.assertIsNone(reference.readings.verified)
        self.assertEqual(reference.measured[q], 6)
        self.assertEqual(actual, contact_motion.transitions(track, source, reference, view=view))
        self.assertIs(first, reference.readings)
        np.testing.assert_array_equal(control, reference.owner)

    def test_boot_challenge_hides_both_sensors_and_preserves_input(self):
        from siege_engine import benchmark_contact_feet

        for legacy in (False, True):
            if legacy:
                track, source, _ = _scene("release", legacy=True)
                trace = _legacy_trace(source)
            else:
                track, source, _ = _extra_scene()
                trace = None
            before = [a.copy() for a in (source.ball, source.bodies)]
            retained = track.live.copy()
            counts, controls, errors, _ = benchmark_contact_feet.assess(track, source, trace)
            self.assertEqual((counts["intervals"], counts["departures"], counts["hidden"]), (1, 1, 1))
            self.assertEqual(counts["recovered"], len(errors))
            self.assertEqual(counts["old_match"], 0 if legacy else counts["contacts"])
            for name in ("only_centres", "reordered", "repeat_centres", "shift_ball"):
                self.assertEqual(controls[name]["directed"], 0)
            np.testing.assert_array_equal(before[0], source.ball)
            np.testing.assert_array_equal(before[1], source.bodies)
            np.testing.assert_array_equal(retained, track.live)

    def test_control_intervals_keep_the_actual_boot_ball_and_overlap_references(self):
        for kind in ("release", "reception"):
            for lag in (-1, 0, 2):
                track, source, q = _scene(kind, legacy=True, shift=lag)
                tr = _legacy_trace(source)
                view = goal_motion._view(track, source)
                pivots = contact_motion.detect(track, source, view=view)
                run, = contact_motion.transitions(track, source, tr, view=view, pivots=pivots)
                self.assertEqual(run.slot, 6)
                self.assertGreaterEqual(len(run.contacts), 3)
                self.assertGreaterEqual(view.times[run.last]-view.times[run.first], .095)
                self.assertTrue(all(i%2 == 0 and k == 0 and j == 3 for i, k, j in run.contacts))
                arm = run.departure if kind == "release" else run.approach
                self.assertIsNone(run.approach if kind == "release" else run.departure)
                self.assertLessEqual(abs(arm.exposure-q), 1)
                self.assertGreaterEqual(arm.separation, 1.65)
                self.assertTrue(all(j == 3 for _, j in arm.references))
                self.assertEqual(arm.pivot, pivots[0].exposure)
                self.assertEqual(arm.boot[0]%2, 0)
                self.assertTrue(json.dumps(run.audit(), allow_nan=False))

    def test_real_witnesses_need_temporal_order_as_well_as_close_placement(self):
        for kind in ("cross", "turn", "stationary", "aerial"):
            track, source, q = _scene(kind, legacy=True)
            self.assertFalse(contact_motion.transitions(track, source, _legacy_trace(source)))
        for error in ("repeated", "shuffled", "single", "rival", "foot_shift", "height"):
            track, source, q = _scene("release", legacy=True)
            if error == "repeated":
                source.ball.reshape(-1, 5, 8, 3)[:] = source.ball[2::5, None]
            if error == "shuffled":
                rows = source.ball.reshape(-1, 5, 8, 3)
                rows[:] = rows[:, [3, 0, 2, 4, 1]]
            if error == "single":
                source.bodies[np.arange(len(source.bodies)) != q//2] = 0.
            if error == "rival":
                track.xy[:, 17] = track.xy[:, 6]+.2
                track.source[:, 17] = CAMERA
            if error == "foot_shift":
                source.bodies[:, :, 0] += 30.
            if error == "height":
                track.z[:] = 1.2
            with self.subTest(error=error):
                runs = contact_motion.transitions(track, source, _legacy_trace(source))
                self.assertFalse(any(x.approach or x.departure for x in runs))
                if error != "shuffled":
                    self.assertFalse(runs)

    def test_measured_approach_does_not_depend_on_the_score_or_event_history(self):
        track, source, q = _scene("reception", legacy=True)
        trace = _legacy_trace(source)
        first = contact_motion.transitions(track, source, trace)
        self.assertTrue(first and first[0].approach)
        track.meta["goals"] = [5, 0]
        track.meta["club"] = 1
        self.assertEqual(first, contact_motion.transitions(track, source, trace))
        trace.owner[q-2:q+7] = 12
        self.assertFalse(contact_motion.transitions(track, source, trace))

    def test_supplemental_cadence_uses_actual_body_and_ball_indices(self):
        track, source, q = _extra_scene()
        tr = contact.trace(track, source)
        run, = contact_motion.transitions(track, source, tr)
        self.assertEqual(run.departure.exposure, q)
        self.assertEqual(run.slot, 6)
        for exposure, body, ray in run.contacts:
            self.assertEqual(body, 0 if exposure%5 == 2 else 4)
            self.assertEqual(ray, 3)
            self.assertEqual(tr.measured[exposure], 6)
        hidden = replace(source, contact_feet=None)
        self.assertFalse(contact_motion.transitions(track, hidden, tr))
        bad = replace(tr, timestamps=np.roll(tr.timestamps, 1))
        with self.assertRaisesRegex(ValueError, "exposure clock"):
            contact_motion.transitions(track, source, bad)
        self.assertFalse(contact_motion.transitions(track, source, None))
        self.assertFalse(contact_motion.transitions(track, None, tr))

    def test_no_intervals_across_gaps_cuts_or_ambiguous_measurements(self):
        for error in ("cut", "phase", "flag", "slot", "air", "live", "ball", "rival"):
            track, source, q = _scene("release", legacy=True)
            if error == "cut":
                track.flags[8] |= CUT
            if error == "phase":
                track.flags[8] |= PHASE
            if error == "flag":
                track.disputes[8] |= 1 << 22
            if error == "slot":
                track.disputes[8] |= 1 << 6
            if error == "air":
                track.flags[8] |= AIR
            if error == "live":
                track.flags[8] = 0
            if error == "ball":
                source.ball[q-3:q+2] = 0.
            if error == "rival":
                source.bodies[q//2-1:q//2+2, 15] = source.bodies[q//2-1:q//2+2, 0]
            with self.subTest(error=error):
                intervals = contact_motion.transitions(track, source, _legacy_trace(source))
                self.assertFalse(any(x.first < q < x.last or x.departure for x in intervals))

    def test_supplemental_boot_witness_is_distinct_from_bracket_support(self):
        for paired, delay in ((False, 2), (True, 1)):
            track, source, q = _extra_scene(shift=delay, paired=paired)
            base = replace(source, contact_feet=None)
            raw = contact.trace(track, base)
            view = goal_motion._view(track, source)
            extra = contact.trace(track, source, view=view)
            self.assertIsNone(raw.measured)
            self.assertIsNone(raw.contested)
            np.testing.assert_array_equal(raw.owner, extra.owner)
            np.testing.assert_array_equal(raw.ball, extra.ball)
            self.assertEqual(extra.measured[q], 6)
            self.assertFalse(extra.contested[q])
            self.assertEqual((extra.readings.ray[q], extra.readings.body[q]), (3, 4))
            event, = contact_motion.detect(track, source, view=view)
            self.assertEqual((event.slot, event.kind, event.body), (6, "release", (q, 4)))
            for phase, index in event.checks:
                body = contact_motion.exposure_feet(source, phase, False)
                self.assertGreater(body[index, 3], 0.)

    def test_bad_or_unclocked_supplements_cannot_supply_a_contact(self):
        for error in ("isolated", "spatial", "blocked", "dispute", "estimated", "rival", "duplicate"):
            with self.subTest(error=error):
                track, source, q = _extra_scene()
                use = source.contact_feet[:, :, 3] > 0
                if error == "isolated":
                    source.contact_feet[np.arange(len(source.ball)) != q] = 0.
                if error == "spatial":
                    source.contact_feet[use, 0] += 28.
                if error == "blocked":
                    track.flags[q//5+1] |= RESTART
                if error == "dispute":
                    track.disputes[q//5+1] = 1 << 6
                if error == "estimated":
                    track.source[q//5+1, 6] = ESTIMATE
                if error == "rival":
                    track.xy[:, 19] = track.xy[:, 6]+.2
                    track.source[:, 19] = CAMERA
                if error == "duplicate":
                    source.contact_feet[q, 7] = source.contact_feet[q, 4]
                extra = contact.trace(track, source)
                self.assertEqual(extra.measured[q], -1)
                if error in ("duplicate", "rival"):
                    self.assertTrue(extra.contested[q])
        track, source, q = _extra_scene()
        wrong = replace(source, contact_feet=np.roll(source.contact_feet, 1, axis=0))
        for reader in (contact.trace, contact_motion.detect):
            with self.assertRaisesRegex(ValueError, "unclocked"):
                reader(track, wrong)
        view = goal_motion._view(track, source)
        source.pts[q] += 150
        with self.assertRaisesRegex(ValueError, "exposure clock"):
            contact.trace(track, source, view=view)

    def test_absent_or_spatially_shifted_extras_leave_the_old_pivots_alone(self):
        track, s, q = _extra_scene()
        prior = contact_motion.detect(track, replace(s, contact_feet=None))
        mask = s.contact_feet[:, :, 3] > 0
        s.contact_feet[mask, 0] += 28.
        self.assertEqual(contact_motion.detect(track, s), prior)
        s.contact_feet[:] = 0.
        self.assertEqual(contact_motion.detect(track, s), prior)
        self.assertEqual(contact.trace(track, s).measured[q], -1)

    def test_exposure_feet_only_reads_the_original_camera_phase(self):
        for old in (True, False):
            a, s, q = _scene(legacy=old)
            rows = contact_motion.exposure_feet(s, q, old)
            self.assertTrue(np.shares_memory(rows, s.bodies))
            self.assertIsNone(contact_motion.exposure_feet(s, q+1, old))
            for bad in (-1, len(s.ball)):
                self.assertIsNone(contact_motion.exposure_feet(s, bad, old))
        self.assertIsNone(contact_motion.exposure_feet(s, q+2, False))
        s.contact_feet = np.zeros((len(s.ball), 8, 4), np.float32)
        self.assertIsNone(contact_motion.exposure_feet(s, q+2, False))
        s.contact_feet[q+2, 0] = [475, 273, 34, .89]
        s._check_feet()
        rows = contact_motion.exposure_feet(s, q+2, False)
        self.assertEqual(rows.shape, (8, 4))
        self.assertTrue(np.shares_memory(rows, s.contact_feet))
        self.assertTrue(np.shares_memory(contact_motion.exposure_feet(s, q, False), s.bodies))

    def test_release_turn_and_reception(self):
        for kind in ("release", "turn", "reception", "aerial"):
            for legacy in (False, True):
                with self.subTest(kind=kind, legacy=legacy):
                    t, s, q = _scene(kind, legacy=legacy)
                    events = contact_motion.detect(t, s)
                    self.assertEqual(len(events), 1)
                    e = events[0]
                    self.assertEqual((e.kind, e.slot, e.body), (kind, 6, (q, 0)))
                    self.assertEqual((e.tick, e.exposure), (8, q))
                    self.assertTrue(abs(e.time-t.time[8]) < 1.e-6)
                    self.assertLess(e.held_error, .1)
                    self.assertGreaterEqual(len(e.references), 11)
                    self.assertTrue(all(j == 3 for _, j in e.references))
                    self.assertTrue(e.checks)
                    self.assertTrue(json.dumps(e.audit(), allow_nan=False))

    def test_motion_needs_a_real_clock_and_two_distinct_legs(self):
        t, s, q = _scene(variable=True)
        self.assertEqual(len(contact_motion.detect(t, s)), 1)
        s.pts[q+1] = s.pts[q]
        self.assertFalse(contact_motion.detect(t, s))
        for kind in ("cross", "stationary"):
            t, s, _ = _scene(kind)
            self.assertFalse(contact_motion.detect(t, s))
        t, s, q = _scene()
        s.ball[np.arange(len(s.ball))%5 != 2] = 0.
        self.assertFalse(contact_motion.detect(t, s))

    def test_an_aerial_read_needs_the_actual_measured_footprints(self):
        for legacy in (False, True):
            t, s, q = _scene("aerial", legacy=legacy, depth=False)
            self.assertFalse(contact_motion.detect(t, s))
            t, s, q = _scene("aerial", legacy=legacy)
            s.radar[q if legacy else q//5, 10, 4] = 0
            self.assertFalse(contact_motion.detect(t, s))
            t, s, q = _scene("aerial", legacy=legacy)
            s.radar[:q if legacy else q//5, 10, 4] = 0
            self.assertFalse(contact_motion.detect(t, s))

    def test_actual_co_motion_can_confirm_foot_release_without_hud_ball(self):
        t, s, _ = _scene(depth=False)
        events = contact_motion.detect(t, s)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].basis, "measured_boot")
        s.bodies[7, 0, 3] = 0.
        self.assertFalse(contact_motion.detect(t, s))

    def test_two_measured_feet_can_bound_a_release_between_body_frames(self):
        t, s, q = _scene(shift=-2, depth=False)
        found = contact_motion.detect(t, s)
        self.assertEqual(len(found), 1)
        self.assertLessEqual(abs(found[0].exposure-q), 1)
        self.assertIn(found[0].body[0], (q-3, q+2))
        self.assertNotEqual(found[0].exposure, found[0].body[0])
        self.assertEqual(found[0].slot, 6)
        s.bodies[8, 0, 3] = 0.
        self.assertFalse(contact_motion.detect(t, s))

    def test_never_bridge_a_cut_stop_or_unregistered_body(self):
        for mask in (CUT, RESTART, STOP, PHASE):
            t, s, _ = _scene()
            t.flags[8] |= mask
            self.assertFalse(contact_motion.detect(t, s))
        t, s, _ = _scene()
        t.meta["misregistered_hud"] = [[6, 10]]
        self.assertFalse(contact_motion.detect(t, s))
        t, s, _ = _scene()
        s.radar[:, :, 2:4] = 0
        self.assertFalse(contact_motion.detect(t, s))

    def test_physical_reading_is_independent_of_stored_controls_and_names(self):
        t, s, _ = _scene()
        view, _ = goal_motion.bearings(t, s)
        expected = contact_motion.detect(t, s, view=view)
        self.assertTrue(expected)
        t.xy[:] = np.nan
        t.source[:] = 0
        t.meta["board"] = {"qualified": False}
        actual = contact_motion.detect(t, s)
        self.assertEqual(tuple(replace(e, slot=None) for e in expected), actual)

    def test_slot_claim_rejected_during_disputes_or_rival_contact(self):
        for error in ("ball", "slot", "estimate", "rival", "lost"):
            t, s, _ = _scene()
            if error == "ball":
                t.disputes[8] = 1 << 22
            elif error == "slot":
                t.disputes[8] = 1 << 6
            elif error == "estimate":
                t.source[8, 6] = ESTIMATE
            else:
                index = 7 if error == "lost" else 8
                t.source[index, 13] = CAMERA
                t.xy[index, 13] = t.xy[8, 6]+.15
            self.assertIsNone(contact_motion.detect(t, s)[0].slot)

    def test_no_outcome_dependence_or_future_credit(self):
        t, s, q = _scene()
        events = contact_motion.detect(t, s)
        t.meta["score"] = (7, 0)
        s.ball[q+8:] = 0.
        s.bodies[10:] = 0.
        # Keep the bracketing pose for the last subframe of the second leg.
        t.flags[11:] |= PHASE
        t.source[10:] = 0
        self.assertEqual(contact_motion.detect(t, s), events)

    def test_unrelated_movie_has_no_shared_camera_clock(self):
        t, s, _ = _scene()
        s.meta["match_id"] += 1
        with self.assertRaises(ValueError):
            contact_motion.detect(t, s)

    def test_adjacent_direct_ball_contradiction_denies_a_slot(self):
        t, s, _ = _scene()
        t.xy[7, 22] += [7., -4.]
        found = contact_motion.detect(t, s)
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].slot)

    def test_complete_source_view_does_not_bypass_clock_checks(self):
        t, s, _ = _scene()
        view, _ = goal_motion.bearings(t, s)
        changed = replace(s, pts=s.pts.copy())
        changed.pts[44] += 200
        with self.assertRaisesRegex(ValueError, "exposure clock"):
            contact_motion.detect(t, changed, view=view)
        self.assertEqual(contact_motion.detect(t, None), ())

    def test_repeated_alternatives_and_hidden_body_are_not_unique(self):
        for hidden in (True, False):
            t, s, _ = _scene()
            if hidden:
                s.bodies[8, 0, 3] = 0.
            else:
                s.bodies[:, 8] = s.bodies[:, 0]
                s.bodies[:, 8, 0] += 4.
            self.assertFalse(contact_motion.detect(t, s))

    def test_benchmark_masks_the_original_camera_without_modifying_input(self):
        from siege_engine import benchmark_contacts

        t, s, _ = _scene()
        copy = s.ball.copy()
        tally, errors, _ = benchmark_contacts.assess(t, s)
        self.assertEqual((tally["physical"], tally["linked"], tally["hidden"]), (1, 1, 1))
        self.assertEqual(tally["ground_conflict"], 0)
        self.assertEqual(tally["within_80cm"], 1)
        self.assertLess(max(errors), .05)
        self.assertEqual(tally["shifted_linked"]+tally["shuffled_linked"], 0)
        np.testing.assert_array_equal(s.ball, copy)

    def test_conflicting_slot_hypotheses_leave_the_observed_impulse_anonymous(self):
        track, source, _ = _scene()
        event = contact_motion.detect(track, source)[0]
        self.assertEqual(event.slot, 6)
        conflict = replace(event, slot=12)
        found = contact_motion._filter((event, conflict))
        self.assertEqual(found, (replace(event, slot=None),))
