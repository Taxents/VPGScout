import json
import unittest

import numpy as np

from siege_engine.scouting.attribution import Attribution,Credit
from siege_engine.scouting.contact import trace
from siege_engine.scouting.events import Analyse,FAILURE,SUCCESS,UNKNOWN,Spell,controls,raw_controls
from siege_engine.scouting.profiles import Contribution,Profile,evidence
from siege_engine.tracking.timeline import AIR,CAMERA,CAMERA_OK,CUT,LIVE,REFERENCE,RESTART,Timeline
from siege_engine.vision.observations import Observations


def example(n=24):
    a=Timeline.empty(9,np.arange(n)*5+2,(1,30),clock="presentation",origin_pts=0)
    a.xy[:,:11,0]=np.linspace(3,44,11)
    a.xy[:,11:22,0]=np.linspace(65,102,11)
    a.xy[:,:22,1]=np.linspace(6,60,22)
    a.xy[:,0]=[52.5,34.]
    a.xy[:,22]=[52.5,34.]
    a.source[:]=CAMERA
    a.flags[:]=LIVE|CAMERA_OK
    a.camera[:]=[52.5,34,.1,.4,.0002,.8]
    o=Observations.empty(9,n,(1,30),clock="presentation",origin_pts=0)
    o.pts[:]=np.arange(n*5)
    o.bodies[:,0,:4]=[480,270,42,.95]
    o.ball[:,0]=[480,270,.9]
    o.live[:]=True
    return a,o


def analyser(a):
    identity=Attribution(a,{},allow_keeper=False)
    identity.direction[:]=1
    return Analyse(a,identity)


class ContactTests(unittest.TestCase):
    def test_intermediate_camera_peaks_are_bound_to_clock_foot_and_selected_ball(self):
        track,obs=example()
        self.assertTrue(trace(track,obs).support(4,0))
        obs.ball[20:25,1]=[465,270,.99]  # Competing ray is not the selected path.
        self.assertTrue(trace(track,obs).support(4,0))
        obs.ball[20:25,0]=[488,270,.91]
        self.assertFalse(trace(track,obs).support(4,0))
        obs.ball[20:25,0]=[480,270,.9]
        obs.pts[20:22]=np.iinfo(np.int64).min
        self.assertFalse(trace(track,obs).support(4,0))
        obs.pts[22]+=1
        with self.assertRaisesRegex(ValueError,"timestamps"):
            trace(track,obs)

    def test_spells_never_bridge_ball_dispute_restart_or_height(self):
        for field in ("conflict","restart","flag","height","missing","slot"):
            a,_=example()
            if field=="conflict":a.disputes[8]=1<<22
            if field=="slot":a.disputes[8]=1
            if field=="restart":a.flags[8]|=RESTART
            if field=="flag":a.flags[8]|=AIR
            if field=="height":a.z[8]=1.4
            if field=="missing":a.source[8,22]=REFERENCE
            old={"spells":[dict(first=0,last=23,slot=0,eligible=True,measured=24)]}
            for observations in (old,None):
                with self.subTest(field=field,historic=bool(observations)):
                    self.assertEqual([(s.first,s.last) for s in controls(a,observations)],[(0,7),(9,23)])

    def test_coincident_old_controls_and_crossing_ball_are_not_two_holders(self):
        a,_=example()
        old={"spells":[dict(first=0,last=11,slot=0,eligible=True,measured=12),
                       dict(first=9,last=18,slot=2,eligible=True,measured=10)]}
        # A previous holder on the far side of the pitch cannot override
        # the camera. The conflict is withheld, then fresh control resumes.
        self.assertEqual([(s.first,s.last,s.slot) for s in controls(a,old)],[(0,8,0),(19,23,0)])
        a.xy[12:19,22]=a.xy[12:19,2]
        a.xy[19:,22]=[53,47]
        self.assertEqual([(s.first,s.last,s.slot) for s in controls(a,old)],[(0,8,0),(12,18,2)])
        a.xy[:,22]=[53,47]
        a.xy[5:7,22]=[[51.2,34],[53.8,34]]
        self.assertFalse(any(s.slot==0 for s in raw_controls(a)))

    def test_contact_conflict_vetoes_completed_pass_and_individual_credit(self):
        a,_=example()
        a.xy[:,1]=[63,38]
        a.xy[:,22]=[63,38]
        a.xy[:4,22]=[52.5,34]
        a.xy[4:8,22]=[[55,34],[57,34],[58,36],[60.4,37]]
        a.xy[5,12]=[57,34]
        play=analyser(a)
        p=play._release(Spell(0,3,0,4),Spell(8,12,1,5),1)
        self.assertEqual((p.outcome,p.reason),(UNKNOWN,"intervening_touch"))
        self.assertNotIn("receiver",p.credits)
        self.assertEqual(play.provider,{})
        self.assertFalse(any(e.kind in ("won","lost") for e in play.events))

    def test_keeper_sweep_needs_same_verified_person_outside_box(self):
        a,_=example()
        a.xy[:,1]=[34,32]
        a.xy[:,12]=[23,32]
        a.xy[:4,22]=[34,32]
        a.xy[4:8,22]=[[31,32],[28,32],[26,32],[25,32]]
        a.xy[8:,22]=[23,32]
        play=analyser(a)
        play.identity.roster={81:dict(role="GK")}
        play.identity.credits[8,12]=Credit(81,12,1,.95,8,"handle",4,12,3)
        play._keeper_action(Spell(8,12,12,5),Spell(0,3,1,4),1)
        self.assertEqual([e.kind for e in play.events],["sweep"])
        play.identity.roster[81]["role"]="CB"
        play._keeper_action(Spell(8,12,12,5),Spell(0,3,1,4),1)
        self.assertEqual(len(play.events),1)

    def test_close_recovery_is_a_paired_change_and_not_an_interception(self):
        a,_=example()
        a.xy[:,12]=[54.4,34]
        a.xy[5:,22]=[54.4,34]
        play=analyser(a)
        play._transfer(Spell(1,4,0,4),Spell(5,9,12,5))
        play._transfer(Spell(1,4,0,4),Spell(5,9,12,5))
        self.assertEqual([(e.kind,e.outcome) for e in play.events],[("won",SUCCESS),("lost",FAILURE)])
        win=play.events[0]
        c=Contribution("event",8,99,"actor",1,win.kind,win.outcome,win.data,dict(role="CB",job="CB"))
        p=Profile()
        p.add(c,list(evidence(c,{})))
        card,rows=p.render((99,"S20","","CB"))
        self.assertEqual(json.loads(card[-1])["values"],{"won":1})
        self.assertEqual(len(rows),1)
        self.assertNotIn("lost",json.loads(card[-1])["values"])

    def test_cut_forbids_close_transfer_and_subframe_pairs(self):
        a,o=example()
        a.flags[5]|=CUT
        self.assertFalse(trace(a,o).support(5,0))
        a.xy[:,12]=[54.4,34]
        a.xy[5:,22]=[54.4,34]
        play=analyser(a)
        play._transfer(Spell(1,4,0,4),Spell(5,9,12,5))
        self.assertEqual(play.events,[])
