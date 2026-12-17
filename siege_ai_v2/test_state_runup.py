from copy import deepcopy
import unittest
from .state_runup import windows,solve,apply,restore_and_check


class Runup(unittest.TestCase):
    def setUp(self):
        team=[[i,115+6*i,45,1,1] for i in range(10)]+[[-110,145,30,7,1]]
        other=[[i,35 if not i else 65+5*i,66,1,1] for i in range(11)]
        self.frames=[dict(live=True,cut=i==0,control='unknown',team=deepcopy(team),
                          other=deepcopy(other),ball=[208,85,1],supports={'team':{},'other':{}})
                     for i in range(4)]
        self.data=[]
        for x,y,u,v,h,lens,ratio in ((684,303,757,333,56,.00123,.436),
                                      (665,279,751,311,54,.00145,.464)):
            scans=[[[[x,y,.95]],[[u,v,h,.8,95,190,185]]] for _ in self.frames]
            self.data.append([lens,ratio,[[65,84,108],[165,175,164]],scans])

    def test_estimate_replays_and_keeps_provenance(self):
        before=deepcopy(self.frames)
        self.assertEqual(list(windows(before)),[(0,4)])
        pos=solve(before,0,4,self.data)
        self.assertTrue(210<pos[0]<214)
        apply(self.frames,0,4,self.data,pos)
        self.assertEqual(self.frames[1]['team'][10][3],6)
        self.assertEqual(restore_and_check(self.frames),before)
        self.frames[1]['team'][10][1]+=1
        with self.assertRaises(AssertionError):restore_and_check(self.frames)

    def test_ambiguous_side_or_active_guide(self):
        self.frames[1]['other'][1][3]=7
        self.assertFalse(list(windows(self.frames)))
        self.frames[1]['other'][1][3]=1
        self.frames[1]['motion30']=[[10,[]]]
        self.assertFalse(list(windows(self.frames)))

    def test_rejects_moving_duplicate_or_field_player(self):
        for kind in ('movement','duplicate','shirt','disagreement','low'):
            data=deepcopy(self.data)
            scans=data[1][-1]
            body=scans[0][1][0]
            if kind=='movement':body[0]+=10
            if kind=='duplicate':scans[0][1].append(body.copy())
            if kind=='shirt':body[4:]=data[1][2][0]
            if kind=='disagreement':
                for scan in scans:scan[1][0][0]-=160
            if kind=='low':scans[1][0][0][2]=.75
            self.assertIsNone(solve(self.frames,0,4,data),kind)

    def test_left_goal_and_swapped_sides(self):
        for f in self.frames:
            f['team'],f['other']=f['other'],f['team']
            for p in f['team']+f['other']:p[1]=222-p[1]
            f['ball'][0]=14
        for view in self.data:
            for peaks,bodies in view[-1]:
                peaks[0][0]=960-peaks[0][0]
                bodies[0][0]=960-bodies[0][0]
        self.assertEqual(list(windows(self.frames)),[(0,4)])
        self.assertLess(solve(self.frames,0,4,self.data)[0],14)
