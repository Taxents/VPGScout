"""Held touchline throws and projection uncertainty."""
import unittest

import numpy as np

from siege_engine.scouting.attribution import tracklets
from siege_engine.tests.test_field_tracking import fixture
from siege_engine.tracking import anonymous, exterior, players

from siege_engine.tracking.timeline import (
    CAMERA, CUT, LIVE, RADAR,
)


class Thrower(unittest.TestCase):
    def setUp(self):
        x,o=fixture(18)
        x.flags[3]|=CUT
        x.camera[:,3]=.8
        x.meta['formation_resets']=[[2,3,4]]
        o.markers=np.zeros_like(o.bodies)
        o.markers[4:14,0,2:4]=[4,.9]
        o.bodies[4:14,0,3]=.92
        o.edge_ball=np.zeros((18,6,3),np.float32)
        o.edge_ball[4:10,0]=[112,119,.95]
        self.x,self.o=x,o
        self.xy=np.full((18,32,2),np.nan)
        self.xy[4:11,0]=[52.5,70.6]
        self.xy[11:14,0]=[[52.5,69.3],[52.4,68.4],[52.3,67.1]]
        self.good=np.zeros((18,32),bool)
        self.good[12:14,0]=True
        self.shirt=np.full((18,32),-1)
        self.shirt[4:14,0]=1
        self.kit=self.shirt.copy()
        self.ptr=self.shirt>=0

    def candidate(self):
        return exterior.exterior(self.x,self.o,self.o.radar,self.xy,self.good,
                                 self.shirt,self.kit,self.ptr)

    def test_stationary_thrower_has_measured_kit_and_inward_motion(self):
        np.testing.assert_array_equal(np.flatnonzero(self.candidate().any(1)),np.arange(4,12))
        self.kit[:12,0]=-1
        self.assertFalse(self.candidate().any())

    def test_stationary_foot_and_ball_cannot_create_a_trajectory(self):
        self.o.bodies[12:]=0
        self.assertFalse(self.candidate().any())

    def test_two_competing_contact_points_and_prior_shot_cannot_confirm(self):
        self.x.flags[13]|=CUT
        self.assertFalse(self.candidate().any())
        self.x.flags[13]=LIVE
        self.xy[4:6,1]=[52.4,69.3]
        self.shirt[4:6,1]=1
        self.kit[4:6,1]=1
        self.ptr[4:6,1]=True
        self.o.markers[4:6,1,2:4]=[4,.9]
        self.o.bodies[4:6,1,3]=.71
        self.assertFalse(self.candidate().any())


class Uncertainty(unittest.TestCase):
    def test_world_error_cannot_be_less_than_registration_uncertainty(self):
        x,_=fixture(12)
        x.camera[:]=[52.5,34.,.084,.75,.0012,.43]
        x.camera[3,3]=1.468575
        x.camera[4,3]=1.41
        x.source[3:6,:2]=[CAMERA,RADAR]
        x.sigma[3:6,:2]=3
        x.xy[3:6,:2]=[[12.,20.],[30.,27.]]
        players.uncertainty(x)
        np.testing.assert_array_equal(x.sigma[3:6,0],[15,15,8])
        np.testing.assert_array_equal(x.sigma[3:6,1],[3,3,3])
        self.assertEqual(int(x.disputes[3]),1)
        self.assertEqual(int(x.disputes[4]),0)
        anonymous.complete(x)
        self.assertEqual(int(tracklets(x)[3,0]),-1)
        self.assertTrue(np.all(x.disputes[:3]&1))

    def test_gap_inherits_weak_endpoint_and_is_anonymous(self):
        x,_=fixture(9)
        x.source[[2,3,5,6],0]=CAMERA
        x.xy[[2,3,5,6],0]=[34.,22.]
        x.sigma[[2,3,5,6],0]=[4,19,3,3]
        x.disputes[3]|=1
        anonymous.complete(x)
        self.assertGreaterEqual(x.sigma[4,0],19)
        self.assertTrue(x.disputes[4]&1)
