import unittest
from collections import Counter
import copy
from .state_fades import recover,verify
from .state_hud import join_guides


def sample():
    fs=[];rows=[];raw=[]
    for t in range(18):
        live=not 6<=t<12
        f=dict(live=live,cut=t in [0,6,12],team=[],other=[],ball=[80+t,60,1] if live else None)
        dots=[]
        for side,key in enumerate(('team','other')):
            for j in range(11):
                x,y=25+j*15+t,30+60*side
                if live:f[key].append([j,x,y,1,0])
                dots.append([x,y,240*(1-side),240*side,0])
        fs.append(f)
        rows.extend([[[1,0,85,4],[],dots] for _ in range(5)])
        raw.append([[80+t,60,0,0,240]])
    return fs,rows,raw


class FadeTests(unittest.TestCase):
    def test_bidirectional_and_tamper(self):
        fs,rows,raw=sample()
        fs[12]['team'].reverse()
        original=copy.deepcopy(fs)
        recover(fs,rows,[0,1],raw,Counter())
        for t in range(6,12):
            self.assertEqual(fs[t]['team'][0][1:4],[25+t,30,1])
            self.assertEqual(fs[t]['ball'],[80+t,60,1])
            verify(fs,original,t)
        fs[9]['other'][0][1]+=1
        with self.assertRaises(AssertionError):verify(fs,original,6)

    def test_no_raw_ball_no_direct_credit(self):
        fs,rows,_=sample()
        recover(fs,rows,None,None,Counter())
        self.assertEqual(fs[8]['team'][0][3],7)
        self.assertEqual(fs[8]['ball'][2],7)

    def test_bad_visual_or_radar_continuity(self):
        for fault in ('freeze','cut','missing','shift'):
            fs,rows,raw=sample()
            if fault=='freeze':
                for r in rows:r[0]=[0,0,98,0]
            if fault=='cut':rows[40][0]=[0,0,0,60]
            if fault=='missing':
                for r in rows[40:45]:r[2]=[]
            if fault=='shift':
                for p in rows[40][2]:p[1]+=15
            recover(fs,rows,[0,1],raw,Counter())
            self.assertFalse(fs[8]['live'],fault)

    def test_guide_only_at_open_edge(self):
        fs,_,_=sample()
        fs[0]['team'][0][1:4]=[18,30,7]
        accepted={(1,0):([26,30],{}),(2,0):([27,30],{})}
        self.assertEqual(join_guides(fs,accepted)[0,0],[26,30])
        fs[0]['team'][0][3]=4
        self.assertFalse(join_guides(fs,accepted))
        fs[0]['team'][0][3]=7
        fs[0]['team'][1][1]=26
        self.assertFalse(join_guides(fs,accepted))

    def test_short_gap_and_unmatched_exit(self):
        fs,rows,raw=sample()
        fs[12]['team'][0][1]=100
        for row in rows[40:45]:row[2]=row[2][:3]+row[2][4:]
        recover(fs,rows,[0,1],raw,Counter())
        self.assertEqual(fs[8]['team'][3][3],5)
        self.assertEqual(fs[8]['team'][0][3],7)
        self.assertEqual(fs[6]['fade']['proof']['order'][0],-1)

    def test_departure_recovers_known_rays(self):
        import numpy as np
        from .state_departure import flight_fit
        rays=[];radar=[]
        for t in range(10):
            xy=np.array([60-2*t,45-3*t])
            h=10*t/6-4.25*(t/6)**2
            c=np.array([65-t,110,35])
            if t<6:
                g=xy+(xy-c[:2])*h/(c[2]-h)
                rays.append([t,*g,*c])
            else:radar.append([t,*xy])
        path,z,g,e,r=flight_fit(rays,radar)
        self.assertAlmostEqual(g,8.5)
        self.assertAlmostEqual(path[3,0],54)
        self.assertAlmostEqual(z[3],5-4.25*.25)
        self.assertLess(max(e,r),1e-8)
        self.assertIsNone(flight_fit(rays[:3],radar))

    def test_corner_needs_stationary_ball_and_exit(self):
        import numpy as np
        from .state_fades import transition
        from .state_geometry import METRES
        fs,_,_=sample()
        dots=np.array([p[1:3] for p in fs[-1]['team']+fs[-1]['other']])*METRES
        data=[np.empty((0,2))]+[dots]*18
        links=[0]+[18]*17
        peaks=[[13,14,230]]*17
        self.assertEqual(transition(data,links,[25,15,4],peaks,fs[-1]),'corner')
        self.assertIsNone(transition(data,links,[25,15,4],[[90,30,250]]*17,fs[-1]))
        self.assertIsNone(transition(data,links,[25,22,4],peaks,fs[-1]))
        self.assertIsNone(transition(data,links[:-1]+[2],[25,15,4],peaks,fs[-1]))

    def test_start_requires_body_motion_continuity(self):
        from .state_start import coherent
        fs,_,_=sample()
        for f in fs[2:6]:
            f.update(camera_mode='kickoff',ball=[111,64,6])
        fs[5]['camera_pose']=[1]
        fs[8]=copy.deepcopy(fs[5])
        fs[8].update(cut=True,ball=[112,64,4])
        points=[[[20*i,40] for i in range(12)] for _ in range(4)]
        self.assertTrue(coherent(fs,6,8,points))
        points[2]=[[20*i,75] for i in range(12)]
        self.assertFalse(coherent(fs,6,8,points))
