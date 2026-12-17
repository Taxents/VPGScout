import os
import unittest


class ReferenceTests(unittest.TestCase):
    def test_rejects_an_unrecognized_head_before_cuda_binding(self):
        from torch import nn
        from siege_engine.vision.pointwise import Inference
        for model in (nn.Sequential(nn.Conv2d(3,8,1)).eval(),
                      nn.Sequential(nn.Conv2d(3,8,1),nn.BatchNorm2d(8),nn.SiLU(),nn.Conv2d(8,3,1))):
            with self.assertRaisesRegex(ValueError,"reference"):
                Inference(model)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA")
    def test_one_rounding_boundary_per_operation_and_same_captured_outputs(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        from siege_engine.vision import pointwise,trt_runtime as tr
        from siege_engine.vision.graphs import FullBatches
        stream,peer=torch.cuda.Stream(),torch.cuda.Stream()
        rng=torch.Generator(device=stream.device).manual_seed(41127)
        with torch.inference_mode(),torch.cuda.stream(stream):
            for name in ("ball","dark","players","classic",*tr.RADAR):
                guard()
                original=tr.reference(name)
                candidate=pointwise.Inference(original)
                for h,w,_,_,channels in tr.SHAPES[name]:
                    for batch in (1,3,4):
                        x=torch.empty((batch,channels,h,w),dtype=torch.float16,device=stream.device,
                                      memory_format=torch.channels_last).normal_(generator=rng)
                        self.assertTrue(torch.equal(candidate(x),original(x)),(name,h,batch))
                with torch.cuda.stream(peer),self.assertRaisesRegex(ValueError,"stream"):
                    candidate(x)
            detector=tr.Detector("players","reference",fuse_reference=True)
            plain=tr.Detector("players","reference")
            graph=FullBatches()
            for k in range(8):
                guard()
                x=torch.randn((9,3,540,960),device=stream.device,dtype=torch.half,generator=rng)
                y,=graph.run("body",lambda m,x:(m(x),),(detector,),x)
                expected=torch.cat([plain(piece) for piece in x.split(4)])
                self.assertTrue(torch.equal(expected,y))
            self.assertGreater(graph.report()["body"]["replays"],3)
            stream.synchronize()
