"""Regression tests for the CUDA worker and separate review-only tag evidence."""
import json
import unittest
from unittest.mock import Mock,patch

import numpy as np
import torch

from .baseline import LAB
from .batching import CameraInference,camera_batches
from .stage1_calibration import turf_pixels,pitch_line_pixels
from .stage2_detectors import ball_pixels
from .tag_evidence import vote,windows
from .tag_gallery import group_labels
from .tag_index import build_index,load_index
from .gpu_bench import compare
from .pilot_compare import reviewed_changes,playback


def old_masks(hsv,hat,turf,prev,nxt):
    h,s,v = hsv[:,:,0],hsv[:,:,1],hsv[:,:,2]
    grass = (h>=25)&(h<=72)&(s>=48)&(v>=38)
    lines = (hat>26)&(s<68)&(v>140)&(turf>0)
    bright = ((v>165)&(s<95)) | ((h>=20)&(h<=42)&(s>120)&(v>170))
    return tuple(m.astype(np.uint8)*255 for m in (grass,lines,bright&(prev>16)&(nxt>16)))


def new_masks(hsv,hat,turf,prev,nxt):
    return turf_pixels(hsv),pitch_line_pixels(hsv,hat,turf),ball_pixels(hsv,prev,nxt)


class BatchTests(unittest.TestCase):
    def test_mask_equivalence(self):
        rng=np.random.default_rng(42)
        args=[rng.integers(0,256,shape,dtype=np.uint8) for shape in [(720,1280,3)]+[(720,1280)]*4]
        for a,b in zip(old_masks(*args),new_masks(*args)):
            np.testing.assert_array_equal(a,b)

    def test_prefetch(self):
        mask = [i%3!=0 and i<8 for i in range(13)]
        def batches(prefetch):
            return list(camera_batches(list(range(13)),mask,4,prefetch))
        self.assertEqual(batches(True),batches(False))
        self.assertEqual([x for _,b in batches(True) for x in b],[1,2,4,5,7])
        self.assertEqual(list(camera_batches([],[],8,True)),[])
        with self.assertRaises(ValueError):
            list(camera_batches([1],[],8,True))

    def test_prefetch_exception(self):
        class Broken(list):
            def __getitem__(self,i):
                if i==3:raise IOError('corrupt frame')
                return super().__getitem__(i)
        with self.assertRaises(IOError):
            list(camera_batches(Broken(range(6)),[True]*6,2,True))

    @patch('torch.cuda.empty_cache')
    def test_memory_backoff(self,clear):
        model=Mock(device='cuda')
        model.detect_batch.side_effect=lambda b: b if len(b)<=2 else self.oom()
        runner=CameraInference(model,4)
        self.assertEqual(runner.detect([1,2,3,4]),[1,2,3,4])
        self.assertEqual(runner.detect([5,6,7]),[5,6,7])
        self.assertEqual((runner.limit,runner.retries),(2,1))
        clear.assert_called_once()

    @staticmethod
    def oom():
        raise torch.cuda.OutOfMemoryError('test')

    @patch('torch.cuda.empty_cache')
    def test_oom_bounded(self,clear):
        model=Mock(device='cuda')
        model.detect_batch.side_effect=torch.cuda.OutOfMemoryError('test')
        with self.assertRaises(torch.cuda.OutOfMemoryError):
            CameraInference(model,4).detect([1,2,3,4])
        self.assertEqual(model.detect_batch.call_count,2)

    def test_alignment(self):
        model=Mock(device='cuda')
        model.detect_batch.return_value=[]
        with self.assertRaises(ValueError):
            CameraInference(model,4).detect([1])
        with self.assertRaises(ValueError):
            compare([], [([],[])])
        box=Mock(x1=0,x2=4,y1=0,y2=4)
        self.assertEqual(compare([([box,box],[])],[([box],[])])['players']['matched'],1)


class TagTests(unittest.TestCase):
    def test_paired_review(self):
        labels=dict(offsets=[0,480],events=[
            dict(id=str(i),period=2,s=t,after=0,state='regain') for i,t in enumerate([1.,1.5,8.,12.])])
        report=reviewed_changes(labels,[dict(timestamp_s=t,team=side) for t,side in
            [(481.2,'HOME'),(488.,'AWAY'),(493.1,'HOME')]])
        self.assertEqual(report['matched'],1)
        self.assertEqual(report['reviewed'],4)
        self.assertIsNone(playback(dict(fixture=dict(match_id=1))))

    @unittest.skipUnless((LAB/'gpu-match/match_analysis.json').exists(),'local development fixture')
    def test_full_match_diagnostic(self):
        data=json.loads((LAB/'review.json').read_text(encoding='utf8'))
        frames=playback(data)['frames']
        self.assertEqual(len(frames),5838)
        self.assertIsNone(frames[108][2])
        self.assertEqual(playback(dict(data,offsets=[0,400])),None)

    def test_ambiguous_names(self):
        team=[dict(uid=i,side=i,name=n) for i,n in enumerate(['Football','Football1'])]
        self.assertIsNone(vote('Football',1.,0,team))
        team[1]['name']='Keeper'
        self.assertIsNone(vote('Football',1.,1,team))
        self.assertIsNone(vote('Football',.35,0,team))
        self.assertEqual(vote('Football',.9,0,team)['uid'],0)

    def test_tag_continuity(self):
        group=[dict(period=1,segment=1,side=0,s=i/6,x=1,y=4,uid=123) for i in range(3)]
        self.assertEqual(len(list(windows(group))),1)
        for k,v in dict(period=2,side=1,uid=456,x=500,segment=2,s=2).items():
            self.assertEqual(list(windows([*group[:2],dict(group[2],**{k:v})])),[])

    def test_same_tag_opposing_kit(self):
        im = np.zeros((44,120,3),np.uint8)
        im[8:32,12:44]=255
        groups=group_labels([im]*8,[dict(side=i%2) for i in range(8)])
        self.assertEqual({frozenset(g) for g in groups},{frozenset([0,2,4,6]),frozenset([1,3,5,7])})

    @unittest.skipUnless((LAB/'tag-groups.json').exists(),'local development fixture')
    def test_review_only(self):
        data=json.loads((LAB/'review.json').read_text(encoding='utf8'))
        rows=load_index(data['run'],data['players'])
        self.assertEqual(len(rows),16)
        self.assertEqual(sum(r['uid'] is not None for r in rows),7)
        self.assertNotIn('tagIndex',data)
        self.assertEqual(load_index('other',data['players']),[])
        groups=json.loads((LAB/'tag-groups.json').read_text())
        notes=json.loads((LAB/'tag-notes.json').read_text())
        notes['notes'][0]['uid']=700412
        with self.assertRaises(ValueError):
            build_index(groups,notes,data['players'])
        groups['groups'].reverse()
        with self.assertRaises(ValueError):
            build_index(groups,notes,data['players'])
