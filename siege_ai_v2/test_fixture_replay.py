from copy import deepcopy
import unittest
import numpy as np
from .state_spacing import recover,restore_and_check
from .state_motion import measure
from .kit_neighbours import Shirts,compare
from .fixture_replay import comparison
from .state_throw_in import departures


class ReplayTests(unittest.TestCase):
    def crossings(self,state):
        frames=[]
        for i in range(13):
            team=[[j,20+10*j,20,1,1] for j in range(11)]
            team[0]=[0,60+i*2,60.3,state,1]
            team[1]=[1,72,60,4,1]
            frames.append(dict(live=True,cut=i==0,team=team,
                other=[[j,20+10*j,95,1,1] for j in range(11)],ball=[45,62,4]))
        return frames

    def test_correct_estimates_only(self):
        fs=self.crossings(5)
        old=deepcopy(fs)
        stats=recover(fs)
        self.assertGreater(stats['curves'],0)
        self.assertLess(measure(fs)['overlap'],measure(old)['overlap'])
        self.assertEqual(restore_and_check(fs),old)
        for f,g in zip(fs,old):
            self.assertEqual(f['team'][1:],g['team'][1:])
            self.assertEqual(f['team'][0][3],5)
        fs[6]['team'][0][1]+=1
        self.assertRaises(AssertionError,restore_and_check,fs)

    def test_direct_and_ambiguous_crossings_stay(self):
        fs=self.crossings(4)
        self.assertFalse(recover(fs))
        fs=self.crossings(6)
        for f in fs:f['team'][0][2]=60
        self.assertFalse(recover(fs))

    def test_no_lost_live_samples(self):
        fs=self.crossings(1)
        self.assertRaises(ValueError,comparison,[dict(live=False)],fs[:1])
        self.assertEqual(comparison(fs,fs)['after'],len(fs))

    def test_chroma_neighbours(self):
        colours=np.array([[45,57,87],[135,147,138]])
        data=np.array([[t,s,*(c-(t%2)*52)] for t in range(300) for s,c in enumerate(colours)])
        self.assertEqual(Shirts(data).predict(colours-52,colours).tolist(),[0,1])
        self.assertEqual(compare(data)[1,1],0)
        self.assertRaises(ValueError,Shirts,data[:10])

    def test_departure_requires_video_motion(self):
        scans=[[[400-4*i,450-5*i,.95]] for i in range(20)]
        ticks=[[[],scans[i:i+5]] for i in range(0,20,5)]
        self.assertEqual(list(departures(ticks)),[(0,392,440)])
        scans[3].clear()
        scans[4].clear()
        self.assertEqual(list(departures(ticks)),[])
