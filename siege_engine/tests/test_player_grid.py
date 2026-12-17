"""Round-to-even parity is required for every channel, including overlapping crops."""
import os
import unittest

import torch

from siege_engine.vision import contact_rois, ops, player_grid


class Input(unittest.TestCase):
    def test_device_contract_precedes_launch(self):
        with self.assertRaisesRegex(ValueError,"display batch"):
            player_grid.sample(torch.empty((1,720,1280,3),dtype=torch.uint8),None)


@unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
class Certified(unittest.TestCase):
    def setUp(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        self.device=torch.device("cuda",torch.cuda.current_device())
        self.kernel=player_grid.verified(self.device)
        self.assertIsNotNone(self.kernel)
        self.guard=guard

    def test_overlapping_windows_and_edges_exact(self):
        gen=torch.Generator(device=self.device).manual_seed(151219)
        for h,w in ((720,1280),(540,960)):
            self.guard()
            slab=torch.randint(256,(10,h,w,3),device=self.device,dtype=torch.uint8,generator=gen)
            xy=torch.randint(1080,(24,2),device=self.device,generator=gen).float()
            xy[:4]=torch.tensor([[0,0],[960,540],[384,192],[530,198]],device=self.device)
            frames=torch.arange(24,device=self.device)%10
            a,origin=contact_rois.crops(slab,frames,xy)
            b,new=contact_rois.crops(slab,frames,xy,kernel=self.kernel)
            self.assertTrue(torch.equal(origin,new))
            self.assertTrue(torch.equal(a,b))
            self.assertTrue(torch.equal(ops.rgb_at(slab,540,960),player_grid.sample(slab,self.kernel)))

    def test_capture_changes_pixels_and_rejects_bad_indices(self):
        slab=torch.full((2,720,1280,3),157,device=self.device,dtype=torch.uint8)
        bad=torch.tensor([-1,1,2,1,1],device=self.device)
        origin=torch.tensor([[0,0],[576,156],[0,0],[-1,0],[576,157]],device=self.device)
        read=player_grid.sample(slab,self.kernel,bad,origin)
        self.assertEqual(read[:,0,0,0].tolist(),[0,157,0,0,0])
        for frame,xy in ((bad.int(),origin),(bad,origin[:2]),(bad,origin.float())):
            with self.assertRaises(ValueError):
                player_grid.sample(slab,self.kernel,frame,xy)
        stream=torch.cuda.Stream()
        stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(stream):
            graph=torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph,stream=stream):
                pixels=player_grid.sample(slab,self.kernel)
            for value in (0,255,37):
                slab.fill_(value)
                graph.replay()
                self.assertTrue(torch.equal(pixels,ops.rgb_at(slab,540,960)))
            graph.reset()
