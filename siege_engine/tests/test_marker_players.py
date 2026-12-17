"""Exposure, collision and ownership controls for auxiliary marker admission."""
from copy import deepcopy
import unittest

import numpy as np

from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import kits, marker_players
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    CAMERA, CAMERA_OK, CUT, ESTIMATE, ORIGIN, PHASE, RADAR, RESTART, SCALE, STOP,
)


def scene(*,inside=False):
    """Five calibrated moving trajectories and a missing two-tick observation."""
    n=45
    x,o=fixture(n)
    x.camera[:]=[52.5,34.,.084,.62,.0012,.43]
    x.flags|=CAMERA_OK
    o.pts[:]=np.arange(5*n)
    o.glyphs=np.zeros((n,16,4),np.uint8)
    ticks=np.arange(n)
    for k in range(5):
        h=np.column_stack([90+ticks,np.full(n,34+15*k)])
        o.glyphs[:,k,:2]=h
        o.glyphs[:,k,2:]=[0,163]
        x.xy[:,k]=(h-ORIGIN)*SCALE
        x.source[:,k]=CAMERA
        x.sigma[:,k]=6
    target=np.column_stack([ticks+(92 if inside else 18),np.full(n,55)])
    x.xy[:,11]=(target-ORIGIN)*SCALE
    x.source[:,11]=RADAR
    x.sigma[:,11]=5
    o.radar[:,0,:2]=target
    o.radar[:,0,3]=240
    missing=slice(20,22)
    o.radar[missing,0]=0
    o.glyphs[missing,5,:2]=target[missing]
    o.glyphs[missing,5,2:]=[1,161]
    x.xy[missing,11]=np.nan
    x.source[missing,11]=0
    x.sigma[missing,11]=0
    return x,o


class PhysicalMarkers(unittest.TestCase):
    def test_fill_only_measured_and_unoccupied_points(self):
        x,o=scene()
        prior=deepcopy(x)
        before=o.glyphs.copy()
        self.assertEqual(marker_players.recover(x,o,None),2)
        np.testing.assert_array_equal(x.xy[prior.supported],prior.xy[prior.supported])
        np.testing.assert_array_equal(x.source[prior.supported],prior.source[prior.supported])
        np.testing.assert_array_equal(x.flags,prior.flags)
        np.testing.assert_array_equal(o.glyphs,before)
        self.assertTrue((x.source[20:22,11]==RADAR).all())
        self.assertTrue(((x.disputes[20:22]>>11)&1).all())
        np.testing.assert_allclose(x.xy[20:22,11],(o.glyphs[20:22,5,:2]-ORIGIN)*SCALE,atol=.001)
        self.assertEqual(marker_players.recover(x,o,None),0)
        self.assertEqual(x.summary()["player_jumps"],0)

    def test_missing_sensor_and_official_quarantine(self):
        x,o=scene()
        a=kits.Appearance(o)
        a.withheld=np.zeros((len(x.pts),22),bool)
        a.withheld[20:22,11]=True
        self.assertEqual(marker_players.recover(x,o,a),0)
        a.withheld=None
        slots=np.array([20,21])
        pos=(o.glyphs[slots,5,:2]-ORIGIN)*SCALE
        a.objections=(slots,pos,np.zeros(2,np.int8))
        self.assertEqual(marker_players.recover(x,o,a),0)
        o.glyphs=None
        self.assertEqual(marker_players.recover(x,o,None),0)

    def test_phase_and_hud_disagreements_never_cross_a_seam(self):
        for state in (CUT,PHASE,RESTART,STOP,"ticker","formation"):
            with self.subTest(state=state):
                x,o=scene()
                if state=="ticker": x.meta["misregistered_hud"]=[[20,22]]
                elif state=="formation": x.meta["formation_resets"]=[[19,20,23]]
                else: x.flags[21]|=state
                self.assertEqual(marker_players.recover(x,o,None),0)

    def test_real_clock_must_outperform_an_adjacent_alignment(self):
        for shift in (-4,-1,1,6):
            with self.subTest(shift=shift):
                x,o=scene()
                o.glyphs=np.roll(o.glyphs,shift,axis=0)
                self.assertEqual(marker_players.recover(x,o,None),0)
        x,o=scene()
        x.xy[:,:5]=x.xy[0,:5]
        o.glyphs[:,:5]=o.glyphs[0,:5]
        self.assertEqual(marker_players.recover(x,o,None),0)

    def test_occupied_raw_or_estimated_location_is_not_reused(self):
        for state in ("opponent","own","estimate","ball","fork","alternative"):
            with self.subTest(state=state):
                x,o=scene()
                loc=(o.glyphs[20:22,5,:2]-ORIGIN)*SCALE
                if state=="opponent":
                    x.xy[20:22,6]=loc
                    x.source[20:22,6]=CAMERA
                if state=="own":
                    x.xy[20:22,12]=loc
                    x.source[20:22,12]=RADAR
                if state=="estimate":
                    x.xy[20:22,11]=loc
                    x.source[20:22,11]=ESTIMATE
                if state=="ball":
                    o.radar[20:22,3,:2]=o.glyphs[20:22,5,:2]
                    o.radar[20:22,3,4]=255
                if state=="fork":
                    o.glyphs[20:22,6]=o.glyphs[20:22,5]
                    o.glyphs[20:22,6,0]+=1
                if state=="alternative":
                    x.xy[:20,12]=x.xy[:20,11]+[0.,1.4]
                    x.source[:20,12]=CAMERA
                self.assertEqual(marker_players.recover(x,o,None),0)

    def test_unreliable_endpoints_cannot_start_a_route(self):
        for state in ("contested","velocity","timing","hidden"):
            with self.subTest(state=state):
                x,o=scene()
                if state=="contested": x.disputes[[19,22]]|=1<<11
                if state=="velocity": x.disputes[[18,23]]|=1<<11
                if state=="timing": x.disputes[:]|=31
                if state=="hidden": x.disputes[20:22]|=1<<11
                self.assertEqual(marker_players.recover(x,o,None),0)

    def test_adjacent_rival_estimate_reserves_a_tackle(self):
        x,o=scene()
        x.source[[19,22],5]=ESTIMATE
        x.xy[[19,22],5]=(o.glyphs[20:22,5,:2]-ORIGIN)*SCALE+[.4,.2]
        self.assertEqual(marker_players.recover(x,o,None),0)

    def test_no_propagation_through_an_estimate(self):
        x,o=scene()
        x.source[[19,22],11]=ESTIMATE
        self.assertEqual(marker_players.recover(x,o,None),0)

    def test_visible_foot_has_priority_and_requires_a_known_shirt(self):
        x,o=scene(inside=True)
        a=kits.Appearance(o)
        self.assertEqual(marker_players.recover(x,o,a),0)
        at=np.array([20,21])
        pos=(o.glyphs[at,5,:2]-ORIGIN)*SCALE+[.4,.15]
        o.bodies[at,0,:2]=project(pos,np.zeros(len(at)),x.pose(at))
        o.bodies[at,0,2:4]=[32.,.9]
        a.side[at,0]=0
        self.assertEqual(marker_players.recover(x,o,a),0)
        a.side[at,0]=1
        self.assertEqual(marker_players.recover(x,o,a),2)
        self.assertTrue((x.source[at,11]==CAMERA).all())
        np.testing.assert_allclose(x.xy[at,11],pos,atol=.001)
        self.assertTrue(((x.disputes[at]>>11)&1).all())


if __name__=="__main__":
    unittest.main()
