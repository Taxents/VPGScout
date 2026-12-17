"""Anonymous source motion must never recover a person from a score change."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

from siege_engine.scouting import strikes
from siege_engine.scouting.events import Event, SUCCESS
from siege_engine.scouting.goal_motion import Arrival
from siege_engine.scouting.value import samples
from siege_engine.tracking.timeline import CUT
from .test_contacts import example,analyser


def approach():
    path=tuple((q,0) for q in range(32,43))
    motion=Arrival(1,6,8,32,42,32/30,42/30,"near_line",(24.,0.),None,
                   (96.,34.),(104.,34.),path,(),.15,(),0,(33.,35.),.86,False,True)
    return strikes.Threat(0,motion,path,(32,1))


def marker():
    return dict(at=8,side=0,direction=1,display="1-0",read=14)


class SourceTests(TestCase):
    def setUp(self):
        track,self.obs=example()
        self.view=analyser(track)
        # example() holds a ball stationary at midfield. This test injects
        # a separate observed boot/path near the penalty spot instead.
        self.view.contact[:]=-1
        self.view.threats=(approach(),)
        self.view.finishes=[marker()]
        self.view.orientation=0
        self.view.events=[]
        self.track=track

    def test_scored_launch_is_anonymous_and_does_not_make_an_xg_origin(self):
        self.view._team_finishes()
        self.view._team_finishes()
        shot,=self.view.events
        self.assertEqual((shot.kind,shot.start,shot.end,shot.outcome),("shot",6,8,SUCCESS))
        self.assertIsNone(shot.slot)
        self.assertFalse(shot.credits)
        self.assertNotIn("origin",shot.data)
        self.assertEqual(samples([shot]),dict(chances=[],controls=[]))
        self.assertEqual(shot.data["optical"]["contact"],(32,1))

    def test_no_physical_boot_no_attempt(self):
        self.view.threats=(replace(approach(),boot=None),)
        self.view._team_finishes()
        e,=self.view.events
        self.assertEqual(e.kind,"goal")
        self.assertIn("optical",e.data)
        self.assertEqual(e.credits,{})

    def test_same_anonymous_attempt_exists_before_score_is_read(self):
        self.view.finishes=[]
        self.view._team_finishes()
        shot,=self.view.events
        self.assertEqual((shot.kind,shot.start,shot.end,shot.outcome),("shot",6,8,"unresolved"))
        self.assertEqual(shot.data["release"],"close_body_and_path")
        self.assertEqual(shot.credits,{})

    def test_close_flight_can_be_settled_by_a_complete_ledger(self):
        self.view.score=(1,0)
        self.view.finishes=[dict(marker(),at=20,read=21)]
        self.view._team_finishes()
        shot,goal=self.view.events
        self.assertEqual((shot.kind,shot.outcome,shot.reason),("shot","failure","attempt_without_goal"))
        self.assertEqual((goal.kind,goal.start),("goal",20))
        self.assertEqual(shot.credits,{})

    def test_a_score_cannot_rescue_crosses_delayed_boot_or_competing_contacts(self):
        m=approach().motion
        for change in (dict(incoming=(8.,2.)),dict(incoming=(15.,26.)),
                       dict(line_y=(37.8,43.)),dict(kind="lost"),dict(held_error=1.)):
            self.view.threats=(replace(approach(),motion=replace(m,**change)),)
            self.view.events=[]
            self.view.goals.clear()
            self.view._team_finishes()
            self.assertEqual([e.kind for e in self.view.events],["goal"])
        for boot,owner in (((40,1),-1),((32,1),0),((32,1),16)):
            self.view.threats=(replace(approach(),boot=boot),)
            self.view.contact[7]=owner
            self.view.events=[]
            self.view.goals.clear()
            self.view._team_finishes()
            self.assertEqual([e.kind for e in self.view.events],["goal"])

    def test_sign_score_conflicts_and_unrelated_approaches_cannot_claim_a_goal(self):
        for m in (dict(direction=-1),dict(side=1),dict(at=10),dict(display=""),dict(read=4)):
            f=dict(marker(),**m)
            self.assertIsNone(strikes.scored([approach()],[f],f))
        f=marker()
        self.assertIsNone(strikes.scored([approach()]*2,[f],f))
        self.assertIsNone(strikes.scored([approach()],[f,f],f))
        rev=replace(approach(),motion=replace(approach().motion,kind="reversal"))
        self.assertIsNone(strikes.scored([rev],[f],f))

    def test_a_validated_other_release_and_its_credits_are_never_reclassified(self):
        release=Event("pass",5,7,0,"success","to_teammate")
        self.view.events.append(release)
        self.view._team_finishes()
        self.assertEqual([x.kind for x in self.view.events],["pass","goal"])
        self.assertIs(self.view.events[0],release)
        self.view.events=[Event("shot",6,8,0,"success","score_change")]
        self.view._team_finishes()
        self.assertEqual(len(self.view.events),1)
        self.assertEqual(self.view.events[0].slot,0)
        self.assertIn("optical",self.view.events[0].data)

    def test_board_can_pair_only_one_credible_bearing_and_no_later_shot_or_cut(self):
        data=dict(team="HOME",timestamp_s=2.5,score="1-0")
        self.track.meta.update(board=dict(qualified=True,changes=[data]))
        def match(items=(approach(),),side=0):
            found=[]
            strikes.supplement(self.track,items,found,side)
            return found
        f,=match()
        self.assertEqual((f["at"],f["side"],f["direction"]),(8,0,1))
        self.assertFalse(match([approach()]*2))
        self.assertFalse(match(side=1))
        self.assertFalse(match(side=None))
        with patch.dict(self.track.meta["board"],qualified=False):
            self.assertFalse(match())
        with patch.dict(self.track.meta["board"],clock_reset=True):
            self.assertFalse(match())
        with patch.dict(self.track.meta["board"],changes=[data]*2):
            self.assertFalse(match())
        self.track.flags[10]|=CUT
        self.assertFalse(match())

    def test_approach_direction_registration_duration_and_strength_are_frozen_first(self):
        m=approach().motion
        with patch.object(strikes.goal_motion,"bearings",return_value=(None,(m,))), \
             patch.object(strikes,"_extend",return_value=m.references), \
             patch.object(strikes,"_boot",return_value=None):
            sense=np.ones(24,int)
            self.assertEqual(len(strikes.proposals(self.track,self.obs,sense)[1]),1)
            sense[7]=-1
            self.assertFalse(strikes.proposals(self.track,self.obs,sense)[1])
        for bad in (dict(registered=False),dict(incoming=(4.,0.)),dict(end_time=m.start_time+.12),
                    dict(references=m.references[:4]),dict(line_error=2.3)):
            with patch.object(strikes.goal_motion,"bearings",return_value=(None,(replace(m,**bad),))):
                self.assertFalse(strikes.proposals(self.track,self.obs,np.ones(24,int))[1])

    def test_backwards_extension_stops_at_cut_or_real_gap(self):
        m=approach().motion
        view=SimpleNamespace(times=np.arange(80)/30,group=np.ones(80,int),
              floor=np.zeros((80,2,2)),quality=np.zeros((80,2)))
        view.floor[:,0,0]=np.arange(80)*.8
        view.floor[:,0,1]=34
        view.quality[:,0]=.95
        view.group[:25]=0
        self.assertEqual(strikes._extend(view,m)[0][0],25)
        view.quality[26:28]=0
        self.assertEqual(strikes._extend(view,m)[0][0],28)
        view.quality[29]=0
        self.assertNotIn((29,0),strikes._extend(view,m))
