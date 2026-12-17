from unittest import TestCase
from unittest.mock import patch
import numpy as np
from .interleaved_radar import Interleaved,refine
from .replay_gaps import audit


class InterleavedTests(TestCase):
    def test_batch_edges(self):
        for count in (1,2,47,48,49,50,96,97,98,99,145):
            reader=Interleaved()
            reader.model=object()
            def fake(_,images,guard):
                return [(int(a[0]),int(b[0]),int(c[0])) for a,b,c in zip([images[0]]+images,images,images[1:]+[images[-1]])]
            with patch('siege_ai_v2.pair_shapes.infer',side_effect=fake):
                for i in range(count):reader.append(np.array([2*i]),np.array([2*i+1]))
                got=reader.finish(count)
            self.assertEqual(got,[(max(0,i-1),i,min(i+1,2*count-1)) for i in range(2*count)])

    def test_optional_failure_and_cancel(self):
        for exc in (RuntimeError(),InterruptedError()):
            r=Interleaved()
            r.model=object()
            r.append(np.array([1]),np.array([2]))
            with patch('siege_ai_v2.pair_shapes.infer',side_effect=exc):
                if isinstance(exc,InterruptedError):
                    with self.assertRaises(InterruptedError):r.finish(1)
                else:
                    self.assertIsNone(r.finish(1))
                    self.assertFalse(r.tail)

    def test_gap_categories_and_cut(self):
        tr=dict(frames=[dict(team=[[6,50,60,1,.95]]),dict(team=[]),dict(team=[]),dict(team=[[6,52,60,2,.81]])],fps=6)
        layer=dict(boundaries=[],analysis_eligible=False,fills={})
        rows=[np.empty((0,13),np.uint8) for _ in range(8)]
        def status(blocked=set()):return audit(tr,layer,[True]*4,blocked,rows)
        self.assertEqual(status()[0]['reason'],'absent')
        rows[3]=np.array([[51,60,220,10,5,0,6,220,0,0,0,0,0]])
        self.assertEqual(status()[0]['reason'],'partial')
        rows[3]=np.vstack([rows[3],rows[3]])
        rows[3][1,0]=53
        self.assertEqual(status()[0]['reason'],'multiple')
        tr['frames'][-1]['team'][0][1]=100
        self.assertEqual(status()[0]['reason'],'jump')
        self.assertEqual(status({(1,6)})[0]['reason'],'disputed')
        layer['boundaries']=[2]
        self.assertFalse(status())
        with self.assertRaises(ValueError):refine(tr,layer,rows,rows[:-1],[True]*4,set())

    def test_observed_only_and_normalized_time(self):
        with self.assertRaises(ValueError):audit(dict(frames=[]),{},[],set(),[])

