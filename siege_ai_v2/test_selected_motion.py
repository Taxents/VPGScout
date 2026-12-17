import unittest
import numpy as np
from .selected_motion import trace


class Candidate(unittest.TestCase):
    def setUp(self):
        self.frames=[[[[50+i,50,1,200]]+[[20+k*10,90,k,198] for k in range(2,9)],[]] for i in range(9)]
        self.raw=[np.array([[50+i,50,200,0,0,0,3,200]]) for i in range(9)]
        self.hits=[dict(i=i,key=1,anchors=4,hud=0,projected=[50+i,50],error=0) for i in (0,4,8)]
        self.selected=dict(sightings=self.hits,colour=3,hud=[0],analysis_eligible=False)

    def run_trace(self,cuts=()):
        return trace(self.selected,self.frames,self.raw,cuts)

    def test_merge_and_bound(self):
        w,=self.run_trace()
        self.assertEqual(w['checks'],[0,4,8])
        self.assertEqual(w['points'],[[50+i,50] for i in range(9)])
        self.assertFalse(w['action_eligible'])
        self.assertEqual(self.run_trace({3})[0]['first'],4)
        self.assertFalse(self.run_trace({4}))
        self.hits.pop(1)
        self.assertEqual(self.run_trace()[0]['points'],w['points'])

    def test_weak_or_inconsistent(self):
        for change in (dict(anchors=3),dict(hud=1),dict(error=1),dict(key=2),dict(projected=[60,50],error=6)):
            self.hits[1]=dict(self.hits[1],**change)
            self.assertFalse(self.run_trace())
            self.setUp()

    def test_detections(self):
        for k,v in [(2,189),(6,2),(7,179),(0,56)]:
            self.raw[4][0,k]=v
            self.assertFalse(self.run_trace())
            self.setUp()
        self.raw[4]=np.vstack([self.raw[4],[56,50,200,0,0,0,3,200]])
        self.assertFalse(self.run_trace())

    def test_crossing_or_missing(self):
        for p in ([54,50,1,200],[57,51,2,200]):
            self.frames[4][0].append(p)
            self.assertFalse(self.run_trace())
            self.frames[4][0].pop()
        self.frames[4][0][0][3]=0
        self.assertFalse(self.run_trace())

    def test_bad_timeline(self):
        self.hits.reverse()
        with self.assertRaises(ValueError):self.run_trace()
        self.hits.reverse()
        self.raw.pop()
        with self.assertRaises(ValueError):self.run_trace()
