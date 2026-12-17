import unittest
from unittest.mock import patch
from copy import deepcopy
from .hud_blackout import recover,window


class Blackout(unittest.TestCase):
    def setUp(self):
        self.fit=dict(scale=.08,origin=[110,60],lens=0,ratio=.5,mean=.6)
        self.d=dict(live=[True]*5,cuts=[],body_marks=[],feet=[])
        self.tr=dict(side=1,fps=6,frames=[])
        for i in range(5):
            team=[]
            feet=[]
            for k in range(4,10):
                x=180+(k-4)*100
                feet.append([x,270,30,'AWAY'])
                self.d['body_marks'].append([i,'AWAY',k,.9,x,270,30,x,240])
                if i in (0,4):team.append([k,110+(x-480)*.08,60,1+i,.99])
            self.tr['frames'].append(dict(team=team,other=[]))
            self.d['feet'].append(feet)
        self.layer=dict(analysis_eligible=False,boundaries=[],fills={},spans=[],counts={})

    def run_gap(self,blocked=None):
        with patch('siege_ai_v2.hud_blackout.camera',return_value=self.fit):
            return recover(self.tr,self.d,[None]*10,self.layer,blocked or set())

    def test_camera_is_required_and_only_affects_playback(self):
        raw=deepcopy(self.tr)
        self.assertEqual(len(self.run_gap()),6)
        self.assertEqual(self.tr,raw)
        self.assertEqual(self.layer['counts']['team'],18)
        self.assertTrue(all(p[4]==0 for p in self.layer['fills'][1]['team']))
        with self.assertRaises(ValueError):self.run_gap()

    def test_cut(self):
        self.d['cuts']=[3]
        self.assertFalse(self.run_gap())

    def test_inactive(self):
        self.d['live'][2]=False
        self.assertFalse(self.run_gap())

    def test_other_team_visible(self):
        self.tr['frames'][2]['other']=[[55,60,9]]
        self.assertFalse(self.run_gap())

    def test_wrong_camera_or_moving_formation(self):
        self.assertFalse(window(self.tr,self.d,0,4,self.fit,dict(self.fit,origin=[128,60]),set()))
        for p in self.tr['frames'][4]['team'][:3]:p[1]+=5
        self.assertFalse(self.run_gap())

    def test_lost_body_rival_colour_duplicate_and_dispute(self):
        self.d['feet'][1].pop(0)
        self.d['body_marks'].append([2,'AWAY',9,.96,280,270,30,280,240])
        self.d['feet'][3].append([381,270,30,'AWAY'])
        self.assertEqual([w['symbol'] for w in self.run_gap({(2,7)})],[8,9])

    def test_no_colour(self):
        self.d['body_marks']=[]
        self.assertFalse(self.run_gap())

    def test_reject_analytical_layer(self):
        self.layer['analysis_eligible']=True
        with self.assertRaises(ValueError):self.run_gap()
