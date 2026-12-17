import unittest
from copy import deepcopy
import numpy as np
from .state_pan_flight import (METRES, ORIGIN, cameras, trajectory, peer_arc,
                               solve, apply, restore_and_check, windows)


class TestPanFlight(unittest.TestCase):
    def setUp(self):
        l,r=np.array([70.,36.]),np.array([32.,36.])
        self.a,self.b=1,19
        n=90
        flow=[[38/n/METRES[0]/.09,0,85,2] for _ in range(n)]
        left,right=[[*p.tolist(),.09,.6] for p in (l,r)]
        cs=cameras(left,right,flow,.45,.0012)
        path=trajectory(l,r,n,[1.,7.,0.])
        self.data=dict(ratio=.45,lens=.0012,flow=flow,
                       main=[[[*c.project(p).tolist(),.96]] for c,p in zip(cs,path)],
                       peer=[[[500-i,290-195*4*i*(n-i)/n**2,.95]] for i in range(n+1)])
        fs=[dict(live=True,cut=i==16,ball=[*(l/METRES+ORIGIN).tolist(),7],
                 supports={'ball':[1]}) for i in range(21)]
        for i in (0,1,16,19,20):
            fs[i]['ball']=[*((l if i<=1 else r)/METRES+ORIGIN).tolist(),4]
        fs[1]['camera_pose']=left
        fs[19]['camera_pose']=right
        fs[12]['fade']=dict(proof=dict(span=[12,16]))
        self.fs=fs

    def test_reconstruct_and_replay(self):
        baseline=deepcopy(self.fs)
        self.assertIn((1,19),list(windows(self.fs)))
        result=solve(self.fs,1,19,self.data)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result[0][45][2],7.875,places=2)
        apply(self.fs,1,19,self.data,result)
        self.assertEqual(self.fs[16]['ball'][2],6)
        self.assertEqual(len(self.fs[15]['flight3d']['samples']),4)
        self.assertEqual(restore_and_check(self.fs),baseline)
        self.fs[15]['flight3d']['samples'][2][2]+=1
        with self.assertRaises(AssertionError):restore_and_check(self.fs)

    def test_no_bridge_over_missing_flow_or_camera_change(self):
        self.data['flow'][7][2]=10
        self.assertIsNone(solve(self.fs,1,19,self.data))
        self.fs[9]['cut']=True
        self.assertNotIn((1,19),list(windows(self.fs)))

    def test_static_badge_or_absent_apex(self):
        self.assertIsNone(peer_arc([[[775,39,.99]]]*91))
        self.data['main'][34:55]=[[]]*21
        self.assertIsNone(solve(self.fs,1,19,self.data))

    def test_no_flight_without_second_feed(self):
        self.data['peer']=[[]]*91
        self.assertIsNone(solve(self.fs,1,19,self.data))
