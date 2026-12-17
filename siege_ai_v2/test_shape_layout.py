from unittest import TestCase
from unittest.mock import patch
import numpy as np
from .solo_radar import Capture,red_votes
from .test_solo_radar import frame
from .lineup_report import radar_only_inputs


class Layout(TestCase):
    def setUp(self):
        self.clear=frame(0)
        self.dim=self.clear.copy()
        self.dim[:,3]=np.minimum(self.dim[:,3],190)

    def simulate(self,primary,second):
        reader=Capture(detect_layout=True)
        a,b=object(),object()
        reader.model=a
        reader.alternate=b
        def fake(model,batch,pulse):
            if model is b and isinstance(second,Exception):raise second
            return [primary if model is a else second]*len(batch)
        with patch('siege_ai_v2.pair_shapes.infer',side_effect=fake):
            for _ in range(385):reader.append(np.array([1]))
            rows=reader.finish(385)
        self.assertEqual(len(rows),385)
        self.assertTrue(all(row is rows[0] for row in rows))
        return reader,rows[0]

    def test_strong_primary_wins(self):
        reader,first=self.simulate(self.clear,self.clear)
        self.assertEqual(reader.layout,'triangles')
        self.assertIs(first,self.clear)

    def test_disc_replaces_early_batches(self):
        reader,first=self.simulate(self.dim,self.clear)
        self.assertEqual(reader.layout,'discs')
        self.assertIs(first,self.clear)
        self.assertFalse(reader.extensions)

    def test_colour_contrast(self):
        self.clear[:,10:13]=120
        self.assertEqual(red_votes([self.clear]),0)

    def test_secondary_failure_or_pause(self):
        reader,first=self.simulate(self.dim,OSError())
        self.assertIs(first,self.dim)
        self.assertEqual(reader.layout_error,'OSError')
        with self.assertRaises(InterruptedError):self.simulate(self.dim,InterruptedError())

    def test_only_eligible_anonymous_source(self):
        card=dict(side=0,slots=[dict(uid=i,exact_reads=2) for i in range(1,12)])
        coverage=dict(clock_complete=True,last_score='0-2')
        symbols=dict(anonymous_shapes=[self.clear],shape_layout='discs')
        def check():return radar_only_inputs(symbols,card,coverage,'0-2',6)
        result=check()
        self.assertTrue(result['standalone'])
        self.assertEqual(result['shape_layout'],'discs')
        self.assertNotIn('selected_inputs',result)
        coverage['last_score']='0-0'
        self.assertIsNone(check())
        coverage['last_score']='0-2'
        card['slots'].pop()
        self.assertIsNone(check())
