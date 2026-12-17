import unittest
import numpy as np
from .selected_context import context,follow


class SingleAnchor(unittest.TestCase):
    def setUp(self):
        self.frames=[[[[50+i,50,1,200]]+[[20+k*10,90,k,198] for k in range(2,9)],[]] for i in range(45)]
        self.raw=[np.array([[50+i,50,200,0,0,0,6,200]]) for i in range(45)]
        self.h=dict(i=22,key=1,anchors=4,hud=0,projected=[72,50],error=0)
        self.selected=dict(sightings=[self.h],colour=6,hud=[0],analysis_eligible=False)

    def spans(self,cuts=()):
        return [(w['first'],w['last']) for w in context(self.selected,self.frames,self.raw,cuts)]

    def test_limit_and_cuts(self):
        self.assertEqual(self.spans(),[(4,40)])
        self.assertEqual(self.spans({18,26}),[(19,25)])
        self.assertEqual(self.spans({22}),[])
        self.assertEqual(self.spans({20,25}),[])

    def test_no_skipping(self):
        self.raw[24][0,6]=5
        self.frames[20][0][0][3]=0
        self.assertEqual(self.spans(),[])
        self.frames[20][0][0][3]=200
        self.assertEqual(self.spans(),[(4,23)])
        self.frames[17][0][0][2]=12
        self.assertEqual(self.spans(),[(18,23)])

    def test_ambiguity_even_if_filtered_out(self):
        self.raw[25]=np.vstack([self.raw[25],[78,50,170,0,0,0,6,180]])
        self.raw[15]=np.vstack([self.raw[15],[66,51,170,0,0,0,4,180]])
        self.assertEqual(self.spans(),[(16,24)])

    def test_disagreeing_sighting(self):
        self.selected['sightings'].append(dict(self.h,i=27,key=9,projected=[77,50]))
        self.assertEqual(self.spans(),[(4,26)])

    def test_guardrails(self):
        self.h['anchors']=3
        self.assertFalse(self.spans())
        self.h['anchors']=4
        self.h['error']=1.5
        self.assertFalse(self.spans())
        with self.assertRaises(ValueError):list(follow(self.h,6,self.frames,self.raw,(),0))
        self.selected['analysis_eligible']=True
        with self.assertRaises(ValueError):self.spans()
