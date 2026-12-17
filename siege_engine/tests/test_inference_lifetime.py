"""Cyclic exception paths must retire contexts before their factories."""
import gc
import os
import unittest
import weakref


class Token:
    pass


class FakeRuntime:
    abi=2
    def __init__(self):
        from siege_engine.vision.native10 import Handles
        self.handles=Handles()
        self.events=[]
        self.number=0

    @staticmethod
    def load(raw,size):return 13

    @staticmethod
    def required(handle):return 4096

    def context(self,engine,managed,stream):
        self.number+=1
        return self.number

    @staticmethod
    def check(value,name):return value

    @staticmethod
    def workspace(handle,ptr,size):return True

    def unload(self,handle):
        self.events.append(("engine",handle))

    def release(self,handle):
        self.events.append(("context",handle))


class LifetimeTests(unittest.TestCase):
    def pair(self):
        from siege_engine.vision.native10 import Engine
        api=FakeRuntime()
        engine=Engine(api,b"model")
        stream=Token()
        stream.cuda_stream=1
        contexts=[engine.create(stream,True) for _ in range(2)]
        scratch=Token()
        scratch.data_ptr=lambda:65536
        scratch.numel=lambda:4096
        for c in contexts:
            c.set_device_memory(scratch)
        return api,engine,contexts,weakref.ref(scratch),weakref.ref(stream)

    def test_interrupted_traceback_with_two_contexts(self):
        api,engine,contexts,scratch,stream=self.pair()
        # The context wrappers and engine are discarded together. These
        # input allocations must remain owned until the last release.
        cycle=[engine,contexts]
        cycle.append(cycle)
        del engine,contexts
        gc.collect()
        self.assertIsNotNone(scratch())
        self.assertIsNotNone(stream())
        self.assertFalse(api.events)
        del cycle
        gc.collect()
        self.assertCountEqual(api.events[:2],[("context",1),("context",2)])
        self.assertEqual(api.events[2:],[("engine",13)])
        self.assertIsNone(scratch())
        self.assertIsNone(stream())
        self.assertFalse(api.handles.contexts or api.handles.engines)

    def test_explicit_shutdown_is_idempotent_with_live_wrappers(self):
        api,engine,contexts,_,_=self.pair()
        api.handles.close()
        api.handles.close()
        self.assertEqual(api.events,[("context",1),("context",2),("engine",13)])
        with self.assertRaises(RuntimeError):
            engine.create(None,True)
        with self.assertRaises(RuntimeError):
            contexts[0].infer(None)
        with self.assertRaises(RuntimeError):
            contexts[0].set_device_memory(None)
        del engine,contexts
        gc.collect()
        self.assertEqual(len(api.events),3)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded native TensorRT")
    def test_real_graph_pause_and_recreate(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        from siege_engine.vision import deployment
        from siege_engine.vision.trt_runtime import Detector,ActivationPool
        from siege_engine.vision.graphs import FullBatches
        previous=None
        for explicit in (True,False,True):
            guard()
            profile=deployment.open_profile()
            self.assertIsNotNone(profile)
            api=profile.native
            stream=torch.cuda.Stream()
            with torch.inference_mode(), torch.cuda.stream(stream):
                pool=ActivationPool(api,limit=117<<20)
                m=Detector("ball",native=api)
                pool.reserve(m.permitted_plans((720,1280)))
                m.pool=pool
                branches=FullBatches()
                x=torch.ones((2,5,160,160),device=stream.device,dtype=torch.float16)
                for _ in range(8):
                    actual,=branches.run("ball",lambda d,q:(d(q),),(m,),x)
                    self.assertTrue(torch.equal(actual,m(x)))
                result=actual.cpu()
                self.assertGreaterEqual(len(api.handles.contexts),2)
                self.assertIsNone(branches.report()["ball"]["disabled"])
                cycle=[pool,m,branches]
                cycle.append(cycle)
                stream.synchronize()
                branches.close()
                if explicit:
                    api.close()
                del cycle,branches,m,pool
                gc.collect()
                self.assertFalse(api.handles.contexts or api.handles.engines)
                api.close()
            if previous is not None:
                self.assertTrue(torch.equal(previous,result))
            previous=result
