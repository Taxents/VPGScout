from collections import Counter
import unittest
from .state_view_bridge import recover, verify, solve
from .state_set_ball import support
from .scout_evidence import passages


class TestViewBridge(unittest.TestCase):
    def test_flag_needs_two_feeds_and_repeated_boot_positions(self):
        import numpy as np
        from .state_flag_run import repair, METRES
        k = 18
        info = dict(transition='corner', original_cut=True, kick=k, peaks=[[13,13,245]],
                    flag_pairs=[[[330,75,.9,292,84,38,.36]] for _ in range(k)],
                    supplement=[[[],[]] for _ in range(k+5)])
        path = np.full((k+7,22,2),40.)
        path[:,3] = [13,13]*METRES
        weak = np.ones((k+5,22),bool)
        support = {(k,3):[k,k+3,0,1]}
        info['supplement'][k][0].append([13,14,0,243])
        repair(info,path,weak,support)
        self.assertEqual(len(support),1)
        info['supplement'][k+1][1].append([13,14,0,241,4])
        info['flag_pairs'][1][0][2]=.1
        repair(info,path,weak,support)
        self.assertEqual(len(support),1)
        info['flag_pairs'][1][0][2]=.9
        repair(info,path,weak,support)
        self.assertEqual(len(support),k+1)
        self.assertLess(path[1,3,0],path[k,3,0])
        self.assertTrue(all(j==3 for i,j in support))

    def test_require_continuous_camera(self):
        frames = [dict(live=True,cut=False,camera_pose=p)
                  for p in ([50,32,.08,.8],None,[50.3,32,.08,.8])]
        rows = [[[0,0,50,1]]] * 15
        frames[1]['cut'] = True
        recover(frames,rows,dict(ratio=.42),Counter())
        self.assertIsNone(frames[1]['camera_pose'])
        frames[1]['cut'] = False
        recover(frames,rows,dict(ratio=.42),Counter())
        verify(frames,1)
        self.assertEqual(frames[1]['camera_pose'][:2],[50.15,32])
        frames[1]['camera_pose'][0] += .2
        with self.assertRaises(AssertionError):
            verify(frames,1)

    def test_reject_motion_mismatch(self):
        a = [50,32,.08,.8]
        self.assertIsNone(solve(a,a,[[10,0,50,1]]*10,.42))
        self.assertIsNone(solve(a,a,[[0,0,10,1]]*10,.42))
        self.assertIsNone(solve(a,[50,32,.09,.8],[[0,0,50,1]]*10,.42))

    def test_corner_needs_stationary_repeat_observations(self):
        peaks = [[13,13,245] if i!=3 else None for i in range(18)]
        fs = [dict(cut=False,ball=[13,13,1 if p else 7],fade=dict(span=[0,18])) for p in peaks]
        fs[0]['fade']['proof'] = dict(peaks=peaks,kick=17,transition='corner')
        self.assertEqual(support(fs,3)[0],[2,4])
        fs[3]['cut'] = True
        self.assertIsNone(support(fs,3))
        fs[3]['cut'] = False
        fs[5]['ball'] = [20,18,1]
        self.assertIsNone(support(fs,3))

    def test_no_pattern_across_discontinuity(self):
        frames = [dict(live=True,ball=[50+i*3,40,4],team=[],other=[]) for i in range(13)]
        self.assertEqual(len(passages(frames,6)),1)
        frames[9]['ball'][2]=7
        self.assertFalse(passages(frames,6))
        frames[9]['ball'][2]=4
        frames[5]['cut']=True
        self.assertFalse(passages(frames,6))

    def test_goal_boundary_and_gap_partition(self):
        from .scout_evidence import tracking_gaps
        fs=[dict(live=True,ball=[50+i*3,40,4],team=[],other=[]) for i in range(13)]
        fs[-1].update(goal_context=[11,'1-0',8,1,None],goal_region=True)
        self.assertFalse(passages(fs,6))
        for i in range(8,13):fs[i]['ball'][2]=7
        fs[11]['cut']=True
        audit=tracking_gaps(fs)
        self.assertEqual(audit['counts'],[10,3])
        self.assertEqual([(g['i'],g['end'],g['after']) for g in audit['gaps']],
                         [(8,10,False),(10,11,True),(11,13,True)])
