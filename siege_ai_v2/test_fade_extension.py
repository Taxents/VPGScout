import unittest
from unittest.mock import patch
import numpy as np
from .solo_radar import Capture,build
from .test_solo_radar import frame


class Extension(unittest.TestCase):
    def setUp(self):
        self.rows=[frame(0) for _ in range(60)]
        for row in self.rows[19:]:row[0,2]=0
        self.extra=[np.array([[25,35,230]],np.uint8) for _ in self.rows]
        self.live=[True]*60

    def result(self,cuts=()):
        return build(self.rows,self.live,cuts,extra=self.extra)

    def test_only_extend_from_observed_anchors(self):
        base=build(self.rows,self.live,[])
        out=self.result()
        self.assertEqual(out['stats'][0]['extended'],9)
        self.assertEqual(out['ball'],base['ball'])
        for t,(a,b) in enumerate(zip(base['frames'],out['frames'])):
            self.assertEqual(a[1],b[1])
            self.assertEqual(a[0],b[0][:len(a[0])])
            for x,y,key,q in b[0][len(a[0]):]:
                self.assertEqual((x,y,key,q),(25,35,0,0))
                self.assertTrue(19<=t<=27)

    def test_no_crossing_dead_samples_or_cuts(self):
        self.assertEqual(self.result([19])['stats'][0]['extended'],0)
        self.live[22]=False
        self.assertEqual(self.result()['stats'][0]['extended'],3)
        self.assertEqual(self.result()['frames'][22],[[],[]])

    def test_no_unsupported_or_colliding_path(self):
        self.extra=[np.array([[30,35,250]]) for _ in self.rows]
        self.assertEqual(self.result()['stats'][0]['extended'],0)
        self.extra=[np.array([[25,35,250]]) for _ in self.rows]
        for row in self.rows:row[10,:2]=[25,36]
        self.assertEqual(self.result()['stats'][0]['extended'],0)
        with self.assertRaises(ValueError):build(self.rows,self.live,[],extra=self.extra[:-1])

    def test_optional_reader_failure_preserves_primary(self):
        for error in (RuntimeError(),OSError(),ValueError()):
            reader=Capture(extensions=True)
            reader.model=object()
            with patch('siege_ai_v2.pair_shapes.infer',side_effect=lambda _,batch,guard:[frame(0)]*len(batch)),patch.object(reader,'extend_batch',side_effect=error):
                for i in range(98):reader.append(np.array([i]))
                self.assertEqual(len(reader.finish(98)),98)
            self.assertEqual(reader.extra,[])
            self.assertEqual(reader.aux_error,type(error).__name__)

    def test_auxiliary_interruption_propagates(self):
        reader=Capture(extensions=True)
        reader.model=object()
        with patch('siege_ai_v2.pair_shapes.infer',return_value=[frame(0)]*98),patch.object(reader,'extend_batch',side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                for i in range(97):reader.append(np.array([i]))
