import unittest
from .state_start_shape import match,estimate


class StartShapeTests(unittest.TestCase):
    def setUp(self):
        self.fs=[]
        self.scans=[]
        for t in range(10):
            team=[[i,130+i*6,30+i*6,7 if t<6 else 1,0] for i in range(11)]
            other=[[i,94-i*6,30+i*6,1,0] for i in range(11)]
            self.fs.append(dict(live=True,cut=t in (0,6),team=team,other=other,
                                camera_mode='kickoff' if t<6 else 'wide',
                                ball=[111+max(0,t-6)*3,64,6 if t<6 else 4]))
            if t>6:self.scans.append([[x,y,s,250] for s,side in enumerate((team,other))
                                      for _,x,y,*_ in side])
        self.flow=[[0,0,100,1]]*30

    def solve(self):
        return match(self.fs,0,6,self.flow,self.scans)

    def test_complete_release(self):
        targets=self.solve()
        self.assertEqual(len(targets),22)
        self.assertEqual(estimate(self.fs,0,6,0,targets[0]),{i:[130.,30.] for i in range(6)})
        self.assertFalse(estimate(self.fs,0,6,11,targets[11]))

    def test_motion_or_hidden_cut(self):
        self.flow[15]=[6,0,110,1]
        self.assertIsNone(self.solve())
        self.flow[15]=self.flow[14]
        self.fs[4]['cut']=True
        self.assertIsNone(self.solve())

    def test_missing_symbol_or_ambiguous_neighbour(self):
        self.scans[1].pop(0)
        self.assertNotIn(0,self.solve())
        self.scans[2][1][:2]=[131,31]
        self.assertNotIn(1,self.solve() or {})

    def test_wrong_team_or_moving_setup(self):
        for p in self.scans[0]:p[2]=0
        self.assertIsNone(self.solve())
        self.setUp()
        self.fs[4]['ball']=[113,63,4]
        self.assertIsNone(self.solve())

    def test_unrelated_reordered_slots(self):
        side=self.fs[6]['other']
        side[1],side[2]=side[2],side[1]
        self.assertIsNone(self.solve())

    def test_symbol_mapping_must_stay_fixed(self):
        for p in self.scans[1]:p[2]=1-p[2]
        self.assertIsNone(self.solve())
