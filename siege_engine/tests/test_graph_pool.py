"""A replay may share scratch, but not live output, other streams or recordings."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from siege_engine.vision import graphs


class Pools(unittest.TestCase):
    def test_scoped_by_stream_and_recording(self):
        class Scratch:
            def __init__(self, models, tensors, *, pool):
                self.pool=pool
                self.graph=None

            def run(self,fn,models,tensors):
                return self.pool

        with (patch.object(graphs,"Branch",Scratch),
              patch.object(graphs.torch.cuda,"current_stream") as active,
              patch.object(graphs.torch.cuda,"graph_pool_handle",side_effect=object) as allocate):
            a=graphs.FullBatches(share_pool=True)
            b=graphs.FullBatches(share_pool=True)
            active.return_value=SimpleNamespace(device=0,cuda_stream=17)
            one=a.run("players",None,())
            self.assertIs(one,a.run("ball",None,()))
            self.assertIsNot(one,b.run("ball",None,()))
            active.return_value=SimpleNamespace(device=0,cuda_stream=23)
            self.assertIsNot(one,a.run("hud",None,()))
            self.assertIsNone(graphs.FullBatches().run("default",None,()))
            self.assertEqual(allocate.call_count,3)
            a.close()
            self.assertEqual(a.pools,{})
            self.assertFalse(a.branches)
            self.assertEqual(len(b.pools),1)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA")
    def test_retained_results_survive_skips_streams_recreation_and_reordering(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        a,b=torch.cuda.Stream(),torch.cuda.Stream()
        retained=[]
        with torch.inference_mode():
            for _ in range(2):
                pack=graphs.FullBatches(share_pool=True)
                def run(i,stream,tag):
                    with torch.cuda.stream(stream):
                        c=1 if tag=="b" else 3
                        x=torch.full((128,128),float(i),device="cuda")
                        def branch(data):
                            tmp=data.mul(c)
                            return (tmp+1.,tmp.square())
                        result=pack.run(tag,branch,(),x)
                        retained.append((result,i*c))
                for i in range(16):
                    for tag in ("ab" if i%2 else "ba"):
                        if not (i>9 and tag=="b"):
                            run(i,a,tag)
                    run(2*i,b,"alt")
                with torch.cuda.stream(b), self.assertRaises(RuntimeError):
                    pack.run("a",lambda x:(x,),(),torch.ones((128,128),device="cuda"))
                a.synchronize()
                b.synchronize()
                self.assertEqual(len(pack.pools),2)
                for data in pack.report().values():
                    self.assertIsNone(data["disabled"])
                    self.assertGreaterEqual(data["replays"],6)
                pack.close()
                guard()
            for (p,q),expected in retained:
                self.assertTrue(torch.all(p==expected+1).item())
                self.assertTrue(torch.all(q==expected**2).item())
