import unittest
from copy import deepcopy
import numpy as np
from .colour_confusion import learn,camera_votes,check_tracks


class ColourTests(unittest.TestCase):
    def setUp(self):
        frames=[]
        self.rows=[]
        self.cam={4:{},10:{}}
        for t in range(260):
            x=24+t%120
            team=[[4,x,32,1,.95],[13,180,60,2,.95],[7,x,85,3,.95]]
            if 210<=t<215:team=team[1:]
            self.cam[4][t]=[x,32,.92]
            self.cam[10][t]=[x,52,.9]
            frames.append(dict(team=team))
            row=np.array([[x+1,32,250,0,0,0,13 if t%3==0 or 210<=t<215 else 4,245,0,0,0,0,0],
                          [x,85,250,0,0,0,7,245,0,0,0,0,0],
                          [180,60,250,0,0,0,13,245,0,0,0,0,0]],dtype=np.uint8)
            self.rows.extend([row.copy(),row])
        self.tr=dict(frames=frames,fps=6,counts={'cyan':255})

    def test_exact_inputs_preserved(self):
        old=deepcopy(self.cam)
        rows,cam,votes=camera_votes(self.tr,self.cam,self.rows)
        self.assertEqual(len(votes),5)
        self.assertEqual(self.cam,old)
        self.assertEqual(self.rows[421][0,6],13)
        self.assertEqual(rows[421][0,6],4)
        self.assertAlmostEqual(cam[4][210][0],114.6)

    def test_no_rival_elsewhere(self):
        for t in range(210,215):self.tr['frames'][t]['team'].pop(0)
        self.assertFalse(camera_votes(self.tr,self.cam,self.rows)[2])

    def test_unreliable_rival(self):
        for t in range(210,215):self.tr['frames'][t]['team'][0][4]=.55
        self.assertFalse(camera_votes(self.tr,self.cam,self.rows)[2])

    def test_conflicting_projection(self):
        for t in range(210,215):self.cam[10][t]=self.cam[4][t]
        self.assertFalse(camera_votes(self.tr,self.cam,self.rows)[2])

    def test_missing_calibration(self):
        self.assertFalse(learn(self.tr,{4:dict(list(self.cam[4].items())[:90])},self.rows))

    def test_multiple_readings(self):
        for t in range(210,215):
            row=self.rows[2*t+1]
            self.rows[2*t+1]=np.vstack([row,row[0]])
        self.assertFalse(camera_votes(self.tr,self.cam,self.rows)[2])

    def test_repeated_other_colour(self):
        for t in (218,219):
            self.tr['frames'][t]['team'][0][2]=52
        def trial(cuts):
            return check_tracks(self.tr,self.cam,self.rows,[True]*260,cuts,{4:'cyan'})
        self.assertFalse(trial([219]))
        self.assertEqual(trial([])[0]['support'],[218,219])
        self.assertEqual(self.tr['counts']['cyan'],253)
        self.assertEqual(self.tr['rejected_tracks'][0]['other'],10)

    def test_single_conflict_abstains(self):
        self.tr['frames'][218]['team'][0][2]=52
        self.assertFalse(check_tracks(self.tr,self.cam,self.rows,[True]*260,[],{4:'cyan'}))
