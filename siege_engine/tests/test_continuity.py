"""An intervening claim needs independent exposures. It cannot change the path."""
import unittest
import numpy as np

from siege_engine.scouting import continuity,possession
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.events import Analyse, Spell
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import AIR, CUT, ESTIMATE, ORIGIN, SCALE
from .test_contacts import example


def geometry(receiver=0):
    track,obs=example()
    anchors=np.array([[42.,26.],[44.,41.],[50.,29.],[53.,40.],[56.,25.]])
    obs.radar[:,2:7,:2]=np.rint(anchors/SCALE+ORIGIN)
    obs.radar[:,2:7,2]=235
    obs.bodies[:,2:7,:2]=project(anchors,np.zeros(5),track.camera[0])
    obs.bodies[:,2:7,2:4]=[32.,.93]
    base=np.array([49.,34.])
    finish=np.array([52.,34.]) if receiver==0 else np.array([59.,34.])
    n=len(track.pts)
    span=np.clip((np.arange(5*n)-37.)/20.,0.,1.)
    ball=base+span[:,None]*(finish-base)
    track.xy[:,22]=ball[2::5]
    track.xy[:,0]=base if receiver else track.xy[:,22]
    if receiver:
        track.xy[:,receiver]=finish
    track.source[8:11,22]=ESTIMATE
    obs.bodies[:,0]=0
    obs.ball[:,0,:2]=project(ball,np.zeros(len(ball)),np.repeat(track.camera,5,axis=0))
    obs.ball[:,0,2]=.91
    # None of the three absent centres is independently measurable. Each
    # has two flanking exposures on the original camera clock.
    obs.ball[[42,47,52]]=0
    return track,obs


def reader(track,obs):
    identity=Attribution(track,{},allow_keeper=False)
    identity.direction[:]=1
    return Analyse(track,identity,observations=obs)


class LinkTests(unittest.TestCase):
    def test_geometry_does_not_override_an_intervening_decision(self):
        tr,obs=geometry()
        view=reader(tr,obs)
        self.assertIsNotNone(continuity.prove(view,7,11,0,0))
        for state in (possession.CONTEST,possession.FLIGHT,1,11):
            with self.subTest(state=state):
                view.path.states[9]=state
                self.assertIsNone(continuity.prove(view,7,11,0,0))

    def test_receiving_side_is_read_only_after_the_identical_physical_proof(self):
        for slot,code in ((0,"carry_retained"),(7,"teammate_reception"),(16,"opponent_reception")):
            tr,obs=geometry(slot)
            view=reader(tr,obs)
            before=tr.arrays()
            snapshots={k:v.copy() for k,v in before.items()}
            evidence={}
            result=possession.classify(view,Spell(4,7,0,4),Spell(11,14,slot,4),[],evidence=evidence)
            self.assertEqual(result,(code,11))
            self.assertEqual(evidence["source_link"]["hidden"],[1,2,3])
            self.assertFalse(any(q in (42,47,52) for q,j in evidence["source_link"]["references"]))
            self.assertFalse(view.events or view.changes or view.provider)
            for k,value in tr.arrays().items():
                np.testing.assert_array_equal(value,snapshots[k])

    def test_block_conflicting_time_foot_route_and_registration(self):
        for fault in ("air","hole","phase","cover","board","player","cut","disputed","turn","competing"):
            tr,obs=geometry()
            if fault=="air": tr.flags[9]|=AIR
            if fault=="hole": obs.ball[43:50]=0
            if fault=="phase": obs.pts[44]=obs.pts[43]
            if fault=="cover": tr.xy[9,11]=tr.xy[9,22]
            if fault=="board": obs.radar[:]=0
            if fault=="player": tr.source[9,0]=ESTIMATE
            if fault=="cut": tr.flags[9]|=CUT
            if fault=="disputed": tr.disputes[9]|=1<<22
            if fault=="turn": tr.xy[9,22]+=[2.,4.]
            if fault=="competing":
                obs.ball[46,1]=obs.ball[46,0]
                # At this zoom eight pixels are still within the same
                # 60 cm footprint. Separate the two physical candidates.
                obs.ball[46,1,0]+=18.
            with self.subTest(fault=fault):
                view=reader(tr,obs)
                if fault=="competing":
                    separation=np.linalg.norm(view.optical.floor[46,1]-view.optical.floor[46,0])
                    self.assertTrue(.60<separation<1.65)
                self.assertIsNone(continuity.prove(view,7,11,0,0))
