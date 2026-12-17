import unittest
from .partial_joint import supported_end,recover


class Partial(unittest.TestCase):
    def setUp(self):
        self.w=dict(symbol=6,left=5,right=10,samples=[(i,[50+i,50]) for i in range(5,10)],marked=[5,6,9])
        self.path={0:[50,50,1,.95],10:[60,50,2,.95]}
        self.occ={i:{} for i in range(5,11)}
        self.rows={}
        for i in self.occ:
            p=[50+i,50,243,0,0,0,6,232]
            self.rows[i]=[(p,p.copy())]

    def ok(self):
        return supported_end(self.w,self.path,0,self.occ,self.rows.get,{})

    def test_return_must_match(self):
        self.assertTrue(self.ok())
        self.rows[10][0][1][6]=7
        self.assertFalse(self.ok())
        self.rows[10]=[]
        self.assertFalse(self.ok())

    def test_conflict_and_far_anchor(self):
        self.occ[7][9]=[58,50,4,.9]
        self.assertFalse(self.ok())
        self.occ[7].clear()
        self.path[0][0]=110
        self.assertFalse(self.ok())

    def test_no_extrapolation(self):
        self.rows[5]=[]
        self.assertFalse(self.ok())
        self.w['marked']=[6,7,9]
        self.assertFalse(self.ok())

    def test_reverse(self):
        self.w.update(samples=[(i,[50+i,50]) for i in range(6,11)],marked=[6,7,10])
        self.path={5:[55,50,2,.95],15:[65,50,3,.9]}
        self.assertTrue(supported_end(self.w,self.path,15,self.occ,self.rows.get,{}))

    def test_wrong_timeline(self):
        with self.assertRaises(ValueError):
            recover(dict(frames=[{}],fps=6),dict(analysis_eligible=False),[True],set(),{},[],[],[])
