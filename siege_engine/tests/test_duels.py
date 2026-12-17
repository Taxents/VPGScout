"""Possession endpoints, primary pressure, take-ons and release attribution."""
import unittest

import numpy as np

from siege_engine.scouting import duels
from siege_engine.scouting.events import Event,FAILURE,SUCCESS,UNKNOWN,controls,raw_controls
from siege_engine.tracking.timeline import ABSENT,AIR,CUT,ESTIMATE
from .test_contacts import analyser,example


def approach(*,take=False,wide=False,reverse=False):
    a,_=example()
    y=11. if wide else 34.
    a.xy[:,0,0]=np.minimum(49.+np.arange(len(a.xy)),58.)
    a.xy[:,0,1]=y
    a.xy[:,12]=[54.,y+1.]
    a.xy[:,22]=a.xy[:,0]
    if take:
        a.xy[4:,0]=[53.,y]
        a.xy[5:,22]=[54.,y+1.]
    if reverse:
        a.xy[:]=[105.,68.]-a.xy
    return a


def challenges(a,*,release=None,reverse=False,all_events=False):
    view=analyser(a)
    if reverse:
        view.identity.direction[:]=-1
    if all_events:
        view.build()
    else:
        if release:
            view.events.append(Event(release,4,5,0,FAILURE,"test_release"))
        duels.annotate(view)
    return [e for e in view.events if e.kind=="duel"]


class DuelTests(unittest.TestCase):
    def test_isolated_shoulder_challenge_needs_the_ball_and_both_moving_bodies(self):
        for case in ("press","tackle","break","idle","cover","missing","dispute","release"):
            for reverse in (False,True):
                a,_=example()
                a.xy[:,0,0]=50.
                a.xy[:,0,1]=np.minimum(31+np.arange(len(a.xy)),35)
                a.xy[:,12]=[51.9,34.]
                a.xy[:2,12]=[[54.,34.],[53.,34.]]
                if case=="break":
                    a.xy[3:,0,0]=np.minimum(50+np.arange(1,len(a.xy)-2)*1.25,56.)
                    a.xy[3:,0,1]=np.minimum(34.5+np.arange(len(a.xy)-3),38.)
                if case=="idle":
                    a.xy[:,0]=[50.,33.]
                if case=="cover":
                    a.xy[:,13]=[50.8,34.4]
                if case=="missing":
                    a.source[1:3,22]=ESTIMATE
                if case=="dispute":
                    a.disputes[1:3]=1<<12
                a.xy[:,22]=a.xy[:,0]
                if case in ("tackle","release"):
                    a.xy[3:,22]=a.xy[3:,12]
                if reverse:
                    a.xy[:]=[105.,68.]-a.xy
                view=analyser(a)
                if reverse:
                    view.identity.direction[:]=-1
                if case=="release":
                    view.events.append(Event("pass",2,3,0,FAILURE,"interception"))
                duels.annotate(view)
                result=[e for e in view.events if e.kind=="duel"]
                with self.subTest(case=case,reverse=reverse):
                    if case in ("idle","cover","missing","dispute"):
                        self.assertFalse(any(e.start==2 for e in result))
                    else:
                        e,=result
                        expected={"tackle":SUCCESS,"break":FAILURE}.get(case,UNKNOWN)
                        self.assertEqual((e.start,e.slot,e.data["entry"],e.outcome),
                                         (2,12,"shoulder_challenge",expected))

    def test_running_reception_uses_only_pre_entry_measurements(self):
        a=approach()
        a.xy[:4,22,0]=[39.,42.1,45.2,48.5]
        a.xy[:,12]=[56.,35.]
        for take in (True,False):
            trial=approach()
            trial.xy[:]=a.xy
            if take:
                trial.xy[6:,0]=[54.9,34.]
                trial.xy[6:,22]=[56.,35.]
            e,=challenges(trial)
            self.assertEqual((e.start,e.data["entry"],e.data["approach_tick"]),(5,"running_reception",1))
            self.assertEqual(e.outcome,SUCCESS if take else FAILURE)
        a.source[3,22]=ESTIMATE
        self.assertFalse(any(e.data["entry"]=="running_reception" for e in challenges(a)))

    def test_stepping_into_a_moving_lane_is_distinct_from_idle_pressure(self):
        a=approach()
        a.xy[:,12,1]=np.maximum(34.5,39.4-np.arange(len(a.xy))*1.15)
        a.xy[:,12,0]=np.arange(len(a.xy))*.65+50.95
        e,=challenges(a)
        self.assertEqual((e.start,e.data["entry"]),(2,"closing_marker"))
        a.xy[:,0]=a.xy[:,22]=[49.,34.]
        self.assertEqual(challenges(a),[])

    def test_held_turn_requires_a_measured_retreat_without_a_release_or_cover(self):
        for mode in ("held","backpass","cover","missing","disputed","sideslip"):
            a=approach()
            a.xy[:,12]=[55.,34.]
            a.xy[5:10,0,0]=[54.,53.9,53.,52.,51.]
            a.xy[10:,0,0]=50.
            if mode=="sideslip":
                a.xy[5:,0,1]=np.minimum(34.+np.arange(len(a.xy)-5),39.)
            a.xy[:,22]=a.xy[:,0]
            if mode=="cover":
                a.xy[7:9,13]=[53.,33.]
            if mode=="missing":
                a.source[7,22]=ESTIMATE
            if mode=="disputed":
                a.disputes[7]=1<<12
            v=analyser(a)
            if mode=="backpass":
                v.events.append(Event("pass",7,11,0,FAILURE,"test_release"))
            duels.annotate(v)
            e,=[x for x in v.events if x.kind=="duel"]
            with self.subTest(mode=mode):
                if mode=="held":
                    self.assertEqual((e.outcome,e.reason,e.data["turn_tick"]),(SUCCESS,"contained_turn",5))
                    self.assertTrue(e.data["retained"])
                    self.assertFalse(e.data["last_defender"])
                    self.assertFalse(any(x.kind in ("won","lost") for x in v.events))
                else:
                    self.assertEqual(e.outcome,UNKNOWN)

    def test_paired_contact_cannot_override_a_release_or_third_foot(self):
        from .test_contacts import analyser
        from unittest.mock import patch
        from siege_engine.scouting.exchange import Change
        for code in (1,2,3,4):
            v=analyser(approach(take=True))
            physical=Change(code,4,5,0,12,((22,3),(27,1)),((21,4,0,3),(28,5,12,1)))
            with patch.object(v.exchange,"between",return_value=physical):
                result=v.build()
            e,=[p for p in result if p.kind=="duel"]
            pairs=[p for p in result if p.kind in ("won","lost")]
            with self.subTest(code=code):
                self.assertEqual(e.data["exchange"]["code"],code)
                self.assertEqual(len(pairs),2 if code==2 else 0)
                self.assertEqual(e.outcome,SUCCESS if code==2 else UNKNOWN)
                if code==1:
                    self.assertEqual(e.reason,"ball_released")
                    self.assertFalse(any(p.kind=="pass" for p in result))
                if code==2:
                    self.assertEqual(pairs[0].data["exchange"],pairs[1].data["exchange"])

    def test_win_and_loss_use_the_same_isolated_entry_on_either_wing(self):
        for wide in (False,True):
            for reverse in (False,True):
                for take in (True,False):
                    with self.subTest(wide=wide,reverse=reverse,take=take):
                        e,=challenges(approach(take=take,wide=wide,reverse=reverse),reverse=reverse,all_events=True)
                        self.assertEqual((e.start,e.slot,e.data["attacker_slot"],e.data["wide"]),(1,12,0,wide))
                        self.assertEqual(e.outcome,SUCCESS if take else FAILURE)
                        self.assertEqual(e.end,5 if take else 7)

    def test_interception_shot_or_clearance_never_becomes_an_extra_tackle(self):
        a=approach(take=True)
        for release in ("pass","shot","clearance"):
            e,=challenges(a,release=release)
            self.assertEqual((e.end,e.outcome,e.reason),(4,UNKNOWN,"ball_released"))
        # A challenge beginning after a new controlled possession is separate.
        e,=challenges(a)
        self.assertEqual(e.outcome,SUCCESS)

    def test_second_defender_can_veto_while_disputed(self):
        a=approach(take=True)
        a.xy[:,13]=[54.,35.5]
        a.disputes[:]=1<<13
        self.assertEqual(challenges(a),[])
        a=approach(take=True)
        a.xy[4:,13]=[53.,33.]
        a.disputes[4:]=1<<13
        e,=challenges(a)
        self.assertEqual(e.outcome,UNKNOWN)
        self.assertIn(e.reason,("second_defender","pass_or_cover"))

    def test_unknown_flight_and_interruption_never_assign_a_win(self):
        for why in ("air","cut","disputed","hidden"):
            a=approach(take=True)
            if why=="air":
                a.flags[4]|=AIR
            if why=="cut":
                a.flags[4]|=CUT
            if why=="disputed":
                a.disputes[4]=1<<12
            if why=="hidden":
                a.source[4:7,22]=ESTIMATE
            with self.subTest(why=why):
                self.assertFalse(any(e.outcome!=UNKNOWN for e in challenges(a)))

    def test_approaching_an_idle_receiver_is_pressure_only(self):
        a=approach()
        a.xy[:,0]=a.xy[:,22]=[52.,34.]
        a.xy[:,12,0]=np.maximum(53.,59.-np.arange(len(a.xy)))
        self.assertEqual(challenges(a),[])

    def test_shielding_or_a_sideways_finish_does_not_imply_a_dribble(self):
        a=approach()
        a.xy[4:,0]=[53.,34.]
        a.xy[4:,22]=[53.,34.]
        a.xy[4:,12]=[51.2,35.]
        e,=challenges(a)
        self.assertEqual(e.outcome,FAILURE)  # Forward carry past the measured line.
        a.xy[4:,22]=[51.35,33.]
        self.assertFalse(any(e.outcome==FAILURE for e in challenges(a)))

    def test_a_rival_lost_at_the_bounce_cannot_supply_a_clear_reception(self):
        a,_=example()
        a.xy[5:7,12]=[52.6,34.]
        a.source[6,12]=ABSENT
        self.assertEqual([(s.first,s.last) for s in raw_controls(a)],[(0,4),(7,23)])
        old={"spells":[dict(first=0,last=23,slot=0,eligible=True,measured=24)]}
        self.assertEqual([(s.first,s.last) for s in controls(a,old)],[(0,4),(7,23)])

    def test_slot_crossing_breaks_a_hold_even_when_ball_stays_near(self):
        a,_=example()
        a.xy[:9,1]=[53.3,34.]
        a.xy[9:,1]=[51.7,34.]
        self.assertEqual([(s.first,s.last) for s in raw_controls(a)],[(0,8),(9,23)])
