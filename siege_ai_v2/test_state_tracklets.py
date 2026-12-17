from unittest import TestCase
import numpy as np
from .state_tracklets import solve,candidates
from .state_corner_flight import box,delivery,fit


def scene():
    path=np.zeros((10,22,2))
    path[:,:,0]=np.arange(22)*4+8
    path[:,:,1]=30.
    weak=np.zeros((8,22),bool)
    weak[:,2]=True
    rows=[np.array([[16.,31.,0.,240.,5.]]) for _ in range(8)]
    return path,weak,rows,[[[],[]] for _ in rows],{j:[] for j in range(22)}


class Tracklets(TestCase):
    def test_flag_trace_requires_unique_free_slot_and_recorded_reset(self):
        from .state_tracklets import taker,evidence_ticks
        path=np.full((22,22,2),30.)
        weak=np.zeros((20,22),bool)
        weak[:,3]=True
        right=np.zeros((22,3))
        right[5]=[16,13,1]
        extra=[[[[max(15,min(19,31-i)),12,0,245]],[]] for i in range(20)]
        extra[13][0]=[]
        info=dict(order=[-1]*22,supplement=extra)
        proof={}
        taker(info,path,weak,proof,right,16)
        self.assertFalse(proof)
        info['original_cut']=True
        weak[:,4]=True
        taker(info,path,weak,proof,right,16)
        self.assertFalse(proof)
        weak[:,4]=False
        taker(info,path,weak,proof,right,16)
        self.assertEqual(len(proof),20)
        self.assertNotIn(13,evidence_ticks(0,3,proof[13,3],proof))

    def test_isolated_track_and_no_changes_to_observed(self):
        path,weak,*args=scene()
        out,proof=solve(path,weak,*args)
        self.assertEqual(len(proof),8)
        np.testing.assert_array_equal(out[1:-1][~weak],path[1:-1][~weak])
        self.assertTrue(30<out[4,2,1]<31.1)

    def test_ambiguity_and_missing_team(self):
        data=scene()
        for d in data[2]:d[0,0]=18.
        self.assertFalse(solve(*data)[1])
        for d in data[2]:d[0,:3]=[16.,31.,-1]
        self.assertFalse(solve(*data)[1])
        data[4][2]=[-1]
        self.assertEqual(len(solve(*data)[1]),8)

    def test_gap_requires_both_sides(self):
        data=scene()
        for i in [2,5]:data[2][i]=np.empty((0,5))
        _,proof=solve(*data)
        self.assertEqual(proof[2,2][2],-1)
        self.assertEqual(proof[5,2][2],-1)
        for i in [3,4]:data[2][i]=np.empty((0,5))
        self.assertFalse(solve(*data)[1])

    def test_peer_must_agree(self):
        d=scene()[2][0]
        self.assertEqual(len(candidates(d,[[],[[90,90,1,245,4]]])),1)

    def test_missing_and_conflicting_pitch_lines(self):
        self.assertIsNone(box(None))
        self.assertIsNone(box([[290,75,680,75],[280,120,610,120],[280,155,610,155],
                               [280,80,170,462],[600,149,655,465]]))
        self.assertIsNone(delivery([],[]))

    def test_flight_geometry(self):
        rays=[];targets=[]
        for i in range(10):
            t=i/6
            p=np.array([.35+4*t,.25+23*t-.5*t*t])
            h=8*t-4.9*t*t
            c=np.array([11.,115.,35.])
            rays.append([i,*(p+(p-c[:2])*h/(35-h)),*c])
            if i>=6:targets.append([i,*p])
        path,z,coef,e,r=fit(rays,targets,0)
        self.assertLess(max(e,r),1e-8)
        self.assertAlmostEqual(z[6],3.1)
        self.assertAlmostEqual(coef[-1],9.8)
