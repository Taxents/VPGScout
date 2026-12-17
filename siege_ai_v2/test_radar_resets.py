import unittest
import numpy as np
from .radar_resets import relocations


def row(k,x):
    return [x,60,251,0,0,0,k,250,0,0,0,0,0]


class ResetTests(unittest.TestCase):
    def setUp(self):
        opp=[[15+10*i,80,0,249]+[0]*9 for i in range(10)]
        self.live=[True]*17
        self.frames=[]
        for i in range(17):
            dots=[row(k,12*k+(48 if i>=10 else 0)) for k in range(4,7)]
            self.frames.append(np.array(opp+dots if i<7 or i>=10 else [],dtype=np.uint8).reshape(-1,13))
    def check(self,cuts=(),fps=6,layout='circles'):
        paired=[p for f in self.frames for p in (f,f)]
        return relocations(dict(paired=paired,layout=layout),self.live,cuts,fps)
    def test_synchronized_reset(self):
        reset,=self.check()
        self.assertEqual((reset['first'],reset['return_frame']),(7,10))
        self.assertEqual([p[0] for p in reset['jumps']],[4,5,6])
    def test_timeline(self):
        self.assertFalse(self.check([8]))
        self.assertFalse(self.check(fps=5))
        self.assertFalse(self.check(layout='triangles'))
        self.live[8]=False
        self.assertFalse(self.check())
    def test_fade_only_and_two_conflicts(self):
        for frame in self.frames[10:]:frame[-1,0]-=48
        self.assertFalse(self.check())
        for frame in self.frames[10:]:frame[-3:-1,0]-=48
        self.assertFalse(self.check())
    def test_hud_stays_visible(self):
        self.frames[7:10]=[self.frames[6]]*3
        self.assertFalse(self.check())
    def test_isolated_and_persistent_duplicates(self):
        for i in range(10,15):
            self.frames[i]=np.vstack((self.frames[i],row(4,20*(i-9))))
        self.assertTrue(self.check())
        for frame in self.frames[10:15]:frame[-1,0]=48
        self.assertFalse(self.check())
    def test_single_sighting_does_not_vote(self):
        for i in range(11,17):self.frames[i]=self.frames[i][:-1]
        self.assertFalse(self.check())

