import unittest
from collections import Counter
from copy import deepcopy
import numpy as np
from .state_occupancy import apply, consensus, solve, restore_and_check, windows, METRES


class TestOccupancy(unittest.TestCase):
    def setUp(self):
        team=[[k,80+7*k,30+6*k,4,0] for k in range(10)]
        scan=[[x,y,240,5] for _,x,y,*_ in team]+[[20,64,245,4]]
        team.append([-110,81,30,7,0])
        other=[[k,85+7*k,100,1,0] for k in range(11)]
        self.frames=[dict(live=True,cut=i==0,team=deepcopy(team),other=other,
                          ball=[92,52,1]) for i in range(30)]
        self.proof=[deepcopy([scan,scan]) for _ in self.frames]

    def test_one_path_per_dot_and_reproducible_estimate(self):
        fs=self.frames
        baseline=deepcopy(fs)
        fit=solve(fs,'team',self.proof,-1,False)
        self.assertIsNotNone(fit)
        self.assertTrue(all(len(set(row))==11 for row in fit[1]))
        self.assertTrue(apply(fs,0,30,30,-1,False,'team',self.proof,fit,Counter()))
        self.assertEqual(fs[0]['team'][-1][1:4],[20,64,6])
        self.assertEqual(restore_and_check(fs),baseline)
        fs[12]['team'][-1][1]+=1
        with self.assertRaises(AssertionError):restore_and_check(fs)

    def test_cut_splits_consensus(self):
        self.frames[15]['cut']=True
        self.assertEqual(list(windows(self.frames)),[])
        for views in self.proof:views[0].append([26,65,241,5])
        self.assertFalse(consensus(self.proof,-1))

    def test_no_confirmation_or_isolated_pitch_loss(self):
        self.assertIsNone(solve(self.frames,'team',[[v[0],[]] for v in self.proof],-1,False))
        for f in self.frames:f['team'][-1]=[10,180,90,4,0]
        self.assertIsNone(solve(self.frames,'team',self.proof,-1,False))

    def test_carry_permutation_and_motion_until_cut(self):
        fs=self.frames
        fs[2]['team'][0],fs[2]['team'][1]=fs[2]['team'][1],fs[2]['team'][0]
        fs[3]=deepcopy(fs[2])
        fs[2]['motion30']=[[1,[[80,30]]*4],[22,[[92,52]]*4]]
        nodes=np.tile(np.arange(11),(3,1))
        nodes[2,:2]=[1,0]
        path=np.array([[p[1:3] for p in f['team']] for f in fs[:3]])*METRES
        fit=(path,nodes,[0,0])
        self.assertTrue(apply(fs,0,3,4,-1,True,'team',[],fit,Counter()))
        self.assertEqual(fs[3]['team'][0][0],0)
        self.assertEqual(sorted(row[0] for row in fs[2]['motion30']),[0,22])
        self.assertNotIn('occupancy_prior',fs[4])
