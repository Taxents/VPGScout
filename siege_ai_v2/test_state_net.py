import unittest
from collections import Counter
import numpy as np
from .state_net import recover,verify
from .state_geometry import Pose,ORIGIN,METRES
from .scout_evidence import goal_aftermath
from .state_residual_tracks import exit_track


class TestGoalMouth(unittest.TestCase):
    def scene(self,side=1):
        cx=94 if side==1 else 11
        cam=Pose(np.array([cx,37]),.076,.0011,.43,.8)
        frames=[]
        rows=[]
        for i in range(8):
            x=[-1,-3,-5,-6,-6,-5,-3,-.6][i]
            xy=np.array([(105 if side==1 else 0)+side*x,33])/METRES+ORIGIN
            frames.append(dict(live=True,cut=False,camera_pose=[cx,37,.076,.8],
                               ball=[*xy,1 if i==0 else 4],supports={}))
            for j in range(5):
                t=i*5+j-2
                u=min(1,t/8)
                w=max(0,(t-8)/27)
                x=-1+3.4*u-3*w
                z=1.3*(1-w)
                pixel=cam.project([(105 if side==1 else 0)+side*x,33,z])
                rows.append([[],[[*pixel,.95]]])
        frames[-1].update(goal_context=[7,'1-0',0,side,[]],goal_region=True)
        return frames,rows,dict(lens=.0011,ratio=.43)

    def test_both_goals(self):
        for side in (-1,1):
            fs,rows,m=self.scene(side)
            recover(fs,rows,m,Counter())
            self.assertIn('net_fit',fs[0])
            verify(fs,0,7)
            self.assertTrue(all(f['ball'][2]==6 for f in fs[1:7]))
            self.assertNotIn(0,goal_aftermath(fs))
            self.assertIn(6,goal_aftermath(fs))
            fs[2]['flight3d']['z']+=.2
            with self.assertRaises(AssertionError):
                verify(fs,0,7)

    def test_no_score_or_camera_cut_or_occlusion(self):
        for key in ('score','cut','pixels','radar'):
            fs,rows,m=self.scene()
            if key=='score':del fs[-1]['goal_context']
            if key=='cut':fs[3]['cut']=True
            if key=='pixels':
                for row in rows[5:25]:row[1]=[]
            if key=='radar':fs[2]['ball'][2]=1
            recover(fs,rows,m,Counter())
            self.assertNotIn('net_fit',fs[0])

    def test_exit_assignment_rejects_ambiguous_teammate(self):
        path=np.zeros((20,22,2))
        path[:,0]=[25,20]
        free=np.ones((18,22),bool)
        run=[(i,0,np.array([25.,20.])) for i in range(18)]
        self.assertEqual(exit_track(run,path,free,0,[0],14),(0,0,18))
        self.assertIsNone(exit_track(run,path,free,0,[0],4))
        self.assertIsNone(exit_track(run,path,free,0,[],14))
        path[:,1]=[25.5,20]
        self.assertIsNone(exit_track(run,path,free,0,[0],14))
