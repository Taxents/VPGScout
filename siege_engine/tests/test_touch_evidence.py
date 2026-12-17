"""Source-rate motion can support, but cannot create or rename, a control."""
from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting import contact, possession, touch_evidence
from siege_engine.scouting.contact_motion import TouchInterval, TouchLeg
from siege_engine.scouting.events import Analyse, Spell
from siege_engine.scouting.attribution import Attribution
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE
from .test_contacts import analyser, example


def _departure():
    a,_=example()
    a.xy[:,1]=[62.5,34.]
    a.xy[4:8,22,0]=[54.5,56.5,58.5,60.5]
    a.source[4:8,22]=ESTIMATE
    a.xy[8:,22]=[62.5,34.]
    view=analyser(a)
    view.trace=contact.Trace(np.full(120,-1),np.ones((120,2)),np.arange(120)/30)
    leg=TouchLeg(17,float(view.seconds[3]),(12.,0.),tuple((x,0) for x in range(17,24)),
                 (23,0),2.4,.05,None)
    edge=TouchInterval(13,17,0,((13,0,0),(15,0,0),(17,0,0)),None,leg)
    return view,edge


class TouchEvidenceTests(unittest.TestCase):
    def test_motion_never_invents_ownership_receiver_or_outcome(self):
        view,edge=_departure()
        left,right=view.spells
        self.assertIsNone(view._release(left,right,1))
        view.edges=touch_evidence.bind(view,[edge])
        event=view._release(left,right,1)
        self.assertEqual((event.kind,event.reason,event.outcome),("pass","ball_path_missing","unresolved"))
        self.assertEqual(event.data["departure"]["references"],edge.departure.references)
        self.assertFalse(event.credits)
        self.assertNotIn("receiver_slot",event.data)
        self.assertFalse(view.provider)
        self.assertFalse(view.changes)

    def test_ambiguous_stale_or_wrong_boot_cannot_attach(self):
        for fault in ("duplicate","late","wrong","rival","interruption","no_motion","dispute","short"):
            v,e=_departure()
            items=[e]
            if fault=="duplicate": items.append(e)
            if fault=="late": items=[replace(e,departure=replace(e.departure,time=v.seconds[6]))]
            if fault=="wrong": items=[replace(e,slot=1)]
            if fault=="rival": v.trace.owner[18]=11
            if fault=="interruption": v.blocked[3]=True
            if fault=="no_motion": items=[replace(e,departure=None)]
            if fault=="dispute": v.direct[3,0]=False
            if fault=="short": v.spells[0]=Spell(3,3,0,1)
            with self.subTest(fault=fault):
                self.assertFalse(touch_evidence.bind(v,items).releases)

    def test_contrary_movement_vetoes_a_release(self):
        v,e=_departure()
        v.edges=touch_evidence.bind(v,[e])
        v.direct[4:8,22]=True
        self.assertIsNotNone(touch_evidence.departure(v,*v.spells))
        v.xy[5,22,0]=48.
        self.assertIsNone(touch_evidence.departure(v,*v.spells))

    def test_carry_needs_unique_real_exposures_and_the_same_measured_player(self):
        for fault in ("ok","rival","flight","cut","missing","dispute","alternate","ambiguous","foot"):
            a,o=example()
            a.source[8,22]=ESTIMATE
            from siege_engine.tracking.ball import ground
            o.ball[:,0,0]+=2*(np.arange(120)-2)
            o.bodies[:,0,0]=o.ball[2::5,0,0]
            a.xy[:,0]=ground(o.bodies[:,0,:2],a.pose())
            a.xy[:,22]=a.xy[:,0]
            if fault=="rival": a.xy[8,11]=a.xy[8,22]
            if fault=="flight": a.flags[8]|=AIR
            if fault=="cut": a.flags[8]|=CUT
            if fault=="missing": o.ball[42,0,2]=0
            if fault=="dispute": a.disputes[8]=1<<22
            if fault=="foot": a.source[8,0]=ESTIMATE
            if fault=="alternate": o.ball[42,0,0]+=60
            if fault=="ambiguous":
                o.ball[42,0,0]-=7
                o.ball[42,1]=o.ball[42,0]
                o.ball[42,1,0]+=14
            ids=Attribution(a,{},allow_keeper=False)
            ids.direction[:]=1
            v=Analyse(a,ids,observations=o)
            proof={}
            code,_=possession.classify(v,Spell(1,7,0,7),Spell(9,12,0,4),[],evidence=proof)
            with self.subTest(fault=fault):
                self.assertEqual(code=="carry_retained",fault=="ok")
                self.assertEqual("carry" in proof,fault=="ok")
                if fault=="ok":
                    self.assertIn((42,0),proof["carry"]["references"])
                    self.assertFalse(a.direct[8,22])
