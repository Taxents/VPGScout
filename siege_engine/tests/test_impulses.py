"""An isolated velocity change can corroborate an otherwise missed touch."""
from dataclasses import replace
import unittest
from unittest.mock import patch
import numpy as np

from siege_engine.scouting import contact, events, possession
from siege_engine.scouting.contact_motion import Pivot
from siege_engine.tracking.timeline import AIR, ESTIMATE
from .test_contacts import example, analyser


def redirected():
    a,_=example()
    t=np.arange(len(a.xy))-8
    a.xy[:,22,0]+=np.minimum(t,0)*2.9
    a.xy[:,22,1]+=np.maximum(t,0)*2.9
    p=Pivot(8,42,1.4,"turn",(52.5,34.),(42,0),0,(17.4,0.),(0.,17.4),
            ((39,0),(42,0),(45,0)),(),.08,((37,0),(47,0)),"measured_boot")
    return a,p


class ImpulseTests(unittest.TestCase):
    def test_one_touch_requires_independent_evidence_and_preserves_audit(self):
        a,p=redirected()
        self.assertFalse(any(s.slot==0 for s in analyser(a).spells))
        with patch.object(events.contact_motion,"detect",return_value=(p,)):
            v=analyser(a)
        self.assertEqual(v.path.states[8],0)
        e,=[e for e in v.build() if e.kind=="control" and e.slot==0]
        self.assertEqual((e.start,e.end,e.reason),(8,8,"measured_turn"))
        self.assertEqual(e.data["impulse"]["exposure"],42)
        self.assertFalse(e.credits)
        self.assertTrue(v.intervening(6,10,1,2))
        self.assertFalse(v.intervening(6,10,0,2))

    def test_incomplete_or_disputed_ownership_stays_unassigned(self):
        for reason in ("different","anonymous","multiple","air","centre","boot","dispute","clock","rival"):
            a,p=redirected()
            pivots=(p,)
            if reason=="different": pivots=(replace(p,slot=1),)
            if reason=="anonymous": pivots=(replace(p,slot=None),)
            if reason=="multiple": pivots=(p,replace(p,exposure=41))
            if reason=="air": a.flags[8]|=AIR
            if reason=="centre": a.source[8,22]=ESTIMATE
            if reason=="boot": a.source[8,0]=ESTIMATE
            if reason=="dispute": a.disputes[8]=1
            if reason=="clock": pivots=(replace(p,exposure=46),)
            if reason=="rival": a.xy[8,12]=a.xy[8,0]
            with self.subTest(reason=reason),patch.object(events.contact_motion,"detect",return_value=pivots):
                v=analyser(a)
                self.assertFalse(v.impulses)
                self.assertFalse(any(s.slot==0 for s in v.spells))

    def test_competing_camera_or_authenticated_archive_vetoes_impulse(self):
        a,p=redirected()
        ground=contact.grounded(a,a.direct,a.contact_blocked,a.boundaries)
        trace=contact.Trace(np.full(len(a.xy)*5,-1),np.ones((len(a.xy)*5,2)),np.arange(len(a.xy)*5)/30)
        trace.owner[41]=11
        self.assertEqual(events._impulses(a,ground,trace,(p,)),{})
        hist={"spells":[dict(first=7,last=9,slot=11,eligible=True,measured=2)]}
        self.assertFalse(any(s.slot==0 for s in events.raw_controls(a,historic=hist,impulses={8:p})))

    def test_pass_out_is_distinct_from_interception(self):
        a,_=example()
        spell=events.Spell(2,5,0,4)
        shot=events.Event("pass",5,11,0,"failure","inaccurate_pass_out")
        touch=events.Event("control",2,5,0,"observed","grounded_control")
        possession.bind(analyser(a),touch,spell,None,[shot])
        self.assertEqual(touch.data["control_result"],"inaccurate_pass_out")
        self.assertEqual(touch.data["next_control"],"unclear")
