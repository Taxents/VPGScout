import unittest
from copy import deepcopy
from unittest.mock import patch
import numpy as np
from .camera_curve import fit,recover


class CameraCurve(unittest.TestCase):
    def setUp(self):
        self.tr=dict(fps=6,frames=[dict(team=[],other=[]) for _ in range(13)])
        self.m=dict(analysis_eligible=False,counts={},fills={},boundaries=[],spans=[])
        self.cam={6:{i:[60+i,70,.87] for i in range(13)}}
        self.t=[np.array([[60+i,70,230,0,0,0,6,231,0,0,0,0,0]],np.uint8)
                for i in range(13) for _ in range(2)]
        for i in (0,12):self.tr['frames'][i]['team']=[[6,60+i,70,1+i,.94]]
        self.tr['frames'][6]['team']=[[6,66,84,1,.75]]

    def run_curve(self,blocked=None,aligned=True):
        with patch('siege_ai_v2.marker_witness.aligned',return_value=aligned):
            return recover(self.tr,self.m,[True]*13,blocked or set(),self.cam,self.t,None)

    def test_isolated_wrong_observation(self):
        raw=deepcopy(self.tr)
        result=self.run_curve()
        self.assertEqual(self.tr,raw)
        self.assertEqual(len(result),1)
        self.assertEqual(self.m['counts']['team'],10)
        self.assertFalse(self.m['fills'][6]['team'])
        self.assertEqual(self.m['replacements'][6],[[6,66.,70.,1,0]])
        self.assertEqual(self.m['marker_conflicts'][6][0]['raw'],[66,84])
        with self.assertRaises(ValueError):self.run_curve()

    def test_missing_off_cycle_evidence(self):
        self.t[12]=self.t[12][:0]
        self.assertFalse(self.run_curve())

    def test_other_teammate_on_path(self):
        self.tr['frames'][4]['team']=[[9,64,70,4,.9]]
        self.assertFalse(self.run_curve())

    def test_ambiguous_endpoint(self):
        self.tr['frames'][12]['team'][0][1]+=4
        self.assertFalse(self.run_curve())

    def test_missing_camera_support(self):
        for i in range(3,8):del self.cam[6][i]
        self.assertFalse(self.run_curve())

    def test_cut(self):
        self.m['boundaries']=[5]
        self.assertFalse(self.run_curve())

    def test_disputed_identity(self):
        self.assertFalse(self.run_curve({(7,6)}))

    def test_reject_when_shifted(self):
        self.assertFalse(self.run_curve(aligned=False))

    def test_valid_raw_kept(self):
        self.tr['frames'][6]['team'][0][2]=70
        self.assertEqual(len(self.run_curve()),2)
        self.assertNotIn('replacements',self.m)

    def test_unbound(self):
        self.m['analysis_eligible']=True
        with self.assertRaises(ValueError):self.run_curve()
