"""An opposing result cannot manufacture a pass or an interception."""
import unittest
import numpy as np

from siege_engine.scouting import departures
from siege_engine.scouting.events import FAILURE, Spell
from siege_engine.tracking.timeline import CUT, ESTIMATE
from .test_contacts import analyser,example
from .test_duels import approach,challenges


def touchline():
    a,_=example()
    a.xy[:,0]=[46,6]
    a.xy[:,1]=[49.4,1.3]
    a.xy[:4,22]=[46.,6.]
    a.xy[4:9,22]=[[46.,4.4],[46.,2.85],[46.,1.4],[46.,-.55],[46.,-1.6]]
    a.xy[9:,22]=[46.,-1.6]
    return a


class DepartureTests(unittest.TestCase):
    def test_recorded_exit_is_not_an_interception(self):
        for mirror in (False,True):
            a=touchline()
            if mirror:a.xy[:]=[105.,68.]-a.xy
            v=analyser(a)
            action=v._release(Spell(0,3,0,4),None,-1 if mirror else 1)
            self.assertEqual((action.kind,action.outcome,action.reason),("pass",FAILURE,"inaccurate_pass_out"))
            self.assertEqual(action.end,7)
            self.assertEqual(action.data["confirmed_tick"],8)
            self.assertEqual(action.data["destination"],[46.,0.])
            self.assertNotIn("receiver_slot",action.data)
            self.assertEqual([e.kind for e in v.events],["pass","lost"])

    def test_cut_unseen_point_rival_and_bounce_remove_exit(self):
        for issue in ("cut","missing","dispute","rival","bounce","start","isolated","corner"):
            a=touchline()
            if issue=="cut": a.flags[8]|=CUT
            if issue=="missing": a.source[7,22]=ESTIMATE
            if issue=="dispute": a.disputes[6]=1<<22
            if issue=="rival": a.xy[6,11]=[46.,1.8]
            if issue=="bounce": a.xy[8:,22]=[46.,.3]
            if issue=="start": a.xy[3,22,1]=-1
            if issue=="isolated": a.xy[7:,22,1]=-.38
            if issue=="corner": a.xy[7,22,0]=-1
            with self.subTest(issue=issue):
                v=analyser(a)
                self.assertIsNone(departures.crossing(v,3,8,0))

    def test_goal_mouth_is_not_a_pass_out(self):
        a=touchline()
        a.xy[:,22]=np.column_stack((105.-a.xy[:,22,1],np.full(len(a.pts),34.)))
        self.assertIsNone(departures.crossing(analyser(a),3,8,0))

    def test_dribble_speed_and_a_two_boot_change_are_not_pass_intent(self):
        a,_=example()
        a.xy[:,22,0]+=np.arange(len(a.xy))*1.28
        a.xy[:,0]=a.xy[:,22]
        a.xy[:,1]=[85,34]
        v=analyser(a)
        self.assertFalse(departures.separates(v,3,5,0))
        self.assertIsNone(v._release(Spell(0,3,0,4),None,1))
        a,_=example()
        a.xy[:,12]=[54.4,34]
        a.xy[5:,22]=[54.4,34]
        a.xy[:,1]=[72,34]
        v=analyser(a)
        events=v.build()
        self.assertFalse(any(e.kind=="pass" and e.start==4 for e in events))
        won,=[e for e in events if e.kind=="won"]
        self.assertEqual(won.data["control_result"],"tackle_won")
        self.assertFalse(won.data["interception"])

    def test_off_lane_cover_is_distinct_from_two_primary_challengers(self):
        a=approach(take=True)
        a.xy[:,13]=[51.4,38.2]
        e,=challenges(a)
        self.assertEqual((e.start,e.slot,e.outcome),(1,12,"success"))
        a.xy[:,13]=[54.3,34.4]
        self.assertFalse(challenges(a))
