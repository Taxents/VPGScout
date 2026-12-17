"""Geometry, association and abstention for fresh camera observations."""
from collections import Counter
import unittest
from unittest.mock import patch
import numpy as np

from siege_engine.scouting.attribution import Attribution,Cue,tracklets
from siege_engine.scouting.controller import extend
from siege_engine.scouting.recognition import _measured,_orientation,_score_sides,gate
from siege_engine.tracking.timeline import CAMERA,CUT,ESTIMATE,LIVE,Timeline
from siege_engine.vision.observations import Observations


def source(n=64):
    track=Timeline.empty(9,np.arange(n),(1,6))
    track.flags[:]=LIVE
    track.xy[:,0]=(52.5,34)
    track.source[:,0]=CAMERA
    track.camera[:]=[52.5,34,.10,0.,0.,1.]
    obs=Observations.empty(9,n,(1,30))
    obs.live[:]=True
    obs.bodies[:,0,:4]=(480,270,30,.97)
    obs.radar[:,0]=(111,64,245,0,0)
    obs.markers=np.zeros_like(obs.bodies)
    obs.markers[:,0]=(480,228,5,.87,57,228,228)
    return track,obs


def observation(t,uid=100):
    return dict(tick=t,x=480,y=218,q=.94,kind="handle",uid=uid,votes=3)


class IdentityTests(unittest.TestCase):
    def test_proof_bounds_follow_assignments_and_do_not_absorb_the_witness(self):
        tr,_=source()
        roster={u:dict(side=0,role="ST") for u in (100,101)}
        readings=[Cue(0,100,t,"handle") for t in (6,7)]
        identity=Attribution(tr,roster,readings+[Cue(0,101,30,"handle")],allow_keeper=False)
        c=identity.at(5,0)
        self.assertEqual(c.tick,6)
        self.assertEqual(c.proof(),dict(track_start=0,track_end=64,measurements=2,
                                        identity_start=0,identity_end=6))
        self.assertIsNone(identity.at(6,0))
        self.assertIsNone(identity.at(30,0))

    def test_proof_bounds_split_at_unassigned_ticks_and_at_contiguous_track_cuts(self):
        tr,_=source()
        tr.flags[10]|=CUT
        cues=[Cue(0,100,t,"verified_marker",.77,False) for t in (2,3,7,8,9,10,11,12)]
        identity=Attribution(tr,{100:dict(side=0,role="ST")},cues,allow_keeper=False)
        self.assertEqual(len(identity.credits),len(cues))
        for a,b in ((2,4),(7,10),(10,13)):
            for t in range(a,b):
                p=identity.at(t,0).proof()
                self.assertEqual((p["identity_start"],p["identity_end"]),(a,b))
                self.assertTrue(p["track_start"]<=a<=t<b<=p["track_end"])

    def test_conflicting_account_break_survives_the_end_of_its_veto_radius(self):
        tr,_=source()
        roster={u:dict(side=0,role="ST") for u in (100,101)}
        cues=[Cue(0,100,t,"handle") for t in (8,9,10)]
        cues.append(Cue(0,101,11,"handle"))
        identity=Attribution(tr,roster,cues,allow_keeper=False)
        # A conflicting read at 11 must not allow the old owner to
        # reappear once the surrounding 24-tick exclusion expires.
        self.assertIsNone(identity.at(36,0))

    def test_single_or_simultaneous_handle_on_another_slot_breaks_account_continuity(self):
        tr,_=source()
        tr.source[:,1]=CAMERA
        tr.xy[:,1]=(45,24)
        roster={100:dict(side=0,role="ST")}
        for conflict in [[1],[0,1]]:
            cues=[Cue(0,100,t,"handle") for t in (2,4,36,38)]
            cues.extend(Cue(j,100,20,"handle") for j in conflict)
            identity=Attribution(tr,roster,cues,allow_keeper=False)
            self.assertIsNone(identity.at(20,0))
            self.assertIsNone(identity.at(20,1))
            self.assertEqual(identity.at(19,0).proof()["identity_end"],20)
            self.assertEqual(identity.at(21,0).proof()["identity_start"],21)
            self.assertEqual(identity.at(19,0).tick,4)
            self.assertEqual(identity.at(21,0).tick,36)
            self.assertFalse(Attribution(tr,roster,cues[:2]+cues[4:],allow_keeper=False).at(21,0))

    def test_fresh_weak_names_cannot_cover_unseen_runs_or_promote_lone_handles(self):
        tr,_=source()
        roster={100:dict(side=0,role="ST")}
        def credit(cues):
            return Attribution(tr,roster,cues,allow_keeper=False)
        labels=[Cue(0,100,t,"shirt",.84,False,between_labels=True) for t in (8,10,14,26)]
        named=credit(labels+[Cue(0,100,21,"handle",.98)])
        self.assertEqual(set(named.credits),{(t,0) for t in (8,9,10,12,14,26)})
        self.assertTrue(all(c.tier==2 and c.kind=="shirt" for c in named.credits.values()))
        # A separate, legacy evidence stream must keep its archived range.
        old=credit([Cue(0,100,t,"shirt",.84,False) for t in (8,10,14,26)])
        self.assertIsNotNone(old.at(20,0))

    def test_one_handle_and_one_shirt_do_not_make_two_verified_exposures(self):
        owners={1:0,2:0,3:1}
        episodes={(uid,uid):{0:Cue(uid,uid,0,"handle"),2:Cue(uid,uid,2,"handle")}
                  for uid in (1,2)}
        episodes[3,3]={0:Cue(11,3,0,"handle"),
                       2:Cue(11,3,2,"shirt",.84,False,between_labels=True)}
        self.assertIsNone(_orientation(episodes,owners,[0,0])[0])

    def test_bad_geometry_duplicate_slots_and_disputed_measurement_are_rejected(self):
        track,obs=source()
        obs.reads=[observation(t) for t in (4,5,6,7,8,9,10)]
        track.source[4,0]=ESTIMATE
        track.disputes[5]=1
        obs.reads.append(observation(6,101))
        obs.bodies[7,1]=obs.bodies[7,0]
        obs.reads[4]["x"]+=42
        obs.reads[5]["q"]=float("nan")
        # A second, shifted overlay at the same tick is not a second vote.
        obs.reads.append(dict(observation(10),x=481))
        hits=list(_measured(track,obs,{100:0,101:1},tracklets(track),Counter()))
        self.assertEqual([(h.tick,h.uid) for h,k,r in hits],[(10,100)])

    def test_separated_names_need_corroboration_and_never_grant_action_credit(self):
        owners={1:0,2:0,3:1}
        episodes={(1,1):{t:Cue(0,1,t,"handle") for t in (0,2)}}
        for uid,slot in ((2,1),(3,12)):
            for i,t in enumerate((2,75,220,560,780)):
                episodes[uid,i]={t:Cue(slot,uid,t,"shirt",.84,False)}
        for evidence in ([0,0],[2,1],[0,2]):
            self.assertIsNone(_orientation(episodes,owners,evidence)[0])
        winner,cues,audit=_orientation(episodes,owners,[2,0])
        self.assertEqual((winner,audit["votes"],audit["separated_votes"]),(0,[3,0],[2,0]))
        self.assertEqual({q.uid for q in cues},{1})
        owners[3]=0
        self.assertIsNone(_orientation(episodes,owners,[2,1])[0])

    def test_shirt_and_radar_votes_never_count_two_clubs_or_only_one_spell(self):
        owners={1:0,2:0,3:1}
        episodes={(uid,uid):{t:Cue(uid,uid,t,"handle") for t in (0,2)}
                  for uid in (1,2)}
        times={1,4,270,302,650}
        for t in times:
            episodes[3,t]={t:Cue(11,3,t,"shirt",.9,False)}
        for raw in [[set(),set(range(5))],[{100},times],[set(),{4,5,270,271}]]:
            self.assertIsNone(_orientation(episodes,owners,[0,0],{3:raw})[0])
        winner,cues,audit=_orientation(episodes,owners,[0,0],{3:[set(),times]})
        self.assertEqual((winner,audit["shirt_votes"]),(0,[1,0]))
        self.assertEqual({q.uid for q in cues},{1,2})
        self.assertIsNone(_orientation(episodes,owners,[0,1],{3:[set(),times]})[0])

    def test_score_requires_coherent_changes_and_direct_undisputed_ball(self):
        tr,obs=source()
        tr.source[:,22]=CAMERA
        board=dict(qualified=True,verified=True,score_matches=True,teams_match=True,
                   observed_score="1-0",changes=[dict(timestamp_s=6.,team="HOME",score="1-0")])
        obs.meta["board"]=board
        def finish(view,side):
            return [] if side else [{"at":25,"read":36}]
        with patch("siege_engine.vision.board.finishes",side_effect=finish):
            sides=lambda:_score_sides(tr,obs.meta,{"score":(1,0)})
            self.assertEqual(sides(),[1,0])
            tr.disputes[22]=1<<22
            self.assertEqual(sides(),[0,0])
            tr.disputes[22]=0
            tr.source[25,22]=ESTIMATE
            self.assertEqual(sides(),[0,0])
            tr.source[25,22]=CAMERA
            board["changes"][0]["team"]="AWAY"
            self.assertEqual(sides(),[0,0])
            self.assertNotIn("board",tr.meta)

    def test_orientation_does_not_override_other_gates(self):
        tr,obs=source()
        self.assertIn("Insufficient simultaneous support",gate(tr,{"score":(0,0)},0,obs.meta))
        self.assertIn("Participant sides unresolved",gate(tr,{"score":(0,0)},None,obs.meta))


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tr,self.obs=source(1800)
        self.anchors=[(Cue(0,100,t,"handle"),0,observation(t))
                      for t in (100,400,700,1000,1300,1600)]

    def recover(self,keepers=()):
        return extend(self.tr,self.obs,tracklets(self.tr),self.anchors,{100:0,101:0},0,keepers)

    def test_pointer_requires_held_out_names_and_cannot_bridge_cuts(self):
        self.tr.flags[120]|=CUT
        self.obs.markers[110]=0
        self.tr.disputes[712]|=1
        self.obs.radar[94]=0
        self.obs.markers[91,1]=[301,110,5,.91,57,228,228]
        cues,audit=self.recover()
        self.assertGreaterEqual(audit["checks"][0]["windows"],3)
        self.assertTrue(cues)
        self.assertTrue(all(not c.direct for c in cues))
        ticks={c.tick for c in cues}
        self.assertTrue({99,101,109,111}.issubset(ticks))
        self.assertFalse({91,94,100,110,120,121,712,713}&ticks)
        self.assertFalse(self.recover({100})[0])
        self.assertFalse(extend(self.tr,self.obs,tracklets(self.tr),self.anchors[:3],
                                {100:0},0,())[0])

    def test_shared_or_conflicting_colours_are_not_people(self):
        self.obs.markers[:,1]=[130,305,5,.98,57,228,228]
        self.assertFalse(self.recover()[0])
        self.obs.markers[:,1]=0
        self.anchors.append((Cue(0,101,1660,"handle"),0,observation(1660,101)))
        self.assertFalse(self.recover()[0])
        self.anchors.pop()
        self.obs.markers[:,0,2]=1
        self.assertFalse(self.recover()[0])

    def test_displaced_hud_cannot_confirm_a_pointer_or_train_kit_sides(self):
        from siege_engine.scouting.side_evidence import _raw_side
        self.tr.meta["misregistered_hud"]=[[103,107]]
        before=self.obs.radar.copy()
        ticks={q.tick for q in self.recover()[0]}
        self.assertIn(102,ticks)
        self.assertFalse(set(range(103,107)) & ticks)
        # A pointer lost through the quarantine cannot resume as a new
        # identity without another independently witnessed handle.
        self.assertNotIn(107,ticks)
        for calibrate in (False,True):
            ids=_raw_side(self.tr,self.obs,np.arange(102,108),np.zeros(6,dtype=int),calibration=calibrate)
            self.assertEqual(ids.tolist(),[0,-1,-1,-1,-1,0])
        np.testing.assert_array_equal(self.obs.radar,before)

    def test_selected_pointer_and_shirt_ticks_use_their_own_metric_calibration(self):
        from siege_engine.scouting.side_evidence import _raw_side
        from siege_engine.scouting.controller import _measured_markers
        ticks = np.array([98, 102, 105])
        selected = np.zeros(len(self.tr.pts), bool)
        selected[ticks] = True
        self.obs.radar[ticks, 0, 0] += 5
        def proof():
            teams = _raw_side(self.tr, self.obs, ticks, np.zeros(3, dtype=int), calibration=True)
            markers = _measured_markers(self.tr, self.obs, tracklets(self.tr), 5, selected, 0)
            return teams.tolist(), markers
        self.assertEqual(proof(), ([-1, -1, -1], []))
        correction = [1., 1., -5 * 105 / 194, 0.]
        self.tr.meta["pitch_metric"] = [[100, 105, *correction, *correction, 13, 0]]
        self.assertEqual(proof(), ([-1, 0, -1], [(102, 0)]))
        self.tr.meta["misregistered_hud"] = [[102, 103]]
        self.assertEqual(proof(), ([-1, -1, -1], []))

    def test_head_pointer_and_kit_require_the_same_rotated_camera_at_each_exposure(self):
        from siege_engine.scouting.side_evidence import _raw_side
        from siege_engine.scouting.controller import _measured_markers
        from siege_engine.tracking.timeline import SCALE, ORIGIN, CAMERA_OK
        ticks = np.array([98, 102, 105])
        selected = np.zeros(len(self.tr.pts), bool)
        selected[ticks] = True
        angle = .11
        self.tr.flags[:] |= CAMERA_OK
        self.tr.camera[:,2] = .15
        self.tr.camera[:,4] = .0002
        self.obs.bodies[ticks,0,0] = self.obs.markers[ticks,0,0] = 900
        self.obs.reads = [dict(observation(int(t)),x=900) for t in ticks]
        delta = (900-480)*.15*SCALE[0]
        xy = [52.5+np.cos(angle)*delta,34+np.sin(angle)*delta]
        self.tr.xy[:,0] = xy
        self.obs.radar[ticks,0,:2] = np.rint(xy/SCALE+ORIGIN)
        def proof():
            groups = tracklets(self.tr)
            names = list(_measured(self.tr,self.obs,{100:0},groups,Counter()))
            teams = _raw_side(self.tr,self.obs,ticks,np.zeros(3,dtype=int),calibration=True)
            markers = _measured_markers(self.tr,self.obs,groups,5,selected,0)
            return [(c.tick,c.slot) for c,_,_ in names],teams.tolist(),markers
        self.assertEqual(proof(),([],[-1,-1,-1],[]))
        self.tr.yaw = np.zeros(len(self.tr.pts),np.float32)
        self.tr.yaw[102] = angle
        self.assertEqual(proof(),([(102,0)],[-1,0,-1],[(102,0)]))
        self.tr.yaw[102] = -angle
        self.assertEqual(proof(),([],[-1,-1,-1],[]))

    def test_controller_cannot_boost_one_handle_or_become_a_keeper_or_highlight(self):
        tr,_=source()
        cues=[Cue(0,100,t,"verified_marker",.77,False) for t in (3,4,6,7)]
        cues.append(Cue(0,100,8,"handle",.99))
        def assign(role):
            return Attribution(tr,{100:dict(side=0,role=role)},cues,allow_keeper=False)
        name=assign("ST")
        self.assertEqual(name.at(3,0).tier,2)
        self.assertIsNone(name.at(5,0))
        self.assertIsNone(name.at(8,0))
        self.assertIsNone(name.at(9,0))
        self.assertFalse(assign("GK").credits)


class CropTests(unittest.TestCase):
    def test_native_captions_require_the_exact_even_exposure_and_single_line(self):
        import torch
        from siege_engine.vision.name_reader import native_shirts,shirt_line,merge_shirts
        patch=np.zeros((104,220,3),np.uint8)
        for x in range(90,130,6):
            patch[64:71,x:x+4]=255
        item=shirt_line(patch)
        self.assertIsNotNone(item)
        rgb=torch.zeros((1080,1920,3),dtype=torch.uint8)
        rgb[196:300,390:610]=torch.from_numpy(patch)
        players=torch.zeros((4,2,7))
        players[:,0,:4]=torch.tensor([250.,175.,25.,.95])
        samples=list(native_shirts({1:rgb,2:rgb,4:rgb},players,np.array([0,1,2,3])))
        self.assertEqual(len(samples),1)
        ((tick,x,y,style,marker),image),=samples
        self.assertEqual((tick,style,marker),(2,"caption",0))
        a=((tick,x+1,y+1,"badge",0),image)
        self.assertEqual(merge_shirts([a],samples)[0][0],a[0])
        patch[30:37]=patch[64:71]
        patch[42:50,97:120]=255
        self.assertIsNone(shirt_line(patch))

    def test_compact_and_regular_baselines_do_not_admit_a_pitch_line(self):
        from siege_ai_v2.scouting_caption import aligned_caption
        for offset in (0,4):
            patch=np.zeros((27,171,3),np.uint8)
            for x in range(65,105,6):
                patch[9+offset:14+offset,x:x+4]=235
            result=aligned_caption(patch)
            self.assertIsNotNone(result)
            self.assertEqual(result[0],"caption")
            patch[10+offset:13+offset]=255
            self.assertIsNone(aligned_caption(patch))
