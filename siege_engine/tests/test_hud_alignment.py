import os
import unittest

import numpy as np
import torch
from torch.nn import functional as F

from siege_engine.vision import hud_alignment as hud, ops


def full_frame(rgb):
    """Uncropped reference warp used by the original perspective detector."""
    from siege_ai_v2.perspective_radar import INVERSE
    device = rgb.device
    matrix = torch.as_tensor(np.linalg.inv(INVERSE),device=device,dtype=torch.float32)
    y,x = torch.meshgrid(torch.arange(128,device=device),torch.arange(224,device=device),indexing="ij")
    uv = torch.stack((x,y,torch.ones_like(x)),2).float() @ matrix.T
    xy = uv[:,:,:2]/uv[:,:,2:] + uv.new_tensor([512.5,550.5])
    grid = (xy / xy.new_tensor([640,360])-1).expand(len(rgb),-1,-1,-1)
    warped = F.grid_sample(rgb.permute(0,3,1,2).float(),grid,padding_mode="border",align_corners=False)
    return warped.round().byte().permute(0,2,3,1).flip(-1)


class RadarTests(unittest.TestCase):
    def test_both_edges_and_repetition_required(self):
        x = torch.tensor([74,115,43],dtype=torch.uint8).expand(9,720,1280,3).clone()
        x[0,640:665] = 250
        x[1,640:680,554:701] = 0
        x[2,640:680] = 0
        x[3,640:680] = 250
        x[4,640:680] = torch.tensor([9,243,79])
        x[5,640:680] = 93
        x[6,610:700] = 244
        x[7,665:668] = 235
        edges = hud.banner(x)
        self.assertEqual(hud.raised_ranges(edges),[(2,5)])
        self.assertEqual(hud.raised_ranges(edges[:4]),[])
        self.assertEqual(hud.raised_ranges(np.zeros(200)),[])
        self.assertEqual(hud.raised_ranges(np.r_[edges,np.zeros(7),edges]),[(2,5),(18,21)])

    def test_partial_lift_needs_independent_baseline(self):
        x = torch.full((6,720,1280,3),80,dtype=torch.uint8)
        x[0,645,525:750] = 133
        x[1,637,:] = 230  # A touchline, not a local HUD highlight.
        x[2,628,525:750] = 109
        lift,valid = hud.offsets(x,17,[(20,60)])
        self.assertEqual(lift.tolist(),[43,0,60,60,60,60])
        self.assertEqual(valid.tolist(),[True,False,True,True,True,True])
        original = x.clone()
        out = hud.align(x,lift,valid)
        self.assertGreater(int(out[0,688,645,1]),125)
        self.assertEqual(int(out[1].sum()),0)
        self.assertGreater(int(out[2,688,640,1]),103)
        self.assertTrue(torch.equal(x,original))
        self.assertIs(hud.align(x,np.zeros(6),np.ones(6,bool)),x)

    def parity(self,device):
        for h,w in ((720,1280),(540,960)):
            x = torch.randint(0,256,(7,h,w,3),device=device,dtype=torch.uint8)
            self.assertTrue(torch.equal(full_frame(x),ops.hud(x,True)))

    def test_crop_preserves_tilted_hud_pixels(self):
        self.parity("cpu")

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
    def test_crop_preserves_cuda_pixels(self):
        from siege_engine.vision.extractor import pulse
        pulse()
        with torch.inference_mode(), torch.cuda.stream(torch.cuda.Stream()):
            self.parity("cuda")
