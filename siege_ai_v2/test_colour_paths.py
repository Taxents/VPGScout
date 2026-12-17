import unittest
from unittest.mock import patch
import numpy as np
import torch
from .classic_radar import detect
from .colour_paths import solve, corroborate


class Peaks(unittest.TestCase):
    def setUp(self):
        self.peaks=np.zeros((6,11,6,7),dtype=np.uint8)
        for t in range(6):self.peaks[t,2,0]=[80+t,60,205,207,6,205,2]
        self.path={0:[80,60,1,.9],5:[85,60,2,.9]}
        self.occupied=[{} for _ in range(6)]

    def trial(self,cam=None):
        return solve(6,0,5,self.path,self.occupied,self.peaks,cam or {})

    def test_suppressed_disc(self):
        scores=torch.zeros((2,15,128,224))
        scores[:,0]=6
        scores[1,6,60,80]=8
        scores[1,1,62,82]=12
        model=torch.nn.Module()
        model.register_parameter('anchor',torch.nn.Parameter(torch.zeros(1)))
        model.forward=lambda x:scores
        images=np.zeros((2,128,224,3),dtype='uint8')
        batches=[]
        result=detect(model,images,colour_batches=batches)
        self.assertEqual([r[:3] for r in result[1]],[[82,62,1]])
        self.assertEqual(batches[0].shape,(1,11,6,7))
        self.assertEqual(batches[0][0,2,0,:2].tolist(),[80,60])
        with patch('siege_ai_v2.colour_peaks.extract',side_effect=RuntimeError):
            self.assertEqual(detect(model,images,colour_batches=batches),result)
            self.assertFalse(batches)

    def test_wrong_endpoint(self):
        self.assertEqual(self.trial()['ticks'],[1,2,3,4])
        self.peaks[5,2,0,4]=9
        self.assertIsNone(self.trial())

    def test_veto(self):
        self.assertIsNone(self.trial({2:(99,60,.85)}))
        self.occupied[2][4]=(82,60)
        self.assertIsNone(self.trial())

    def test_weak_interior(self):
        self.peaks[1:5]=0
        self.assertIsNone(self.trial())

    def test_staggered(self):
        temp=np.zeros((12,2,8),dtype=np.uint8)
        w=self.trial()
        for i in [2,3]:temp[2*i+1,0]=[80+i,60,0,0,0,0,6,170]
        self.assertEqual(corroborate(w,temp),[2,3])
        self.assertIsNone(corroborate(w,np.roll(temp,1,axis=0)))
        temp[5,1]=temp[5,0]
        self.assertIsNone(corroborate(w,temp))

