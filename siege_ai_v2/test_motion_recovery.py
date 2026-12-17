import unittest
from collections import Counter
from .pitch_inputs import continuous_camera
from .continuous_replay import recover_fragments, goal_line_support


class MotionRecovery(unittest.TestCase):
    def test_confirmed_shot_preserves_entry_and_boundaries(self):
        feet=[[[[x+t,40] for x in range(10,160,40)]]*2 for t in range(7)]
        self.assertEqual(set(continuous_camera(feet,[True]*7,{0,1,2,4,7})),{1,2})
        self.assertFalse(continuous_camera(feet,[True,False]+[True]*5,{0,1,2}))
        feet[1]=[[[400,40]]]*2
        self.assertFalse(continuous_camera(feet,[True]*7,{0,1,2}))

    def test_keep_all_readings_when_reassigning_tails(self):
        paths=[{t:[1,30 if t<14 else 85,40,1,0] for t in range(20) if t!=13},
               {t:[2,30,40,1,0] for t in range(13,20)}]
        radar=[[[85,40,99]] for t in range(20)]
        stats=Counter()
        recover_fragments(paths,radar,0,20,stats)
        self.assertEqual(stats["tail_repairs"],1)
        self.assertEqual([len(q) for q in paths],[20,20])
        self.assertEqual([{p[1] for p in q.values()} for q in paths],[{30},{85}])

    def test_goal_support_has_a_horizon_and_requires_visible_peers(self):
        path={t:[0,14,64,1,0] for t in range(4)}
        peers=[{t:[i,60+i*10,40,1,0] for t in range(50)} for i in range(4)]
        self.assertEqual(set(goal_line_support(path,peers,0,50)),set(range(4,34)))
        self.assertFalse(goal_line_support(path,peers[:3],0,50))
        del peers[0][5]
        support=goal_line_support(path,peers,0,50)
        self.assertNotIn(5,support)
        self.assertIn(6,support)
        peers[1][5][1]=14
        peers[1][5][2]=64
        self.assertNotIn(6,goal_line_support(path,peers,0,50))
        path[2][3]=2
        self.assertFalse(goal_line_support(path,peers,0,50))
