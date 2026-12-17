from collections import Counter
import unittest
from .state_keeper_slots import apply, restore_and_check, trace
from .state_start_depth import track


class TestKeeperRecovery(unittest.TestCase):
    def test_isolated_kickoff_marker(self):
        field=[[80+i,40,0,240,5] for i in range(12)]
        scans=[field+[[18+i,65,0,240,5]] for i in range(5)]
        self.assertEqual(len(track(scans,-1,0)),5)
        self.assertIsNone(track(scans,-1,1))
        for scan in scans:scan.append([22,67,0,248,5])
        self.assertIsNone(track(scans,-1,0))

    def test_ambiguous_or_moving_badge(self):
        scans=[[[19,64,0,244,5]] for i in range(30)]
        scans[0]=[[28,66,0,220,4]]
        path,hits=trace(scans,-1,0,[19,64])
        self.assertEqual(path[0],[19,64])
        self.assertNotIn(0,hits)
        scans[12]=[[29,65,0,240,5]]
        self.assertIsNone(trace(scans,-1,0,[19,64]))
        for i in range(9,17):scans[i]=[]
        self.assertIsNone(trace(scans,-1,0,[19,64]))

    def fixture(self):
        fs=[]
        for i in range(100):
            team=[[k,62+4*k,30+6*k,4,0] for k in range(11)]
            if i<25:team[0]=[-100,66,37,7,0]
            elif i==25:team[0]=[0,66,37,4,0]
            elif i<39:team[0]=[-100,66-(i-25)*47/14,37+(i-25)*27/14,5,0]
            else:team[0]=[0,19,64,1,0]
            other=[[k,120+4*k,40+5*k,4,0] for k in range(11)]
            fs.append(dict(live=True,cut=i==0,team=team,other=other,
                ball=[111,64,6],camera_mode='kickoff' if i<10 else 'wide',
                supports={'team':{},'other':{}}))
        return fs,[[[19,64,0,240,5]] for _ in range(29)]

    def test_replay_and_detect_tampering(self):
        fs,scans=self.fixture()
        apply(fs,0,10,scans,Counter())
        self.assertEqual(fs[8]['team'][0][1:4],[19,64,6])
        old=restore_and_check(fs)
        self.assertEqual(old[8]['team'][0][1:4],[66,37,7])
        fs[8]['team'][0][1]+=1
        with self.assertRaises(AssertionError):
            restore_and_check(fs)

    def test_requires_duplicate_and_no_cut(self):
        for mode in ('cut','distinct','wrong_team'):
            fs,scans=self.fixture()
            if mode=='cut':fs[12]['cut']=True
            if mode=='distinct':
                for f in fs:f['team'][1][2]=80
            if mode=='wrong_team':
                for s in scans:s[0][2]=1
            apply(fs,0,10,scans,Counter())
            self.assertNotIn('keeper_prior',fs[0])
