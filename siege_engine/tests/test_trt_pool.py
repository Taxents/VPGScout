import os
import unittest


class ActivationTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA and approved plans")
    def test_isolated_streams_and_graph_replay(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        from siege_engine.vision.trt_runtime import Detector,ActivationPool
        from siege_engine.vision.graphs import FullBatches

        stream,other=torch.cuda.Stream(),torch.cuda.Stream()
        with torch.inference_mode(), torch.cuda.stream(stream):
            models = [Detector(k) for k in ("ball","dark","players")]
            pool=ActivationPool()
            pool.reserve([p for m in models for p in m.permitted_plans((540,960))])
            self.assertGreaterEqual(pool.report()["engines"],3)
            self.assertGreater(pool.report()["independent"],pool.report()["reserved"])
            address = pool.storage.data_ptr()
            for model in models:
                model.pool=pool
            branches=FullBatches()
            expected=[Detector(m.name) for m in models]
            g=torch.Generator(device=stream.device).manual_seed(483)
            def apply(m,x):
                return (m(x),)
            for i in range(10):
                guard()
                for j,(m,v) in enumerate(zip(models,expected,strict=True)):
                    shape=(160,160) if j!=2 else (540,960)
                    a=torch.rand((2,5 if j==0 else 3,*shape),dtype=torch.float16,device=stream.device,generator=g)
                    result=branches.run(m.name,apply,(m,),a)[0]
                    self.assertTrue(torch.equal(result,v(a)))
                    if i%2==1:
                        self.assertTrue(torch.equal(m(a[:1]),v(a[:1])))
            stream.synchronize()
            self.assertTrue(all(b["replays"]>=5 and b["disabled"] is None for b in branches.report().values()))
            self.assertEqual(address,pool.storage.data_ptr())
            with torch.cuda.stream(other):
                with self.assertRaises(RuntimeError):
                    pool.reserve([])
                with self.assertRaises(RuntimeError):
                    models[0](a)
