import unittest
from copy import deepcopy
import numpy as np
from .disc_paths import bridge,discs,recover


def peak(x,y,k=4):
    return [x,y,248,0,0,0,k,243,0,0,0,0,0]


class DiscTests(unittest.TestCase):
    def setUp(self):
        self.path={i:(100,60,1 if i<=20 else 2,.9) for i in [19,20,30,31]}
        self.occupied={i:{13:(16,60,1,.95)} for i in range(21,30)}
        self.rows={i:[(peak(100,60,13),peak(100,60,13))] for i in self.occupied}
        self.cam={}

    def solve(self):
        return bridge(4,20,30,self.path,self.occupied,self.rows.get,self.cam)

    def test_conflicting_colour_accounted_for(self):
        self.assertEqual(len(self.solve()['samples']),9)
        for group in self.occupied.values():group.clear()
        self.assertIsNone(self.solve())

    def test_repeated_centre(self):
        self.assertFalse(discs(np.array([peak(99,60),peak(101,60)]),np.array([peak(100,60)])))
        self.assertFalse(discs(np.array([peak(100,60)]),np.array([peak(99,60),peak(101,60)])))

    def test_occupied_interpolation(self):
        self.rows[23]=[]
        self.occupied[23][9]=(100,61,1,.9)
        self.assertIsNone(self.solve())

    def test_rival_path(self):
        for i in range(21,30):
            p=peak(104,60)
            self.rows[i].append((p,p))
        self.assertIsNone(self.solve())

    def test_camera_disagrees(self):
        self.cam[26]=(112,60,.85)
        self.assertIsNone(self.solve())

    def test_unsupported_middle(self):
        for i in range(22,29):self.rows[i]=[]
        self.assertIsNone(self.solve())

    def test_no_estimated_anchor(self):
        self.path[20]=(100,60,1,0)
        self.assertIsNone(self.solve())

    def test_merge_and_boundaries(self):
        tr=dict(frames=[],fps=6)
        rows=[]
        for i in range(60):
            team=[[k,20+i*2,y,1,.9] for k,y in [(5,20),(6,90)]]+[[13,16,60,1,.95]]
            row=np.array([peak(x,y,k) for k,x,y,_,_ in team]+[peak(100,60,13)],dtype=np.uint8)
            rows.extend([row,row])
            if i in self.path:team.append([4,*self.path[i]])
            tr['frames'].append(dict(team=team))
        source=deepcopy(tr)
        m=dict(fills={},counts={},spans=[],boundaries=[],analysis_eligible=False)
        def run(layer,blocked=set()):
            return recover(tr,layer,rows,rows,[True]*60,blocked,{})
        self.assertFalse(run(dict(m,boundaries=[28])))
        self.assertFalse(run(dict(m),{(25,4)}))
        self.assertRaises(ValueError,run,dict(m,analysis_eligible=True))
        self.assertEqual(len(run(m)),1)
        self.assertRaises(ValueError,run,m)
        self.assertEqual(tr,source)
        self.assertTrue(all(m['fills'][i]['team'][0][4]==0 for i in range(21,30)))


    def test_sensor_overlap(self):
        from .sensor_handoff import handoff
        rows={2*i+1:np.array([peak(100,60)] if i>=24 else []) for i in self.occupied}
        def attempt():
            return handoff(4,20,30,self.path,self.occupied,rows,self.cam)
        self.cam={i:[100,60,.9] for i in range(21,25)}
        self.assertEqual(attempt()['shared'],[24])
        self.cam.pop(24)
        self.assertIsNone(attempt())
        self.cam[24]=[94,60,.9]
        self.assertIsNone(attempt())
        self.cam[24]=[100,60,.9]
        self.occupied[25][9]=[101,60,1,.92]
        self.assertIsNone(attempt())

    def test_insufficient_sensor_support(self):
        from .sensor_handoff import handoff
        rows={2*i+1:np.array([peak(100,60)] if i<=23 else []) for i in self.occupied}
        cam={i:[100,60,.9] for i in range(21,24)}
        self.assertIsNone(handoff(4,20,30,self.path,self.occupied,rows,cam))

