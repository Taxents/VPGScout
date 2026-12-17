import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from .hud_continuity import fades
from .red_layout import apply,attach,clean,needs_probe


def markers(t):
    row=np.zeros((16,13),np.uint8)
    row[:,0]=np.arange(16)*9+t
    row[:,1]=45
    row[:8,2]=230
    row[8:,3]=230
    row[8:,12]=31
    return row


class Fades(unittest.TestCase):
    def setUp(self):
        self.live=[True]*9+[False]*3+[True]*9
        self.rows=[markers(i//2) for i in range(42)]

    def test_motion_both_sides(self):
        self.assertEqual(fades(self.live,set(),self.rows,6),[(9,12)])
        self.assertFalse(self.live[9])
        for i in range(42):self.rows[i][:8,0]=self.rows[0][:8,0]
        self.assertFalse(fades(self.live,set(),self.rows,6))

    def test_edges_cuts_and_timing(self):
        for hard in ({9},{12},{7}):
            self.assertFalse(fades(self.live,hard,self.rows,6))
        self.assertFalse(fades(self.live,set(),self.rows[:-1],6))
        self.assertFalse(fades(self.live,set(),self.rows,12))
        self.assertFalse(fades(self.live[:17],set(),self.rows[:34],6))
        self.assertFalse(fades([True]*9+[False]*25+[True]*9,set(),[markers(i//2) for i in range(86)],6))

    def test_hud_loss_or_teleport(self):
        self.rows[21][8:,0]+=30
        self.assertFalse(fades(self.live,set(),self.rows,6))
        self.rows[21]=markers(10)[:8]
        self.assertFalse(fades(self.live,set(),self.rows,6))


class Layout(unittest.TestCase):
    def test_primary_white(self):
        scanner=SimpleNamespace(opening=True,triangles=False,rows=[[[0,0,1,.9]]*8]*4)
        solo=SimpleNamespace(enabled=True,layout=None,probing=True)
        self.assertFalse(needs_probe(scanner,solo))
        solo.layout='discs'
        solo.finish=lambda n:[markers(0)]*n
        sym=dict(rows=scanner.rows*20)
        attach(sym,solo,80)
        self.assertNotIn('red_shapes',sym)
        sym=dict(rows=[[]]*54)
        attach(sym,solo,54)
        self.assertNotIn('red_shapes',sym)
        sym=dict(rows=[[]]*55)
        attach(sym,solo,55)
        self.assertEqual(sym['red_votes'],[0,55])

    def test_overlap_and_stripe(self):
        row=[[0,45,5,.88],[72,45,6,.99],[80,40,2,.75]]
        self.assertEqual([p[2] for p in clean([row],[markers(0)])[0]],[1]*8+[5,2])
        self.assertEqual(len(clean([row*3],[markers(0)])[0]),11)
        with self.assertRaises(ValueError):clean([row],[])

    @patch('siege_ai_v2.lineup_tracking.kickoff')
    def test_atomic_opening_and_cadence(self,kickoff):
        sym=dict(rows=[[[0,45,5,.88]]],red_shapes=[markers(0)],paired=[markers(0)]*2,interleaved=[markers(0)])
        kickoff.return_value=5
        self.assertFalse(apply(sym))
        self.assertEqual(len(sym['paired'][0]),16)
        sym['interleaved']*=2
        kickoff.side_effect=[5,6]
        self.assertFalse(apply(sym))
        self.assertNotIn('red_applied',sym)
        kickoff.side_effect=None
        self.assertTrue(apply(sym))
        for key in ('paired','interleaved'):
            self.assertEqual([len(r) for r in sym[key]],[8,16])
            self.assertEqual(sum(sym[key][1][:,3]>=180),8)
        self.assertFalse(apply(sym))


class Scoreboard(unittest.TestCase):
    def test_compressed_fullwidth_digit(self):
        from .coverage import score_digits,score_changes
        board=(np.full((120,256,3),255,np.uint8),94,68)
        def read(value,confidence=.36):
            ocr=SimpleNamespace(text_recognizer=lambda crops:([(value,confidence),('0',.87)],None))
            return score_digits(board,ocr)
        self.assertEqual(read('４'),(4,0))
        self.assertIsNone(read('４',.19))
        for value in ('④','⁴','Ⅳ','４０','', 'O'):
            self.assertIsNone(read(value))
        scores=[read(v) for v in '333４4４555']
        self.assertEqual(score_changes([(i*3,s) for i,s in enumerate(scores)])[1],'5-0')

