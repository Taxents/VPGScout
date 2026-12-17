import unittest
from unittest.mock import patch
import numpy as np
from .sparse_motion import recover


class SparseMotion(unittest.TestCase):
    def setUp(self):
        self.n=80
        self.a,self.b=13,54
        self.live=[True]*self.n
        self.m=dict(analysis_eligible=False,boundaries=[],fills={},spans=[],counts={})
        self.tr=dict(fps=6,frames=[])
        self.rows=[]
        self.cam={6:{}}
        for i in range(self.n):
            team=[[6,30+i,50,1 if i<=self.a else 2,.95],[7,120,85,3,.99]]
            self.rows.extend(np.asarray([[x,y,248,0,0,0,k,232,0,0,0,0,0]
                                        for k,x,y,_,_ in team],dtype=np.uint8) for _ in range(2))
            if self.a<i<self.b:
                team=team[1:]
                if i%6==0:self.cam[6][i]=(30+i,50,.92)
            self.tr['frames'].append(dict(team=team))
        self.temp=[v.copy() for v in self.rows]
        for j in range(len(self.temp)):
            if j%5 in (0,1):self.temp[j]=self.temp[j][1:]

    def run_path(self,blocked=None):
        with patch('siege_ai_v2.sparse_motion.aligned',return_value=True):
            return recover(self.tr,self.m,self.rows,self.temp,self.live,blocked or set(),self.cam)

    def test_long_path_needs_checks(self):
        self.assertEqual(len(self.run_path()),1)
        self.assertEqual(len(self.m['fills']),40)
        self.assertEqual(self.tr['frames'][30]['team'][0][0],7)
        self.assertEqual(self.m['fills'][30]['team'][0][-1],0)
        self.assertGreater(len(self.m['spans'][0]['camera_checks']),3)
        with self.assertRaises(ValueError):self.run_path()

    def test_no_camera(self):
        self.cam={}
        self.assertFalse(self.run_path())

    def test_camera_disagrees(self):
        self.cam[6][25]=(100,50,.92)
        self.assertFalse(self.run_path())

    def test_wrong_colour(self):
        self.rows[51][0,6]=8
        self.assertFalse(self.run_path())

    def test_crossing(self):
        self.tr['frames'][25]['team'].append([8,55,50,3,.91])
        self.assertFalse(self.run_path())

    def test_disputed(self):
        self.assertFalse(self.run_path({(31,6)}))

    def test_break(self):
        self.m['boundaries']=[33]
        self.assertFalse(self.run_path())

    def test_weak_stretch(self):
        for j in range(40,78):self.temp[j]=self.temp[j][:0]
        self.assertFalse(self.run_path())

    def test_only_replay(self):
        self.m['analysis_eligible']=True
        with self.assertRaises(ValueError):self.run_path()

