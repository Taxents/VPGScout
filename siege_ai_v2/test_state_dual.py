from collections import Counter
import unittest
import numpy as np
from .state_dual import binding,best_chain,paired_hits
from .state_goal import recover
from .check_continuous_replay import check_solution


def goal():
    fs=[dict(live=True,cut=False,ball=[x,64,state],supports={}) for x,state in
        [(188,1),(197,1),(204,1),(196,2),(188,4),(188,4),(188,4),(188,6),(188,7),(188,7)]]
    fs.append(dict(live=False,cut=True,ball=None))
    return fs


class DensePeer(unittest.TestCase):
    def test_require_matching_clocks(self):
        d=dict(id=7,vod='10',start=300,frames=[])
        peer=dict(mid=7,primary='10',vod='11',start=300,fps=6,shift=[-1,3],
                  periods=[dict(delta=2,support=50),dict(delta=2,support=58)])
        self.assertEqual(binding(d,peer)['start'],302)
        peer['periods'][1]['delta']=3
        self.assertIsNone(binding(d,peer))
        peer['primary']='12'
        with self.assertRaises(ValueError):binding(d,peer)

    def test_bad_optional_clock_skips_dense_peer(self):
        d=dict(id=7,vod='10',start=300,frames=[])
        period=dict(delta=2,support=50)
        peer=dict(mid=7,primary='10',vod='11',start=300,fps=6,shift=[-1,3],
                  periods=[period,period])
        for bad in (None,{},dict(delta=2),dict(delta=2,support=float('nan')),
                    dict(delta='2',support=50)):
            self.assertIsNone(binding(d,dict(peer,periods=[period,bad])))
        for shift in ([0,float('nan')],['0',1],False,[0,True]):
            self.assertIsNone(binding(d,dict(peer,shift=shift)))

    def test_paint_rejected(self):
        class Camera:
            def ground(self,p):return np.array([94.,34.])
        rows=[[None,[[403,255,.98]]]]*5
        self.assertEqual(paired_hits(0,rows,rows,{0:Camera()},{0:Camera()}),[])

    def test_single_frame_does_not_count_twice(self):
        class Camera:
            def ground(self,p):return np.array([30.,20.])
        rows=[[None,[[403,255,.98],[405,255,.97]]]]+[[None,[]]]*4
        self.assertEqual(paired_hits(0,rows,rows,{0:Camera()},{0:Camera()}),[])

    def test_disconnected_or_stationary_chains(self):
        def hit(x):return [(np.array([x,3.]),.9,[0,1,2])]
        self.assertFalse(best_chain({t:hit(4.) for t in range(8)}))
        self.assertFalse(best_chain({t:hit(t*8) for t in range(5)}))
        self.assertEqual(len(best_chain({t:hit(t) for t in (0,1,4,5)})),4)

    def test_score_alone_insufficient(self):
        fs=goal()
        fs[2]['ball']=[180,64,1]
        stats=Counter()
        recover(fs,[dict(timestamp_s=1,score='1-0')],stats)
        self.assertFalse(stats)

    def test_camera_false_lock(self):
        fs=goal()
        recover(fs,[dict(timestamp_s=1,score='1-0')],Counter())
        self.assertEqual(fs[4]['ball'],[209,64,6])
        self.assertEqual(fs[8]['ball'][2],7)
        check_solution(fs,4,22,fs[4]['ball'],[0,1,2],fs[4]['reconstruction']['22'])

    def test_preserve_radar(self):
        fs=goal()
        fs[5]['ball'][2]=1
        stats=Counter()
        recover(fs,[dict(timestamp_s=1,score='1-0')],stats)
        self.assertFalse(stats)
