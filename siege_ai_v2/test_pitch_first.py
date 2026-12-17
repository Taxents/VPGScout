import unittest
from .pitch_first import Scene, fuse, resolve, ball_path, CAMERA, RADAR, ESTIMATE
from .check_pitch_first import counts


class PitchPriority(unittest.TestCase):
    def test_referee_overlap_does_not_remove_radar_player(self):
        scene=self.scene(3)
        scene.disputed_shirts={(1,0,0)}
        projected=[[[[101,52,None,0]],[]] for _ in range(3)]
        self.assertEqual(fuse(scene,projected,1,0),[])
        scene.radar[1][0]=[[100,52,5]]
        self.assertEqual(fuse(scene,projected,1,0),[[101,52,5,CAMERA,0]])

    def test_temporal_runner_up_outlasts_stationary_decoy(self):
        s=self.scene(9)
        s.model={"lens":0,"ratio":1}
        s.camera_ball=[[320,270,.99]]*9
        s.radar_ball[0]=[53,59]
        s.radar_ball[-1]=[54,59]
        s.ball_peaks={i:[[320,270,.99],[510+i,220,.76]] for i in range(9)}
        fits={i:(.1,[50,64],7,0) for i in range(9)}
        result=ball_path(s,[[34,64]]*9,fits=fits)
        self.assertEqual(result[4],[53.4,59.,CAMERA])
        s.cuts={4,5}
        self.assertIsNone(ball_path(s,[None]*9,fits=fits)[4])

    def test_camera_cannot_follow_painted_spot_during_wing_play(self):
        s=self.scene(16)
        s.camera_ball=[[350+t*5,315,.98] for t in range(16)]
        cam=[[34,65]]*16
        s.radar_ball[0]=[53,13]
        s.radar_ball[-1]=[30,14]
        result=ball_path(s,cam)
        self.assertTrue(all(not p or p[1]<20 for p in result))
        s.radar_ball[7]=[34,64]
        self.assertIsNotNone(ball_path(s,cam)[7])

    def test_no_disconnected_ball_restart_after_one_missing_reading(self):
        s=self.scene(15)
        s.radar_ball=[[40,45]]*7+[None]+[[155,45]]*7
        track=[(i,p) for i,p in enumerate(ball_path(s,[None]*15)) if p]
        for (i,p),(j,q) in zip(track,track[1:]):
            self.assertLessEqual(abs(p[0]-q[0])*105/194,7.4*(j-i))

    def scene(self,n):
        return Scene([[[],[]] for _ in range(n)],[[[],[]] for _ in range(n)],
                     [None]*n,[None]*n,[True]*n,set(),{})

    def test_pitch_before_radar_both_sides(self):
        scene=self.scene(1)
        scene.radar=[[[[30,50,5],[90,30,7]],[[50,50,3]]]]
        projected=[[[[31,51,None,0]],[[51,50,None,0]]]]
        for side in range(2):
            pts=fuse(scene,projected,0,side)
            self.assertEqual(pts[0][:2],projected[0][side][0][:2])
            self.assertEqual(pts[0][3],CAMERA)
        self.assertEqual(fuse(scene,projected,0,0)[1][3],RADAR)

    def test_both_teams_and_ball_interpolate(self):
        scene=self.scene(6)
        frames=[dict(live=True) for _ in scene.live]
        for side,key in enumerate(("team","other")):
            obs=[[[20+15*k+t,30+side*20,k,CAMERA if t<2 else RADAR,k] for k in range(11)]
                 if t not in (2,3) else [] for t in range(6)]
            out=resolve(obs,scene.live,set(),(),18)
            for i,f in enumerate(frames):
                f[key]=out[i]
            self.assertEqual(len(out[2]),11)
            self.assertTrue(all(p[3:]==[ESTIMATE,1,1,4] for p in out[2]))
            self.assertEqual(resolve(obs,scene.live,{3},(),18)[2],[])
        scene.radar_ball=[(40+t,45) if t not in (2,3) else None for t in range(6)]
        balls=ball_path(scene,[None]*6)
        self.assertEqual(balls[2],[42.,45.,ESTIMATE])
        for i,f in enumerate(frames):
            f["ball"]=balls[i]
        self.assertEqual(counts(frames)["all23"],6)
        scene.cuts={3}
        self.assertIsNone(ball_path(scene,[None]*6)[2])

    def test_airborne_conflict_and_recovery(self):
        s=self.scene(5)
        s.radar_ball=[[40+i,45] for i in range(5)]
        cam=[[40+i,46] for i in range(5)]
        s.camera_ball=[[450,210,.98]]*5
        cam[2]=[42,15]
        self.assertEqual([p[2] for p in ball_path(s,cam)],[CAMERA,CAMERA,RADAR,CAMERA,CAMERA])

    def test_ball_rejects_distant_flash_between_gaps(self):
        s=self.scene(7)
        s.radar_ball=[[40,45],[41,45],None,[180,45],None,[45,45],[46,45]]
        out=ball_path(s,[None]*7)
        self.assertEqual(out[3],[43.,45.,ESTIMATE])

    def test_no_invented_slot_or_extrapolation(self):
        obs=[[],[[80,50,None,CAMERA,0]],[],[]]
        out=resolve(obs,[True]*4,set(),tuple(range(4,15)),18)
        self.assertLess(out[1][0][0],0)
        self.assertFalse(out[0] or out[2] or out[3])

    def test_no_teleport_on_reentry(self):
        obs=[[[20,50,4,RADAR,0]],[],[[160,50,4,CAMERA,0]]]
        out=resolve(obs,[True]*3,set(),tuple(range(4,15)),18)
        self.assertNotEqual(out[0][0][4],out[2][0][4])
        self.assertFalse(out[1])
