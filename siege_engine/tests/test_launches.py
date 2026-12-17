"""An initial flight never supplies its own target, fate or player credit."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.scouting import contact, goal_motion, launches
from siege_engine.tracking.timeline import CUT, ESTIMATE
from .test_contact_motion import _scene
from .test_contacts import analyser


class LaunchTests(unittest.TestCase):
    def test_release_has_a_unique_clocked_ray_and_independent_registration(self):
        for fault in ("valid","cross","stationary","cut","duplicate","unseen","wrong_foot","dispute","gap"):
            a,o,c=_scene(fault if fault in ("cross","stationary") else "release")
            if fault=="cut": a.flags[9]|=CUT
            if fault=="duplicate":
                o.ball[c,4]=o.ball[c,3]
                o.ball[c,3,0]-=7
                o.ball[c,4,0]+=7
            if fault=="unseen": o.radar[:]=0
            if fault=="wrong_foot": a.xy[8,14]=a.xy[8,6]; a.source[8,14]=a.source[8,6]
            if fault=="dispute": a.disputes[9]=1<<6
            if fault=="gap": o.pts[c+1]=np.iinfo(np.int64).min
            v=analyser(a)
            v.optical=goal_motion._view(a,o)
            v.trace=contact.trace(a,o,view=v.optical)
            result=launches.read(v,o)
            with self.subTest(fault=fault):
                if fault!="valid":
                    self.assertFalse(result)
                else:
                    hit=result[8,6]
                    self.assertEqual(len(hit.references),7)
                    np.testing.assert_allclose(hit.velocity,(19.,2.),atol=.01)
                    self.assertIn("floor_velocity",hit.audit())

    def test_native_samples_can_corroborate_an_unmeasured_second_core(self):
        a,o,c=_scene("release")
        a.source[9:13,22]=ESTIMATE
        v=analyser(a)
        v.optical=goal_motion._view(a,o)
        v.trace=contact.trace(a,o,view=v.optical)
        v.launches=launches.read(v,o)
        self.assertIn((8,6),v.launches)
        self.assertFalse(a.direct[9,22])
        self.assertFalse(v.events)
        v.trace.owner[c+2]=13
        self.assertFalse(launches.read(v,o))

    def test_a_chipped_ball_must_separate_from_a_prior_observed_keeper(self):
        a,o,c=_scene("release",legacy=True)
        a.xy[:,6]=[52.,34.]
        a.xy[:9,22]=a.xy[:9,6]
        a.xy[8,22]=[52.5,34.]
        v=analyser(a)
        o.ball[c-5]=0
        o.ball[c-3:c-1]=0
        v.optical=goal_motion._view(a,o)
        stamps=np.arange(c,c+7)
        rays=np.full(7,3)
        def run(points,keeper=6):
            with patch.object(v,"keeper",return_value=keeper),patch.object(goal_motion,"_depth",return_value=points):
                return launches._lift(v,o,8,6,stamps,rays)
        good=tuple(goal_motion.Depth(c+k,10,(53.+.7*k,34.+.45*k),1.+.32*k,.24) for k in (0,2,4,6))
        self.assertIsNotNone(run(good))
        self.assertIsNone(run(good,7))
        self.assertIsNone(run(good[:2]))
        from dataclasses import replace
        for changes in (dict(xy=(60.,50.)),dict(z=5.8),dict(error=1.6)):
            self.assertIsNone(run((good[0],replace(good[1],**changes),*good[2:])))
        v.direct[7,22]=False
        self.assertIsNone(run(good))
