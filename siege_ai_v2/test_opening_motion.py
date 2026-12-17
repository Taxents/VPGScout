import unittest
import numpy as np
from .opening_motion import recover


class Kickoff(unittest.TestCase):
    def setUp(self):
        points=[[120+15*(i%5),20+30*(i//5)] for i in range(11)]
        self.live=[True]*22
        self.layer=dict(analysis_eligible=False,boundaries=[],fills={},spans=[],counts={})
        self.tr=dict(opening_mode='rings',start=5000,opening_s=5001,fps=6,
                     slots=[dict(symbol=i+4,point=xy,reads=4,clear=3,margin=8) for i,xy in enumerate(points)],frames=[])
        self.rows=[]
        for i in range(22):
            team=[[j+4,*p,1,.95] for j,p in enumerate(points)] if i>=12 else []
            self.tr['frames'].append(dict(team=team,ball=[113,64] if i>=12 else None))
            row=[[113,64,0,0,250,0,0,0]]
            for j,p in enumerate(points):
                row.append([*p,250,0,0,0,j+4,245] if i>=12 else [*p,0,0,0,245,0,0])
            self.rows.extend(np.asarray(row,np.uint8) for _ in range(2))

    def solve(self,blocked=None):
        recover(self.tr,self.layer,self.rows,self.live,blocked or set())

    def test_seeded(self):
        self.solve()
        self.assertEqual(self.layer['opening_windows'],11)
        self.assertEqual(self.layer['counts'],dict(team=66,ball=6))
        self.assertNotIn(5,self.layer['fills'])
        self.assertFalse(self.tr['frames'][6]['team'])
        self.assertEqual(self.layer['fills'][6]['ball'],[113,64])
        self.assertTrue(all(not p[-1] for p in self.layer['fills'][6]['team']))
        with self.assertRaises(ValueError):self.solve()

    def test_duplicate_slot_assignment(self):
        self.tr['slots'][1]['point']=self.tr['slots'][0]['point']
        self.solve()
        self.assertEqual(self.layer['opening_windows'],9)

    def test_hidden_and_disputed(self):
        self.tr['slots'][0]['clear']=1
        self.solve({(7,5)})
        self.assertEqual(self.layer['opening_windows'],9)
        self.assertFalse(any(p[0] in (4,5) for p in self.layer['fills'][6]['team']))

    def test_no_colour(self):
        self.rows[25][1,7]=0
        self.solve()
        self.assertEqual(self.layer['opening_windows'],10)

    def test_wrong_ball(self):
        self.rows[17][0,0]=170
        self.solve()
        self.assertEqual(self.layer['opening_windows'],11)
        self.assertFalse(self.layer.get('opening_ball'))

    def test_break(self):
        self.layer['boundaries']=[9]
        self.solve()
        self.assertEqual(self.layer['fills'],{})

    def test_not_rings(self):
        self.tr['opening_mode']='colour'
        self.solve()
        self.assertEqual(self.layer['fills'],{})

    def test_no_credit(self):
        self.layer['analysis_eligible']=True
        with self.assertRaises(ValueError):self.solve()
