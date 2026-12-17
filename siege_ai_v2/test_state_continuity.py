from unittest import TestCase
import numpy as np
from .state_geometry import METRES,ORIGIN
from .state_fade_ball import fit,altitude
from .state_tracklets import bracket,evidence_ticks
from .state_contact_motion import fit as contact
from .state_flag_setup import outside


class Continuity(TestCase):
    def test_ballistic_rays(self):
        left,right=[32.,55.,1],[53.,64.,4]
        views=[]
        c=np.array([35.,112.,39.])
        for i,p in enumerate(np.linspace(left[:2],right[:2],31)):
            xy=(p-ORIGIN)*METRES
            z=4.9*(i/30)*(1-i/30)
            ground=xy+z*(xy-c[:2])/(c[2]-z)
            views.append([c.tolist(),[[*ground,.95]]])
        path,model=fit(left,right,views,None)
        self.assertAlmostEqual(path[15][2],1.225,places=3)
        self.assertEqual(model['gravity'],[9.8])
        for i in range(10,18):views[i][1].clear()
        self.assertIsNone(fit(left,right,views,None))

    def test_rebound_requires_two_arcs(self):
        time=np.arange(31)/30
        z=np.where(time<.4,2*(1-time/.4)+4.9*time*(.4-time),
                   2*(time-.4)/.6+4.9*(time-.4)*(1-time))
        path,g,k=altitude(time,z,2)
        self.assertEqual(k,12)
        np.testing.assert_allclose(z,path,atol=.001)
        self.assertEqual(len(g),2)

    def test_contact_requires_peaks(self):
        a,b=[105.,55.,4],[110.,62.,4]
        pts=[[[*((p-ORIGIN)*METRES),.95]] for p in np.linspace(a[:2],b[:2],11)[1:-1]]
        self.assertEqual(len(contact(a,b,pts)),11)
        self.assertIsNone(contact(a,b,[[]]*9))
        self.assertIsNone(contact(a,[150.,62.,4],pts))

    def test_outside_goal_line(self):
        body=[713,472,48,.85,25,30,75]
        self.assertTrue(outside([[[587,42,655,469]],body]))
        self.assertFalse(outside([[[687,42,755,469]],body]))

    def test_bracketing_checks_cuts_and_crossing(self):
        path=np.zeros((8,22,2))
        path[:,:,0]=np.arange(22)*4
        weak=np.ones((6,22),bool)
        proof={}
        bracket(path,weak,proof,{2:[-1,6]},True)
        self.assertFalse(proof)
        bracket(path,weak,proof,{2:[-1,6]},False)
        self.assertEqual(evidence_ticks(100,2,proof[3,2],proof),[99,106])
        path[3,3]=path[3,2]
        proof.clear()
        bracket(path,weak,proof,{2:[-1,6]},False)
        self.assertFalse(proof)
