"""Known camera rays with a movable release, goal and diving goalkeeper."""
from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting import goal_motion, keeper_deflections, optical_release
from siege_engine.scouting.events import Spell
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import CAMERA
from .test_contacts import analyser
from .test_goal_motion import approach,archive


def shot(sign=1,*,parry=False):
    tr,obs=approach(sign,end=102.,vx=24.,first=22,last=37,n=18)
    foot=np.array([90. if sign>0 else 15.,34.])
    pixel=project(foot,np.array(0.),tr.camera[0])
    tr.source[:]=CAMERA
    tr.xy[:]=[52.5,17.]
    tr.xy[:,1]=foot
    tr.xy[:,22]=foot
    tr.xy[5:8,22,0]+=sign*4*np.arange(1,4)
    tr.xy[8:,22]=[98. if sign>0 else 7.,49.]
    obs.ball[12:22,1]=[*pixel,.97]
    obs.bodies[:,0]=[*pixel,33,.93,0,0,0]
    if parry:
        tr,obs=archive(tr,obs)
        obs.radar[:]=obs.radar[2].copy()
        for q in range(38,57):
            point=np.array([102.-(q-37)*.5,34.+(q-37)*.1])
            if sign<0:
                point[0]=105.-point[0]
            obs.ball[q,1]=[*project(point,np.array(0.),tr.camera[0]),.95]
        for i in range(len(tr.flags)):
            tr.xy[i,12]=[102. if sign>0 else 3.,34.+min(0,.8*(i-7))]
        for q in range(0,len(obs.timestamps),2):
            normal=project(tr.xy[q//5,12],np.array(0.),tr.camera[0])
            obs.bodies[q//2,1]=[*normal,34. if q<32 else 23.,.91,0.,0.,0.]
    w=analyser(tr)
    w.identity.direction[:]=sign
    w.spells=[]
    w.owner[:]=-1
    w.contact[:]=-1
    w.pivots=[]
    w.arrivals=[]
    w.team_attempts=()
    return w,obs


def read(w,obs):
    view,_=goal_motion.bearings(w.track,obs)
    launches=optical_release.proposals(w,obs,view)
    return optical_release.assess(w,obs,view,launches)


class ReleaseTests(unittest.TestCase):
    def test_two_goals_share_one_anonymous_witness_rule(self):
        for sign in (-1,1):
            w,obs=shot(sign)
            (kick,candidate),=read(w,obs)
            self.assertEqual((candidate.start,candidate.end,candidate.outcome),(4,7,"unresolved"))
            self.assertEqual(kick.hit.boot,(22,0))
            self.assertEqual(kick.foot,1)
            self.assertIsNone(candidate.slot)
            self.assertNotIn("origin",candidate.data)
            # Direction and score cannot select a different initiating boot.
            w.finishes=[dict(at=16,direction=sign,side=0,display="1-0",read=24)]
            w.orientation=0
            w.score=(1,0)
            (other,result),=read(w,obs)
            self.assertEqual(kick,other)
            self.assertEqual(result.outcome,"failure")
            self.assertEqual(candidate.data,result.data)

    def test_opposite_foot_lane_bad_clock_and_missing_approach(self):
        for problem in ("rival","contact","receiver","clock","cut","no_prior","duplicate","no_pose"):
            w,obs=shot()
            if problem=="rival":
                w.contact[4]=13
            elif problem=="contact":
                w.contact[5]=12
            elif problem=="receiver":
                w.xy[4,4]=[97.,34.]
            elif problem=="clock":
                obs.pts[20:40:5]=np.iinfo(np.int64).min
            elif problem=="cut":
                w.groups[5:]+=1
            elif problem=="no_prior":
                obs.ball[:22]=0
            elif problem=="duplicate":
                w.xy[:,9]=w.xy[:,1]
            else:
                obs.radar[:]=0
            with self.subTest(problem=problem):
                self.assertFalse(read(w,obs))

    def test_only_measured_control_grants_shooter_or_origin(self):
        w,o=shot()
        w.spells=[Spell(1,4,1,4)]
        w.owner[:5]=1
        w.contact[:5]=1
        (_,hit),=read(w,o)
        self.assertEqual(hit.slot,1)
        self.assertEqual(hit.data["origin"],[90.,34.])
        w.direct[4,22]=False
        (_,hit),=read(w,o)
        self.assertIsNone(hit.slot)
        self.assertNotIn("origin",hit.data)

    def test_a_vacant_goal_and_an_upright_keeper_cannot_make_a_save(self):
        for sign in (-1,1):
            w,o=shot(sign,parry=True)
            (kick,result),=read(w,o)
            self.assertEqual(result.reason,"keeper_parry")
            self.assertEqual(result.keeper,12)
            self.assertEqual(result.end,result.save_at)
            self.assertIsNone(result.slot)
            self.assertEqual(result.data["deflection"]["impact"][0],37)
            self.assertGreaterEqual(len(result.data["deflection"]["after"]),7)
            w._arrival(result)
            a,b=w.events
            self.assertEqual((a.kind,b.kind),("shot","save"))
            self.assertEqual((a.end,b.start,b.slot),(result.save_at,result.save_at,12))
            for problem in ("upright","still","vanished","other","no_exit","late_goal","multiple_turns"):
                v,bank=shot(sign,parry=True)
                if problem=="upright":
                    bank.bodies[:,1,2]=34.
                elif problem=="still":
                    v.xy[:,12]=v.xy[7,12]
                elif problem=="vanished":
                    v.direct[7,12]=False
                elif problem=="other":
                    v.xy[7,14]=v.xy[7,12]+[.4,.4]
                elif problem=="no_exit":
                    bank.ball[38:]=0
                elif problem=="late_goal":
                    v.finishes=[dict(at=9,side=0,display="1-0")]
                else:
                    for q in range(38,57):
                        pos=np.array([102.-(q-37)*.23,34.-(q-37)*.55])
                        if sign<0:
                            pos[0]=105.-pos[0]
                        bank.ball[q,2]=[*project(pos,np.array(0.),v.track.camera[0]),.96]
                with self.subTest(problem=problem,goal=sign):
                    self.assertFalse(any(m.keeper is not None for _,m in read(v,bank)))

    def test_incoming_hit_cannot_be_credited_twice(self):
        w,o=shot(1,parry=True)
        (k,m),=read(w,o)
        w.team_attempts=(m,)
        self.assertFalse(read(w,o))
        w.team_attempts=()
        v,_=goal_motion.bearings(w.track,o)
        self.assertFalse(optical_release.assess(w,o,v,[k,replace(k)]))
        v.quality[:]=0
        self.assertIsNone(keeper_deflections.read(w,o,v,k))
