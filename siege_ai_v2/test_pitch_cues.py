from collections import Counter
import unittest
import numpy as np
from .pitch_cues import (clean_run, correct_flight, corner_view, discard_transition,
                          kick_positions, segment, keeper_recovery)
from .continuous_replay import shots
from .test_continuous_replay import fixture


class CameraCues(unittest.TestCase):
    def test_corner_needs_ray_flag_and_touchline(self):
        image=np.zeros((540,960,3),np.uint8)
        image[220:420,480]=[200,180,40]
        self.assertFalse(corner_view(image))
        image[310:475,565:568]=220
        self.assertFalse(corner_view(image))
        for x in range(310,567):
            y=int(470+(x-566)*.1)
            image[y:y+4,x]=200
        self.assertEqual(corner_view(image)[0][0],'corner')

    def test_only_confirmed_kick_camera_suppresses_fading_hud(self):
        frames=fixture(20)
        frames[12]['cut']=True
        for f in frames[12:]:f['transform']=[.08,[192,90],7,.4]
        raw={i:[['corner',1,0,0,0,0]] for i in range(12)}
        discard_transition(frames,{0:raw[0]},shots)
        self.assertTrue(frames[0]['ball'])
        frames[2]['team'][1][3]=3
        discard_transition(frames,raw,shots)
        self.assertTrue(frames[0]['ball'])
        for f in frames[5:12]:f.update(team=[],other=[],ball=None)
        discard_transition(frames,raw,shots)
        self.assertEqual(len(frames[2]['team']),1)
        self.assertFalse(frames[0]['ball'])
        self.assertTrue(frames[0]['transition']['ball'])
        self.assertTrue(frames[12]['ball'])

    def test_no_taker_when_several_slots_missing(self):
        frames=fixture(12)
        for f in frames:
            f['kick_view']=[208,0,11,12]
            f['team'][0][1:4]=[18,64,3]
            for i in (2,3):f['team'][i][3]=7
        kick_positions(frames,0,12,Counter())
        self.assertEqual(frames[5]['ball'],[207,116,6])
        self.assertNotIn('kick_body',frames[5])

    def test_height_bias_needs_a_landing_and_respects_radar(self):
        frames=fixture(12)
        for t,f in enumerate(frames):
            f['ball']=[60+t*4,75-.6*t*(10-t),4]
        correct_flight(frames,0,12,0,10,[180,25],Counter())
        self.assertEqual(frames[5]['ball'][2],4)
        frames[5]['ball'][2]=1
        correct_flight(frames,0,12,0,10,[100,75],Counter())
        self.assertEqual(frames[5]['ball'][2],1)
        frames[5]['ball'][2]=4
        correct_flight(frames,0,12,0,10,[100,75],Counter())
        self.assertEqual(frames[5]['ball'],[80,75,5])

    def test_keeper_colour_alone_cannot_place_ball(self):
        frames=fixture(25)
        path=[(t,'orange',[203,62],600+t,160) for t in range(20)]
        path[8]=(8,'orange',[12,70],1,1)
        self.assertEqual(segment(clean_run(path))[8],[203,62])
        for f in frames[5:20]:f['ball']=[204,64,7]
        keeper_recovery(frames,0,len(frames),[path],Counter())
        self.assertTrue(all(f['ball'][2]==7 for f in frames[5:20]))
