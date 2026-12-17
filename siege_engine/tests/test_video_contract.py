import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.tracking.revision import fingerprints, splice
from siege_engine.tracking.timeline import AIR, CUT, LIVE, RADAR, REFERENCE, Timeline
from siege_engine.vision.fusion import Layout, layout_support
from siege_engine.vision.decoder import Source, _surfaces
from siege_engine.vision.observations import Observations
from siege_engine.vision.overlap import PitchLines


class ExtractionTests(unittest.TestCase):
    def test_goal_area_symbols_bind_to_one_live_frame_and_one_pitch_end(self):
        data=Observations.empty(9,8,(1,30),clock="presentation",origin_pts=0)
        data.pts[:]=np.arange(40)
        data.live[:]=True
        data.keeper_marks=np.zeros((8,2,5),np.uint8)
        before=fingerprints(data)
        data.keeper_marks[3]=[[14,46,1,190,36],[208,82,4,255,0]]
        data._check_keeper_marks()
        after=fingerprints(data)
        self.assertEqual(before[:36],after[:36])
        self.assertNotEqual(before[36:48],after[36:48])
        self.assertEqual(before[48:],after[48:])
        for column,invalid in ((0,176),(0,47),(1,83),(1,45),(2,0),(2,5),(3,189),(3,0),(4,37)):
            test=copy.deepcopy(data)
            test.keeper_marks[3,0,column]=invalid
            with self.assertRaisesRegex(ValueError,"goal-area"):
                test._check_keeper_marks()
        data.live[3]=False
        with self.assertRaisesRegex(ValueError,"unclocked"):
            data._check_keeper_marks()
        data.live[3]=True
        data.pts[17]=np.iinfo(np.int64).min
        with self.assertRaisesRegex(ValueError,"unclocked"):
            data._check_keeper_marks()

    def test_packed_detector_readout_retains_exact_bits_and_storage(self):
        import torch
        from siege_engine.vision.readout import Readout
        data=(torch.tensor([7,91,254],dtype=torch.uint8),
              torch.arange(24,dtype=torch.float32).reshape(6,4).T,
              torch.tensor([-13,6,9],dtype=torch.int16),torch.zeros((0,5),dtype=torch.float32),
              torch.tensor([.1,-.3],dtype=torch.float16))
        copied=Readout(None,*data)
        out=copied.arrays()
        for arr,tensor in zip(out,data,strict=True):
            self.assertEqual(arr.dtype,tensor.numpy().dtype)
            np.testing.assert_array_equal(arr,tensor.numpy())
        data[1].fill_(4.)
        self.assertEqual(out[1][0,0],0.)
        with self.assertRaises(ValueError):
            Readout(None,torch.ones(4,dtype=torch.int64))

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST"),"requires guarded CUDA")
    def test_packed_cuda_waits_for_producer_and_preserves_owned_array(self):
        from siege_ai_v2.gpu_bench import guard
        guard()
        import torch
        from siege_engine.vision.readout import Readout
        src,dest=torch.cuda.Stream(),torch.cuda.Stream()
        work=[]
        with torch.cuda.stream(src):
            for i in range(24):
                source=torch.full((9,32,7),i/32.,dtype=torch.float32,device="cuda")
                radar=torch.full((2,9,51,5),i+16,dtype=torch.uint8,device="cuda")
                edges=torch.arange(-4,5,dtype=torch.int16,device="cuda")
                work.append(Readout(dest,source,radar,edges))
                source.fill_(1000)
                radar.zero_()
        for i,batch in enumerate(work):
            bodies,grid,slope=batch.arrays()
            np.testing.assert_array_equal(bodies,i/32.)
            np.testing.assert_array_equal(grid,i+16)
            np.testing.assert_array_equal(slope,np.arange(-4,5))
            self.assertTrue(batch.data.is_pinned())

    def test_batch_copy_keeps_every_possible_grid_winner(self):
        rng = np.random.default_rng(998)
        for rate in ((60,1),(60000,1001),(50,1),(120,1),(30000,1001)):
            src = Source(Path("."),0,1920,1080,1,90000,39805,600000,*rate,"h264")
            pts = [src.first+round(i*90000*rate[1]/rate[0])+int(rng.integers(-23,24))
                   for i in range(330) if i not in (4,81,126,150,151)]
            pts[22],pts[23]=pts[23],pts[22]
            pts[100]=pts[101]
            first=src.first+10313
            for size in (1,5,12,16,30):
                choices={}
                copied=set()
                for j in range(0,len(pts),size):
                    available,take=_surfaces(src,pts[j:j+size],first,src.end,30)
                    if rate==(30000,1001):
                        self.assertEqual(available,take)
                    copied.update(j+k for k in take)
                    for k in available:
                        n=j+k
                        tick=src.tick(pts[n],30,first)
                        d=abs(pts[n]-first-3000*tick)
                        proposal=(d,pts[n],n)
                        choices[tick]=min(choices.get(tick,proposal),proposal)
                self.assertTrue(all(n in copied for d,t,n in choices.values()))

    def test_motion_is_optional_local_and_revision_bound(self):
        x = Observations.empty(9,8,(1,30))
        prior = fingerprints(x)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            x.save(p/"old.npz")
            self.assertIsNone(Observations.load(p/"old.npz").motion)
            x.motion = np.zeros((8,4),np.float32)
            new = fingerprints(x)
            self.assertNotEqual(prior,new)
            x.motion[3] = [-8.4,.15,23,.4]
            x.save(p/"revised.npz")
            y = Observations.load(p/"revised.npz")
            np.testing.assert_array_equal(x.motion,y.motion)
            self.assertEqual(new[:36],fingerprints(y)[:36])
            self.assertNotEqual(new[36:48],fingerprints(y)[36:48])
            self.assertEqual(new[48:],fingerprints(y)[48:])
            x.motion[2,2] = -1
            x.save(p/"bad.npz")
            with self.assertRaises(ValueError):
                Observations.load(p/"bad.npz")

    def test_splice_invalidates_height_and_trace_of_rejected_ball(self):
        old = Timeline.empty(21,np.arange(30),(1,6))
        old.flags[:] = LIVE
        old.xy[:] = [52.5,34.]
        old.source[:] = RADAR
        new = copy.deepcopy(old)
        new.xy[12,22,0] += 18
        new.flags[12] |= AIR
        new.z[12] = 4.
        new.repairs = [[22,12,13,11,13,6]]
        splice(new,old,12,13)
        self.assertEqual(new.source[12,22],REFERENCE)
        self.assertFalse(new.flags[12] & AIR)
        self.assertTrue(np.isnan(new.z[12]))
        self.assertEqual(new.repairs,[])
        self.assertTrue(new.disputes[12] & (1<<22))
        self.assertEqual(new.summary()["ball_jumps"],0)
        self.assertEqual(new.summary()["supported"],29)

    def test_late_change_keeps_formation_and_hud_diagnostics_with_their_samples(self):
        old = Timeline.empty(21,np.arange(30),(1,6))
        old.flags[:] = LIVE
        old.flags[[3,11,20]] |= CUT
        old.meta.update(misregistered_hud=[[4,12],[18,23]],
                        formation_resets=[[1,3,6],[9,11,12],[19,20,21]])
        new = copy.deepcopy(old)
        new.flags[:] = LIVE
        new.flags[[2,15,23]] |= CUT
        new.meta.update(misregistered_hud=[[1,3],[9,11],[17,20]],
                        formation_resets=[[1,2,4],[12,13,14],[14,15,16],[22,23,24]],
                        field_pose_anchors=4, optical_constraints=19)
        splice(new,old,10,20)
        self.assertEqual(new.meta["misregistered_hud"],[[4,11],[17,23]])
        self.assertEqual(new.meta["formation_resets"],[[1,3,6],[14,15,16],[19,20,21]])
        self.assertNotIn("field_pose_anchors",new.meta)
        self.assertNotIn("optical_constraints",new.meta)
        self.assertEqual(old.meta["misregistered_hud"],[[4,12],[18,23]])

    def test_incremental_layout_scores_equal_whole_prefix(self):
        rng = np.random.default_rng(413)
        probe = Layout("auto")
        observed = {mode:rng.integers(0,200,(243,48,5),dtype=np.uint8) for mode in probe.modes}
        for i in range(0,243,9):
            batch = {mode:rows[i:i+9] for mode,rows in observed.items()}
            probe.observe(np.arange(i,i+9),batch,{},np.zeros(9))
            if probe.scores and (probe.locked or (i+9)//24 != i//24):
                expected = {mode:round(layout_support(rows[:i+9]),3) for mode,rows in observed.items()}
                self.assertEqual(probe.scores,expected)
            if probe.locked:
                break
        self.assertTrue(probe.locked)

    def test_line_jobs_join_before_publication_and_surface_errors(self):
        bank = np.zeros((8,24,4),np.int16)
        masks = np.zeros((2,540,960),np.uint8)
        masks[0,190,20:730] = 255
        with PitchLines(bank,lambda:None) as queue:
            queue.add(np.array([2,4]),masks)
        self.assertTrue(bank[2].any())
        self.assertFalse(bank[4].any())
        with self.assertRaisesRegex(ValueError,"pitch failure"):
            with patch("siege_engine.vision.overlap._lines",side_effect=ValueError("pitch failure")):
                with PitchLines(bank,lambda:None) as queue:
                    queue.add(np.array([5,6]),masks)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded CUDA device")
    def test_cuda_ball_planes_and_cancellation(self):
        import torch
        from siege_engine.vision.ball_features import features, verified_kernel
        from siege_engine.vision.resize import downsample,verified
        from siege_engine.vision.ops import rgb_at
        from siege_engine.vision.extractor import pulse
        from siege_engine.vision.overlap import prefetch
        pulse()
        stream = torch.cuda.Stream()
        with torch.inference_mode(), torch.cuda.stream(torch.cuda.Stream()):
            scale = verified(torch.device("cuda",0))
            self.assertIsNotNone(scale)
            rgb = torch.randint(0,256,(1080,1920,3),device="cuda",dtype=torch.uint8)
            self.assertTrue(torch.equal(downsample(rgb,scale),rgb_at(rgb[None],720,1280)[0]))
            with self.assertRaises(ValueError):
                downsample(rgb[:-1],scale)
            kernel = verified_kernel(torch.device("cuda",0))
            self.assertIsNotNone(kernel)
            rgb = torch.randint(0,256,(17,720,1280,3),device="cuda",dtype=torch.uint8)
            times = torch.tensor([3,5,7,9,13],device="cuda")
            anchors = torch.tensor([[0.,0],[150,500],[341,125],[850,20],[959,539]],device="cuda")
            for mode in (False,True):
                for positions in (None,anchors):
                    a,_ = features(rgb,times,torch.half,mode,None,positions)
                    b,_ = features(rgb,times,torch.half,mode,kernel,positions)
                    self.assertTrue(torch.equal(a,b))
            closed = []
            def input_rows():
                try:
                    for i in range(60):
                        yield i,1,torch.full((3,4),i,device="cuda"),None
                finally:
                    closed.append(True)
            with prefetch(input_rows(),stream,pulse) as rows:
                buffers = [next(rows)[2] for _ in range(6)]
            self.assertEqual(closed,[True])
            for i,buf in enumerate(buffers):
                self.assertTrue((buf==i).all())
