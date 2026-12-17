from unittest import TestCase
from unittest.mock import patch
import numpy as np
from .seven_radar import Window
from .solo_radar import Capture
from .test_solo_radar import frame


class Seven(TestCase):
    def test_exact_context_through_batch_edges(self):
        for n in (1,2,3,4,95,96,97,98,99,100,191,192,193,194,195,196):
            reader=Capture(extensions=True)
            reader.model=object()
            def fake(_,images):
                return [np.array([[v[0][0],v[6][0],240],[0,0,110]])
                        for v in zip(*(images[i:] for i in range(7)))]
            with patch('siege_ai_v2.pair_shapes.infer',side_effect=lambda _,b,g:[frame(0)]*len(b)), \
                 patch('siege_ai_v2.seven_radar.load_model',return_value=object()), \
                 patch('siege_ai_v2.seven_radar.infer',side_effect=fake):
                for i in range(n):reader.append(np.array([i]))
                self.assertEqual(len(reader.finish(n)),n)
                self.assertEqual(len(reader.extra),n)
                for i,row in enumerate(reader.extra):
                    self.assertEqual(row.tolist(),[[max(i-3,0),min(i+3,n-1),240]])

    def test_no_radar_does_not_load_model(self):
        reader=Window()
        with patch('siege_ai_v2.seven_radar.load_model',side_effect=AssertionError):
            a=reader.push([0]*96,[False]*96,False)
            self.assertEqual(len(reader.tail),6)
            b=reader.push([0],[False],True)
            self.assertEqual(len(a+b),97)
            self.assertTrue(all(not len(v) for v in a+b))
            self.assertFalse(reader.tail)

    def test_mismatched_results_rejected(self):
        reader=Window()
        reader.net=object()
        with self.assertRaises(ValueError):reader.push([0],[],False)
        with patch('siege_ai_v2.seven_radar.infer',return_value=[]):
            with self.assertRaises(ValueError):reader.push([0],[True],True)

