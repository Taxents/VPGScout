from unittest import TestCase
from copy import deepcopy
from .test_solo_radar import frame
from .solo_radar import build
from .contrast_paths import recover


class Contrast(TestCase):
    def setUp(self):
        self.rows=[frame(i) for i in range(60)]
        for row in self.rows:
            row[:,0]-=row[0,0]-25
            row[:10,6:8]=[6,220]
        for row in self.rows[19:34]:row[10:,10:13]=[100,100,114]
        self.live=[True]*60

    def test_continuous_signal_and_separate_display(self):
        out=build(self.rows,self.live,[])
        self.assertEqual(len(out['contrast']),20)
        self.assertEqual(out['frames'][22],[[],[]])
        self.assertFalse(out['analysis_eligible'])
        before=deepcopy(out['frames'])
        self.assertEqual(recover(self.rows,before,self.live,[]),out['contrast'])
        self.assertEqual(out['frames'],before)
        self.assertTrue(all(p['end']==18 and p['start']==34 and len(p['points'])==15 for p in out['contrast']))

    def test_cut_no_signal_and_dead_play(self):
        self.assertFalse(build(self.rows,self.live,[25]).get('contrast'))
        self.live[22]=False
        self.assertFalse(build(self.rows,self.live,[]).get('contrast'))
        self.live[22]=True
        self.rows[24][10:,12]=100
        self.assertFalse(build(self.rows,self.live,[]).get('contrast'))

    def test_changed_colour_and_missing_peak(self):
        self.rows[26][0,6]=9
        self.rows[25][10,3]=0
        out=build(self.rows,self.live,[])
        self.assertEqual(len(out['contrast']),18)
        self.assertTrue(all(p['points'][0][0]!=25 for p in out['contrast']))

    def test_mismatch_and_absent_return(self):
        with self.assertRaises(ValueError):recover(self.rows,[],self.live,[])
        out=build(self.rows,self.live,[])
        for fr in out['frames'][34:]:fr[:]=[[],[]]
        self.assertFalse(recover(self.rows,out['frames'],self.live,[]))

