"""A mixed decode must own actual pixels and preserve every source exposure."""
from contextlib import closing, nullcontext
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import av
import numpy as np

from siege_engine.vision import decoder,dual


def annex(*types):
    return b"".join(b"\0\0\0\1"+bytes([n,42,33]) for n in types)


def avcc(*types):
    return b"".join(b"\0\0\0\3"+bytes([n,42,33]) for n in types)


class Packet:
    def __init__(self,pts,key):
        self.pts=pts
        self.is_keyframe=key
        self.raw=annex(9,7,8,5) if key else annex(1)
        self.size=len(self.raw)
    def __bytes__(self):
        return self.raw


class DualTests(unittest.TestCase):
    def test_only_a_closed_idr_with_unchanged_parameters_can_switch_lanes(self):
        params={}
        self.assertTrue(dual._idr(annex(9,7,8,6,5),0,params))
        self.assertTrue(dual._idr(annex(9,7,8,5,5),0,params))
        self.assertTrue(dual._idr(avcc(6,5),4,{}))
        for raw,length in [(avcc(6,5)[:-1],4),(annex(5),0),(annex(7,8,1),0),
                           (annex(7,8,5,1),0),(annex(7,8,5).replace(b"\x07*",b"\x07+"),0)]:
            self.assertFalse(dual._idr(raw,length,params))

    def test_clock_is_display_order_and_incomplete_gops_fall_back(self):
        src=decoder.Source(Path("example.ts"),0,1280,720,1,90000,0,500,30,1,"h264")
        fields=SimpleNamespace(pix_fmt="yuv420p",color_range=1,colorspace=1,extradata=b"")
        context=SimpleNamespace(streams=[SimpleNamespace(codec_context=fields)])
        def probe(pts):
            items=[Packet(pts[i],i%3==0) for i in range(len(pts))]
            context.demux=lambda _:iter(items)
            with patch.object(av,"open",return_value=nullcontext(context)):
                return dual.schedule(src,lambda:None)
        plan=probe([1,3,2,4,6,5,7,9,8])
        self.assertEqual(plan.clock,tuple(range(1,10)))
        self.assertEqual(plan.host,{7,8,9})
        for pts in ([1,2,3,4,5,6],[1,2,2,4,5,6,7,8,9],[1,2,5,4,3,6,7,8,9],
                    [1,2,3,5,4,6,7,8,9],[1,2,None,4,5,6,7,8,9]):
            self.assertIsNone(probe(pts))
        fields.pix_fmt="yuv420p10le"
        self.assertIsNone(probe(list(range(9))))

    def test_missing_repeated_shifted_or_extra_exposures_are_fatal(self):
        plan=dual.Schedule(tuple(range(12)),frozenset(range(4,8)),3,2)
        def merged(h=(2,3,8,9),s=(4,5,6,7)):
            return list(dual.merge(plan,iter((t,"nv") for t in h),iter((t,"cpu") for t in s),2,10))
        self.assertEqual(merged(),[(t,"cpu" if t in plan.host else "nv") for t in range(2,10)])
        for software in ((4,5,7),(4,6,5,7),(4,4,5,6,7),(4,5,6,7,8)):
            with self.assertRaises(ValueError):
                merged(s=software)
        for hardware in ((2,8,9),(3,2,8,9),(2,3,8,9,10)):
            with self.assertRaises(ValueError):
                merged(h=hardware)

    def test_noncontiguous_planar_storage_preserves_chroma_order(self):
        for h,w in ((38,68),(128,224)):
            rng=np.random.default_rng(42)
            yuv=rng.integers(0,256,(h*3//2,w),dtype=np.uint8)
            image=av.VideoFrame.from_ndarray(yuv,format="yuv420p")
            dest=np.zeros_like(yuv)
            dual._nv12(image,dest)
            np.testing.assert_array_equal(dest,image.to_ndarray(format="nv12"))
            with self.assertRaises(ValueError):
                dual._nv12(image,dest[1:])

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA")
    def test_two_decoder_clocks_and_early_close(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        root=Path(__file__).resolve().parents[2]
        src=decoder.inspect(root/"fc27_cv_analytics/uploads/twitch_2952248929_1800_90s.mp4")
        with torch.inference_mode(),torch.cuda.stream(torch.cuda.Stream()):
            kw=dict(start=src.timestamp(15.85),end=src.timestamp(25.439),pulse=guard)
            for stop in (47,None):
                usage={}
                with (closing(decoder.frames(src,backend="threaded",**kw)) as one,
                      closing(decoder.frames(src,backend="dual",telemetry=usage,**kw)) as both):
                    bad=torch.zeros((),device="cuda",dtype=torch.int32)
                    count=0
                    for a,b in zip(one,both,strict=True):
                        self.assertEqual((a.pts,a.tick),(b.pts,b.tick))
                        bad+=torch.count_nonzero(a.rgb!=b.rgb).int()
                        count+=1
                        if count==stop:
                            break
                    self.assertGreater(count,40)
                    self.assertEqual(int(bad),0)
                    self.assertEqual(usage["selected"],"dual")
