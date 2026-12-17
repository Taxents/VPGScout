from unittest import TestCase
import numpy as np
from .state_impact import fit


class Impact(TestCase):
    def setUp(self):
        # Quantized positions from the Noir clearance. Contact is occluded.
        poses=[[-.34279,208.485,.1044,561.61,105,-1],
               [-.34078,206.693,.10598,558.877,102,-1],
               [-.34278,207.201,.1036,554.095,102.5,-1],
               [-.34426,201.705,.08626,546.304,104.5,-1]]
        x=[274.5,271.5,268.5,277.5,286.5,294,303,309,316.5,324,330,337.5,342,348,355.5,361.5]
        y=[166.5,174,177,165,153,141,129,121.5,111,100.5,91.5,82.5,76.5,69,61.5,54]
        self.peaks=[[u,v,.29 if i==2 else .8] for i,(u,v) in enumerate(zip(x,y))]
        self.args=dict(poses=poses,peaks=self.peaks,sine=.37555,height=2.29,velocity=-4.16,
                       gravity=8.853,target=np.array([25.815,17.044]),seconds=14/6)

    def test_pitch_geometry(self):
        from .state_corner_flight import project,tilt
        p=[-.23165,314.529,.19608,643.175,159.5,75.5]
        for y,expected in [(p[-1],0),(p[-2],13.84)]:
            for m,u,x in ((p[0],p[1],0),(p[2],p[3],16.5)):
                ground,_=project(p,tilt(p),[u+m*(y-130),y])
                np.testing.assert_allclose(ground,[x,expected],atol=1e-8)

    def test_deflection(self):
        k,origin,z,g,error=fit(**self.args)
        self.assertEqual(k,2)
        self.assertAlmostEqual(z,1.99,places=2)
        self.assertLess(error,.25)
        self.assertTrue(12<g<13)

    def test_ambiguous_neighbour(self):
        self.peaks[3][2]=.35
        self.assertIsNone(fit(**self.args))


    def test_wrong_landing_area(self):
        self.args['target'][0]+=15
        self.assertIsNone(fit(**self.args))

    def test_missing_reversal(self):
        self.peaks[0][1]=180
        self.assertIsNone(fit(**self.args))


class BoxPlayers(TestCase):
    def test_alignment_requires_both_teams(self):
        from .state_box_players import registration
        d=np.array([[i*6,20,i%2,90,3] for i in range(10)],float)
        hud=d.copy()
        hud[:,:2]+=[-.6,1.8]
        np.testing.assert_allclose(registration(d,hud),[-.6,1.8])
        d[:,2]=0
        self.assertIsNone(registration(d,hud))

    def test_only_weak_slot_changes(self):
        from .state_box_players import repair
        path=np.zeros((12,22,2))
        path[:,:,0]=np.arange(22)*4+8
        path[:,:,1]=30.
        old=path.copy()
        d=np.array([[path[0,i,0],30.7,i//11,88,3] for i in range(22)])
        weak=np.zeros((10,22),bool)
        weak[:,3]=True
        proof={}
        repair(path,weak,[d]*10,dict(feet=[d.tolist()]*10),proof)
        self.assertEqual(len(proof),10)
        self.assertTrue(all(v[3]==5 for v in proof.values()))
        self.assertGreater(path[6,3,1],30.4)
        np.testing.assert_array_equal(path[1:-1][~weak],old[1:-1][~weak])

