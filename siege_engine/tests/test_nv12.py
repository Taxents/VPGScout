"""Preserve frame identity and boundary colours across each NV12 feeder."""
from contextlib import ExitStack, closing
import os
from pathlib import Path
import tempfile
import unittest

import av
import numpy as np
import torch

from siege_engine.vision import decoder, nv12


def source(directory, rate=60):
    path=Path(directory)/"gop.mp4"
    yy,xx=np.mgrid[0:180,0:320]
    with av.open(str(path),"w") as file:
        video=file.add_stream("libx264",rate=rate)
        video.codec_context.pix_fmt="yuv420p"
        video.codec_context.width,video.codec_context.height=320,180
        video.codec_context.options={"preset":"veryfast","bf":"2","g":"24"}
        video.codec_context.colorspace=1
        for i in range(121):
            image=np.stack(((xx+i*7)%211+16,(yy-i*3)%211+16,
                            ((xx//8+yy//17+i)%2)*96+89),-1)
            frame=av.VideoFrame.from_ndarray(image.astype(np.uint8),format="rgb24")
            for p in video.encode(frame):
                file.mux(p)
        for p in video.encode(None):
            file.mux(p)
    return decoder.inspect(path)


class FeederTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded NVIDIA hardware")
    def test_graph_uses_current_surfaces_after_warmup_and_reuse(self):
        from siege_engine.vision.extractor import pulse
        from siege_engine.vision.ball_features import GraphFrames,features,verified_kernel
        from siege_engine.vision.graphs import FullBatches
        pulse()
        reader,worker=torch.cuda.Stream(),torch.cuda.Stream()
        with torch.inference_mode(),torch.cuda.stream(worker):
            kernel=verified_kernel(torch.device("cuda",0))
            self.assertIsNotNone(kernel)
            graph=FullBatches()
            ticks=torch.tensor([3,5],device="cuda")
            anchors=torch.tensor([[113.,142.],[660.,444.]],device="cuda")
            checks=[]
            for i in range(25):
                with torch.cuda.stream(reader):
                    image=torch.full((9,540,960,3),i*9,dtype=torch.uint8,device="cuda")
                    image[2:4]+=6
                    image[6:]+=17
                worker.wait_stream(reader)
                batch=GraphFrames(image)
                def pair(address,indices,xy):
                    view=batch.view(address)
                    return (features(view,indices,torch.half,True,kernel,xy)[0],
                            features(view,indices,torch.half,False,kernel,xy)[0])
                actual=graph.run("rgb",pair,(),batch.address,ticks,anchors)
                for signal,mode in zip(actual,(True,False),strict=True):
                    expected=features(image,ticks,torch.half,mode,kernel,anchors)[0]
                    checks.append((signal==expected).all())
                del image,batch
            self.assertTrue(torch.stack(checks).all().item())
            self.assertEqual(graph.report()["rgb"]["replays"],22)
            self.assertIsNone(graph.report()["rgb"]["disabled"])

    def test_six_hz_materializes_only_selected_timestamps(self):
        with tempfile.TemporaryDirectory() as d:
            s=source(d)
            selected=list(decoder.cpu_feeder(s,start=s.timestamp(.03),end=s.timestamp(1.81)))
            self.assertEqual(len(selected),11)
            self.assertEqual([x.tick for x in selected],list(range(11)))
            self.assertTrue(all(x.rgb.shape==(270,320) and x.layout=="nv12" for x in selected))
            expected=list(decoder.frames(s,hz=6,start=s.timestamp(.03),end=s.timestamp(1.81)))
            self.assertEqual([x.pts for x in selected],[x.pts for x in expected])

    def test_unknown_matrix_cannot_silently_change_optical_inputs(self):
        np.testing.assert_array_equal(nv12.coefficients(1),nv12.coefficients(2))
        for space in (0,5,6,9,10):
            with self.assertRaises(ValueError):
                nv12.coefficients(space)
        with self.assertRaises(ValueError):
            nv12.rgb(torch.zeros((270,320),dtype=torch.uint8),1)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded NVIDIA hardware")
    def test_cuda_native_threaded_and_pinned_output_match_reference(self):
        from siege_engine.vision.extractor import pulse
        pulse()
        with tempfile.TemporaryDirectory() as d, torch.inference_mode(), torch.cuda.stream(torch.cuda.Stream()):
            s=source(d)
            for backend in ("native","native_threaded","cpu_nv12"):
                for rate in (6,30):
                    with self.subTest(backend=backend,rate=rate),ExitStack() as stack:
                        opts=dict(start=s.timestamp(.063),end=s.timestamp(1.91),hz=rate,pulse=pulse)
                        expected=stack.enter_context(closing(decoder.frames(s,backend="nv",**opts)))
                        actual=stack.enter_context(closing(decoder.frames(s,backend=backend,**opts)))
                        kept=[]
                        for a,b in zip(expected,actual,strict=True):
                            self.assertEqual((a.pts,a.tick),(b.pts,b.tick))
                            kept.append((a.rgb,b.rgb))
                        self.assertGreater(len(kept),10)
                        self.assertTrue(torch.equal(torch.stack([a for a,_ in kept]),
                                                    torch.stack([b for _,b in kept])))

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded NVIDIA hardware")
    def test_cuda_green_integer_boundaries_and_padded_surfaces(self):
        from siege_engine.vision.extractor import pulse
        pulse()
        triples=[(114,84,67,155),(141,85,165,135),(188,144,139,190),(190,105,189,174),
                 (211,148,152,209),(163,104,91,195),(212,124,115,235)]
        with torch.inference_mode(),torch.cuda.stream(torch.cuda.Stream()):
            planes=np.zeros((len(triples),3,64),np.uint8)
            for p,(y,u,v,_) in zip(planes,triples,strict=True):
                p[:2,:2]=y
                p[2,:2]=u,v
            raw=torch.as_tensor(planes,device="cuda")[:,:,:2]
            expected=np.broadcast_to(np.array([x[3] for x in triples])[:,None,None],(len(triples),2,2))
            np.testing.assert_array_equal(nv12.rgb(raw,1)[:,:,:,1].cpu().numpy(),expected)
            final=torch.empty(len(raw),2,2,3,dtype=torch.uint8,device="cuda")
            targets=list(final.unbind())[::-1]
            nv12.scatter_rgb(raw.unbind(),targets,1)
            self.assertTrue(torch.equal(nv12.rgb(raw,1),final.flip(0)))
            with self.assertRaisesRegex(ValueError,"Overlapping"):
                nv12.scatter_rgb(raw.unbind(),[targets[0]]*len(raw),1)
            with self.assertRaisesRegex(ValueError,"Invalid native"):
                nv12.scatter_rgb(raw.unbind(),targets[:-1],1)
            with self.assertRaisesRegex(ValueError,"Invalid native"):
                nv12.scatter_rgb(raw.unbind(),[x.half() for x in targets],1)
            with self.assertRaises(ValueError):
                nv12.rgb(raw[:,:,:1],1)

    @unittest.skipUnless(os.environ.get("SIEGE_GPU_TEST")=="1","needs guarded NVIDIA hardware")
    def test_native_slab_owns_halo_and_pending_frames_after_decoder_recycles(self):
        from siege_engine.vision.extractor import pulse
        from siege_engine.vision.overlap import SlabTransfer
        pulse()
        with tempfile.TemporaryDirectory() as d, torch.inference_mode(), torch.cuda.stream(torch.cuda.Stream()):
            s=source(d)
            for hz in (6,30):
                transfer=SlabTransfer()
                slab=torch.empty((23,s.height,s.width,3),dtype=torch.uint8,device="cuda")
                transfer.begin(slab,-8)
                opts=dict(start=s.timestamp(.063),end=s.timestamp(1.91),hz=hz,pulse=pulse)
                ref=list(decoder.frames(s,backend="threaded",**opts))
                rows=list(decoder.frames(s,backend="native_threaded",transfer=transfer,**opts))
                self.assertGreater(transfer.staged,0)
                if hz==30:
                    self.assertGreater(transfer.copied,0)
                self.assertEqual([(r.pts,r.tick) for r in ref],[(r.pts,r.tick) for r in rows])
                self.assertTrue(torch.equal(torch.stack([x.rgb for x in ref]),torch.stack([x.rgb for x in rows])))
