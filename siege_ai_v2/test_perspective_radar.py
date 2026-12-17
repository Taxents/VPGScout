import unittest
import cv2,numpy as np,torch
from .perspective_radar import SOURCE,TARGET,normalize,disc_support,probe,PerspectiveScanner
from .radar_observations import extract


class TestPerspectiveRadar(unittest.TestCase):
    def test_corners(self):
        points=np.zeros((4,13),np.uint8)
        points[:,:2]=SOURCE
        np.testing.assert_allclose(normalize(points)[:,:2],TARGET,atol=.01)

    def test_probe(self):
        im=np.full((720,1280,3),140,np.uint8)
        self.assertFalse(probe([im]*30,[True]*30))
        cv2.fillConvexPoly(im,SOURCE.astype(np.int32)+[512,550],(75,75,75))
        self.assertTrue(probe([im]*30,[True]*30))
        self.assertFalse(probe([im]*30,[False]*30))
        im[:]=140
        im[577:682,541:739]=75
        self.assertFalse(probe([im]*30,[True]*30))

    def test_sample_order_and_cuts(self):
        seen=[]
        def infer(images,bounds):
            self.assertEqual(bounds,(5,250,20,138))
            seen.extend([tuple(im[50,100,0] for im in images[i:i+3]) for i in range(len(images)-2)])
            return [np.zeros((0,13),np.uint8)]*(len(images)-2)
        scanner=PerspectiveScanner(infer)
        for i in range(52):
            scanner.append(np.full((720,1280,3),i,np.uint8),cut=i in (25,51))
        rows,states,_=scanner.finish()
        self.assertEqual(len(rows),52)
        self.assertFalse(any(states))
        self.assertEqual([x[1] for x in seen],list(range(52)))
        self.assertEqual(seen[24],(23,24,24))
        self.assertEqual(seen[25],(25,25,26))
        self.assertEqual(seen[51],(51,51,51))

    def test_red_motion(self):
        row=np.zeros((9,13),float)
        row[:,0]=np.arange(9)*16+20
        row[:,1]=40
        row[:,3]=231
        row[:,10:13]=[100,80,170]
        rows=[row.copy() for _ in range(30)]
        rows[20][1,3]=130
        rows[20][2,3]=130
        rows[20][2,12]=80
        live=[True]*30
        result=disc_support(rows,live,[],15)
        self.assertTrue(result[20][1])
        self.assertFalse(result[20][2])
        self.assertFalse(disc_support(rows,live,[21],15)[20][1])
        self.assertEqual(rows[20][1,3],130)

    def test_byte_bounds(self):
        scores=torch.zeros((1,6,160,256))
        scores[0,1,55,250]=1
        images=[np.zeros((160,256,3),np.uint8)]
        out=extract(scores,images,bounds=(5,250,20,138))
        self.assertEqual(out[0][0,:2].tolist(),[250,55])
        self.assertRaises(ValueError,extract,scores,images,bounds=(5,251,20,138))
        self.assertRaises(ValueError,extract,torch.zeros((1,6,160,257)),images)

