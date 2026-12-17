"""Off-ball chance selection must not follow the identity or the eventual outcome."""
import unittest
from dataclasses import replace

import numpy as np

from siege_engine.scouting import offball
from siege_engine.scouting.attribution import Attribution,Cue
from siege_engine.scouting.events import Analyse,Event,Spell
from siege_engine.tests.test_contacts import example
from siege_engine.tracking.timeline import CUT,REFERENCE


def view(track, *, reverse=False, named=True):
    if reverse:
        track.xy[:,:,0] = 105-track.xy[:,:,0]
    roster = {802:{"side":1,"role":"CB"},101:{"side":0,"role":"ST"}}
    cues = [Cue(j,u,t,"handle") for j,u in ((12,802),(3,101)) for t in (3,4,8,10)]
    ids = Attribution(track,roster,cues if named else (),allow_keeper=False)
    ids.direction[:] = -1 if reverse else 1
    v = Analyse(track,ids)
    v.owner[:] = -1
    v.contact[:] = -1
    v.events.clear()
    v.spells.clear()
    return v


def pitch():
    tr,_ = example(24)
    tr.xy[:,0] = [56.,15.]
    tr.xy[:,22] = tr.xy[:,0]
    tr.xy[:,11:22,0] = [63.,69.,62.,66.,65.,61.,63.,61.,61.,70.,102.]
    tr.xy[:,11:22,1] = [8.,33.,54.,55.,43.,23.,19.,60.,8.,52.,34.]
    return tr


def departure(response="match", *, reverse=False, named=True):
    tr = pitch()
    progress = .8*np.clip(np.arange(len(tr.pts))-3,0,9)
    tr.xy[:,3,0] = 66+progress
    tr.xy[:,3,1] = 33.
    if response=="match":
        tr.xy[:,12,0] += progress
    if response=="handoff":
        tr.xy[:,14,0] = 68+.65*progress
        tr.xy[:,14,1] = 40.-np.minimum(progress*1.1,6.)
    if response=="two_runners":
        tr.xy[:,4] = tr.xy[:,3]
        tr.xy[:,4,1] += 2.
    if response=="no_initial_marker":
        tr.source[3,12] = REFERENCE
    if response=="cut":
        tr.flags[8] |= CUT
    if response=="rival":
        tr.xy[:,14] = [69.,34.]
        tr.disputes[3] = 1<<14
    if response=="vanish":
        tr.source[8:11,12] = REFERENCE
    v = view(tr,reverse=reverse,named=named)
    v.contact[:15] = v.owner[:15] = 0
    v.spells = [Spell(0,14,0,15)]
    return v


def reception(*, reverse=False, named=True, move_receiver=False, obscured=False):
    tr = pitch()
    phase = np.clip(np.arange(len(tr.pts))-4,0,4)
    tr.xy[:,22,0] = 51.+2*phase
    tr.xy[:,22,1] = 33.
    tr.xy[:,3] = [59.,33.]
    tr.xy[:,12,0] = 65.-.9*phase
    if move_receiver:
        tr.xy[:,12,0] = 61.4
        tr.xy[:,3,0] = 55.4+.9*phase
    if obscured:
        tr.xy[:,14] = [61.,34.]
        tr.disputes[8] = 1<<14
    v = view(tr,reverse=reverse,named=named)
    v.spells = [Spell(8,12,3,5)]
    v.contact[8:13] = v.owner[8:13] = 3
    return v


class OffBallTests(unittest.TestCase):
    def test_same_departure_precedes_opposite_outcomes_in_both_directions(self):
        for reverse in (False,True):
            for response,result in (("match","success"),("lost","failure")):
                v = departure(response,reverse=reverse)
                offball.annotate(v)
                e, = v.events
                self.assertEqual((e.kind,e.start,e.slot,e.outcome),("tracked",3,12,result))
                self.assertEqual((e.data["runner_slot"],e.data["holder_slot"],e.data["burst_end"]),(3,0,6))
                self.assertEqual(e.data["depth"],70.)
                self.assertEqual(e.data["burst_gain"],2.4)
                self.assertEqual(e.data["initial_gap"],3.)
                self.assertEqual(e.data["runner_advance"],5.6)
                self.assertEqual(e.data["arrival_lead"],3. if result=="success" else -2.6)
                self.assertTrue(e.data["delayed"])
                self.assertTrue(e.data["completed_run"])
                self.assertEqual({k:r.uid for k,r in e.credits.items()},{"actor":802,"runner":101})
                self.assertLessEqual(e.credits["actor"].identity_start,e.start)
                offball.annotate(v)
                self.assertEqual(v.events,[e])

    def test_original_defender_survives_emergency_cover_without_blame(self):
        v = departure("handoff")
        offball.annotate(v)
        e, = v.events
        self.assertEqual((e.slot,e.outcome,e.reason),(12,"unresolved","cover_or_handoff"))

    def test_hidden_and_disputed_cover_do_not_blame_the_original_marker(self):
        for observed in (False,True):
            with self.subTest(observed=observed):
                v = departure("handoff")
                v.direct[10,14] = v.known[10,14] = False
                if observed:
                    v.track.disputes[10] |= 1<<14
                else:
                    v.track.source[10,14] = REFERENCE
                offball.annotate(v)
                e, = v.events
                self.assertEqual(e.outcome,"unresolved")
                self.assertEqual(e.reason,"cover_or_handoff" if observed else "defensive_line_obscured")

    def test_no_assignment_to_a_replacement_marker_or_disputed_rival(self):
        for response in ("no_initial_marker","rival","two_runners"):
            with self.subTest(response=response):
                v = departure(response)
                offball.annotate(v)
                self.assertFalse(v.events)

    def test_interruptions_and_receipt_do_not_infer_a_result(self):
        for response,reason in (("cut","run_interrupted"),("vanish","marker_unconfirmed"),
                                ("receive","received_before_line"),("turnover","possession_changed")):
            v = departure(response)
            if response in ("receive","turnover"):
                v.contact[7] = 3 if response=="receive" else 14
            offball.annotate(v)
            e, = v.events
            self.assertEqual((e.outcome,e.reason),("unresolved",reason))
            if response!="vanish":
                self.assertNotIn("runner",e.credits)

    def test_no_new_duty_without_held_ball_or_when_existing_engagement_owns_it(self):
        for kind in ("passive","duel","tracked","run","won"):
            v = departure()
            if kind=="passive":
                v.contact[:]=v.owner[:]=-1
            else:
                v.events.append(Event(kind,5,11,3 if kind=="run" else 12,"unresolved","existing",
                                      dict(runner_slot=3,attacker_slot=3)))
            before = list(v.events)
            offball.annotate(v)
            self.assertEqual(v.events,before)

    def test_identity_and_pass_success_cannot_select_an_opportunity(self):
        rows = []
        for named,result in ((True,"success"),(False,"failure")):
            v = departure("lost",named=named)
            v.events.append(Event("pass",7,11,0,result,"test"))
            offball.annotate(v)
            e = v.events[-1]
            self.assertEqual(e.kind,"tracked")
            self.assertEqual(bool(e.credits),named)
            rows.append((e.kind,e.start,e.end,e.slot,e.outcome,e.data))
        self.assertEqual(rows[0],rows[1])

    def test_withdrawing_each_required_start_measurement_cannot_shift_the_departure(self):
        for slot in (22,0,3,12,20):
            with self.subTest(slot=slot):
                v = departure()
                v.direct[3,slot] = False
                offball.annotate(v)
                self.assertFalse(v.events)

    def test_missing_finish_or_long_gap_is_never_an_individual_result(self):
        for t,slot in ((10,3),(10,12),(7,3),(7,12)):
            with self.subTest(t=t,slot=slot):
                v = departure("lost")
                v.direct[t:t+2,slot] = False
                offball.annotate(v)
                e, = v.events
                self.assertEqual(e.outcome,"unresolved")
                if slot==12:
                    self.assertNotIn("actor",e.credits)
                else:
                    self.assertNotIn("runner",e.credits)

    def test_conflicting_account_within_a_fragment_suppresses_only_its_credit(self):
        for duty,slot in (("actor",12),("runner",3)):
            for other_slot in (slot,slot+1):
                with self.subTest(duty=duty,other_slot=other_slot):
                    v = departure("match")
                    c = v.identity.at(3,slot)
                    v.identity.credits[6,other_slot] = replace(c,slot=other_slot,
                                                             uid=c.uid if slot!=other_slot else 232)
                    offball.annotate(v)
                    e, = v.events
                    self.assertEqual(e.outcome,"success")
                    self.assertEqual(set(e.credits),{"actor","runner"}-{duty})

    def test_primary_onset_witness_is_never_extended_to_the_result(self):
        v = departure()
        c = v.identity.at(3,12)
        v.identity.credits[3,12] = replace(c,identity_start=3,identity_end=4)
        for t in range(4,11):
            v.identity.credits.pop((t,12),None)
        offball.annotate(v)
        e, = v.events
        self.assertEqual(e.credits["actor"].identity_end,4)
        self.assertGreater(e.end,4)

    def test_close_down_is_measured_defender_motion_not_an_inferred_win(self):
        for reverse in (False,True):
            v = reception(reverse=reverse)
            offball.annotate(v)
            e, = v.events
            self.assertEqual((e.kind,e.start,e.end,e.slot,e.outcome),("close_down",4,8,12,"observed"))
            self.assertEqual(e.data["receiver_slot"],3)
            self.assertEqual(e.data["closing_distance"],3.6)
            self.assertEqual(e.data["incoming_distance"],8.)
            self.assertEqual(set(e.credits),{"actor"})
            self.assertEqual(e.credits["actor"].uid,802)
            offball.annotate(v)
            self.assertEqual(v.events,[e])

    def test_receiver_motion_competition_and_missing_exposures_veto_pressure(self):
        for mode in ("moving_receiver","collision","ball_missing","foot_missing","duel","tracking"):
            with self.subTest(mode=mode):
                v = reception(move_receiver=mode=="moving_receiver",obscured=mode=="collision")
                if mode=="ball_missing":
                    v.direct[4:6,22]=False
                if mode=="foot_missing":
                    v.direct[6:8,12]=False
                if mode in ("duel","tracking"):
                    v.events.append(Event("duel" if mode=="duel" else "tracked",8,10,12,
                                          "unresolved","other",dict(attacker_slot=3,runner_slot=3)))
                before = list(v.events)
                offball.annotate(v)
                self.assertEqual(v.events,before)

    def test_missing_arrival_name_keeps_the_observation_anonymous(self):
        v = reception()
        del v.identity.credits[8,12]
        offball.annotate(v)
        event, = v.events
        self.assertEqual(event.kind,"close_down")
        self.assertFalse(event.credits)

    def test_intervening_touch_reversal_or_receiver_carry_invalidates_a_close_down(self):
        for mode in ("redirect","early_carry","about_face","teleport","aerial_rival"):
            with self.subTest(mode=mode):
                v = reception()
                if mode=="redirect":
                    v.redirects[6,9]=True
                elif mode=="early_carry":
                    v.owner[6]=3
                elif mode=="about_face":
                    v.xy[6,22,0]=51.
                elif mode=="teleport":
                    v.xy[5,22,0]=75.
                else:
                    v.events.append(Event("aerial",4,6,9,"success","other",dict(opponent_slot=12)))
                before = list(v.events)
                offball.annotate(v)
                self.assertEqual(v.events,before)


if __name__=="__main__":
    unittest.main()
