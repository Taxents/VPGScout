"""Synthetic calibration for the opt-in packed CUDA head-tile path."""
import os
import struct
import unittest
from concurrent.futures import Future
from unittest.mock import patch

import numpy as np
import torch

from siege_engine.vision.head_tiles import HeadTiles, unpack
from siege_engine.vision.name_reader import NameReader


def tile(kind,index,shape):
    image = np.arange(np.prod(shape),dtype=np.uint8).reshape(shape)
    size = 32 + ((image.size + 3) & ~3)
    head = struct.pack("<iiiifffi",kind,index,16,24,44.,62.,22.,size)
    return head + image.tobytes() + b"\0"*(size-32-image.size),image


def scene():
    rgb = torch.zeros((5,720,1280,3),dtype=torch.uint8)
    rgb[:,:,:,1] = 116
    players = torch.zeros((5,6,7))
    marks = torch.zeros_like(players)
    ticks = np.asarray([0,1,2,4,8])
    native = {}
    for i, t in enumerate(ticks):
        players[i,0,:4] = torch.tensor([.75*786, .75*394+30,30,.97])
        base = rgb[i,330:396,700:872]
        base[36:53,54:63] = 248
        base[39:50,68:72] = 240
        for x in range(78,116,6):
            base[40:48,x:x+4] = 235
        marks[i,1,:4] = torch.tensor([300.,225.,5.,.97])
        for x in range(65,105,6):
            rgb[i,283:288,315+x:315+x+4] = 237
        if t in (0,1,4,8):
            high = torch.zeros((1080,1920,3),dtype=torch.uint8)
            players[i,2,:4] = torch.tensor([250.,175.,25.,.95])
            for x in range(90,130,6):
                high[260:267,390+x:390+x+4] = 239
            native[int(t)] = high
        # The extra body and marker are duplicate proposals at the same spot.
        marks[i,3] = marks[i,1]
        players[i,4] = players[i,0]
    return rgb,players,ticks,marks,native


def reference(inputs):
    reader = NameReader({"MOON":5},set(),device="cpu")
    try:
        # Compare every original crop before recognition or deduplication.
        reader.flush = lambda: None
        reader.add(*inputs[:4],native_rgb=inputs[4])
        return list(reader.pending)
    finally:
        reader.close()


class PacketTests(unittest.TestCase):
    def test_out_of_order_records_and_corruption(self):
        a,b = tile(1,3,(27,171,3))
        c,d = tile(0,8,(66,172,3))
        data = unpack(a+c,9)
        self.assertEqual([(r[0],r[1]) for r in data],[(0,8),(1,3)])
        self.assertTrue(np.array_equal(data[0][-1],d))
        self.assertTrue(np.array_equal(data[1][-1],b))
        for bad in (a+a, a[:-1], c+bytes(32)):
            with self.assertRaises((ValueError,struct.error)):
                unpack(bad,9)
        with self.assertRaises(ValueError):
            unpack(c,8)

    def test_three_distinct_geometries_and_missing_native_ticks(self):
        inputs = scene()
        basic = reference((*inputs[:4],None))
        original = reference(inputs)
        self.assertEqual(len(basic),8)
        self.assertEqual(len(original),9)
        self.assertEqual({row[0] for row,_ in original},{0,4,8})
        self.assertEqual([row[3] for row,_ in original[:3]],["badge","caption","caption"])
        self.assertEqual([row[4] for row,_ in original[:3]],[0,5,0])
        self.assertFalse(reference((*inputs[:4],{})))

    def test_gpu_candidate_is_opt_in(self):
        with self.assertRaises(ValueError):
            NameReader({"MOON":5},set(),device="cpu",fast_heads=True)
        for kwargs in ({}, {"fast_heads":True,"status":True}, {"fast_heads":True,"recapture":True},
                       {"candidate":("weights","plan")}):
            with self.assertRaises(ValueError):
                NameReader({"MOON":5},set(),async_heads=True,**kwargs)
        for flags in ({},{"fast_heads":True,"async_heads":True},{"fast_heads":True,"status":True}):
            with self.assertRaises(ValueError):
                NameReader({"MOON":5},set(),stage_heads=True,**flags)

    def test_staged_reader_respects_each_complete_ocr_batch(self):
        with patch("siege_engine.vision.ocr_candidate.Candidate") as implementation:
            worker=NameReader({"MOON":5},set(),fast_heads=True,stage_heads=True,
                              candidate=("weights","plan"))
            self.addCleanup(worker.close)
            implementation.return_value.return_value=[]
        def stage(rgb,players,ticks,marks,native):
            worker.head_tiles.pending=int(ticks[0])
        def collect():
            t=worker.head_tiles.pending
            worker.head_tiles.pending=None
            return [((t,34,26,"badge",0),b"")]*17
        worker.head_tiles.stage=stage
        worker.head_tiles.collect=collect
        for tick in range(7):
            worker.add(None,None,[tick])
            with self.assertRaises(ValueError):
                worker.head_timings()
            if tick<6:
                worker.collect()
        self.assertEqual(worker.finish(),[])
        jobs=worker.candidate.call_args_list
        self.assertEqual([len(c.args[0]) for c in jobs],[51,51,17])
        self.assertEqual([p[0] for c in jobs for p in c.args[0]],[i for i in range(7) for _ in range(17)])
        self.assertTrue(worker.head_timings()["staged"])

    def private(self):
        with patch("siege_engine.vision.ocr_candidate.Candidate") as implementation:
            worker = NameReader({"MOON":5}, set(), fast_heads=True, async_heads=True,
                                candidate=("weights","plan"))
            self.addCleanup(worker.close)
            implementation.return_value.return_value = []
            return worker

    def test_bounded_ordered_transfer_preserves_ocr_batch_boundaries(self):
        worker = self.private()
        def result(_, rgb, players, ticks, marks, native):
            item = Future()
            item.set_result([((int(ticks[0]), 34, 26, "badge", 0), b"")]*17)
            return item
        worker.head_tiles.submit = result
        for tick in range(7):
            worker.add(None,None,[tick])
            self.assertLessEqual(len(worker.head_jobs),2)
        with self.assertRaises(ValueError):
            worker.head_timings()
        self.assertEqual(worker.finish(),[])
        jobs = worker.candidate.call_args_list
        self.assertEqual([len(c.args[0]) for c in jobs],[51,51,17])
        self.assertEqual([p[0] for c in jobs for p in c.args[0]],
                         [i for i in range(7) for _ in range(17)])
        self.assertEqual(worker.count,119)
        self.assertEqual(worker.head_timings()["calls"],0)

    def test_worker_failure_is_never_an_empty_valid_batch(self):
        worker = self.private()
        failed = Future()
        failed.set_exception(RuntimeError("Device failure"))
        worker.head_tiles.submit = lambda *args: failed
        worker.add(None,None,[0])
        with self.assertRaisesRegex(RuntimeError,"Device failure"):
            worker.finish()
        worker.candidate.assert_not_called()

    def test_async_teacher_has_its_own_queue_and_preserves_every_proposal(self):
        worker = NameReader({"MOON":5},set(),model=object(),fast_heads=True,async_heads=True)
        self.addCleanup(worker.close)
        self.assertIsNot(worker.worker,worker.head_worker)
        visits = []
        def locate(pool,rgb,players,ticks,marks,native):
            self.assertIs(pool,worker.head_worker)
            samples = [((int(ticks[0]),34,26,"badge",0), b"")]*17
            return pool.submit(lambda:samples)
        worker.head_tiles.submit = locate
        worker._propose = lambda crops:[(5,.98)]*len(crops)
        def recognize(positions,crops,neural,*_):
            visits.append(([p[0] for p in positions],len(crops),len(neural)))
            return []
        worker._recognize = recognize
        for tick in range(7):
            worker.add(None,None,[tick])
        self.assertEqual(worker.finish(),[])
        self.assertEqual([i for rows,_,_ in visits for i in rows],
                         [i for i in range(7) for _ in range(17)])
        self.assertEqual([(n,k) for _,n,k in visits],[(51,51),(51,51),(17,17)])
        self.assertEqual(worker.recognized,119)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
    def test_owned_stream_reads_original_surfaces_across_batches(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        rgb,p,ticks,marks,native = scene()
        expected = []
        worker = self.private()
        with torch.cuda.stream(torch.cuda.Stream()):
            for i,high in enumerate((native,None,{},native)*3):
                guard()
                inputs = (rgb,p,ticks+10*i,marks,
                          None if high is None else {t+10*i:a for t,a in high.items()})
                expected.extend(reference(inputs))
                worker.add(rgb.cuda(),p.cuda(),inputs[2],marks.cuda(),
                           native_rgb=None if high is None else {t:a.cuda() for t,a in inputs[4].items()})
            worker.finish()
        found = [row for call in worker.candidate.call_args_list for row in zip(*call.args,strict=True)]
        for (a,im1),(b,im2) in zip(expected,found,strict=True):
            self.assertEqual(a,b)
            self.assertTrue(np.array_equal(im1,im2))
        self.assertEqual(worker.head_timings()["calls"],12)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
    def test_staged_pixels_and_retry_match_reference_on_producer_stream(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        rgb,p,ticks,marks,native=scene()
        worker=HeadTiles()
        with torch.cuda.stream(torch.cuda.Stream()):
            worker.payload=torch.empty(8,dtype=torch.uint8,device="cuda")
            for high in (native,{},None,native):
                guard()
                inputs=rgb,p,ticks,marks,high
                expected=reference(inputs)
                gpu=rgb.cuda(),p.cuda(),ticks,marks.cuda()
                worker.stage(*gpu,None if high is None else {t:image.cuda() for t,image in high.items()})
                with self.assertRaisesRegex(RuntimeError,'pending'):
                    worker.stage(*gpu)
                with torch.cuda.stream(torch.cuda.Stream()):
                    with self.assertRaisesRegex(RuntimeError,'producer'):
                        worker.collect()
                result=worker.collect()
                self.assertEqual(len(result),len(expected))
                for (a,im1),(b,im2) in zip(expected,result,strict=True):
                    self.assertEqual(a,b)
                    self.assertTrue(np.array_equal(im1,im2))
                with self.assertRaisesRegex(RuntimeError,"No staged"):
                    worker.collect()
        self.assertEqual(worker.calls,4)
        self.assertGreater(worker.retries,0)
        self.assertGreater(worker.transferred,0)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
    def test_device_matches_original_glyphs_after_retry(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        rgb,p,ticks,marks,native = scene()
        gpu = rgb.cuda(), p.cuda(), ticks, marks.cuda()
        native_gpu = {t:image.cuda() for t,image in native.items()}
        worker = HeadTiles()
        worker.payload = torch.empty(8,dtype=torch.uint8,device="cuda")
        for high in (native_gpu, {}, None):
            guard()
            expected = reference((*gpu,high))
            for worker.components in (False,True):
                result = worker.samples(*gpu,high)
                self.assertEqual(len(expected),len(result))
                for (a,im1),(b,im2) in zip(expected,result,strict=True):
                    self.assertEqual(a,b)
                    self.assertTrue(np.array_equal(im1,im2))
        self.assertGreater(worker.retries,0)


if __name__=="__main__":
    unittest.main()
