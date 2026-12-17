from itertools import product
import unittest

import numpy as np

from siege_engine.scouting import possession
from siege_engine.scouting.events import Event, Spell
from siege_engine.scouting.contact import Trace
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE
from .test_contacts import analyser, example


class PossessionTests(unittest.TestCase):
    def test_sparse_viterbi_matches_exhaustive_max_marginals(self):
        rng=np.random.default_rng(16)
        step=possession.transitions()
        for reset in (np.array([True,False,False,False]),np.array([True,False,True,False])):
            candidates=np.array([[slot,22,23,24,25] for slot in (6,2,2,14)],np.uint8)
            emit=rng.normal(size=candidates.shape)
            chosen,gaps=possession.viterbi(candidates,emit,reset)
            scores=[]
            for cols in product(range(5),repeat=4):
                states=candidates[np.arange(4),cols]
                value=sum(emit[np.arange(4),cols])+sum(step[states[t-1],states[t]]
                       for t in range(1,4) if not reset[t])
                scores.append((value,states))
            best,winner=max(scores,key=lambda item:item[0])
            np.testing.assert_array_equal(chosen,winner)
            for i,s in enumerate(chosen):
                alternative=max(v for v,path in scores if path[i]!=s)
                self.assertAlmostEqual(gaps[i],best-alternative,places=10)

    def test_all_26_states_and_no_future_smearing_across_cut(self):
        track,_=example()
        states=analyser(track).path.states
        self.assertTrue((states==0).all())
        track.flags[12]|=CUT
        expected=analyser(track).path
        track.xy[12:,22]=[62,40]
        track.xy[14,22]=track.xy[14,21]
        track.xy[15,22]=track.xy[15,0]
        track.xy[15,11]=track.xy[15,22]
        track.flags[16]|=AIR
        track.source[17,22]=ESTIMATE
        result=analyser(track).path
        np.testing.assert_array_equal(expected.states[:12],result.states[:12])
        np.testing.assert_array_equal(expected.margin[:12],result.margin[:12])
        self.assertEqual(list(result.states[15:18]),[possession.CONTEST,possession.FLIGHT,possession.UNSEEN])
        self.assertEqual(sum(result.summary().values()),len(track.pts))
        self.assertEqual(result.states[13],possession.LOOSE)
        for slot in range(22):
            track,_=example(8)
            track.xy[:,22]=track.xy[:,slot]
            self.assertTrue((analyser(track).path.states==slot).all())

    def test_velocity_rejects_fast_single_crossing_and_does_not_make_measurements(self):
        track,_=example()
        track.xy[:,22,0]=52.5+(np.arange(24)-8)*3.1
        view=analyser(track)
        self.assertEqual(view.path.states[8],possession.LOOSE)
        self.assertFalse(any(s.slot==0 for s in view.spells))
        track,_=example()
        track.source[6:9,22]=ESTIMATE
        view=analyser(track)
        self.assertTrue((view.path.states[6:9]==possession.UNSEEN).all())
        self.assertEqual([(s.first,s.last) for s in view.spells],[(0,5),(9,23)])

    def test_two_conflicting_feet_deny_a_prior_owner(self):
        track,_=example()
        owner=np.full(120,-1)
        owner[40:42]=7
        trace=Trace(owner,np.zeros((120,2)),np.arange(120)/30)
        from siege_engine.scouting.events import raw_controls
        spans,path=raw_controls(track,trace,with_path=True)
        self.assertEqual(path.states[8],possession.CONTEST)
        self.assertEqual([(s.first,s.last) for s in spans],[(0,7),(9,23)])

    def test_at_most_one_terminal_and_separate_next_holder(self):
        track,_=example()
        view=analyser(track)
        spell,nxt=Spell(0,5,0,6),Spell(7,11,15,5)
        for kind,out,reason,code,holder in (
            ("pass","failure","interception","intercepted_pass","opponent"),
            ("pass","success","team_reception","completed_pass","teammate"),
            ("pass","unresolved","possible_deflection","unverified_release","unclear"),
            ("shot","failure","keeper_stop","shot","unclear"),
            ("clearance","observed","no_target_lane","clearance","unclear"),
            ("lost","failure","controlled_takeaway","tackle_lost","opponent")):
            with self.subTest(kind=kind,reason=reason):
                touch=Event("control",0,5,0,"observed","grounded_control")
                possession.bind(view,touch,spell,nxt,[Event(kind,5,7,0,out,reason)])
                self.assertEqual(touch.data["control_result"],code)
                self.assertEqual(touch.data["next_control"],holder)
        self.assertEqual(possession.classify(view,spell,None,[])[0],"unobserved_cut")
        self.assertEqual(possession.classify(view,spell,Spell(7,10,0,4),[])[0],"carry_retained")

    def test_tied_or_invalid_lattices(self):
        states=np.tile(np.array([2,10,22],np.int16),(4,1))
        reset=np.ones(4,bool)
        path,margin=possession.viterbi(states,np.zeros((4,3)),reset)
        np.testing.assert_array_equal(path,2)
        np.testing.assert_array_equal(margin,0.)
        with self.assertRaises(ValueError):
            possession.viterbi(states,np.full((4,3),np.nan),reset)
        with self.assertRaises(ValueError):
            possession.viterbi(states+4,np.zeros((4,3)),reset)
