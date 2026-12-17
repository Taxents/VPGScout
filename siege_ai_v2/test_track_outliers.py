import unittest
import numpy as np
from .track_outliers import quarantine


class TestOutliers(unittest.TestCase):
    def setUp(self):
        frames=[]
        self.rows=[]
        self.live=[True]*60
        self.cuts=[]
        for i in range(60):
            team=[[k,20+i*2,20*k,1,.95] for k in (4,5)]
            if i<=20 or i>=38:team.append([6,17,64,1 if i<=20 else 3,.9])
            elif 26<=i<=32:team.append([6,120,76,2,.92])
            frames.append(dict(team=team))
            peaks=[[k,20+i*2,20*k] for k in (4,5)]+[[6,16,64]]
            row=np.array([[x,y,250,0,0,0,k,235,0,0,0,0,0] for k,x,y in peaks],dtype=np.uint8)
            self.rows.extend([row.copy(),row])
        self.tr=dict(frames=frames,fps=6,counts={'sky':50})

    def check_result(self,expected=False):
        quarantine(self.tr,self.live,self.cuts,self.rows,{6:'sky'})
        self.assertEqual('rejected_tracks' in self.tr,expected)
        self.assertEqual(self.tr['counts']['sky'],43 if expected else 50)
        self.assertEqual(len(self.tr['frames'][27]['team']),2 if expected else 3)

    def test_return(self):
        self.check_result(True)
        self.assertEqual(self.tr['rejected_tracks'][0]['readings'][0],(26,[6,120,76,2,.92]))

    def test_real_run(self):
        for i in range(26,33):self.tr['frames'][i]['team'][-1][1:3]=[32,64]
        self.check_result()

    def test_cut(self):
        self.cuts=[29]
        self.check_result()

    def test_nonlive(self):
        self.live[23]=False
        self.check_result()

    def test_restart(self):
        for p in self.tr['frames'][38]['team'][:2]:p[3]=3
        self.check_result()

    def test_colour_contradiction(self):
        for r in self.rows:r[-1,6]=8
        self.check_result()

    def test_shift(self):
        self.rows=self.rows[18:]+self.rows[:18]
        self.check_result()

    def test_ambiguous(self):
        self.rows=[np.vstack([r,r[-1]]) for r in self.rows]
        self.check_result()

    def excursion(self,change=None):
        from .track_outliers import excursions
        for i in range(21,39):
            team=self.tr['frames'][i]['team']
            team[:]=team[:2]
            if i==25:team.append([6,17,45,1,.91])
            if i>=30:team.append([6,17,64,1,.95])
        if change:change()
        result=excursions(self.tr,self.live,self.cuts,self.rows,self.rows,{6:'sky'})
        self.assertEqual(self.tr['counts']['sky'],50-len(result))
        return result

    def test_isolated_excursion(self):
        item,=self.excursion()
        self.assertEqual(item['readings'],[(25,[6,17,45,1,.91])])
        self.assertEqual(len(self.tr['frames'][25]['team']),2)

    def test_excursion_existing_cut(self):
        self.cuts=[24]
        self.assertFalse(self.excursion())

    def test_excursion_rival_cluster(self):
        self.rows[50]=np.vstack([self.rows[50],[17,45,250,0,0,0,6,235,0,0,0,0,0]])
        self.assertFalse(self.excursion())

    def test_excursion_occupied(self):
        def occupy():self.tr['frames'][24]['team'].append([7,17,64,3,.95])
        self.assertFalse(self.excursion(occupy))

    def test_excursion_shift(self):
        self.rows=self.rows[18:]+self.rows[:18]
        self.assertFalse(self.excursion())

    def test_excursion_reachable(self):
        def reach():self.tr['frames'][25]['team'][-1][2]=57
        self.assertFalse(self.excursion(reach))

