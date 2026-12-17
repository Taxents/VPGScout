"""Known signed rotations of ground rays, elevated paths and frozen evidence."""
from copy import deepcopy
import unittest

import numpy as np

from siege_engine import benchmark_ball
from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight, pitch, repair
from siege_engine.tracking.timeline import AIR


def turned(airborne=True):
    obs, track, xy, z = scene(airborne=airborne)
    n = len(track.pts)
    track.yaw = np.linspace(-.19, .2, n, dtype=np.float32)
    seconds = (obs.pts-2)/30.
    span = (n-1)/6
    centres = np.column_stack((39.+24*seconds/span, 36.+3.*seconds/span))
    height = np.maximum(0., 4.*seconds*(span-seconds)) if airborne else np.zeros(n*5)
    pose = np.repeat(track.pose(), 5, axis=0)
    pose[:, 6:] = np.tan(-.19+.39*seconds/span)[:, None]
    obs.ball[:, 0, :2] = ball_flight.project(centres, height, pose)
    return obs, track, xy, z


class BallYawTests(unittest.TestCase):
    def test_signed_yaw_is_a_rotation_of_ground_offsets_and_camera_arm(self):
        _, track, _, _ = turned()
        raw = track.camera
        poses = track.pose()
        pixel = np.array([[820., 119.], [256., 414.], [628., 240.]])
        projected = ball.ground(pixel[None], raw[:, None])
        origin, top = ball.camera_origin(raw)
        delta = np.concatenate((projected, origin[:, None]), axis=1)-raw[:, None, :2]
        x, y = delta.transpose(2, 0, 1)
        sine = np.sin(track.yaw)[:, None]
        cosine = np.cos(track.yaw)[:, None]
        expected = np.stack((cosine*x-sine*y, sine*x+cosine*y), axis=-1)+raw[:, None, :2]
        world = ball.ground(pixel[None], poses[:, None])
        eye, height = ball.camera_origin(poses)
        np.testing.assert_allclose(world, expected[:, :3], atol=8e-6)
        np.testing.assert_allclose(eye, expected[:, 3], atol=8e-6)
        np.testing.assert_array_equal(height, top)
        np.testing.assert_allclose(ball_flight.project(world, np.zeros_like(y[:, :3]),
                                                      poses[:, None]),
                                   np.broadcast_to(pixel, world.shape), atol=.0002)

    def test_shifting_camera_retains_the_original_airborne_footprint(self):
        obs, t, xy, z = turned()
        c = ball.candidates(obs, t)
        at, pose, valid, pixels = ball_flight._clock_and_pose(t, obs, c.group)
        self.assertEqual(pose.shape, (len(t.pts), 2, 8))
        relative = at-t.time[0]
        span = (len(xy)-1)/6.
        midair = np.stack((39.+24*relative/span, 36.+3.*relative/span), axis=-1)
        height = np.maximum(0., 4.*relative*(span-relative))
        expected = ball_flight.project(midair, height, pose)
        self.assertLess(np.linalg.norm(expected[valid]-pixels[valid][:, 0, :2], axis=1).max(), .02)
        ball.recover(t, obs, fresh=True)
        high = z > 1.8
        self.assertTrue(((t.flags[high] & AIR) != 0).all())
        self.assertLess(np.max(abs(t.z[high]-z[high])), .5)
        self.assertLess(np.linalg.norm(t.xy[high, 22]-xy[high], axis=1).max(), .6)
        self.assertEqual(t.summary()["ball_jumps"], 0)

    def test_anisotropic_pitch_preserves_raw_ground_and_height(self):
        obs, t, _, _ = turned(False)
        pixel = obs.ball[2::5, 0, :2]
        raw = t.pose()
        xy = ball.ground(pixel, raw)
        centre, height = ball.camera_origin(raw)
        scale = np.array([.974, .932])
        bias = np.array([1.13, -.3])
        t.meta["pitch_metric"] = [[0, len(t.pts), *scale, *bias, *scale, *bias, 0, 0]]
        t.camera[:, :2] = t.camera[:, :2]*scale+bias
        t.camera[:, 2] *= scale[0]
        t.camera[:, 5] *= scale[0]/scale[1]
        np.testing.assert_allclose(ball.ground(pixel, t.pose()), xy*scale+bias, atol=1e-5)
        lifted, top = pitch.camera_origin(t)
        np.testing.assert_allclose(lifted, centre*scale+bias, atol=1e-5)
        np.testing.assert_allclose(top, height, atol=1e-5)
        registered = benchmark_ball.registration(t, obs)
        np.testing.assert_allclose(registered.pose(), raw, atol=1e-5)
        self.assertFalse(np.shares_memory(registered.yaw, t.yaw))

    def test_different_yaw_cannot_reuse_challenge_or_repair(self):
        obs, t, _, _ = turned()
        check = benchmark_ball._fingerprint(t, obs)
        for missing in (False, True):
            with self.subTest(missing=missing):
                candidate = deepcopy(t)
                if missing:
                    candidate.yaw = None
                else:
                    candidate.yaw[7] += .04
                self.assertNotEqual(check, benchmark_ball._fingerprint(candidate, obs))
                with self.assertRaisesRegex(ValueError, "verified observation"):
                    repair.stable(t, candidate)
