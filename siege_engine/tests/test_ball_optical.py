"""One-sided HUD outages require held optical witnesses throughout."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight as f, ball_optical
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE


def outage(fault=None, reverse=False):
    o, t, xy, z = scene(airborne=True)
    hide = np.arange(0, 7) if reverse else np.arange(11, 18)
    seen = np.arange(7, 16) if reverse else np.arange(2, 11)
    o.radar[hide] = 0
    if fault == "cut":
        t.flags[11] |= CUT
    if fault == "origin":
        o.radar[:9] = 0
    if fault == "native":
        o.pts[1::5] = o.pts[3::5] = np.iinfo(np.int64).min
    if fault == "no_camera":
        o.ball[11*5:] = 0
    if fault == "single":
        o.ball[12*5:] = 0
    if fault == "decoy":
        o.ball[11*5:, 0, 0] += 160.
    c = ball.candidates(o, t)
    seed = f._seeds(c, t)
    ray, slot, xyz, weight, _ = seed
    result = f.Flights.empty(18)
    trusted = seen[weight[seen] > .39]
    result.xy[trusted] = xyz[trusted, :2]
    result.z[trusted] = xyz[trusted, 2]
    result.ray[trusted] = ray[trusted]
    result.slot[trusted] = slot[trusted]
    if fault == "different_ray":
        result.ray[trusted] = (result.ray[trusted]+1) % ball.N_IMAGE
    if fault == "inferred_origin":
        result.slot[trusted] = ball.N_IMAGE+ball.N_RADAR
    held = f._clock_and_pose(t, o, c.group)
    ball_optical.apply(t, o, c, seed, held, result)
    return o, t, xy, z, result, hide


class OpticalContinuationTests(unittest.TestCase):
    def test_both_directions_use_measured_rays_and_keep_estimated_provenance(self):
        for reverse in (True, False):
            with self.subTest(reverse=reverse):
                o, t, xy, z, result, hidden = outage(reverse=reverse)
                inferred = hidden[result.slot[hidden] >= 0]
                self.assertGreaterEqual(len(inferred), 3)
                self.assertTrue((result.slot[inferred] == ball.N_IMAGE+ball.N_RADAR).all())
                self.assertLess(float(np.max(abs(result.z[inferred]-z[inferred]))), .45)
                self.assertLess(float(np.linalg.norm(result.xy[inferred]-xy[inferred], axis=1).max()), 1.)
                ball.recover(t, o, fresh=True)
                at = hidden[(t.flags[hidden] & AIR) != 0]
                self.assertGreaterEqual(len(at), 3)
                self.assertTrue((t.source[at, 22] == ESTIMATE).all())
                self.assertTrue(t.contact_blocked[at].all())

    def test_an_optical_point_alone_cannot_validate_its_own_extension(self):
        for failure in ("cut", "origin", "native", "no_camera", "single", "decoy",
                        "different_ray", "inferred_origin"):
            with self.subTest(failure=failure):
                _, _, _, _, result, hidden = outage(failure)
                self.assertTrue((result.slot[hidden] < 0).all())
                self.assertTrue(np.isnan(result.xy[hidden]).all())
                self.assertTrue(np.isnan(result.z[hidden]).all())
