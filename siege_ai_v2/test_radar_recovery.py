from copy import deepcopy
import unittest
import numpy as np
from .radar_recovery import recover,verify
from .radar_players import readings


class RadarRecovery(unittest.TestCase):
    def setUp(self):
        self.data=dict(sensor_mode='radar',frames=[])
        self.rows=[]
        for i in range(13):
            team=[[j,20+6*j,35,1,1] for j in range(11)]
            other=[[j,20+6*j,85,1,1] for j in range(11)]
            ball=[100+3*i,60,1] if i in (0,12) else [100+3*i,62,7]
            self.data['frames'].append(dict(team=team,other=other,ball=ball,live=True,cut=i==0,
                                            supports=dict(team={},other={},ball=[0])))
            raw=[[x,y,245,0,0,*([0]*5),100,140,130] for _,x,y,*_ in team]
            raw.extend([[x,y,0,250,0,*([0]*5),110,110,180] for _,x,y,*_ in other])
            if i%3==0:raw.append([100+3*i,60,0,0,241,*([0]*5),111,185,230])
            self.rows.append(np.array(raw))

    def test_estimates_and_provenance(self):
        d=deepcopy(self.data)
        stats=recover(d,self.rows)
        self.assertEqual(stats['peak_estimates'],3)
        self.assertEqual(stats['interpolated'],8)
        self.assertEqual(d['frames'][2]['ball'],[106,60,6])
        self.assertEqual(d['frames'][0]['ball'],[100,60,1])
        self.assertEqual(verify(d,self.data,self.rows),stats)
        d['frames'][3]['ball'][0]+=1
        with self.assertRaises(ValueError):verify(d,self.data,self.rows)

    def test_cuts(self):
        for i in (4,8):self.data['frames'][i]['cut']=True
        self.assertFalse(recover(self.data,self.rows))

    def test_ambiguous_peak(self):
        for i in (3,6,9):self.rows[i]=np.vstack([self.rows[i],self.rows[i][-1]])
        self.assertFalse(recover(self.data,self.rows))

    def test_exclude_overlay(self):
        row=self.rows[0].copy()
        self.assertEqual(len(readings(row)),22)
        row[:8,10:]=145
        self.assertEqual(len(readings(row)),0)

    def test_no_camera_overwrite(self):
        self.data['sensor_mode']='camera_radar'
        with self.assertRaises(ValueError):recover(self.data,self.rows)
