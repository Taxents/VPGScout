"""Fixed-endpoint sparse smoothing and one-way occupancy constraints."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import anonymous, occupancy
from siege_engine.tracking.timeline import RADAR


class Occupancy(unittest.TestCase):
    def setUp(self):
        track,_ = fixture(24)
        t = np.arange(24)
        track.xy[:,0] = np.column_stack((20.+.5*t, np.full(len(t),30.)))
        track.xy[:,1] = track.xy[:,0]+[0.,.65]
        track.source[:,:2] = RADAR
        track.sigma[:,:2] = 4
        self.path = track.xy[4:19,0].copy()
        self.sd = np.full(15,.7)
        track.xy[4:19,0] = np.nan
        track.source[4:19,0] = 0
        track.sigma[4:19,0] = 0
        self.track = track
        self.reliable = track.direct[:,:22]

    def _result(self):
        return occupancy.refine(self.track,self.reliable,0,3,19,self.path,self.sd)

    def test_sparse_basis_matches_the_normal_equations(self):
        n = len(self.path)
        system = occupancy.projection(n)
        d = np.diff(np.eye(n+2),n=2,axis=0)[:,1:-1]
        normal = np.eye(n)+1.35**2*d.T@d
        np.testing.assert_allclose(normal@system,np.eye(n),atol=2.e-7)
        self.assertFalse(system.flags.writeable)
        with self.assertRaises(ValueError):
            occupancy.projection(24)

    def test_single_measured_neighbour_bounds_the_adjustment(self):
        path,sd = self._result()
        self.assertTrue(np.all(sd>=self.sd))
        self.assertLessEqual(float(np.linalg.norm(path-self.path,axis=1).max()),.35001)
        self.assertLess(float(path[7,1]),29.8)
        np.testing.assert_allclose(path[:,0],self.path[:,0],atol=.00001)

    def test_contested_or_unsupported_neighbours_cannot_move_a_path(self):
        self.reliable[:,1] = False
        self.assertIs(self._result()[0],self.path)
        self.reliable[:,:3] = True
        self.track.xy[:,2] = self.track.xy[:,1]-[0.,1.4]
        self.assertIs(self._result()[0],self.path)
        self.reliable[:,2] = False
        self.track.xy[4:19,1] = self.path
        self.assertIs(self._result()[0],self.path)

    def test_refinement_never_clears_a_previous_crossing(self):
        original = deepcopy(self.track)
        direct = original.direct
        with patch.object(anonymous,'refine_occupancy',lambda a,b,c,d,e,p,q:(p,q)):
            anonymous.complete(original)
        refined = anonymous.complete(self.track)
        np.testing.assert_array_equal(original.xy[direct],refined.xy[direct])
        np.testing.assert_array_equal(original.source,refined.source)
        self.assertTrue(np.all(refined.disputes&original.disputes==original.disputes))
        self.assertTrue(np.all(refined.disputes[4:19]&1))
        self.assertTrue(np.all(refined.sigma>=original.sigma))
        self.assertEqual(refined.summary()['player_jumps'],0)
        self.assertGreater(float(np.max(abs(original.xy[4:19,0]-refined.xy[4:19,0]))),.05)


if __name__ == '__main__':
    unittest.main()
