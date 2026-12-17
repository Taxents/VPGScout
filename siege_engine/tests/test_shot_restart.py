"""An identified restart may only settle a preceding physical strike."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.scouting import shot_restart
from siege_engine.scouting.events import Spell
from siege_engine.scouting.shots import Attempt
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import ORIGIN, SCALE
from .test_shot_diagnostics import scenario
from .test_shots import fixture


def setup(sign=1, corner=True):
    n=64
    site=np.array([0.,0.]) if corner else np.array([5.5,24.84])
    if sign>0:
        site[0]=105.-site[0]
    ticks=slice(14,32)
    frames=slice(70,160)
    camera=np.tile([site[0],site[1]+3,.095,.60,.0002,.8],(5*n,1))
    v=SimpleNamespace(times=np.arange(5*n)/30.,group=np.zeros(5*n,int),
                      legacy=False,pose=camera,radar_ok=np.ones(n,bool),
                      metric=np.tile([1.,1.,0.,0.],(n,1)),
                      quality=np.zeros((5*n,4)),floor=np.zeros((5*n,4,2)))
    source=SimpleNamespace(radar=np.zeros((n,8,7)),bodies=np.zeros((n,8,7)),
                           ball=np.zeros((5*n,4,3)))
    v.quality[frames,0]=.95
    v.floor[frames,0]=site
    source.radar[ticks,0,:2]=site/SCALE+ORIGIN
    source.radar[ticks,0,2 if corner else 4]=235
    centre=project(site,np.array(0.),camera[0])
    source.bodies[29:33,0,:4]=[*centre,34,.91]
    scene=SimpleNamespace(obs=source,optical=v,n=n,xy=np.zeros((n,23,2)),groups=np.zeros(n,int),
                          identity=SimpleNamespace(direction=np.full(n,sign)),blocked=np.zeros(n,bool),
                          physical=np.ones((n,23),bool),contact=np.full(n,-1),
                          seconds=v.times[2::5].copy(),finishes=[],direct=np.ones((n,23),bool))
    scene.sign=lambda t,side:sign*(1-2*side)
    scene.continuous=lambda a,b:scene.groups[a]==scene.groups[b] and not scene.blocked[a:b+1].any()
    scene.xy[:,:22]=[site[0]-sign*12.,34.]
    scene.xy[ticks,22]=site
    if not corner:
        scene.xy[31,1]=site
        for t,shift in ((32,2.),(33,5.)):
            scene.xy[t,22]=site-[sign*shift,0.]
            v.floor[5*t+2,0]=scene.xy[t,22]
            v.quality[5*t+2,0]=.95
    return scene


class RestartTests(unittest.TestCase):
    @patch("siege_engine.scouting.goal_motion._registered",return_value=True)
    def test_corner_needs_the_right_team_boot_and_box_at_either_end(self, _):
        for sign in (-1,1):
            w=setup(sign)
            good=shot_restart.evidence(w,4,8,0)
            self.assertEqual(good["kind"],"corner")
            self.assertEqual(good["packed"],18)
            for change in ("wrong_team","second_team","empty","hidden_boot","no_hud",
                           "cut","wrong_side","score","touch","clock","flat","blocked"):
                with self.subTest(change=change):
                    w=setup(sign)
                    if change=="wrong_team":
                        w.obs.radar[:,0,2:4]=[0,255]
                    elif change=="second_team":
                        w.obs.radar[22,0,3]=240
                    elif change=="empty":
                        w.direct[:,:20]=False
                    elif change=="hidden_boot":
                        w.obs.bodies[:]=0.
                    elif change=="no_hud":
                        w.obs.radar[:]=0.
                    elif change=="cut":
                        w.groups[12:]=1
                    elif change=="wrong_side":
                        w.identity.direction[12:]*=-1
                    elif change=="score":
                        w.finishes=[dict(at=25,side=0)]
                    elif change=="touch":
                        w.contact[11]=21
                    elif change=="clock":
                        w.optical.times[50]=np.nan
                    elif change=="flat":
                        w.optical.times[65]=w.optical.times[64]
                    elif change=="blocked":
                        w.blocked[12]=True
                    self.assertIsNone(shot_restart.evidence(w,4,8,0))

    def test_ball_at_the_corner_without_registration_is_not_a_restart(self):
        self.assertIsNone(shot_restart.evidence(setup(),4,8,0))

    def test_goal_kick_needs_run_up_and_two_measured_departures(self):
        for sign in (-1,1):
            w=setup(sign,False)
            self.assertEqual(shot_restart.evidence(w,4,8,0)["departure"],[32,33])
            w.direct[33:,22]=False
            self.assertIsNone(shot_restart.evidence(w,4,8,0))
            w=setup(sign,False)
            w.optical.quality[5*32+2]=0
            self.assertIsNone(shot_restart.evidence(w,4,8,0))
            w=setup(sign,False)
            w.xy[14:32,0]=w.xy[14:32,22]
            self.assertIsNone(shot_restart.evidence(w,4,8,0))

    def test_anonymous_between_tick_strike_cannot_be_a_named_shot_or_pass(self):
        play=scenario(fixture(),goals=(10,))
        play.arrivals=[]
        play.departures=[(SimpleNamespace(foot=4),Attempt(
            5,10,0,None,"unresolved","optical_result_unconfirmed",{},True))]
        s=Spell(0,4,4,5)
        self.assertIsNone(play._shot(s,None,1))
        with patch("siege_engine.scouting.touch_evidence.departure",
                   side_effect=AssertionError("duplicated kick")):
            play._release(s,None,1)
        self.assertEqual(play.events,[])
        self.assertFalse(play.goals)
