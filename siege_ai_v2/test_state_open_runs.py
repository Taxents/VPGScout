from collections import Counter
from copy import deepcopy
import unittest
from .state_open_runs import METRES, recover, restore_and_check


class OpenRunTests(unittest.TestCase):
    def setUp(self):
        team=[[k,80+6*k,34,4,0] for k in range(11)]
        team[0]=[-100,45,75,7,0]
        other=[[k,80+6*k,74,1,0] for k in range(11)]
        self.frames=[dict(live=True,cut=i in (1,13),team=deepcopy(team),
                          other=deepcopy(other),ball=[90,45,1],
                          supports=dict(team={'-100':[0]},other={},ball=[]))
                     for i in range(14)]
        raw=[]
        peer=[]
        for i in range(12):
            pos=[27+i,44]
            raw.append([[*(pos*METRES).tolist(),0,245,5]])
            peer.append([[],[[*pos,0,244,5]]])
        self.info=dict(span=[1,13],dots=[[],*raw,[]],cameras=[None]*12,supplement=peer)
        self.frames[1]['fade']=dict(proof=self.info)

    def test_free_ends_and_interpolation(self):
        self.info['dots'][6][0][3]=200
        baseline=deepcopy(self.frames)
        stats=Counter()
        recover(self.frames,stats)
        self.assertEqual(stats['open_run_estimates'],12)
        self.assertEqual(stats['open_run_hits'],11)
        self.assertEqual(self.frames[6]['team'][0][1:4],[32.,44.,6])
        self.assertNotIn(6,self.frames[6]['supports']['team']['-100'])
        self.assertEqual(restore_and_check(self.frames),baseline)
        self.frames[6]['team'][0][1]+=1
        with self.assertRaises(AssertionError):restore_and_check(self.frames)

    def test_no_second_vote(self):
        self.info['supplement']=[[[],[]]]*12
        recover(self.frames,Counter())
        self.assertNotIn('open_runs',self.frames[1])

    def test_competing_weak_slots_share_no_observation(self):
        for f in self.frames:f['team'][1]=[-101,52,80,7,0]
        stats=Counter()
        recover(self.frames,stats)
        self.assertEqual(stats['open_run_estimates'],12)
        for f in self.frames[1:13]:
            self.assertEqual(sorted(p[3] for p in f['team'][:2]),[6,7])

    def test_no_borrowing_a_supported_track(self):
        for i,f in enumerate(self.frames[1:13]):f['team'][2][1:3]=[27+i,44]
        recover(self.frames,Counter())
        self.assertNotIn('open_runs',self.frames[1])

    def test_no_crossing_an_internal_cut(self):
        self.frames[6]['cut']=True
        recover(self.frames,Counter())
        self.assertNotIn('open_runs',self.frames[1])
