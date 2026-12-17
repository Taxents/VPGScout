from copy import deepcopy
import unittest
from .state_reveal import windows,solve,apply,restore_and_check,METRES


class TestReveal(unittest.TestCase):
    def setUp(self):
        main=[]
        peer=[]
        self.fs=[]
        for t in range(20):
            team=[[-100-j,30+9*j,30,7 if t<7 and j<8 else 1,0] for j in range(11)]
            other=[[-100-j,30+9*j,85,1,0] for j in range(11)]
            if t==0:
                for p in team+other:p[3]=7
            self.fs.append(dict(live=True,cut=t in (0,5,7,10),team=team,other=other,
                                ball=[80,55,1],supports={'team':{},'other':{},'ball':[]}))
            if 1<=t<10:
                scan=[[x,y,s,250,5] for s,side in enumerate((team,other)) for _,x,y,*_ in side]
                peer.append(scan)
                main.append([[*(p[:2]*METRES).tolist(),*p[2:]] for p in scan])
        self.data=dict(main=main,peer=peer,flow=[[0,0,110,1]]*45)

    def test_stationary_window_and_weak_leading_guide(self):
        old=deepcopy(self.fs)
        self.assertEqual(list(windows(self.fs)),[(1,10)])
        runs=solve(self.fs,1,10,self.data)
        self.assertEqual(len(runs),8)
        self.assertTrue(apply(self.fs,1,10,self.data,runs))
        self.assertEqual(self.fs[0]['team'][0][3],7)
        self.assertEqual(self.fs[5]['team'][0][3],6)
        self.assertTrue(self.fs[5]['cut'])
        self.assertEqual(restore_and_check(self.fs),old)
        self.fs[4]['team'][0][1]+=1
        with self.assertRaises(AssertionError):restore_and_check(self.fs)

    def test_moving_camera_or_missing_peer(self):
        self.data['flow'][2]=[4,0,110,1]
        self.assertFalse(solve(self.fs,1,10,self.data))
        self.data['flow'][2]=[0,0,110,1]
        self.data['peer']=[[]]*9
        self.assertFalse(solve(self.fs,1,10,self.data))

    def test_live_play_and_unsupported_exit(self):
        self.fs[4]['ball'][0]+=8
        self.assertFalse(list(windows(self.fs)))
        self.fs[4]['ball'][0]-=8
        for f in self.fs[7:11]:f['team'][0][3]=6
        self.assertNotIn(0,[j for j,*_ in solve(self.fs,1,10,self.data)])
