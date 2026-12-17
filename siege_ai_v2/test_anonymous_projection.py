import unittest
import numpy as np
from .anonymous_projection import calibrate,project,rectify,learn,infer,supplement


class ProjectionTest(unittest.TestCase):
    def setUp(self):
        self.feet=np.array([[153,115],[720,380],[611,153],[580,333],[308,388],[479,271],[321,254],[820,200]],float)
        self.dots=rectify(self.feet,.0011,.43)*.088+[110,64]
        self.row=np.array([[x,y,0,244] for x,y in self.dots])
        self.bodies=[[x,y,35,.95,0,.8] for x,y in self.feet]+[[420,290,35,.85,1,.75]]
        self.model=dict(lens=.0011,ratio=.43,scale=.088,side=0)

    def test_permutation_and_outlier(self):
        fit=calibrate(self.feet,np.vstack(([60,100],self.dots[::-1])))
        self.assertEqual(fit['n'],8)
        np.testing.assert_allclose(project(self.feet,fit),self.dots,atol=.01)
        self.assertIsNone(calibrate(self.feet,self.dots[:4]))
        self.assertIsNone(calibrate(self.feet,np.tile(self.dots[0],(9,1))))
        self.assertIsNone(calibrate(np.tile(self.feet[0],(9,1)),self.dots))

    def test_no_triangle_leak(self):
        rows=[self.row]*5
        a,_=infer([self.bodies]*5,rows,[True]*5,[],self.model)
        changed=np.vstack((self.row,[[120,64,255,0],[105,32,255,0]]))
        b,_=infer([self.bodies]*5,[changed]*5,[True]*5,[],self.model)
        self.assertEqual(a,b)
        self.assertEqual(list(map(len,a)),[0,1,1,1,0])
        b,_=infer([self.bodies]*5,rows,[True]*5,[2],self.model)
        self.assertEqual(list(map(len,b)),[0,0,0,1,0])
        b,_=infer([self.bodies]*5,rows,[True,True,False,True,True],[],self.model)
        self.assertFalse(any(b))

    def test_kit_choice(self):
        result=learn([self.bodies]*180,[self.row]*180,[True]*180,126)
        self.assertEqual(result['side'],0)
        self.assertAlmostEqual(result['ratio'],.43)
        self.assertAlmostEqual(result['lens'],.0011)
        same=self.bodies+[[x,y,35,.95,1,.8] for x,y in self.feet]
        self.assertIsNone(learn([same]*180,[self.row]*180,[True]*180,126))

    def test_no_identity_or_duplicate(self):
        frame=[[22,40,1,'track']]
        out=supplement([frame],[[[23,41],[100,60],[101,60],[55,60]]])
        self.assertEqual(out,[frame+[[55,60,None,'camera']]])
        self.assertEqual(supplement([frame*11],[[[55,60]]]),[frame*11])
        self.assertEqual(len(frame),1)


    def test_calibration_stops_at_half(self):
        from .camera_comparison import calibration_stop
        self.assertEqual(calibration_stop(5838,[0,2880]),2880)
        self.assertEqual(calibration_stop(6320,[]),3000)
        self.assertEqual(calibration_stop(400,[0,210]),200)

