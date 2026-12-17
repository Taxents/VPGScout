from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np

from siege_engine.scouting import optical_attempts as app
from siege_engine.scouting.events import Spell
from siege_engine.tracking.timeline import CUT
from .test_contacts import example,analyser
from .test_strikes import approach,marker


class OpticalAttemptTests(unittest.TestCase):
    def test_complete_visual_ledger_required_to_rule_out_score(self):
        goals=[dict(marker(),side=1),dict(at=32,read=52,side=0,display="1-1")]
        self.assertTrue(app.ledger(goals,(1,1),1))
        self.assertTrue(app.ledger(goals[::-1],(1,1),1))
        for bad in ([],goals[:1],goals+[goals[1]],[goals[0],goals[0]],
                    [goals[0],dict(goals[1],side=1)],[goals[0],dict(goals[1],read=162)],
                    [goals[0],dict(goals[1],read=30)],[goals[0],dict(goals[1],display="2-1")]):
            self.assertFalse(app.ledger(bad,(1,1),1))
        self.assertFalse(app.ledger([],(0,0),0))
        self.assertFalse(app.ledger(goals,(0,2),1))
        self.assertFalse(app.ledger(goals,(1,1),None))

    def test_same_witness_across_three_scoring_outcomes(self):
        s=app.Release(approach(),6,0,(96.,34.),"control_and_path")
        score=app.judge(s,[marker()],True)
        miss=app.judge(s,[],True)
        lost=app.judge(s,[],False)
        self.assertEqual([x.outcome for x in (score,miss,lost)],["success","failure","unresolved"])
        self.assertEqual(score.data,miss.data)
        self.assertEqual(score.data,lost.data)
        self.assertEqual(score.goal_at,8)
        self.assertIsNone(app.judge(s,[marker(),marker()],True))
        self.assertIsNone(app.judge(s,[dict(marker(),side=1)],True))
        self.assertIsNone(app.judge(s,[dict(marker(),at=12)],True))

    def test_team_only_has_no_invented_slot_or_xg_feature(self):
        s=app.Release(approach(),6,None,None,"body_and_path")
        for e in (app.judge(s,[],False),app.judge(s,[marker()],True)):
            self.assertIsNone(e.slot)
            self.assertTrue(e.data.get("actor_withheld"))
            self.assertNotIn("origin",e.data)
            a,_=example()
            v=analyser(a)
            v._arrival(e)
            self.assertFalse(v.events[0].credits)
            self.assertEqual(v.events[0].data["side"],0)

    def test_trigger_does_not_consult_score_or_create_a_contact(self):
        track,_=example()
        w=analyser(track)
        a=approach()
        w.contact[:]=-1
        w.spells=[]
        with patch.object(app,"_contact",return_value=(6,0,np.array([96.,34.]))):
            m=app.propose(w,None,None,a)
            self.assertEqual(m.proof,"body_and_path")
            w.finishes=[marker()]
            self.assertEqual(app.propose(w,None,None,a),m)
            w.contact[7]=3
            self.assertIsNone(app.propose(w,None,None,a))
            w.contact[7]=-1
            for change in (dict(incoming=(7.,0.)),dict(incoming=(-32.,1.)),dict(registered=False),
                           dict(line_error=3.),dict(held_error=.7),dict(line_y=(41.,49.))):
                self.assertIsNone(app.propose(w,None,None,replace(a,motion=replace(a.motion,**change))))
        self.assertIsNone(app.propose(w,None,None,replace(a,boot=None)))

    def test_unmatched_spells_do_not_create_named_attempts(self):
        a,_=example()
        a.xy[:,0]=[96.,34.]
        a.xy[:,22]=[96.,34.]
        a.xy[7:,22]=[103.,34.]
        w=analyser(a)
        w.spells=[Spell(0,6,0,7)]
        h=replace(approach(),boot=None)
        v=SimpleNamespace(times=np.arange(80)/30,floor=np.full((80,1,2),[96.,34.]),
                          origin=np.full((80,2),[96.,100.]),height=np.full(80,30.))
        observed=app.propose(w,None,v,h)
        self.assertEqual((observed.start,observed.slot),(6,0))
        self.assertEqual(observed.origin,(96.,34.))
        v.floor[32]=[77.,56.]
        self.assertIsNone(app.propose(w,None,v,h))
        v.floor[32]=[96.,34.]
        a.flags[7]|=CUT
        w=analyser(a)
        self.assertIsNone(app.propose(w,None,v,h))
