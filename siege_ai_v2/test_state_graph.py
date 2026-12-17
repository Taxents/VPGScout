import unittest
import numpy as np
from .state_graph import slow_deep


class MotionContext(unittest.TestCase):
    def test_goal_area_requires_low_speed_on_both_ends(self):
        track=np.array([[8.,34.],[8.2,34.1],[8.2,34.],[8.4,34.]])
        self.assertTrue(slow_deep(track))
        self.assertTrue(slow_deep([105,68]-track))
        self.assertFalse(slow_deep(track+[30,0]))
        self.assertFalse(slow_deep(track+[0,17]))
        track[2,0]+=1
        self.assertFalse(slow_deep(track))
        track[2,0]=np.nan
        self.assertFalse(slow_deep(track))
