import unittest
import numpy as np
from .fragment_motion import join


class Motion(unittest.TestCase):
    def setUp(self):
        self.raw=[np.zeros((0,13),dtype=np.uint8) for _ in range(12)]
        self.live=[True]*12
        self.frames=[[[[30+i,50,int(i>=7),220]] if i<4 or i>=7 else [],[]] for i in range(12)]

    def links(self,cuts=(),**kwargs):
        return join(dict(frames=self.frames,**kwargs),self.raw,self.live,set(cuts))

    def test_interpolate_without_mutation(self):
        w,=self.links()
        self.assertEqual(w['points'],[[34,50],[35,50],[36,50]])
        self.assertEqual(self.frames[5],[[],[]])
        self.assertFalse(self.links(contrast=[w]))

    def test_no_guessing(self):
        self.assertFalse(self.links({6}))
        self.live[5]=False
        self.assertFalse(self.links())
        self.live[5]=True
        self.frames[5][0].append([34,51,2,190])
        self.assertFalse(self.links())
        self.frames[5][0].clear()
        for i in range(7,12):self.frames[i][0].append([31+i,50,3,200])
        self.assertFalse(self.links())

    def test_disagreeing_colours(self):
        for i in range(12):
            if not self.frames[i][0]:continue
            x,y,key,q=self.frames[i][0][0]
            self.raw[i]=np.array([[x,y,q,0,0,0,key+1,200,0,0,0,0,0]],dtype=np.uint8)
        self.assertFalse(self.links())


    def test_longer_gap_requires_unique_exit(self):
        self.frames=[[[[30+i,50,int(i>=10),220]] if i<4 or i>=10 else [],[]] for i in range(14)]
        self.live=[True]*14
        self.raw=[np.zeros((0,13),dtype=np.uint8) for _ in self.live]
        w,=self.links()
        self.assertEqual(len(w['points']),6)
        for t in range(9,14):self.frames[t][0].append([30+t,56,9,210])
        self.assertFalse(self.links())

    def test_extended_gap_requires_corroboration(self):
        self.frames=[[[[30+i,50,int(i>=11),220]] if i<4 or i>=11 else [],[]] for i in range(14)]
        self.live=[True]*14
        self.raw=[np.zeros((0,13),dtype=np.uint8) for _ in self.live]
        self.assertFalse(self.links())
        for t in (6,9):self.raw[t]=np.array([[30+t,50,100]+[0]*10],dtype=np.uint8)
        self.assertEqual(len(self.links()),1)

