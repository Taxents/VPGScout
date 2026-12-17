"""Extra body exposures cannot silently turn duplicate or missing frames into events."""
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import numpy as np
import torch

from siege_engine.tracking.revision import fingerprints
from siege_engine.vision import contact_rois as roi
from siege_engine.vision.observations import Observations


def sample(n=5):
    out=Observations.empty(104,n,(1,90000))
    out.live[:]=True
    out.pts[:]=np.arange(5*n)*3000
    return out


class Regions(unittest.TestCase):
    def test_bounded_readout_keeps_both_opening_votes_and_final_partial_batch(self):
        def detector(_,rgb,frames,centres,*,kernel=None):
            rows=torch.zeros((len(frames),8,4))
            rows[:,0,:2]=centres
            rows[:,0,2:]=torch.tensor([40.,.85])
            return rows
        out=sample(29)
        out.ball[:,0,:3]=[380,257,.92]
        alternate=out.ball.copy()
        alternate[:,0,0]=379
        out.live[16]=False
        out.pts[124]=np.iinfo(np.int64).min
        rgb=torch.zeros((21,1,1,3),dtype=torch.uint8)
        with patch.object(roi,"observe",detector):
            for dark in (True,False):
                banks=[]
                for deferred in (False,True):
                    reader=roi.Contacts(29,deferred=deferred)
                    for j in range(29):
                        slots=5*j+np.arange(5)
                        other=(slots,alternate[slots]) if j<17 else None
                        reader.add(rgb,j,np.array([j]),out,None,other)
                        if deferred:
                            self.assertLess(len(reader.pending),24)
                    reader.finish(out,dark)
                    self.assertFalse(reader.pending)
                    self.assertEqual(out.contact_feet[0,0,0],379 if dark else 380)
                    self.assertEqual(out.contact_feet[140,0,0],380)
                    self.assertFalse(out.contact_feet[[80,124]].any())
                    banks.append((out.contact_feet,out.meta["contact_feet"]))
                np.testing.assert_array_equal(banks[0][0],banks[1][0])
                self.assertEqual(banks[0][1],banks[1][1])

    def test_exposure_must_belong_to_current_slab(self):
        out=sample()
        out.ball[:,0,:3]=[380,257,.92]
        with self.assertRaisesRegex(ValueError,"outside"):
            roi.Contacts(5,deferred=True).add(torch.zeros((21,1,1,3)),0,np.array([4]),out,None)

    def test_only_real_additional_exposures_and_absolute_parity(self):
        out=sample()
        idx=np.array([1,3,4])
        peaks=np.tile([300,200,.58],(15,1))
        out.bodies[:,0,:4]=[301,209,36,.9]
        phase,xy=roi.requests(idx,peaks,out.bodies)
        self.assertEqual(list(phase),[6,8,16,18,20,24])
        self.assertEqual(xy.shape,(6,2))
        peaks[1,2]=0
        out.bodies[3]=0
        phase,_=roi.requests(idx,peaks,out.bodies)
        self.assertEqual(list(phase),[8,20,24])
        peaks[6,2]=.87
        phase,_=roi.requests(idx,peaks,out.bodies)
        self.assertEqual(list(phase),[8,16,20,24])

    def test_camera_grid_and_border_clamping(self):
        for h,w in ((540,960),(720,1280)):
            rgb=torch.zeros((2,h,w,3),dtype=torch.uint8)
            rgb[1,:,:,0]=torch.arange(w).byte()[None]
            rgb[0,:,:,1]=torch.arange(h).byte()[:,None]
            centres=torch.tensor([[934.,493.],[312.,208.]])
            patch,origin=roi.crops(rgb,torch.tensor([1,0]),centres)
            self.assertEqual(origin.tolist(),[[576,156],[120,12]])
            self.assertEqual(tuple(patch.shape),(2,384,384,3))
            self.assertEqual(int(patch[0,0,0,0]),(576*w//960)%256)
            self.assertEqual(int(patch[1,0,0,1]),12*h//540)
            self.assertEqual(int(patch[1,0,0,0]),0)
            self.assertEqual(int(patch[0,0,0,1]),0)

    def test_true_stride_offsets_suppression_and_unrelated_foot(self):
        logits=torch.zeros((1,4,96,96))
        logits[:,0]=-16.
        logits[0,:,45,43]=torch.tensor([6.,.25,.25,.25])
        logits[0,:,45,45]=torch.tensor([4.,-.25,.25,.25])
        logits[0,0,4,4]=8.
        feet=roi.decode(logits,torch.tensor([[84,84]]),torch.tensor([[260.,285.]]))
        self.assertEqual(feet[0,0,:3].tolist(),[257.,285.,40.])
        self.assertGreater(float(feet[0,0,3]),.99)
        self.assertFalse(feet[0,1:].any())

    def test_appearance_decision_applies_to_opening_only(self):
        out=sample()
        bank=roi.Contacts(5)
        bank.through=10
        bank.alternate[6,0]=[270.,173.,42.,.9]
        bank.feet[6,0]=[252.,173.,42.,.9]
        bank.feet[10,0]=[225.,173.,42.,.8]
        bank.feet[14,0]=bank.feet[20,0]=[255.,174.,34.,.9]
        out.live[4]=False
        out.pts[14]=np.iinfo(np.int64).min
        bank.finish(out,True)
        self.assertEqual(list(out.contact_feet[[6,10],0,0]),[270,225])
        self.assertEqual(out.meta["contact_feet"]["measured"],2)
        self.assertEqual(int(np.count_nonzero(out.contact_feet[...,3])),2)

    def test_provenance_roundtrip_and_revision(self):
        out=sample()
        out.contact_feet=np.zeros((25,8,4),np.float32)
        out.glyphs=np.zeros((5,16,4),np.uint8)
        out.glyphs[3,0]=[50,50,1,145]
        out.contact_feet[16,0]=[300,120,40,.72]
        before=fingerprints(out)
        with tempfile.TemporaryDirectory() as root:
            file=Path(root)/"test.npz"
            out.save(file)
            read=Observations.load(file)
            np.testing.assert_array_equal(out.contact_feet,read.contact_feet)
            np.testing.assert_array_equal(out.glyphs,read.glyphs)
            self.assertEqual(before,fingerprints(read))
        out.contact_feet[16,0,0]+=1
        self.assertNotEqual(before,fingerprints(out))
        self.assertEqual(before[:36],fingerprints(out)[:36])
        out.glyphs[3,0,2]=3
        with self.assertRaises(ValueError):
            out._check_glyphs()

    def test_no_missing_or_duplicate_samples_or_broken_parity(self):
        out=sample()
        out.contact_feet=np.zeros((25,8,4),np.float32)
        for q in (2,3,6,13,16,20):
            with self.subTest(q=q):
                out.contact_feet[:]=0
                out.contact_feet[q,0]=[300.,180.,42.,.67]
                out.pts[6]=np.iinfo(np.int64).min
                out.contact_feet[16,0,0]=np.nan if q==16 else 0
                out.live[4]=False
                with self.assertRaises(ValueError):
                    out._check_feet()
        out.contact_feet[:]=0
        out.meta["segments"]=[dict(tick=0,count=3),dict(tick=3,count=2)]
        out.contact_feet[15,0]=[300.,180.,42.,.67]
        out._check_feet()
        out.contact_feet[16,0]=out.contact_feet[15,0]
        with self.assertRaises(ValueError):
            out._check_feet()


if __name__=="__main__":
    unittest.main()
