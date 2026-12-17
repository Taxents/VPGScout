import os
import unittest

import numpy as np


class PitchMarkTests(unittest.TestCase):
    def test_bit_order_and_row_offsets(self):
        from siege_engine.vision.markings import unpack
        x=np.zeros((2,427,30),np.int32)
        x[0,0,6]=1
        x[0,426,-1]=-2147483648
        x[1,5,0]=0b101
        image=unpack(x)
        self.assertEqual(image.dtype,np.uint8)
        self.assertEqual(image.shape,(2,540,960))
        self.assertEqual(np.argwhere(image).tolist(),[[0,43,192],[0,469,959],[1,48,0],[1,48,2]])
        self.assertEqual(int(image.sum()),4*255)
        with self.assertRaises(ValueError):
            unpack(x[:,:-1])
        with self.assertRaises(ValueError):
            unpack(x.astype(np.uint32))

    def test_wddm_counters_exclude_other_processes_and_invalid_samples(self):
        from siege_engine.validation.gpu_memory import _pid_total,_Item,_CounterValue
        items=[_Item("pid_12_luid_a",_CounterValue(0,200)),
               _Item("pid_12_luid_b",_CounterValue(1,300)),
               _Item("pid_123_luid_a",_CounterValue(0,4111)),
               _Item("pid_12_luid_c",_CounterValue(3,4112)),
               _Item("pid_12_luid_d",_CounterValue(0,-1))]
        self.assertEqual(_pid_total(items,12),500)
        self.assertIsNone(_pid_total(items,1))

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA")
    def test_every_cuda_pixel_and_every_line(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        from siege_engine.vision import markings,ops
        from siege_engine.vision.overlap import _lines
        stream=torch.cuda.Stream()
        with torch.cuda.stream(stream):
            kernel=markings.verified(stream.device)
            self.assertIsNotNone(kernel)
            g=torch.Generator(device=stream.device).manual_seed(587)
            for batch in (1,3,9,12):
                guard()
                t=torch.randint(0,256,(batch,720,1280,3),dtype=torch.uint8,device=stream.device,generator=g)
                t[0]=100
                t[0,164:430,34:41]=123
                t[0,179:181,4:1160]=124
                t[0,205:207,4:1160]=125
                t[0,315:320,4:1160]=255
                a=ops.marking_mask(t).cpu().numpy()
                b=markings.packed(ops.rgb_at(t,540,960),kernel).cpu().numpy()
                np.testing.assert_array_equal(markings.unpack(b),a)
                np.testing.assert_array_equal(_lines(b[:1]),_lines(a[:1]))
