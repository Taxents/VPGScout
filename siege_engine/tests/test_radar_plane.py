"""Separate radar geometry from marker style and from the opening fade."""
import unittest
import numpy as np
import torch

from siege_engine.vision.fusion import Layout
from siege_engine.vision.ops import perspective_edges


def observe(probe,n,visible,*,shape=None):
    rows={key:np.zeros((n,48,5),np.uint8) for key in probe.modes}
    for i in range(20 if shape else 0):
        rows[shape][:,i,:2]=[20+17*(i%10),32+48*(i//10)]
        rows[shape][:,i,2+i%2]=245
    probe.observe(np.arange(n)+probe.samples,rows,{False:rows["white"],True:rows["tilted"]},
                  np.tile([7,int(visible)],(n,1)))


class PlaneTests(unittest.TestCase):
    def test_dim_sloped_edges_require_both_flanks_and_three_bands(self):
        images=torch.full((5,720,1280,3),138,dtype=torch.uint8)
        for y in range(31,127):
            offset=round(56.5-(y-26)*.28)
            for i,(left,right) in enumerate(((offset,299-offset),(52,247),
                                               (offset,299),(offset-10,309-offset),(offset,299-offset))):
                if i==4 and y>=79:continue
                images[i,550+y,490+left:490+right,1]=131
        results=perspective_edges(images).cpu().numpy()
        np.testing.assert_array_equal(results[:,1],[1,0,0,0,0])
        self.assertLess(results[0,0],18)

    def test_fade_records_geometry_but_waits_for_player_evidence(self):
        for shape,reader in (("tilted_white","white"),("tilted_discs","discs"),("tilted","triangles")):
            probe=Layout("auto",perspective=True)
            observe(probe,48,True)
            self.assertTrue(probe.trapezoid)
            self.assertFalse(probe.locked)
            observe(probe,48,False,shape=shape)
            self.assertTrue(probe.locked)
            self.assertTrue(probe.tilted(probe.chosen))
            self.assertEqual(probe.reader(probe.chosen),reader)
            self.assertEqual(probe.chosen,shape)

    def test_no_layout_warp_from_marker_score_alone(self):
        probe=Layout("auto",perspective=True)
        observe(probe,240,False,shape="tilted_white")
        self.assertTrue(probe.locked)
        self.assertFalse(probe.tilted(probe.chosen))

    def test_blank_probe_is_bounded_and_manual_reader_is_unchanged(self):
        probe=Layout("auto",perspective=True)
        observe(probe,240,False)
        self.assertTrue(probe.locked)
        fixed=Layout("white",perspective=True)
        self.assertTrue(fixed.locked)
        self.assertEqual(fixed.chosen,"white")
        with self.assertRaises(ValueError):
            observe(fixed,24,True)
