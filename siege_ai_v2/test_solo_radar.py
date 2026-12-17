from unittest import TestCase
from unittest.mock import patch
import numpy as np
from .solo_radar import build,Capture,select


def frame(i):
    row=np.zeros((20,13),np.uint8)
    for k in range(20):
        row[k,:2]=[25+k%10*15+i%3,35+50*(k//10)]
        row[k,2+k//10]=240
    row[10:,12]=210
    return row


class SoloReview(TestCase):
    def setUp(self):
        self.rows=[frame(i) for i in range(60)]
        self.live=[True]*60

    def test_strong_paths_and_motion(self):
        self.rows[19]=np.delete(self.rows[19],1,0)
        out=build(self.rows,self.live,[])
        self.assertFalse(out['analysis_eligible'])
        self.assertEqual(len(out['frames'][19][0]),10)
        self.assertEqual(out['stats'][0]['interpolated'],1)
        self.assertEqual(out['stats'][1]['interpolated'],0)

    def test_cuts_and_dead_play(self):
        self.live[8]=False
        self.rows[19]=np.delete(self.rows[19],1,0)
        out=build(self.rows,self.live,[19])
        self.assertEqual(out['frames'][8],[[],[]])
        self.assertEqual(out['stats'][0]['interpolated'],0)
        self.assertNotEqual(out['frames'][18][0][0][2],out['frames'][19][0][0][2])
        with self.assertRaises(ValueError):build(self.rows,self.live[:-1],[])

    def test_unsupported_palette(self):
        for row in self.rows:row[:,12]=0
        self.assertIsNone(build(self.rows,self.live,[]))

    def test_batch_boundary_and_last_frame(self):
        from . import pair_shapes
        for n in (1,95,96,97,192,193):
            reader=Capture()
            reader.model=object()
            def fake(model,batch,pulse):
                return [int(x[0]) for x in batch]
            with patch.object(pair_shapes,'infer',side_effect=fake):
                for i in range(n):reader.append(np.array([i]))
                self.assertEqual(reader.finish(n),list(range(n)))

    def test_cancel_does_not_consume_failure(self):
        reader=Capture()
        reader.model=object()
        with patch('siege_ai_v2.pair_shapes.infer',side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                for i in range(98):reader.append(np.array([i]))

