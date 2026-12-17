from copy import deepcopy
from unittest import TestCase
from .centre_curve import fit


class CentreCurve(TestCase):
    def setUp(self):
        self.left=[40,60,1,.95]
        self.right=[52,60,2,.95]
        self.cam={i:[40+i,60,.85] for i in range(13)}
        self.occupied={i:{} for i in range(13)}
        self.pairs={}
        for i in range(13):
            p=[40+i,60,245,0,0,0,4,240]
            self.pairs[i]=[(p,p[:])]

    def attempt(self):
        return fit(4,0,12,self.left,self.right,self.cam,self.occupied,self.pairs.get)

    def test_conflicting_colour_requires_other_body(self):
        for i in range(1,12):
            self.pairs[i][0][1][6]=13
        self.assertIsNone(self.attempt())
        for i in range(1,12):
            self.occupied[i][13]=[15,65,3,0]
        self.assertIsNone(self.attempt())
        for i in range(1,12):
            self.occupied[i][13][3]=.92
        w=self.attempt()
        self.assertEqual(len(w['ticks']),11)
        self.assertEqual(w['samples'],[(i,[40+i,60]) for i in range(1,12)])

    def test_conflicting_marker_must_be_reachable(self):
        false=[180,30,250,0,0,0,4,250]
        self.pairs[6].append((false,false[:]))
        self.assertTrue(self.attempt())
        false[:2]=[46,70]
        self.assertIsNone(self.attempt())

    def test_reject_swaps_and_crossings(self):
        self.right[1]=65
        self.assertIsNone(self.attempt())
        self.right[1]=60
        self.occupied[5][6]=[45,56,1,.93]
        self.occupied[6][6]=[46,64,1,.95]
        self.assertIsNone(self.attempt())

    def test_missing_camera_and_duplicate_discs(self):
        old=deepcopy(self.cam)
        self.cam={i:old[i] for i in (0,1,6,9,12)}
        self.assertIsNone(self.attempt())
        self.cam=old
        for i in range(1,12):
            self.pairs[i]*=2
        self.assertIsNone(self.attempt())

    def test_path_cannot_be_steered_by_disc_positions(self):
        result=self.attempt()
        for i in range(1,12):
            for p in self.pairs[i][0]:
                p[1]+=1
        self.assertEqual(self.attempt(),result)

