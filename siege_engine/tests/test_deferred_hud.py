import unittest
from unittest.mock import patch

import numpy as np
import torch

from siege_engine.vision import deferred_hud as delayed
from siege_engine.vision.hud_alignment import Alignment
from siege_engine.vision.observations import Observations


class Reader:
    distinct_lines=False

    def __init__(self):
        self.groups=[]
        self.pulses=0

    def check(self):
        self.pulses+=1

    def _radar(self,context,pick,indices,worker):
        self.groups.append((indices.tolist(),context[:,0,0,0].tolist()))
        return context[pick+2,0,0,0],None,(),()

    def _read_radar(self,context,pick,indices,worker,grid,*_):
        out=np.zeros((len(indices),48,5),np.uint8)
        out[:,0,0]=grid
        return out,out.copy()


class DeferredTests(unittest.TestCase):
    def test_exact_cut_and_clock_across_producer_slabs_including_a_short_tail(self):
        rng=torch.Generator().manual_seed(614)
        slabs=[torch.randint(256,(5*n+16,72,128,3),dtype=torch.uint8,generator=rng)
               for n in (4,4,1)]
        slabs[1][10]=0
        probes=torch.cat([s[10:-6:5] for s in slabs])
        grass,thumb=delayed.ops.grass(probes)
        before=torch.cat([thumb[:1],thumb[:-1]])
        expected=torch.stack([grass,(thumb-before).abs().mean((1,2,3))],1)
        clock=[]
        class Board:
            def add(self,rgb,tick,turf):
                clock.append((tick,len(rgb),turf.copy()))
        gate=delayed.Gate(Board())
        reader=gate.prepare(((tick,n,slab,None)
                    for (tick,n),slab in zip([(0,4),(4,4),(8,1)],slabs,strict=True)))
        next(reader)
        next(reader)
        first=gate.take(0,4)
        next(reader)
        rest=gate.take(4,4),gate.take(8,1)
        self.assertIsNone(next(reader,None))
        self.assertEqual([(t,c) for t,c,_ in clock],[(0,4),(4,4),(8,1)])
        np.testing.assert_array_equal(np.concatenate([g for _,_,g in clock]),grass.numpy())
        np.testing.assert_array_equal(np.vstack([r[0] for r in (first,*rest)]),expected.numpy())
        self.assertEqual((gate.next,len(gate.rows)),(9,0))

    def test_premature_close_and_clock_mismatch_are_not_silent(self):
        retired=[]
        def raw():
            try:
                for t in range(4):
                    yield t,1,torch.zeros((21,72,128,3),dtype=torch.uint8),None
            finally:
                retired.append(True)
        for case in ("cancel","extra","bad_tick"):
            gate=delayed.Gate(None)
            reader=gate.prepare(raw())
            next(reader)
            if case=="bad_tick":
                with self.assertRaisesRegex(ValueError,"clock"):
                    gate.take(1,1)
            if case=="extra":
                next(reader)
                with self.assertRaisesRegex(ValueError,"queue"):
                    next(reader)
            reader.close()
        self.assertEqual(retired,[True]*3)

    def test_packed_banner_matches_independent_vote_and_exact_live_values(self):
        rng=torch.Generator().manual_seed(971)
        for n,h,w in ((3,180,320),(7,540,960),(8,720,1280)):
            probe=torch.randint(256,(n,h,w,3),dtype=torch.uint8,generator=rng)
            for k,colour in ((635,0),(644,255),(675,255),(684,0)):
                probe[0,round(h*k/720)]=colour
            stats=torch.rand(n,2,generator=rng)
            stats[0]=torch.tensor([.29,41.])
            sample,score=delayed.with_banner(probe,stats)
            np.testing.assert_array_equal(stats.numpy(),sample)
            np.testing.assert_array_equal(score,delayed.banner(probe))
            self.assertEqual(score[0],1.)

    def test_prefetch_respects_lock_and_does_not_publish_early(self):
        from types import SimpleNamespace
        out=Observations.empty(51,32,(1,90000))
        reader=Reader()
        reader.probe=SimpleNamespace(locked=False)
        reader.copy_stream=None
        alignment=Alignment(32)
        original=np.zeros_like(out.radar)
        queue=delayed.Delayed(reader,out,original,alignment,None,None,None)
        with patch.object(delayed,"send_lines"):
            for start in range(0,32,8):
                frames=(torch.arange(56,dtype=torch.uint8)[:,None,None,None]+5*start).expand(-1,180,320,3)
                reader.probe.locked=start==24
                queue.advance(start,np.zeros(8))
                if start==16:
                    self.assertIsNone(queue.pending)
                    self.assertFalse(reader.groups)
                if start==24:
                    self.assertIsNotNone(queue.pending)
                    self.assertFalse(out.radar[8:16].any())
                    with self.assertRaises(ValueError):
                        queue.advance(start,np.zeros(8))
                    with self.assertRaises(ValueError):
                        queue.finish()
                queue.add(frames,start,8,np.arange(8))
            queue.finish()
        self.assertEqual(queue.transfers,1)
        self.assertEqual(len(reader.groups),4)
        self.assertEqual(original[:,0,0].tolist(),[5*t+10 for t in range(32)])
        np.testing.assert_array_equal(out.radar,original)

    def test_decision_clock_retains_only_the_correct_unsmeared_images(self):
        n=27
        out=Observations.empty(51,n,(1,90000))
        reader=Reader()
        alignment=Alignment(n)
        original=np.zeros_like(out.radar)
        delayed_hud=delayed.Delayed(reader,out,original,alignment,None,None,None)
        lines=[]
        def sample(indices,frames,*_):
            lines.append((indices.tolist(),frames[:,0,0,0].tolist()))
        def tags(context,start):
            return context+1
        alignment.apply=tags
        with patch.object(delayed,"send_lines",side_effect=sample):
            for i,(start,count) in enumerate(((0,8),(8,8),(16,8),(24,3))):
                frames=torch.arange(5*count+16,dtype=torch.uint8)[:,None,None,None]+5*start
                frames=frames.expand(-1,180,320,3).clone()
                selected=np.arange(count) if i!=1 else np.array([],int)
                delayed_hud.add(frames,start,count,selected)
                frames.zero_()
                self.assertEqual(len(lines),int(i>=2))
            delayed_hud.finish()
        self.assertEqual(reader.pulses,2)
        self.assertEqual(len(reader.groups),3)
        for (indices,held),(ticks,centre) in zip(reader.groups,lines,strict=True):
            self.assertEqual(indices,ticks)
            self.assertEqual(centre,[5*t+10 for t in ticks])
            self.assertEqual(held,[5*t+1 for t in range(indices[0],indices[-1]+5)])
            self.assertEqual(original[indices,0,0].tolist(),[5*t+11 for t in ticks])
        self.assertFalse(out.radar[8:16].any())
        np.testing.assert_array_equal(out.radar,original)

    def test_lost_or_malformed_batch_is_rejected(self):
        out=Observations.empty(8,10,(1,90000))
        delayed_hud=delayed.Delayed(Reader(),out,None,Alignment(10),None,None,None)
        with self.assertRaises(ValueError):
            delayed_hud.finish()
        with self.assertRaises(ValueError):
            delayed_hud.add(torch.zeros(61),1,9,np.array([],int))
        with self.assertRaises(ValueError):
            delayed_hud.add(torch.zeros(60),0,9,np.array([],int))

    def test_sparse_line_triggers_preserve_arrow_and_cut_evidence(self):
        out=Observations.empty(7,20,(1,90000))
        out.radar[:,:8,2]=200
        out.radar[5,0,2]=0
        out.cut[14]=True
        indices=np.array([1,4,5,11,12,14,18])
        out.bodies[4,:3,3]=.8
        arrows=np.zeros((7,32),np.uint8)
        arrows[6,:3]=1
        self.assertEqual(delayed.line_requests(out,indices,False).tolist(),[2,4,5])
        self.assertEqual(delayed.line_requests(out,indices,True,arrows).tolist(),[1,2,4,5,6])


if __name__=="__main__":
    unittest.main()
