import unittest
import numpy as np
from .shadow_tracks import join
from .shadow_siege import classify


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.frames = [[[[50+t,60,1 if t<3 else 2,245]] if t!=3 else [],[]] for t in range(7)]
        self.raw = [np.zeros((0,13),dtype=np.uint8) for _ in self.frames]
        self.live = [True]*7

    def solve(self, cuts=(), **kw):
        return join(dict(frames=self.frames, **kw), self.raw,self.live,cuts)

    def test_isolated(self):
        [w] = self.solve()
        self.assertEqual(w["points"],[[53,60]])
        self.assertFalse(w["analysis_eligible"])
        self.assertEqual(self.frames[3][0],[])

    def test_boundary(self):
        self.assertFalse(self.solve({4}))
        self.live[3] = False
        self.assertFalse(self.solve())

    def test_old_estimate_cannot_anchor(self):
        self.frames[2][0][0][3] = 0
        self.assertFalse(self.solve())

    def test_contrast_occupied(self):
        self.assertFalse(self.solve(contrast=[dict(src=5,dst=6,side=0,end=2,points=[[53,60]])]))

    def test_untrusted(self):
        with self.assertRaises(ValueError):
            self.solve(analysis_eligible=True)
        with self.assertRaises(ValueError):
            self.solve(fps=12)

    def test_peak(self):
        peaks = [[50,60,200,210,6,200,0]]
        self.assertEqual(classify(peaks,6,[]),"strong")
        self.assertEqual(classify(peaks,6,[[50,60]]),"occupied")
