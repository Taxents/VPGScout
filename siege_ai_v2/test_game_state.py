import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from .state_geometry import Pose,triangulate,refine_window
from .state_graph import graph
from .state_players import allocate,cuts_flow
from .state_observations import cluster
from .state_ball import search,flights
from .state_motion import measure
from .state_capture import load
from .game_state import solve
from .check_continuous_replay import check_solution


class Reconstruction(unittest.TestCase):
    def setUp(self):
        self.cam=Pose(np.array([55.,36.]),.085,.00115,.43,.6)

    def test_world_round_trip(self):
        world=np.array([[49,31,0],[61,40,4],[53,25,11]],float)
        uv=self.cam.project(world)
        np.testing.assert_allclose(self.cam.at_height(uv,world[:,2]),world[:,:2])
        for p,q in zip(uv,world):
            h,err=self.cam.lift(p,q[:2])
            self.assertAlmostEqual(h,q[2])
            self.assertLess(err,1.e-6)

    def test_nearly_identical_view_is_not_depth(self):
        xyz=np.array([60.,39.,4.])
        p=self.cam.project(xyz)
        self.assertIsNone(triangulate(self.cam,p,self.cam,p))
        other=Pose(np.array([24.,32.]),.075,.0012,.44,.5)
        np.testing.assert_allclose(triangulate(self.cam,p,other,other.project(xyz)),xyz)

    def test_zero_camera_movement(self):
        cams=[Pose(self.cam.xy.copy(),.085,.00115,.43,.6) for i in range(6)]
        refine_window(cams,[[]]*6,[np.zeros(2)]*6)
        np.testing.assert_allclose(cams[0].xy,self.cam.xy)

    def test_hidden_target_cannot_send_message_to_itself(self):
        x=np.ones((4,23,2))
        x[:,0]=30
        x[3,1]=3
        args=(np.array([0]),np.array([3]),np.array([0]))
        before=graph(x,*args)
        x[3,0]=100
        np.testing.assert_allclose(graph(x,*args),before)

    def test_assignment_exclusive_and_respects_side(self):
        pts={(4,0):np.array([1.,1]),(4,1):np.array([3.,1]),(4,12):np.array([1.,1])}
        priors={k:(p,2,'x') for k,p in pts.items()}
        obs={4:np.array([[1.,1,0,.7,1,3]])}
        self.assertEqual(list(allocate(pts,priors,obs)),[(4,0)])
        obs[4][0,2]=-1
        self.assertFalse(allocate(pts,priors,obs))

    def test_no_link_through_nonplay(self):
        fs=[dict(live=i!=2,cut=i==3) for i in range(5)]
        x=np.array([[[5.*j,20.] for j in range(23)]]*5)
        self.assertFalse(cuts_flow(fs,x))

    def test_radar_one_vote_per_frame(self):
        row=np.array([[10.,10,0],[10.2,10,0]])
        self.assertEqual([len(g) for g in cluster([row,row],1.2)],[2,2])

    def test_contact_alternative_beats_remote_peak(self):
        seq=[[(np.array([1.,0.]),.75,'control',5),(np.array([45.,0.]),.99,'free',5)]]
        self.assertEqual(search(seq,np.zeros(2),np.zeros(2))[0][3][0][2],'control')

    def test_ballistic_arc(self):
        from .state_geometry import METRES,ORIGIN
        from collections import Counter
        fs=[];cams={};raw={}
        for t in range(7):
            p=np.array([42+t*2.,36.,5*t/6*(1-t/6)])
            fs.append(dict(live=True,cut=False,ball=[*(p[:2]/METRES+ORIGIN),1]))
            cams[t]=self.cam
            raw[t*5+2]=[[*self.cam.ground(self.cam.project(p)),.93,.7]]
        flights(fs,cams,raw,{},Counter())
        self.assertAlmostEqual(fs[3]['flight3d']['z'],1.25)
        self.assertAlmostEqual(fs[3]['flight3d']['gravity'],10)

    def test_evidence_veto(self):
        f=dict(live=True,cut=False,ball=[30,45,6])
        with self.assertRaises(AssertionError):
            check_solution([f],0,22,f['ball'],[0],dict(anchors=[[0,22]],method='dense',
                           previous=[31,45,7],count=1,score=.9,ticks=[0]))

    def test_reject_incomplete_review(self):
        with self.assertRaises(ValueError):
            solve(dict(analysis_eligible=False,persistent_slots=True,fps=6,frames=[dict(live=True)]),[])
        with TemporaryDirectory() as work:
            (Path(work)/'source.json').write_text('{}')
            with self.assertRaises(ValueError):load(dict(vod='1',start=0,frames=[]),work)
