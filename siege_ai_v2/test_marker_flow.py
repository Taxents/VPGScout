import unittest
from copy import deepcopy
import numpy as np
from .state_observations import compatible_shirts
from .state_player_fusion import recover,restore_and_check


class MarkerFlow(unittest.TestCase):
    def setUp(self):
        self.fs=[]
        self.rows=[]
        for t in range(10):
            team=[[i,20+15*i,30,1,1] for i in range(11)]
            other=[[i,20+15*i,80,1,1] for i in range(11)]
            team[0][1]=20+2*t
            team[0][2]=47
            self.rows.append(np.array([[x,y,250,0,0] for _,x,y,*_ in team]))
            if t>=2:team[0][1:4]=[24+t,47,7]
            self.fs.append(dict(live=True,cut=t==0,team=team,other=other,
                                ball=[50,60,1],supports=dict(team={},other={})))

    def test_bidirectional(self):
        for direction in (1,-1):
            fs=deepcopy(self.fs[::direction])
            for i,f in enumerate(fs):f['cut']=i==0
            before=deepcopy(fs)
            rows=self.rows[::direction]
            result=recover(fs,rows)
            self.assertEqual(result['scan_supported'],8)
            self.assertEqual(restore_and_check(fs,rows),before)
            bad=deepcopy(rows)
            bad[3][0,0]+=1
            self.assertRaises(AssertionError,restore_and_check,fs,bad)

    def test_no_bridge_past_cut(self):
        self.fs[6]['cut']=True
        self.assertFalse(recover(self.fs,self.rows))

    def test_ambiguous_marker(self):
        for i in range(2,10):
            self.rows[i]=np.vstack([self.rows[i],self.rows[i][0]+[1,0,0,0,0]])
        self.assertFalse(recover(self.fs,self.rows))

    def test_unmatched_pitch_only_run(self):
        donor=deepcopy(self.fs)
        for t,f in enumerate(donor):f['team'][0][1:4]=[20+2*t,47,4]
        self.assertFalse(recover(self.fs,None,donor))

    def test_referee_and_red_kit(self):
        shirts=[[116,79,103],[128,74,108],[65,64,128],[68,117,96]]
        kits=[[65,84,108],[165,175,164]]
        self.assertEqual(compatible_shirts(shirts,kits).tolist(),[False,False,True,True])
        self.assertTrue(compatible_shirts([shirts[0]],[shirts[0],kits[1]])[0])

    def test_track_splits_on_camera_cut(self):
        from .fixture_camera import third_colour_runs
        rows=[[None,None,None,[[100+i,100,30,.95,116,79,103]]] for i in range(30)]
        kits=np.array([[65,84,108],[165,175,164]])
        self.assertEqual(third_colour_runs(rows,kits,[True]*6,{3}),set())
        self.assertEqual(third_colour_runs(rows,kits,[True]*6,{2}),{(i,0) for i in range(2,6)})
