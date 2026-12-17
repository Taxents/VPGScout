import unittest
import numpy as np
from .state_smoother import interpolate, crowds, learn
from .state_geometry import Pose
from .state_release import fit_launch


class ReconstructionTests(unittest.TestCase):
    def test_constant_speed(self):
        line,bend=interpolate(np.zeros(2),np.array([6,3]),np.array([1,.5]),np.array([1,.5]),6)
        np.testing.assert_allclose(line[2],[3,1.5])
        np.testing.assert_allclose(bend,0)

    def test_exit_changes_earlier_position(self):
        start=np.zeros(2)
        end=np.array([6.,0])
        line,bend=interpolate(start,end,np.array([1.,1]),np.array([1.,-1]),6)
        np.testing.assert_allclose(line[2]+bend[2],[3.,1.5])
        _,flat=interpolate(start,end,np.array([1.,1]),np.array([1.,1]),6)
        self.assertAlmostEqual(flat[2,1],0)

    def test_cuts_and_stops_excluded(self):
        x=np.zeros((1000,23,2))
        frames=[dict(live=True,cut=True) for _ in x]
        self.assertEqual(learn(x,frames,False,4),({},{}))
        frames=[dict(live=True,cut=False,stop=True) for _ in x]
        self.assertEqual(learn(x,frames,True,4),({},{}))

    def test_crossing_between_ticks(self):
        path=np.array([[0.,0.],[2.,0.]])
        self.assertTrue(crowds(path,path[::-1,None]))
        self.assertFalse(crowds(path,path[::-1,None]+[0.,1.]))

    def test_recover_synthetic_flight(self):
        camera=Pose(np.array([35.,34.]),.08,.0006,.58,.5)
        origin=np.array([28.,31.])
        target=np.array([52.,35.])
        samples=[]
        for t in np.arange(0,1.6,.1):
            xy=origin+(target-origin)*t/2
            z=3*(1-t/2)+5*t*(2-t)
            samples.append((t,camera,camera.project(np.r_[xy,z])))
        np.testing.assert_allclose(fit_launch(samples,target,2.,origin),[28,31,3,10],atol=.001)
