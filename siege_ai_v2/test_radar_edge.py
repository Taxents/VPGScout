import unittest
from .radar_edge import follow,recover


class Edge(unittest.TestCase):
    def setUp(self):
        self.occ={i:{} for i in range(10)}
        self.rows={}
        for i in self.occ:
            p=[50+i,50,245,0,0,0,6,225]
            self.rows[i]=[(p,p.copy())]

    def attempt(self,a=9,b=0):
        return follow(6,a,b,{a:[50+a,50,2,.95]},self.occ,self.rows.get,{})

    def test_in_both_directions(self):
        self.rows[4]=[]
        for a,b in [(0,9),(9,0)]:
            w=self.attempt(a,b)
            self.assertNotIn(a,dict(w['samples']))
            self.assertNotIn(4,w['ticks'])
            self.assertEqual(dict(w['samples'])[4],[54,50])
            self.assertEqual(len(w['samples']),9)

    def test_stop_at_last_detection(self):
        self.rows[2]=self.rows[3]=[]
        self.assertEqual(self.attempt()['left'],4)
        self.rows[9][0][0][6]=4
        self.assertIsNone(self.attempt())

    def test_rival_or_crossing(self):
        r=[57,55,235,0,0,0,6,220]
        self.rows[5].append((r,r.copy()))
        self.assertIsNone(self.attempt())
        self.rows[5].pop()
        self.occ[5][4]=[54,51,3,.8]
        self.assertIsNone(self.attempt())

    def test_different_timeline(self):
        with self.assertRaises(ValueError):
            recover(dict(frames=[{}],fps=6),dict(analysis_eligible=False),[True],set(),{},[],[],[])
