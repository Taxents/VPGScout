import unittest
from types import SimpleNamespace
import numpy as np
from .turf_motion import extend
from .dual_tracking import follow_peer
from .pitch_first import RADAR,camera


class Registration(unittest.TestCase):
    def test_corner_extension_needs_matching_teams_and_contiguous_cues(self):
        from .second_camera import corner_edges,radar_edges
        peaks=[[20+8*i,30,0,240] for i in range(6)]+[[20+8*i,85,240,0] for i in range(6)]
        raw=radar_edges([peaks]*10,0,[0,3],{6,7,8,9,20})
        self.assertEqual(raw[5][0][0],[20,33,240])
        rows={i:[raw[5],[],[],None,None] for i in range(6,10)}
        raw[2]=raw[2][::-1]
        corner_edges(rows,raw,{})
        self.assertEqual(min(rows),6)
        corner_edges(rows,raw,{i:[['corner']] for i in range(10)})
        self.assertEqual(min(rows),3)
        self.assertEqual(rows[3][1:],[[],[],None,None])

    def test_propagation_filters_penalty_spot_and_air(self):
        scene=SimpleNamespace(live=[True]*5,model={'lens':0,'ratio':1},
            camera_ball=[[480,270,q] for q in (.97,.97,.7,.97,.97)],
            contacts=set(),flight={3})
        fits={i:(.08,[34 if i==1 else 14,64],-2,.4 if i==4 else .1) for i in range(5)}
        self.assertEqual(camera(scene,fits,ball_only=True)[1],[[14,64],None,None,None,None])

    def test_motion_both_directions_and_cut(self):
        scene=SimpleNamespace(live=[True]*17,cuts=set(),model={'scale':.1},
                              turf={t:[1,[5,-2],30,.1] for t in range(1,17)})
        anchor=(.1,[90,60],8,.1)
        fits={8:anchor}
        extend(scene,fits)
        np.testing.assert_allclose(fits[0][1],[86,61.6])
        np.testing.assert_allclose(fits[16][1],[94,58.4])
        self.assertEqual(fits[8],anchor)
        scene.cuts={4}
        scene.turf[10][2]=7
        fits={8:anchor}
        extend(scene,fits)
        self.assertEqual(fits,{8:anchor})

    def test_conflicting_registrations(self):
        scene=SimpleNamespace(live=[True]*9,cuts=set(),model={'scale':.1},
                              turf={t:[1,[0,0],30,.1] for t in range(1,9)})
        fits={0:(.1,[90,60],8,.1),8:(.1,[98,60],7,.2)}
        extend(scene,fits)
        self.assertEqual(len(fits),2)

    def test_secondary_lock_breaks_on_cut_or_primary_return(self):
        scene=SimpleNamespace(live=[True]*10,cuts={7})
        row=[[i,10*i,50,RADAR] for i in range(6)]
        two=([[row]*10,[row]*10],None,dict.fromkeys(range(10)))
        one=([[[] for _ in range(10)] for _ in range(2)],)
        def run(lock):return follow_peer(scene,scene,one,two,set(range(lock)))
        self.assertFalse(run(3))
        self.assertEqual(run(4),{4,5,6})
        one[0][0][5]=row
        self.assertEqual(run(4),{4})
