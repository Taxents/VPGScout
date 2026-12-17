"""A shot can span an occlusion only with evidence on both flanks."""
import unittest

import numpy as np

from siege_engine.scouting import goal_motion, optical_attempts, strikes
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.events import Analyse
from siege_engine.tracking.timeline import CAMERA
from .test_goal_motion import approach


def scenario(sign=1):
    track,obs=approach(sign=sign,n=15,first=7,last=27,end=104.9,vx=22.,y=34.)
    obs.ball[14:16]=0
    optic=goal_motion._view(track,obs)
    track.xy[:,0]=optic.floor[7,1]
    track.source[:,0]=CAMERA
    obs.bodies[1,0,:4]=[*obs.ball[7,1,:2],31,.91]
    return track,obs,np.full(len(track.pts),sign)


class BracketTests(unittest.TestCase):
    def test_only_the_two_real_measurements_are_named_as_gap_ends(self):
        for sign in (-1,1):
            track,obs,d=scenario(sign)
            strength=obs.ball.copy()
            _,threats=strikes.proposals(track,obs,d)
            hit,=threats
            self.assertEqual(hit.boot,(7,0))
            self.assertEqual(hit.gap,(13,16))
            self.assertFalse(any(q in (14,15) for q,j in hit.path))
            self.assertEqual(hit.audit()["bracket"],(13,16))
            np.testing.assert_array_equal(strength,obs.ball)

    def test_changed_boot_plane_direction_clock_or_shape_never_join(self):
        for fault in ("no_boot","incorrect_side","camera","longer","turn","competing",
                      "clock","pose","missing_early_registration","late","weak"):
            with self.subTest(fault=fault):
                tr,obs,d=scenario()
                if fault=="no_boot": obs.bodies[1,0]=0
                if fault=="incorrect_side": d[:]=-1
                if fault=="camera": obs.cut[3]=True
                if fault=="longer": obs.ball[13]=0
                if fault=="turn": obs.ball[7:12,1,1]+=np.arange(5,0,-1)*9.
                if fault=="competing":
                    obs.ball[14,2]=obs.ball[13,1]
                    obs.ball[14,2,1]+=8.
                if fault=="clock": obs.pts[14]=obs.pts[13]
                if fault=="pose": d[:2]*=-1
                if fault=="missing_early_registration": obs.radar[:3]=0
                if fault=="late": obs.ball[16:19]=0
                if fault=="weak": obs.ball[7:14,1,2]=.51
                self.assertFalse(any(m.gap for m in strikes.proposals(tr,obs,d)[1]))

    def test_opposing_midpoint_contact_blocks_bracket(self):
        tr,obs,d=scenario()
        from siege_engine.scouting.contact import Trace
        times=obs.pts.astype(float)/30000.
        owners=np.full(len(times),-1)
        owners[15]=13
        trace=Trace(owners,np.zeros((len(times),2)),times)
        self.assertFalse(any(m.gap for m in strikes.proposals(tr,obs,d,trace=trace)[1]))

    def test_team_only_even_if_the_boot_is_recognized(self):
        tr,obs,d=scenario()
        view=Attribution(tr,{},allow_keeper=False)
        view.direction[:]=d
        analysis=Analyse(tr,view,observations=obs)
        hit,=analysis.threats
        release=optical_attempts.propose(analysis,obs,analysis.optical,hit)
        self.assertIsNotNone(release)
        self.assertEqual(release.proof,"bracketed_body_and_path")
        self.assertIsNone(release.slot)
        self.assertIsNone(release.origin)
        analysis.contact[3]=15
        self.assertIsNone(optical_attempts.propose(analysis,obs,analysis.optical,hit))
