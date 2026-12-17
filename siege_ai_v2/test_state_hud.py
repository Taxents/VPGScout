import unittest
from collections import Counter
import numpy as np
from .state_hud import link,read,recover
from .check_continuous_replay import check_solution


def fixture():
    frames=[]
    rows=[]
    for i in range(6):
        dots=[]
        f=dict(live=True,cut=i in (0,3),supports={'team':{},'other':{}},ball=[111,64,7 if i<5 else 4])
        for s,key in enumerate(('team','other')):
            f[key]=[]
            for j in range(11):
                x,y=25+j*15+i,30+60*s
                f[key].append([-100-j,30+j*15,y,4 if i==5 else 7,0])
                dots.append([x,y,240*(1-s),240*s,0])
        if i!=2:dots.append([111,64,0,0,200])
        frames.append(f)
        rows.extend([[0,0,dots]]*5)
    return frames,rows


class HudTests(unittest.TestCase):
    def test_unclassified_dots_use_anchored_team(self):
        fs,rows=fixture()
        stats=Counter()
        recover(fs,rows,None,stats)
        self.assertEqual(stats['hud_player'],110)
        self.assertTrue(fs[1]['reconstruction']['11']['unclassified'])
        check_solution(fs,1,11,fs[1]['other'][0],[5],fs[1]['reconstruction']['11'])

    def test_runoff_needs_motion(self):
        from .state_exit import outside_run
        class Camera:
            def ground(self,pixel):return np.array([108.,33.])
        rows=[[None,[[700,205,.99]]] for _ in range(25)]
        self.assertIsNone(outside_run(rows,Camera(),0,5,1))
        rows=[[None,[[700+3*i,205,.85]]] for i in range(25)]
        self.assertEqual(len(outside_run(rows,Camera(),0,5,1)),25)

    def test_crossfade_without_lines_rejected(self):
        from .state_transfer import recover as transfer
        from .state_geometry import Pose
        fs,rows=fixture()
        cam=Pose(np.array([53.,34.]),.08,.0006,.58,.5)
        data=[[[0,0,100,1],[],[],[],[]] for r in rows]
        stats=Counter()
        transfer(fs,data,{0:cam,5:cam},np.zeros((2,3)),stats)
        self.assertFalse(stats)

    def test_follow_across_cut(self):
        fs,rows=fixture()
        stats=Counter()
        recover(fs,rows,[0,1],stats)
        self.assertEqual(stats['hud_player'],110)
        self.assertEqual(stats['hud_ball'],5)
        for t in range(5):
            self.assertEqual(fs[t]['team'][0][1:4],[25+t,30,6])
            for j,p in ((0,fs[t]['team'][0]),(22,fs[t]['ball'])):
                check_solution(fs,t,j,p,[5],fs[t]['reconstruction'][str(j)])

    def test_dead_frame_breaks_chain(self):
        fs,rows=fixture()
        fs[3]['live']=False
        recover(fs,rows,[0,1],Counter())
        self.assertEqual(fs[1]['team'][0][3],7)
        self.assertEqual(fs[1]['ball'][2],7)

    def test_no_team_context(self):
        _,rows=fixture()
        dots=read(rows,1,[0,1])
        self.assertFalse(link(dots,dots[dots[:,2]!=0])[0])

    def test_ambiguous_neighbour(self):
        _,rows=fixture()
        dots=read(rows,1,[0,1])
        edges,_=link(dots,np.vstack([dots,dots[0]]))
        self.assertNotIn(0,edges)

    def test_no_repeated_evidence(self):
        _,rows=fixture()
        self.assertEqual(len(read(rows[:1],0,[0,1])),0)
