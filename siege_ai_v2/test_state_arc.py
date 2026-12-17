import unittest
import numpy as np
from .state_arc import fit,seam
from .state_geometry import Pose


class FlightPath(unittest.TestCase):
    def setUp(self):
        ticks=self.ticks=np.arange(12)
        s=ticks/6
        self.xy=np.c_[18+10*s,37-4*s]
        self.z=1+8*s-4.25*s**2
        cams=[Pose(np.array([25+t,36.]),.08,.0006,.58,.5) for t in s]
        self.centres=np.array([cam.centre for cam in cams])
        self.ground=np.array([c.ground(c.project(np.r_[p,h])) for c,p,h in zip(cams,self.xy,self.z)])

    def test_incoming_depth(self):
        radar=self.xy.copy()
        radar[:8]=np.nan
        p,h,g,_,_=fit(self.ticks,self.ground,self.centres,radar)
        np.testing.assert_allclose(p,self.xy,atol=.001)
        np.testing.assert_allclose(h,self.z,atol=.001)
        self.assertAlmostEqual(g,8.5)

    def test_reject_short_radar_baseline(self):
        radar=self.xy.copy()
        radar[:10]=np.nan
        self.assertIsNone(fit(self.ticks,self.ground,self.centres,radar))

    def test_reject_contact_mid_flight(self):
        self.ground[5:,0]+=9
        self.assertIsNone(fit(self.ticks,self.ground,self.centres,self.xy))

    def test_keep_interior_and_observations(self):
        fs=[dict(live=True,cut=False,ball=[30+i,50,1]) for i in range(10)]
        props={i:[30+i,62] for i in range(2,8)}
        changes=seam(fs,2,7,props)
        self.assertEqual(set(changes),{2,3,6,7})
        self.assertLess(changes[2][1],62)
        self.assertEqual(fs[1]['ball'],[31,50,1])
