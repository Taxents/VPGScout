from unittest import TestCase
from types import SimpleNamespace
from .ball_depth import airborne
from .pitch_inputs import continuous_camera
from .test_continuous_replay import fixture
from .continuous_replay import complete


class PathTests(TestCase):
    def test_projected_arc_between_radar_anchors(self):
        hud=[[30+4*i,84] if i in (0,4,8) else None for i in range(9)]
        s=SimpleNamespace(live=[True]*9,radar_ball=hud,cuts=set(),stops=set())
        cam=[[30+4*i,84-i*(8-i)] for i in range(9)]
        self.assertIn(3,airborne(s,cam))
        self.assertFalse(airborne(s,[[p[0],84] for p in cam]))
        self.assertFalse(airborne(s,[[p[0]+12,p[1]] for p in cam]))
        s.cuts={2,5,7}
        self.assertFalse(airborne(s,cam))

    def test_single_reset_needs_independent_hud_alignment(self):
        feet=[[[[x,40] for x in range(10,160,40)]]*2 for t in range(4)]
        radar=[[[[10+9*i,60,i] for i in range(8)]]*2 for t in range(4)]
        self.assertFalse(continuous_camera(feet,[True]*4,{2}))
        self.assertIn(2,continuous_camera(feet,[True]*4,{2},radar))
        radar[2]=[[],[]]
        self.assertFalse(continuous_camera(feet,[True]*4,{2},radar))

    def test_isolated_impossible_blip_does_not_break_arc(self):
        hud=[[30+4*i,84] if i in (0,4,8) else None for i in range(9)]
        hud[6]=[200,30]
        s=SimpleNamespace(live=[True]*9,radar_ball=hud,cuts=set(),stops=set())
        cam=[[30+4*i,84-i*(8-i)] for i in range(9)]
        self.assertIn(6,airborne(s,cam))
        hud[6]=[54,75]
        self.assertNotIn(6,airborne(s,cam))

    def test_interpolation_bends_around_observed_teammate(self):
        from .path_completion import separation
        from .replay_motion import distance
        frames=fixture(20)
        for f in frames:f['team'][1][1:3]=[30,30]
        path=separation(frames,'team',0,0,19,lambda i:[20+i,30])
        self.assertTrue(path)
        for i,p in path.items():
            self.assertGreater(distance(p,[30,30]),.5)
            self.assertLessEqual(distance(p,[20+i,30]),1.602)

    def test_blind_guides_still_unknown(self):
        frames=fixture(50)
        for f in frames[2:-2]:f.update(team=[],other=[],ball=None)
        complete(frames)
        self.assertEqual(frames[22]['ball'][2],7)
        self.assertEqual(frames[22]['uncertain_paths']['ball']['0'][0],'two-sided')

    def test_long_bridge_requires_visible_context(self):
        frames=fixture(52)
        for f in frames[4:-4]:del f['other'][5]
        complete(frames)
        self.assertEqual(frames[20]['other'][5][3],5)
        self.assertEqual(frames[20]['supports']['other']['-105'],[3,48])
