from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import numpy as np
from .preview_frames import frames_for_review


class Preview(TestCase):
    def setUp(self):
        self.world=[SimpleNamespace(is_live=i%2==0) for i in range(5)]
        self.rows=[np.zeros((72,128,3),dtype=np.uint8) for _ in self.world]

    def test_retention_and_pause_timeline(self):
        updates=[]
        with patch('siege_ai_v2.preview_frames.cv2.imwrite',return_value=True) as out:
            result=list(frames_for_review(self.rows,self.world,Path('frames'),updates.append))
            self.assertEqual(len(result),5)
            self.assertEqual(out.call_count,5)
            self.assertEqual(result[3][3],('f_0003.jpg',128,72))
            self.assertEqual(updates,[0])
            self.assertEqual(out.call_args.args[1].shape,(360,640,3))

    def test_no_export_skips_dead_frames(self):
        with patch('siege_ai_v2.preview_frames.cv2.imwrite') as out:
            result=list(frames_for_review(self.rows,self.world,None,lambda i:None))
            self.assertEqual([x[0] for x in result],[0,2,4])
            out.assert_not_called()

    def test_abort_if_unwritable_or_misaligned(self):
        with patch('siege_ai_v2.preview_frames.cv2.imwrite',return_value=False):
            with self.assertRaises(OSError):
                list(frames_for_review(self.rows,self.world,Path('frames'),lambda i:None))
        with self.assertRaises(ValueError):
            list(frames_for_review(self.rows[:-1],self.world,None,lambda i:None))

