"""Physical marks, pose projection, causal calibration and correction seams."""
from copy import deepcopy
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import pitch
from siege_engine.tracking.ball import ground
from siege_engine.tracking.timeline import CAMERA_OK, ORIGIN, RADAR, SCALE


def broadcast(matrix, offset=(0.,0.), n=720):
    track, obs = fixture(n)
    obs.meta['layout'] = 'discs'
    centre = np.array([52.5, 34.])
    skew = np.asarray(matrix)
    scale = .082
    ratio = .435
    lens = .00124
    track.flags |= CAMERA_OK
    track.xy[:,0] = centre
    track.source[:,0] = RADAR
    track.sigma[:,0] = 8
    for t in range(n):
        side = 0 if (t//3)%2==0 else 1
        vertical = [[0,18,0,50],[5.5,25,5.5,43],[16.5,15,16.5,53]]
        horizontal = [[.25,13.84,16.4,13.84],[.2,24.84,5.4,24.84],
                      [.2,43.16,5.4,43.16],[.25,54.16,16.4,54.16]]
        physical = np.asarray(vertical+horizontal).reshape(-1,2)
        if side:
            physical[:,0] = 105.-physical[:,0]
        distorted = (physical-centre)@skew.T + centre+offset
        camera = np.array([96 if side else 9, 33+(t%5-2)])
        track.camera[t] = [*camera,scale,.65,lens,ratio]
        d = (distorted-camera)*[1.,ratio]/(scale*SCALE)
        pixels = np.array([480.,270.])+d/(1.-lens*d[:,1:2])
        obs.lines[t,:7] = np.rint(pixels.reshape(-1,4))
    return track,obs


class CalibratedProjection(unittest.TestCase):
    def test_learned_marks_and_camera_rays_agree(self):
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        prior = deepcopy(track)
        pitch.apply(track,obs)
        coeff = pitch.coefficients(len(track.pts),track.meta['pitch_metric'])
        np.testing.assert_array_equal(coeff[:90],np.tile(pitch.IDENTITY,(90,1)))
        np.testing.assert_allclose(coeff[-1,:2],1./np.array([1.019,1.035]),atol=.006)
        pixels = np.array([105.,440.])
        expected = ground(pixels,prior.camera)*coeff[:,:2]+coeff[:,2:]
        np.testing.assert_allclose(ground(pixels,track.camera),expected,atol=.00002)
        np.testing.assert_array_equal(track.source,prior.source)
        np.testing.assert_array_equal(track.sigma,prior.sigma)
        np.testing.assert_array_equal(track.disputes,prior.disputes)
        # Reapplication cannot double-correct stored coordinates.
        saved = deepcopy(track)
        pitch.apply(track,obs)
        np.testing.assert_array_equal(track.xy,saved.xy)
        np.testing.assert_array_equal(track.camera,saved.camera)

    def test_distorted_and_unknown_layouts_abstain(self):
        for matrix in ([[1.,.13],[.12,1.]],[[.99,-.12],[.12,.99]],
                       [[1.,0.],[0.,1.]]):
            with self.subTest(matrix=matrix):
                track,obs = broadcast(matrix)
                pitch.apply(track,obs)
                self.assertNotIn('pitch_metric',track.meta)
        track,obs = broadcast(np.diag([1.019,1.035]))
        obs.meta.pop('layout')
        pitch.apply(track,obs)
        self.assertNotIn('pitch_metric',track.meta)

    def test_missing_axis_is_left_in_sensor_coordinates(self):
        for missing in (0,1):
            with self.subTest(missing=missing):
                track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
                original = deepcopy(track)
                obs.lines[:,slice(0,3) if missing == 0 else slice(3,7)] = 0
                pitch.apply(track,obs)
                model = pitch.coefficients(len(track.pts),track.meta['pitch_metric'])
                np.testing.assert_array_equal(track.xy[:,:,missing],original.xy[:,:,missing])
                self.assertTrue(np.all(model[:,missing]==1.))
                self.assertTrue(np.all(model[:,missing+2]==0.))
                self.assertLess(model[-1,1-missing],.995)

    def test_non_affine_lines_do_not_train_an_axis(self):
        ticks = np.arange(60)
        samples = [(key,ticks,np.full(60,key+error)) for key,error in
                   zip((0.,13.84,24.84,43.16,54.16),(1.2,-1.7,.6,-1.8,1.7),strict=True)]
        value,reason = pitch.fit_axis(samples,1,0,60)
        self.assertIsNone(value)
        self.assertEqual(reason,'inconsistent_lines')

    def test_unsafe_calibration_motion_only_pauses_this_shot(self):
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        from siege_engine.tracking.timeline import CUT
        track.flags[142] |= CUT
        # A legal terminal movement in the same direction as a changing
        # camera correction must not be interpreted as a speed violation.
        track.xy[:91,0] = [52.5,35.]
        track.xy[91:,0] = [52.5,32.01]
        before = deepcopy(track)
        pitch.apply(track,obs)
        data = pitch.coefficients(len(track.pts),track.meta['pitch_metric'])
        self.assertTrue(np.all(data[91:142]==data[90]))
        self.assertFalse(np.array_equal(data[142],data[90]))
        np.testing.assert_array_equal(before.xy[:91],track.xy[:91])
        self.assertEqual(track.summary()['player_jumps'],0)

    def test_single_line_and_duplicate_ticks_are_insufficient(self):
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        obs.lines[:] = obs.lines[:,:1]
        pitch.apply(track,obs)
        self.assertNotIn('pitch_metric',track.meta)
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        obs.lines[4:] = 0
        pitch.apply(track,obs)
        self.assertNotIn('pitch_metric',track.meta)

    def test_hud_subset_and_inverse_roundtrip(self):
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        obs.radar[:,:2,:2] = [[20,40],[162,108]]
        raw = (obs.radar[:,:,:2]-ORIGIN)*SCALE
        np.testing.assert_array_equal(pitch.radar_xy(track,obs.radar),raw)
        pitch.apply(track,obs)
        converted = pitch.radar_xy(track,obs.radar)
        t = np.array([7,520,115,520])
        np.testing.assert_allclose(pitch.radar_xy(track,obs.radar[t],ticks=t),converted[t])
        np.testing.assert_allclose(pitch.raw_xy(track,converted),raw,atol=1.e-10)
        np.testing.assert_allclose(pitch.raw_xy(track,converted[t],ticks=t),raw[t],atol=1.e-10)

    def test_optical_origin_keeps_true_height_after_anisotropic_projection(self):
        track,obs = broadcast(np.diag([1.019,1.065]),(.18,.15))
        sensor = track.camera.copy()
        centre,height = pitch.camera_origin(track)
        pitch.apply(track,obs)
        ticks = np.array([4,338,617])
        a,b = pitch.camera_origin(track,ticks=ticks)
        np.testing.assert_allclose(pitch.raw_camera(track),sensor,atol=.00002)
        np.testing.assert_allclose(pitch.raw_xy(track,a,ticks=ticks),centre[ticks],atol=.00005)
        np.testing.assert_allclose(b,height[ticks],atol=.00005)

    def test_new_marks_do_not_move_earlier_rays(self):
        track,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        other = deepcopy(track)
        pitch.apply(track,obs)
        obs.lines[310:] = 0
        pitch.apply(other,obs)
        np.testing.assert_array_equal(track.camera[:310],other.camera[:310])
        np.testing.assert_array_equal(track.xy[:310],other.xy[:310])

    def test_partial_metric_windows_preserve_both_sides_of_the_splice(self):
        first,obs = broadcast(np.diag([1.019,1.035]),(.18,1.4))
        second,new = broadcast(np.diag([1.015,1.060]),(.3,-.25))
        pitch.apply(first,obs)
        pitch.apply(second,new)
        expected = pitch.coefficients(720,first.meta['pitch_metric'])
        candidate = pitch.coefficients(720,second.meta['pitch_metric'])
        expected[253:444] = candidate[253:444]
        pitch.splice_metric(second,first,253,444)
        actual = pitch.coefficients(720,second.meta['pitch_metric'])
        np.testing.assert_allclose(expected,actual,atol=1.e-12)


if __name__ == '__main__':
    unittest.main()
