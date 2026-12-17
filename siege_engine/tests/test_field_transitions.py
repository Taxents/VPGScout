"""Control camera dissolves, role ambiguity and player identity transitions."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.scouting.attribution import tracklets
from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import anonymous, exterior, field, formations, geometry, keepers, players
from siege_engine.tracking.timeline import BRIDGE, CAMERA, CUT, ESTIMATE, LIVE, RADAR


class Adapter(unittest.TestCase):
    def setUp(self):
        if field.native() is None:
            self.skipTest("build the native solver to compare both adapters")

    def test_bad_layout_fails_before_read(self):
        x,o=fixture(6)
        o.radar=o.radar[:,:12]
        with self.assertRaises(ValueError):
            field.camera(o,np.ones((6,3)),x.live,x.boundaries)

    def test_registered_shots_and_fused_rows_equal_portable(self):
        x,o=fixture(16)
        y,_=fixture(16)
        points=np.array([[180.,190.],[220.,350.],[410.,130.],[460.,320.],
                         [600.,230.],[650.,385.],[740.,280.],[801.,265.]])
        o.bodies[:,:8,:2]=points
        o.bodies[:,:8,3]=.91
        xy=geometry.rays(points)*.0845+[52.5,34.]
        from siege_engine.tracking.timeline import ORIGIN, SCALE
        o.radar[:,:8,:2]=np.rint(xy/SCALE+ORIGIN)
        o.radar[:,:4,2]=241
        o.radar[:,4:8,3]=242
        x.flags[7]=y.flags[7]=0
        geometry.register(x,o)
        native=list(players.field_rows(x,o))
        with patch.object(field,'native',return_value=None):
            geometry.register(y,o)
            portable=list(players.field_rows(y,o))
        self.assertTrue(np.isfinite(x.camera[0]).all())
        np.testing.assert_array_equal(x.camera,y.camera)
        np.testing.assert_array_equal(x.flags,y.flags)
        self.assertIsNone(native[7])
        for i in np.flatnonzero(x.live):
            for side in (0,1):
                np.testing.assert_array_equal(native[i][side],portable[i][side])


def two_setups():
    x,o=fixture(18)
    m=np.arange(20)
    o.radar[:,:20,0]=35+m%5*7
    o.radar[:,:20,1]=26+m//5*14
    o.radar[:,:10,2]=244
    o.radar[:,10:20,3]=244
    o.radar[8:11]=0
    o.radar[11:,:20,0]+=92
    o.bodies[:,:16,3]=.82
    o.bodies[8:11,:28,3]=.82
    return x,o


class Formation(unittest.TestCase):
    def test_confirmed_formation_jump_preserves_clock_and_live(self):
        x,o=two_setups()
        live=x.live.copy()
        pts=x.pts.copy()
        self.assertEqual(formations.detect(x,o),[[8,11,11]])
        intervals=formations.apply(x,o)
        np.testing.assert_array_equal(x.pts,pts)
        np.testing.assert_array_equal(x.live,live)
        self.assertEqual(intervals, [[8,11,11]])
        self.assertEqual(intervals, x.meta['formation_resets'])
        self.assertEqual(int(x.flags[11]),LIVE|CUT)
        self.assertTrue(np.all(x.disputes[8:11]==(1<<22)-1))

    def test_ignore_hud_jump_alone_and_existing_cuts(self):
        x,o=two_setups()
        o.bodies[8:11,16:]=0
        self.assertFalse(formations.detect(x,o))
        x,o=two_setups()
        x.flags[9]|=CUT
        self.assertFalse(formations.detect(x,o))
        x,o=two_setups()
        o.radar[11:,:20,0]-=92
        self.assertFalse(formations.detect(x,o))

    def test_remove_unmatched_fade_body_and_duplicate(self):
        row=np.array([[15.,12.,.9,4,0],[22.,35.,.9,4,0],[83.,21.,.9,4,0]])
        rows=[(row.copy(),row[:0].copy()) for _ in range(8)]
        rows[3]=(np.vstack((row,[15.3,12.5,.9,4,0],[95.,20.,.9,4,0])),row[:0])
        formations.remove_ghosts(rows,[(3,4,5)])
        np.testing.assert_array_equal(rows[3][0],row[1:])
        np.testing.assert_array_equal(rows[4][0],row)

    def test_keeper_needs_a_repeated_and_isolated_trajectory(self):
        x,o=fixture(44)
        o.radar[:,0]=[22,64,244,6,0]
        o.radar[:,1]=[202,64,0,234,0]
        mask=keepers.protected_glyphs(x,o.radar)
        self.assertTrue(mask[4:40,:2].all())
        o.radar[20,2]=[22,66,2,232,0]
        o.radar[23,0]=[22,64,195,6,0]
        mask=keepers.protected_glyphs(x,o.radar)
        self.assertFalse(mask[20,0])
        self.assertFalse(mask[23,0])
        x.flags[30]|=CUT
        self.assertFalse(keepers.protected_glyphs(x,o.radar)[30,0])


class Kickers(unittest.TestCase):
    def setUp(self):
        x,o=fixture(18)
        x.flags[3]|=CUT
        x.camera[:,3]=.8
        x.meta['formation_resets']=[[2,3,4]]
        o.markers=np.zeros_like(o.bodies)
        o.markers[6:14,0,2:4]=[4,.9]
        o.bodies[6:14,0,3]=.9
        o.edge_ball=np.zeros((18,6,3),np.float32)
        o.edge_ball[4:10,0]=[208,118,.95]
        self.x,self.o=x,o
        self.xy=np.full((18,32,2),np.nan)
        self.xy[6:14,0]=np.array([[102,72],[102,72],[102.5,72],[103.2,71.8],
                                   [104.,71.],[104.,70.],[104.2,68.5],[104.2,67.1]])
        self.good=np.zeros((18,32),bool)
        self.good[12:14,0]=True
        self.shirt=np.full((18,32),-1)
        self.shirt[6:14,0]=1
        self.ptr=self.shirt>=0

    def candidate(self):
        return exterior.exterior(self.x,self.o,self.o.radar,self.xy,self.good,
                                 self.shirt,self.shirt,self.ptr)

    def test_stationary_ball_alone_cannot_create_a_kicker(self):
        out=self.candidate()
        np.testing.assert_array_equal(np.flatnonzero(out.any(1)),np.arange(6,12))
        self.ptr[:]=False
        self.assertFalse(self.candidate().any())

    def test_earlier_shot_and_absent_exit_are_not_confirmation(self):
        self.x.flags[12]|=CUT
        self.assertFalse(self.candidate().any())
        self.x.flags[12]=LIVE
        self.o.edge_ball[:]=0
        self.assertFalse(self.candidate().any())

    def test_existing_inside_runner_cannot_confirm_a_second_body(self):
        self.good[10:12,1]=True
        self.ptr[10:12,1]=True
        self.shirt[10:12,1]=1
        self.o.markers[10:12,1,2]=4
        self.xy[10:12,1]=[104.,67.3]
        self.assertFalse(self.candidate().any())

    def test_single_or_stationary_return_is_not_an_exit(self):
        self.xy[13,0]=self.xy[12,0]
        self.assertFalse(self.candidate().any())
        self.good[13,0]=False
        self.ptr[13,0]=False
        self.assertFalse(self.candidate().any())

    def test_exterior_measurement_is_never_a_named_actor(self):
        row=np.array([[104.,70.,.97,4,4]],np.float32)
        chosen=(np.array([6]),np.array([0]),np.array([0]),row)
        field.emit(self.x,0,1,chosen)
        self.assertTrue(self.x.direct[6,11])
        self.assertGreaterEqual(self.x.sigma[6,11],12)
        self.assertEqual(int(self.x.disputes[6]),1<<11)


class Reconstruction(unittest.TestCase):
    def test_new_path_cannot_fill_the_previous_occupants_gap(self):
        x,_=fixture(30)
        x.xy[:,0]=[25.,36.]
        x.source[:,0]=RADAR
        x.source[3:27,0]=0
        x.xy[3:27,0]=np.nan
        anonymous.complete(x)
        self.assertFalse(x.supported[3:27,0].any())

    def test_simultaneous_turn_requires_measured_clear_neighbours(self):
        for variant in ("direct","disputed","estimate","opponent"):
            x,_=fixture(21)
            j=11 if variant=="opponent" else 1
            row=np.arange(21)
            bump=5*np.sin(np.pi*np.clip((row-2)/16,0,1))**2
            x.source[:,[0,j]]=CAMERA
            x.sigma[:,[0,j]]=3
            x.xy[:,0]=np.column_stack((30.+.4*row,30.+bump))
            x.xy[:,j]=x.xy[:,0]+[0.,7.]
            x.source[3:18,0]=0
            x.xy[3:18,0]=np.nan
            if variant=="estimate":
                x.source[3:18,j]=ESTIMATE
            if variant=="disputed":
                x.disputes[3:18]|=1<<j
            original=x.xy[:,j].copy()
            anonymous.complete(x)
            np.testing.assert_array_equal(x.xy[:,j],original)
            self.assertTrue(np.all(x.source[3:18,0]==ESTIMATE))
            self.assertTrue(np.all(x.disputes[3:18]&1))
            if variant=="direct":
                self.assertGreater(x.xy[10,0,1],31.)
            else:
                self.assertAlmostEqual(float(x.xy[10,0,1]),30.,places=3)


class Collision(unittest.TestCase):
    def test_stronger_free_continuation_can_only_break_an_identity(self):
        data=np.zeros((3,2,5),np.float32)
        data[:,0]=[[21.,15.,.88,CAMERA,0],[22.8,15.,.88,CAMERA,0],
                   [23.,15.,.88,CAMERA,0]]
        data[0,1]=[22.45,15.,.93,RADAR,-1]
        for backward in (False,True):
            grid=data[::-1].copy() if backward else data.copy()
            selected=np.full((3,11),-1,np.int32)
            selected[:,0]=0
            start=2 if backward else 0
            x,_=fixture(3)
            field.emit(x,0,0,field.chosen_rows(grid,selected))
            np.testing.assert_array_equal(x.xy[:,0],grid[:,0,:2])
            self.assertEqual(int(x.direct.sum()),3)
            self.assertEqual(int(x.disputes[start]),1)
            self.assertTrue(np.all(selected[:,0]==0))
            # The other selected player cannot also be a spare observation.
            selected[start,1]=1
            y,_=fixture(3)
            field.emit(y,0,0,field.chosen_rows(grid,selected))
            self.assertFalse(y.disputes.any())
            self.assertEqual(int(y.direct.sum()),4)

    def test_low_confidence_sideways_switch_between_measured_flanks(self):
        x,_=fixture(5)
        x.source[:,0]=CAMERA
        x.xy[:,0]=[[69.,64.],[68.,63.6],[68.2,65.],[68.7,64.],[69.2,63.]]
        x.sigma[:,0]=[3,3,6,3,3]
        anonymous.complete(x)
        self.assertEqual(int(x.disputes[2]),1)
        self.assertTrue(x.direct[:,0].all())

    def test_sudden_direct_switch_keeps_positions_but_splits_ownership(self):
        x,_=fixture(8)
        x.source[:,:2]=CAMERA
        x.sigma[:,:2]=3
        x.xy[:,0]=[[10,14],[10,13],[10,12],[11.8,12],[11.8,13],
                   [11.8,14],[11.8,15],[11.8,16]]
        x.xy[:,1]=[[50+t*1.6,32] for t in range(8)]
        before=x.xy.copy()
        anonymous.complete(x)
        np.testing.assert_array_equal(x.xy,before)
        self.assertTrue(x.direct[:,:2].all())
        f=tracklets(x)
        self.assertNotEqual(f[2,0],f[4,0])
        self.assertEqual(f[0,1],f[-1,1])
        self.assertEqual(int(x.disputes[3]),1)

    def test_blind_sensor_handover_needs_new_evidence(self):
        x,_=fixture(8)
        for j in (0,1):
            x.source[:,j]=CAMERA
            x.sigma[:,j]=3
            x.xy[:,j]=[[10.+t,14.+10*j] for t in range(8)]
            x.source[3:5,j]=0
            x.xy[3:5,j]=np.nan
        x.source[5:,0]=RADAR
        anonymous.complete(x)
        f=tracklets(x)
        self.assertNotEqual(f[2,0],f[5,0])
        self.assertEqual(f[2,1],f[5,1])
        self.assertTrue(np.all(x.source[3:5,:2]==BRIDGE))

    def test_no_acceleration_check_across_shot_boundary(self):
        x,_=fixture(3)
        x.source[:,0]=RADAR
        x.xy[:,0]=[[10.,30.],[70.,30.],[71.,30.]]
        x.flags[1]|=CUT
        anonymous.complete(x)
        self.assertFalse(x.disputes.any())

    def test_junction_blocks_transfer_in_both_slot_orders(self):
        for i,j in ((0,1),(1,0),(20,21),(21,20)):
            x,_=fixture(9)
            x.source[:,[i,j]]=RADAR
            x.sigma[:,[i,j]]=3
            x.xy[:,i]=[25.,36.]
            x.xy[:,j]=[[20.+.5*t, 32.+.25*t] for t in range(9)]
            x.xy[4:,j]+=np.array([1.3,1.1])
            x.source[3:6,i]=0
            x.xy[3:6,i]=np.nan
            before=x.xy[:,j].copy()
            anonymous.complete(x)
            self.assertTrue(x.direct[:,j].all())
            np.testing.assert_array_equal(x.xy[:,j],before)
            self.assertTrue(np.all(x.source[3:6,i]==BRIDGE))
            f=tracklets(x)
            for slot in (i,j):
                self.assertNotEqual(f[2,slot],f[6,slot])
            self.assertEqual(x.summary()['player_jumps'],0)

    def test_steady_neighbour_retains_independent_measurements(self):
        x,_=fixture(9)
        for slot in (0,1,11):
            x.source[:,slot]=RADAR
            x.sigma[:,slot]=3
            x.xy[:,slot]=[25.,35.]
        x.xy[:,1,0]+=1.75
        x.source[3:6,0]=0
        x.xy[3:6,0]=np.nan
        anonymous.complete(x)
        f=tracklets(x)
        self.assertNotEqual(f[2,0],f[6,0])
        for slot in (1,11):
            self.assertEqual(f[0,slot],f[-1,slot])
            self.assertGreaterEqual(f[0,slot],0)

    def test_two_uncertain_bridges_near_each_other(self):
        x,_=fixture(12)
        x.source[:,:2]=RADAR
        x.sigma[:,:2]=3
        x.xy[:,:2]=[[25.,35.],[27.,35.]]
        for slot,a in ((0,4),(1,5)):
            x.source[a:a+2,slot]=0
            x.xy[a:a+2,slot]=np.nan
        anonymous.complete(x)
        self.assertEqual(x.disputes[5]&3,3)
        self.assertEqual(x.summary()['player_jumps'],0)


if __name__=='__main__':
    unittest.main()
