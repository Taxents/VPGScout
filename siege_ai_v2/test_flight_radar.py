import unittest
from unittest.mock import patch
import numpy as np
from .flight_radar import peaks,proposals,path_checks,airborne,recover
from .camera_control import spells
from .ball_timeline import motion_votes


class BallFlight(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        self.view={}
        for i in range(12):
            self.view[i]=[50+4*i,30]
            for x in (49+4*i,51+4*i):
                self.rows.append(np.array([[x,60,0,0,240,0,8,2,0,0,124,134,148]],np.uint8))
        self.empty=[v[:0] for v in self.rows]
        self.layer=dict(fills={},counts={},spans=[])
        self.frames=[dict(ball=None) for _ in self.view]

    def paths(self,blocked=set()):
        return path_checks(proposals(self.empty,self.rows,self.view,blocked),self.view,blocked)

    def test_loft_uses_radar_depth(self):
        paths=self.paths()
        self.assertEqual(paths[4][1],[66,60])
        self.assertAlmostEqual(airborne(paths,self.view,set())[4]['separation_m'],19.25,places=2)
        self.frames[6]['ball']=[74,60]
        added=recover(self.layer,self.frames,paths,set())
        self.assertNotIn(6,added)
        self.assertEqual(added[4],[66,60])
        self.assertIsNone(self.frames[4]['ball'])

    def test_ground_and_stationary(self):
        paths=self.paths()
        self.assertFalse(airborne(paths,{i:[x,60] for i,(x,_) in self.view.items()},set()))
        for row in self.rows:row[0,0]=70
        self.assertFalse(self.paths())

    def test_competing_cross(self):
        self.rows=[np.vstack([v,v.copy()]) for v in self.rows]
        for row in self.rows:row[1,1]=75
        self.assertFalse(self.paths())

    def test_blue_kit(self):
        self.rows[0][0,10]=215
        self.assertFalse(peaks(self.rows[0]))

    def test_no_camera_support(self):
        self.view={}
        self.assertFalse(self.paths())

    def test_break(self):
        result=self.paths({4,6})
        self.assertNotIn(4,result)
        self.assertNotIn(5,result)
        self.assertNotIn(6,result)

    def test_no_flashes_or_jump(self):
        paths=self.paths()
        for length in (1,2,3):
            self.assertFalse(recover(self.layer,self.frames,{i:paths[i] for i in range(1,length+1)},set()))
        self.frames[3]['ball']=[164,80]
        self.assertNotIn(4,recover(self.layer,self.frames,paths,set()))

    def test_airborne_does_not_vote_for_contact(self):
        balls=[[70+3*i,60,.95] for i in range(6)]
        feet=[[[x,y,30,'HOME']] for x,y,_ in balls]
        points=[None]*6
        _,touches,_=spells(balls,feet,[[]]*6,6,[True]*6,[],points,airborne={1,2,3})
        self.assertEqual(touches[1:4],[None]*3)
        self.assertEqual(points[1:4],[None]*3)
        detail=dict(ball=balls,feet=feet,live=[True]*6,fps=6)
        self.assertTrue(motion_votes(detail,set())[0])
        detail['flight_checks']=[dict(sample=i) for i in (1,2,3)]
        self.assertFalse(motion_votes(detail,set())[0])

    def test_incompatible_raw_has_independent_alternative(self):
        from .flight_radar import disputed_jumps
        self.frames[3]['ball']=[62,60]
        self.frames[4]['ball']=[178,45]
        disputed_jumps(self.layer,self.frames,self.paths(),self.view,set())
        self.assertEqual(self.layer['ball_conflicts'],{4:[66,60]})
        self.assertEqual(self.frames[4]['ball'],[178,45])
        self.assertEqual(self.layer['flight_disputes'][4]['raw'],[178,45])

    def test_no_alternative_and_cut(self):
        from .flight_radar import disputed_jumps
        self.frames[3]['ball']=[62,60]
        self.frames[4]['ball']=[178,45]
        disputed_jumps(self.layer,self.frames,{},self.view,{4})
        self.assertFalse(self.layer['withheld_ball_jumps'])
        disputed_jumps(self.layer,self.frames,{},self.view,set())
        self.assertEqual(self.layer['withheld_ball_jumps'],{4:[178,45]})
        self.assertNotIn(4,recover(self.layer,self.frames,self.paths(),set()))

    def test_ambiguous_vertical_change_preserved(self):
        from .flight_radar import disputed_jumps
        self.frames[3]['ball']=[62,60]
        self.frames[4]['ball']=[66,90]
        disputed_jumps(self.layer,self.frames,{},self.view,set())
        self.assertFalse(self.layer['withheld_ball_jumps'])

    def test_flight_splits_same_kit_receivers(self):
        balls=[[70+3*i,60,.95] for i in range(9)]
        feet=[[[x,y,30,'HOME']] for x,y,_ in balls]
        args=(balls,feet,[[]]*9,6,[True]*9,[])
        self.assertEqual(len(spells(*args)[0]),1)
        spans,_,_=spells(*args,airborne={3,4,5})
        self.assertEqual([s['contact'] for s in spans],[[0,1,2],[6,7,8]])

    def test_isolated_dot_needs_three_projections(self):
        from .flight_radar import disputed_jumps
        self.frames[4]['ball']=[178,45]
        disputed_jumps(self.layer,self.frames,{},self.view,{3})
        self.assertFalse(self.layer['withheld_ball_jumps'])
        disputed_jumps(self.layer,self.frames,{},self.view,set())
        self.assertEqual(self.layer['withheld_ball_jumps'],{4:[178,45]})

    def test_red_layout_abstains(self):
        from .flight_radar import guard_contacts,supplement
        sym=dict(red_applied=True,paired=self.rows,interleaved=self.rows)
        self.assertEqual(guard_contacts([1]*12,[],6,[],[],(sym,0)),{})
        self.assertEqual(supplement(dict(summary=dict(red_opponents={})),{},[],[],{},self.layer),{})
        self.assertEqual(self.layer,dict(fills={},counts={},spans=[]))
