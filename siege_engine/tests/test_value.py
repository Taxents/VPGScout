"""Synthetic controls for sampling, calibration and withdrawal mechanics."""
import json
import sqlite3
import unittest

import numpy as np

from siege_engine.publication import Decision,decide,_publish
from siege_engine.scouting.calibration import Calibration
from siege_engine.scouting.events import Event,OBSERVED,FAILURE,SUCCESS,UNKNOWN
from siege_engine.scouting.value import Models,label_possessions,samples
from siege_engine.scouting.profiles import Contribution,project
from siege_engine.store import canonical,install
from siege_engine.tracking.timeline import LIVE,CUT,Timeline


def blocks(count=20):
    rows=[[94.,34.,1]]*8+[[94.,34.,0]]*4+[[65.,50.,1]]+[[65.,50.,0]]*11
    return {i:{"chances":rows,"controls":rows} for i in range(1,count+1)}


def action(kind,a,b,player,result,**data):
    return Event(kind,a,b,player,result,"test",data)


class CausalLabels(unittest.TestCase):
    def setUp(self):
        self.track=Timeline.empty(1,np.arange(90),(1,6))
        self.track.flags[:]=LIVE
        self.track.source[:]=1
        self.first=action("pass",0,6,0,SUCCESS,origin=[70,30],receiver_slot=2)
        self.touch=action("control",6,10,2,OBSERVED)
        self.shot=action("shot",10,15,2,FAILURE,origin=[87,37])

    def label(self,events):
        label_possessions(events,self.track.boundaries.cumsum(),self.track)
        return samples(events)["controls"]

    def test_receipt_to_missed_shot_is_still_an_attempt(self):
        self.assertEqual(self.label([self.first,self.touch,self.shot]),[[70,30,1]])
        self.shot.outcome=UNKNOWN
        self.assertEqual(self.label([self.first,self.touch,self.shot]),[])

    def test_missing_camera_is_never_an_automatic_negative(self):
        events=[self.first,self.touch,self.shot]
        self.track.source[9,22]=0
        self.assertEqual(self.label(events),[])
        self.track.source[9,22]=1
        self.track.flags[7]|=CUT
        self.assertEqual(self.label(events),[])
        self.track.flags[7]=LIVE
        self.track.disputes[2]=1<<22
        self.assertEqual(self.label(events),[])
        self.track.disputes[:]=0
        self.assertEqual(self.label([self.first,self.touch]),[])

    def test_no_credit_through_an_unresolved_handoff(self):
        later=action("shot",15,19,3,SUCCESS,origin=[93,34])
        pass2=action("pass",10,15,2,UNKNOWN,origin=[80,34],receiver_slot=3)
        events=[self.first,self.touch,pass2,later]
        self.assertEqual(self.label(events),[])
        pass2.outcome=SUCCESS
        self.assertEqual(self.label(events),[[70,30,1],[80,34,1]])
        later.slot=4
        self.assertEqual(self.label(events),[])
        pass2.outcome=FAILURE
        self.assertEqual(self.label(events),[[70,30,0],[80,34,0]])

    def test_elapsed_time_uses_real_presentation_samples(self):
        self.touch.end=47
        self.shot.start,self.shot.end=47,50
        self.assertEqual(self.label([self.first,self.touch,self.shot]),[[70,30,1]])
        self.track.meta["timebase"]=[1,5]
        self.assertEqual(self.label([self.first,self.touch,self.shot]),[[70,30,0]])


class ValueGate(unittest.TestCase):
    def test_large_archive_neighbours_still_exclude_full_fold_and_exact_radius(self):
        data = blocks(52)
        # Sixteen nearest can all be in the omitted game. A later nearby
        # second training game still qualifies the point. Mirrored y is
        # equivalent for support, but a point exactly 7.5 m away is outside.
        data[1]["chances"] = data[1]["chances"] + [[28.,12.,0]]*24
        data[2]["chances"] = data[2]["chances"] + [[29.,56.,0]]*5
        data[3]["chances"] = data[3]["chances"] + [[35.5,12.,0]]
        a = Calibration(data,"chances")
        fitted = a.model(1)
        self.assertIsNotNone(fitted.beta)
        self.assertFalse(a._supported(fitted,28.,12.))
        self.assertTrue(a._supported(fitted,28.01,12.))
        self.assertTrue(a._supported(fitted,28.01,56.))
        self.assertIsNone(a.predict(1,[28.,12.]))
        self.assertIsNotNone(a.predict(1,[28.01,12.]))
        # Same point, other omitted fixtures, and independent coordinate tests.
        self.assertIsNotNone(a.predict(3,[28.,12.]))
        self.assertIsNone(a.predict(1,[28.,12.]))
        for x,y in np.random.default_rng(42).uniform([0,0],[105,68],(150,2)):
            r=(a.points[:,0]-x)**2+(np.abs(a.points[:,1]-34)-abs(y-34))**2
            mask=fitted.mask & (r<a.radius**2)
            expected=mask.sum()>=5 and np.unique(a.matches[mask]).size>=2
            self.assertEqual(a._supported(fitted,x,y),expected)

    def test_holdout_and_support_checks(self):
        data=blocks()
        a=Models(data)
        self.assertTrue(a.summary["chances"]["available"])
        self.assertLess(a.summary["chances"]["brier"],.98*a.summary["chances"]["baseline"])
        # A target's own outcomes must have no influence on its coefficients.
        bad=[[x,y,1-z] for x,y,z in data[2]["chances"]]
        data[2]={"chances":bad,"controls":bad}
        b=Models(data)
        for kind in ("chances","controls"):
            self.assertEqual(a.estimate(kind,2,[94,34]),b.estimate(kind,2,[94,34]))
            self.assertIsNone(a.estimate(kind,2,[10,10]))
        self.assertFalse(Models(blocks(6)).summary["chances"]["available"])
        for v in data.values():
            v["chances"]=[[92,34,k%2] for k in range(26)]
        self.assertFalse(Models(data).summary["chances"]["available"])

    def test_opponent_receipt_is_signed_and_mirrored(self):
        model=Models(blocks())
        turnover=model.amounts(1,"pass",FAILURE,{"origin":[65,50],"destination":[11,34]})
        self.assertEqual(turnover["xt"],-turnover["xt_conceded"])
        self.assertGreater(turnover["xt_conceded"],0)
        self.assertEqual(turnover["xt_created"],0)
        gain=model.amounts(1,"pass",SUCCESS,{"origin":[65,50],"destination":[94,34]})
        self.assertEqual(gain["xt"],gain["xt_created"])
        self.assertGreater(gain["xt_created"],0)
        self.assertEqual(gain["xt_conceded"],0)

    def test_control_only_fixture_cannot_change_a_published_profile(self):
        info=dict(role="CB",job="CB",league="test",season="S20")
        base=Contribution("a",1,91,"actor",1,"control",OBSERVED,dict(box=True),info)
        duty=Contribution("b",2,91,"actor",1,"won",SUCCESS,{},info)
        new=Contribution("c",2,91,"actor",1,"control",OBSERVED,{},info)
        profiles,_,_,_=project({"S20":{}},[base,duty,new])
        self.assertTrue(profiles)
        for row in profiles:
            p=json.loads(row[-1])
            self.assertEqual(p["source"],[2])
            self.assertEqual(p["values"]["touches"],1)
            self.assertNotIn("box",p["values"])

    def test_anonymous_value_survives_atomic_provider_withdrawal(self):
        c=sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.execute("PRAGMA foreign_keys=ON")
        install(c)
        for mid,training in blocks().items():
            rev=f"{mid:064x}"
            info=canonical(dict(teams=["Team A","Team B"],training=training))
            c.execute("INSERT INTO match_video_runs VALUES("+",".join("?"*20)+",CURRENT_TIMESTAMP)",
                      (mid,rev,"test","local_file","src","roster","key","3","lg","S20","2026-01-01",
                       100,98,90,2,"file","sha",.1,"PUBLISHED",info))
            c.execute("INSERT INTO video_active VALUES(?,?)",(mid,rev))
        rev=f"{1:064x}"
        c.execute("INSERT INTO video_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("s",1,rev,2,4,0,3,0,"shot",FAILURE,"wide_of_goal",
                   canonical(dict(origin=[94,34],assist_tick=0))))
        for uid,duty in ((88,"actor"),(89,"provider")):
            c.execute("INSERT INTO video_participants VALUES(?,?,?,?,?,?,?)",(1,rev,uid,0,"ST","ST",1))
            c.execute("INSERT INTO video_credits VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("s",uid,duty,uid-88,1,.97,2,"test","{}",0))
        c.commit()
        _publish(c,{},refresh=True)
        def amounts():
            return c.execute("SELECT vpg_user_id,xg,xa FROM active_video_values ORDER BY vpg_user_id").fetchall()
        original=amounts()
        self.assertEqual(len(original),2)
        self.assertEqual(original[0][1],original[1][2])
        self.assertIsNotNone(original[0][1])
        self.assertIsNone(original[0][2])
        self.assertIsNone(original[1][1])
        decide(c,Decision(1,89,rev,0,True))
        self.assertEqual(amounts(),original[:1])
        self.assertEqual(c.execute("SELECT count(*) FROM video_event_values").fetchone()[0],1)
        self.assertEqual(c.execute("SELECT count(*) FROM player_video_observations WHERE vpg_user_id=89").fetchone()[0],0)
        decide(c,Decision(1,89,rev,1,False))
        self.assertEqual(amounts(),original)
