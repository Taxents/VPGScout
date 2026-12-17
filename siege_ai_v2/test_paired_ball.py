import unittest
from unittest.mock import patch
import numpy as np
from .paired_ball import choose,peaks,supplement,candidates


class PairedBall(unittest.TestCase):
    def setUp(self):
        self.rows=[[(x,60,205)] for x in (100,102,104)]
        self.views={0:[101,60],1:[103,60]}

    def test_middle_and_cuts(self):
        self.assertEqual(choose(self.rows,self.views,set()),self.views)
        for t in (0,1,2):
            self.assertFalse(choose(self.rows,self.views,{t}))

    def test_disagree_or_ambiguous(self):
        self.rows[0].append((101,60,166))
        self.assertFalse(choose(self.rows,self.views,set()))
        self.rows[0][-1]=(50,60,225)
        self.assertFalse(choose(self.rows,self.views,set()))
        self.rows[0].pop()
        self.views[0]=[120,60]
        self.assertFalse(choose(self.rows,self.views,set()))

    def test_overlay_needs_separate_orange(self):
        a=np.array([[101,60,200,0,9,0,8,198,5,1,130,135,156]],dtype=np.uint8)
        self.assertFalse(peaks(a,[]))
        self.assertFalse(peaks(a,[[8,101,62,7,.99]]))
        self.assertEqual(peaks(a,[[8,85,62,7,.99]]),[(101,60,0)])

    def test_binding(self):
        with self.assertRaises(ValueError):
            candidates({'tracking':{'frames':[{}]}},{},[],{},{})

    def test_islands_and_continuity(self):
        from .paired_ball import continuous
        result={1:[101,60],2:[102,60]}
        added,hidden=continuous(result,{},self.views,set(),set())
        self.assertFalse(result)
        self.assertEqual(len(hidden),2)
        anchors={0:[100,60],1:[101,60],3:[103,60],4:[104,60]}
        camera={2:[102,60]}
        self.assertEqual(continuous({},anchors,camera,set(),set())[0],camera)
        self.assertFalse(continuous({},anchors,camera,{3},set())[0])
        self.assertFalse(continuous({},anchors,camera,set(),{2})[0])
        anchors[4]=[100,60]
        self.assertFalse(continuous({},anchors,camera,set(),set())[0])

    @patch('siege_ai_v2.paired_ball.views',return_value={})
    @patch('siege_ai_v2.paired_ball.candidates',return_value={1:[101,60],2:[103,60]})
    def test_dispute_needs_on_time_support(self,_,view):
        frames=[dict(ball=None) for _ in range(4)]
        frames[1]['ball']=[34,60]
        data=dict(tracking=dict(frames=frames))
        layer=dict(fills={},spans=[],counts={},boundaries=[],ball_stops=[])
        detail=dict(stationary=[],cuts=[],live=[True]*4)
        rows=[np.zeros((0,13),dtype=np.uint8) for _ in range(8)]
        self.assertFalse(supplement(data,detail,rows,{},layer))
        self.assertFalse(layer['ball_conflicts'])
        rows[3]=np.array([[101,61,0,0,130]])
        self.assertEqual(supplement(data,detail,rows,{},layer),{2:[103,60]})
        self.assertEqual(layer['ball_conflicts'][1],[101,60])
        self.assertEqual(frames[1]['ball'],[34,60])
        self.assertIsNone(frames[2]['ball'])

