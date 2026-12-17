"""Short carrying sequences where the field graph declined to bridge a name."""
import unittest

import numpy as np

from siege_engine.benchmark_shots import counterfactuals, problems
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.contact import camera_carry
from siege_engine.scouting.events import Analyse
from siege_engine.tests.test_shots import fixture
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import BRIDGE, CUT
from siege_engine.vision.observations import Observations


def camera_sequence():
    a=fixture()
    a.source[:4,4]=BRIDGE
    o=Observations.empty(71,20,(1,30),clock="presentation",origin_pts=0)
    o.pts[:]=np.arange(100)
    o.live[:]=True
    ix=np.arange(2,5)
    o.bodies[ix,0,:2]=project(a.xy[ix,4],np.zeros(3),a.camera[ix])
    o.bodies[ix,0,2:4]=[35,.93]
    o.ball[5*ix+2,0,:2]=project(a.xy[ix,22],np.zeros(3),a.camera[ix])
    o.ball[5*ix+2,0,2]=.84
    return a,o


def analyse(a,o):
    identity=Attribution(a,{},allow_keeper=False)
    identity.direction[:]=1
    return Analyse(a,identity,observations=o,finishes=[dict(at=10,side=0)])


class CameraReleaseTests(unittest.TestCase):
    def test_three_independent_boot_and_ball_samples(self):
        a,o=camera_sequence()
        self.assertEqual(camera_carry(a,o,4,4),"slot")
        scan=analyse(a,o)
        m,=scan.arrivals
        self.assertTrue(m.verified)
        self.assertEqual(m.data["camera_carry"],"slot")
        self.assertFalse(m.data["one_touch"])
        self.assertFalse(any(leaked for _,leaked in counterfactuals(scan,m)))
        events=scan.build()
        self.assertEqual(problems(scan,events),[])
        shot,=[e for e in events if e.kind in ("shot","goal")]
        self.assertEqual((shot.slot,shot.start,shot.end),(4,4,10))

    def test_disputed_approach_is_strictly_team_only(self):
        a,o=camera_sequence()
        a.disputes[2:4]|=1<<4
        scan=analyse(a,o)
        self.assertEqual(camera_carry(a,o,4,4),"team")
        events=scan.build()
        self.assertEqual(problems(scan,events),[])
        shot,=[e for e in events if e.kind in ("shot","goal")]
        self.assertEqual((shot.kind,shot.slot,shot.data["side"],shot.credits),("shot",None,0,{}))
        self.assertEqual(shot.data["actor_withheld"],"disputed_approach")

    def test_absence_or_competition_cannot_fill_a_missing_foot(self):
        for case in ("boot","ball","time","extra","cut","disputed","estimate","slot","late"):
            with self.subTest(case=case):
                a,o=camera_sequence()
                if case=="boot":o.bodies[3]=0
                if case=="ball":o.ball[12]=0
                if case=="time":o.pts[17]=o.pts[12]
                if case=="extra":o.bodies[2,1]=o.bodies[2,0]
                if case=="cut":a.flags[3]|=CUT
                if case=="disputed":a.disputes[4]|=1<<4
                if case=="estimate":a.source[4,4]=BRIDGE
                if case=="slot":a.xy[3,12]=a.xy[3,22]
                if case=="late":a.pts[4]+=7
                self.assertIsNone(camera_carry(a,o,4,4))

    def test_disputed_approach_can_be_saved_without_identifying_the_shooter(self):
        start,o=camera_sequence()
        a=fixture("save")
        a.source[:4,4]=start.source[:4,4]
        a.disputes[2:4]|=1<<4
        identity=Attribution(a,{},allow_keeper=False)
        identity.direction[:]=1
        scan=Analyse(a,identity,observations=o)
        events=scan.build()
        shot,save=[e for e in events if e.kind in ("shot","save")]
        self.assertEqual((shot.slot,shot.outcome,shot.reason),(None,"failure","keeper_stop"))
        self.assertNotIn("actor",shot.credits)
        self.assertNotIn("provider",shot.credits)
        self.assertEqual((save.slot,save.data["shot"]),(17,4))
        self.assertEqual(problems(scan,events),[])
        scan.arrivals=[]
        self.assertIn(("unsupported_strike",4),problems(scan,events))
