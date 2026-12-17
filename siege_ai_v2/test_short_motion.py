import unittest
from unittest.mock import patch
import numpy as np
from .short_motion import crossing,independent,recover


class ShortMotion(unittest.TestCase):
    def setUp(self):
        self.live=[True]*32
        self.tr=dict(fps=6,frames=[])
        self.m=dict(analysis_eligible=False,boundaries=[],fills={},spans=[],counts={})
        self.rows=[]
        self.cam={}
        for i in range(len(self.live)):
            team=[[6,60+i,70,10,.89],[8,110,80,3,.91]]
            self.rows.extend(np.asarray([[x,y,248,0,0,0,k,232,0,0,0,0,0]
                                       for k,x,y,_,_ in team],dtype=np.uint8) for j in range(2))
            if 12<i<16:team=team[1:]
            self.tr['frames'].append(dict(team=team))

    def solve(self,blocked=None):
        with patch('siege_ai_v2.marker_witness.aligned',return_value=True):
            return recover(self.tr,self.m,self.live,blocked or set(),self.cam,self.rows)

    def test_fill_same_track(self):
        self.assertEqual(len(self.solve()),1)
        self.assertEqual(self.m['fills'][14]['team'],[[6,74.,70.,10,0]])
        self.assertEqual(len(self.tr['frames'][14]['team']),1)
        with self.assertRaises(ValueError):self.solve()

    def test_conflicting_exit_despite_camera(self):
        self.cam={6:{14:(74,70,.9),15:(75,70,.9)}}
        for j in range(32,38):self.rows[j][0,0]=88
        self.assertFalse(self.solve())

    def test_unsupported(self):
        for j in range(26,32):self.rows[j]=self.rows[j][1:]
        self.assertFalse(self.solve())
        self.assertEqual(self.m['fills'],{})

    def test_contested_colour(self):
        self.rows[27][0,6]=7
        self.assertFalse(self.solve())

    def test_competing_colour_visible_elsewhere(self):
        self.rows[27][0,6]=8
        self.assertEqual(len(self.solve()),1)

    def test_segment(self):
        self.tr['frames'][16]['team'][0][3]=13
        self.assertFalse(self.solve())

    def test_cut(self):
        self.m['boundaries']=[14]
        self.assertFalse(self.solve())

    def test_disputed(self):
        self.assertFalse(self.solve({(13,6)}))

    def test_wrong_camera_marker(self):
        self.cam={6:{14:(95,70,.9)}}
        self.assertFalse(self.solve())

    def test_between_samples(self):
        self.assertTrue(crossing((0,0),(8,0),(4,0),(0,0)))
        self.assertFalse(crossing((0,0),(8,0),(4,3),(0,3)))
        paths={6:{0:(40,40),2:(47,40)},7:{0:(47,40),2:(40,40)}}
        a=dict(symbol=6,left=0,right=2,samples=[(1,(45,40))])
        b=dict(symbol=7,left=0,right=2,samples=[(1,(42,40))])
        for pair in ([a,b],[b,a]):self.assertEqual(independent(pair,paths),[])

    def test_no_analysis(self):
        self.m['analysis_eligible']=True
        with self.assertRaises(ValueError):self.solve()
