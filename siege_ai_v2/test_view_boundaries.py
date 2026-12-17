from unittest import TestCase
from types import SimpleNamespace
import numpy as np
from pathlib import Path
from .stage1_calibration import BroadTrackPitchCalibrator
from .stage2_detectors import Ball3DObservation,MinimapDetections
from .stage3_tracker import DualViewWorldTracker
from .stage4_identity import RosterIdentitySolver,RosterPlayer
from .test_review import frame


class ViewBoundaries(TestCase):
    def test_pitch_prior(self):
        image=np.zeros((360,640,3),np.uint8)
        tracker=BroadTrackPitchCalibrator(640,360)
        tracker.calibrate_frame(0,image,[],[],(5,30))
        after=tracker.calibrate_frame(1,image,[],[],is_cut=True)
        reference=BroadTrackPitchCalibrator(640,360).calibrate_frame(1,image,[],[])
        np.testing.assert_array_equal(reference.H_img_to_world,after.H_img_to_world)

    def test_independent_motion_and_ball(self):
        t=DualViewWorldTracker(6)
        c=SimpleNamespace(method='test',reproj_err_m=1)
        def view(start,x,ball):
            mm=MinimapDetections([(x,34,.97)],[(x+5,23,.95)],None,1.)
            obs=Ball3DObservation(ball,world_xy=(x,34) if ball else None,conf=.9,source='dfine')
            return [t.step_frame(i,i/6,c,[],[],[],mm,obs,True) for i in range(start,start+6)]
        a=view(0,20,True)
        next_tid=t.finish_view(a,1)
        self.assertTrue(a[-1].ball)
        self.assertTrue(a[-1].home_players)
        self.assertFalse(t.tracks)
        self.assertIsNone(t.ball_track)
        self.assertIsNone(t._last_ts)
        b=view(6,80,False)
        t.finish_view(b,next_tid)
        self.assertTrue(b[0].home_players)
        self.assertFalse(any(f.ball for f in b))
        self.assertGreater(b[0].home_players[0].x_m,79)
        self.assertEqual(b[0].home_players[0].speed_m_s,0)
        self.assertNotEqual(b[0].home_players[0].track_id,a[-1].home_players[0].track_id)

    def test_same_member_must_requalify(self):
        solver=RosterIdentitySolver('H','A',Path('no-such-db'),match_id=99)
        solver.home_roster=[RosterPlayer('Candidate','CM','CM','ANY',65)]
        frames=[frame(i) for i in range(12)]
        for i,f in enumerate(frames):
            for p in f.home_players+f.away_players:
                p.username=''
                p.track_id+=2*(i//4)
        for tid,times in [(1,[0,1]),(3,[4]),(5,[8,9])]:
            solver.direct[tid]['Candidate']=len(times)
            solver.evidence[tid,'Candidate'].update(times)
            solver.votes[tid]['Candidate']=len(times)*4.
        result=solver.solve_views(frames,{0,4,8})
        self.assertEqual(set(result),{1,5})
        self.assertFalse(frames[5].home_players[0].username)
        with self.assertRaises(ValueError):solver.solve_views(frames,{0,2,4,8})


    def test_run_end_and_real_defensive_line(self):
        from .stage6_tactics import detect_offball_runs
        from .stage3_tracker import FusedPlayer
        seq=[frame(i) for i in range(10)]
        for i,f in enumerate(seq):
            f.home_players.append(FusedPlayer(3,'HOME',False,55+i*.7,34,7,0,7,'main_cam',username='Runner'))
            f.away_players.extend(FusedPlayer(k,'AWAY',False,60,8+k,0,0,0,'main_cam') for k in range(4,11))
        e=SimpleNamespace(category='PASS',frame_idx=10,timestamp_s=1.,end_xy=(61,34),track_id=1,team='HOME')
        run,=detect_offball_runs(seq,[e])
        self.assertEqual(run.run_type,'RUN_IN_BEHIND')
        self.assertTrue(run.targeted)
        self.assertEqual(run.player_username,'Runner')
        self.assertFalse(detect_offball_runs(seq,[e],cuts={5}))
        seq[4].home_players[1].username=''
        seq[0].away_players.pop()
        run,=detect_offball_runs(seq,[e],cuts={10})
        self.assertFalse(run.targeted)
        self.assertEqual(run.player_username,'HOME_3')
        self.assertEqual(run.run_type,'SUPPORT_RUN')
        seq[5].ball=None
        self.assertFalse(detect_offball_runs(seq,[e]))

