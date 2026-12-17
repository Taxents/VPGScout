import unittest
import numpy as np
from .radar_arcs import fragments


class RadarMotion(unittest.TestCase):
    def setUp(self):
        dots=[[30+i,40,245,0,0] for i in range(12)]
        self.rows=[np.array(dots+[[90+3*i,60,0,1,230]]) for i in range(6)]

    def test_selects_motion_only(self):
        matched=fragments(self.rows,[True]*6,set(),[None]*6)
        self.assertEqual(len(matched),6)
        for r in self.rows:r[-1,0]=100
        self.assertFalse(fragments(self.rows,[True]*6,set(),[None]*6))

    def test_cuts_and_ambiguity(self):
        self.assertFalse(fragments(self.rows,[True]*6,{2,4},[None]*6))
        rows=[np.vstack([r,r[-1]]) for r in self.rows]
        self.assertFalse(fragments(rows,[True]*6,set(),[None]*6))
        with self.assertRaises(ValueError):fragments(self.rows,[],set(),[None]*6)
