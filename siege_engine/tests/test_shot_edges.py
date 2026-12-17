"""Shot-edge optical controls and non-displacing evidence checks."""
from copy import deepcopy
import unittest

import numpy as np

from siege_engine.scouting.attribution import tracklets
from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import anonymous, kits, shot_edges, solver
from siege_engine.tracking.ball import ground
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP,
)


class OpticalEdges(unittest.TestCase):
    def setUp(self):
        x,o=fixture(20)
        x.camera[:5]=[52.5,34.,.084,.62,.0012,.43]
        x.flags[:5]|=CAMERA_OK
        x.flags[15]|=CUT
        o.motion=np.zeros((20,4),np.float32)
        o.motion[:]=[0.,0.,30.,.55]
        points=np.array([[180.,190.],[220.,350.],[410.,130.],[460.,320.],
                         [600.,230.],[650.,385.],[740.,280.],[801.,265.]])
        o.bodies[:,:8,:2]=points
        o.bodies[:,:8,2:4]=[30.,.9]
        o.bodies[:,:8,0]+=np.arange(20)[:,None]*5
        uv=ground(o.bodies[:5,:8,:2],x.camera[:5,None,:])
        o.radar[:5,:8,:2]=np.rint(uv/SCALE+ORIGIN)
        o.radar[:5,:4,2]=241
        o.radar[:5,4:8,3]=240
        self.x,self.o=x,o

    def test_motion_needs_anchor_and_never_uses_last_inference_as_start(self):
        x,o=self.x,self.o
        before=x.camera.copy()
        mask=shot_edges.extend(x,o)
        np.testing.assert_array_equal(np.flatnonzero(mask),np.arange(5,15))
        np.testing.assert_array_equal(x.camera[:5],before[:5])
        self.assertTrue(np.all(x.camera[mask,3]>1.5))
        self.assertTrue(np.all(x.flags[mask]&CAMERA_OK))
        self.assertFalse(shot_edges.extend(x,o).any())

    def test_hud_quarantine_and_dissolve_cut(self):
        x,o=self.x,self.o
        x.meta['misregistered_hud']=[[4,7]]
        self.assertFalse(shot_edges.extend(x,o).any())
        del x.meta['misregistered_hud']
        x.flags[9]|=CUT
        np.testing.assert_array_equal(np.flatnonzero(shot_edges.extend(x,o)),np.arange(5,9))

    def test_failed_closure_and_frozen_recording_rejected(self):
        x,o=self.x,self.o
        x.camera[9]=x.camera[0]
        x.camera[9,0]+=5
        x.flags[9]|=CAMERA_OK
        self.assertFalse(shot_edges.extend(x,o).any())
        x.camera[9]=np.nan
        x.flags[9]=LIVE
        o.bodies[5:]=o.bodies[4]
        self.assertFalse(shot_edges.extend(x,o).any())

    def test_hud_contradiction_and_missing_flow_break_propagation(self):
        x,o=self.x,self.o
        o.radar[6,:8]=o.radar[0,:8]
        o.radar[6,:8,0]+=35
        np.testing.assert_array_equal(np.flatnonzero(shot_edges.extend(x,o)),[5])
        x.camera[5]=np.nan
        x.flags[5]=LIVE
        o.motion[5]=0
        self.assertFalse(shot_edges.extend(x,o).any())

    def test_backwards_registration_requires_observed_steps(self):
        x,o=self.x,self.o
        x.camera[:]=x.camera[::-1].copy()
        x.flags[:]=x.flags[::-1].copy()
        x.flags[4]=LIVE
        x.flags[8]|=CUT
        o.radar[:]=o.radar[::-1].copy()
        o.bodies[:]=o.bodies[::-1].copy()
        np.testing.assert_array_equal(np.flatnonzero(shot_edges.extend(x,o)),np.arange(8,15))


    def _anchor(self):
        x,o=self.x,self.o
        x.xy[:5,0]=ground(o.bodies[:5,0,:2],x.camera[:5])
        x.source[:5,0]=CAMERA
        x.sigma[:5,0]=7
        model=kits.Appearance(o)
        model.side[:,0]=0
        return model

    def test_terminal_measurements_are_disputed_and_leave_primary_evidence_fixed(self):
        x,o=self.x,self.o
        appearance=self._anchor()
        x.source[:,22]=RADAR
        x.xy[:,22]=[43.,24.]
        x.sigma[:,22]=6
        anonymous.complete(x)
        before=deepcopy(x)
        self.assertTrue(np.all(x.source[5:10,0]==ESTIMATE))
        self.assertEqual(shot_edges.recover(x,o,appearance),10)
        for key in ("xy","sigma","source"):
            np.testing.assert_array_equal(getattr(x,key)[before.direct],getattr(before,key)[before.direct])
        self.assertTrue(np.all(x.source[5:15,0]==CAMERA))
        self.assertTrue(np.all(x.sigma[5:15,0]>=16))
        self.assertTrue(np.all(x.disputes[5:15]&1))
        self.assertTrue(np.all(tracklets(x)[5:15,0]<0))
        self.assertFalse(any(r[0]==0 for r in x.repairs))
        self.assertEqual(shot_edges.recover(x,o,appearance),0)
        self.assertEqual(x.summary()["player_jumps"],0)
        repaired=solver.preserve_prefix(deepcopy(before),x,8)
        self.assertEqual(repaired.meta["pose_ticks"],8)
        np.testing.assert_array_equal(repaired.xy[:8],x.xy[:8])
        np.testing.assert_array_equal(repaired.xy[8:],before.xy[8:])

    def test_a_nearby_hud_or_later_primary_slot_vetoes_addition(self):
        x,o=self.x,self.o
        model=self._anchor()
        o.radar[5:10,0]=o.radar[4,0]
        self.assertEqual(shot_edges.recover(x,o,model),0)
        self.assertTrue(np.isnan(x.camera[5:]).all())
        o.radar[5:10,0]=0
        x.source[12,0]=RADAR
        x.xy[12,0]=x.xy[4,0]
        self.assertEqual(shot_edges.recover(x,o,model),0)
        self.assertFalse((x.flags[5:]&CAMERA_OK).any())

    def test_nonfinite_motion_unknown_shirt_and_singleton_retract_pose(self):
        x,o=self.x,self.o
        model=self._anchor()
        self.assertEqual(shot_edges.recover(x,o,kits.Appearance(o)),0)
        o.motion[6,0]=np.nan
        self.assertEqual(shot_edges.recover(x,o,model),0)
        self.assertTrue(np.isnan(x.camera[5:]).all())
        self.assertFalse((x.flags[5:]&CAMERA_OK).any())

    def test_every_restart_phase_boundary_ends_the_track(self):
        for state in (STOP,RESTART,PHASE):
            with self.subTest(state=state):
                x,o=deepcopy(self.x),self.o
                x.flags[8:12]|=state
                np.testing.assert_array_equal(np.flatnonzero(shot_edges.extend(x,o)),[5,6,7])

    def test_keeper_colour_only_applies_in_the_original_teams_box(self):
        model=kits.Appearance(self.o)
        model.boxes[5,:4]=[1,2,4,8]
        model.boxes[6,:4]=[1,2,4,8]
        points=np.full((*model.side.shape,2),np.nan)
        points[5,:4]=[[5.,34.],[98.,34.],[5.,34.],[98.,34.]]
        points[6,:4]=[[95.,34.],[98.,65.],[5.,4.],[12.,34.]]
        result=model.project(points,np.arange(len(self.x.pts))>=5)
        np.testing.assert_array_equal(result[5,:4],[0,0,1,1])
        np.testing.assert_array_equal(result[6,:4],[-1,-1,-1,-1])
        self.assertTrue((model.side<0).all())


if __name__=="__main__":
    unittest.main()
