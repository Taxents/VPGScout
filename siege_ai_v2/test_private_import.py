import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from . import private_import as private
from .baseline import ROOT,digest


class PrivateTests(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'runs'
        self.archive='https://www.twitch.tv/videos/2954983023?t=1h34m54s'
        self.source=str(ROOT/'ACG-DP video clips/03-winning-goal-test.mp4')

    def test_strict_archive_normalization(self):
        self.assertEqual(private.twitch_source(self.archive)['start'],5694)
        one=private.identify(self.archive+'&tracking=unused')
        two=private.identify('https://twitch.tv/videos/2954983023?t=5694s')
        self.assertEqual(one,two)
        self.assertNotIn('tracking',str(one))
        for bad in ('https://example.com/videos/123','https://twitch.tv/videos/1?t=no',
                    'https://twitch.tv/videos/1?t=1&t=2','https://www.twitch.tv/videos/22/extra'):
            with self.assertRaises(ValueError):private.identify(bad)

    def test_real_private_source_survives_pause_and_reopen(self):
        self.assertTrue(Path(self.source).is_file())
        before=digest(Path(self.source))
        with patch.object(private,'is_fc27_running',return_value=True),patch.object(private,'analyze') as analyze:
            rid,status=private.ingest(self.root,self.source,'Trial A','Trial B','../auto_1658021')
            self.assertEqual(status,'saved')
            self.assertTrue(rid.startswith('private_'))
            self.assertEqual(private.ingest(self.root,self.source,'Trial A','Trial B'),(rid,'saved'))
            analyze.assert_not_called()
        self.assertFalse((self.root/rid).exists())
        self.assertEqual(len(list(self.root.glob('.private/*/source.json'))),1)
        self.assertEqual(before,digest(Path(self.source)))

    def test_conflicting_labels_and_same_half(self):
        with self.assertRaises(ValueError):private.identify(self.source+'|'+self.source)
        private.ingest(self.root,self.archive,'Alpha','Beta',register=True)
        with self.assertRaises(ValueError):private.ingest(self.root,self.archive,'Beta','Alpha',register=True)

    @patch.object(private,'is_fc27_running',return_value=False)
    def test_publication_and_recovery(self,_):
        def simulate(folder,manifest,stage):
            out=stage/manifest['run_id']
            out.mkdir()
            (out/'match_analysis.json').write_text('{}')
            (out/'private-source.json').write_text(json.dumps(dict(key=manifest['key'])))
        def ingest():return private.ingest(self.root,self.archive,'Alpha','Beta')
        with patch.object(private,'analyze',side_effect=InterruptedError):
            rid,state=ingest()
            self.assertEqual(state,'saved')
        self.assertFalse((self.root/rid).exists())
        with patch.object(private,'analyze',side_effect=simulate) as engine:
            self.assertEqual(ingest(),(rid,'ready'))
            self.assertEqual(ingest(),(rid,'ready'))
            engine.assert_called_once()
        self.assertFalse(list(self.root.glob('**/vpg_intelligence.sqlite')))

    def test_two_period_decode_preserves_order_and_boundary(self):
        import numpy as np
        class Capture:
            def __init__(self,color):
                self.color=color
                self.count=0
            def grab(self):
                self.count+=1
                return self.count<=30
            def retrieve(self):
                return True,np.full((24,32,3),self.color,dtype=np.uint8)
            def release(self):pass
        parts=[dict(kind='local',path=str(i),fps=30,frames=30,sha256='verified') for i in [1,2]]
        with patch.object(private,'progress'), patch.object(private,'digest',return_value='verified'), patch(
                'cv2.VideoCapture',side_effect=[Capture(30),Capture(220)]):
            stream=private.decode(parts)
            frames=stream['frames']
            try:
                self.assertEqual(len(frames),12)
                self.assertEqual(stream['period_starts'],[6])
                self.assertLess(frames[5].mean(),35)
                self.assertGreater(frames[6].mean(),215)
            finally:frames.close()

    def test_duplicate_worker_exclusion(self):
        import sqlite3
        folder=private.prepare(self.root,'abc')
        with private.locked(folder),self.assertRaises(sqlite3.OperationalError):
            with private.locked(folder):
                self.fail('Simultaneous writes allowed')


    def test_interrupted_detection_chunks(self):
        from .camera_resume import Chunks,detect
        from .stage2_detectors import DetectedBox
        from types import SimpleNamespace
        import sqlite3
        from contextlib import closing
        class Frames(list):
            hashes=[str(i).encode() for i in range(247)]
        frames=Frames(range(247))
        mask=[i%5!=0 for i in frames]
        folder=private.prepare(self.root,'abc')
        owner=private.PrivateChunks(folder,'abc')
        with self.assertRaises(ValueError):private.PrivateChunks(folder,'other')
        def cache():
            return Chunks(owner.db,owner,frames,mask,b'private',None)
        seen=[]
        def infer(batch):
            seen.extend(batch)
            return [([DetectedBox(1.,2.,3.,4.,.95,'player',(i,4.))],[]) for i in batch]
        engine=SimpleNamespace(detector=SimpleNamespace(device='cpu'),detect=infer)
        def run(c,cb=lambda i:None):
            return detect(frames,mask,4,engine,None,0,cb,c)
        def pause(i):
            if i>=120:raise InterruptedError
        with self.assertRaises(InterruptedError):run(cache(),pause)
        seen.clear()
        second=cache()
        resumed=run(second)
        self.assertEqual(second.metrics['restored'],120)
        self.assertTrue(min(seen)>=120)
        self.assertEqual(resumed,run(None))
        with closing(sqlite3.connect(owner.db)) as db,db:
            db.execute("UPDATE vod_camera_chunks SET payload=x'11' WHERE first_frame=120")
        third=cache()
        self.assertEqual(resumed,run(third))
        self.assertEqual(third.metrics['restored'],127)
        frames.hashes[125]=b'changed'
        self.assertIsNone(cache().restore(120,120))
        self.assertIsNotNone(cache().restore(240,7))

