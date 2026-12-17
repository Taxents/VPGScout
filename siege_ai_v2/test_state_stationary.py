import unittest
from collections import Counter
from copy import deepcopy
from .state_stationary import recover,restore_and_check


class StationaryBall(unittest.TestCase):
    def setUp(self):
        self.frames=[dict(live=True,cut=i==2,control='unknown',supports={},
                          ball=[150,70,1] if i in (0,1,6,7) else [140,60,4],
                          motion30=[[1,[]],[22,[]]] if i==2 else [])
                     for i in range(8)]
        self.peer=[[[0,0,100,1],[[300,300,.97]]] for _ in range(40)]

    def test_estimate_replays(self):
        before=deepcopy(self.frames)
        stats=Counter()
        recover(self.frames,self.peer,stats)
        self.assertEqual(stats['stationary_ball_estimates'],4)
        self.assertEqual(self.frames[2]['motion30'],[[1,[]]])
        for f in self.frames[2:6]:
            self.assertEqual(f['ball'],[150,70,6])
            self.assertEqual(f['supports']['ball'],[1,6])
        self.assertEqual(restore_and_check(self.frames),before)
        self.frames[3]['ball'][0]+=1
        with self.assertRaises(AssertionError):restore_and_check(self.frames)

    def test_missing_or_moving_peer(self):
        for i,row in ((0,[[0,0,100,1],[]]),(39,[[0,0,100,1],[[303,300,.99]]]),
                      (15,[[1,0,100,1],[[300,300,.97]]]),(25,[[0,0,100,1],[[300,300,.89]]])):
            peer=deepcopy(self.peer)
            peer[i]=row
            before=deepcopy(self.frames)
            recover(self.frames,peer,Counter())
            self.assertEqual(self.frames,before)

    def test_pan_with_stationary_screen_point(self):
        for flow,_ in self.peer:flow[0]=.1
        recover(self.frames,self.peer,Counter())
        self.assertEqual(self.frames[2]['ball'][2],4)

    def test_conflicting_context(self):
        for index,key,value in [(2,'cut',False),(3,'live',False),(4,'flight3d',{'samples':[1]}),
                                (5,'control','team'),(6,'ball',[144,70,1]),(1,'motion30',[[22,[]]])]:
            frames=deepcopy(self.frames)
            frames[index][key]=value
            recover(frames,self.peer,Counter())
            self.assertEqual(frames[2]['ball'][2],4)
