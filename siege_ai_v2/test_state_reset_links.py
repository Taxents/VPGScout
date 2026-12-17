import unittest
from collections import Counter
from .state_reset_links import recover, solve, audit


class ResetLinks(unittest.TestCase):
    def setUp(self):
        self.fs=[]
        self.flow=[[0,0,85,1] for _ in range(5)]
        for t in range(4):
            team=[[i,30+i*12+t,35,4,0] for i in range(11)]
            other=[[i,30+i*12+t,80,1,0] for i in range(11)]
            if t>=2:team.reverse()
            self.fs.append(dict(live=True,cut=t==2,team=team,other=other,ball=[70+t,55,1]))

    def test_permutation_and_audit(self):
        recover(self.fs,[[f] for f in self.flow*4],Counter())
        self.assertEqual(self.fs[2]['reset_link']['team'],list(reversed(range(11))))
        self.assertEqual(audit(self.fs)['complete'],1)
        self.fs[2]['reset_link']['team'][1]=10
        with self.assertRaises(AssertionError):audit(self.fs)

    def test_partial_path_and_no_ball_borrowing(self):
        self.fs[1]['other'][0][3]=7
        self.fs[2]['ball'][2]=7
        link=solve(self.fs,2,self.flow)
        self.assertFalse(link['ball'])
        self.assertEqual(link['other'][0],-1)
        self.assertEqual(link['other'][1:],list(range(1,11)))

    def test_ambiguous_destinations(self):
        for f in self.fs[2:]:f['other'][1][1:3]=f['other'][0][1:3]
        link=solve(self.fs,2,self.flow)
        self.assertEqual(link['other'][:2],[-1,-1])

    def test_discontinuous_view_or_restart(self):
        self.flow[1][2]=10
        self.assertIsNone(solve(self.fs,2,self.flow))
        self.flow[1][2]=110
        self.fs[2]['ball'][0]+=35
        self.assertIsNone(solve(self.fs,2,self.flow))
        self.fs[2]['ball'][0]-=35
        self.fs[2]['stop']=True
        self.assertIsNone(solve(self.fs,2,self.flow))

    def test_unrelated_sides(self):
        for p in self.fs[2]['team']:p[2]=6
        self.assertIsNone(solve(self.fs,2,self.flow))
