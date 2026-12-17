"""A first-time acceleration needs two moving legs and an independent boot."""
import unittest

import numpy as np

from siege_engine.scouting import contact, contact_motion, goal_motion
from siege_engine.tests.test_contact_motion import _scene, _legacy_trace
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    AIR, CUT, ESTIMATE, ORIGIN, PHASE, RESTART, SCALE, STOP,
)


def _strike(*, legacy=False, incoming=(13., -3.), outgoing=(28., .7), shift=0,
            variable=False, depth=False, altitude=0.):
    t, o, q = _scene("cross", legacy=legacy, shift=shift, variable=variable, depth=False)
    stamps = o.timestamps if legacy else o.pts / 30000.
    delta = stamps - stamps[q]
    xy = np.array([52., 34.]) + np.where(
        (delta <= 0.)[:, None], incoming, outgoing) * delta[:, None]
    camera = np.repeat(t.camera, 5, axis=0)
    o.ball[:, 3, :2] = project(xy, np.full(len(delta), altitude), camera)
    o.ball[abs(np.arange(len(delta))-q) > 8] = 0.
    t.xy[:, 22] = xy[2::5]
    if depth:
        o.radar[:, 10, :2] = np.rint((xy if legacy else xy[2::5])/SCALE + ORIGIN)
        o.radar[:, 10, 4] = 248
    return t, o, q


def _evidence(t, o, q):
    view = goal_motion._view(t, o)
    if view.legacy:
        trace = _legacy_trace(o)
        trace.owner[q] = 6
        trace.ball[q] = view.floor[q, 3]
    else:
        trace = contact.trace(t, o, view=view)
    return trace, view


def _find(t, o, q):
    trace, view = _evidence(t, o, q)
    return contact_motion.accelerations(t, o, trace, view=view)


class OneTouchTests(unittest.TestCase):
    def test_isolated_acceleration_is_not_a_release_or_outcome(self):
        for legacy, variable in ((True, False), (False, False), (False, True)):
            with self.subTest(legacy=legacy, variable=variable):
                t, o, q = _strike(legacy=legacy, variable=variable)
                baseline = t.xy.copy(), t.flags.copy()
                result = _find(t, o, q)
                self.assertEqual(len(result), 1)
                pivot = result[0]
                self.assertEqual((pivot.tick, pivot.exposure, pivot.slot), (8, q, 6))
                self.assertEqual(pivot.body, (q, 0))
                self.assertEqual(pivot.kind, "one_touch")
                self.assertEqual(pivot.basis, "measured_boot")
                self.assertGreaterEqual(len(pivot.checks), 1)
                self.assertEqual(len(pivot.references), 13)
                np.testing.assert_allclose(pivot.incoming, [13., -3.], atol=.2)
                np.testing.assert_allclose(pivot.outgoing, [28., .7], atol=.2)
                self.assertNotIn("outcome", pivot.audit())
                self.assertFalse(contact_motion.detect(t, o))
                np.testing.assert_array_equal(t.xy, baseline[0])
                np.testing.assert_array_equal(t.flags, baseline[1])

    def test_not_a_first_time_acceleration(self):
        for incoming, outgoing in (
                ((0., 0.), (28., 0.)), ((12., 1.), (12., 1.)),
                ((24., 1.), (12., 1.)), ((18., 1.), (24., 1.)),
                ((13., -3.), (0., 25.)), ((9., 1.), (12., 1.))):
            with self.subTest(incoming=incoming, outgoing=outgoing):
                self.assertFalse(_find(*_strike(incoming=incoming, outgoing=outgoing)))

    def test_veto_doubtful_contact_or_camera_context(self):
        for issue in ("boot", "body", "other", "no_follow", "gesture", "poor_registration",
                      "interrupted", "appears_late", "lifted", "estimated", "dispute",
                      "foot_dispute", AIR, CUT, PHASE, STOP, RESTART):
            with self.subTest(issue=issue):
                t, o, q = _strike()
                if issue == "boot":
                    o.bodies[8, 0, 0] += 18.
                elif issue == "body":
                    o.bodies[8, 0] = 0.
                elif issue == "other":
                    o.bodies[8, 7] = o.bodies[8, 0]
                    o.bodies[8, 7, 0] += 4.
                elif issue == "no_follow":
                    o.bodies[[7, 9], 0] = 0.
                elif issue == "gesture":
                    t.xy[8, 9] = t.xy[8, 6] + [0., .3]
                    t.source[8, 9] = ESTIMATE
                elif issue == "poor_registration":
                    o.radar[:, :, 2:4] = 0
                elif issue == "interrupted":
                    o.ball[q+1:q+6:2] = 0.
                elif issue == "appears_late":
                    o.ball[:q] = 0.
                elif issue == "lifted":
                    t.z[8] = 1.8
                elif issue == "estimated":
                    t.source[8, 22] = ESTIMATE
                elif issue == "dispute":
                    t.disputes[8] |= 1 << 22
                elif issue == "foot_dispute":
                    t.disputes[8] |= 1 << 6
                else:
                    t.flags[8] |= issue
                self.assertFalse(_find(t, o, q))

    def test_no_interpolated_body_or_false_trace(self):
        t, o, q = _strike(legacy=True, shift=1)
        self.assertFalse(_find(t, o, q))
        for mode in ("wrong", "carry", "absent", "late", "clock"):
            with self.subTest(mode=mode):
                t, o, q = _strike(legacy=True)
                trace, view = _evidence(t, o, q)
                if mode == "wrong":
                    trace.owner[q] = 12
                if mode == "carry":
                    trace.owner[q-4] = 6
                if mode == "absent":
                    trace.owner[q] = -1
                if mode == "late":
                    trace.ball[q] += [2., 4.]
                if mode == "clock":
                    trace.timestamps = trace.timestamps + .03
                    with self.assertRaises(ValueError):
                        contact_motion.accelerations(t, o, trace, view=view)
                else:
                    self.assertFalse(contact_motion.accelerations(t, o, trace, view=view))
