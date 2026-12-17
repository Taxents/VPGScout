"""The chosen ball model, clock, and peak index must be identical for depth."""
import unittest
from unittest.mock import Mock

import numpy as np

from siege_engine.vision.depth_readout import Shadows
from siege_engine.vision.observations import Observations


class ShadowVote(unittest.TestCase):
    def test_partial_and_full_opening_selections(self):
        for dark in (True,False):
            out=Observations.empty(104,9,(1,90000))
            out.live[:]=True
            out.live[5]=False
            out.pts[:]=np.arange(45)*3000
            out.pts[17]=np.iinfo(np.int64).min
            out.ball[2::5,1,:3]=[260,236,.8]
            out.seal_shadows=Mock()
            reader=Shadows(9)
            sample=np.empty((2,3,8,6,4),np.float32)
            sample[0]=10.
            sample[1]=27.
            reader.add(np.array([0,2,3]),sample,False)
            sample[0]+=1
            sample[1]+=1
            reader.add(np.array([4,5,6]),sample,False)
            sample.fill(31.)
            reader.add(np.array([7,8]),sample[:1,:2],True)
            reader.finish(out,dark)
            np.testing.assert_array_equal(out.ball_shadows[:,1,0,0],
                     [27,0,27,0,28,0,28,31,31] if dark else [10,0,10,0,11,0,11,31,31])
            self.assertFalse(out.ball_shadows[:,[0,2,3,4,5,6,7]].any())
            self.assertEqual(out.meta["ball_shadows"]["reader"],"turf-shadow-v1")
            out.seal_shadows.assert_called_once()
            self.assertFalse(reader.opening)

    def test_opening_cannot_collapse_or_overlap(self):
        reader=Shadows(4)
        sample=np.zeros((2,2,8,6,4),np.float32)
        for indices,values,decided in (([0,0],sample,False),([-1,1],sample,False),
                                     ([0,4],sample,False),([0,1],sample,True),
                                     ([0,1],sample[:1],False),([0,1],sample.astype(float),False)):
            with self.assertRaises(ValueError):
                reader.add(np.array(indices),values,decided)
        reader.add(np.array([0,1]),sample,False)
        with self.assertRaises(ValueError):
            reader.add(np.array([1,2]),sample[:1],True)
