import json
import unittest

import numpy as np

from siege_engine.scouting.attribution import Credit
from siege_engine.scouting.duties import annotate
from siege_engine.scouting.events import Event, FAILURE, SUCCESS, OBSERVED
from siege_engine.scouting.profiles import Contribution, Profile, evidence
from siege_engine.tests.test_contacts import analyser,example
from siege_engine.tests.test_shots import fixture
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE


def action(kind,t,b,slot,outcome=SUCCESS,why="test",**data):
    return Event(kind,t,b,slot,outcome,why,data)


class DutiesTests(unittest.TestCase):
    def test_on_target_saves_and_goals_require_same_keeper_at_launch(self):
        for scenario in ("goal","save"):
            for bound in (False,True):
                a=fixture(scenario)
                v=analyser(a)
                c=Credit(122,17,1,.97,4,"handle",1,14,4)
                v.identity.roster={122:dict(role="GK")}
                if bound:
                    v.identity.credits[4,17]=c
                v.identity.credits[8,17]=c
                end=10 if scenario=="goal" else 8
                state,why=(SUCCESS,"score_change") if scenario=="goal" else (FAILURE,"keeper_stop")
                shot=action("shot",4,end,4,state,why)
                v.events=[shot]
                if scenario=="save":
                    v.events.append(action("save",8,9,17,shot=4).credit("actor",c))
                annotate(v)
                if bound:
                    self.assertEqual(shot.data["keeper_result"],FAILURE if scenario=="goal" else SUCCESS)
                    self.assertEqual(shot.credits["keeper"].uid,122)
                else:
                    self.assertNotIn("keeper_result",shot.data)

    def test_rate_has_both_outcomes_across_fixtures_and_no_duplicate_outlets(self):
        profile=Profile()
        info=dict(role="GK",job="GK")
        for i in range(10):
            result=SUCCESS if i<6 else FAILURE
            c=Contribution(str(i),i%3,122,"keeper",1,"shot",FAILURE if i<6 else SUCCESS,
                           dict(keeper_result=result,isolated=i<3),info)
            profile.add(c,list(evidence(c,{})))
            p=Contribution("p"+str(i),i%3,122,"actor",1,"pass",SUCCESS,{},info)
            profile.add(p,list(evidence(p,{})))
        card,rows=profile.render((122,"S20","","GK"))
        raw=json.loads(card[-1])
        self.assertEqual(raw["values"]["save_pct"],60)
        self.assertEqual(raw["values"]["stops"],3)
        self.assertEqual(raw["order"],["save","stops","outlets"])
        self.assertEqual(raw["stats"]["save"]["note"],"6 / 10")
        self.assertEqual(next(row[6:9] for row in rows if row[4]=="save_pct"),(6,4,0))

    def test_cutback_requires_aimed_route_and_real_interception(self):
        for target in (False,True):
            a,_=example()
            if target:
                a.xy[:,4]=[89,37]
            v=analyser(a)
            p=action("pass",4,10,0,FAILURE,origin=[98,15],destination=[91,32])
            gain=action("won",10,12,17,loss_tick=4,interception=True)
            v.events=[p,gain]
            annotate(v)
            self.assertEqual(bool(gain.data.get("cutback_stopped")),target)

    def test_first_defender_loss_survives_covering_teammate_recovery(self):
        a,_=example()
        a.xy[:,12]=[54,34]
        a.xy[:3,13]=[58,36]
        a.xy[3:10,13]=np.linspace([58,36],[54,34],7)
        a.xy[10:,13]=[54,34]
        v=analyser(a)
        v.contact[5:9]=0
        beaten=action("duel",3,5,12,FAILURE,"carrier_broke_through",attacker_slot=0)
        v.events=[beaten,action("lost",8,9,0,FAILURE,"controlled_takeaway"),
                  action("won",9,12,13,loss_tick=8,interception=False)]
        annotate(v)
        self.assertEqual((beaten.slot,beaten.outcome),(12,FAILURE))
        self.assertEqual(beaten.data["covered_at"],9)
        self.assertTrue(v.events[-1].data["cover_stop"])

    def test_layoff_requires_controlled_short_return(self):
        a,_=example()
        v=analyser(a)
        for intercepted in (False,True):
            v.contact[5:9]=1
            if intercepted:v.contact[7]=19
            p=action("pass",1,5,0,origin=[54,42],receiver_slot=1)
            q=action("pass",8,11,1,origin=[72,42],destination=[67,45],pressure=True,receiver_slot=2)
            v.events=[p,q]
            annotate(v)
            self.assertEqual(bool(q.data.get("layoff")),not intercepted)

    def test_counter_requires_continuous_fast_advance_and_measured_turnover(self):
        for issue in ("ok","cut","loose","unlinked"):
            a,_=example()
            a.xy[3,22]=[43,36]
            a.xy[16,22]=[61,36]
            a.xy[3,11:15,0]=34
            if issue=="cut":a.flags[9]|=CUT
            if issue=="loose":a.source[9,22]=0
            v=analyser(a)
            v.events=[action("won",3,6,0,loss_tick=2),
                      action("control",3,6,0,OBSERVED),
                      action("pass",6,10,0,receiver_slot=2 if issue=="unlinked" else 1),
                      action("control",10,16,1,OBSERVED),
                      action("lost",16,18,1,FAILURE,"controlled_takeaway"),
                      action("won",18,22,18,loss_tick=16)]
            annotate(v)
            self.assertEqual(bool(v.events[-1].data.get("counter_stopped")),issue=="ok")

    def test_contested_header_needs_a_real_receiver_of_either_team(self):
        for issue in ("ok","flat","cut","estimated","competitor","distant","lost",
                      "straight","extra","high","two_feet"):
            a,_=example()
            a.xy[:,0]=[64,34]
            a.xy[:,11]=[78,40]
            a.xy[:,12]=[65.9,34]
            a.xy[:,1]=[64,40]
            a.xy[:7,22]=[61,34]
            a.xy[7:11,22]=[[64,34],[64,36],[64,38],[64,40]]
            a.flags[6:8]|=AIR
            a.z[6:8]=[2.25,1.9]
            if issue=="flat":a.z[7]=.2
            if issue=="cut":a.flags[8]|=CUT
            if issue=="estimated":a.source[7,22]=ESTIMATE
            if issue=="competitor":a.xy[7,12]=[64.3,34]
            if issue=="straight":a.xy[8,22]=[67,34]
            if issue=="extra":a.xy[7,13]=[65.8,34]
            if issue=="high":a.flags[10]|=AIR
            if issue=="two_feet":a.xy[10,12]=[64.3,40]
            if issue=="lost":
                a.xy[10,12]=[64.1,40]
                a.xy[10,1]=[62,39]
            v=analyser(a)
            v.contact[:]=-1
            v.contact[10:13]=12 if issue in ("lost","distant") else 1
            annotate(v)
            self.assertEqual(bool(v.events),issue in ("ok","lost"),issue)
            if v.events:
                self.assertEqual((v.events[0].kind,v.events[0].slot),("aerial",0))
                self.assertEqual(v.events[0].outcome,"failure" if issue=="lost" else "success")
                self.assertEqual(v.events[0].data["control_result"],"aerial_lost" if issue=="lost" else "aerial_won")
