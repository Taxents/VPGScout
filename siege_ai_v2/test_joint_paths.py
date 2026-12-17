import unittest
import numpy as np
from .joint_paths import extend,holes,solve


class JointTests(unittest.TestCase):
    def setUp(self):
        self.tr=dict(fps=6,frames=[dict(team=[[6,100,60,8,.95]] if t==0 else []) for t in range(13)])
        self.m=dict(analysis_eligible=False,boundaries=[],spans=[],fills={},counts={})
        self.rows=[np.array([[100,60,254,0,0,0,6,252,4,0,0,0,0]],dtype=np.uint8) for _ in range(26)]
        self.cam={6:{t:[100,60,.85] for t in (2,3,7,8)}}
        self.scores=np.array([[2*i,0,0] for i in range(14)])

    def trial(self,blocked=None):
        return extend(self.tr,self.m,self.cam,self.rows,[True]*13,blocked or set(),scores=self.scores)

    def test_end_at_last_joint_sighting(self):
        self.assertEqual(len(self.trial()),1)
        self.assertEqual(list(self.m['fills']),list(range(1,9)))
        self.assertEqual(self.m['spans'][0]['last_fill'],8)
        self.assertTrue(all(not f['team'] for f in self.tr['frames'][1:]))
        self.assertRaises(ValueError,self.trial)

    def test_start_at_first_joint_sighting(self):
        self.tr['frames'].reverse()
        self.assertEqual(len(self.trial()),1)
        self.assertEqual(list(self.m['fills']),list(range(2,12)))

    def test_cut(self):
        self.m['boundaries']=[1]
        self.assertFalse(self.trial())

    def test_no_anchor(self):
        self.tr['frames'][0]['team']=[]
        self.assertFalse(self.trial())

    def test_no_identity(self):
        self.assertFalse(self.trial({(6,6)}))

    def test_bad_timing(self):
        self.scores[:,1]=self.scores[:,0]
        self.assertFalse(self.trial())

    def test_disagree(self):
        self.cam[6][5]=[115,76,.93]
        self.assertFalse(self.trial())

    def test_occupied(self):
        self.tr['frames'][5]['team']=[[8,100,61,3,.9]]
        self.assertFalse(self.trial())

    def test_alternate(self):
        for i in (9,10,11):
            self.rows[i]=np.vstack([self.rows[i],self.rows[i]])
            self.rows[i][1,0]=105
        self.assertFalse(self.trial())

    def test_impossible_alternate(self):
        self.rows[10]=np.vstack([self.rows[10],self.rows[10]])
        self.rows[10][1,0]=105
        self.assertTrue(self.trial())

    def test_passage_boundaries(self):
        self.assertEqual(list(holes({2,4,7},[True]*5+[False]+[True]*4,{3})),
                         [(None,0,1,2),(None,3,3,4),(None,6,6,7),(7,8,9,None)])
