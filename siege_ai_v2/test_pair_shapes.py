from unittest import TestCase
import numpy as np
from .pair_shapes import agreement,match,supported


class PairedShapeTests(TestCase):
    def setUp(self):
        rng=np.random.default_rng(411)
        self.left=[]
        self.right=[]
        for _ in range(60):
            xy=rng.integers(18,108,size=(12,2))
            own=np.repeat([255,0],6)
            self.left.append(np.column_stack((xy,own,255-own)))
            self.right.append(np.column_stack((xy+[1,-3],255-own,own)))

    def test_correct_alignment(self):
        hit=agreement(self.left,self.right,[-1,3])
        self.assertTrue(supported(hit))
        self.assertEqual(len(hit['rows']),60)
        for a,b in hit['rows']:
            for x,y,u,v in a+b:self.assertEqual((x,y),(u,v))

    def test_duplicate_feed_and_delay(self):
        self.assertFalse(supported(agreement(self.left,self.left,[0,0])))
        self.assertFalse(supported(agreement(self.left,self.right[9:]+self.right[:9],[-1,3])))
        self.assertFalse(supported(agreement(self.left[:1]*60,self.right[:1]*60,[-1,3])))

    def test_crowding_and_count(self):
        a=np.array([[10,10],[11,10]])
        self.assertEqual(match(a,np.array([[10.5,10]]),[0,0]),[])
        b=np.arange(24).reshape(-1,2)*4
        self.assertEqual(match(b,b,[0,0]),[])
        with self.assertRaises(ValueError):agreement(self.left,self.right[:-1],[0,0])
