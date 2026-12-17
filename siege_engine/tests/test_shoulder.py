"""A local registered header may corroborate measured shoulders, never colour alone."""
from collections import Counter
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.scouting.attribution import Attribution, Cue, tracklets
from siege_engine.scouting.recognition import _measured, bind
from siege_engine.scouting.shoulder import extend
from siege_engine.tests.test_recognition import observation, source
from siege_engine.tracking.timeline import CAMERA, CUT, ESTIMATE, PHASE, STOP


def _scene():
    track, obs = source(2200)
    obs.meta["timebase"] = track.meta["timebase"]
    obs.pts[2::5] = track.pts
    track.flags[[350,800,1150,1600]] |= CUT
    for j, x in zip((1,2,3,4,5,11,12,13,14,15,16), (5,23,30,35,42,100,82,75,70,65,58)):
        track.source[:,j] = CAMERA
        track.xy[:,j] = (x,34)
    obs.reads = [dict(observation(t),q=.99,neural=True)
                 for t in (100,102,480,482,1320,1322,1830,1832,940)]
    obs.markers[934:940] = 0
    obs.markers[945:947] = 0
    # The label and intervening body are visible. Only ticks 942..944 also
    # have a separate isolated raw marker for the participant's actual side.
    obs.radar[940:942] = 0
    return track, obs


def _apply(track, obs, *, extra=(), keepers=(), orientation=0, hide=()):
    owners = {100:0,101:0,102:1}
    groups = tracklets(track)
    matches = list(_measured(track,obs,owners,groups,Counter()))
    assigned = [c for c,_,_ in matches if c.tick != 940 and c.tick not in hide]
    return extend(track,obs,groups,matches,assigned+list(extra),owners,orientation,keepers)


class ShoulderTests(unittest.TestCase):
    def test_bind_defaults_off_and_never_uses_markers_in_side_voting(self):
        tr, o = _scene()
        ctx = dict(teams=[10,20],roster=[(100,"registered",10,None,"ST")],score=[0,0])

        def admitted(*_):
            return 0,[Cue(0,100,r["tick"],"handle") for r in o.reads[:-1]],dict(votes=[4,0])

        with patch("siege_engine.scouting.recognition._orientation",side_effect=admitted), \
                patch("siege_engine.scouting.controller.extend",return_value=([],[])):
            orientation,baseline,diag = bind(tr,o,ctx)
            winner,enhanced,proposal = bind(tr,o,ctx,shoulder_markers=True)
        self.assertNotIn("shoulders",diag)
        self.assertEqual(orientation,winner)
        self.assertEqual(diag["votes"],proposal["votes"])
        self.assertEqual(diag["text_bound"],proposal["text_bound"])
        self.assertEqual(enhanced[:len(baseline)],baseline)
        self.assertEqual([c.tick for c in enhanced[len(baseline):]],[942,943,944])
        self.assertEqual(proposal["shoulders"][0]["registered_tick"],940)
        with patch("siege_engine.scouting.shoulder.extend") as extension:
            self.assertIsNone(bind(tr,o,ctx,shoulder_markers=True)[0])
            extension.assert_not_called()

    def test_only_confirmed_measured_witnesses_are_named(self):
        track, obs = _scene()
        cues, proofs = _apply(track,obs)
        self.assertEqual([c.tick for c in cues], [942,943,944])
        self.assertEqual(proofs, [dict(uid=100,slot=0,registered_tick=940,
                                       training=8,measured_ticks=[942,943,944])])
        ident = Attribution(track,{100:dict(side=0,role="ST")},cues,allow_keeper=False)
        self.assertEqual(set(ident.credits), {(942,0),(943,0),(944,0)})
        for c in cues:
            self.assertFalse(c.direct)
            self.assertEqual(c.kind, "verified_marker")
            at = ident.at(c.tick, 0)
            self.assertEqual((at.uid,at.tier,at.tick), (100,2,c.tick))
            self.assertEqual((at.identity_start,at.identity_end), (942,945))

    def test_no_inheritance_past_one_second_or_around_a_missing_sample(self):
        tr, o = _scene()
        o.markers[934:951] = o.markers[940].copy()
        o.radar[940:942] = o.radar[939].copy()
        o.markers[936] = 0
        o.radar[945] = 0
        cues,_ = _apply(tr,o)
        self.assertEqual({c.tick for c in cues}, {937,938,939,941,942,943,944})
        o.radar[945] = o.radar[944]
        cues,_ = _apply(tr,o)
        self.assertEqual({c.tick for c in cues}, {937,938,939,941,942,943,944,945,946})

    def test_untouched_cues_team_or_keeper_constraints(self):
        tr, o = _scene()
        for options in (dict(orientation=None), dict(orientation=1), dict(keepers={100}),
                        dict(hide={100,102,482}), dict(extra=[Cue(0,100,923,"controller")]),
                        dict(extra=[Cue(1,100,944,"verified_marker")])):
            with self.subTest(options=options):
                self.assertEqual(_apply(tr,o,**options), ([],[]))

    def test_one_live_neural_registered_sponsor_is_essential(self):
        for update in (dict(kind="display_name"), dict(kind="lobby"), dict(q=.93),
                       dict(neural=False), dict(paired=True), dict(conflict=True), dict(marker=8),
                       dict(uid=101), dict(uid=102), dict(y=207), dict(x=474)):
            with self.subTest(update=update):
                tr, o = _scene()
                o.reads[-1].update(update)
                self.assertEqual(_apply(tr,o), ([],[]))

    def test_unreliable_marker_or_camera_prevents_transport(self):
        for reason in ("pointer","body","crowd","multiple","pointer_drift","noisy",
                       "lost_foot","dispute","missing","opposite","rival","drift","swap"):
            with self.subTest(reason=reason):
                tr, o = _scene()
                if reason=="pointer": o.markers[941,0,3] = 0.
                if reason=="body": o.bodies[941,0,3] = .5
                if reason=="crowd": o.bodies[941,1] = o.bodies[941,0]
                if reason=="multiple": o.markers[941,1] = o.markers[941,0]
                if reason=="pointer_drift": o.markers[941,0,5] -= 47
                if reason=="noisy": tr.camera[941,3] = 1.4
                if reason=="lost_foot": tr.source[941,0] = ESTIMATE
                if reason=="dispute": tr.disputes[941] |= 1
                if reason=="missing": o.radar[943] = 0
                if reason=="opposite": o.radar[943,0,2:4] = (0,239)
                if reason=="rival": o.radar[943,1] = (112,64,200,0,0)
                if reason=="drift": tr.meta["misregistered_hud"] = [[943,944]]
                if reason=="swap": tr.xy[942,1] = tr.xy[942,0]
                self.assertEqual(_apply(tr,o), ([],[]))

    def test_one_disputed_clock_or_phase_break_terminates_evidence(self):
        for cause in ("clock","cut","video_cut","phase","review","timestamp","jump",
                      "vod","start","fixture","timebase","missing","nonlive"):
            with self.subTest(cause=cause):
                tr, o = _scene()
                if cause=="clock": o.pts[942*5+2] += 1
                if cause=="cut": tr.flags[942] |= CUT
                if cause=="video_cut": o.cut[942] = True
                if cause=="phase": tr.flags[942] |= PHASE
                if cause=="review": tr.flags[942] |= STOP
                if cause=="timestamp": tr.pts[942] = o.pts[942*5+2] = 941
                if cause=="jump": tr.pts[942] = o.pts[942*5+2] = 943
                if cause=="vod": o.meta["vod"] = "disjoint"
                if cause=="start": o.meta["start_us"] = 1
                if cause=="fixture": o.meta["match_id"] = 55
                if cause=="timebase": o.meta["timebase"] = [1,5]
                if cause=="missing": o.pts[942*5+2] = np.iinfo(np.int64).min
                if cause=="nonlive": o.live[942] = False
                self.assertEqual(_apply(tr,o), ([],[]))

    def test_competing_readings_remain_vetoes_even_when_primary_filtered(self):
        for update in (dict(uid=101), dict(uid=102,conflict=True), dict(uid=101,paired=True),
                       dict(uid=101,q=.77), dict(conflict=True), dict(uid=100,x=680)):
            with self.subTest(update=update):
                tr, o = _scene()
                o.reads.append(dict(observation(943),**update))
                self.assertEqual(_apply(tr,o), ([],[]))

    def test_distant_appearance_collisions_and_unknown_calibrations(self):
        for cause in ("duplicate", "distant_read", "wrong_club", "too_few", "nearby", "stationary"):
            with self.subTest(cause=cause):
                tr, o = _scene()
                if cause=="duplicate":
                    o.markers[620,1:3] = o.markers[620,0]
                    o.markers[620,1:3,0] += [4,8]
                if cause=="distant_read": o.reads.append(observation(620,101))
                if cause=="wrong_club":
                    tr.xy[620,11] = tr.xy[620,0]
                    tr.xy[620,0] = (48,34)
                    o.radar[620,0,2:4] = (0,240)
                if cause=="too_few": o.radar[:900] = o.radar[1100:] = 0
                if cause=="nearby": o.reads = o.reads[:4]+o.reads[-1:]
                if cause=="stationary": tr.flags[[350,800,1150,1600]] &= np.uint8(255-CUT)
                self.assertEqual(_apply(tr,o), ([],[]))


if __name__ == "__main__":
    unittest.main()
