from unittest import TestCase
import numpy as np
from .marker_witness import aligned,timing,support,refine


class WitnessTest(TestCase):
    def setUp(self):
        self.rows=[np.array([[20+i,35,230,0,0,0,6,210],[120-i,45,230,0,0,0,8,210]],np.uint8)
                   for i in range(60)]
        self.tr=dict(fps=6,frames=[dict(team=[[6,20+i,35,0,.9],[8,120-i,45,1,.9]]) for i in range(60)])
        self.span=dict(key=(6,0),left=18,right=30,end_segment=2,method='paired radar')
        self.layer=dict(analysis_eligible=False,fills={i:dict(team=[[6,20+i,35,0,0]]) for i in range(19,30)})

    def test_timing(self):
        self.assertTrue(aligned(timing(self.tr,self.rows),18,30))
        for n in (-9,9):
            self.assertFalse(aligned(timing(self.tr,self.rows[n:]+self.rows[:n]),18,30))

    def test_contradiction_or_long_absence(self):
        self.assertEqual(len(support(self.span,self.layer,self.rows)),11)
        self.rows[23][0,6]=5
        self.assertFalse(support(self.span,self.layer,self.rows))
        for i in range(22,26):self.rows[i]=np.empty((0,8),np.uint8)
        self.assertFalse(support(self.span,self.layer,self.rows))

    def test_duplicate_colour_and_invalid_inputs(self):
        self.rows[22][1,6]=6
        self.assertFalse(support(self.span,self.layer,self.rows))
        with self.assertRaises(ValueError):refine(self.tr,self.layer,[],self.rows,[],set())
        with self.assertRaises(ValueError):refine(self.tr,{},self.rows*2,self.rows,[],set())

