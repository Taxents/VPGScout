from dataclasses import replace
from types import SimpleNamespace as Record
import unittest
import numpy as np
from .continuity import audit,restrict_names,split_camera
from .test_review import frame
from .stage3_tracker import DualViewWorldTracker,join_distance
from .stage6_tactics import aggregate_player_vod_telemetry
from .radar_world import fragments


class Continuity(unittest.TestCase):
    def test_missing_and_cuts(self):
        frames=[frame(i) for i in range(10)]
        frames[1].home_players[0].source='rts_imputed'
        frames[4].home_players=[]
        frames[7].is_live=False
        frames[3].ball=None
        frames[4].ball=None
        frames[7].ball=None
        report,bad=audit(frames,{5},10)
        self.assertFalse(bad)
        self.assertEqual(report['sides']['HOME']['single_frame_losses'],1)
        self.assertEqual(report['ball']['longest_ball_loss'],2)
        self.assertEqual(report['ball']['ball_interruptions'],0)
        self.assertEqual(audit(frames,set(),10)[0]['ball']['ball_interruptions'],1)
        players=aggregate_player_vod_telemetry(frames,[],[])
        self.assertEqual(players['One']['frames_seen'],7)
        self.assertEqual(np.sum(players['One']['heatmap_21x14']),7)

    def test_unreachable_link(self):
        frames=[frame(i,x=20 if i<4 else 88) for i in range(9)]
        self.assertEqual(audit(frames,set(),10)[1],{1,2})
        self.assertEqual(split_camera(frames,set()),dict(jump=2))
        self.assertFalse(audit(frames,set(),10)[1])
        self.assertNotEqual(frames[3].home_players[0].track_id,frames[4].home_players[0].track_id)
        self.assertEqual(frames[4].home_players[0].track_id,frames[8].home_players[0].track_id)
        self.assertEqual(frames[4].home_players[0].x_m,88)

    def test_profile_binding(self):
        for other,uid in [('One',2),('one',2),('Two',1),('Two',0),('Two',2)]:
            f=frame(0)
            roster=([Record(username='One',vpg_user_id=1)],[Record(username=other,vpg_user_id=uid)])
            ids=restrict_names([f],{1:('One',.8),2:('Two',.9)},roster,set())
            expected={1,2} if uid==2 and other=='Two' else {1} if not uid else set()
            self.assertEqual(set(ids),expected)
            self.assertEqual(bool(f.home_players[0].username),1 in expected)

    def test_duplicate_identity(self):
        f=frame(0)
        f.home_players.append(replace(f.home_players[0],track_id=3))
        self.assertEqual(audit([f],set(),10)[1],{1,3})
        f.home_players[-1].track_id=1
        self.assertEqual(audit([f],set(),10)[0]['duplicate_samples'],1)
        self.assertNotIn('One',aggregate_player_vod_telemetry([f],[],[]))

    def test_radar_fragments(self):
        pts=[(0,20,20),(1,21,21),(2,40,40),(3,42,40),(11,43,40)]
        self.assertEqual(list(fragments(pts,6)),[pts[:2],pts[2:4],pts[4:]])

    def test_merge_requires_order_and_reach(self):
        def track(a,b,x):return dict(start_f=a,end_f=b,obs={a:(x,4),b:(x,4)})
        p=dict(enumerate(range(24)))
        t=track(0,5,20)
        self.assertIsNone(join_distance(t,track(5,9,20),p,6))
        self.assertIsNone(join_distance(t,track(6,9,28),p,6))
        self.assertIsNone(join_distance(t,track(12,16,20),p,6))
        self.assertEqual(join_distance(track(6,9,22),t,p,6),2)

    def test_simultaneous_limit_preserves_late_fragments(self):
        tracker=DualViewWorldTracker(6)
        frames=[frame(i) for i in range(12)]
        def track(tid,indices,x):
            rows=[(i,np.array([x,32,0,0]),None,None,None,None,True,None,'main_cam') for i in indices]
            return Record(id=tid,lab_ema=None,emb=None,rts_hist=rows,
                          rts_smooth=lambda:{},locked_team=lambda:'HOME')
        tracker.tracks={i:track(i,range(5),12+6*i) for i in range(12)}
        tracker.tracks[12]=track(12,range(8,12),98)
        tracker.finish_view(frames,1)
        self.assertEqual([len(f.home_players) for f in frames],[11]*5+[0]*3+[1]*4)
        self.assertEqual(frames[8].home_players[0].x_m,98)
        self.assertEqual(frames[8].home_players[0].speed_m_s,0)
        self.assertFalse(set(p.track_id for p in frames[0].home_players)&{frames[8].home_players[0].track_id})
