from pathlib import Path
import os
import unittest
from unittest.mock import patch

import numpy as np
import torch

from siege_engine.vision.decoder import Frame,Source
from siege_engine.vision.extractor import Extractor,batches
from siege_engine.vision.overlap import FrameRing,SlabTransfer,prefetch


class RingTests(unittest.TestCase):
    def test_direct_transfer_reserves_once_and_preserves_pending_clock_votes(self):
        src=Source(Path("."),0,16,10,1,90000,0,180000,30000,1001,"h264")
        x=SlabTransfer()
        slab=torch.full((31,10,16,3),255,dtype=torch.uint8)
        x.begin(slab,-8)
        stamps=[0,3000,6000,9000,9000,10498,18000,15000,7*3000,22*3000,23*3000]
        tensors=[torch.full_like(slab[0],k) for k in range(len(stamps))]
        results=x.pack(src,0,30,stamps,tensors)
        for t in tensors:
            t.fill_(123)
        # A reordered sample, duplicate, near-half exposure and future
        # halo vote must not overwrite data reserved by a prior candidate.
        self.assertEqual([int(t[0,0,0]) for t in results],list(range(len(stamps))))
        self.assertEqual(x.staged,7)
        self.assertEqual(x.copied,4)
        self.assertEqual(results[3].data_ptr(),slab[11].data_ptr())
        self.assertNotEqual(results[4].data_ptr(),slab[11].data_ptr())
        self.assertTrue((slab[12:14]==255).all())
        x.begin(slab,7)
        x.consumed(24)
        before=slab.clone()
        x.pack(src,0,30,[22*3000,24*3000],tensors[:2])
        self.assertTrue(torch.equal(before,slab))
        with self.assertRaises(ValueError):
            x.pack(src,0,30,[25*3000],[tensors[0].float()])
        with self.assertRaises(ValueError):
            Extractor(backend="cpu",decode="av",recycle_frames=True,direct_slab=True)

    def test_slab_placement_cannot_change_a_presentation_decision(self):
        from siege_engine.vision.decoder import grid_tick
        src=Source(Path("."),0,7,5,1,1000,113,10000,30000,1001,"h264")
        groups=[[113+i*33+d for i,d in enumerate((0,1,-1,2,-2,0,1,0,0,1,1,0))],
                [510,512,528,545,551,597,616,665,696,702,731,760]]
        x=SlabTransfer()
        slab=torch.zeros((40,5,7,3),dtype=torch.uint8)
        x.begin(slab,-8)
        for stamps in groups:
            images=x.pack(src,src.first,30,stamps,[slab[0].clone() for _ in stamps])
            for pts,frame in zip(stamps,images,strict=True):
                if frame.untyped_storage().data_ptr()!=slab.untyped_storage().data_ptr():
                    continue
                chosen=src.tick(pts,30,src.first)
                for previous in range(chosen-3,chosen+2):
                    self.assertEqual(grid_tick(src,pts,30,src.first,previous),chosen)
                self.assertEqual(frame.data_ptr(),slab[chosen+8].data_ptr())

    def test_retirement_precedes_overwrite(self):
        ring=FrameRing(3)
        first=ring.take(0,3,16,16,"cpu")
        first.fill_(3)
        second=ring.take(3,3,16,16,"cpu")
        self.assertTrue((second[:16]==3).all())
        second.fill_(4)
        with self.assertRaises(RuntimeError):
            ring.take(6,1,16,16,"cpu")
        with self.assertRaises(RuntimeError):
            ring.retire(6,None)
        ring.retire(0,None)
        last=ring.take(6,1,16,16,"cpu")
        self.assertEqual(last.data_ptr(),first.data_ptr())
        self.assertTrue((last[:16]==4).all())
        with self.assertRaises(ValueError):
            ring.take(8,3,16,16,"cpu")
        with self.assertRaises(ValueError):
            Extractor(backend="cpu",recycle_frames=True,align_hud=True)

    def test_exact_presentation_samples_with_missing_and_buffered_frames(self):
        src=Source(Path("."),0,960,540,1,90000,0,180000,30,1,"h264")
        def frames(*args,**kwargs):
            for i in range(55):
                if i not in (0,1,5,7,10,17,18,19,28,30,31,37,47,51,53,54):
                    image=torch.tensor([i,i+40,i*3],dtype=torch.uint8).expand(540,960,3)
                    yield Frame(i,i*3000,image)
        def run(batch,ring):
            return batches(src,11,"av","cpu",0,src.end,batch,lambda:None,ring=ring)
        with patch("siege_engine.vision.decoder.frames",side_effect=frames):
            for batch in (1,3,5,9):
                ring=FrameRing(batch)
                with prefetch(run(batch,ring),None,lambda:None,ring=ring) as rows:
                    for current,expected in zip(rows,run(batch,None),strict=True):
                        self.assertEqual(current[:2],expected[:2])
                        np.testing.assert_array_equal(current[3],expected[3])
                        self.assertTrue(torch.equal(current[2],expected[2]))
                self.assertEqual(ring.in_use,[None,None])

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA")
    def test_delayed_consumer_and_forced_early_exit(self):
        from siege_engine.vision.extractor import pulse
        pulse()
        stream=torch.cuda.Stream()
        ring=FrameRing(2)
        def decode():
            for i in range(200):
                frame=ring.take(2*i,2,64,100,"cuda")
                frame.fill_(i)
                yield 2*i,2,frame,None
        values=[]
        with torch.inference_mode(), torch.cuda.stream(torch.cuda.Stream()):
            with prefetch(decode(),stream,pulse,ring=ring) as rows:
                for i,(_,_,frame,_) in enumerate(rows):
                    values.append(frame.clone())
                    if i==60:
                        break
            for i,t in enumerate(values):
                self.assertTrue((t==i).all())


if __name__=="__main__":
    unittest.main()
